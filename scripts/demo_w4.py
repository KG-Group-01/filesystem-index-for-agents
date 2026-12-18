"""Create a fresh synthetic Atlas index and exercise all seven tools over MCP stdio."""

import argparse
import asyncio
from contextlib import closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import sqlite3
import sys


OLD = "演示/讲义_v1.md"
NEW = "演示/讲义_v2.md"
COPY = "演示/讲义副本.md"
NEW_TEXT = "第二版📄：这是一份合成讲义。\n本次修订增加了一个例子。\n"
FIXTURE = {OLD: "第一版：这是一份合成讲义。\n", NEW: NEW_TEXT, COPY: NEW_TEXT,
           "演示/pyproject.toml": '[project]\nname = "atlas-demo"\nversion = "0.0.1"\n'}
TOOLS = {"map", "locate", "versions", "expand", "project", "why", "read"}


class DemoError(ValueError):
    """Fixed diagnostics suitable for the CLI."""


def check(condition, message):
    if not condition:
        raise DemoError(message)


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def fixture(output):
    from atlas import GraphStore
    from atlas.relations import rebuild

    corpus = output / "corpus"
    (corpus / "演示").mkdir(parents=True)
    for relative, content in FIXTURE.items():
        with (corpus / relative).open("xb") as stream:
            stream.write(content.encode("utf-8"))
    store = GraphStore.create(output / "atlas.sqlite", corpus)
    scan = store.scan()
    graph = rebuild(store)
    old, new = store.locate(OLD), store.locate(NEW)
    check(scan["files"] == len(FIXTURE) and old and new and old != new and store.locate(COPY) == new,
          "Synthetic file identities do not match the fixture.")
    check(not graph["candidates"], "Synthetic graph contains unexpected ambiguous relationships.")
    return scan, graph, old, new


def check_step(step, source, relation, target, direction):
    check((step["src"], step["rel"], step["dst"], step["direction"]) == (source, relation, target, direction)
          and any({source, target} <= set(e["refs"]) for e in step["evidence"]), "Unexpected graph evidence.")


def route(hits, file_id, hops):
    matches = [hit["via"] for hit in hits if hit.get("file_id") == file_id]
    check(len(matches) == 1 and matches[0]["hops"] == len(matches[0]["steps"]) == hops,
          "Expected graph route was not returned.")
    return matches[0]["steps"]


def verify_result(reply, name, validator, encoder):
    data = reply.structured_content
    check(not reply.is_error and validator.is_valid(data) and "error" not in data,
          "A tool returned an error or did not match its schema.")
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    check(len(reply.content) == 1 and reply.content[0].type == "text" and reply.content[0].text == canonical,
          "MCP content representations disagree.")
    tokens = len(encoder.encode_ordinary(reply.content[0].text)) + len(encoder.encode_ordinary(canonical))
    meta = data["meta"]
    check((meta["tool"], meta["token_encoding"], meta["token_limit"], meta["tokens"],
           meta["token_count_method"], meta["tokens_scope"], meta["query_log"])
          == (name, "o200k_base", 2000, tokens, "tiktoken.encode_ordinary",
              "content_text+canonical_structured_content", "recorded")
          and 0 < tokens <= 2000 and meta["status"] in ("ok", "incomplete")
          and not meta.get("exploration_incomplete"), "Token budget, logging or retrieval check failed.")
    return data, tokens


async def exercise(output, config, old, new):
    from jsonschema import Draft202012Validator
    from mcp import Client, StdioServerParameters, stdio_client
    import tiktoken

    encoder = tiktoken.get_encoding("o200k_base")
    server = StdioServerParameters(**config, cwd=str(output))
    calls = []
    with open(os.devnull, "w", encoding="utf-8") as stderr:
        async with Client(stdio_client(server, errlog=stderr), read_timeout_seconds=60) as client:
            protocol = client.protocol_version
            specs = (await client.list_tools()).tools
            check(len(specs) == 7 and {s.name for s in specs} == TOOLS, "Unexpected MCP tool catalog.")
            validators = {}
            for spec in specs:
                Draft202012Validator.check_schema(spec.output_schema)
                validators[spec.name] = Draft202012Validator(spec.output_schema)
            catalog = [s.model_dump(mode="json", by_alias=True, exclude_none=True) for s in specs]

            async def call(name, **arguments):
                reply = await client.call_tool(name, arguments)
                data, tokens = verify_result(reply, name, validators[name], encoder)
                calls.append({"tool": name, "arguments": arguments, "result": data, "recounted_tokens": tokens})
                return data["hits"]

            located = await call("locate", query=COPY)
            check(len(located) == 1 and (located[0]["path"], located[0]["file_id"]) == (COPY, new),
                  "locate did not resolve the precise alias.")
            current = located[0]["file_id"]
            preview = await call("read", path=located[0]["path"], expected_file_id=current, max_bytes=64, max_chars=8)
            check(len(preview) == 1 and (preview[0]["path"], preview[0]["file_id"], preview[0]["text"])
                  == (COPY, current, NEW_TEXT[:8]), "read did not return the ID-bound Unicode prefix.")
            versions = await call("versions", file_id=current, hops=1)
            check(len(versions) == 1 and versions[0]["file_id"] == old, "Expected an older version.")
            previous = versions[0]["file_id"]
            step, = route(versions, previous, 1)
            check_step(step, previous, "NEXT_VERSION", current, "reverse")
            groups = await call("map", kind="project")
            check(len(groups) == 1 and groups[0]["type"] == "project" and groups[0]["name"] == "演示",
                  "Project marker was not recognized.")
            project = groups[0]["id"]
            membership = await call("project", file_id=previous)
            check(len(membership) == 1 and membership[0]["id"] == project, "Unexpected project membership.")
            check_step(membership[0]["via"]["steps"][0], previous, "IN_PROJECT", project, "forward")
            expanded = await call("expand", seeds=[previous], rel_types=["IN_WORK"], hops=2, limit=2)
            check({h["file_id"] for h in expanded} == {previous, current}, "Expansion lost its seed or target.")
            first, second = route(expanded, current, 2)
            work = first["dst"]
            check_step(first, previous, "IN_WORK", work, "forward")
            check_step(second, current, "IN_WORK", work, "reverse")
            explained = await call("why", source_id=previous, target_id=current, rel_types=["IN_PROJECT"], hops=2)
            first, second = route(explained, current, 2)
            check_step(first, previous, "IN_PROJECT", project, "forward")
            check_step(second, current, "IN_PROJECT", project, "reverse")
    return protocol, catalog, calls, {"older": previous, "newer": current, "project": project, "work": work}


