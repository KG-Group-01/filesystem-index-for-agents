"""Budgeted retrieval from live files and evidence-backed graph relationships."""

from collections import defaultdict, deque
from itertools import islice
import json
import stat
from time import perf_counter

from .contract import RELATIONS, valid_id
from .query import MEMBERSHIP_TARGETS, location_signature
from .scope import ScopeError, file_identity, file_signature
from .search import rank_files


WEIGHTS = {"NEXT_VERSION": 1.0, "IN_WORK": 0.9, "IN_PROJECT": 0.7, "IN_CLASS": 0.3}
MEMBERSHIP_FOR = {kind: rel for rel, kind in MEMBERSHIP_TARGETS.items()}
MAX_METADATA_ROWS = 50000
MAX_EDGE_BYTES = 16 * 1024
MAX_EVIDENCE_BYTES = 256 * 1024


def validate_request(*, query=None, seeds=None, limit=10, seed_limit=5, hops=2,
                     rel_types=None, max_edges=1000, max_checks=200):
    if (query is None) == (seeds is None):
        raise ValueError("provide exactly one of query and seeds")
    for name, value, low, high in (
        ("limit", limit, 1, 50), ("seed_limit", seed_limit, 1, 10), ("hops", hops, 0, 2),
        ("max_edges", max_edges, 1, 5000), ("max_checks", max_checks, 1, 5000),
    ):
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} must be an integer from {low} to {high}")
    if query is not None:
        rank_files((), query)
    else:
        if isinstance(seeds, (str, bytes)):
            raise ValueError("seeds must be a collection of file IDs")
        try:
            items = iter(seeds)
        except TypeError as error:
            raise ValueError("seeds must be a collection of file IDs") from error
        unique = {}
        for item in items:
            if not valid_id("file", item):
                raise ValueError("seeds must contain valid file IDs")
            unique[item] = None
            if len(unique) > 10:
                raise ValueError("provide at most 10 distinct file IDs")
        if not unique:
            raise ValueError("provide at least one seed file ID")
        seeds = tuple(sorted(unique) if isinstance(seeds, (set, frozenset)) else unique)
    if rel_types is None:
        rel_types = tuple(WEIGHTS)
    else:
        if isinstance(rel_types, (str, bytes)):
            raise ValueError("rel_types must be a collection of relationship names")
        try:
            selected = set(rel_types)
        except TypeError as error:
            raise ValueError("rel_types must contain relationship names") from error
        if not selected <= WEIGHTS.keys():
            raise ValueError("unsupported expansion relationship")
        rel_types = tuple(rel for rel in WEIGHTS if rel in selected)
    return dict(query=query, seeds=seeds, limit=limit, seed_limit=seed_limit, hops=hops,
                rel_types=rel_types, max_edges=max_edges, max_checks=max_checks)


def _display_evidence(items):
    shown = []
    for item in items[:4]:
        refs = item["refs"]
        detail = item.get("detail", "")
        shown.append({"kind": item["kind"], "refs": refs[:8], "ref_count": len(refs),
                      "refs_truncated": len(refs) > 8, "detail": detail[:160],
                      "detail_truncated": len(detail) > 160})
    return shown


def _parse_evidence(raw, kinds):
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(items, list) or not items:
        return None
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get("kind"), str)
                or item["kind"] not in kinds or not isinstance(item.get("refs"), list)
                or not item["refs"] or not all(isinstance(ref, str) for ref in item["refs"])
                or not isinstance(item.get("detail", ""), str)):
            return None
    return items


