"""Reproducible W3 checks with labeled synthetic records and optional W1 ZIPs."""
import argparse
from collections import Counter
from hashlib import sha1
import json
from pathlib import Path, PurePosixPath
import random
from zipfile import ZipFile

from .relations import build_graph


def synthetic(seed, project_count):
    rng = random.Random(seed)
    files, projects, versions = [], {}, set()

    def add(path, project=None):
        file_id = "f:" + sha1(f"{seed}:{path}".encode()).hexdigest()[:16]
        files.append({"file_id": file_id, "path": path})
        if project is not None:
            projects[file_id] = project
        return file_id

    for index in range(project_count):
        root = f"workspace_{index % 20}/project_{index:04d}"
        # Project labels come from generation, independently of project inference.
        if index % 25:
            add(f"{root}/{rng.choice(['pyproject.toml', 'package.json', 'go.mod'])}", root)
        for family in range(10):
            prefix = rng.choice(["调查", "overview", "report", "meeting-notes", "分析"])
            order = sorted(rng.sample(range(1, 19), 4))
            chain = []
            for position, rank in enumerate(order):
                folder = rng.choice(["docs/draft", "shared/archive", "release"])
                # Exercise an unsupported naming convention and one ordinary distraction.
                suffix = f" revision-{rank}" if family == 0 else (
                    f"_第{rank}版" if position % 2 else f"_v{rank}"
                )
                chain.append(add(f"{root}/{folder}/{prefix}_{family}{suffix}.pdf", root))
            versions.update(zip(chain, chain[1:]))
            add(f"{root}/notes/reference_{family}.txt", root)
        add(f"misc/archive_{index:04d}/unrelated.txt")
    rng.shuffle(files)
    return files, projects, versions


def ratio(num, den):
    return num / den if den else None


def evaluate(graph, projects, versions):
    edges = graph["edges"]
    project_roots = {node["id"]: node["props"]["root"]
                     for node in graph["nodes"] if node["type"] == "project"}
    predicted_projects = {(e["src"], project_roots[e["dst"]])
                          for e in edges if e["rel"] == "IN_PROJECT"}
    project_truth = set(projects.items())
    tp = len(predicted_projects & project_truth)

    predicted_versions = {(e["src"], e["dst"])
                          for e in edges if e["rel"] == "NEXT_VERSION"}
    reversed_truth = {(target, source) for source, target in versions}
    correct = len(predicted_versions & versions)
    reversed_count = len(predicted_versions & reversed_truth)
    evidence_count = sum(bool(e["evidence"]) for e in edges)
    by_file = Counter(e["src"] for e in edges if e["rel"] == "IN_WORK")
    conflict_count = sum(
        (e["rel"] == "NEXT_VERSION" and (e["dst"], e["src"]) in predicted_versions)
        or (e["rel"] == "IN_WORK" and by_file[e["src"]] > 1)
        for e in edges
    )
    return {
        "version_chain_direction_acc": ratio(correct, correct + reversed_count),
        "version_chain_recall": ratio(correct, len(versions)),
        "version_chain_precision": ratio(correct, len(predicted_versions)),
        "project_belonging_f1": ratio(2 * tp, len(project_truth) + len(predicted_projects)),
        "edge_with_evidence_ratio": ratio(evidence_count, len(edges)),
        "conflict_edges_ratio": ratio(conflict_count, len(edges)),
        "counts": {
            "truth_version_edges": len(versions), "predicted_version_edges": len(predicted_versions),
            "correct_version_edges": correct, "reversed_version_edges": reversed_count,
            "truth_project_memberships": len(project_truth),
            "predicted_project_memberships": len(predicted_projects),
            "correct_project_memberships": tp, "edges": len(edges),
            "edges_with_evidence": evidence_count, "conflict_edges": conflict_count,
            "candidate_count": len(graph["candidates"]),
        },
    }


def archive_records(directory):
    packages = [directory / f"w1_data_part{i}.zip" for i in range(1, 5)]
    for package in packages:
        with ZipFile(package) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                digest = sha1()
                with archive.open(entry) as source:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(block)
                yield {"file_id": "f:" + digest.hexdigest()[:16],
                       "path": str(PurePosixPath(entry.filename))}


def smoke(files):
    graph = build_graph(files)
    return {
        "archive_files": len(files),
        "unique_content_ids": len({row["file_id"] for row in files}),
        "inferred_nodes": dict(Counter(node["type"] for node in graph["nodes"])),
        "inferred_edges": dict(Counter(edge["rel"] for edge in graph["edges"])),
        "candidates": dict(Counter(item["type"] for item in graph["candidates"])),
    }


def demo(path):
    files, _, _ = synthetic(73, 1)
    files = [row for row in files if "/project_0000/" in row["path"]][:12]
    files.extend([
        {"file_id": "f:0000000000000001", "path": "example/pyproject.toml"},
        {"file_id": "f:0000000000000002", "path": "example/docs/proposal_v1.md"},
        {"file_id": "f:0000000000000003", "path": "example/archive/proposal_v2.md"},
    ])
    graph = build_graph(files)
    graph["nodes"].extend(
        {"id": row["file_id"], "type": "file", "name": PurePosixPath(row["path"]).name,
         "props": {"path": row["path"]}}
        for row in files
    )

    with path.open("w", encoding="utf-8") as output:
        json.dump({"nodes": graph["nodes"], "edges": graph["edges"]},
                  output, ensure_ascii=False, indent=2)
        output.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--projects", type=int, default=1000)
    parser.add_argument("--w1-zips", type=Path)
    parser.add_argument("--demo", type=Path)
    args = parser.parse_args()
    if args.projects < 1:
        parser.error("--projects must be positive")
    files, projects, versions = synthetic(args.seed, args.projects)
    result = {
        "synthetic": {
            "seed": args.seed, "projects": args.projects, "file_records": len(files),
            **evaluate(build_graph(files), projects, versions),
        }
    }
    if args.w1_zips:
        result["w1_zip_smoke"] = smoke(list(archive_records(args.w1_zips)))
    if args.demo:
        demo(args.demo)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
