"""Real SQLite transactions over an indexed fixture, without a filesystem scan."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
import os
import sys
from threading import Event
import unittest
from unittest.mock import patch

if __package__:
    from . import test_version_rebuild as indexed_fixture
else:
    import test_version_rebuild as indexed_fixture

with ExitStack() as import_scope:
    if os.name == "nt":
        import_scope.enter_context(patch.dict(sys.modules))
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
            if not hasattr(os, flag):
                import_scope.enter_context(patch.object(os, flag, 0, create=True))
    from atlas import cli, database, relations, scanner, store


class GenerationConsistencyTests(unittest.TestCase):
    def setUp(self):
        # Reuse only the records and fake stat fixture. All API calls in this
        # suite use one module instance, including during Windows discovery.
        with patch.object(indexed_fixture, "GraphStore", store.GraphStore):
            indexed_fixture.VersionRebuildTests.setUp(self)
        with closing(database.connect(self.store.path)) as db, db:
            db.execute("UPDATE config SET generation=1")

    def commit_new_scan(self, removed):
        # Simulate the metadata transaction of a successful rescan; all remaining
        # file signatures still match the fixture's synthetic lstat results.
        with closing(database.connect(self.store.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE config SET generation=generation+1")
            db.executemany("UPDATE locations SET active=0 WHERE file_id=?", ((f,) for f in removed))
            db.execute("UPDATE locations SET generation=(SELECT generation FROM config) WHERE active=1")
            db.execute("UPDATE directories SET generation=(SELECT generation FROM config) WHERE active=1")

    def all_tables(self):
        with closing(database.connect(self.store.path, "ro")) as db:
            db.execute("BEGIN")
            tables = ("config", "nodes", "files", "directories", "locations", "edges")
            return {name: sorted(map(tuple, db.execute(f"SELECT * FROM {name}")), key=repr)
                    for name in tables}

    def assert_stale(self, error, expected, actual):
        self.assertIs(type(error), store.StaleGenerationError)
        self.assertEqual(error.expected_generation, expected)
        self.assertEqual(error.actual_generation, actual)

    def test_stale_rebuild_cannot_replace_a_newer_published_graph(self):
        old_roots = {"drafts": "Original project"}
        new_roots = {"drafts": "Current project"}
        ready, release = Event(), Event()
        original_build = relations.build_graph

        def pause_old_build(files, project_roots=None):
            graph = original_build(files, project_roots)
            if project_roots == old_roots:
                ready.set()
                if not release.wait(10):
                    raise AssertionError("old build was never released")
            return graph

        with patch.object(relations, "build_graph", pause_old_build), ThreadPoolExecutor(max_workers=1) as pool:
            old = pool.submit(relations.rebuild, self.store, old_roots)
            try:
                self.assertTrue(ready.wait(5), "old inference did not finish")
                self.commit_new_scan([self.files[0]])
                newer = store.GraphStore(self.store.path)
                newer.scope = self.store.scope
                published = relations.rebuild(newer, new_roots)
                self.assertGreater(published["edges"], 0)
                self.assertIn("Current project", [n["name"] for n in newer.export()["nodes"]])
                self.assertEqual(newer.query(self.files, ["NEXT_VERSION"], 1)["edges"], [])
                before = self.all_tables()
            finally:
                release.set()
            failure = None
            try:
                old.result(timeout=5)
            except ValueError as error:
                failure = error
        # The old implementation reaches the write and changes these actual
        # tables. This assertion also works on a checkout without the new API.
        after = self.all_tables()
        self.assertEqual([table for table in before if before[table] != after[table]], [])
        self.assertIsNotNone(failure, "a stale builder must report that it lost the race")
        self.assert_stale(failure, 1, 2)

    def test_snapshot_is_consistent_across_wal_commit_during_read(self):
        with closing(database.connect(self.store.path)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower(), "wal")
        first_row, continue_read = Event(), Event()
        original_connect = database.connect

        def observe_reader(path, mode="rw"):
            conn = original_connect(path, mode)
            if mode == "ro":
                original_factory = conn.row_factory

                def on_row(cursor, row):
                    if not first_row.is_set():
                        first_row.set()
                        if not continue_read.wait(10):
                            raise AssertionError("snapshot reader was never released")
                    return original_factory(cursor, row)

                conn.row_factory = on_row
            return conn

        with patch.object(database, "connect", observe_reader), ThreadPoolExecutor(max_workers=1) as pool:
            reader = pool.submit(self.store.file_snapshot)
            try:
                self.assertTrue(first_row.wait(5), "no SQLite row was read")
                self.commit_new_scan([self.files[0]])
            finally:
                continue_read.set()
            snapshot = reader.result(timeout=5)
        self.assertEqual(snapshot["generation"], 1)
        self.assertCountEqual([r["file_id"] for r in snapshot["files"]], self.files)
        current = self.store.file_snapshot()
        self.assertEqual(current["generation"], 2)
        self.assertCountEqual([r["file_id"] for r in current["files"]], self.files[1:])

    def test_empty_corpus_still_has_a_generation(self):
        # Generation zero is valid, including before the first successful scan.
        with closing(database.connect(self.store.path)) as db, db:
            db.execute("UPDATE config SET generation=0")
            db.execute("UPDATE locations SET active=0")
        self.assertEqual(self.store.file_snapshot(), {"generation": 0, "files": []})
        self.assertIsNone(self.store.apply_graph(expected_generation=0))
        self.commit_new_scan([])
        empty = self.store.file_snapshot()
        self.assertEqual(empty["generation"], 1)
        self.assertEqual(empty["files"], [])

    def test_generation_is_compared_after_waiting_for_the_write_lock(self):
        attempting_write = Event()
        original_connect = database.connect

        def observe_writer(path, mode="rw"):
            conn = original_connect(path, mode)
            if mode == "rw":
                def on_statement(statement):
                    if statement.strip().upper() == "BEGIN IMMEDIATE":
                        attempting_write.set()
                conn.set_trace_callback(on_statement)
            return conn

        proposal = indexed_fixture.version_edge(*self.files[:2])
        with closing(original_connect(self.store.path)) as scanning:
            scanning.execute("BEGIN IMMEDIATE")
            scanning.execute("UPDATE config SET generation=2")
            with patch.object(database, "connect", observe_writer), ThreadPoolExecutor(max_workers=1) as pool:
                job = pool.submit(self.store.apply_graph, edges=[proposal], expected_generation=1)
                try:
                    self.assertTrue(attempting_write.wait(4), "builder did not request the write lock")
                    scanning.commit()
                finally:
                    if scanning.in_transaction:
                        scanning.rollback()
                with self.assertRaises(ValueError) as caught:
                    job.result(timeout=5)
        self.assert_stale(caught.exception, 1, 2)
        self.assertEqual(self.store.query(self.files, ["NEXT_VERSION"], 1)["edges"], [])

    def test_matching_generation_and_legacy_writers_work(self):
        snapshot = self.store.file_snapshot()
        self.assertEqual(list(self.store.iter_files()), snapshot["files"])
        a, b, c = self.files[:3]
        first = indexed_fixture.version_edge(a, b)
        second = indexed_fixture.version_edge(b, c)
        self.store.apply_graph(edges=[first], expected_generation=snapshot["generation"])
        self.assertIsNone(self.store.apply_graph(edges=[second]))
        self.assertCountEqual(self.store.query(self.files, ["NEXT_VERSION"], 1)["edges"], [first, second])

    def test_stale_and_invalid_generations_do_not_consume_proposals(self):
        relations.rebuild(self.store)
        before = self.all_tables()

        def forbidden_items():
            return iter(lambda: self.fail("consumed proposals for a rejected generation"), None)

        for value in (True, False, -1, 1.0, 1.5, 0):
            with self.subTest(expected=value):
                with self.assertRaises(ValueError) as caught:
                    self.store.apply_graph(nodes=forbidden_items(), edges=forbidden_items(),
                                           invalidate=forbidden_items(), expected_generation=value,
                                           replace_evidence_prefix=relations.EVIDENCE_PREFIX)
                if type(value) is int and value == 0:
                    self.assert_stale(caught.exception, 0, 1)
                else:
                    self.assertNotIsInstance(caught.exception, store.StaleGenerationError)
                self.assertEqual(self.all_tables(), before)

    def test_failed_scan_transaction_does_not_invalidate_snapshot(self):
        before = self.store.file_snapshot()
        state = self.all_tables()

        def fail_mid_scan(db, scope):
            db.execute("UPDATE locations SET active=0")
            db.execute("UPDATE config SET generation=generation+1")
            raise OSError("injected metadata scan failure")

        with patch.object(scanner, "scan", fail_mid_scan):
            with self.assertRaisesRegex(OSError, "injected metadata scan failure"):
                self.store.scan()
        self.assertEqual(self.all_tables(), state)
        self.assertEqual(self.store.file_snapshot(), before)
        self.store.apply_graph(edges=[indexed_fixture.version_edge(*self.files[:2])],
                               expected_generation=before["generation"])

    def test_cli_reports_stale_build_without_traceback(self):
        with self.assertRaises(ValueError) as caught:
            self.store.apply_graph(expected_generation=0)
        self.assert_stale(caught.exception, 0, 1)
        output, errors = StringIO(), StringIO()
        with patch.object(cli, "rebuild", side_effect=caught.exception), redirect_stdout(output), redirect_stderr(errors):
            status = cli.main(["build", "--db", str(self.store.path)])
        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("run atlas build again", errors.getvalue().lower())
        self.assertNotIn("Traceback", errors.getvalue())
