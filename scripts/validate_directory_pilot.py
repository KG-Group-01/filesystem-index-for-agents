"""Verify an isolated directory-version pilot against a previously checked source manifest."""

import argparse
import asyncio
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit

from atlas import GraphStore, database
from atlas.contract import json_text, work_id
from atlas.directory_versions import collect_directory_candidates, validate_config
from atlas.version_cycles import cyclic_version_edges


TABLES = ("config", "nodes", "files", "directories", "locations", "edges")
TOOLS = {"map", "locate", "versions", "expand", "project", "why", "read"}


class PilotError(ValueError):
    """A precondition or acceptance check failed."""


def check(condition, message):
    if not condition:
        raise PilotError(message)


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_evidence(path, limit):
    def unique_keys(items):
        result = {}
        for key, value in items:
            check(key not in result, "Duplicate JSON evidence key.")
            result[key] = value
        return result

    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    check(len(raw) <= limit, "Evidence file exceeds its permitted size.")
    try:
        return raw, json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    except RecursionError as error:
        raise PilotError("Evidence file is too deeply nested.") from error


def output_location(path, source, scope):
    path = Path(path).absolute()
    check(not os.path.lexists(path), "Choose a new output directory.")
    path = path.resolve()
    check(not path.is_relative_to(scope.root.resolve(strict=True)), "Output must be outside the corpus.")
    reserved = {unicodedata.normalize("NFC", source.name + suffix).casefold()
                for suffix in ("", "-journal", "-wal", "-shm")}
    with scope.open_root():
        for part in (path, *path.parents):
            if part.exists():
                check(not part.samefile(scope.root) and not part.samefile(source),
                      "Output must be outside the corpus and distinct from the source.")
            if unicodedata.normalize("NFC", part.name).casefold() in reserved and part.parent.exists():
                check(not part.parent.samefile(source.parent), "Output overlaps a reserved source SQLite path.")
    return path


def snapshot(db):
    return {table: Counter(map(tuple, db.execute(f"SELECT * FROM {table}"))) for table in TABLES}


def backup(source, destination):
    # Exclusive creation prevents sqlite from opening a pre-existing target.
    with destination.open("xb"):
        pass
    check(not source.samefile(destination), "The backup destination aliases the source.")
    with closing(database.connect(source, "ro")) as src, closing(database.connect(destination, "rw")) as dst:
        src.execute("BEGIN")
        before = snapshot(src)
        src.backup(dst)
        check(snapshot(dst) == before, "SQLite backup differs from its source snapshot.")
    return before


