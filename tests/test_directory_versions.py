"""Directory labels can propose an order only for independently verified file pairs."""

from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import atlas
from atlas import GraphStore
from atlas.directory_versions import collect_directory_candidates, validate_config


ROOT = "demo/matplotlib"
OLD, NEW = "3.8.0", "3.11.1"
FIRST, SECOND, THIRD = "src/甲/曲线.py", "src/乙/曲线.py", "docs/说明.txt"


def location(version, inner):
    return f"{ROOT}/{version}/{inner}"


def config(*paths):
    return {"schema": "atlas-directory-version-scope-v1", "root": ROOT,
            "versions": [NEW, OLD], "paths": list(paths)}


class DirectoryVersionTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.corpus = self.base / "corpus"
        self.index = self.base / "atlas.sqlite"
        for version in (OLD, NEW):
            for inner in (FIRST, SECOND, THIRD, "other/unlisted.py"):
                self.write(location(version, inner), f"{inner} version {version}\n".encode("utf-8"))
        self.store = GraphStore.create(self.index, self.corpus)
        self.store.scan()

    def write(self, relative, body):
        target = self.corpus / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        return target

    def collect(self, *paths, **options):
        return collect_directory_candidates(self.store, config(*paths), **options)

    @contextmanager
    def after_first_read_transaction(self, action):
        original = self.store._transaction
        fired = False

        @contextmanager
        def transaction(write=False):
            nonlocal fired
            with original(write=write) as db:
                yield db
            if not write and not fired:
                fired = True
                action()

        with patch.object(self.store, "_transaction", transaction):
            yield
        self.assertTrue(fired)

    def assign_foreign_project(self, member):
        project = "p:ab000001"
        self.store.apply_graph(nodes=[{"id": project, "type": "project", "name": "other project",
                                       "props": {"root": "unrelated/project"}}],
                               edges=[{"src": member, "rel": "IN_PROJECT", "dst": project, "confidence": 1.0,
                                       "evidence": [{"kind": "manual", "refs": [member, project]}]}])

    def cli(self, configuration, *arguments):
        document = self.base / "候选配置.json"
        text = configuration if isinstance(configuration, str) else json.dumps(configuration, ensure_ascii=False)
        document.write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-B", "-m", "atlas", "version-candidates", "--db", str(self.index),
             "--config", str(document), *arguments],
            cwd=Path(atlas.__file__).resolve().parent.parent, capture_output=True, timeout=30,
            env={**os.environ, "PYTHONIOENCODING": "ascii"},
        )

    def test_whitelist_uses_complete_inner_paths_numeric_ranks_and_live_sha256(self):
        # This pre-existing edge also detects a destructive report implementation.
        member = self.store.locate(location(OLD, FIRST))
        group = "c:0001"
        self.store.apply_graph(nodes=[{"id": group, "type": "file_class", "name": "sample class"}],
                               edges=[{"src": member, "rel": "IN_CLASS", "dst": group, "confidence": 1.0,
                                       "evidence": [{"kind": "extension", "refs": [member, group]}]}])
        before = self.index.read_bytes()
        graph = self.store.export()
        report = self.collect(THIRD, SECOND, FIRST)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["versions"], [OLD, NEW])
        self.assertEqual(report["scan_generation"], 1)
        self.assertEqual(report["graph_edges_written"], 0)
        self.assertIs(report["project_configuration_applied"], False)
        self.assertEqual(report["summary"]["candidate"], 3)
        self.assertCountEqual([item["inner_path"] for item in report["candidates"]], [FIRST, SECOND, THIRD])
        for candidate in report["candidates"]:
            self.assertEqual(candidate["status"], "candidate")
            older, newer = candidate["observations"]
            self.assertLess(older["rank"], newer["rank"])
            self.assertEqual([older["version"], newer["version"]], [OLD, NEW])
            for observed in (older, newer):
                relative = location(observed["version"], candidate["inner_path"])
                contents = (self.corpus / relative).read_bytes()
                self.assertEqual((observed["status"], observed["path"], observed["file_id"]),
                                 ("verified", relative, self.store.locate(relative)))
                self.assertEqual((observed["size"], observed["sha256"]), (len(contents), sha256(contents).hexdigest()))
            self.assertEqual(candidate["proposed_order"],
                             {"older_file_id": older["file_id"], "newer_file_id": newer["file_id"]})
        self.assertEqual(self.store.export(), graph)
        self.assertEqual(self.index.read_bytes(), before)

    def test_equal_bytes_at_both_versions_do_not_produce_a_self_edge(self):
        contents = (self.corpus / location(OLD, FIRST)).read_bytes()
        self.write(location(NEW, FIRST), contents)
        self.store.scan()
        report = self.collect(FIRST)
        candidate, = report["candidates"]
        self.assertEqual((report["status"], candidate["status"]), ("ok", "ambiguous"))
        self.assertIn("same_content", candidate["reasons"])
        older, newer = candidate["observations"]
        self.assertEqual(older["sha256"], newer["sha256"])
        self.assertEqual(older["file_id"], newer["file_id"])
        self.assertNotIn("proposed_order", candidate)

    def test_aliases_in_other_families_versions_or_outside_the_configured_root_block_order(self):
        aliases = {FIRST: location(OLD, "elsewhere/曲线.py"),
                   SECOND: location("4.0.0", SECOND),
                   THIRD: "other-project/archive.txt"}
        for inner, alias in aliases.items():
            self.write(alias, (self.corpus / location(OLD, inner)).read_bytes())
        self.store.scan()
        report = self.collect(*aliases)
        self.assertEqual(report["summary"]["ambiguous"], 3)
        for candidate in report["candidates"]:
            self.assertIn("content_alias_conflict", candidate["reasons"])
            self.assertIn(aliases[candidate["inner_path"]], candidate["observations"][0]["aliases"])
            self.assertNotIn("proposed_order", candidate)

    def test_deleted_extra_alias_remains_ambiguous_until_rescanned(self):
        alias = self.write("elsewhere/deleted.txt", (self.corpus / location(NEW, FIRST)).read_bytes())
        self.store.scan()
        alias.unlink()
        before, = self.collect(FIRST)["candidates"]
        self.assertIn("content_alias_conflict", before["reasons"])
        self.assertNotIn("proposed_order", before)
        self.store.scan()
        after, = self.collect(FIRST)["candidates"]
        self.assertEqual(after["status"], "candidate")
        self.assertIn("proposed_order", after)

    def test_nested_marker_affects_its_own_subtree_without_running_a_graph_build(self):
        nested = location(OLD, "src/甲")
        self.write(f"{nested}/package.json", b"{}")
        self.store.scan()
        report = self.collect(FIRST, SECOND)
        by_path = {c["inner_path"]: c for c in report["candidates"]}
        conflict = by_path[FIRST]
        self.assertIn("project_boundary_conflict", conflict["reasons"])
        self.assertIn(nested, conflict["observations"][0]["project_roots"])
        self.assertNotIn("proposed_order", conflict)
        self.assertEqual(by_path[SECOND]["status"], "candidate")

    def test_preexisting_project_edge_can_conflict_without_a_marker(self):
        self.assign_foreign_project(self.store.locate(location(OLD, FIRST)))
        candidate, = self.collect(FIRST)["candidates"]
        self.assertEqual(candidate["status"], "ambiguous")
        self.assertIn("project_boundary_conflict", candidate["reasons"])
        self.assertNotIn("proposed_order", candidate)

    def test_foreign_project_membership_through_a_work_blocks_only_its_file_family(self):
        member, work = self.store.locate(location(NEW, SECOND)), "w:123456789abc"
        self.store.apply_graph(nodes=[{"id": work, "type": "work", "name": "existing work"}],
                               edges=[{"src": member, "rel": "IN_WORK", "dst": work, "confidence": 1.0,
                                       "evidence": [{"kind": "manual", "refs": [member, work]}]}])
        self.assign_foreign_project(work)
        by_path = {c["inner_path"]: c for c in self.collect(FIRST, SECOND)["candidates"]}
        self.assertEqual(by_path[FIRST]["status"], "candidate")
        conflict = by_path[SECOND]
        self.assertEqual(conflict["status"], "ambiguous")
        self.assertIn("project_boundary_conflict", conflict["reasons"])
        self.assertIn("unrelated/project", conflict["observations"][1]["project_roots"])
        self.assertNotIn("proposed_order", conflict)

    def test_absent_index_row_and_changed_or_deleted_indexed_files_stay_distinct(self):
        stale_id = self.store.locate(location(OLD, FIRST))
        (self.corpus / location(OLD, FIRST)).unlink()
        self.write(location(NEW, SECOND), b"changed after scan")
        unknown = "never-indexed.py"
        report = self.collect(FIRST, SECOND, unknown)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["summary"]["incomplete"], 3)
        by_path = {c["inner_path"]: c for c in report["candidates"]}
        deleted = by_path[FIRST]["observations"][0]
        modified = by_path[SECOND]["observations"][1]
        self.assertEqual((deleted["status"], deleted["file_id"]), ("unavailable", stale_id))
        self.assertEqual(modified["status"], "unavailable")
        self.assertIsNone(deleted["sha256"])
        self.assertIsNone(modified["sha256"])
        for obs in by_path[unknown]["observations"]:
            self.assertEqual(obs["status"], "missing")
            self.assertIsNone(obs["file_id"])
        self.assertTrue(all("proposed_order" not in c for c in report["candidates"]))

    def test_oversized_files_are_not_opened_or_partially_hashed(self):
        with patch.object(self.store.scope, "open_indexed_file", wraps=self.store.scope.open_indexed_file) as opened:
            report = self.collect(FIRST, max_file_bytes=1)
        opened.assert_not_called()
        candidate, = report["candidates"]
        self.assertEqual(report["status"], "incomplete")
        self.assertIn("byte_limit", candidate["reasons"])
        self.assertNotIn("proposed_order", candidate)
        for obs in candidate["observations"]:
            self.assertEqual(obs["status"], "byte_limit")
            self.assertIsNone(obs["sha256"])
            self.assertGreater(obs["size"], 1)
        for value in (False, 0, 16 * 1024 * 1024 + 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.collect(FIRST, max_file_bytes=value)

    def test_post_read_identity_change_discards_the_digest(self):
        # Windows denies concurrent writers while the read handle is open. Inject the
        # changed signature to make the same observation deterministic on all three OSes.
        original_stat = self.store.scope.stat_file
        checks = 0

        def changed_on_second_stat(stream):
            nonlocal checks
            info = original_stat(stream)
            checks += 1
            if checks != 2:
                return info
            return SimpleNamespace(st_mode=info.st_mode, st_dev=info.st_dev, st_ino=info.st_ino,
                                   st_size=info.st_size, st_mtime_ns=info.st_mtime_ns,
                                   st_ctime_ns=info.st_ctime_ns + 1)

        with patch.object(self.store.scope, "stat_file", side_effect=changed_on_second_stat):
            candidate, = self.collect(FIRST)["candidates"]
        self.assertGreaterEqual(checks, 2)
        self.assertEqual(candidate["status"], "incomplete")
        self.assertNotIn("proposed_order", candidate)
        self.assertTrue(any(o["status"] == "unavailable" and o["sha256"] is None for o in candidate["observations"]))

    def test_first_endpoint_replaced_while_second_endpoint_is_opened_withdraws_its_order(self):
        old, new = location(OLD, FIRST), location(NEW, FIRST)
        original_open = self.store.scope.open_indexed_file
        displaced = False

        def open_after_replacement(root_fd, path, *args, **kwargs):
            nonlocal displaced
            if path == new and not displaced:
                displaced = True
                # The old endpoint's read handle has closed even on Windows.
                (self.corpus / old).unlink()
                self.write(old, b"replacement after old endpoint was verified")
            return original_open(root_fd, path, *args, **kwargs)

        with patch.object(self.store.scope, "open_indexed_file", open_after_replacement):
            report = self.collect(FIRST)
        self.assertTrue(displaced)
        candidate, = report["candidates"]
        self.assertEqual((report["status"], candidate["status"]), ("incomplete", "incomplete"))
        self.assertEqual(candidate["observations"][0]["status"], "unavailable")
        self.assertIsNone(candidate["observations"][0]["sha256"])
        self.assertNotIn("proposed_order", candidate)

    def test_digest_disagreement_with_index_fails_closed_even_when_file_signature_is_current(self):
        member = self.store.locate(location(OLD, FIRST))
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute("UPDATE files SET digest=? WHERE id=?", ("0" * 40, member))
        candidate, = self.collect(FIRST)["candidates"]
        self.assertEqual(candidate["status"], "incomplete")
        self.assertEqual(candidate["observations"][0]["status"], "unavailable")
        self.assertNotIn("proposed_order", candidate)

    def test_rescan_after_the_snapshot_withdraws_every_proposed_order(self):
        with self.after_first_read_transaction(self.store.scan):
            report = self.collect(FIRST, SECOND)
        self.assertEqual((report["scan_generation"], report["status"]), (1, "incomplete"))
        self.assertEqual(self.store.file_snapshot()["generation"], 2)
        for candidate in report["candidates"]:
            self.assertIn("snapshot_changed", candidate["reasons"])
            self.assertNotIn("proposed_order", candidate)

    def test_same_generation_project_change_does_not_publish_an_outdated_order(self):
        member = self.store.locate(location(OLD, FIRST))
        with self.after_first_read_transaction(lambda: self.assign_foreign_project(member)):
            report = self.collect(FIRST)
        self.assertEqual(self.store.file_snapshot()["generation"], report["scan_generation"])
        self.assertEqual(report["status"], "incomplete")
        candidate, = report["candidates"]
        self.assertNotIn("proposed_order", candidate)

    def test_config_rejects_equal_numeric_ranks_scope_escapes_and_contradictory_paths(self):
        bad_fields = ({"versions": ["3.8", "3.8.0"]}, {"versions": [OLD, NEW, "4.0"]}, {"paths": []},
                      {"paths": ["../escape.py"]}, {"paths": ["/absolute"]}, {"root": "unknown/../pkg"},
                      {"exclude_prefixes": ["src/甲"]}, {"schema": "unrecognized"})
        for fields in bad_fields:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_config({**config(FIRST), **fields})

    def test_cli_pipe_roundtrips_unicode_and_ambiguity_is_a_successful_report(self):
        result = self.cli(config(FIRST))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout.decode("utf-8"))["candidates"][0]["inner_path"], FIRST)
        self.write(location(NEW, FIRST), (self.corpus / location(OLD, FIRST)).read_bytes())
        self.store.scan()
        ambiguous = self.cli(config(FIRST))
        self.assertEqual(ambiguous.returncode, 0, ambiguous.stderr)
        self.assertEqual(json.loads(ambiguous.stdout.decode("utf-8"))["candidates"][0]["status"], "ambiguous")

    def test_cli_incomplete_is_nonzero_and_still_returns_the_full_json_report(self):
        result = self.cli(config(FIRST), "--max-file-bytes", "1")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual((report["status"], report["graph_edges_written"]), ("incomplete", 0))
        self.assertEqual(report["candidates"][0]["inner_path"], FIRST)
        self.assertIn("byte_limit", report["candidates"][0]["reasons"])

    def test_cli_rejects_malformed_duplicate_and_oversize_configs_without_writing_index(self):
        valid = json.dumps(config(FIRST))
        duplicate = valid.replace('"root":', '"root":"alternate","root":', 1)
        before = self.index.read_bytes()
        for name, text in (("malformed", "{"), ("duplicate", duplicate), ("oversize", valid + " " * 65537),
                           ("excessive_nesting", "[" * 2000 + "]" * 2000)):
            with self.subTest(name=name):
                result = self.cli(text)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"atlas:", result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(self.index.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
