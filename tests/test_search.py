"""Search the scanned file index through GraphStore's public API."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atlas.scope import ScopeError
from atlas.store import GraphStore


class FileSearchTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "语料"
        self.root.mkdir()
        self.database = base / "atlas.sqlite"
        self.store = GraphStore.create(self.database, self.root)

    def write_file(self, relative, content=None):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative if content is None else content, encoding="utf-8")
        return path

    def test_exact_matches_rank_first_and_old_locate_stays_exact(self):
        first = "课程/Slides/期中报告.PPTX"
        second = "其他/期中报告.PPTX"
        for path in (first, second, "旧版/期中报告.PPTX.bak"):
            self.write_file(path)
        self.store.scan()

        result = self.store.search_files(r"课程\sLiDeS\期中报告.pptx")
        hit = result["hits"][0]
        self.assertEqual(hit["path"], first)
        self.assertEqual(hit["file_id"], self.store.locate(first))
        self.assertTrue({"score", "why", "confidence", "aliases"} <= hit.keys())
        self.assertTrue(hit["why"])
        self.assertIsNone(self.store.locate("期中报告.PPTX"))
        self.assertIsNone(self.store.locate("不存在.PPTX"))

        hits = self.store.search_files("期中报告.pptx")["hits"]
        self.assertEqual({item["path"] for item in hits[:2]}, {first, second})
        meta = result["meta"]
        self.assertIsNone(meta["tokens"])
        self.assertEqual(meta["token_count_method"], "not_measured")
        self.assertGreaterEqual(meta["ms"], 0)
        self.assertTrue({"matched_locations", "checked_locations", "stale_locations",
                         "truncated", "has_more"} <= meta.keys())

    def test_all_query_words_must_match(self):
        for path in ("财务课程/期末讲义.md", "财务课程/预算.md", "其他/期末讲义.md"):
            self.write_file(path)
        self.store.scan()
        result = self.store.search_files("  讲义   财务  ")
        self.assertEqual([item["path"] for item in result["hits"]], ["财务课程/期末讲义.md"])

    def test_group_matching_aliases_by_content_and_preserve_exact_requested_path(self):
        first = "原件/报告.md"
        copy = "备份/报告.md"
        other = "对照/报告.md"
        for path in (first, copy, "另存/资料.md"):
            self.write_file(path, "相同正文")
        self.write_file(other, "独立稿件")
        self.store.scan()

        result = self.store.search_files("报告.md")
        shared = self.store.locate(first)
        separate = self.store.locate(other)
        self.assertNotEqual(shared, separate)
        self.assertEqual(len(result["hits"]), 2)
        hits = {hit["file_id"]: hit for hit in result["hits"]}
        self.assertEqual(set(hits), {shared, separate})
        merged = hits[shared]
        self.assertEqual({merged["path"], *merged["aliases"]}, {first, copy})
        self.assertEqual(hits[separate]["path"], other)
        self.assertEqual(hits[separate]["aliases"], [])
        for path in (first, copy):
            with self.subTest(path=path):
                exact = self.store.search_files(path)["hits"][0]
                self.assertEqual((exact["file_id"], exact["path"]), (shared, path))

    def test_limit_returned_aliases_to_three_live_paths(self):
        names = [f"备份{n}/会议.md" for n in range(6)]
        for path in names:
            self.write_file(path, "同一份会议纪要")
        self.store.scan()
        (self.root / names[0]).unlink()
        result = self.store.search_files("会议.md")
        hit, = result["hits"]
        self.assertEqual(len(hit["aliases"]), 3)
        visible = {hit["path"], *hit["aliases"]}
        self.assertEqual(len(visible), 4)
        self.assertTrue(visible <= set(names[1:]))
        self.assertTrue(result["meta"]["aliases_truncated"])
        self.assertIs(result["meta"]["has_more"], False)
        self.assertIs(result["meta"]["truncated"], False)

    def test_original_spelling_wins_for_unicode_equivalent_aliases(self):
        paths = ("课程/A.md", "课程/Ａ.md")
        for path in paths:
            self.write_file(path, "同一份课程笔记")
        self.assertEqual(self.store.scan()["files"], 2)
        for path in paths:
            for query in (path, Path(path).name):
                with self.subTest(query=query):
                    hit, = self.store.search_files(query)["hits"]
                    self.assertEqual(hit["path"], path)

    def test_unchecked_alias_alone_does_not_imply_more_files(self):
        for path in ("原件/讲义.md", "副本/讲义.md"):
            self.write_file(path, "同一份讲义")
        self.store.scan()
        result = self.store.search_files("讲义.md", max_checks=1)
        hit, = result["hits"]
        self.assertEqual(hit["aliases"], [])
        self.assertEqual(result["meta"]["checked_locations"], 1)
        self.assertIs(result["meta"]["has_more"], False)
        self.assertIs(result["meta"]["aliases_truncated"], True)

    def test_stale_top_matches_do_not_take_places_from_live_files(self):
        deleted = self.write_file("A/计划.md")
        edited = self.write_file("B/计划.md")
        lower_ranked = {"C/计划.md.bak", "D/计划.md.txt"}
        for path in lower_ranked:
            self.write_file(path)
        self.store.scan()
        deleted.unlink()
        edited.write_text("新内容长度已经改变", encoding="utf-8")
        result = self.store.search_files("计划.md", limit=2)
        self.assertEqual({hit["path"] for hit in result["hits"]}, lower_ranked)
        self.assertEqual(result["meta"]["stale_locations"], 2)

    def test_external_scan_is_visible_to_existing_reader(self):
        self.write_file("早期/共享记录.txt")
        self.store.scan()
        self.assertEqual(len(self.store.search_files("共享记录")["hits"]), 1)
        added = "新目录/共享记录2.txt"
        self.write_file(added)
        GraphStore(self.database).scan()
        result = self.store.search_files("共享记录")
        self.assertEqual({hit["path"] for hit in result["hits"]}, {"早期/共享记录.txt", added})

    def test_incomplete_empty_result_reports_budget_exhaustion(self):
        path = self.write_file("A/预算.md")
        self.write_file("B/预算.md.bak")
        self.store.scan()
        path.unlink()
        result = self.store.search_files("预算.md", limit=1, max_checks=1)
        self.assertEqual(result["hits"], [])
        self.assertEqual(result["meta"]["checked_locations"], 1)
        self.assertEqual(result["meta"]["stale_locations"], 1)
        self.assertIsNone(result["meta"]["has_more"])
        self.assertTrue(result["meta"]["truncated"])
        complete = self.store.search_files("预算.md")
        self.assertEqual([h["path"] for h in complete["hits"]], ["B/预算.md.bak"])
        self.assertIs(complete["meta"]["has_more"], False)
        self.assertIs(complete["meta"]["truncated"], False)

    def test_distinct_results_beyond_limit_are_reported(self):
        for path in ("一/清单.txt", "二/清单.txt"):
            self.write_file(path)
        self.store.scan()
        result = self.store.search_files("清单", limit=1)
        self.assertEqual(len(result["hits"]), 1)
        self.assertIs(result["meta"]["has_more"], True)
        self.assertTrue(result["meta"]["truncated"])

    def test_search_rejects_a_replaced_corpus_root(self):
        self.write_file("讲义.txt")
        self.store.scan()
        self.root.rename(self.root.with_name("原目录"))
        self.write_file("讲义.txt", "新目录中的文件")
        with self.assertRaises(ScopeError):
            self.store.search_files("讲义.txt")

    def test_search_drops_a_path_whose_directory_became_a_link(self):
        relative = "课程/讲义.txt"
        self.write_file(relative)
        self.store.scan()
        self.assertEqual(self.store.search_files("讲义.txt")["hits"][0]["path"], relative)

        directory = self.root / "课程"
        moved = self.root / "归档"
        directory.rename(moved)
        if os.name == "nt":
            from _winapi import CreateJunction

            try:
                CreateJunction(str(moved), str(directory))
            except OSError as error:
                if error.winerror in (5, 50, 1314):
                    self.skipTest(f"Cannot create a junction on this test volume: {error}")
                raise
            self.addCleanup(directory.rmdir)
        else:
            directory.symlink_to(moved, target_is_directory=True)
            self.addCleanup(directory.unlink)

        result = self.store.search_files("讲义.txt")
        self.assertEqual(result["hits"], [])
        self.assertEqual(result["meta"]["stale_locations"], 1)
        self.assertIs(result["meta"]["truncated"], False)
        self.assertTrue((moved / "讲义.txt").is_file())

    def test_rejects_invalid_query_limit_and_check_budget(self):
        for query in ("", "  \t  ", None, "bad\0query", "x" * 513, " ".join(["x"] * 33)):
            with self.subTest(query=query), self.assertRaises((TypeError, ValueError)):
                self.store.search_files(query)
        for key, values in (("limit", (0, 51, True, 1.5)), ("max_checks", (0, 5001, True, 1.5))):
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises((TypeError, ValueError)):
                    self.store.search_files("查询", **{key: value})
        result = self.store.search_files("查询", limit=50, max_checks=5000)
        self.assertEqual(result["hits"], [])
        self.assertFalse(result["meta"]["truncated"])
