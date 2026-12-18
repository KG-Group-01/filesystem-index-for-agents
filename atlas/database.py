"""SQLite schema and connection setup."""

import sqlite3


# Identity columns retain schema-v1 INTEGER affinity. SQLite also permits BLOB
# values here: scope.file_identity uses these for lossless OS IDs wider than a
# signed 64-bit integer. Existing POSIX integer identities remain unchanged.
SCHEMA = """
CREATE TABLE config (
    root TEXT NOT NULL, device INTEGER NOT NULL, inode INTEGER NOT NULL,
    excludes TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE nodes (
    id TEXT PRIMARY KEY, type TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '', props TEXT NOT NULL DEFAULT '{}'
) WITHOUT ROWID;
CREATE TABLE files (
    id TEXT PRIMARY KEY REFERENCES nodes(id), digest TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE directories (
    id TEXT PRIMARY KEY REFERENCES nodes(id),
    path TEXT NOT NULL, parent_id TEXT REFERENCES directories(id),
    device INTEGER NOT NULL, inode INTEGER NOT NULL,
    generation INTEGER NOT NULL, active INTEGER NOT NULL
) WITHOUT ROWID;
CREATE INDEX directories_by_parent ON directories(parent_id) WHERE active=1;
CREATE TABLE locations (
    path TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES files(id),
    dir_id TEXT NOT NULL REFERENCES directories(id),
    device INTEGER NOT NULL, inode INTEGER NOT NULL, size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL, ctime_ns INTEGER NOT NULL,
    generation INTEGER NOT NULL, active INTEGER NOT NULL
) WITHOUT ROWID;
CREATE INDEX locations_by_file ON locations(file_id) WHERE active=1;
CREATE INDEX locations_by_dir ON locations(dir_id) WHERE active=1;
CREATE TABLE edges (
    src TEXT NOT NULL REFERENCES nodes(id), rel TEXT NOT NULL,
    dst TEXT NOT NULL REFERENCES nodes(id), confidence REAL NOT NULL,
    evidence TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (src, rel, dst)
) WITHOUT ROWID;
CREATE INDEX edges_by_dst ON edges(dst) WHERE active=1;
PRAGMA user_version=1;
"""


def connect(path, mode="rw"):
    db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def active_edges(db):
    return db.execute(
        """WITH active_nodes(id) AS (
               SELECT id FROM directories WHERE active=1
               UNION ALL SELECT DISTINCT file_id FROM locations WHERE active=1
               UNION ALL SELECT id FROM nodes WHERE type NOT IN ('file','directory')
           )
           SELECT e.src,e.rel,e.dst,e.confidence,e.evidence FROM edges e
           JOIN active_nodes s ON s.id=e.src JOIN active_nodes t ON t.id=e.dst
           WHERE e.active=1"""
    )
