"""Read-only evidence for two explicitly selected version directories."""

from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import PurePosixPath, PureWindowsPath
import re
import sqlite3

from .query import location_signature
from .relations import MARKERS
from .scope import ScopeError, file_signature


_CONFIG = "atlas-directory-version-scope-v1"
_VERSION = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9}){0,7}")


def _path(value, *, allow_root=False):
    if allow_root and value == ".":
        return value
    if not isinstance(value, str) or "\0" in value or "\\" in value:
        raise ValueError("expected an unmodified relative POSIX path")
    if PureWindowsPath(value).drive or any(
        part in ("", ".", "..") for part in value.split("/")
    ):
        raise ValueError("expected an unmodified relative POSIX path")
    return value


def _inside(path, root):
    return root == "." or path == root or path.startswith(root + "/")


def _rank(label):
    if not isinstance(label, str) or not _VERSION.fullmatch(label):
        raise ValueError("expected one to eight numeric version components of up to nine digits each")
    rank = list(map(int, label.split(".")))
    while len(rank) > 1 and rank[-1] == 0:
        rank.pop()
    return rank


def validate_config(config):
    """Validate a JSON configuration, preserving the spelling of every path and label."""
    required = {"schema", "root", "versions", "paths"}
    if not isinstance(config, dict) or not required <= config.keys() <= required | {"exclude_prefixes"}:
        raise ValueError("invalid directory-version configuration fields")
    if config["schema"] != _CONFIG:
        raise ValueError("unsupported directory-version configuration schema")
    root = _path(config["root"], allow_root=True)
    versions = config["versions"]
    if not isinstance(versions, list) or len(versions) != 2:
        raise ValueError("exactly two version directories are required")
    versions = sorted(versions, key=_rank)
    if _rank(versions[0]) == _rank(versions[1]):
        raise ValueError("the version directories must have distinct numeric ranks")
    paths, excluded = config["paths"], config.get("exclude_prefixes", [])
    if not isinstance(paths, list) or not 1 <= len(paths) <= 32 or not isinstance(excluded, list):
        raise ValueError("expected 1 to 32 paths and an optional list of excluded prefixes")
    for entries in (paths, excluded):
        for entry in entries:
            _path(entry)
        if len(set(entries)) != len(entries):
            raise ValueError("duplicate path or excluded prefix")
    for path in paths:
        if any(part.casefold().endswith(".dist-info") for part in (root + "/" + path).split("/")):
            raise ValueError("distribution metadata is outside the candidate scope")
        if any(_inside(path, prefix) for prefix in excluded):
            raise ValueError("an allowed path overlaps an excluded prefix")
    return {"schema": _CONFIG, "root": root, "versions": versions,
            "paths": list(paths), "exclude_prefixes": list(excluded)}


def _scope_record(db):
    row = db.execute("SELECT root,device,inode,excludes,generation FROM config").fetchone()
    if row is None:
        raise ValueError("index scope configuration is missing")
    return tuple(row)


def _evidence_metadata(db, paths):
    placeholders = ",".join("?" for _ in paths)
    rows = {row["path"]: row for row in db.execute(
        f"""SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
            WHERE l.active=1 AND l.path IN ({placeholders})""", paths)}
    ids = {row["file_id"] for row in rows.values()}
    aliases, markers = defaultdict(list), set()
    # Only index metadata is needed for aliases and marker names. Retain even
    # an unverified alias: suppressing it could manufacture a unique family.
    for path, file_id in db.execute("SELECT path,file_id FROM locations WHERE active=1 ORDER BY path"):
        if file_id in ids:
            aliases[file_id].append(path)
        parent, _, name = path.rpartition("/")
        if name.casefold() in MARKERS:
            markers.add(parent or ".")

    return rows, aliases, markers


def _project_roots(db, ids):
    projects, unknown = defaultdict(set), set()
    if ids:
        placeholders = ",".join("(?)" for _ in ids)
        for file_id, raw in db.execute(
            f"""WITH targets(file_id) AS (VALUES {placeholders}),
                     sources(file_id,node_id) AS (
                       SELECT file_id,file_id FROM targets
                       UNION ALL
                       SELECT t.file_id,w.dst FROM targets t JOIN edges w ON w.src=t.file_id
                        WHERE w.active=1 AND w.rel='IN_WORK'
                     )
                SELECT DISTINCT s.file_id,n.props FROM sources s
                  JOIN edges p ON p.src=s.node_id AND p.active=1 AND p.rel='IN_PROJECT'
                  JOIN nodes n ON n.id=p.dst""", tuple(ids)):
            try:
                project = json.loads(raw)
                projects[file_id].add(_path(project["root"], allow_root=True))
            except (KeyError, TypeError, ValueError):
                unknown.add(file_id)
    return projects, unknown


def _verified_hash(scope, row):
    path, signature = row["path"], location_signature(row)
    sha1, sha256 = hashlib.sha1(), hashlib.sha256()
    with scope.open_root() as root_fd, scope.open_indexed_file(
        root_fd, path, signature, row["digest"], require_exact_signature=True
    ) as stream:
        if file_signature(scope.stat_file(stream)) != signature:
            raise ScopeError("indexed file changed before verification")
        remaining = row["size"]
        while remaining > 0:
            chunk = os.read(stream.fileno(), min(65536, remaining))
            if not chunk:
                raise ScopeError("indexed file ended early")
            sha1.update(chunk)
            sha256.update(chunk)
            remaining -= len(chunk)
        digest = sha1.hexdigest()
        if (file_signature(scope.stat_file(stream)) != signature
                or digest != row["digest"] or row["file_id"] != "f:" + digest[:16]):
            raise ScopeError("indexed file changed during verification")
        with scope.open_root() as current_root:
            if file_signature(scope.lstat(current_root, path)) != signature:
                raise ScopeError("indexed path changed during verification")
    return sha256.hexdigest()


