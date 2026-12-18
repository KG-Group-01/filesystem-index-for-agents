"""Build and validate the W2/W3 index over the imported group corpus."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    repo, data = args.repo.resolve(), args.data.resolve()
    imported = json.loads((data / "import-report.json").read_text(encoding="utf-8"))
    if imported.get("complete") is not True:
        raise ValueError("corpus import and mtime restoration have not completed")
    corpus = data / "corpus"
    db_path = data / "atlas.sqlite"
    if db_path.exists():
        raise ValueError("an index already exists; inspect it before rebuilding")
    records = [json.loads(line) for line in (data / "metadata" / "import-manifest.jsonl").read_text(encoding="utf-8").splitlines()]
    python = Path(sys.executable)
    timings = {}

    def command(name, *extra):
        print(json.dumps({"starting": name}), flush=True)
        started = time.perf_counter()
        result = subprocess.run([str(python), "-X", "utf8", "-B", "-m", "atlas", name,
                                 "--db", str(db_path), *extra], cwd=repo,
                                encoding="utf-8", capture_output=True, timeout=600)
        timings[name] = round(time.perf_counter() - started, 3)
        if result.returncode:
            (data / (name + "-error.txt")).write_text(result.stderr, encoding="utf-8")
            raise RuntimeError(f"{name} failed: {result.stderr}")
        value = json.loads(result.stdout)
        (data / (name + ".json")).write_text(result.stdout, encoding="utf-8")
        print(json.dumps({"completed": name, "seconds": timings[name]}, ensure_ascii=False), flush=True)
        return value

    scan = command("scan", "--root", str(corpus))
    if scan["files"] != imported["files"]:
        raise ValueError("scan count differs from verified corpus inventory")
    build = command("build")  # Only automatic W3 evidence; no invented project roots.
    stats = command("stats")
    exported = command("export")
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
        foreign_keys = db.execute("PRAGMA foreign_key_check").fetchall()
        actual = {r["path"]: r for r in db.execute("SELECT path,file_id,size,mtime_ns FROM locations WHERE active=1")}
        if set(actual) != {record["path"] for record in records}:
            raise ValueError("indexed paths differ from imported paths")
        for record in records:
            row = actual[record["path"]]
            if row["size"] != record["size"] or row["mtime_ns"] != record["local_mtime_ns"]:
                raise ValueError(f"indexed metadata mismatch: {record['path']}")
        relation_counts = dict(db.execute("SELECT rel,COUNT(*) FROM edges WHERE active=1 GROUP BY rel"))
        projects = [dict(row) for row in db.execute(
            "SELECT n.id,n.name,n.props,COUNT(e.src) AS member_file_ids FROM nodes n "
            "LEFT JOIN edges e ON e.dst=n.id AND e.rel='IN_PROJECT' AND e.active=1 "
            "WHERE n.type='project' GROUP BY n.id ORDER BY n.id")]
        for project in projects:
            project["props"] = json.loads(project["props"])
        if integrity != "ok" or foreign_keys:
            raise ValueError("SQLite integrity check failed")
    if stats["file_nodes"] != imported["unique_sha256"]:
        raise ValueError("indexed unique-content count differs from imported SHA-256 groups")
    if len(exported["nodes"]) != stats["nodes"] or len(exported["edges"]) != stats["edges"]:
        raise ValueError("live export differs from indexed graph statistics")
    candidates = Counter()
    for item in build["candidates"]:
        if item["type"] == "project":
            candidates["multiple_project_roots" if "roots" in item else "missing_project_evidence"] += 1
        else:
            candidates[item["type"]] += 1
    result = {
        "complete": True, "corpus_root": str(corpus), "database": str(db_path),
        "files": scan["files"], "unique_file_contents": stats["file_nodes"],
        "duplicate_locations": scan["files"] - stats["file_nodes"],
        "scan": scan, "stats": stats, "relation_counts": relation_counts,
        "confirmed_projects": projects, "candidate_counts": dict(candidates),
        "candidate_total": len(build["candidates"]), "manual_project_roots": False,
        "checks": {"sqlite_integrity": integrity, "foreign_key_violations": len(foreign_keys),
                   "all_imported_paths_sizes_mtimes_match": True, "live_export_matches_stats": True},
        "elapsed_seconds_including_cli_startup": timings,
        "notes": ["This is W2/W3 import and build validation, not a W4 MCP latency benchmark",
                  "No confirmed version edge means the current rules lack sufficient evidence; it does not prove that no versions exist"],
    }
    (data / "index-report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"complete": True, "files": result["files"], "unique_file_contents": result["unique_file_contents"],
                      "relations": relation_counts, "projects": len(projects), "candidates": dict(candidates),
                      "index_bytes": stats["index_bytes"], "report": str(data / "index-report.json")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