class _Retrieval:
    def __init__(self, db, scope, root_fd, max_edges, max_checks):
        self.db, self.scope, self.root_fd = db, scope, root_fd
        self.max_edges, self.max_checks = max_edges, max_checks
        self.checks = self.evidence_bytes = 0
        self.reasons = set()
        self.types, self.files, self.paths, self.directories = {}, {}, {}, {}
        self.matches = defaultdict(list)
        self.edges = {}
        self.supported, self.examined_groups = set(), set()
        self.waiting = defaultdict(list)
        self.prerequisites = defaultdict(set)
        self.seed_selection_limited = False

    def node_type(self, node):
        if node not in self.types:
            row = self.db.execute("SELECT type FROM nodes WHERE id=?", (node,)).fetchone()
            self.types[node] = row[0] if row else None
        return self.types[node]

    def _can_check(self):
        if self.checks >= self.max_checks:
            self.reasons.add("check_budget")
            return False
        self.checks += 1
        return True

    def _live_path(self, row):
        path = row["path"]
        if path not in self.paths:
            if not self._can_check():
                return False
            live = False
            try:
                info = self.scope.lstat(self.root_fd, path)
                if stat.S_ISREG(info.st_mode):
                    actual, indexed = file_signature(info), location_signature(row)
                    live = actual == indexed
                    if not live and actual[:-1] == indexed[:-1]:
                        self.reasons.add("requires_rescan")
            except (FileNotFoundError, NotADirectoryError, ScopeError):
                pass
            except OSError:
                self.reasons.add("resource_unavailable")
            self.paths[path] = live
        return self.paths[path]

    def _live_directory(self, node):
        if node not in self.directories:
            row = self.db.execute(
                "SELECT path,device,inode FROM directories WHERE id=? AND active=1", (node,)
            ).fetchone()
            live = False
            if row and self._can_check():
                try:
                    info = self.scope.lstat(self.root_fd, row["path"])
                    live = stat.S_ISDIR(info.st_mode) and file_identity(info) == (row["device"], row["inode"])
                except (FileNotFoundError, NotADirectoryError, ScopeError):
                    pass
                except OSError:
                    self.reasons.add("resource_unavailable")
            self.directories[node] = live
        return self.directories[node]

    def _use_match(self, match):
        row = match["row"]
        if self._live_path(row):
            self.files[row["file_id"]] = (row["path"], match)
            return True
        return False

    def resolve_file(self, node):
        if node not in self.files:
            for match in self.matches.get(node, ()):
                if self._use_match(match):
                    return self.files[node]
                if self.checks >= self.max_checks and match["row"]["path"] not in self.paths:
                    break
            rows = self.db.execute(
                "SELECT * FROM locations WHERE file_id=? AND active=1 ORDER BY path", (node,))
            for row in rows:
                if self._live_path(row):
                    self.files[node] = (row["path"], None)
                    break
                if self.checks >= self.max_checks and row["path"] not in self.paths:
                    break
            self.files.setdefault(node, None)
        return self.files[node]

    def select_seeds(self, query, seeds, seed_limit):
        if query is None:
            # Explicit IDs are already the caller's selection, up to ten.
            return [node for node in seeds if self.resolve_file(node)]
        rows = self.db.execute("SELECT * FROM locations WHERE active=1 ORDER BY path LIMIT ?",
                               (MAX_METADATA_ROWS + 1,))
        ranked = rank_files(islice(rows, MAX_METADATA_ROWS), query)
        if next(rows, None) is not None:
            self.reasons.add("metadata_budget")
        for hit in ranked:
            self.matches[hit["row"]["file_id"]].append(hit)
        selected = []
        for hit in ranked:
            node = hit["row"]["file_id"]
            if node in self.files:
                continue
            if len(selected) == seed_limit:
                self.seed_selection_limited = True
                break
            if self._use_match(hit):
                selected.append(node)
            elif self.checks >= self.max_checks and hit["row"]["path"] not in self.paths:
                break
        return selected

    def _mark_supported(self, target):
        ready = [target]
        while ready:
            group = ready.pop()
            if group in self.supported:
                continue
            self.supported.add(group)
            for dependent, remaining in self.waiting.pop(group, ()):
                remaining.remove(group)
                if not remaining:
                    ready.append(dependent)

    def _register_membership(self, target, dependencies):
        # Only this membership's own target may be justified by the edge itself.
        remaining = dependencies - self.supported - {target}
        if not remaining:
            self._mark_supported(target)
        elif target not in self.supported:
            self.prerequisites[target].update(remaining)
            for dependency in remaining:
                self.waiting[dependency].append((target, remaining))

    def _inspect(self, key):
        src, rel, dst = key
        row = self.db.execute(
            """SELECT confidence,length(CAST(evidence AS BLOB)) AS n,
                      CASE WHEN length(CAST(evidence AS BLOB)) <= ? THEN evidence END AS evidence
               FROM edges WHERE src=? AND rel=? AND dst=? AND active=1""",
            (min(MAX_EDGE_BYTES, MAX_EVIDENCE_BYTES - self.evidence_bytes), src, rel, dst)
        ).fetchone()
        if row["evidence"] is None:
            self.reasons.add("edge_evidence_size" if row["n"] > MAX_EDGE_BYTES else "evidence_budget")
            return None
        self.evidence_bytes += row["n"]
        source_types, target_types, kinds = RELATIONS[rel]
        items = _parse_evidence(row["evidence"], kinds)
        if items is None:
            self.reasons.add("invalid_evidence")
            return None
        if self.node_type(src) not in source_types or self.node_type(dst) not in target_types:
            return None
        refs = {src, dst} | {ref for item in items for ref in item["refs"]}
        dependencies = set()
        for ref in sorted(refs):
            kind = self.node_type(ref)
            if kind in MEMBERSHIP_FOR:
                dependencies.add(ref)
            elif kind == "file":
                if not self.resolve_file(ref):
                    return None
            elif kind == "directory":
                if not self._live_directory(ref):
                    return None
            elif kind != "session":
                return None
        if rel in MEMBERSHIP_TARGETS:
            self._register_membership(dst, dependencies)
        step = {"src": src, "rel": rel, "dst": dst, "confidence": row["confidence"],
                "evidence": _display_evidence(items), "evidence_count": len(items),
                "evidence_truncated": len(items) > 4}
        return step, dependencies

    def incident(self, node, rel, direction):
        column, other = ("src", "dst") if direction == "forward" else ("dst", "src")
        # Both orders use the schema-v1 indexes. Sorting by confidence here
        # would require sorting an entire high-degree project or file class.
        rows = self.db.execute(
            f"SELECT src,rel,dst FROM edges WHERE {column}=? AND rel=? AND active=1 ORDER BY {other}",
            (node, rel))
        for row in rows:
            key = tuple(row)
            if key not in self.edges:
                if len(self.edges) >= self.max_edges:
                    self.reasons.add("edge_budget")
                    break
                self.edges[key] = self._inspect(key)
            yield self.edges[key]

    def prove(self, dependencies):
        # Discover only incoming membership proofs needed by this edge. Waiting
        # requirements are monotone: cycles alone cannot prove a group, while
        # an independent live member grounds all now-satisfied dependencies.
        pending = deque(sorted(dependencies - self.supported))
        visited = set()
        while pending and not dependencies <= self.supported:
            group = pending.popleft()
            if group in self.supported or group in visited:
                continue
            visited.add(group)
            if group not in self.examined_groups:
                self.examined_groups.add(group)
                relation = MEMBERSHIP_FOR[self.node_type(group)]
                for _ in self.incident(group, relation, "reverse"):
                    if group in self.supported:
                        break
            # A previous search may have stopped upon proving its own target.
            # Preserve deferred prerequisites for subsequent independent proofs.
            pending.extend(sorted(self.prerequisites[group] - self.supported - visited))
        return dependencies <= self.supported

    def neighbors(self, node, relations):
        kind = self.node_type(node)
        for relation in relations:
            src_types, dst_types, _ = RELATIONS[relation]
            for direction, allowed in (("forward", src_types), ("reverse", dst_types)):
                if kind in allowed:
                    for candidate in self.incident(node, relation, direction):
                        yield direction, candidate


