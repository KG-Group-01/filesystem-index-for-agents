"""W3 inference over file records supplied by a W2 adapter."""
from collections import defaultdict
import json
from pathlib import PurePosixPath
import re
import unicodedata
from uuid import NAMESPACE_URL, uuid5

from .contract import class_id, project_id, work_id

VERSION = re.compile(
    r"[\s._-]*(?:v(?:er(?:sion)?)?[\s._-]*(?P<latin>\d+(?:\.\d+)*)"
    r"|第?(?P<chinese>\d+(?:\.\d+)*)版)$", re.IGNORECASE
)
MARKERS = {"pyproject.toml", "package.json", "cargo.toml", "go.mod",
           "pom.xml", "composer.json", ".project"}
CLASSES = (
    ("文档", "doc docx pdf rtf odt md txt"),
    ("表格与数据", "csv tsv xls xlsx ods parquet dta json jsonl yaml yml"),
    ("演示", "ppt pptx odp"),
    ("代码", "py js ts java cpp c h rs go rb r m sh ps1 sql ipynb html css"),
    ("图像", "jpg jpeg png gif svg webp bmp tiff"),
    ("音视频", "wav mp3 flac mp4 mov avi mkv"),
    ("归档", "zip rar 7z tar gz bz2"),
    ("其他", ""),
)
CLASS_BY_SUFFIX = {
    suffix: index for index, (_, suffixes) in enumerate(CLASSES, 1)
    for suffix in suffixes.split()
}
ENDPOINTS = {
    "IN_WORK": ("file", "work"),
    "NEXT_VERSION": ("file", "file"),
    "IN_PROJECT": ("file", "project"),
    "IN_CLASS": ("file", "file_class"),
}


EVIDENCE_PREFIX = "atlas:w3:v1 "


def normalize(path, *, allow_root=False):
    text = str(path)
    if allow_root and text == ".":
        return PurePosixPath(".")
    path = PurePosixPath(text.replace("\\", "/"))
    if not path.parts or path.is_absolute() or ".." in path.parts or ":" in path.parts[0]:
        raise ValueError("W3 requires paths relative to the scanned root")
    return path


def write_edge(edges, types, source, relation, target, confidence, evidence):
    if (types[source], types[target]) != ENDPOINTS[relation]:
        raise ValueError(f"Invalid endpoints for {relation}")
    if source == target or not evidence or any(not item for item in evidence.values()):
        raise ValueError(f"Missing or invalid evidence for {relation}")
    if not 0 < confidence <= 1:
        raise ValueError("Confidence must be in (0, 1]")
    kind = {
        "NEXT_VERSION": "filename", "IN_WORK": "filename",
        "IN_PROJECT": "manual" if "configured_root" in evidence else "path",
        "IN_CLASS": "extension",
    }[relation]
    refs = [source, target]
    refs.extend(evidence[key] for key in ("work_id", "marker_id") if key in evidence)
    detail = EVIDENCE_PREFIX + json.dumps(evidence, ensure_ascii=False, sort_keys=True)
    edges.append(dict(src=source, rel=relation, dst=target,
                      confidence=confidence,
                      evidence=[{"kind": kind, "refs": refs, "detail": detail}]))


