"""Benchmark an installed Atlas MCP server over stdio, using a local JSON array of cases.

Each case has a neutral label, tool, arguments and optional expected assertions.
The report contains timings and counters only. Use fresh output and log paths.
"""

import argparse
import asyncio
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import re
import sqlite3
import sys
from time import perf_counter_ns

from jsonschema import Draft202012Validator
from mcp import Client, StdioServerParameters, stdio_client
import tiktoken


TOOLS = {"map", "locate", "versions", "expand", "project", "why", "read"}
RELATIONS = {"NEXT_VERSION", "IN_WORK", "IN_PROJECT", "IN_CLASS"}
STATUSES = {"ok", "empty", "incomplete"}
LABEL = re.compile(r"[a-z][a-z0-9_]{0,47}")
STOP_REASONS = {"byte_limit", "character_limit", "check_budget", "edge_budget", "edge_evidence_size",
                "evidence_budget", "invalid_evidence", "metadata_budget", "requires_rescan",
                "resource_unavailable", "result_limit", "token_budget"}
COUNTERS = ("examined_edges", "checked_locations", "evidence_bytes")


class CheckFailure(ValueError):
    """Contains only a fixed reason code that may appear in the public report."""


def require(ok, code):
    if not ok:
        raise CheckFailure(code)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read_cases(path):
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(cases, list) and 1 <= len(cases) <= 32, "case_count")
    labels = set()
    for case in cases:
        require(isinstance(case, dict) and {"label", "tool", "arguments"} <= case.keys()
                <= {"label", "tool", "arguments", "expected"}, "case_fields")
        label = case["label"]
        require(isinstance(label, str) and LABEL.fullmatch(label) and label not in labels, "case_label")
        labels.add(label)
        require(isinstance(case["tool"], str) and case["tool"] in TOOLS
                and isinstance(case["arguments"], dict), "case_call")
        expected = case.get("expected", {})
        require(isinstance(expected, dict) and expected.keys() <= {
            "status", "min_hits", "max_hits", "min_two_hop_proofs", "file_id", "has_more",
            "allowed_stop_reasons", "via_node"}, "expected_fields")
        if "status" in expected:
            statuses = expected["status"]
            if not isinstance(statuses, list):
                statuses = [statuses]
            require(statuses and all(isinstance(s, str) and s in STATUSES for s in statuses), "expected_status")
        for key in ("min_hits", "max_hits", "min_two_hop_proofs"):
            if key in expected:
                require(type(expected[key]) is int and 0 <= expected[key] <= 50, "expected_count")
        require(expected.get("min_hits", 0) <= expected.get("max_hits", 50), "expected_count")
        if "file_id" in expected:
            require(isinstance(expected["file_id"], str)
                    and re.fullmatch(r"f:[0-9a-f]{16}", expected["file_id"]), "expected_file_id")
        if "via_node" in expected:
            require(isinstance(expected["via_node"], str)
                    and re.fullmatch(r"(?:p:[0-9a-f]{8}|w:[0-9a-f]{12}|c:[0-9]{4})", expected["via_node"]),
                    "expected_via_node")
        require(type(expected.get("has_more")) in (bool, type(None)), "expected_has_more")
        reasons = expected.get("allowed_stop_reasons", [])
        require(isinstance(reasons, list) and all(isinstance(s, str) and LABEL.fullmatch(s) for s in reasons),
                "expected_stop_reasons")
    return cases


def sqlite_family(path):
    return {path, *(path.with_name(path.name + suffix) for suffix in ("-wal", "-shm", "-journal"))}


def prepare_paths(args):
    db, cases = args.db.resolve(strict=True), args.cases.resolve(strict=True)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as cx:
        root, generation = cx.execute("SELECT root,generation FROM config").fetchone()
    root = Path(root).resolve(strict=True)
    require(root.is_dir(), "corpus_root")
    report, log = args.output.resolve(), args.query_log.resolve()
    require(not os.path.lexists(args.output) and not os.path.lexists(args.query_log), "destination_exists")
    protected = sqlite_family(db) | sqlite_family(cases)
    logs = sqlite_family(log)
    require(report not in logs and not (protected & (logs | {report})), "destination_collision")
    for path in logs | {report}:
        require(not os.path.lexists(path), "destination_exists")
        require(not path.is_relative_to(root) and not any(p.exists() and p.samefile(root) for p in path.parents),
                "destination_inside_corpus")
    report.parent.mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    return db, cases, report, log, generation


