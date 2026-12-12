"""Read tool regressions using a temporary, on-disk Atlas index."""

import codecs
from contextlib import closing, redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from atlas.cli import main
from atlas.scope import ScopeError
from atlas.store import GraphStore


class ReadTextTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "语料"
        self.root.mkdir()
        self.db = self.base / "index.sqlite"
        self.store = GraphStore.create(self.db, self.root, excludes=["excluded"])

    def index(self, files):
        for name, content in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.store.scan()

    def assert_error_result(self, result, code):
        self.assertEqual(result["hits"], [])
        self.assertEqual(result["meta"]["status"], code)
        self.assertFalse(result["meta"]["truncated"])
        self.assertEqual(result["error"]["code"], code)
        self.assertTrue(result["error"]["message"])
        self.assertNotIn("PRIVATE_SENTINEL", json.dumps(result, ensure_ascii=False))

    def test_success_contract_and_unmodified_unicode(self):
        relative = "课程/讲义.md"
        text = "English\t中文📄\r\n"
        data = text.encode()
        file_id = "f:" + hashlib.sha1(data).hexdigest()[:16]
        self.index({relative: data})
        result = self.store.read_text(relative, expected_file_id=file_id)
        hit, = result["hits"]
        self.assertEqual((hit["path"], hit["file_id"], hit["text"]), (relative, file_id, text))
        self.assertEqual(codecs.lookup(hit["encoding"]).name, "utf-8")
        self.assertIsInstance(hit["score"], (float, int))
        self.assertTrue(hit["why"])
        self.assertTrue(0 <= hit["confidence"] <= 1)
        meta = result["meta"]
        for key, expected in (
            ("status", "ok"), ("file_size_bytes", len(data)), ("bytes_read", len(data)),
            ("characters_returned", len(text)), ("max_bytes", 4096), ("max_chars", 2000),
            ("truncated", False), ("truncation_reasons", []), ("tokens", None),
            ("token_count_method", "not_measured"), ("index_generation", 1),
        ):
            with self.subTest(key=key):
                self.assertEqual(meta[key], expected)
        self.assertGreaterEqual(meta["ms"], 0)
        self.store.scan()
        self.assertEqual(self.store.read_text(relative)["meta"]["index_generation"], 2)

    def test_empty_file_and_exact_byte_and_character_limits(self):
        self.index({"empty": b"", "exact.txt": "中📄".encode()})
        for path, byte_cap, char_cap, expected in (("empty", 1, 1, ""), ("exact.txt", 7, 2, "中📄")):
            with self.subTest(path=path):
                result = self.store.read_text(path, max_bytes=byte_cap, max_chars=char_cap)
                self.assertEqual(result["hits"][0]["text"], expected)
                self.assertEqual(result["meta"]["bytes_read"], len(expected.encode()))
                self.assertFalse(result["meta"]["truncated"])
                self.assertEqual(result["meta"]["truncation_reasons"], [])

    def test_utf8_bom_and_partial_multibyte_sequences_at_budget_boundary(self):
        self.index({"notes.txt": codecs.BOM_UTF8 + "中📄Z".encode()})
        for cap, prefix in ((1, ""), (2, ""), (3, ""), (4, ""), (5, ""),
                            (6, "中"), (9, "中"), (10, "中📄"), (11, "中📄Z")):
            with self.subTest(cap=cap):
                result = self.store.read_text("notes.txt", max_bytes=cap)
                hit, = result["hits"]
                meta = result["meta"]
                self.assertEqual(hit["text"], prefix)
                if cap >= len(codecs.BOM_UTF8):
                    self.assertEqual(codecs.lookup(hit["encoding"]).name, "utf-8-sig")
                self.assertEqual(meta["bytes_read"], cap)
                self.assertEqual(meta["characters_returned"], len(prefix))
                self.assertEqual(meta["truncated"], cap < 11)
                self.assertEqual(meta["truncation_reasons"], ["byte_limit"] if cap < 11 else [])

    def test_character_limit_counts_codepoints_and_reports_combined_limits(self):
        self.index({"note": "A📄中Ztail".encode()})
        for cap, reasons in ((65536, {"character_limit"}), (9, {"byte_limit", "character_limit"})):
            with self.subTest(cap=cap):
                result = self.store.read_text("note", max_chars=2, max_bytes=cap)
                self.assertEqual(result["hits"][0]["text"], "A📄")
                self.assertEqual(result["meta"]["characters_returned"], 2)
                self.assertTrue(result["meta"]["truncated"])
                self.assertEqual(set(result["meta"]["truncation_reasons"]), reasons)

    def test_hard_byte_budget_is_enforced_on_os_reads_including_short_reads(self):
        self.index({"large.txt": b"x" * 8192})
        native_read = os.read
        cap = 17
        consumed = 0

        def short_read(fd, count):
            nonlocal consumed
            self.assertLessEqual(count, cap - consumed, "read requested bytes past the budget")
            data = native_read(fd, min(3, count))
            consumed += len(data)
            return data

        with patch.object(os, "read", side_effect=short_read):
            result = self.store.read_text("large.txt", max_bytes=cap)
        self.assertEqual(consumed, cap)
        self.assertEqual(result["meta"]["bytes_read"], consumed)
        self.assertEqual(result["hits"][0]["text"], "x" * cap)
        self.assertEqual(result["meta"]["truncation_reasons"], ["byte_limit"])

    def test_text_extensions_open_as_data(self):
        names = ("README", "doc.MD", "a.txt", "a.py", "a.json", "a.ipynb", "a.csv", "a.html",
                 "a.css", "a.js", "a.xml", "a.svg", "a.rst", "a.yaml", "a.yml", "a.toml",
                 "a.ini", "a.cfg", "a.log", "a.sh", "a.tex")
        self.index(dict.fromkeys(names, b"plain text"))
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(self.store.read_text(name)["hits"][0]["text"], "plain text")

    def test_unsupported_results_never_expose_a_decoded_prefix(self):
        sentinel = b"PRIVATE_SENTINEL"
        files = {name: sentinel for name in ("doc.pdf", "slides.pptx", "data.xlsx", "pic.png", "pack.zip")}
        files.update({"embedded-null.txt": sentinel + b"\x00", "control.csv": sentinel + b"\x01",
                      "bad.md": sentinel + b"\xff", "invalid-byte.txt": b"A\xe2XAB",
                      "partial.txt": sentinel + b"\xf0\x9f", "half-bom.txt": codecs.BOM_UTF8[:2]})
        for enc in ("utf-16", "utf-32"):
            files[enc + ".txt"] = "PRIVATE_SENTINEL".encode(enc)
        self.index(files)
        for name in files:
            is_format = name in ("doc.pdf", "slides.pptx", "data.xlsx", "pic.png", "pack.zip",
                                 "embedded-null.txt", "control.csv")
            with self.subTest(name=name):
                self.assert_error_result(self.store.read_text(name),
                                         "unsupported_format" if is_format else "unsupported_encoding")
        # A bad sequence inside the byte window cannot be mistaken for a
        # valid character whose continuation lies beyond the window.
        self.assert_error_result(self.store.read_text("invalid-byte.txt", max_bytes=3),
                                 "unsupported_encoding")
        prefix = self.store.read_text("bad.md", max_bytes=3)
        self.assertEqual(prefix["hits"][0]["text"], "PRI")
        self.assertEqual(prefix["meta"]["truncation_reasons"], ["byte_limit"])

    def test_invalid_budgets_and_expected_id(self):
        self.index({"ok": b"ok"})
        for field, values in (("max_bytes", (True, 0, -1, 65537, 3.5)),
                              ("max_chars", (False, 0, -1, 16001, "4")),
                              ("expected_file_id", ("", "f:1", "f:zzzzzzzzzzzzzzzz", True))):
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises((ValueError, TypeError)):
                    self.store.read_text("ok", **{field: value})
        self.assertEqual(self.store.read_text("ok", max_bytes=65536, max_chars=16000)["meta"]["status"], "ok")

    def test_scope_changes_and_mismatching_file_id_reject_before_read(self):
        self.index({"ok.txt": b"original", "excluded/secret.txt": b"PRIVATE_SENTINEL",
                    "changed.txt": b"old", "removed.txt": b"removed"})
        (self.root / "changed.txt").write_bytes(b"a longer replacement")
        (self.root / "removed.txt").unlink()
        (self.root / "new.pdf").write_bytes(b"not yet indexed")
        with patch.object(os, "read", side_effect=AssertionError("must reject before reading")):
            for name in ("../outside.txt", str(self.root / "ok.txt"), "excluded/secret.txt",
                         "changed.txt", "removed.txt", "new.pdf"):
                with self.subTest(name=name), self.assertRaises(ScopeError):
                    self.store.read_text(name)
            with self.assertRaises(ScopeError):
                self.store.read_text("ok.txt", expected_file_id="f:0000000000000000")

    def test_ctime_only_drift_refuses_bounded_read_but_legacy_open_can_rehash(self):
        self.index({"notes.txt": b"same contents"})
        # Model a last scan that recorded an earlier change time; all other
        # signature components and the stored content digest still match.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE locations SET ctime_ns=ctime_ns-1000 WHERE path='notes.txt'")
        with patch.object(hashlib, "file_digest", side_effect=AssertionError("unexpected full hash")), \
             patch.object(os, "read", side_effect=AssertionError("unexpected prefix read")):
            with self.assertRaises(ScopeError):
                self.store.read_text("notes.txt")
        with self.store.open_file("notes.txt") as stream:
            self.assertEqual(stream.read(), b"same contents")

    def test_change_after_read_is_rejected_for_handle_path_and_root(self):
        self.index({"notes.txt": b"PRIVATE_SENTINEL"})
        for check in ("stat_file", "lstat", "open_root"):
            with self.subTest(check=check):
                did_read = False
                native_read = os.read
                original = getattr(self.store.scope, check)

                def read_then_change(fd, count):
                    nonlocal did_read
                    data = native_read(fd, count)
                    did_read = True
                    return data

                def changed_state(*args, **kwargs):
                    if not did_read:
                        return original(*args, **kwargs)
                    if check == "stat_file":
                        actual = original(*args, **kwargs)
                        attrs = {key: getattr(actual, key) for key in
                                 ("st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns")}
                        attrs["st_ctime_ns"] += 1000
                        return SimpleNamespace(**attrs)
                    raise FileNotFoundError("fixture changed after read")

                with patch.object(os, "read", side_effect=read_then_change), \
                     patch.object(self.store.scope, check, side_effect=changed_state):
                    with self.assertRaises(ScopeError):
                        self.store.read_text("notes.txt")
                self.assertTrue(did_read)

    def test_cli_success_format_error_and_scope_error(self):
        self.index({"课程.txt": "甲乙".encode(), "file.pdf": b"PRIVATE_SENTINEL"})
        file_id = self.store.locate("课程.txt")
        cases = [(["--file-id", file_id, "--max-bytes", "6", "--max-chars", "1", "课程.txt"], 0),
                 (["file.pdf"], 1), (["missing.txt"], 1)]
        for args, expected_code in cases:
            with self.subTest(args=args):
                out, err = StringIO(), StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = main(["read", "--db", str(self.db), *args])
                self.assertEqual(code, expected_code)
                if args[-1] == "missing.txt":
                    self.assertEqual(out.getvalue(), "")
                    self.assertTrue(err.getvalue())
                elif expected_code:
                    self.assert_error_result(json.loads(out.getvalue()), "unsupported_format")
                else:
                    self.assertEqual(json.loads(out.getvalue())["hits"][0]["text"], "甲")

    def test_cli_json_preserves_unicode_through_ascii_stdout(self):
        self.index({"讲义.txt": "中📄".encode()})
        with BytesIO() as sink, TextIOWrapper(sink, encoding="ascii") as out:
            with redirect_stdout(out):
                code = main(["read", "--db", str(self.db), "讲义.txt"])
            out.flush()
            result = json.loads(sink.getvalue().decode("ascii"))
        self.assertEqual(code, 0)
        hit, = result["hits"]
        self.assertEqual((hit["path"], hit["text"]), ("讲义.txt", "中📄"))


if __name__ == "__main__":
    unittest.main()