def make_plan(report, manifest, manifest_digest):
    check(report["status"] == "ok" and all(c["status"] == "candidate" for c in report["candidates"]),
          "Every selected path must be a fresh, unambiguous T14 candidate.")
    samples = manifest["samples"]
    by_path = {s["inner_path"]: s for s in samples}
    candidates = report["candidates"]
    check(len(samples) == len(by_path) == len(candidates) and set(by_path) == {c["inner_path"] for c in candidates}
          and manifest["project_scope_root"] == report["root"] and manifest["files_verified"] == 2 * len(samples),
          "Manifest scope, paths or endpoint count differ from the candidates.")
    families, nodes, edges = [], [], []
    for candidate in candidates:
        inner = candidate["inner_path"]
        sample = by_path[inner]
        check(sample["release_identity_and_order_verified"] is True, "Missing prior release verification.")
        for obs, key in zip(candidate["observations"], ("earlier", "later"), strict=True):
            item = sample[key]
            check(item["live_bytes_match_upstream"] is True and obs["status"] == "verified"
                  and item["inner_path"] == inner and obs["version"] == item["version_label"]
                  and type(item["size"]) is int
                  and all(obs[field] == item[field] for field in ("path", "file_id", "sha256", "size")),
                  "A fresh file witness differs from the source manifest.")
            commit, url = item["upstream_commit"], urlsplit(item["upstream_url"])
            check(re.fullmatch("[0-9a-f]{40}", commit) and re.fullmatch("[0-9a-f]{40}", item["upstream_git_blob_sha1"])
                  and url.scheme == "https" and url.netloc and f"/blob/{commit}/" in url.path,
                  "Missing immutable upstream file reference in the source manifest.")
        earlier, later = candidate["observations"]
        old, new = earlier["file_id"], later["file_id"]
        check(old != new and candidate["proposed_order"] == {"older_file_id": old, "newer_file_id": new},
              "The candidate lacks a distinct ordered pair.")
        # ASCII-escaped input retains distinct original Unicode path spellings through work_id's NFC step.
        family_key = json.dumps([report["root"], inner], ensure_ascii=True, separators=(",", ":"))
        work = work_id("atlas:directory-version-pilot:v1:" + family_key)
        detail = (f"T15 isolated pilot; T13 manifest#{manifest_digest[:16]}; observed release order: "
                  f"{earlier['version']} < {later['version']} (not adjacency)")
        nodes.append({"id": work, "type": "work", "name": inner,
                      "props": {"scope": report["root"], "inner_path": inner,
                                "source": "directory-version-pilot-v1", "manifest_sha256": manifest_digest}})
        for source, relation, target in ((old, "IN_WORK", work), (new, "IN_WORK", work), (old, "NEXT_VERSION", new)):
            refs = [source, target] if relation == "IN_WORK" else [source, target, work]
            edges.append({"src": source, "rel": relation, "dst": target, "confidence": 1.0,
                          "evidence": [{"kind": "content", "refs": refs, "detail": detail}]})
        families.append({"inner_path": inner, "older": old, "newer": new, "work": work})
    check(len({f[k] for f in families for k in ("older", "newer")}) == 2 * len(families)
          and len({f["work"] for f in families}) == len(families), "Pilot families overlap.")
    return families, nodes, edges


def check_plan(before, families, nodes, edges):
    work_ids = {node["id"] for node in nodes}
    existing_ids = {row[0] for row in before["nodes"]}
    check(not work_ids & existing_ids, "A proposed work ID already exists.")
    planned = {(e["src"], e["rel"], e["dst"]) for e in edges}
    files = {f[k] for f in families for k in ("older", "newer")}
    versions = {(e["src"], e["dst"]) for e in edges if e["rel"] == "NEXT_VERSION"}
    for src, rel, dst, _, _, active in before["edges"]:
        check((src, rel, dst) not in planned, "A proposed edge key already exists, active or inactive.")
        if active and rel in ("IN_WORK", "NEXT_VERSION"):
            check(src not in files and dst not in files, "A selected file already participates in a work or version edge.")
            if rel == "NEXT_VERSION":
                versions.add((src, dst))
    check(not cyclic_version_edges(versions), "The combined version graph contains a directed cycle.")


def check_diff(db, before, nodes, edges):
    additions = {"nodes": Counter((n["id"], n["type"], n["name"], json_text(n["props"])) for n in nodes),
                 "edges": Counter((e["src"], e["rel"], e["dst"], e["confidence"], json_text(e["evidence"]), 1)
                                  for e in edges)}
    after = snapshot(db)
    for table in TABLES:
        check(after[table] == before[table] + additions.get(table, Counter()),
              f"Unexpected row changes in {table}.")
    return {table: {"before": before[table].total(), "after": after[table].total(),
                    "added": additions.get(table, Counter()).total()} for table in TABLES}


def check_reply(reply, validator, encoder, tool, status, generation):
    data = reply.structured_content
    check(not reply.is_error and validator.is_valid(data) and "error" not in data,
          "The MCP tool result failed its output schema or returned an error.")
    canonical = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    check(len(reply.content) == 1 and reply.content[0].type == "text" and reply.content[0].text == canonical,
          "The two MCP result representations differ.")
    tokens = len(encoder.encode_ordinary(reply.content[0].text)) + len(encoder.encode_ordinary(canonical))
    meta = data["meta"]
    check((meta["tool"], meta["status"], meta["tokens"], meta["token_encoding"], meta["token_limit"],
           meta["token_count_method"], meta["tokens_scope"], meta["query_log"], meta["index_generation"]) ==
          (tool, status, tokens, "o200k_base", 2000, "tiktoken.encode_ordinary",
           "content_text+canonical_structured_content", "recorded", generation)
          and 0 < tokens <= 2000 and meta["has_more"] is False and not meta["truncated"]
          and meta["ms_scope"] == "tool_execution",
          "Incomplete MCP proof or inconsistent token measurements.")
    return data, tokens