def _route_key(route, seed_order):
    # Highest strength wins. Equal-strength explanations are reproducible
    # regardless of SQLite row insertion order or duplicated aliases.
    return (-route["strength"], len(route["steps"]), seed_order[route["seed"]],
            tuple((step["src"], step["rel"], step["dst"], step["direction"])
                  for step in route["steps"]))


def _expand(state, seeds, hops, relations):
    seed_order = {seed: i for i, seed in enumerate(seeds)}
    frontier, best = [], {}
    for seed in seeds:
        _, match = state.files[seed]
        strength = match["confidence"] if match else 1.0
        frontier.append({"seed": seed, "node": seed, "strength": strength,
                         "steps": [], "visited": (seed,)})
    for _ in range(hops):
        next_frontier = {}
        # Interleave frontier nodes: one high-degree group should not consume
        # every edge before other seeds or groups can contribute a candidate.
        streams = deque((route, iter(state.neighbors(route["node"], relations))) for route in frontier)
        while streams:
            route, stream = streams.popleft()
            item = next(stream, None)
            if item is None:
                continue
            streams.append((route, stream))
            direction, candidate = item
            if candidate is None:
                continue
            step, dependencies = candidate
            other = step["dst"] if direction == "forward" else step["src"]
            if other in route["visited"] or not state.prove(dependencies):
                continue
            strength = route["strength"] * step["confidence"] * WEIGHTS[step["rel"]] * 0.8
            path = {"seed": route["seed"], "node": other, "strength": strength,
                    "steps": [*route["steps"], {**step, "direction": direction}],
                    "visited": (*route["visited"], other)}
            key = (route["seed"], other)
            order = _route_key(path, seed_order)
            if key not in next_frontier or order < _route_key(next_frontier[key], seed_order):
                next_frontier[key] = path
            if other not in seed_order and state.node_type(other) == "file":
                if other not in best or order < _route_key(best[other], seed_order):
                    best[other] = path
        frontier = list(next_frontier.values())
        if not frontier:
            break
    return best