def _candidate(scope, config, inner_path, endpoints, metadata, max_bytes, scope_matches):
    rows, aliases, markers, projects, unknown = metadata
    observations, reasons = [], set()
    allowed_paths = set(endpoints)
    for version, path in zip(config["versions"], endpoints):
        row = rows.get(path)
        file_id = row["file_id"] if row is not None else None
        roots = set(projects.get(file_id, ()))
        roots.update(str(p) for p in PurePosixPath(path).parents
                     if str(p) in markers and _inside(str(p), config["root"]))
        alias_paths = aliases.get(file_id, [])
        if any(alias not in allowed_paths for alias in alias_paths):
            reasons.add("content_alias_conflict")
        if file_id in unknown or any(root != config["root"] for root in roots):
            reasons.add("project_boundary_conflict")
        state, digest = "missing", None
        if row is not None:
            if not scope_matches:
                state = "unavailable"
            elif row["size"] > max_bytes:
                state = "byte_limit"
            else:
                try:
                    digest = _verified_hash(scope, row)
                    state = "verified"
                except OSError:
                    state = "unavailable"
        observations.append({"version": version, "rank": _rank(version), "path": path,
                             "file_id": file_id, "size": row["size"] if row is not None else None,
                             "sha256": digest, "status": state, "aliases": alias_paths,
                             "project_roots": sorted(roots)})
    return {"inner_path": inner_path, "observations": observations, "reasons": sorted(reasons)}


def _finish_candidate(scope, rows, candidate):
    # Recheck even the first witness after all families have been hashed. This
    # observes changes during collection without opening any further file bodies.
    observations = candidate["observations"]
    reasons = set(candidate["reasons"])
    for item in observations:
        if item["status"] == "verified":
            path = item["path"]
            try:
                with scope.open_root() as current_root:
                    if file_signature(scope.lstat(current_root, path)) != location_signature(rows[path]):
                        raise ScopeError("indexed path changed during collection")
            except OSError:
                item.update(status="unavailable", sha256=None)
        if item["status"] != "verified":
            reasons.add(item["status"])
    older, newer = observations
    if older["sha256"] is not None and older["sha256"] == newer["sha256"]:
        reasons.add("same_content")
    elif older["status"] == newer["status"] == "verified" and older["file_id"] == newer["file_id"]:
        # A file ID shared by distinct verified bytes cannot express a version edge.
        reasons.add("content_id_conflict")
    if any(item["status"] != "verified" for item in observations):
        status = "incomplete"
    else:
        status = "ambiguous" if reasons else "candidate"
    candidate.update(status=status, reasons=sorted(reasons))
    if status == "candidate":
        candidate["proposed_order"] = {"older_file_id": older["file_id"], "newer_file_id": newer["file_id"]}


def collect_directory_candidates(store, config, *, max_file_bytes=1048576):
    """Check only allowlisted file bodies and return observations for manual review."""
    config = validate_config(config)
    if type(max_file_bytes) is not int or not 1 <= max_file_bytes <= 16 * 1024 * 1024:
        raise ValueError("max_file_bytes must be an integer from 1 through 16777216")
    root, versions = config["root"], config["versions"]
    endpoints = {inner: [str(PurePosixPath(root, label, inner)) for label in versions]
                 for inner in config["paths"]}
    with store._transaction() as db:
        snapshot = _scope_record(db)
        scope = store.scope
        scope_matches = (snapshot[:3] == (str(scope.root), *scope.identity)
                         and tuple(json.loads(snapshot[3])) == scope.excludes)
        paths = [path for pair in endpoints.values() for path in pair]
        rows, aliases, markers = _evidence_metadata(db, paths)
        ids = {row["file_id"] for row in rows.values()}
        memberships = _project_roots(db, ids)
        metadata = rows, aliases, markers, *memberships
        candidates = [_candidate(scope, config, inner, pair, metadata, max_file_bytes, scope_matches)
                      for inner, pair in endpoints.items()]
        for candidate in candidates:
            _finish_candidate(scope, rows, candidate)
    # Graph-only membership changes need not advance the filesystem scan generation.
    try:
        with store._transaction() as db:
            unchanged = _scope_record(db) == snapshot and _project_roots(db, ids) == memberships
    except (sqlite3.Error, OSError, ValueError):
        unchanged = False
    if not unchanged or not scope_matches:
        for candidate in candidates:
            candidate["status"] = "incomplete"
            candidate["reasons"] = sorted(set(candidate["reasons"]) | {"snapshot_changed"})
            candidate.pop("proposed_order", None)
    counts = Counter(candidate["status"] for candidate in candidates)
    return {"schema": "atlas-directory-version-candidates-v1", "root": root, "versions": versions,
            "scan_generation": snapshot[4], "candidates": candidates,
            "summary": {name: counts[name] for name in ("candidate", "ambiguous", "incomplete")},
            "status": "incomplete" if counts["incomplete"] else "ok",
            "graph_edges_written": 0, "project_configuration_applied": False}
