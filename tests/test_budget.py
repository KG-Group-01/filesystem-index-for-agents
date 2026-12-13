"""Independent checks of the final, externally visible tool payload cost."""

import json
import unittest

try:
    import tiktoken
except ModuleNotFoundError as exc:
    if exc.name != "tiktoken":
        raise
    tiktoken = None


def canonical(body):
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def registry_result(tool, hits, *, status="ok", error=None, **metadata):
    meta = {
        "tool": tool, "status": status, "tokens": None, "token_count_method": "not_measured",
        "index_generation": 1, "ms": 1.5, "truncated": False, "has_more": False,
        "exploration_incomplete": False, "stop_reasons": [],
    }
    meta.update(metadata)
    body = {"hits": hits, "meta": meta}
    if error is not None:
        body["error"] = error
    # The unmetered registry can use escaped, noncompact JSON text.
    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=True)}],
            "structuredContent": body, "isError": error is not None}


def locate_hit(index, path=None):
    return {"file_id": f"f:{index:016x}", "path": path or f"资料/第{index:02d}次记录.md",
            "score": 90-index/100, "confidence": 0.95, "why": ["文件名匹配"],
            "aliases": [], "match_kind": "exact_name"}


def graph_hit(index, substantial_evidence=False):
    hit = locate_hit(index)
    start = "f:1000000000000000"
    project = "p:10000000"
    route = []
    for source, direction in ((start, "forward"), (hit["file_id"], "reverse")):
        evidence = [{"kind": "path", "refs": [source, project], "detail": "项目标记"}]
        if substantial_evidence:
            evidence = [{"kind": "path",
                         "refs": [source, project] + [f"f:{i + 100*n:016x}" for i in range(6)],
                         "detail": (f"证据{n}含中文、符号和说明🧭" * 16)[:160]}
                        for n in range(4)]
        route.append({"src": source, "rel": "IN_PROJECT", "dst": project, "direction": direction,
                      "confidence": 0.85, "evidence": evidence})
    hit.update(why=["IN_PROJECT", "IN_PROJECT"], via={"seed_file_id": start, "hops": 2, "steps": route},
               match_kind="graph")
    return hit


def read_result(text, *, original_text=None):
    whole = text if original_text is None else original_text
    read = len(whole.encode("utf-8"))
    limited = text != whole
    reasons = ["character_limit"] if limited else []
    hit = {"path": "课程/文字与表情.txt", "file_id": "f:eeee000000000001", "score": 1.0,
           "confidence": 1.0, "why": ["indexed_path", "identity_verified"], "encoding": "utf-8", "text": text}
    return registry_result("read", [hit], status="incomplete" if limited else "ok", bytes_read=read,
                           file_size_bytes=read, content_scope="file_prefix", encoding="utf-8",
                           max_bytes=65536, max_chars=len(text), characters_returned=len(text),
                           truncated=limited, has_more=limited, stop_reasons=list(reasons),
                           truncation_reasons=list(reasons))


