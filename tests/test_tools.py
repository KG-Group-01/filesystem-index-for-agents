"""Public tool discovery and calls on a temporary Atlas corpus and SQLite graph."""

from contextlib import closing
import errno
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atlas.contract import directory_id
from atlas.scope import ScopeError
from atlas.store import GraphStore
from atlas.tools import ToolRegistry, UnknownToolError


WORK = "w:000000000001"
PROJECT = "p:00000002"
CLASS = "c:0003"
TOOL_NAMES = {"map", "locate", "versions", "expand", "project", "why", "read"}


def edge(src, rel, dst, *witnesses):
    return {"src": src, "rel": rel, "dst": dst, "confidence": 0.95,
            "evidence": [{"kind": "manual", "refs": [src, dst, *witnesses], "detail": "课程校对"}]}


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "语料"
        self.root.mkdir()
        self.db = self.base / "index.sqlite"
        self.store = GraphStore.create(self.db, self.root, excludes=["private"])
        self.tools = ToolRegistry(self.store)
        for name, body in (("起稿.md", "开头📄"), ("二稿.txt", "中间"), ("定稿.txt", "结尾"),
                           ("旁证.md", "独立见证"), ("未关联.txt", "无关"),
                           ("幻灯.pdf", "DO_NOT_RETURN"), ("private/密码.txt", "DO_NOT_RETURN")):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(body, encoding="utf-8")
        self.store.scan()
        self.a, self.b, self.c, self.witness, self.other = (
            self.store.locate(name) for name in ("起稿.md", "二稿.txt", "定稿.txt", "旁证.md", "未关联.txt"))
        self.store.apply_graph(
            nodes=[{"id": WORK, "type": "work", "name": "报告作品"},
                   {"id": PROJECT, "type": "project", "name": "课程项目"},
                   {"id": CLASS, "type": "file_class", "name": "文本"}],
            edges=[edge(self.a, "NEXT_VERSION", self.b, self.witness),
                   edge(self.b, "NEXT_VERSION", self.c),
                   edge(self.a, "IN_WORK", WORK),
                   edge(WORK, "IN_PROJECT", PROJECT, self.witness),
                   edge(self.b, "IN_PROJECT", PROJECT),
                   edge(self.c, "IN_CLASS", CLASS)])

    def call(self, name, arguments=None, *, status="ok"):
        response = self.tools.call(name, arguments)
        text_part, = response["content"]
        self.assertEqual(text_part["type"], "text")
        result = response["structuredContent"]
        self.assertEqual(json.loads(text_part["text"]), result)
        self.assertIs(response["isError"], status == "error")
        self.assertIsInstance(result["hits"], list)
        self.assertEqual((result["meta"]["tool"], result["meta"]["status"]), (name, status))
        self.assertTrue({"index_generation", "ms", "tokens", "truncated", "has_more"} <= result["meta"].keys())
        for hit in result["hits"]:
            self.assertTrue({"path", "file_id", "score", "why", "confidence"} <= hit.keys())
            self.assertIsInstance(hit["why"], list)
            self.assertTrue(all(isinstance(reason, str) for reason in hit["why"]))
            self.assertTrue(0 <= hit["confidence"] <= 1)
        if status == "error":
            self.assertEqual(result["hits"], [])
            self.assertTrue(result["error"]["code"])
            self.assertTrue(result["error"]["message"])
        else:
            self.assertNotIn("error", result)
            self.assertIsNone(result["meta"]["tokens"])
            self.assertEqual(result["meta"]["token_count_method"], "not_measured")
        return result

    def assert_steps(self, hit, expected):
        self.assertEqual(hit["via"]["hops"], len(expected))
        steps = hit["via"]["steps"]
        self.assertEqual([(s["src"], s["rel"], s["dst"], s["direction"]) for s in steps], expected)
        self.assertTrue(all(s["evidence"] and 0 <= s["confidence"] <= 1 for s in steps))

    def test_discovery_exposes_seven_read_only_tools_and_schema_contract(self):
        tools = self.tools.list_tools()
        self.assertIsInstance(tools, list)
        self.assertCountEqual([t["name"] for t in tools], TOOL_NAMES)
        inputs = {}
        for tool in tools:
            with self.subTest(name=tool["name"]):
                self.assertTrue(tool["description"])
                self.assertIs(tool["annotations"]["readOnlyHint"], True)
                inp, out = tool["inputSchema"], tool["outputSchema"]
                self.assertEqual(inp["type"], "object")
                self.assertIs(inp["additionalProperties"], False)
                inputs[tool["name"]] = inp["properties"]
                self.assertEqual(out["type"], "object")
                self.assertTrue({"hits", "meta"} <= set(out["required"]))
                self.assertTrue({"hits", "meta", "error"} <= out["properties"].keys())
        for name, param, low, high in (("locate", "limit", 1, 50), ("locate", "max_checks", 1, 5000),
                                       ("expand", "hops", 0, 2), ("expand", "max_edges", 1, 5000),
                                       ("read", "max_bytes", 1, 65536), ("read", "max_chars", 1, 16000)):
            prop = inputs[name][param]
            self.assertEqual((prop["type"], prop["minimum"], prop["maximum"]), ("integer", low, high))
        self.assertEqual(inputs["expand"]["seeds"]["maxItems"], 10)
        # Discovery callers can annotate their returned definitions locally.
        # Mutating a returned definition must not change what others may call.
        inputs["read"]["path"]["type"] = "integer"
        fresh = next(t for t in self.tools.list_tools() if t["name"] == "read")
        self.assertEqual(fresh["inputSchema"]["properties"]["path"]["type"], "string")

    def test_unknown_tool_raises_protocol_error_bad_arguments_are_recoverable(self):
        probe = str(self.base / "DO_NOT_ECHO")
        with self.assertRaises(UnknownToolError) as caught:
            self.tools.call(probe, {})
        self.assertNotIn(probe, str(caught.exception))
        for name, args in (
            ("map", []), ("map", "x"), ("map", {"kind": "file"}),
            ("map", {"root": probe}), ("locate", {}), ("locate", {"query": True}),
            ("locate", {"query": "   "}), ("locate", {"query": "x" * 513}),
            ("locate", {"query": "起稿", "limit": True}), ("read", {"path": 7}),
            ("read", {"path": "起稿.md", "expected_file_id": "bad-id"}),
            ("read", {"path": "起稿.md", "max_bytes": False}),
            ("versions", {"file_id": WORK}), ("versions", {"file_id": self.a, "hops": 3}),
            ("expand", {"seeds": self.a}), ("expand", {"seeds": [self.a], "rel_types": ["CONTAINS"]}),
            ("expand", {"seeds": [self.a, self.a]}),
            ("expand", {"seeds": [self.a], "rel_types": ["IN_WORK", "IN_WORK"]}),
            ("expand", {"seeds": [f"f:{i:016x}" for i in range(11)]}),
            ("project", {"file_id": self.a, "project_id": PROJECT}),
            ("why", {"source_id": self.a, "target_id": self.a}),
            ("why", {"source_id": self.a, "target_id": self.b, "max_edges": 0}),
        ):
            with self.subTest(name=name, args=args):
                result = self.call(name, args, status="error")
                self.assertEqual(result["error"]["code"], "invalid_arguments")
                self.assertNotIn(probe, str(result))
        self.assertEqual(self.call("locate", {"query": "起稿"})["hits"][0]["file_id"], self.a)

    def test_locate_read_identifies_the_same_file_and_preserves_unicode(self):
        located, = self.call("locate", {"query": "起稿"})["hits"]
        self.assertEqual((located["file_id"], located["path"]), (self.a, "起稿.md"))
        preview = self.call("read", {"path": located["path"], "expected_file_id": self.a, "max_chars": 3})
        self.assertEqual(preview["hits"][0]["text"], "开头📄")
        self.assertFalse(preview["meta"]["truncated"])
        not_found = self.call("locate", {"query": "任何文件都没有的主题"}, status="empty")
        self.assertEqual(not_found["hits"], [])

    def test_read_errors_hide_absolute_paths_and_document_bodies(self):
        for args in ({"path": str(self.root / "起稿.md")}, {"path": "../index.sqlite"},
                     {"path": "private/密码.txt"}, {"path": "未索引.md"},
                     {"path": "起稿.md", "expected_file_id": self.other}, {"path": "幻灯.pdf"}):
            with self.subTest(args=args):
                result = self.call("read", args, status="error")
                message = result["error"]["message"]
                self.assertNotIn(str(self.root), message)
                self.assertNotIn(str(self.db), message)
                self.assertNotIn("DO_NOT_RETURN", str(result))
                if args["path"] == "幻灯.pdf":
                    self.assertEqual(result["error"]["code"], "unsupported_format")
        with patch.object(self.store, "read_text", side_effect=PermissionError(str(self.db))):
            result = self.call("read", {"path": "起稿.md"}, status="error")
            self.assertNotIn(str(self.db), result["error"]["message"])

    def test_map_and_project_resolve_live_direct_and_work_membership(self):
        listing = self.call("map")
        self.assertEqual({h["id"] for h in listing["hits"]}, {PROJECT, WORK, CLASS})
        works = self.call("map", {"kind": "work"})
        work, = works["hits"]
        self.assertEqual((work["id"], work["type"], work["name"]), (WORK, "work", "报告作品"))
        projects = self.call("project", {"file_id": self.a})
        project, = projects["hits"]
        self.assertEqual((project["id"], project["type"]), (PROJECT, "project"))
        self.assertIsNone(project["path"])
        self.assert_steps(project, [(self.a, "IN_WORK", WORK, "forward"),
                                    (WORK, "IN_PROJECT", PROJECT, "forward")])
        members = {h["file_id"]: h for h in self.call("project", {"project_id": PROJECT})["hits"]}
        self.assertEqual(set(members), {self.a, self.b})
        self.assert_steps(members[self.a], [(WORK, "IN_PROJECT", PROJECT, "reverse"),
                                            (self.a, "IN_WORK", WORK, "reverse")])
        self.assertEqual([h["id"] for h in self.call("project")["hits"]], [PROJECT])

    def test_versions_and_why_preserve_order_direction_and_distinguish_no_evidence(self):
        versions = {h["file_id"]: h for h in self.call("versions", {"file_id": self.a})["hits"]}
        self.assertEqual(set(versions), {self.b, self.c})
        ab = (self.a, "NEXT_VERSION", self.b, "forward")
        bc = (self.b, "NEXT_VERSION", self.c, "forward")
        self.assert_steps(versions[self.c], [ab, bc])
        reverse = self.call("versions", {"file_id": self.b, "hops": 1})
        to_a, = [h for h in reverse["hits"] if h["file_id"] == self.a]
        self.assert_steps(to_a, [(self.a, "NEXT_VERSION", self.b, "reverse")])
        why, = self.call("why", {"source_id": self.a, "target_id": self.c,
                                 "rel_types": ["NEXT_VERSION"]})["hits"]
        self.assert_steps(why, [ab, bc])
        for name, args in (("versions", {"file_id": self.other}), ("versions", {"file_id": self.a, "hops": 0}),
                           ("why", {"source_id": self.a, "target_id": self.other}),
                           ("why", {"source_id": self.a, "target_id": self.c, "rel_types": []})):
            with self.subTest(name=name, args=args):
                result = self.call(name, args, status="empty")
                self.assertEqual(result["hits"], [])
                self.assertIs(result["meta"]["has_more"], False)

    def test_stale_file_witness_withdraws_version_and_project_explanations(self):
        (self.root / "旁证.md").unlink()
        for name, args in (("versions", {"file_id": self.a}), ("project", {"file_id": self.a}),
                           ("why", {"source_id": self.a, "target_id": self.b, "rel_types": ["NEXT_VERSION"]})):
            with self.subTest(name=name):
                self.assertEqual(self.call(name, args, status="empty")["hits"], [])
        live_members = self.call("project", {"project_id": PROJECT})
        self.assertEqual([h["file_id"] for h in live_members["hits"]], [self.b])

    def test_shared_work_is_explained_separately_from_an_ordered_version_edge(self):
        self.store.apply_graph(edges=[edge(self.other, "IN_WORK", WORK)])
        versions = self.call("versions", {"file_id": self.a})
        peer, = [h for h in versions["hits"] if h["file_id"] == self.other]
        self.assert_steps(peer, [(self.a, "IN_WORK", WORK, "forward"),
                                 (self.other, "IN_WORK", WORK, "reverse")])
        why, = self.call("why", {"source_id": WORK, "target_id": self.other,
                                 "rel_types": ["IN_WORK"], "hops": 1})["hits"]
        self.assert_steps(why, [(self.other, "IN_WORK", WORK, "reverse")])

    def test_expand_keeps_verified_seeds_and_budget_limited_results_are_incomplete(self):
        args = {"seeds": [self.a], "rel_types": ["NEXT_VERSION"], "hops": 2}
        expanded = self.call("expand", args)
        self.assertEqual({h["file_id"] for h in expanded["hits"]}, {self.a, self.b, self.c})
        limited = self.call("expand", {**args, "max_checks": 1}, status="incomplete")
        self.assertEqual([h["file_id"] for h in limited["hits"]], [self.a])
        self.assertIsNone(limited["meta"]["has_more"])
        self.assertLessEqual(limited["meta"]["checked_locations"], 1)
        self.assertTrue(limited["meta"]["truncated"])
        no_proof = self.call("why", {"source_id": self.a, "target_id": self.c, "max_checks": 1,
                                     "rel_types": ["NEXT_VERSION"]}, status="incomplete")
        self.assertEqual(no_proof["hits"], [])
        self.assertIsNone(no_proof["meta"]["has_more"])

    def test_project_explanation_uses_one_snapshot_and_next_call_sees_new_graph(self):
        self.store.apply_graph(edges=[edge(self.a, "IN_PROJECT", PROJECT)])
        self.store.apply_graph(invalidate=[(self.a, "IN_PROJECT", PROJECT)])
        original = self.store.scope.lstat
        published = False
        with closing(sqlite3.connect(self.db)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")

            def publish_during_check(*args, **kwargs):
                nonlocal published
                info = original(*args, **kwargs)
                if not published:
                    with writer:
                        writer.execute("UPDATE config SET generation = generation + 1")
                        writer.execute("UPDATE edges SET active=(src=?) WHERE rel='IN_PROJECT'"
                                       " AND dst=? AND src IN (?,?)", (self.a, PROJECT, self.a, WORK))
                    published = True
                return info

            with patch.object(self.store.scope, "lstat", side_effect=publish_during_check):
                first = self.call("project", {"file_id": self.a})
        self.assertTrue(published)
        self.assertEqual(first["meta"]["index_generation"], 1)
        project, = first["hits"]
        self.assert_steps(project, [(self.a, "IN_WORK", WORK, "forward"), (WORK, "IN_PROJECT", PROJECT, "forward")])
        second = self.call("project", {"file_id": self.a})
        self.assertEqual(second["meta"]["index_generation"], 2)
        self.assert_steps(second["hits"][0], [(self.a, "IN_PROJECT", PROJECT, "forward")])

    def test_mutual_semantic_witnesses_require_independent_support(self):
        project, category = "p:00000044", "c:0066"
        self.store.apply_graph(
            nodes=[{"id": project, "type": "project", "name": "依赖类别"},
                   {"id": category, "type": "file_class", "name": "依赖项目"}],
            edges=[edge(self.a, "IN_PROJECT", project, category),
                   edge(self.b, "IN_CLASS", category, project),
                   edge(self.other, "NEXT_VERSION", self.c, project)])
        why = {"source_id": self.other, "target_id": self.c, "rel_types": ["NEXT_VERSION"]}
        for name, args in (("project", {"project_id": project}), ("versions", {"file_id": self.other}),
                           ("why", why)):
            with self.subTest(tool=name):
                self.assertEqual(self.call(name, args, status="empty")["hits"], [])
        self.assertNotIn(project, {h["id"] for h in self.call("map", {"kind": "project"})["hits"]})
        self.store.apply_graph(edges=[edge(self.witness, "IN_CLASS", category)])
        self.assertEqual([h["file_id"] for h in self.call("project", {"project_id": project})["hits"]], [self.a])
        hit, = self.call("why", why)["hits"]
        self.assert_steps(hit, [(self.other, "NEXT_VERSION", self.c, "forward")])

    def test_map_distinguishes_verified_extra_group_from_unchecked_metadata(self):
        page = self.call("map", {"limit": 1}, status="incomplete")
        self.assertEqual(len(page["hits"]), 1)
        self.assertIs(page["meta"]["has_more"], True)
        self.assertIs(page["meta"]["result_limit_reached"], True)

        # Over 4096 persisted groups precede a second supported class. The
        # bounded map cannot decide whether any unexamined group is supported.
        last = "c:9999"
        empty = ({"id": f"c:{n:04d}", "type": "file_class", "name": "未使用"}
                 for n in range(4100) if f"c:{n:04d}" != CLASS)
        self.store.apply_graph(nodes=empty)
        self.store.apply_graph(nodes=[{"id": last, "type": "file_class", "name": "末尾的有效类别"}],
                               edges=[edge(self.a, "IN_CLASS", last)])
        bounded = self.call("map", {"kind": "file_class", "limit": 50}, status="incomplete")
        self.assertEqual([h["id"] for h in bounded["hits"]], [CLASS])
        self.assertIsNone(bounded["meta"]["has_more"])
        self.assertTrue(bounded["meta"]["exploration_incomplete"])
        self.assertIn("metadata_budget", bounded["meta"]["stop_reasons"])
        proof = self.call("why", {"source_id": self.a, "target_id": last, "rel_types": ["IN_CLASS"]})
        self.assertEqual(proof["hits"][0]["id"], last)

    def test_unavailable_graph_is_an_error_with_unknown_completeness(self):
        self.db.rename(self.base / "moved-index.sqlite")
        failure = self.call("map", status="error")
        self.assertEqual(failure["error"]["code"], "index_unavailable")
        self.assertIsNone(failure["meta"]["has_more"])
        self.assertNotIn(str(self.base), failure["error"]["message"])

    def test_unreadable_file_status_is_unknown_across_search_and_graph_tools(self):
        original = self.store.scope.lstat
        cases = (("locate", {"query": "起稿.md"}), ("expand", {"seeds": [self.a]}),
                 ("versions", {"file_id": self.a}), ("map", {"kind": "work"}),
                 ("project", {"file_id": self.a}),
                 ("why", {"source_id": self.a, "target_id": self.b, "rel_types": ["NEXT_VERSION"]}))
        for error in (OSError(errno.EIO, "IO_FIXTURE", str(self.root / "起稿.md")),
                      PermissionError(errno.EACCES, "IO_FIXTURE", str(self.root / "起稿.md"))):
            def unreadable(root_fd, path):
                if path == "起稿.md":
                    raise error
                return original(root_fd, path)

            with patch.object(self.store.scope, "lstat", side_effect=unreadable):
                for name, args in cases:
                    with self.subTest(error=type(error).__name__, tool=name):
                        result = self.call(name, args, status="incomplete")
                        self.assertEqual(result["hits"], [])
                        self.assertIsNone(result["meta"]["has_more"])
                        self.assertTrue(result["meta"]["truncated"])
                        self.assertNotIn("IO_FIXTURE", str(result))
                        if name == "locate":
                            self.assertEqual(result["meta"]["unavailable_locations"], 1)
                            self.assertEqual(result["meta"]["stale_locations"], 0)
        def excluded(root_fd, path):
            if path == "起稿.md":
                raise ScopeError("outside the authorized index")
            return original(root_fd, path)

        with patch.object(self.store.scope, "lstat", side_effect=excluded):
            filtered = self.call("locate", {"query": "起稿.md"}, status="empty")
            self.assertIs(filtered["meta"]["has_more"], False)
            why = self.call("why", cases[-1][1], status="empty")
            self.assertIs(why["meta"]["has_more"], False)
        # Removing the file gives a conclusive outcome for every tool.
        (self.root / "起稿.md").unlink()
        for name, args in cases:
            with self.subTest(tool=name):
                result = self.call(name, args, status="empty")
                self.assertEqual(result["hits"], [])
                self.assertIs(result["meta"]["has_more"], False)

    def test_directory_evidence_requires_a_conclusive_status_check(self):
        folder = "证据目录"
        (self.root / folder).mkdir()
        self.store.scan()
        self.store.apply_graph(edges=[edge(self.a, "NEXT_VERSION", self.other, directory_id(folder))])
        args = {"source_id": self.a, "target_id": self.other, "hops": 1, "rel_types": ["NEXT_VERSION"]}
        self.assertEqual(self.call("why", args)["hits"][0]["id"], self.other)
        original = self.store.scope.lstat

        def unreadable(root_fd, path):
            if path == folder:
                raise PermissionError(errno.EACCES, "cannot stat witness directory")
            return original(root_fd, path)

        with patch.object(self.store.scope, "lstat", side_effect=unreadable):
            result = self.call("why", args, status="incomplete")
            self.assertEqual(result["hits"], [])
            self.assertIsNone(result["meta"]["has_more"])
        (self.root / folder).rmdir()
        missing = self.call("why", args, status="empty")
        self.assertIs(missing["meta"]["has_more"], False)

    def test_locate_keeps_verified_hits_and_distinguishes_known_extra_from_unknown(self):
        names = [f"{i}/同名.md" for i in range(3)]
        for name in names:
            path = self.root / name
            path.parent.mkdir()
            path.write_text(name, encoding="utf-8")
        self.store.scan()
        original = self.store.scope.lstat

        def unreadable(root_fd, path):
            if path == names[0]:
                raise OSError(errno.EIO, "transient device error")
            return original(root_fd, path)

        with patch.object(self.store.scope, "lstat", side_effect=unreadable):
            wide = self.call("locate", {"query": "同名.md"}, status="incomplete")
            self.assertEqual([h["path"] for h in wide["hits"]], names[1:])
            self.assertIsNone(wide["meta"]["has_more"])
            self.assertEqual(wide["meta"]["unavailable_locations"], 1)
            one = self.call("locate", {"query": "同名.md", "limit": 1}, status="incomplete")
            self.assertEqual([h["path"] for h in one["hits"]], [names[1]])
            self.assertIs(one["meta"]["has_more"], True)
