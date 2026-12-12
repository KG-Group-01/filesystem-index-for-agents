"""Current versus historical semantics on a real SQLite graph with fixture file metadata."""

from contextlib import closing, ExitStack, redirect_stdout
from io import StringIO
import json
import os
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import test_version_rebuild as indexed
else:
    import test_version_rebuild as indexed

with ExitStack() as import_scope:
    if os.name == "nt":
        import_scope.enter_context(patch.dict(sys.modules))
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
            if not hasattr(os, flag):
                import_scope.enter_context(patch.object(os, flag, 0, create=True))
    from atlas import cli


WORK, PROJECT, CLASS, SESSION = "w:000000000001", "p:00000002", "c:0003", "s:000004"
TYPES = {WORK: "work", PROJECT: "project", CLASS: "file_class", SESSION: "session"}


def edge(src, rel, dst, *additional_refs):
    return {"src": src, "rel": rel, "dst": dst, "confidence": 1.0,
            "evidence": [{"kind": "manual", "refs": [src, dst, *additional_refs], "detail": "reviewed"}]}


def ids(graph):
    return {n["id"] for n in graph["nodes"]}


class CurrentViewTests(unittest.TestCase):
    def setUp(self):
        indexed.VersionRebuildTests.setUp(self)

    def add(self, *node_ids, edges=()):
        nodes = [{"id": key, "type": TYPES[key], "name": TYPES[key]} for key in node_ids]
        self.store.apply_graph(nodes=nodes, edges=edges)

    def current(self, *node_ids):
        return ids(self.store.query(node_ids, hops=0, current_only=True))

    def test_empty_rescan_and_rebuild_preserve_semantic_history_only_in_default_view(self):
        indexed.relations.rebuild(self.store, {"drafts": "Editorial project"})
        live = self.store.export()
        semantic = {n["id"] for n in live["nodes"] if n["type"] in ("work", "project", "file_class")}
        self.assertEqual({n["type"] for n in live["nodes"] if n["id"] in semantic},
                         {"work", "project", "file_class"})
        self.assertEqual(self.store.export(current_only=True), live)
        with closing(indexed.database.connect(self.store.path)) as db, db:
            db.execute("UPDATE locations SET active=0")
            db.execute("UPDATE directories SET active=0 WHERE path<>'.'")
            db.execute("UPDATE config SET generation=generation+1")
        indexed.relations.rebuild(self.store)
        history = self.store.export()
        self.assertTrue(semantic <= ids(history))
        self.assertEqual(self.store.export(current_only=False), history)
        self.assertEqual(ids(self.store.query(semantic, None, 0)), semantic)
        self.assertEqual(self.current(*semantic), set())
        fresh = self.store.export(current_only=True)
        self.assertEqual(ids(fresh), {indexed.directory_id(".")})
        self.assertEqual(fresh["edges"], [])

    def test_unscanned_member_disappearance_changes_current_view(self):
        a = self.files[0]
        self.add(PROJECT, edges=[edge(a, "IN_PROJECT", PROJECT)])
        path = self.store.path.parent / "member-on-disk"
        path.write_bytes(b"available")
        fixture_stat = self.store.scope.lstat

        def lstat(root, relative):
            if relative == "drafts/report_v1.md":
                path.stat()  # Real unlink below, retaining the synthetic indexed signature.
            return fixture_stat(root, relative)

        with patch.object(self.store.scope, "lstat", lstat):
            self.assertEqual(self.current(a, PROJECT), {a, PROJECT})
            path.unlink()
            self.assertEqual(self.current(a, PROJECT), set())
            self.assertEqual(ids(self.store.query([PROJECT], hops=0)), {PROJECT})
        with closing(indexed.database.connect(self.store.path)) as db:
            self.assertEqual(db.execute("SELECT active FROM locations WHERE file_id=?", (a,)).fetchone()[0], 1)

    def test_partial_membership_alias_and_restoration(self):
        a, b = self.files[:2]
        self.add(PROJECT, edges=[edge(a, "IN_PROJECT", PROJECT), edge(b, "IN_PROJECT", PROJECT)])
        alias = "drafts/report-copy.md"
        with closing(indexed.database.connect(self.store.path)) as db, db:
            db.execute("""INSERT INTO locations
                SELECT ?,file_id,dir_id,device,inode,size,mtime_ns,ctime_ns,generation,active
                FROM locations WHERE file_id=?""", (alias, a))
        native_stat = self.store.scope.lstat
        self.store.scope.lstat = lambda root, p: native_stat(root, "drafts/report_v1.md" if p == alias else p)
        with closing(indexed.database.connect(self.store.path)) as db:
            with db:
                db.execute("UPDATE locations SET active=0 WHERE file_id=?", (b,))
                db.execute("UPDATE locations SET active=0 WHERE path='drafts/report_v1.md'")
            self.assertEqual(self.current(PROJECT, a, b), {PROJECT, a})
            with db:
                db.execute("UPDATE locations SET active=0 WHERE path=?", (alias,))
            self.assertEqual(self.current(PROJECT, a, b), set())
            with db:
                db.execute("UPDATE locations SET active=1 WHERE file_id=?", (b,))
            self.assertEqual(self.current(PROJECT, a, b), {PROJECT, b})

    def test_work_must_have_a_live_file_to_support_project_or_class(self):
        a = self.files[0]
        memberships = [edge(WORK, "IN_PROJECT", PROJECT), edge(WORK, "IN_CLASS", CLASS)]
        self.add(WORK, PROJECT, CLASS, edges=memberships)
        self.assertEqual(self.current(WORK, PROJECT, CLASS), set())
        self.store.apply_graph(edges=[edge(a, "IN_WORK", WORK)])
        self.assertEqual(self.current(WORK, PROJECT, CLASS), {WORK, PROJECT, CLASS})
        result = self.store.query([PROJECT], ["IN_PROJECT"], 1, current_only=True)
        self.assertEqual(ids(result), {PROJECT, WORK})
        self.assertEqual(result["edges"], [memberships[0]])
        self.store.apply_graph(invalidate=[(a, "IN_WORK", WORK)])
        self.assertEqual(self.current(WORK, PROJECT, CLASS), set())

    def test_cross_referenced_memberships_require_an_independent_source(self):
        a, b, c = self.files[:3]
        mutually_dependent = [edge(a, "IN_PROJECT", PROJECT, CLASS), edge(b, "IN_CLASS", CLASS, PROJECT)]
        self.add(PROJECT, CLASS, edges=mutually_dependent)
        self.assertEqual(self.current(PROJECT, CLASS), set())
        self.assertTrue({PROJECT, CLASS} <= ids(self.store.export()))
        independent = edge(c, "IN_CLASS", CLASS)
        self.store.apply_graph(edges=[independent])
        self.assertEqual(self.current(PROJECT, CLASS), {PROJECT, CLASS})
        exported = self.store.export(current_only=True)
        for relationship in [*mutually_dependent, independent]:
            self.assertIn(relationship, exported["edges"])
        self.store.apply_graph(invalidate=[(c, "IN_CLASS", CLASS)])
        self.assertEqual(self.current(PROJECT, CLASS), set())

    def test_current_endpoints_do_not_make_an_unsupported_edge_visible(self):
        a, b, c = self.files[:3]
        unsupported = edge(a, "IN_PROJECT", PROJECT, CLASS)
        nonmembership = edge(a, "REFERENCES", b, CLASS)
        grounded = edge(c, "IN_PROJECT", PROJECT)
        self.add(PROJECT, CLASS, edges=[unsupported, nonmembership, grounded])
        old = self.store.export()
        self.assertIn(unsupported, old["edges"])
        self.assertIn(nonmembership, old["edges"])
        current = self.store.export(current_only=True)
        self.assertTrue({a, b, c, PROJECT} <= ids(current))
        self.assertNotIn(CLASS, ids(current))
        self.assertIn(grounded, current["edges"])
        self.assertNotIn(unsupported, current["edges"])
        self.assertNotIn(nonmembership, current["edges"])
        for link in current["edges"]:
            self.assertTrue({link["src"], link["dst"]} <= ids(current))
        self.assertEqual(self.store.query([a], ["REFERENCES"], 1, current_only=True)["edges"], [])

    def test_lost_file_or_directory_witness_breaks_membership_evidence(self):
        a, witness = self.files[:2]
        witness_dir = indexed.directory_id("evidence")
        with closing(indexed.database.connect(self.store.path)) as db, db:
            db.execute("INSERT INTO nodes(id,type) VALUES (?, 'directory')", (witness_dir,))
            db.execute("INSERT INTO directories VALUES (?,?,?,1,77,1,1)",
                       (witness_dir, "evidence", indexed.directory_id(".")))
        fixture_stat = self.store.scope.lstat
        absent = set()

        def lstat(root, path):
            if path in absent:
                raise FileNotFoundError(path)
            if path == "evidence":
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_dev=1, st_ino=77)
            return fixture_stat(root, path)

        membership = edge(a, "IN_PROJECT", PROJECT, witness)
        membership["evidence"].append({"kind": "manual", "refs": [witness_dir], "detail": "directory evidence"})
        self.add(PROJECT, edges=[membership])
        with patch.object(self.store.scope, "lstat", lstat):
            for missing in (None, "drafts/report_v2.md", "evidence"):
                with self.subTest(missing=missing):
                    absent.clear()
                    if missing:
                        absent.add(missing)
                    self.assertEqual(self.current(PROJECT), set() if missing else {PROJECT})

    def test_active_seed_does_not_depend_on_traversal_filter_or_hops(self):
        a = self.files[0]
        self.add(WORK, SESSION, edges=[edge(a, "IN_WORK", WORK)])
        root = indexed.directory_id(".")
        for hops, relations in ((0, None), (1, []), (2, ["REFERENCES"])):
            with self.subTest(hops=hops, relations=relations):
                graph = self.store.query([WORK, WORK, SESSION, root], relations, hops, current_only=True)
                self.assertEqual(ids(graph), {WORK, SESSION, root})
                self.assertEqual(len(graph["nodes"]), 3)
                self.assertEqual(graph["edges"], [])
        self.assertEqual(self.store.query([], current_only=True), {"nodes": [], "edges": []})

    def test_current_reads_are_read_only_and_default_output_is_unchanged(self):
        def rows():
            with closing(indexed.database.connect(self.store.path, "ro")) as db:
                return list(db.iterdump())
        self.add(PROJECT)
        before = rows()
        history, stats = self.store.export(), self.store.stats()
        self.assertIn(PROJECT, ids(history))
        self.assertNotIn(PROJECT, ids(self.store.export(current_only=True)))
        self.assertEqual(self.current(PROJECT), set())
        self.assertEqual(self.store.query([PROJECT], None, 0), self.store.query([PROJECT], None, 0, current_only=False))
        self.assertEqual(rows(), before)
        self.assertEqual(self.store.stats(), stats)
        self.assertEqual(self.store.export(), history)

    def test_only_booleans_are_accepted_and_option_is_keyword_only(self):
        for value in (0, 1, None, "false"):
            for method, args in ((self.store.query, ([],)), (self.store.export, ())):
                with self.subTest(method=method.__name__, value=value), self.assertRaises((TypeError, ValueError)):
                    method(*args, current_only=value)
        with self.assertRaises(TypeError):
            self.store.query([], None, 0, True)
        with self.assertRaises(TypeError):
            self.store.export(True)

    def test_cli_preserves_the_default_and_selects_the_current_view(self):
        def run(args):
            output = StringIO()
            # Keep the SQLite store and the graph logic real while supplying the
            # same synthetic lstat data to the CLI as to the Python entry points.
            with patch.object(cli, "GraphStore", return_value=self.store), redirect_stdout(output):
                self.assertEqual(cli.main(args), 0)
            return json.loads(output.getvalue())
        self.add(PROJECT)
        for command, extra in (("export", []), ("query", ["--hops", "0", PROJECT])):
            args = [command, "--db", str(self.store.path)]
            with self.subTest(command=command):
                self.assertIn(PROJECT, ids(run(args + extra)))
                self.assertNotIn(PROJECT, ids(run(args + ["--current-only"] + extra)))