def _hit(node, resolved, route):
    path, match = resolved
    if route is None:
        lexical = match["score"] if match else 100
        strength = 0.0
        confidence = match["confidence"] if match else 1.0
        kind = match["match_kind"] if match else "explicit_seed"
        why = [match["why"] if match else "explicit file ID"]
        seed, steps = node, []
    else:
        lexical = match["score"] if match else 0
        strength = route["strength"]
        confidence = max(match["confidence"] if match else 0.0, strength)
        kind = match["match_kind"] if match else "graph"
        why = [match["why"]] if match else []
        seed, steps = route["seed"], route["steps"]
        why.extend(step["rel"] for step in steps)
    boost = 5 * strength if lexical else 0.0
    score = lexical + boost if lexical else 49 * strength
    return {"path": path, "file_id": node, "score": score, "why": why,
            "confidence": confidence, "match_kind": kind,
            "score_components": {"lexical_score": lexical, "graph_strength": strength,
                                 "graph_boost": boost},
            "via": {"seed_file_id": seed, "hops": len(steps), "steps": steps}}


def retrieve(db, scope, root_fd, *, query=None, seeds=None, limit=10, seed_limit=5,
             hops=2, rel_types=None, max_edges=1000, max_checks=200):
    """Rank current files within the caller's SQLite read snapshot and scope."""
    started = perf_counter()
    request = validate_request(query=query, seeds=seeds, limit=limit, seed_limit=seed_limit,
                               hops=hops, rel_types=rel_types, max_edges=max_edges,
                               max_checks=max_checks)
    generation = db.execute("SELECT generation FROM config").fetchone()[0]
    state = _Retrieval(db, scope, root_fd, max_edges, max_checks)
    seed_ids = state.select_seeds(query, request["seeds"], seed_limit)
    routes = _expand(state, seed_ids, hops, request["rel_types"])
    hits = [_hit(node, state.files[node], None) for node in seed_ids]
    hits.extend(_hit(node, state.files[node], route) for node, route in routes.items())
    seed_order = {node: i for i, node in enumerate(seed_ids)}
    hits.sort(key=lambda h: (-h["score"], h["via"]["hops"], seed_order[h["via"]["seed_file_id"]],
                             h["path"], h["file_id"]))
    result_limited = len(hits) > limit
    reasons = sorted(state.reasons)
    if result_limited:
        reasons.append("result_limit")
    has_more = True if result_limited else (None if state.reasons else False)
    return {"hits": hits[:limit], "meta": {
        "ms": round((perf_counter() - started) * 1000, 3),
        "tokens": None, "token_count_method": "not_measured",
        "index_generation": generation, "seed_ids": seed_ids,
        "seed_selection_limited": state.seed_selection_limited,
        "checked_locations": state.checks, "examined_edges": len(state.edges),
        "evidence_bytes": state.evidence_bytes, "exploration_incomplete": bool(state.reasons),
        "result_limit_reached": result_limited, "truncated": bool(reasons),
        "has_more": has_more, "stop_reasons": reasons, "ranking_scope": "validated_candidates",
        "confidence_kind": "rule_and_edge_strength",
    }}