@unittest.skipIf(tiktoken is None, "requires optional tiktoken dependency for MCP output metering")
class TokenBudgetTests(unittest.TestCase):
    def fit(self, raw, *, name="o200k_base", limit=2000):
        # If tiktoken is installed, missing/broken budget code must fail product tests.
        from atlas.budget import TokenBudget
        saved_raw = json.loads(json.dumps(raw))
        result = TokenBudget(encoding=name, max_tokens=limit).fit(raw)
        self.assertEqual(raw, saved_raw, "metering must not mutate the raw registry result")
        body = result["structuredContent"]
        encoding = tiktoken.get_encoding(name)
        text_blocks = [part["text"] for part in result["content"] if part["type"] == "text"]
        self.assertEqual(text_blocks, [canonical(body)])
        self.assertEqual(json.loads(text_blocks[0]), body)
        actual = sum(len(encoding.encode_ordinary(text)) for text in text_blocks)
        actual += len(encoding.encode_ordinary(canonical(body)))
        meta = body["meta"]
        self.assertEqual(meta["tokens"], actual)
        self.assertIs(type(meta["tokens"]), int)
        self.assertGreater(actual, 0)
        self.assertLessEqual(actual, limit)
        self.assertEqual(meta["token_limit"], limit)
        self.assertEqual(meta["token_encoding"], name)
        self.assertEqual(meta["token_count_method"], "tiktoken.encode_ordinary")
        self.assertEqual(meta["tokens_scope"], "content_text+canonical_structured_content")
        self.assertEqual(result["isError"], "error" in body)
        return body

    def assert_trimmed(self, body):
        self.assertEqual(body["meta"]["status"], "incomplete")
        self.assertIs(body["meta"]["truncated"], True)
        self.assertIs(body["meta"]["has_more"], True)
        self.assertIn("token_budget", body["meta"]["stop_reasons"])

    def test_literal_special_tokens_unicode_and_escaping_count_in_both_representations(self):
        text = '中文😀 e\u0301 "<|endoftext|>"\n<|fim_prefix|>\\目录'
        for name in ("o200k_base", "cl100k_base"):
            with self.subTest(encoding=name):
                body = self.fit(read_result(text), name=name)
                self.assertEqual(body["hits"][0]["text"], text)
                self.assertEqual(body["meta"]["status"], "ok")
                self.assertEqual(body["meta"]["characters_returned"], len(text))
                self.assertEqual(body["meta"]["bytes_returned"], len(text.encode("utf-8")))

    def test_long_preview_preserves_unicode_prefix_and_actual_source_read_cost(self):
        original = "资料👩‍🔬 <|endoftext|>\r\n索引🧭e\u0301；" * 220
        prefix = original[:2500]
        for name in ("o200k_base", "cl100k_base"):
            with self.subTest(encoding=name):
                body = self.fit(read_result(prefix, original_text=original), name=name, limit=1024)
                self.assert_trimmed(body)
                hit, = body["hits"]
                text = hit["text"]
                self.assertGreater(len(text), 0)
                self.assertLess(len(text), len(prefix))
                self.assertTrue(prefix.startswith(text))
                self.assertEqual((hit["path"], hit["file_id"]), ("课程/文字与表情.txt", "f:eeee000000000001"))
                self.assertEqual(body["meta"]["characters_returned"], len(text))
                self.assertEqual(body["meta"]["bytes_returned"], len(text.encode("utf-8")))
                self.assertEqual(body["meta"]["bytes_read"], len(original.encode("utf-8")))
                self.assertIn("character_limit", body["meta"]["truncation_reasons"])
                self.assertIn("token_budget", body["meta"]["truncation_reasons"])

    def test_result_budget_keeps_an_ordered_prefix_of_complete_hits(self):
        hits = [locate_hit(i) for i in range(40)]
        # Independent expected copy so in-place edits cannot mask a partial hit.
        expected = json.loads(json.dumps(hits))
        body = self.fit(registry_result("locate", hits), limit=800)
        self.assert_trimmed(body)
        self.assertGreater(len(body["hits"]), 0)
        self.assertLess(len(body["hits"]), len(expected))
        self.assertEqual(body["hits"], expected[:len(body["hits"])])

    def test_oversized_first_path_is_neither_shortened_nor_replaced_with_lower_rank(self):
        long_path = "/".join(f"迁移文件夹{i:04d}" for i in range(600)) + "/稿件.md"
        body = self.fit(registry_result("locate", [locate_hit(1, long_path), locate_hit(2)]), limit=512)
        self.assert_trimmed(body)
        self.assertEqual(body["hits"], [])

    def test_large_route_is_dropped_with_all_its_evidence_or_kept_intact(self):
        expected = [graph_hit(1), graph_hit(2, substantial_evidence=True), graph_hit(3)]
        body = self.fit(registry_result("expand", json.loads(json.dumps(expected))), limit=1400)
        self.assert_trimmed(body)
        self.assertEqual(body["hits"], expected[:1])
        self.assertEqual(len(body["hits"][0]["via"]["steps"]), 2)

    def test_empty_known_and_unknown_results_keep_distinct_meanings(self):
        complete = self.fit(registry_result("versions", [], status="empty"), limit=512)
        self.assertEqual(complete["hits"], [])
        self.assertEqual(complete["meta"]["status"], "empty")
        self.assertIs(complete["meta"]["has_more"], False)
        self.assertNotIn("error", complete)
        incomplete = self.fit(registry_result("why", [], status="incomplete", truncated=True, has_more=None,
                                               exploration_incomplete=True, stop_reasons=["edge_budget"]), limit=512)
        self.assertEqual(incomplete["hits"], [])
        self.assertEqual(incomplete["meta"]["status"], "incomplete")
        self.assertIsNone(incomplete["meta"]["has_more"])
        self.assertIn("edge_budget", incomplete["meta"]["stop_reasons"])
        self.assertNotIn("token_budget", incomplete["meta"]["stop_reasons"])

    def test_tool_execution_errors_remain_errors_with_an_exact_token_count(self):
        for code in ("invalid_arguments", "unsupported_format", "scope_unavailable"):
            with self.subTest(code=code):
                expected = {"code": code, "message": "请求未完成，请检查参数。"}
                body = self.fit(registry_result("read", [], error=dict(expected), status="error", has_more=None),
                                limit=512)
                self.assertEqual(body["hits"], [])
                self.assertEqual(body["error"], expected)
                self.assertEqual(body["meta"]["status"], "error")
                self.assertIsNone(body["meta"]["has_more"])

    def test_valid_range_and_disallowed_encodings_are_enforced(self):
        from atlas.budget import TokenBudget
        for bad in (511, 2001, True, 512.0):
            with self.subTest(limit=bad), self.assertRaises(ValueError):
                TokenBudget(max_tokens=bad).fit(registry_result("versions", [], status="empty"))
        for bad in ("gpt2", "", None):
            with self.subTest(encoding=bad), self.assertRaises(ValueError):
                TokenBudget(encoding=bad).fit(registry_result("versions", [], status="empty"))


if __name__ == "__main__":
    unittest.main()
