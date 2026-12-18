"""Sidecar ownership, isolation and persistence using temporary SQLite files."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from atlas.query_log import QueryLog, QueryLogError


class QueryLogTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.corpus = self.base / "语料"
        self.corpus.mkdir()
        self.index = self.base / "index.sqlite"
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute("CREATE TABLE corpus_marker(name TEXT)")
            db.execute("INSERT INTO corpus_marker VALUES ('UNCHANGED')")
        self.path = self.base / "记录 #1.sqlite"

    def log(self, path=None):
        return QueryLog(self.path if path is None else path, index_path=self.index, corpus_root=self.corpus)

    def test_only_timestamp_and_metrics_persist_across_reopen(self):
        index_before = self.index.read_bytes()
        self.log().append("locate", 0, 0, "cl100k_base", "empty")
        self.log().append("read", 1999, 1.375, "o200k_base", "incomplete")
        with closing(sqlite3.connect(self.path)) as db:
            columns = [r[1] for r in db.execute("PRAGMA table_info(query_log)")]
            self.assertEqual(columns, ["ts", "tool", "tokens", "ms", "encoding", "status"])
            rows = db.execute("SELECT * FROM query_log ORDER BY rowid").fetchall()
        self.assertEqual([r[1:] for r in rows], [("locate", 0, 0.0, "cl100k_base", "empty"),
                                                ("read", 1999, 1.375, "o200k_base", "incomplete")])
        for ts, *_ in rows:
            self.assertEqual(datetime.fromisoformat(ts).utcoffset(), timezone.utc.utcoffset(None))
        self.assertEqual(self.index.read_bytes(), index_before)

    def test_rejects_corpus_and_both_database_families(self):
        index_before = self.index.read_bytes()
        for path in (self.index, self.index.with_name("index.sqlite-journal"),
                     self.index.with_name("index.sqlite-wal"), self.index.with_name("index.sqlite-shm"),
                     self.corpus / "nested" / "new.sqlite"):
            with self.subTest(path=path.name), self.assertRaises(QueryLogError):
                self.log(path)
        self.assertEqual(list(self.corpus.iterdir()), [])
        self.assertEqual(self.index.read_bytes(), index_before)
        alias = self.path.with_name("alias.sqlite")
        os.link(self.index, alias)
        with self.assertRaises(QueryLogError):
            self.log(alias)
        self.assertEqual(alias.read_bytes(), index_before)
        # The log's own rollback-journal filename cannot be the input index.
        index = self.base / "session-journal"
        os.link(self.index, index)
        with self.assertRaises(QueryLogError):
            QueryLog(self.base / "session", index_path=index, corpus_root=self.corpus)
        self.assertFalse((self.base / "session").exists())

    def test_symbolic_aliases_to_index_or_corpus_are_refused(self):
        index_link, dir_link = self.base / "linked-db", self.base / "linked-corpus"
        try:
            index_link.symlink_to(self.index)
            dir_link.symlink_to(self.corpus, target_is_directory=True)
        except (NotImplementedError, OSError) as error:
            self.skipTest(f"test volume cannot create symbolic links: {error}")
        for path in (index_link, dir_link / "record.sqlite"):
            with self.subTest(path=path.name), self.assertRaises(QueryLogError):
                self.log(path)
        self.assertEqual(list(self.corpus.iterdir()), [])

    def test_existing_foreign_or_incomplete_files_are_left_intact(self):
        foreign = self.base / "foreign.sqlite"
        with closing(sqlite3.connect(foreign)) as db, db:
            db.execute("CREATE TABLE query_log(ts TEXT, tool TEXT, tokens INTEGER, ms REAL, encoding TEXT, status TEXT)")
            db.execute("INSERT INTO query_log VALUES ('external','secret',1,0,'private','unknown')")
        for name, data in (("empty.sqlite", b""), ("notes.sqlite", b"existing user data")):
            (self.base / name).write_bytes(data)
        for path in (foreign, self.base / "empty.sqlite", self.base / "notes.sqlite"):
            original = path.read_bytes()
            with self.subTest(path=path.name), self.assertRaises(QueryLogError):
                self.log(path)
            self.assertEqual(path.read_bytes(), original)
        journal = self.path.with_name(self.path.name + "-journal")
        journal.write_bytes(b"existing file")
        with self.assertRaises(QueryLogError):
            self.log()
        self.assertFalse(self.path.exists())
        self.assertEqual(journal.read_bytes(), b"existing file")

    def test_concurrent_initialization_and_appends_commit_every_record_once(self):
        def write(number):
            self.log().append("why", number, number / 10, "o200k_base", "ok")
        with ThreadPoolExecutor(max_workers=6) as workers:
            list(workers.map(write, range(36)))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual([r[0] for r in db.execute("SELECT tokens FROM query_log ORDER BY tokens")],
                             list(range(36)))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_missing_or_replaced_destination_never_creates_or_writes_a_substitute(self):
        log = self.log()
        self.path.rename(self.base / "original-log.sqlite")
        with self.assertRaises(QueryLogError):
            log.append("read", 10, 1, "o200k_base", "ok")
        self.assertFalse(self.path.exists())
        before = self.index.read_bytes()
        os.link(self.index, self.path)
        with self.assertRaises(QueryLogError):
            log.append("read", 10, 1, "o200k_base", "ok")
        self.assertEqual(self.index.read_bytes(), before)
        self.path.unlink()
        replacement = self.log()
        replacement.append("map", 12, 1.0, "o200k_base", "empty")
        with self.assertRaises(QueryLogError):
            log.append("why", 12, 0.5, "o200k_base", "error")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT tool FROM query_log").fetchall(), [("map",)])

    def test_foreign_schema_change_is_detected_before_inserting(self):
        log = self.log()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE someone_else(data TEXT)")
        data = self.path.read_bytes()
        with self.assertRaises(QueryLogError):
            log.append("versions", 12, 1.5, "o200k_base", "ok")
        with self.assertRaises(QueryLogError):
            self.log()
        self.assertEqual(self.path.read_bytes(), data)

    def test_invalid_metrics_emit_controlled_errors_without_storing_values(self):
        log = self.log()
        for args in (("sensitive query text", 12, 0.5, "o200k_base", "ok"),
                     ("read", True, 0.5, "o200k_base", "ok"), ("read", -1, 0.5, "o200k_base", "ok"),
                     ("read", 1, float("nan"), "o200k_base", "ok"), ("read", 1, -0.1, "o200k_base", "ok"),
                     ("read", 1, 0.5, "sensitive query text", "ok"),
                     ("read", 1, 0.5, "o200k_base", "sensitive query text")):
            with self.subTest(args=args), self.assertRaises(QueryLogError) as caught:
                log.append(*args)
            self.assertNotIn("sensitive query text", str(caught.exception))
            self.assertNotIn(str(self.base), str(caught.exception))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM query_log").fetchone()[0], 0)
