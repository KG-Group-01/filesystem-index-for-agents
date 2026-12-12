"""Recovery and publication tests for the original W2 GraphStore.create API."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, ExitStack
import errno
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch


# The W2 scanner imports POSIX-only flags at module load. Scope the import shims
# to this test module. Windows tests exercise SQLite creation, never the scanner.
with ExitStack() as import_context:
    if os.name == "nt":
        import_context.enter_context(patch.dict(sys.modules))
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
            if not hasattr(os, flag):
                import_context.enter_context(patch.object(os, flag, 0, create=True))
    from atlas import database, GraphStore, ScopeError, store as store_module


class StoreCreationTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = base / "corpus"
        self.other = base / "other-corpus"
        self.index_dir = base / "indexes"
        for folder in (self.root, self.other, self.index_dir):
            folder.mkdir()
        self.db = self.index_dir / "atlas.sqlite"
        self.neighbor = self.index_dir / "keep.txt"
        self.neighbor.write_bytes(b"unrelated file")

        if os.name == "nt":
            # W2 stores native identity in signed SQLite INTEGERs. Only fixture
            # roots get representable IDs; file operations and SQLite remain real.
            native_stat = Path.stat
            fixture_inodes = {self.root: 101, self.other: 102}

            def root_stat(path, *args, **kwargs):
                info = native_stat(path, *args, **kwargs)
                if path not in fixture_inodes:
                    return info
                values = list(info)
                values[stat.ST_INO] = fixture_inodes[path]
                values[stat.ST_DEV] = 1
                return os.stat_result(values)

            self.enterContext(patch.object(Path, "stat", root_stat))

    def assert_directory_contains(self, *files):
        self.assertEqual(set(self.index_dir.iterdir()), {self.neighbor, *files})
        self.assertEqual(self.neighbor.read_bytes(), b"unrelated file")

    def assert_retry_succeeds(self):
        self.assert_directory_contains()
        store = GraphStore.create(self.db, self.root)
        self.assertEqual(store.scope.root, self.root)
        with closing(database.connect(self.db, "ro")) as db:
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT count(*) FROM config").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assert_directory_contains(self.db)

    def test_connect_error_leaves_no_final_file_and_can_retry(self):
        error = sqlite3.OperationalError("injected open failure")
        with patch.object(database, "connect", side_effect=error):
            with self.assertRaisesRegex(sqlite3.OperationalError, "injected open failure"):
                GraphStore.create(self.db, self.root)
        self.assert_retry_succeeds()

    def test_failure_partway_through_schema_allows_retry(self):
        broken_schema = database.SCHEMA + "\nCREATE TABLE config(duplicate INTEGER);"
        with patch.object(database, "SCHEMA", broken_schema):
            with self.assertRaises(sqlite3.OperationalError):
                GraphStore.create(self.db, self.root)
        self.assert_retry_succeeds()

    def test_configuration_insert_failure_allows_retry(self):
        trigger = """
            CREATE TRIGGER reject_config BEFORE INSERT ON config BEGIN
                SELECT RAISE(ABORT, 'injected config failure');
            END;
        """
        with patch.object(database, "SCHEMA", database.SCHEMA + trigger):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "injected config failure"):
                GraphStore.create(self.db, self.root)
        self.assert_retry_succeeds()

    def test_existing_database_reuses_configuration_without_staging(self):
        existing = GraphStore.create(self.db, self.root, excludes=["*.bak"])
        original = self.db.read_bytes()
        mkstemp_module = store_module if hasattr(store_module, "mkstemp") else tempfile
        with patch.object(mkstemp_module, "mkstemp", side_effect=AssertionError("unexpected staging")):
            for excludes in (None, ["*.bak", "*.bak"]):
                reused = GraphStore.create(self.db, self.root, excludes)
                self.assertEqual(reused.scope.excludes, existing.scope.excludes)
                self.assertEqual(reused.scope.identity, existing.scope.identity)
        self.assertEqual(self.db.read_bytes(), original)
        self.assert_directory_contains(self.db)

    def test_empty_and_corrupt_preexisting_files_are_preserved(self):
        checked = []
        for name, contents in (("empty.sqlite", b""), ("damaged.sqlite", b"original invalid data")):
            path = self.index_dir / name
            path.write_bytes(contents)
            checked.append(path)
            with self.subTest(name=name):
                with self.assertRaises((ValueError, sqlite3.DatabaseError)):
                    GraphStore.create(path, self.root)
                self.assertEqual(path.read_bytes(), contents)
                self.assert_directory_contains(*checked)

    def test_conflicting_root_or_excludes_cannot_replace_database(self):
        initial = GraphStore.create(self.db, self.root, excludes=["*.bak"])
        before = self.db.read_bytes()
        for root, rules in ((self.other, ["*.bak"]), (self.root, ["*.tmp"])):
            with self.subTest(root=root.name, rules=rules), self.assertRaises(ScopeError):
                GraphStore.create(self.db, root, excludes=rules)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(GraphStore(self.db).scope.excludes, initial.scope.excludes)

    def test_long_target_name_can_be_published(self):
        # A valid 242-character component leaves little room for SQLite journals
        # if a staging prefix also repeats the full target name.
        target = self.index_dir / ("n" * 235 + ".sqlite")
        if os.name == "nt":
            # Check this machine's SQLite VFS total-path limit independently of
            # Atlas, using a different filename of exactly the same length.
            probe = self.index_dir / ("p" * 235 + ".sqlite")
            try:
                with closing(sqlite3.connect(probe)) as db, db:
                    db.execute("CREATE TABLE probe (value INTEGER)")
            except sqlite3.OperationalError as error:
                if getattr(error, "sqlite_errorcode", 0) & 255 == sqlite3.SQLITE_CANTOPEN:
                    self.skipTest(f"Windows SQLite cannot open a {len(str(probe))}-character path")
                raise
            finally:
                probe.unlink(missing_ok=True)
        published = GraphStore.create(target, self.root)
        self.assertEqual(published.scope.root, self.root)
        self.assert_directory_contains(target)

    def test_non_conflict_publication_error_is_propagated_and_cleaned(self):
        def fail_publication(source, target):
            self.assertEqual(Path(target), self.db)
            self.assertFalse(self.db.exists())
            source = Path(source)
            self.assertEqual(source.parent, self.index_dir)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(source.stat().st_mode), 0o600)
            with closing(database.connect(source, "ro")) as db:
                row = db.execute("SELECT root FROM config").fetchone()
                self.assertEqual(row["root"], str(self.root))
            raise OSError(errno.EIO, "injected publish failure")

        with patch.object(os, "link", fail_publication):
            with self.assertRaises(OSError) as caught:
                GraphStore.create(self.db, self.root)
        self.assertEqual(caught.exception.errno, errno.EIO)
        self.assert_retry_succeeds()

    def race(self, requests):
        publish_barrier = Barrier(2, timeout=10)
        native_link = os.link

        def publish_together(source, target):
            self.assertFalse(self.db.exists())
            publish_barrier.wait()
            native_link(source, target)

        with patch.object(os, "link", publish_together), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(GraphStore.create, self.db, root, rules) for root, rules in requests]
            outcomes = []
            for future in futures:
                try:
                    outcomes.append(future.result(timeout=15))
                except ScopeError as error:
                    outcomes.append(error)
        self.assert_directory_contains(self.db)
        return outcomes

    def test_two_concurrent_creators_with_identical_configuration_succeed(self):
        first, second = self.race([(self.root, ["*.bak"]), (self.root, ["*.bak"])])
        for store in (first, second):
            self.assertIsInstance(store, GraphStore)
            self.assertEqual(store.scope.root, self.root)
            self.assertIn("*.bak", store.scope.excludes)
        self.assertEqual(first.scope.identity, second.scope.identity)

    def assert_one_winner(self, requests):
        outcomes = self.race(requests)
        self.assertEqual(sum(isinstance(value, ScopeError) for value in outcomes), 1)
        actual = GraphStore(self.db)
        for (root, rules), value in zip(requests, outcomes):
            if isinstance(value, GraphStore):
                self.assertEqual(actual.scope.root, root)
                self.assertEqual(set(actual.scope.excludes), set(store_module.DEFAULT_EXCLUDES) | set(rules))

    def test_two_roots_cannot_both_claim_one_index(self):
        self.assert_one_winner([(self.root, []), (self.other, [])])

    def test_two_exclusion_sets_cannot_both_claim_one_index(self):
        self.assert_one_winner([(self.root, ["*.bak"]), (self.root, ["*.tmp"])])

    @unittest.skipUnless(os.name == "posix", "original W2 directory scanning requires POSIX")
    def test_newly_published_database_supports_scan_and_query(self):
        relative = "notes.txt"
        (self.root / relative).write_text("public API smoke test", encoding="utf-8")
        store = GraphStore.create(self.db, self.root)
        self.assertEqual(store.scan()["files"], 1)
        reopened = GraphStore(self.db)
        file_id = reopened.locate(relative)
        self.assertIsNotNone(file_id)
        graph = reopened.query([file_id], hops=0)
        file_node, = graph["nodes"]
        self.assertEqual(file_node["id"], file_id)
        self.assertEqual([item["path"] for item in file_node["props"]["locations"]], [relative])