def two_hop_proofs(hits, case):
    routes = []
    args = case["arguments"]
    for hit in hits:
        via = hit.get("via", {})
        steps = via.get("steps", [])
        require(via.get("hops", 0) == len(steps), "route_length")
        if len(steps) != 2:
            continue
        start = via.get("source_id") or via.get("seed_file_id")
        require(isinstance(start, str) and start, "route_source")
        node = start
        visited = {node}
        for index, step in enumerate(steps):
            require(step.get("direction") in ("forward", "reverse") and step.get("rel") in RELATIONS,
                    "route_step")
            if "rel_types" in args:
                require(step["rel"] in args["rel_types"], "route_relation")
            src, dst = step["src"], step["dst"]
            if step["direction"] == "reverse":
                src, dst = dst, src
            require(node == src and dst not in visited, "route_connection")
            require(step.get("evidence") and all(item.get("kind") and item.get("refs") for item in step["evidence"]),
                    "route_evidence")
            visited.add(dst)
            if index == 0:
                middle = dst
            node = dst
        require(node == (hit.get("id") or hit.get("file_id")), "route_endpoint")
        if case["tool"] == "why":
            require(start == args["source_id"] and node == args["target_id"], "why_endpoints")
        if case["tool"] == "expand":
            require(start in args["seeds"], "expand_source")
        routes.append((middle, hit.get("file_id")))
    return routes


def verify_reply(result, case, validator, encoder, args, generation, sample):
    data = result.structured_content
    require(validator.is_valid(data), "output_schema")
    meta, hits = data["meta"], data["hits"]
    sample.update(status=meta["status"], hits=len(hits), tokens=meta["tokens"])
    require(len(result.content) == 1 and result.content[0].type == "text", "text_blocks")
    content = result.content[0].text
    structured = canonical(data)
    require(content == structured, "canonical_text")
    count = len(encoder.encode_ordinary(content)) + len(encoder.encode_ordinary(structured))
    require(type(meta["tokens"]) is int and count == meta["tokens"] and 0 < count <= args.token_limit,
            "token_count")
    require((meta.get("tool"), meta.get("token_encoding"), meta.get("token_limit"),
             meta.get("token_count_method"), meta.get("tokens_scope")) ==
            (case["tool"], encoder.name, args.token_limit,
             "tiktoken.encode_ordinary", "content_text+canonical_structured_content"), "token_contract")
    require(meta.get("ms_scope") == "tool_execution" and meta.get("query_log") == "recorded", "log_contract")
    sample["log_row"] = (case["tool"], count, meta["ms"], encoder.name, meta["status"])
    require(not result.is_error and "error" not in data and meta["status"] in STATUSES, "tool_error")
    require(meta["index_generation"] == generation, "generation_changed")
    expected = case.get("expected", {})
    reasons = meta.get("stop_reasons")
    require(isinstance(reasons, list) and all(isinstance(s, str) and s in STOP_REASONS for s in reasons),
            "unknown_stop_reason")
    sample["stop_reasons"] = set(reasons)
    require(type(meta.get("exploration_incomplete")) is bool, "exploration_state")
    sample["exploration_incomplete"] = meta["exploration_incomplete"]
    for key in COUNTERS:
        if key in meta:
            require(type(meta[key]) is int and meta[key] >= 0, "invalid_graph_counter")
            sample[key] = meta[key]
    require("resource_unavailable" not in reasons, "unavailable_or_unknown_state")
    if "allowed_stop_reasons" in expected:
        require(set(reasons) <= set(expected["allowed_stop_reasons"]), "unexpected_stop_reason")
    routes = two_hop_proofs(hits, case)
    sample["proofs"] = len(routes)
    statuses = expected.get("status", list(STATUSES))
    require(meta["status"] in (statuses if isinstance(statuses, list) else [statuses]), "unexpected_status")
    require(expected.get("min_hits", 0) <= len(hits) <= expected.get("max_hits", 50), "unexpected_hit_count")
    require(len(routes) >= expected.get("min_two_hop_proofs", 0), "missing_two_hop_proof")
    if "via_node" in expected:
        require(any(mid == expected["via_node"] and ("file_id" not in expected or end == expected["file_id"])
                    for mid, end in routes), "missing_expected_route")
    if "file_id" in expected:
        require(any(hit["file_id"] == expected["file_id"] for hit in hits), "missing_expected_file")
    if "has_more" in expected:
        require(meta["has_more"] is expected["has_more"], "unexpected_has_more")


