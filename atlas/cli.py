"""Command line interface for W2 indexing and inspection."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .relations import rebuild
from .store import GraphStore


def _version_scope_config(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate directory-version config key")
            result[key] = value
        return result

    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("directory-version config must not exceed 64 KiB")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    except RecursionError as error:
        raise ValueError("directory-version config is too deeply nested") from error


def _parser():
    parser = argparse.ArgumentParser(prog="atlas", description="Local filesystem graph index")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="serve seven read-only MCP tools over stdio")
    serve.add_argument("--db", required=True, help="existing SQLite index; never scans or rebuilds")
    serve.add_argument("--token-encoding", choices=("o200k_base", "cl100k_base"), default="o200k_base")
    serve.add_argument("--token-limit", type=int, default=2000, help="combined result-copy token budget (512-2000)")
    serve.add_argument("--query-log", type=Path, help="SQLite metrics log outside the corpus; defaults beside the index")
    scan = commands.add_parser("scan", help="build or update an index")
    scan.add_argument("--db", required=True, help="SQLite file outside the scan root")
    scan.add_argument("--root", help="authorized directory, required for the first scan")
    scan.add_argument("--exclude", action="append", help="exclude a name or relative glob; repeatable")
    stats = commands.add_parser("stats", help="report statistics for the last committed scan")
    stats.add_argument("--db", required=True)
    locate = commands.add_parser("locate", help="search indexed filenames and relative paths")
    locate.add_argument("--db", required=True)
    locate.add_argument("--limit", type=int, default=10, help="maximum distinct file contents (1-50)")
    locate.add_argument("--max-checks", type=int, default=200, help="maximum live path checks (1-5000)")
    locate.add_argument("text", nargs="+", help="filename, partial path, or whitespace-separated keywords")
    for name, help_text in (
        ("search", "combine filename/path seeds with bounded graph retrieval"),
        ("expand", "expand verified relationships from indexed file IDs"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--db", required=True)
        command.add_argument("--limit", type=int, default=10, help="maximum distinct file results (1-50)")
        command.add_argument("--hops", type=int, default=2, help="maximum graph distance (0-2)")
        command.add_argument("--rel", action="append", choices=("NEXT_VERSION", "IN_WORK", "IN_PROJECT", "IN_CLASS"))
        command.add_argument("--max-edges", type=int, default=1000, help="shared graph/proof edge budget (1-5000)")
        command.add_argument("--max-checks", type=int, default=200, help="filesystem verification budget (1-5000)")
        if name == "search":
            command.add_argument("--seed-limit", type=int, default=5, help="maximum distinct search seeds (1-10)")
            command.add_argument("text", nargs="+", help="filename or relative-path keywords")
        else:
            command.add_argument("seeds", nargs="+", help="file IDs returned by locate")
    read = commands.add_parser("read", help="read a bounded UTF-8 preview of an indexed path")
    read.add_argument("--db", required=True)
    read.add_argument("--max-bytes", type=int, default=4096, help="source-byte budget (1-65536)")
    read.add_argument("--max-chars", type=int, default=2000, help="returned Unicode characters (1-16000)")
    read.add_argument("--file-id", help="require the file ID returned by locate")
    read.add_argument("path", help="exact indexed relative path, using forward slashes")
    query = commands.add_parser("query", help="inspect the subgraph around one or more node IDs")
    query.add_argument("--db", required=True)
    query.add_argument("--rel", action="append", help="relationship to follow; repeatable")
    query.add_argument("--hops", type=int, default=1)
    query.add_argument("--current-only", action="store_true", help="hide semantic groups without live members")
    query.add_argument("seeds", nargs="+")
    build = commands.add_parser("build", help="infer version, project and file class relationships")
    build.add_argument("--db", required=True)
    build.add_argument("--project-roots", type=Path, help="JSON object mapping relative roots to names")
    candidates = commands.add_parser("version-candidates", help="report directory-version candidates without writing graph edges")
    candidates.add_argument("--db", required=True, help="existing index; no scan or rebuild")
    candidates.add_argument("--config", type=Path, required=True, help="explicit two-version scope and path allowlist JSON")
    candidates.add_argument("--max-file-bytes", type=int, default=1048576,
                            help="source-byte limit per endpoint (1-16777216; default 1 MiB)")
    export = commands.add_parser("export", help="export the full visible graph as JSON")
    export.add_argument("--db", required=True)
    export.add_argument("--current-only", action="store_true", help="hide semantic groups without live members")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "serve":
        try:
            from .server import serve
        except ImportError:
            print('atlas serve: install MCP support with python -m pip install ".[mcp]"', file=sys.stderr)
            return 2
        return serve(args.db, token_encoding=args.token_encoding,
                     token_limit=args.token_limit, query_log_path=args.query_log)
    if args.command == "scan" and args.exclude and not args.root:
        parser.error("--exclude requires --root")
    try:
        if args.command == "scan":
            store = (
                GraphStore.create(args.db, args.root, args.exclude)
                if args.root else GraphStore(args.db)
            )
            result = store.scan()
        elif args.command == "stats":
            result = GraphStore(args.db).stats()
        elif args.command == "locate":
            result = GraphStore(args.db).search_files(" ".join(args.text), args.limit, args.max_checks)
        elif args.command in ("search", "expand"):
            store = GraphStore(args.db)
            options = dict(limit=args.limit, hops=args.hops, rel_types=args.rel,
                           max_edges=args.max_edges, max_checks=args.max_checks)
            result = (store.search_graph(" ".join(args.text), seed_limit=args.seed_limit, **options)
                      if args.command == "search" else store.expand_files(args.seeds, **options))
        elif args.command == "read":
            result = GraphStore(args.db).read_text(args.path, max_bytes=args.max_bytes,
                                                  max_chars=args.max_chars, expected_file_id=args.file_id)
        elif args.command == "build":
            roots = None
            if args.project_roots is not None:
                roots = json.loads(args.project_roots.read_text(encoding="utf-8-sig"))
                if not isinstance(roots, dict) or any(not isinstance(name, str) for name in roots.values()):
                    raise ValueError("project roots must map relative paths to project names")
                scope = GraphStore(args.db).scope
                for path in roots:
                    scope.parts(path)
            result = rebuild(GraphStore(args.db), roots)
        elif args.command == "version-candidates":
            from .directory_versions import collect_directory_candidates
            result = collect_directory_candidates(GraphStore(args.db),
                                                   _version_scope_config(args.config),
                                                   max_file_bytes=args.max_file_bytes)
        elif args.command == "export":
            result = GraphStore(args.db).export(current_only=args.current_only)
        else:
            result = GraphStore(args.db).query(args.seeds, args.rel, args.hops,
                                               current_only=args.current_only)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"atlas: {error}", file=sys.stderr)
        return 1
    # A text preview can contain characters absent from a Windows pipe's codec.
    print(json.dumps(result, ensure_ascii=args.command in ("read", "search", "expand", "version-candidates"), indent=2))
    failed = ((args.command == "read" and "error" in result)
              or (args.command == "version-candidates" and result["status"] == "incomplete"))
    return 1 if failed else 0
