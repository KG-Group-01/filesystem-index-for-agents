"""W3 graph transactions and queries over a synthetic, already-indexed corpus."""

from contextlib import closing, ExitStack, nullcontext
from hashlib import sha1
from itertools import permutations
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


# W3's original scanner imports POSIX flags unconditionally. This shim allows
# testing only the graph API on Windows; the fixture never opens or scans files.
with ExitStack() as import_scope:
    if os.name == "nt":
        import_scope.enter_context(patch.dict(sys.modules))
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
            if not hasattr(os, flag):
                import_scope.enter_context(patch.object(os, flag, 0, create=True))
    from atlas import database, GraphStore, relations
    from atlas.contract import directory_id


def version_edge(src, dst, *, automatic=False):
    detail = relations.EVIDENCE_PREFIX + "test filename ranking" if automatic else "verified by editor"
    return {
        "src": src, "rel": "NEXT_VERSION", "dst": dst,
        "confidence": 0.85 if automatic else 1.0,
        "evidence": [{"kind": "filename" if automatic else "manual", "refs": [src, dst], "detail": detail}],
    }


class VersionRebuildTests(unittest.TestCase):
    def setUp(self):
        db_path = Path(self.enterContext(TemporaryDirectory())).resolve() / "graph.sqlite"
        db_path.touch()
        visible = {}
        self.files = []
        with closing(database.connect(db_path)) as db, db:
            db.executescript(database.SCHEMA)
            db.execute("INSERT INTO config(root,device,inode,excludes) VALUES ('.',1,1,'[]')")
            root = directory_id(".")
            folder = directory_id("drafts")
            for inode, (node, path, parent) in enumerate(((root, ".", None), (folder, "drafts", root)), 1):
                db.execute("INSERT INTO nodes(id,type) VALUES (?, 'directory')", (node,))
                db.execute("INSERT INTO directories VALUES (?,?,?,1,?,1,1)", (node, path, parent, inode))
                visible[path] = SimpleNamespace(st_mode=stat.S_IFDIR, st_dev=1, st_ino=inode)
            names = ("report_v1.md", "report_v2.md", "meeting.md", "memo.md", "handout.md")
            for inode, name in enumerate(names, 3):
                path = "drafts/" + name
                digest = sha1(name.encode("ascii")).hexdigest()
                file_id = "f:" + digest[:16]
                self.files.append(file_id)
                db.execute("INSERT INTO nodes(id,type) VALUES (?, 'file')", (file_id,))
                db.execute("INSERT INTO files VALUES (?,?)", (file_id, digest))
                db.execute("INSERT INTO locations VALUES (?,?,?,1,?,?,100,100,1,1)",
                           (path, file_id, folder, inode, len(name)))
                visible[path] = SimpleNamespace(st_mode=stat.S_IFREG, st_dev=1, st_ino=inode,
                                                st_size=len(name), st_mtime_ns=100, st_ctime_ns=100)
        self.store = GraphStore(db_path)
        self.store.scope = SimpleNamespace(open_root=lambda: nullcontext(None),
                                           lstat=lambda root, path: visible[path])

    def version_edges(self):
        return self.store.query(self.files, ["NEXT_VERSION"], hops=1)["edges"]

    def assert_conflicts(self, result, rejected):
        conflicts = [item for item in result["candidates"] if item["type"] == "version_conflict"]
        self.assertCountEqual([item["edge"] for item in conflicts], rejected)
        for item in conflicts:
            self.assertEqual(item["reason"], "directed_cycle")

    def test_rebuild_preserves_manual_reversal_and_reports_original_proposal(self):
        old, new = self.files[:2]
        graph = relations.build_graph(self.store.iter_files())
        proposal, = [e for e in graph["edges"] if e["rel"] == "NEXT_VERSION"]
        self.assertEqual((proposal["src"], proposal["dst"]), (old, new))
        relations.rebuild(self.store)
        manual = version_edge(new, old)
        self.store.apply_graph(edges=[manual], invalidate=[(old, "NEXT_VERSION", new)])
        self.assertEqual(self.version_edges(), [manual])

        result = relations.rebuild(self.store)
        self.assertEqual(self.version_edges(), [manual])
        self.assert_conflicts(result, [proposal])
        self.assertEqual(result["edges"], len(graph["edges"]) - 1)
        for candidate in graph["candidates"]:
            self.assertIn(candidate, result["candidates"])
        rebuilt = self.store.export()
        self.assertEqual(relations.rebuild(self.store), result)
        self.assertEqual(self.store.export(), rebuilt)

    def test_longer_manual_path_blocks_only_the_proposal_that_closes_it(self):
        a, b, c, x, y = self.files
        manual = [version_edge(b, c), version_edge(c, a)]
        self.store.apply_graph(edges=manual)
        blocked = version_edge(a, b, automatic=True)
        accepted = version_edge(x, y, automatic=True)
        result = self.store.apply_graph(edges=[blocked, accepted], replace_evidence_prefix=relations.EVIDENCE_PREFIX)
        self.assertCountEqual(self.version_edges(), [*manual, accepted])
        self.assertEqual(result["edges"], 1)
        self.assert_conflicts(result, [blocked])
        self.assertEqual(self.store.stats()["conflict_edges"], 0)

    def test_cycle_in_a_batch_rejects_every_cyclic_proposal_in_every_order(self):
        a, b, c, x, y = self.files
        cycle = [version_edge(s, t, automatic=True) for s, t in ((a, b), (b, c), (c, a))]
        independent = version_edge(x, y, automatic=True)
        for order in permutations(cycle):
            with self.subTest(order=[(e["src"], e["dst"]) for e in order]):
                result = self.store.apply_graph(edges=[*order, independent],
                                                replace_evidence_prefix=relations.EVIDENCE_PREFIX)
                self.assertEqual(self.version_edges(), [independent])
                self.assert_conflicts(result, cycle)
                self.assertEqual(result["edges"], 1)

    def test_same_direction_keeps_manual_evidence_and_counts_only_written_edges(self):
        old, new = self.files[:2]
        manual = version_edge(old, new)
        self.store.apply_graph(edges=[manual])
        graph = relations.build_graph(self.store.iter_files())
        result = relations.rebuild(self.store)
        self.assertEqual(self.version_edges(), [manual])
        self.assert_conflicts(result, [])
        self.assertEqual(result["edges"], len(graph["edges"]) - 1)

    def test_inactive_evidence_reference_cannot_block_current_version_proposal(self):
        old, new, witness = self.files[:3]
        manual = version_edge(new, old)
        manual["evidence"][0]["refs"].append(witness)
        self.store.apply_graph(edges=[manual])
        self.assertEqual(self.version_edges(), [manual])
        # The latest completed scan has expired every location of the witness.
        with closing(database.connect(self.store.path)) as db, db:
            db.execute("UPDATE locations SET active=0 WHERE file_id=?", (witness,))
        self.assertEqual(self.version_edges(), [])
        graph = relations.build_graph(self.store.iter_files())
        proposal, = [e for e in graph["edges"] if e["rel"] == "NEXT_VERSION"]
        result = relations.rebuild(self.store)
        self.assertEqual(self.version_edges(), [proposal])
        self.assert_conflicts(result, [])
        self.assertEqual(result["edges"], len(graph["edges"]))
        self.assertEqual(self.store.stats()["conflict_edges"], 0)

    def test_invalid_proposal_rolls_back_nodes_withdrawals_and_writes(self):
        a, b, c, x, y = self.files
        retained = [version_edge(b, a), version_edge(c, x)]
        prior_automatic = version_edge(x, y, automatic=True)
        self.store.apply_graph(edges=retained)
        self.store.apply_graph(edges=[prior_automatic], replace_evidence_prefix=relations.EVIDENCE_PREFIX)
        before = self.store.export()
        extra = {"id": "c:0099", "type": "file_class", "name": "rollback test"}
        valid = version_edge(x, b, automatic=True)
        # Check validation both when a cycle would reject this edge and when
        # a previously stored manual edge would protect the same direction.
        for src, dst in ((a, b), (b, a)):
            bad = version_edge(src, dst, automatic=True)
            bad["confidence"] = 2.0
            with self.subTest(src=src):
                with self.assertRaises(ValueError):
                    self.store.apply_graph(nodes=[extra], edges=[valid, bad],
                                           invalidate=[(c, "NEXT_VERSION", x)],
                                           replace_evidence_prefix=relations.EVIDENCE_PREFIX)
                self.assertEqual(self.store.export(), before)
                self.assertEqual(self.store.query([extra["id"]], hops=0)["nodes"], [])

    def test_existing_manual_cycle_is_preserved_and_counted(self):
        a, b, c, x, y = self.files
        cycle = [version_edge(s, t) for s, t in ((a, b), (b, c), (c, a))]
        self.store.apply_graph(edges=cycle)
        accepted = version_edge(x, y, automatic=True)
        result = self.store.apply_graph(edges=[accepted, accepted], replace_evidence_prefix=relations.EVIDENCE_PREFIX)
        self.assertCountEqual(self.version_edges(), [*cycle, accepted])
        self.assert_conflicts(result, [])
        self.assertEqual(result["edges"], 1)
        stats = self.store.stats()
        self.assertEqual(stats["conflict_edges"], 3)
        self.assertEqual(stats["semantic_edges"], 4)
        self.assertEqual(stats["conflict_edge_rate"], 3 / 4)
        relations.rebuild(self.store)
        self.assertCountEqual(self.version_edges(), cycle)
        self.assertEqual(self.store.stats()["conflict_edges"], 3)