async def one_call(client, case, validator, encoder, args, generation):
    sample = {}
    started = perf_counter_ns()
    try:
        result = await client.call_tool(case["tool"], case["arguments"])
    except Exception:
        sample["failure"] = "client_call_failed"
    finally:
        sample["elapsed_ns"] = perf_counter_ns() - started
    if "failure" not in sample:
        try:
            verify_reply(result, case, validator, encoder, args, generation, sample)
        except CheckFailure as error:
            sample["failure"] = str(error)
        except Exception:
            sample["failure"] = "invalid_reply"
    return sample


def summary(calls, threshold_ms, tool):
    durations = [call["elapsed_ns"] for call in calls]
    ordered = sorted(durations)
    def percentile(p):
        if ordered:
            return ordered[(len(ordered) * p + 99) // 100 - 1] / 1e6
        return None
    tokens = [c["tokens"] for c in calls if type(c.get("tokens")) is int]
    failures = {str(i): c["failure"] for i, c in enumerate(calls, 1) if "failure" in c}
    counters = {}
    for key in COUNTERS:
        values = [c[key] for c in calls if key in c]
        counters[key + "_min"] = min(values, default=None)
        counters[key + "_max"] = max(values, default=None)
    return {"tool": tool, "samples": len(calls), "client_roundtrip_ms_samples": [n / 1e6 for n in durations],
            "p50_ms": percentile(50), "p95_ms": percentile(95), "p99_ms": percentile(99),
            "max_ms": percentile(100), "at_or_above_threshold": sum(n / 1e6 >= threshold_ms for n in durations),
            "failures": len(failures), "failure_by_sample": failures,
            "tokens_min": min(tokens, default=None), "tokens_max": max(tokens, default=None),
            "status_counts": dict(Counter(c["status"] for c in calls if "status" in c)),
            "stop_reason_counts": dict(sorted(Counter(r for c in calls for r in c.get("stop_reasons", ())).items())),
            "exploration_incomplete_count": sum(c.get("exploration_incomplete", False) for c in calls),
            **counters,
            "returned_hits": sum(c.get("hits", 0) for c in calls),
            "two_hop_proofs": sum(c.get("proofs", 0) for c in calls),
            "requests_with_two_hop_proof": sum(c.get("proofs", 0) > 0 for c in calls)}


async def benchmark(args, db, log, cases, generation):
    encoder = tiktoken.get_encoding(args.token_encoding)
    env = {k: os.environ[k] for k in ("TIKTOKEN_CACHE_DIR", "DATA_GYM_CACHE_DIR") if k in os.environ}
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    server = StdioServerParameters(command=sys.executable, cwd=str(log.parent), env=env,
                                   args=["-I", "-B", "-m", "atlas", "serve", "--db", str(db), "--query-log",
                                         str(log), "--token-encoding", encoder.name, "--token-limit", str(args.token_limit)])
    report = {"utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
              "os": platform.system(), "mcp": version("mcp"), "tiktoken": version("tiktoken"),
              "encoding": encoder.name, "token_limit": args.token_limit, "threshold_ms": args.threshold_ms,
              "repeats": args.repeats, "warmups_per_case": args.warmups, "index_generation": generation,
              "order": [c["label"] for c in cases], "startup": [], "session_failures": [],
              "timing": "Serial client.call_tool round trips, including SDK parsing; independent checks follow each timer.",
              "first_call_scope": "One new server process per case; operating-system disk cache is uncontrolled.",
              "percentile": "nearest rank, all attempted calls including failures"}
    samples = {phase: {c["label"]: [] for c in cases} for phase in ("first_calls", "warmups", "measured")}
    records = []

    async def session(first=None):
        timing = {"phase": "first_calls" if first else "persistent", "label": first["label"] if first else None}
        report["startup"].append(timing)
        try:
            with open(os.devnull, "wb") as stderr:
                started = perf_counter_ns()
                async with Client(stdio_client(server, errlog=stderr), read_timeout_seconds=60) as client:
                    timing["initialize_ms"] = (perf_counter_ns() - started) / 1e6
                    listed_at = perf_counter_ns()
                    specs = (await client.list_tools()).tools
                    timing["discovery_ms"] = (perf_counter_ns() - listed_at) / 1e6
                    timing["protocol"] = client.protocol_version
                    require(len(specs) == len(TOOLS) and {t.name for t in specs} == TOOLS, "tool_discovery")
                    validators = {}
                    for spec in specs:
                        Draft202012Validator.check_schema(spec.output_schema)
                        validators[spec.name] = Draft202012Validator(spec.output_schema)
                    phases = [("first_calls", 1)] if first else [("warmups", args.warmups), ("measured", args.repeats)]
                    for phase, rounds in phases:
                        for _ in range(rounds):
                            for case in ([first] if first else cases):
                                call = await one_call(client, case, validators[case["tool"]], encoder, args, generation)
                                samples[phase][case["label"]].append(call)
                                records.append(call.get("log_row"))
        except Exception:
            report["session_failures"].append({"phase": timing["phase"], "label": timing["label"]})

    for case in cases:
        await session(first=case)
    await session()
    failures, slow = 0, 0
    for phase, grouped in samples.items():
        report[phase] = {}
        for case in cases:
            detail = summary(grouped[case["label"]], args.threshold_ms, case["tool"])
            report[phase][case["label"]] = detail
            failures += detail["failures"]
            slow += detail["at_or_above_threshold"]

    logged_rows, verified = None, False
    try:
        with closing(sqlite3.connect(log.as_uri() + "?mode=ro", uri=True)) as cx:
            rows = cx.execute("SELECT tool,tokens,ms,encoding,status FROM query_log ORDER BY rowid").fetchall()
            logged_rows, verified = len(rows), rows == records
    except sqlite3.Error:
        pass
    planned = len(cases) * (1 + args.warmups + args.repeats)
    report.update(requests_planned=planned, requests_attempted=len(records), failures=failures,
                  threshold_violations=slow, query_log={"rows": logged_rows, "verified": verified},
                  success=(not report["session_failures"] and not failures and not slow
                           and len(records) == planned and verified))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("db", "cases", "output", "query-log"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=100)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--threshold-ms", type=float, default=500)
    parser.add_argument("--token-encoding", choices=["o200k_base", "cl100k_base"], default="o200k_base")
    parser.add_argument("--token-limit", type=int, default=2000)
    args = parser.parse_args()
    require(1 <= args.repeats <= 10000 and 0 <= args.warmups <= 100, "invalid_round_count")
    require(math.isfinite(args.threshold_ms) and args.threshold_ms > 0, "invalid_threshold")
    require(512 <= args.token_limit <= 2000, "invalid_token_limit")
    db, cases_path, output, log, generation = prepare_paths(args)
    report = asyncio.run(benchmark(args, db, log, read_cases(cases_path), generation))
    with output.open("x", encoding="utf-8") as target:
        json.dump(report, target, indent=2, ensure_ascii=True, allow_nan=False)
        target.write("\n")
    print(json.dumps({k: report[k] for k in ("success", "requests_attempted", "failures", "threshold_violations")}))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CheckFailure as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        sys.exit(2)
