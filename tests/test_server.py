"""Black-box MCP stdio tests. Every request crosses a real subprocess pipe."""

import asyncio
from contextlib import closing
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import sqlite3
from functools import wraps
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import atlas
from atlas.store import GraphStore

HAS_MCP = find_spec("mcp") is not None and find_spec("tiktoken") is not None
if HAS_MCP:
    import tiktoken
    from jsonschema import Draft202012Validator
    from mcp import Client, StdioServerParameters


PROJECT = "p:00000002"
SOURCE_ROOT = Path(atlas.__file__).resolve().parent.parent
PROTOCOL_VERSION = "2025-11-25"
TOOL_NAMES = {"map", "locate", "versions", "expand", "project", "why", "read"}
TIMEOUT = 10


def timed_case(test):
    @wraps(test)
    async def run(self):
        await asyncio.wait_for(test(self), TIMEOUT)
    return run


def edge(src, rel, dst):
    return {"src": src, "rel": rel, "dst": dst, "confidence": 0.95,
            "evidence": [{"kind": "manual", "refs": [src, dst], "detail": "课程校对"}]}


@unittest.skipUnless(HAS_MCP, "install the Atlas MCP server extra to run stdio tests")
class StdioServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "本地语料"
        self.root.mkdir()
        self.db = self.base / "索引.sqlite"
        self.relative = "课程/讲义📄.md"
        self.body = "第一讲\n图谱与📄"
        path = self.root / self.relative
        path.parent.mkdir()
        path.write_bytes(self.body.encode("utf-8"))
        (self.root / "修订稿.txt").write_bytes(b"second draft")
        (self.base / "private.txt").write_bytes(b"OUTSIDE_BODY_SENTINEL")
        store = GraphStore.create(self.db, self.root)
        store.scan()
        self.first, self.second = store.locate(self.relative), store.locate("修订稿.txt")
        store.apply_graph(nodes=[{"id": PROJECT, "type": "project", "name": "课程项目"}],
                          edges=[edge(self.first, "NEXT_VERSION", self.second),
                                 edge(self.first, "IN_PROJECT", PROJECT),
                                 edge(self.second, "IN_PROJECT", PROJECT)])

    async def start(self, *args):
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, "-B", "-m", "atlas", "serve", *args, cwd=SOURCE_ROOT,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        self.stderr = asyncio.create_task(self.process.stderr.read())
        self.addAsyncCleanup(self.cleanup_process, self.process, self.stderr)
        self.next_id = 0

    @staticmethod
    async def cleanup_process(process, stderr):
        process.stdin.close()
        if process.returncode is None:
            process.kill()
        await asyncio.wait_for(process.wait(), TIMEOUT)
        await asyncio.wait_for(stderr, TIMEOUT)

    async def send(self, message):
        self.process.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))
        await self.process.stdin.drain()

    async def request(self, method, params=None):
        self.next_id += 1
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            request["params"] = params
        await self.send(request)
        while True:
            frame = await asyncio.wait_for(self.process.stdout.readline(), TIMEOUT)
            self.assertTrue(frame, f"server closed stdout while awaiting {method}")
            message = json.loads(frame.decode("utf-8"))
            self.assertEqual(message["jsonrpc"], "2.0")
            if "id" in message:
                self.assertEqual(message["id"], self.next_id)
                return message
            self.assertTrue(message.get("method", "").startswith("notifications/"))

    async def initialize(self, *extra):
        await self.start("--db", str(self.db), *extra)
        reply = await self.request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                  "clientInfo": {"name": "atlas-stdio-test", "version": "1.0"}})
        init = reply["result"]
        self.assertEqual(init["protocolVersion"], PROTOCOL_VERSION)
        self.assertIn("tools", init["capabilities"])
        self.assertTrue(init["serverInfo"]["name"])
        await self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def call_tool(self, name, arguments, *, error=False):
        reply = await self.request("tools/call", {"name": name, "arguments": arguments})
        self.assertNotIn("error", reply)
        result = reply["result"]
        self.assertIs(result.get("isError", False), error)
        text, = result["content"]
        self.assertEqual(text["type"], "text")
        payload = result["structuredContent"]
        self.assertEqual(json.loads(text["text"]), payload)
        self.assertEqual(payload["meta"]["tool"], name)
        encoder = tiktoken.get_encoding(payload["meta"]["token_encoding"])
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        tokens = len(encoder.encode_ordinary(text["text"])) + len(encoder.encode_ordinary(canonical))
        self.assertEqual(tokens, payload["meta"]["tokens"])
        self.assertLessEqual(tokens, payload["meta"]["token_limit"])
        self.assertIsInstance(payload["hits"], list)
        return payload

    async def finish(self, *, successful=True):
        if successful:
            self.process.stdin.close()
            await self.process.stdin.wait_closed()
        exit_code = await asyncio.wait_for(self.process.wait(), TIMEOUT)
        remaining = await asyncio.wait_for(self.process.stdout.read(), TIMEOUT)
        stderr = (await self.stderr).decode("utf-8", errors="replace")
        self.assertEqual(remaining, b"", "unexpected stdout outside the request/response exchange")
        self.assertNotIn("Traceback", stderr)
        if successful:
            self.assertEqual(exit_code, 0, stderr)
        else:
            self.assertNotEqual(exit_code, 0)
            self.assertTrue(stderr.strip())
        return stderr

    @timed_case
    async def test_stdio_discovers_and_calls_seven_tools_with_unicode_and_eof(self):
        await self.initialize()
        listed = (await self.request("tools/list", {}))["result"]["tools"]
        self.assertCountEqual([t["name"] for t in listed], TOOL_NAMES)
        for tool in listed:
            with self.subTest(tool=tool["name"]):
                self.assertTrue(tool["description"])
                self.assertIs(tool["annotations"]["readOnlyHint"], True)
                self.assertEqual(tool["inputSchema"]["type"], "object")
                self.assertIs(tool["inputSchema"]["additionalProperties"], False)
                self.assertTrue({"hits", "meta"} <= set(tool["outputSchema"]["required"]))
        found = await self.call_tool("locate", {"query": "讲义📄"})
        hit, = found["hits"]
        self.assertEqual((hit["file_id"], hit["path"]), (self.first, self.relative))
        result = await self.call_tool("read", {"path": hit["path"], "expected_file_id": hit["file_id"]})
        self.assertEqual(result["hits"][0]["text"], self.body)
        groups = await self.call_tool("map", {"kind": "project"})
        self.assertEqual([g["id"] for g in groups["hits"]], [PROJECT])
        members = await self.call_tool("project", {"project_id": PROJECT})
        self.assertEqual({h["file_id"] for h in members["hits"]}, {self.first, self.second})
        versions = await self.call_tool("versions", {"file_id": self.second})
        self.assertEqual(versions["hits"][0]["file_id"], self.first)
        self.assertEqual(versions["hits"][0]["via"]["steps"][0]["direction"], "reverse")
        expanded = await self.call_tool("expand", {"seeds": [self.first], "rel_types": ["NEXT_VERSION"]})
        self.assertEqual({h["file_id"] for h in expanded["hits"]}, {self.first, self.second})
        why = await self.call_tool("why", {"source_id": self.first, "target_id": self.second,
                                           "rel_types": ["NEXT_VERSION"]})
        step, = why["hits"][0]["via"]["steps"]
        self.assertEqual((step["src"], step["rel"], step["dst"], step["direction"]),
                         (self.first, "NEXT_VERSION", self.second, "forward"))
        self.assertTrue(step["evidence"])
        self.assertIsInstance((await self.request("ping"))["result"], dict)
        await self.finish()
        with closing(sqlite3.connect(self.db.with_name(self.db.stem + ".query-log.sqlite"))) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM query_log").fetchone()[0], 7)
            self.assertLessEqual(db.execute("SELECT max(tokens) FROM query_log").fetchone()[0], 2000)

    @timed_case
    async def test_protocol_and_tool_errors_are_distinct_and_the_session_recovers(self):
        await self.initialize()
        private_path = str(self.base / "private.txt")
        absent = await self.request("tools/call", {"name": "unregistered", "arguments": {}})
        self.assertNotIn("result", absent)
        self.assertEqual(absent["error"]["code"], -32602)
        malformed = await self.request("tools/call", {"name": "read", "arguments": ["wire-client-supplied-input"]})
        self.assertNotIn("result", malformed)
        self.assertEqual(malformed["error"]["code"], -32602)
        unknown_method = await self.request("atlas/unadvertised", {})
        self.assertNotIn("result", unknown_method)
        self.assertEqual(unknown_method["error"]["code"], -32601)
        invalid = await self.call_tool("locate", {"query": "讲义", "limit": True}, error=True)
        self.assertEqual(invalid["error"]["code"], "invalid_arguments")
        extra = await self.call_tool("map", {"root": private_path}, error=True)
        self.assertEqual(extra["error"]["code"], "invalid_arguments")
        refused = await self.call_tool("read", {"path": private_path}, error=True)
        self.assertEqual(refused["hits"], [])
        self.assertEqual(refused["meta"]["status"], "error")
        self.assertTrue(refused["error"]["code"])
        for response in (absent, malformed, unknown_method, invalid, extra, refused):
            serialized = json.dumps(response, ensure_ascii=False)
            self.assertNotIn("OUTSIDE_BODY_SENTINEL", serialized)
            self.assertNotIn(self.base.name, serialized)
            self.assertNotIn("Traceback", serialized)
        self.assertIn("result", await self.request("ping"))
        self.assertEqual((await self.call_tool("locate", {"query": "修订稿"}))["hits"][0]["file_id"], self.second)
        stderr = await self.finish()
        self.assertNotIn(self.base.name, stderr)
        self.assertNotIn("OUTSIDE_BODY_SENTINEL", stderr)

    @timed_case
    async def test_missing_database_exits_nonzero_without_protocol_output(self):
        missing = self.base / "missing.sqlite"
        for args in (("--db", str(missing)), ()):
            with self.subTest(args=args):
                await self.start(*args)
                await self.finish(successful=False)
        self.assertFalse(missing.exists())

    @timed_case
    async def test_configured_budget_and_log_are_enforced_over_stdio(self):
        body = "中文📄 token context\n" * 2000
        (self.root / self.relative).write_bytes(body.encode("utf-8"))
        GraphStore(self.db).scan()
        log = self.base / "metrics.sqlite"
        await self.initialize("--token-encoding", "cl100k_base", "--token-limit", "1000",
                              "--query-log", str(log))
        result = await self.call_tool("read", {"path": self.relative, "max_bytes": 65536, "max_chars": 16000})
        self.assertEqual(result["meta"]["token_encoding"], "cl100k_base")
        self.assertEqual(result["meta"]["token_limit"], 1000)
        self.assertEqual(result["meta"]["status"], "incomplete")
        hit, = result["hits"]
        self.assertTrue(hit["text"] and body.startswith(hit["text"]))
        await self.finish()
        with closing(sqlite3.connect(log)) as db:
            self.assertEqual(db.execute("SELECT tokens,ms FROM query_log").fetchall(),
                             [(result["meta"]["tokens"], result["meta"]["ms"])])

    @timed_case
    async def test_invalid_budget_or_log_destination_fails_before_protocol_start(self):
        before = self.db.read_bytes()
        log = self.root / "forbidden.sqlite"
        for extra in (("--token-limit", "2001"), ("--query-log", str(log)),
                      ("--query-log", str(self.db))):
            with self.subTest(extra=extra):
                await self.start("--db", str(self.db), *extra)
                await self.finish(successful=False)
        self.assertEqual(before, self.db.read_bytes())
        self.assertFalse(log.exists())

    def test_missing_tokenizer_reports_installation_without_traceback(self):
        from atlas.server import serve
        stdout, stderr = StringIO(), StringIO()
        with patch('atlas.server.TokenBudget', side_effect=ImportError('missing tokenizer')):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(serve(self.db), 2)
        self.assertEqual(stdout.getvalue(), '')
        self.assertIn('pip install', stderr.getvalue())
        self.assertNotIn('Traceback', stderr.getvalue())
        self.assertNotIn(str(self.base), stderr.getvalue())

    @timed_case
    async def test_official_client_negotiates_and_validates_tools_from_outside_checkout(self):
        server = StdioServerParameters(command=sys.executable, cwd=self.base,
                                       args=["-B", "-m", "atlas", "serve", "--db", str(self.db)])
        async with Client(server) as client:
            self.assertEqual(client.protocol_version, "2026-07-28")
            listed = (await client.list_tools()).tools
            self.assertCountEqual([spec.name for spec in listed], TOOL_NAMES)
            validators = {}
            for spec in listed:
                Draft202012Validator.check_schema(spec.output_schema)
                validators[spec.name] = Draft202012Validator(spec.output_schema)

            located = await client.call_tool("locate", {"query": "讲义📄"})
            self.assertFalse(located.is_error)
            validators["locate"].validate(located.structured_content)
            hit, = located.structured_content["hits"]
            self.assertEqual((hit["path"], hit["file_id"]), (self.relative, self.first))
            preview = await client.call_tool("read", {"path": hit["path"], "expected_file_id": hit["file_id"]})
            self.assertFalse(preview.is_error)
            validators["read"].validate(preview.structured_content)
            self.assertEqual(preview.structured_content["hits"][0]["text"], self.body)