def check_route(hits, target, steps, manifest_digest):
    routes = [hit["via"] for hit in hits if hit["file_id"] == target]
    check(len(routes) == 1 and routes[0]["hops"] == len(steps), "Missing unique MCP evidence route.")
    for step, expected in zip(routes[0]["steps"], steps, strict=True):
        check(tuple(step[k] for k in ("src", "rel", "dst", "direction")) == expected
              and any(e["kind"] == "content" and {expected[0], expected[2]} <= set(e["refs"])
                      and manifest_digest[:16] in e["detail"] and "observed release order" in e["detail"]
                      for e in step["evidence"]), "MCP returned incorrect endpoints, direction or provenance.")


async def exercise(output, connection, families, generation, manifest_digest):
    from jsonschema import Draft202012Validator
    from mcp import Client, StdioServerParameters, stdio_client
    import tiktoken

    encoder = tiktoken.get_encoding("o200k_base")
    calls = []
    server = StdioServerParameters(**connection, cwd=str(output))
    with open(os.devnull, "w", encoding="utf-8") as stderr:
        async with Client(stdio_client(server, errlog=stderr), read_timeout_seconds=60) as client:
            tools = (await client.list_tools()).tools
            check(len(tools) == 7 and {t.name for t in tools} == TOOLS, "Unexpected MCP tool catalog.")
            validators = {}
            for tool in tools:
                Draft202012Validator.check_schema(tool.output_schema)
                validators[tool.name] = Draft202012Validator(tool.output_schema)

            async def call(tool, status="ok", **kwargs):
                reply = await client.call_tool(tool, kwargs)
                data, tokens = check_reply(reply, validators[tool], encoder, tool, status, generation)
                calls.append({"tool": tool, "arguments": kwargs, "result": data, "recounted_tokens": tokens})
                return data["hits"]

            for index, family in enumerate(families):
                old, new, work = (family[k] for k in ("older", "newer", "work"))
                forward = (old, "NEXT_VERSION", new, "forward")
                reverse = (old, "NEXT_VERSION", new, "reverse")
                for seed, target, step in ((old, new, forward), (new, old, reverse)):
                    hits = await call("versions", file_id=seed, hops=1)
                    check(len(hits) == 1, "Unexpected one-hop version result.")
                    check_route(hits, target, [step], manifest_digest)
                hits = await call("why", source_id=old, target_id=new, rel_types=["NEXT_VERSION"], hops=1)
                check_route(hits, new, [forward], manifest_digest)
                hits = await call("expand", seeds=[old], rel_types=["IN_WORK"], hops=2, limit=2)
                check({h["file_id"] for h in hits} == {old, new}, "The work expansion omitted a file.")
                check_route(hits, new, [(old, "IN_WORK", work, "forward"), (new, "IN_WORK", work, "reverse")],
                            manifest_digest)
                # With one family, both files are live but IN_WORK requires two hops between them.
                other = families[(index + 1) % len(families)]["newer"]
                relation = "NEXT_VERSION" if len(families) > 1 else "IN_WORK"
                hits = await call("why", status="empty", source_id=old, target_id=other, rel_types=[relation], hops=1)
                check(hits == [], "A negative case returned an unsupported relation.")
            return client.protocol_version, calls


def verify_log(log, calls):
    with closing(database.connect(log, "ro")) as db:
        rows = [dict(r) for r in db.execute("SELECT ts,tool,tokens,ms,encoding,status FROM query_log ORDER BY rowid")]
    check(len(rows) == len(calls), "Unexpected number of query-log rows.")
    for row, call in zip(rows, calls, strict=True):
        meta = call["result"]["meta"]
        check((row["tool"], row["tokens"], row["ms"], row["encoding"], row["status"]) ==
              (call["tool"], call["recounted_tokens"], meta["ms"], meta["token_encoding"], meta["status"]),
              "A query-log row differs from its MCP result.")
    return rows


