"""Exercise the isolated pilot using freshly scanned files and synthetic provenance."""

import hashlib
from importlib.util import find_spec, module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atlas import GraphStore


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_directory_pilot.py"
spec = spec_from_file_location("atlas_directory_pilot_test_script", SCRIPT)
pilot = module_from_spec(spec)
spec.loader.exec_module(pilot)


class DirectoryPilotTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source, self.corpus = self.base / "source.sqlite", self.base / "corpus"
        self.cfg, self.manifest = self.base / "config.json", self.base / "manifest.json"
        self.output = self.base / "new-output"
        paths = ["src/甲.py", "docs/甲.py"]
        pilot.write_json(self.cfg, {"schema": "atlas-directory-version-scope-v1", "root": "bundle",
                                    "versions": ["10", "2"], "paths": paths})
        samples = []
        for inner in paths:
            pair = {"inner_path": inner, "release_identity_and_order_verified": True}
            for key, tag in (("earlier", "2"), ("later", "10")):
                relative = f"bundle/{tag}/{inner}"
                path = self.corpus / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                data = f"synthetic {relative}\n".encode("utf-8")
                path.write_bytes(data)
                commit = hashlib.sha1(("synthetic-" + tag).encode()).hexdigest()
                pair[key] = {"inner_path": inner, "path": relative, "version_label": tag,
                             "file_id": "f:" + hashlib.sha1(data).hexdigest()[:16],
                             "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                             "upstream_git_blob_sha1": hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
                             "upstream_commit": commit, "upstream_url": f"https://example.invalid/blob/{commit}/{inner}",
                             "live_bytes_match_upstream": True}
            samples.append(pair)
        self.prior = {"project_scope_root": "bundle", "files_verified": 4, "samples": samples}
        pilot.write_json(self.manifest, self.prior)
        (self.corpus / "other.txt").write_bytes(b"unrelated fixture")
        self.store = GraphStore.create(self.source, self.corpus)
        self.store.scan()
        self.other = self.store.locate("other.txt")
        self.store.apply_graph(nodes=[{"id": "p:00000001", "type": "project", "name": "existing",
                                       "props": {"root": "elsewhere"}}],
                               edges=[self.edge(self.other, "IN_PROJECT", "p:00000001")])

    @staticmethod
    def edge(src, rel, dst):
        return {"src": src, "rel": rel, "dst": dst, "confidence": 0.8,
                "evidence": [{"kind": "manual", "refs": [src, dst], "detail": "unrelated existing evidence"}]}

    def run_pilot(self):
        return pilot.run(self.source, self.cfg, self.manifest, self.output)

    def assert_rejected_before_graph_write(self):
        before = pilot.digest(self.source)
        with self.store._transaction() as conn:
            original = pilot.snapshot(conn)
        with self.assertRaises(pilot.PilotError):
            self.run_pilot()
        self.assertEqual(before, pilot.digest(self.source))
        with GraphStore(self.output / "atlas-pilot.sqlite")._transaction() as conn:
            self.assertEqual(original, pilot.snapshot(conn))
        self.assertFalse((self.output / "results/summary.json").exists())

    @unittest.skipUnless(all(find_spec(name) for name in ("mcp", "jsonschema", "tiktoken")), "MCP extra required")
    def test_real_mcp_on_copy_only_with_cross_family_negatives(self):
        summary = self.run_pilot()
        self.assertEqual(summary["source_index_sha256"], pilot.digest(self.source))
        self.assertEqual((2, 4, 2), (summary["pilot_work_nodes"], summary["pilot_membership_edges"],
                                      summary["pilot_version_edges"]))
        self.assertEqual({t: v["added"] for t, v in summary["table_changes"].items()},
                         {"nodes": 2, "edges": 6, "config": 0, "directories": 0, "files": 0, "locations": 0})
        self.assertEqual(summary["query_log_rows"], 10)
        self.assertEqual([f["inner_path"] for f in summary["families"]], ["src/甲.py", "docs/甲.py"])
        self.assertEqual((self.output / "provenance/manifest.json").read_bytes(), self.manifest.read_bytes())
        calls = json.loads((self.output / "results/calls.json").read_text(encoding="utf-8"))
        empty = [c for c in calls if c["result"]["meta"]["status"] == "empty"]
        self.assertEqual(len(empty), 2)
        for call in empty:
            self.assertEqual(call["arguments"]["rel_types"], ["NEXT_VERSION"])
            self.assertEqual(call["result"]["hits"], [])
            self.assertIs(call["result"]["meta"]["has_more"], False)
        with GraphStore(self.output / "atlas-pilot.sqlite")._transaction() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM edges WHERE rel='IN_PROJECT'").fetchone()[0], 1)

    def test_reject_existing_output_and_new_directory_inside_corpus(self):
        self.output.mkdir()
        marker = self.output / "existing.txt"
        marker.write_bytes(b"keep")
        with self.assertRaises(pilot.PilotError):
            self.run_pilot()
        self.assertEqual(list(self.output.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")
        self.output = self.corpus / "new-output"
        with self.assertRaises(pilot.PilotError):
            self.run_pilot()
        self.assertFalse(self.output.exists())

    def test_reject_source_sidecars_and_physical_corpus_alias(self):
        for suffix in ("-shm", "-wal", "-journal"):
            reserved = self.source.with_name(self.source.name + suffix)
            self.output = reserved / "new-output"
            with self.assertRaises(pilot.PilotError):
                self.run_pilot()
            self.assertFalse(reserved.exists())
        # Simulate a filesystem spelling equivalence beyond Path's lexical comparison.
        alias = self.base / "different-spelling"
        alias.mkdir()
        self.output = alias / "new-output"
        samefile = Path.samefile
        def identical(path, other):
            return (path == alias and other == self.corpus) or samefile(path, other)
        with patch.object(Path, "samefile", identical), self.assertRaises(pilot.PilotError):
            self.run_pilot()
        self.assertFalse(self.output.exists())

    def test_duplicate_json_keys_rejected_before_creating_output(self):
        for path in (self.cfg, self.manifest):
            previous = path.read_bytes()
            path.write_bytes(b'{"x":1,"x":2}')
            with self.assertRaisesRegex(pilot.PilotError, "Duplicate"):
                self.run_pilot()
            self.assertFalse(self.output.exists())
            path.write_bytes(previous)

    def test_reject_tampered_hash_before_writing_edges(self):
        self.prior["samples"][0]["later"]["sha256"] = "0" * 64
        self.manifest.write_text(json.dumps(self.prior), encoding="utf-8")
        self.assert_rejected_before_graph_write()

    def test_reject_existing_active_membership(self):
        endpoint = self.prior["samples"][0]["earlier"]["file_id"]
        self.store.apply_graph(nodes=[{"id": "w:000000000001", "type": "work", "name": "existing work"}],
                               edges=[self.edge(endpoint, "IN_WORK", "w:000000000001")])
        self.assert_rejected_before_graph_write()

    def test_reject_exact_inactive_version_key_and_preserve_its_evidence(self):
        pair = self.prior["samples"][0]
        old, new = pair["earlier"]["file_id"], pair["later"]["file_id"]
        self.store.apply_graph(edges=[self.edge(old, "NEXT_VERSION", new)])
        self.store.apply_graph(invalidate=[(old, "NEXT_VERSION", new)])
        self.assert_rejected_before_graph_write()


if __name__ == "__main__":
    unittest.main()
