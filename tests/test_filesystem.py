"""Exercise the public graph API with an isolated, on-disk corpus."""

from contextlib import closing, nullcontext
import errno
import hashlib
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from atlas.relations import rebuild
from atlas.scope import ScopeError, file_identity
from atlas.store import GraphStore


class FilesystemTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "授权语料"
        self.root.mkdir()
        self.db = self.base / "索引.sqlite"

    def write_file(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def make_junction(self, directory, target):
        from _winapi import CreateJunction

        try:
            CreateJunction(str(target), str(directory))
        except OSError as error:
            if error.winerror in (5, 50, 1314):
                self.skipTest(f"Cannot create a junction on this test volume: {error}")
            raise
        self.addCleanup(directory.rmdir)

    def test_content_id_aliases_and_incremental_scan(self):
        original, copy = "课程/讲义.txt", "备份/讲义副本.txt"
        contents = "小组课程笔记".encode("utf-8")
        self.write_file(original, contents)
        self.write_file(copy, contents)
        store = GraphStore.create(self.db, self.root)
        self.assertEqual(store.scan()["files"], 2)
        file_id = "f:" + hashlib.sha1(contents).hexdigest()[:16]
        self.assertEqual(store.locate(original), file_id)
        self.assertEqual(store.locate(copy), file_id)
        with store.open_file(copy) as stream:
            self.assertEqual(stream.read(), contents)

        store = GraphStore(self.db)
        stats = store.scan()
        self.assertEqual(stats["reused"], 2)
        self.assertEqual(stats["hashed"], 0)
        files = [n for n in store.export()["nodes"] if n["type"] == "file"]
        self.assertEqual([n["id"] for n in files], [file_id])
        self.assertEqual({p["path"] for p in files[0]["props"]["locations"]}, {original, copy})
        (self.root / original).unlink()
        self.assertIsNone(store.locate(original))
        self.assertEqual(store.locate(copy), file_id)
        remaining = store.query([file_id], hops=0)["nodes"][0]
        self.assertEqual([p["path"] for p in remaining["props"]["locations"]], [copy])

    def test_modification_replacement_and_deletion_invalidate_old_records(self):
        relative = "目录/report.txt"
        path = self.write_file(relative, b"initial")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        initial = store.locate(relative)
        self.assertIsNotNone(initial)
        path.write_bytes(b"revision")
        self.assertIsNone(store.locate(relative))
        with self.assertRaises(ScopeError):
            store.open_file(relative)
        store.scan()
        revision = store.locate(relative)
        self.assertIsNotNone(revision)
        self.assertNotEqual(initial, revision)

        replacement = self.base / "replacement.txt"
        replacement.write_bytes(b"replaced")
        previous = path.stat()
        os.utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        replacement.replace(path)
        self.assertIsNone(store.locate(relative))
        with self.assertRaises(ScopeError):
            store.open_file(relative)
        store.scan()
        replaced = store.locate(relative)
        self.assertIsNotNone(replaced)
        self.assertNotEqual(revision, replaced)
        with store.open_file(relative) as stream:
            self.assertEqual(stream.read(), b"replaced")

        path.unlink()
        self.assertIsNone(store.locate(relative))
        with self.assertRaises(ScopeError):
            store.open_file(relative)
        self.assertEqual(store.scan()["files"], 0)
        self.assertEqual(store.query([initial, revision, replaced])["nodes"], [])

    def test_scope_rules_apply_to_scan_lookup_and_open(self):
        self.write_file("课程/可见.txt", b"public")
        self.write_file("课程/临时/私有.txt", b"private")
        self.write_file(".git/config", b"ignored")
        outside = self.base / "outside.txt"
        outside.write_bytes(b"outside")
        store = GraphStore.create(self.db, self.root, excludes=["课程/临时"])
        self.assertEqual(store.scan()["files"], 1)
        for relative in ("课程/临时/私有.txt", ".git/config", "../outside.txt", str(outside)):
            with self.subTest(path=relative):
                with self.assertRaises(ScopeError):
                    store.locate(relative)
                with self.assertRaises(ScopeError):
                    store.open_file(relative)
        self.assertEqual([r["path"] for r in store.iter_files()], ["课程/可见.txt"])

    def test_index_must_be_outside_corpus(self):
        unsafe_db = self.root / "索引.sqlite"
        with self.assertRaises(ValueError):
            GraphStore.create(unsafe_db, self.root)
        self.assertFalse(unsafe_db.exists())

    @unittest.skipUnless(os.name == "nt", "Windows extended-length path spelling")
    def test_index_inside_corpus_with_mixed_path_prefixes(self):
        prefix = "\\\\?\\"
        root = self.root
        db = root / "索引.sqlite"
        cases = ((Path(prefix + str(root)), db), (root, Path(prefix + str(db))))
        for root_arg, db_arg in cases:
            with self.subTest(root=root_arg, db=db_arg):
                with self.assertRaises(ValueError):
                    GraphStore.create(db_arg, root_arg)
                self.assertFalse(db.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX scandir entry metadata")
    def test_excluded_entry_is_skipped_before_stat(self):
        store = GraphStore.create(self.db, self.root)
        entry = SimpleNamespace(name=".git", stat=Mock(side_effect=AssertionError("excluded entry stat")))
        with patch("atlas.fs_posix.os.scandir", return_value=nullcontext([entry])) as list_entries:
            result = store.scan()
        list_entries.assert_called_once()
        entry.stat.assert_not_called()
        self.assertEqual(result["files"], 0)
        self.assertEqual(result["skipped_entries"], 1)

    def test_replaced_root_is_rejected(self):
        relative = "讲义.txt"
        self.write_file(relative, b"original")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        file_id = store.locate(relative)
        self.root.rename(self.base / "原目录")
        self.write_file(relative, b"replacement")
        with self.assertRaises(ScopeError):
            store.locate(relative)
        with self.assertRaises(ScopeError):
            store.open_file(relative)
        with self.assertRaises(ScopeError):
            store.query([file_id])
        with self.assertRaises(ScopeError):
            store.scan()
        with self.assertRaises(ScopeError):
            GraphStore.create(self.db, self.root)

    def test_directory_link_is_outside_scope(self):
        relative = "课程/讲义.txt"
        self.write_file(relative, b"inside")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        file_id = store.locate(relative)
        self.assertIsNotNone(file_id)

        directory = self.root / "课程"
        target = self.base / "original-course"
        directory.rename(target)
        if os.name == "nt":
            self.make_junction(directory, target)
        else:
            directory.symlink_to(target, target_is_directory=True)
            self.addCleanup(directory.unlink)
        # The file still has its indexed identity, but reaching it now crosses the link.
        self.assertIsNone(store.locate(relative))
        with self.assertRaises(ScopeError):
            store.open_file(relative)
        self.assertEqual(store.query([file_id])["nodes"], [])
        self.assertEqual(store.scan()["files"], 0)
        self.assertEqual((target / "讲义.txt").read_bytes(), b"inside")

    def test_file_symlink_is_skipped(self):
        target = self.base / "outside.txt"
        target.write_bytes(b"outside")
        link = self.root / "别名.txt"
        try:
            link.symlink_to(target)
        except OSError as error:
            if os.name == "nt" and getattr(error, "winerror", None) == 1314:
                self.skipTest("Creating a Windows file symlink requires Developer Mode or privilege")
            raise
        self.addCleanup(link.unlink)
        store = GraphStore.create(self.db, self.root)
        self.assertEqual(store.scan()["files"], 0)
        self.assertIsNone(store.locate(link.name))
        with self.assertRaises(ScopeError):
            store.open_file(link.name)

    def test_w3_relations_use_scanned_paths_and_survive_reopening(self):
        old, new = "项目/草稿/讲义_v1.md", "项目/提交/讲义_v2.md"
        self.write_file(old, b"draft")
        self.write_file(new, b"final")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        rebuild(store, project_roots={"项目": "课程项目"})
        store = GraphStore(self.db)
        old_id, new_id = store.locate(old), store.locate(new)
        self.assertIsNotNone(old_id)
        self.assertIsNotNone(new_id)
        graph = store.query([old_id], ["NEXT_VERSION", "IN_PROJECT"], hops=2)
        project, = [n for n in graph["nodes"] if n["type"] == "project"]
        self.assertEqual(project["name"], "课程项目")
        edges = {(e["src"], e["rel"], e["dst"]) for e in graph["edges"]}
        self.assertEqual(edges, {
            (old_id, "NEXT_VERSION", new_id),
            (old_id, "IN_PROJECT", project["id"]),
            (new_id, "IN_PROJECT", project["id"]),
        })
        self.assertTrue(all(e["evidence"] for e in graph["edges"]))
        exported = store.export()["edges"]
        for edge in graph["edges"]:
            self.assertIn(edge, exported)

    @unittest.skipUnless(os.name == "nt", "Windows path rules")
    def test_windows_excludes_and_reserved_names(self):
        self.write_file(".GiT/config", b"metadata")
        self.write_file("Course/CACHE/notes.txt", b"cached")
        self.write_file("Course/live.txt", b"live")
        store = GraphStore.create(self.db, self.root, excludes=["course/cache"])
        self.assertEqual(store.scan()["files"], 1)
        for name in (".GiT/config", "Course/CACHE/notes.txt", "Course/live.txt:other",
                     "Course/NUL.txt", "Course/CON", "Course/live.txt.", "Course/live.txt "):
            with self.subTest(path=name), self.assertRaises(ScopeError):
                store.locate(name)

    def test_metadata_change_retains_content_identity_and_readable_stream(self):
        path = self.write_file("notes.txt", b"unchanged contents")
        original = path.stat()
        store = GraphStore.create(self.db, self.root)
        with path.open("rb") as probe:
            original_change_time = store.scope.stat_file(probe).st_ctime_ns
        store.scan()
        file_id = store.locate(path.name)
        self.assertIsNotNone(file_id)
        os.utime(path, ns=(original.st_atime_ns + 1_000_000_000, original.st_mtime_ns))
        self.assertEqual(path.stat().st_mtime_ns, original.st_mtime_ns)
        with path.open("rb") as probe:
            self.assertNotEqual(store.scope.stat_file(probe).st_ctime_ns, original_change_time)
        self.assertEqual(store.locate(path.name), file_id)
        with store.open_file(path.name) as stream:
            self.assertEqual(stream.read(), b"unchanged contents")

    def test_in_place_content_change_with_original_mtime(self):
        path = self.write_file("notes.txt", b"draft A")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        old_id = store.locate(path.name)
        original = path.stat()
        path.write_bytes(b"draft B")
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertEqual(path.stat().st_mtime_ns, original.st_mtime_ns)
        self.assertIsNone(store.locate(path.name))
        with self.assertRaises(ScopeError):
            store.open_file(path.name)
        store.scan()
        new_id = store.locate(path.name)
        self.assertIsNotNone(new_id)
        self.assertNotEqual(new_id, old_id)

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_cannot_bind_index_to_a_junction(self):
        redirected = self.base / "redirected"
        self.make_junction(redirected, self.root)
        with self.assertRaises(PermissionError):
            GraphStore.create(self.db, redirected)
        self.assertFalse(self.db.exists())

    def make_hard_link(self, path, target):
        try:
            path.hardlink_to(target)
        except OSError as error:
            if error.errno in (errno.EPERM, errno.EACCES, errno.ENOTSUP) or getattr(error, "winerror", None) == 50:
                self.skipTest(f"Cannot create hard links on this test volume: {error}")
            raise

    def test_hard_link_only_exposes_in_scope_location(self):
        external = self.base / "sibling.txt"
        external.write_bytes(b"shared contents")
        path = self.root / "inside.txt"
        self.make_hard_link(path, external)
        store = GraphStore.create(self.db, self.root)
        self.assertEqual(store.scan()["files"], 1)
        file_id = store.locate(path.name)
        self.assertIsNotNone(file_id)
        record, = store.query([file_id], hops=0)["nodes"]
        self.assertEqual([p["path"] for p in record["props"]["locations"]], [path.name])
        path.unlink()
        self.assertTrue(external.is_file())
        self.assertEqual(store.query([file_id], hops=0)["nodes"], [])

    def test_rescan_refreshes_both_hard_links_after_writing_via_second_name(self):
        original = self.write_file("a-original.txt", b"1")
        alias = self.root / "b-alias.txt"
        self.make_hard_link(alias, original)
        store = GraphStore.create(self.db, self.root)
        self.assertEqual(store.scan()["files"], 2)
        old_id = store.locate(original.name)
        self.assertIsNotNone(old_id)
        self.assertEqual(store.locate(alias.name), old_id)

        updated = b"1234"
        alias.write_bytes(updated)
        scan = store.scan()
        self.assertEqual(scan["files"], 2)
        self.assertGreaterEqual(scan["hashed"], 1)
        new_id = "f:" + hashlib.sha1(updated).hexdigest()[:16]
        self.assertNotEqual(new_id, old_id)
        for path in (original, alias):
            with self.subTest(path=path.name):
                self.assertEqual(store.locate(path.name), new_id)
                with store.open_file(path.name) as stream:
                    self.assertEqual(stream.read(), updated)
        self.assertEqual(store.scan()["reused"], 2)

    @unittest.skipUnless(os.name == "nt", "Windows share modes")
    def test_read_stream_prevents_concurrent_write_and_replace(self):
        path = self.write_file("notes.txt", b"original")
        other = self.base / "replacement.txt"
        other.write_bytes(b"new")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        with store.open_file(path.name) as stream:
            with self.assertRaises(PermissionError):
                path.write_bytes(b"overwrite")
            with self.assertRaises(PermissionError):
                other.replace(path)
            self.assertEqual(stream.read(), b"original")
        other.replace(path)
        self.assertEqual(path.read_bytes(), b"new")

    def test_large_file_identities_survive_sqlite_round_trip(self):
        volume = (1 << 63) + 7
        index = (1 << 127) + 11
        info = SimpleNamespace(st_dev=volume, st_ino=index)
        identity = file_identity(info)
        for device, inode in ((7, index), (volume, 11), (volume, (1 << 64) + 11)):
            self.assertNotEqual(identity, file_identity(SimpleNamespace(st_dev=device, st_ino=inode)))
        with patch("atlas.store.inspect_root", return_value=info):
            GraphStore.create(self.db, self.root)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT device, inode FROM config").fetchone(), identity)
        self.assertEqual(GraphStore(self.db).scope.identity, identity)