def log_sample(path, calls):
    columns = ("ts", "tool", "tokens", "ms", "encoding", "status")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        check(tuple(r[1] for r in db.execute("PRAGMA table_info(query_log)")) == columns,
              "Unexpected query log columns.")
        rows = [dict(zip(columns, row)) for row in db.execute(
            "SELECT ts,tool,tokens,ms,encoding,status FROM query_log ORDER BY rowid")]
    check(len(rows) == len(calls) == 7, "Unexpected query log row count.")
    for row, call in zip(rows, calls):
        meta = call["result"]["meta"]
        check([row[k] for k in columns[1:]] ==
              [call["tool"], call["recounted_tokens"], meta["ms"], meta["token_encoding"], meta["status"]],
              "Logged measurements differ from the MCP response.")
    return rows


def run(output):
    output = Path(output).absolute()
    check(not os.path.lexists(output), "Choose a new output directory.")
    output.mkdir(parents=True, exist_ok=False)
    output = output.resolve(strict=True)
    scan, graph, old, new = fixture(output)
    db, log = output / "atlas.sqlite", output / "query-log.sqlite"
    config = {"command": sys.executable, "args": ["-I", "-B", "-m", "atlas", "serve", "--db", str(db),
                                                  "--query-log", str(log)]}
    # An explicit tokenizer cache is local client configuration, like the executable path.
    cache = {k: os.environ[k] for k in ("TIKTOKEN_CACHE_DIR", "DATA_GYM_CACHE_DIR") if k in os.environ}
    if cache:
        config["env"] = cache
    before = digest(db)
    protocol, catalog, calls, ids = asyncio.run(exercise(output, config, old, new))
    check(digest(db) == before, "MCP queries changed the synthetic index.")
    rows = log_sample(log, calls)
    summary = {"success": True, "tools": len(catalog), "query_log_rows": len(rows), "index_unchanged": True}
    results = {**summary, "synthetic": True, "graph_source": "atlas.relations.rebuild", "scan": scan,
               "graph": graph, "protocol_version": protocol, "ids": ids, "calls": calls}
    cases = [{"label": "work_pair", "tool": "expand",
              "arguments": {"seeds": [old], "rel_types": ["IN_WORK"], "hops": 2, "limit": 2},
              "expected": {"min_hits": 2, "min_two_hop_proofs": 1, "file_id": new, "via_node": ids["work"]}},
             {"label": "project_pair", "tool": "why",
              "arguments": {"source_id": old, "target_id": new, "rel_types": ["IN_PROJECT"], "hops": 2},
              "expected": {"min_hits": 1, "min_two_hop_proofs": 1, "file_id": new, "via_node": ids["project"]}}]
    write_json(output / "tools.json", {"tools": catalog})
    write_json(output / "mcp-client.json", {"mcpServers": {"atlas": config}})
    write_json(output / "benchmark-cases.json", cases)
    write_json(output / "query-log-sample.json", rows)
    write_json(output / "results.json", results)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="fresh demo directory")
    try:
        summary = run(parser.parse_args().output)
    except DemoError as error:
        print(str(error), file=sys.stderr)
    except ImportError:
        print('Install Atlas with its MCP extra before running the demo.', file=sys.stderr)
    except Exception:
        print("Demo failed during fixture creation, MCP validation or artifact writing.", file=sys.stderr)
    else:
        print(json.dumps(summary))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
