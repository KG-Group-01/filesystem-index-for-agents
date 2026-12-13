"""SQLite sidecar for Atlas tool usage. File contents and call arguments stay out of the log."""

from contextlib import closing
from datetime import datetime, timezone
from math import isfinite
import os
from pathlib import Path
import sqlite3
import stat
import tempfile


class QueryLogError(RuntimeError):
    """A fixed-message error safe for the tool or server error boundary."""


_APPLICATION_ID = 0x4154514C  # ATQL, distinct from the Atlas index.
_TABLE = """CREATE TABLE query_log (
    ts TEXT NOT NULL, tool TEXT NOT NULL, tokens INTEGER NOT NULL,
    ms REAL NOT NULL, encoding TEXT NOT NULL, status TEXT NOT NULL
)"""
_TOOLS = frozenset(("map", "locate", "versions", "expand", "project", "why", "read"))
_ENCODINGS = frozenset(("o200k_base", "cl100k_base"))
_STATUSES = frozenset(("ok", "empty", "incomplete", "error"))
_SIDECARS = ("-journal", "-wal", "-shm")
_UNAVAILABLE = "Atlas query log is unavailable"


def _connect(path, mode):
    return sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5)


def _owned_schema(db):
    if db.execute("PRAGMA application_id").fetchone()[0] != _APPLICATION_ID:
        return False
    if db.execute("PRAGMA user_version").fetchone()[0] != 1:
        return False
    # Reject foreign tables, views, indexes and triggers before running a write.
    rows = db.execute("SELECT type, name, sql FROM sqlite_schema").fetchall()
    return rows == [("table", "query_log", _TABLE)]


def _paths(path):
    return (path, *(path.with_name(path.name + suffix) for suffix in _SIDECARS))


def _identity(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise QueryLogError(_UNAVAILABLE)
    return info.st_dev, info.st_ino


def _existing_identity(path):
    # A sibling connection can finish and delete a rollback journal while
    # another writer is checking protected paths.
    try:
        return _identity(path)
    except FileNotFoundError:
        return None


class QueryLog:
    def __init__(self, path, *, index_path, corpus_root):
        try:
            self._requested = Path(os.path.abspath(path))
            self._root = Path(corpus_root).resolve(strict=True)
            self._index = Path(index_path).resolve(strict=True)
            self.path = self._requested.resolve()
            if not self._root.is_dir() or not self._index.is_file():
                raise QueryLogError(_UNAVAILABLE)
            self._check_destination()
            if not self.path.exists():
                if any(os.path.lexists(p) for p in _paths(self.path)[1:]) and not self.path.exists():
                    raise QueryLogError(_UNAVAILABLE)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self._publish()
            self._identity = _identity(self.path)
            with closing(_connect(self.path, "ro")) as db:
                if not _owned_schema(db):
                    raise QueryLogError(_UNAVAILABLE)
        except QueryLogError:
            raise
        except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
            raise QueryLogError(_UNAVAILABLE) from None

    def _check_destination(self):
        if self._requested.resolve() != self.path or self._requested.is_relative_to(self._root):
            raise QueryLogError(_UNAVAILABLE)
        # Identity comparison also covers case/Unicode aliases on macOS.
        for parent in self.path.parents:
            if parent.exists() and parent.samefile(self._root):
                raise QueryLogError(_UNAVAILABLE)
        logs, protected = _paths(self.path), _paths(self._index)
        if set(logs).intersection(protected):
            raise QueryLogError(_UNAVAILABLE)
        # Reserve both database families: SQLite itself can write journal/WAL
        # companions even when the two requested main filenames differ.
        protected_ids = {_identity(self._index)}
        protected_ids.update(identity for p in protected[1:] if (identity := _existing_identity(p)) is not None)
        for candidate in logs:
            if candidate.is_symlink() or _existing_identity(candidate) in protected_ids:
                raise QueryLogError(_UNAVAILABLE)

    def _publish(self):
        # The destination must never expose a partial database or replace some
        # other process's file. Publish a complete, closed database atomically.
        fd, name = tempfile.mkstemp(prefix=".atlas-query-", suffix=".tmp", dir=self.path.parent)
        os.close(fd)
        temp = Path(name)
        try:
            with closing(_connect(temp, "rw")) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(_TABLE)
                db.execute(f"PRAGMA application_id={_APPLICATION_ID}")
                db.execute("PRAGMA user_version=1")
            try:
                os.link(temp, self.path)
            except FileExistsError:
                pass  # Another creator won. The caller verifies its schema.
        finally:
            temp.unlink(missing_ok=True)

    def append(self, tool, tokens, ms, encoding, status):
        """Commit a single usage record, opening an independent connection for this call."""
        try:
            if not (type(tool) is str and tool in _TOOLS
                    and type(tokens) is int and 0 <= tokens <= 2**63 - 1
                    and type(ms) in (int, float) and isfinite(ms) and ms >= 0
                    and type(encoding) is str and encoding in _ENCODINGS
                    and type(status) is str and status in _STATUSES):
                raise QueryLogError("Invalid Atlas query log metrics")
            self._check_destination()
            if _identity(self.path) != self._identity:
                raise QueryLogError(_UNAVAILABLE)
            # mode=rw never creates a replacement database. Validate the actual
            # opened database inside this write transaction, before any INSERT.
            with closing(_connect(self.path, "rw")) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if not _owned_schema(db) or _identity(self.path) != self._identity:
                    raise QueryLogError(_UNAVAILABLE)
                ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                db.execute("INSERT INTO query_log(ts,tool,tokens,ms,encoding,status) VALUES (?,?,?,?,?,?)",
                           (ts, tool, tokens, ms, encoding, status))
        except QueryLogError:
            raise
        except (OSError, OverflowError, ValueError, TypeError, RuntimeError, sqlite3.Error):
            raise QueryLogError(_UNAVAILABLE) from None
