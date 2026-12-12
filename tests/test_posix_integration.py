"""End-to-end checks for a checkout containing both the W2 and W3 changes."""

from hashlib import sha1
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if os.name == "posix":
    from atlas import GraphStore, ScopeError, StaleGenerationError
    from atlas.relations import EVIDENCE_PREFIX, rebuild


@unittest.skipUnless(os.name == "posix", "requires native POSIX filesystem operations")
class PosixIntegrationTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "corpus"
        self.root.mkdir()
        self.db = base / "atlas.sqlite"
        self.store = GraphStore.create(self.db, self.root)

    def write_file(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_scan_build_reopen_query_export_and_read(self):
        first, second = "drafts/report_v1.md", "final/report_v2.md"
        self.write_file(first, b"first draft")
        self.write_file(second, b"final text")
        self.assertEqual(self.store.scan()["files"], 2)
        built = rebuild(self.store, {".": "Course project"})
        self.assertGreater(built["edges"], 0)

        reader = GraphStore(self.db)
        old_id, new_id = reader.locate(first), reader.locate(second)
        self.assertEqual(old_id, "f:" + sha1(b"first draft").hexdigest()[:16])
        self.assertEqual(new_id, "f:" + sha1(b"final text").hexdigest()[:16])
        version, = reader.query([old_id], ["NEXT_VERSION"], 1, current_only=True)["edges"]
        self.assertEqual((version["src"], version["dst"]), (old_id, new_id))
        self.assertTrue(version["evidence"])
        graph = reader.export(current_only=True)
        self.assertIn(version, graph["edges"])
        project, = [n for n in graph["nodes"] if n["type"] == "project"]
        self.assertEqual((project["name"], project["props"]["root"]), ("Course project", "."))
        with reader.open_file(second) as stream:
            self.assertEqual(stream.read(), b"final text")

    def test_content_change_rescan_and_stale_build(self):
        first, second = "report_v1.md", "report_v2.md"
        first_path = self.write_file(first, b"same")
        second_path = self.write_file(second, b"same")
        self.store.scan()
        original = self.store.file_snapshot()
        self.assertEqual({row["path"] for row in original["files"]}, {first, second})
        old_id = self.store.locate(first)
        self.assertIsNotNone(old_id)
        self.assertEqual(self.store.locate(second), old_id)
        built = rebuild(self.store, {".": "Course"})
        ambiguous = [c for c in built["candidates"] if c["type"] == "version_order"]
        self.assertCountEqual([tuple(c["rank"]) for c in ambiguous], [(1,), (2,)])
        self.assertTrue(all(c["work_id"] is None for c in ambiguous))

        second_path.write_bytes(b"changed version two")
        self.assertIsNone(self.store.locate(second))
        with self.assertRaises(ScopeError):
            self.store.open_file(second)
        writer = GraphStore(self.db)
        writer.scan()
        self.assertGreater(writer.file_snapshot()["generation"], original["generation"])
        rebuild(writer, {".": "Course"})
        new_id = writer.locate(second)
        self.assertEqual(new_id, "f:" + sha1(b"changed version two").hexdigest()[:16])
        before = writer.export(current_only=True)
        versions = [(e["src"], e["dst"]) for e in before["edges"] if e["rel"] == "NEXT_VERSION"]
        self.assertEqual(versions, [(old_id, new_id)])
        with self.assertRaises(StaleGenerationError):
            self.store.apply_graph(replace_evidence_prefix=EVIDENCE_PREFIX,
                                   expected_generation=original["generation"])
        self.assertEqual(self.store.export(current_only=True), before)

        project, = [n for n in before["nodes"] if n["type"] == "project"]
        first_path.unlink()
        second_path.unlink()
        seeds = [project["id"]]
        self.assertEqual(self.store.query(seeds, hops=0, current_only=True)["nodes"], [])
        self.assertEqual(self.store.query(seeds, hops=0)["nodes"], [project])


if __name__ == "__main__":
    unittest.main()