def build_graph(files, project_roots=None):
    """Return inferred nodes, edges and human-review candidates.

    Each file record has file_id and a scan-root-relative path. Multiple paths may
    share an id. An optional mapping supplies manually confirmed project roots.
    """
    file_rows = {}
    for row in files:
        path, file_id = normalize(row["path"]), row["file_id"]
        if file_rows.setdefault(path, file_id) != file_id:
            raise ValueError(f"Inconsistent file IDs for {path}")
    roots = {}
    for path, name in (project_roots or {}).items():
        root = normalize(path, allow_root=True)
        roots[root] = (str(name).strip(), {"configured_root": str(root)})
    if any(not name for name, _ in roots.values()):
        raise ValueError("Project names must be nonempty")
    for path in sorted(file_rows):
        if path.name.casefold() in MARKERS:
            roots.setdefault(path.parent, (path.parent.name or ".", {
                "marker": str(path), "marker_id": file_rows[path],
            }))

    types = dict.fromkeys(file_rows.values(), "file")
    nodes, edges, candidates = [], [], []
    versions, assignments, classes = defaultdict(list), defaultdict(dict), defaultdict(set)
    unconfirmed = defaultdict(set)

    node_props = {}

    def node(id_, type_, name, props):
        if id_ in types:
            if types[id_] != type_ or node_props[id_] != props:
                raise ValueError(f"Conflicting node type for {id_}")
            return
        types[id_] = type_
        node_props[id_] = props
        nodes.append(dict(id=id_, type=type_, name=name, props=props))

    for path, file_id in sorted(file_rows.items()):
        root = next((parent for parent in path.parents if parent in roots), None)
        if root is not None:
            assignments[file_id][root] = roots[root]
        elif len(path.parts) > 1:
            unconfirmed[file_id].add(str(path.parent))

        suffix = path.suffix.casefold().lstrip(".")
        classes[file_id].add(suffix)
        stem = unicodedata.normalize("NFKC", path.stem).casefold()
        match = VERSION.search(stem)
        if match and stem[:match.start()].strip():
            family = stem[:match.start()].strip()
            rank = tuple(map(int, (match["latin"] or match["chinese"]).split(".")))
            # Treat v1 and v1.0 as the same rank rather than guessing their order.
            while len(rank) > 1 and rank[-1] == 0:
                rank = rank[:-1]
            scope = str(root if root is not None else path.parent)
            versions[(scope, family, suffix)].append((rank, file_id, str(path)))

    for file_id, possible in sorted(assignments.items()):
        if len(possible) > 1:
            candidates.append({"type": "project", "file_id": file_id,
                               "roots": [str(root) for root in sorted(possible)]})
            continue
        root, (name, evidence) = next(iter(possible.items()))
        full_uuid = uuid5(NAMESPACE_URL, f"atlas-project:{root}")
        project_node = project_id(full_uuid)
        node(project_node, "project", name, {"root": str(root), "uuid": str(full_uuid)})
        write_edge(edges, types, file_id, "IN_PROJECT", project_node,
                   1.0 if "configured_root" in evidence else 0.85, evidence)

    for file_id, names in sorted(unconfirmed.items()):
        if file_id not in assignments:
            candidates.append({"type": "project", "file_id": file_id,
                               "folders": sorted(names)})

    for file_id, suffixes in sorted(classes.items()):
        by_class = defaultdict(list)
        for suffix in sorted(suffixes):
            by_class[CLASS_BY_SUFFIX.get(suffix, len(CLASSES))].append(suffix or "(无扩展名)")
        for index, observed in sorted(by_class.items()):
            class_node = class_id(index)
            node(class_node, "file_class", CLASSES[index - 1][0], {})
            write_edge(edges, types, file_id, "IN_CLASS", class_node, 1.0,
                       {"extensions": observed})

    possible_families = defaultdict(set)
    for key, members in versions.items():
        ids = {file_id for _, file_id, _ in members}
        if len(ids) > 1:
            for file_id in ids:
                possible_families[file_id].add(key)
    ambiguous_files = {file_id for file_id, keys in possible_families.items() if len(keys) > 1}
    for file_id in sorted(ambiguous_files):
        candidates.append({"type": "work", "file_id": file_id,
                           "families": sorted(possible_families[file_id])})

    for key, members in sorted(versions.items()):
        # File identity can be shared by aliases. Only singleton ranks may order files.
        by_rank, ranks_by_file = defaultdict(dict), defaultdict(set)
        observations = defaultdict(list)
        for rank, file_id, path in members:
            by_rank[rank].setdefault(file_id, path)
            ranks_by_file[file_id].add(rank)
            observations[rank].append({"rank": rank, "file_id": file_id, "path": path})
        scope, name, suffix = key
        family_name = json.dumps(key, ensure_ascii=False)
        eligible = set(ranks_by_file) - ambiguous_files
        work_node = work_id(family_name) if len(eligible) >= 2 else None
        # Preserve ambiguity even when there are too few distinct contents to
        # establish a work. Each candidate contains all aliases at its own rank;
        # family metadata links the ranks without duplicating all observations.
        for rank, matching in sorted(by_rank.items()):
            reasons = []
            if len(matching) > 1:
                reasons.append("multiple_contents_at_rank")
            if any(len(ranks_by_file[file_id]) > 1 for file_id in matching):
                reasons.append("content_at_multiple_ranks")
            if reasons:
                candidates.append({
                    "type": "version_order", "work_id": work_node,
                    "family": {"scope": scope, "name": name, "extension": suffix},
                    "rank": rank, "file_ids": sorted(matching), "reasons": reasons,
                    "observations": sorted(observations[rank],
                                           key=lambda item: (item["file_id"], item["path"])),
                })
        if work_node is None:
            continue
        node(work_node, "work", name, {
            "scope": scope, "extension": suffix, "family_name": family_name,
        })
        for file_id in sorted(eligible):
            file_ranks = sorted(ranks_by_file[file_id])
            write_edge(edges, types, file_id, "IN_WORK", work_node, 0.90,
                       {"family": name, "scope": scope, "ranks": file_ranks})
        for left, right in zip(sorted(by_rank), sorted(by_rank)[1:]):
            older, newer = by_rank[left], by_rank[right]
            if len(older) != 1 or len(newer) != 1:
                continue
            source, target = next(iter(older)), next(iter(newer))
            if source in ambiguous_files or target in ambiguous_files:
                continue
            if len(ranks_by_file[source]) != 1 or len(ranks_by_file[target]) != 1:
                continue
            write_edge(edges, types, source, "NEXT_VERSION", target, 0.95,
                       {"work_id": work_node, "older_path": older[source],
                        "newer_path": newer[target], "older_rank": left, "newer_rank": right})

    return {"nodes": nodes, "edges": edges, "candidates": candidates}


def rebuild(store, project_roots=None):
    """Infer W3 relationships and atomically replace the previous W3 output."""
    snapshot = store.file_snapshot()
    graph = build_graph(snapshot["files"], project_roots)
    applied = store.apply_graph(nodes=graph["nodes"], edges=graph["edges"],
                                replace_evidence_prefix=EVIDENCE_PREFIX,
                                expected_generation=snapshot["generation"])
    return {"nodes": len(graph["nodes"]), "edges": applied["edges"],
            "candidates": graph["candidates"] + applied["candidates"]}
