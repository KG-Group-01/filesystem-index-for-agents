"""Command line interface for W2 indexing and inspection."""

import argparse
import json
import sqlite3
import sys

from .store import GraphStore


def _parser():
    parser = argparse.ArgumentParser(prog="atlas", description="Local filesystem graph index")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="build or update an index")
    scan.add_argument("--db", required=True, help="SQLite file outside the scan root")
    scan.add_argument("--root", help="authorized directory, required for the first scan")
    scan.add_argument("--exclude", action="append", help="exclude a name or relative glob; repeatable")
    stats = commands.add_parser("stats", help="report statistics for the last committed scan")
    stats.add_argument("--db", required=True)
    query = commands.add_parser("query", help="inspect the subgraph around one or more node IDs")
    query.add_argument("--db", required=True)
    query.add_argument("--rel", action="append", help="relationship to follow; repeatable")
    query.add_argument("--hops", type=int, default=1)
    query.add_argument("seeds", nargs="+")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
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
        else:
            result = GraphStore(args.db).query(args.seeds, args.rel, args.hops)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"atlas: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
