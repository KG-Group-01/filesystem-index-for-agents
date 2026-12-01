"""Scan a directory into the graph in a single atomic update."""

import hashlib
import os
import stat

from .contract import directory_id
from .scope import DIRECTORY_FLAGS, FILE_FLAGS, ScopeError, file_signature


def _fingerprint(parent_fd, name, signature):
    fd = os.open(name, FILE_FLAGS, dir_fd=parent_fd)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or file_signature(before) != signature:
            raise OSError("file changed during scan")
        digest = hashlib.file_digest(stream, "sha1").hexdigest()
        if file_signature(os.fstat(stream.fileno())) != signature:
            raise OSError("file changed during scan")
    return digest


def scan(db, scope):
    generation = db.execute("SELECT generation + 1 FROM config").fetchone()[0]
    files = directories = hashed = reused = skipped = 0

    def visit(fd, path, parent_id):
        nonlocal files, directories, hashed, reused, skipped
        node_id = directory_id(path)
        info = os.fstat(fd)
        db.execute("INSERT OR IGNORE INTO nodes(id,type) VALUES (?, 'directory')", (node_id,))
        cursor = db.execute(
            """INSERT INTO directories(id,path,parent_id,device,inode,generation,active)
               VALUES (?,?,?,?,?,?,1)
               ON CONFLICT(id) DO UPDATE SET parent_id=excluded.parent_id,
                   device=excluded.device, inode=excluded.inode,
                   generation=excluded.generation, active=1
               WHERE directories.path=excluded.path""",
            (node_id, path, parent_id, info.st_dev, info.st_ino, generation),
        )
        if cursor.rowcount == 0:
            raise ValueError(f"directory ID collision: {node_id}")
        directories += 1

        with os.scandir(fd) as entries:
            for entry in entries:
                name = entry.name
                relative = name if path == "." else f"{path}/{name}"
                try:
                    scope.parts(relative)
                except ScopeError:
                    skipped += 1
                    continue
                # SQLite stores UTF-8 text. Invalid UTF-8 POSIX names are out of scope.
                try:
                    relative.encode("utf-8")
                except UnicodeEncodeError:
                    skipped += 1
                    continue
                entry_info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(entry_info.st_mode):
                    child = os.open(name, DIRECTORY_FLAGS, dir_fd=fd)
                    try:
                        actual = os.fstat(child)
                        if (actual.st_dev, actual.st_ino) != (entry_info.st_dev, entry_info.st_ino):
                            raise OSError("directory changed during scan")
                        visit(child, relative, node_id)
                    finally:
                        os.close(child)
                elif stat.S_ISREG(entry_info.st_mode):
                    signature = file_signature(entry_info)
                    previous = db.execute(
                        """SELECT file_id,device,inode,size,mtime_ns,ctime_ns
                           FROM locations WHERE path=? AND active=1""",
                        (relative,),
                    ).fetchone()
                    if previous and tuple(previous)[1:] == signature:
                        file_id = previous["file_id"]
                        reused += 1
                    else:
                        digest = _fingerprint(fd, name, signature)
                        file_id = "f:" + digest[:16]
                        db.execute("INSERT OR IGNORE INTO nodes(id,type) VALUES (?, 'file')", (file_id,))
                        db.execute("INSERT OR IGNORE INTO files(id,digest) VALUES (?,?)", (file_id, digest))
                        if db.execute("SELECT digest FROM files WHERE id=?", (file_id,)).fetchone()[0] != digest:
                            raise ValueError(f"file ID collision: {file_id}")
                        hashed += 1
                    db.execute(
                        """INSERT INTO locations(path,file_id,dir_id,device,inode,size,mtime_ns,
                                                 ctime_ns,generation,active)
                           VALUES (?,?,?,?,?,?,?,?,?,1)
                           ON CONFLICT(path) DO UPDATE SET file_id=excluded.file_id,
                               dir_id=excluded.dir_id, device=excluded.device, inode=excluded.inode,
                               size=excluded.size, mtime_ns=excluded.mtime_ns,
                               ctime_ns=excluded.ctime_ns, generation=excluded.generation, active=1""",
                        (relative, file_id, node_id, *signature, generation),
                    )
                    files += 1
                else:
                    skipped += 1

    with scope.open_root() as root_fd:
        visit(root_fd, ".", None)
        # Detect replacement of the authorized root while scanning.
        with scope.open_root():
            pass

    db.execute("UPDATE directories SET active=0 WHERE generation<>? AND active=1", (generation,))
    db.execute("UPDATE locations SET active=0 WHERE generation<>? AND active=1", (generation,))
    db.execute("UPDATE config SET generation=?", (generation,))
    return {
        "files": files, "directories": directories, "hashed": hashed,
        "reused": reused, "skipped_entries": skipped,
    }
