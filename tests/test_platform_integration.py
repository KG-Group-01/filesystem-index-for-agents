"""Integration regressions shared by the POSIX and Windows backends."""

from contextlib import closing
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from atlas import GraphStore
from atlas.scope import file_identity

if __package__:
    from . import test_version_rebuild as indexed
else:
    import test_version_rebuild as indexed


class PlatformIntegrationTests(unittest.TestCase):
    def test_wide_directory_identity_supports_current_project_until_replaced(self):
        indexed.VersionRebuildTests.setUp(self)
        member = self.files[0]
        project = "p:00000002"
        witness = indexed.directory_id("evidence")
        info = SimpleNamespace(st_mode=stat.S_IFDIR, st_dev=(1 << 63) + 7, st_ino=(1 << 127) + 11)
        with closing(indexed.database.connect(self.store.path)) as db, db:
            db.execute("INSERT INTO nodes(id,type) VALUES (?, 'directory')", (witness,))
            db.execute(
                """INSERT INTO directories(id,path,parent_id,device,inode,generation,active)
                   VALUES (?, 'evidence', ?, ?, ?, 1, 1)""",
                (witness, indexed.directory_id("."), *file_identity(info)),
            )
            types = db.execute("SELECT typeof(device), typeof(inode) FROM directories WHERE id=?",
                               (witness,)).fetchone()
            self.assertEqual(tuple(types), ("blob", "blob"))

        self.store.apply_graph(
            nodes=[{"id": project, "type": "project", "name": "Reviewed project"}],
            edges=[{"src": member, "rel": "IN_PROJECT", "dst": project, "confidence": 1.0,
                    "evidence": [{"kind": "manual", "refs": [member, project, witness],
                                  "detail": "Directory identifies the project"}]}],
        )
        original_lstat = self.store.scope.lstat

        def lstat(root, relative):
            return info if relative == "evidence" else original_lstat(root, relative)

        with patch.object(self.store.scope, "lstat", lstat):
            seeds = [member, project, witness]
            before = self.store.query(seeds, hops=0, current_only=True)
            self.assertEqual({node["id"] for node in before["nodes"]}, set(seeds))

            # The replacement shares the low 64 bits with the indexed directory.
            info.st_ino ^= 1 << 96
            after = self.store.query(seeds, hops=0, current_only=True)
            self.assertEqual({node["id"] for node in after["nodes"]}, {member})
            history = self.store.query(seeds, hops=0)
            self.assertEqual({node["id"] for node in history["nodes"]}, {member, project})

    def test_regular_file_root_raises_value_error_before_database_creation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "file.txt"
            root.write_bytes(b"ordinary file")
            database_path = Path(temp) / "atlas.sqlite"
            with self.assertRaisesRegex(ValueError, "scan root must be a directory"):
                GraphStore.create(database_path, root)
            self.assertFalse(database_path.exists())


if __name__ == "__main__":
    unittest.main()