def run(db, config, manifest, output):
    source = Path(db).resolve(strict=True)
    source_store = GraphStore(source)
    output = output_location(output, source, source_store.scope)
    config_bytes, config_data = load_evidence(config, 65536)
    manifest_bytes, prior = load_evidence(manifest, 4 * 1024 * 1024)
    scope = validate_config(config_data)
    manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    provenance, results = output / "provenance", output / "results"
    provenance.mkdir()
    results.mkdir()
    pilot, log = output / "atlas-pilot.sqlite", output / "query-log.sqlite"
    initial = digest(source)
    before = backup(source, pilot)
    store = GraphStore(pilot)
    report = collect_directory_candidates(store, scope)
    families, nodes, edges = make_plan(report, prior, manifest_digest)
    check_plan(before, families, nodes, edges)
    for name, raw in (("config.json", config_bytes), ("manifest.json", manifest_bytes)):
        with (provenance / name).open("xb") as stream:
            stream.write(raw)
    write_json(provenance / "candidates.json", report)
    store.apply_graph(nodes=nodes, edges=edges, expected_generation=report["scan_generation"])
    with store._transaction() as conn:
        diff = check_diff(conn, before, nodes, edges)
    connection = {"command": sys.executable, "args": ["-I", "-B", "-m", "atlas", "serve", "--db", str(pilot),
                                                      "--query-log", str(log)]}
    cache = {k: os.environ[k] for k in ("TIKTOKEN_CACHE_DIR", "DATA_GYM_CACHE_DIR") if k in os.environ}
    if cache:
        connection["env"] = cache
    pilot_hash = digest(pilot)
    protocol, calls = asyncio.run(exercise(output, connection, families, report["scan_generation"], manifest_digest))
    rows = verify_log(log, calls)
    check(collect_directory_candidates(source_store, scope) == report,
          "The selected source file witnesses changed during the pilot.")
    with source_store._transaction() as conn:
        check(digest(source) == initial and snapshot(conn) == before, "The source index changed during the pilot.")
    with store._transaction() as conn:
        check(digest(pilot) == pilot_hash and check_diff(conn, before, nodes, edges) == diff,
              "The MCP session changed the pilot graph.")
    summary = {"success": True, "scan_generation": report["scan_generation"], "protocol_version": protocol,
               "scope_root": report["root"], "families": families, "manifest_sha256": manifest_digest,
               "source_index_sha256": initial, "pilot_index_sha256": pilot_hash, "table_changes": diff,
               "source_index_unchanged": True, "selected_witnesses_rechecked": 2 * len(families),
               "source_edges_written": 0, "pilot_version_edges": len(families),
               "pilot_work_nodes": len(nodes), "pilot_membership_edges": 2 * len(families),
               "project_edges_written": 0, "mcp_calls": len(calls), "query_log_rows": len(rows),
               "max_recounted_tokens": max(c["recounted_tokens"] for c in calls),
               "source_verification": "fresh local witnesses matched the supplied previously verified manifest",
               "ordering": "earlier and later observed releases; adjacency is unverified", "w3_signoff_claimed": False}
    write_json(output / "mcp-client.json", {"mcpServers": {"atlas": connection}})
    write_json(results / "calls.json", calls)
    write_json(results / "query-log.json", rows)
    write_json(results / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("db", "config", "manifest", "output"):
        parser.add_argument("--" + flag, required=True, type=Path)
    try:
        summary = run(**vars(parser.parse_args()))
    except PilotError as error:
        print(str(error), file=sys.stderr)
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Pilot input or filesystem check failed ({type(error).__name__}).", file=sys.stderr)
    except ImportError:
        print("Install Atlas with its MCP extra before running the pilot.", file=sys.stderr)
    except Exception as error:
        print(f"Pilot validation failed ({type(error).__name__}).", file=sys.stderr)
    else:
        print(json.dumps(summary, ensure_ascii=True))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
