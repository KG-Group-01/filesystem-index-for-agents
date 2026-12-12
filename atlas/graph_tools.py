"""Bounded, evidence-backed views of semantic groups and their files."""

from math import prod
from time import perf_counter

from .contract import RELATIONS, valid_id
from .retrieval import MEMBERSHIP_FOR, WEIGHTS, _Retrieval, _expand, _hit


MAP_METADATA_LIMIT = 4096
NAME_LIMIT = 160
_PREFIX = {"project": "p:", "work": "w:", "file_class": "c:"}
_EXTRA = {"map": {"kind", "limit"}, "project": {"file_id", "project_id", "limit"},
          "versions": {"file_id", "limit", "hops"}, "why": {"source_id", "target_id", "hops", "rel_types"}}


def _integer(args, key, default, low, high):
    value = args.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key} must be an integer from {low} to {high}")
    return value


def _id(args, key, kinds):
    value = args.get(key)
    if not any(valid_id(kind, value) for kind in kinds):
        raise ValueError(f"{key} must be a valid {'/'.join(kinds)} ID")
    return value


def _request(name, args):
    if not isinstance(name, str) or name not in _EXTRA:
        raise ValueError("unknown graph tool")
    if not isinstance(args, dict) or args.keys() - (_EXTRA[name] | {"max_edges", "max_checks"}):
        raise ValueError(f"unexpected arguments to {name}")
    params = {"max_edges": _integer(args, "max_edges", 1000, 1, 5000),
              "max_checks": _integer(args, "max_checks", 200, 1, 5000)}
    if name != "why":
        params["limit"] = _integer(args, "limit", 10, 1, 50)
    if name in ("versions", "why"):
        params["hops"] = _integer(args, "hops", 2, 0, 2)
    if name == "map":
        kind = args.get("kind", "all")
        if not isinstance(kind, str) or kind not in ("all", *_PREFIX):
            raise ValueError("kind must be all, project, work, or file_class")
        params["kind"] = kind
    if name == "versions":
        params["file_id"] = _id(args, "file_id", ("file",))
    if name == "project":
        if "file_id" in args and "project_id" in args:
            raise ValueError("supply only one of project_id and file_id")
        for key, kind in (("file_id", "file"), ("project_id", "project")):
            if key in args:
                params[key] = _id(args, key, (kind,))
    if name == "why":
        for key in ("source_id", "target_id"):
            params[key] = _id(args, key, ("file", *_PREFIX))
        if params["source_id"] == params["target_id"]:
            raise ValueError("source_id and target_id must differ")
        relations = args.get("rel_types", tuple(WEIGHTS))
        if not isinstance(relations, (list, tuple)) or any(
            not isinstance(rel, str) or rel not in WEIGHTS for rel in relations
        ):
            raise ValueError("rel_types must list supported expansion relationships")
        params["rel_types"] = tuple(rel for rel in WEIGHTS if rel in relations)
    return params


def _step(state, candidate, direction):
    if candidate is None:
        return None
    step, dependencies = candidate
    if state.prove(dependencies):
        return {**step, "direction": direction}
    return None


def _adjacent(state, node, relation, direction):
    for candidate in state.incident(node, relation, direction):
        step = _step(state, candidate, direction)
        if step is not None:
            yield step


def _direct(state, start, target, relations):
    """Look up exact endpoint pairs without walking a target's entire neighborhood."""
    start_type, target_type = state.node_type(start), state.node_type(target)
    for rel in relations:
        src_types, dst_types, _ = RELATIONS[rel]
        for src, dst, direction, a, b in (
            (start, target, "forward", src_types, dst_types),
            (target, start, "reverse", dst_types, src_types),
        ):
            if start_type not in a or target_type not in b:
                continue
            key = (src, rel, dst)
            if key not in state.edges:
                exists = state.db.execute(
                    "SELECT 1 FROM edges WHERE src=? AND rel=? AND dst=? AND active=1", key
                ).fetchone()
                if not exists:
                    continue
                if len(state.edges) >= state.max_edges:
                    state.reasons.add("edge_budget")
                    continue
                state.edges[key] = state._inspect(key)
            step = _step(state, state.edges[key], direction)
            if step is not None:
                return step
    return None


def _end(step):
    return step["dst"] if step["direction"] == "forward" else step["src"]


def _reverse(step):
    return {**step, "direction": "reverse" if step["direction"] == "forward" else "forward"}


def _group_witness(state, node, kind):
    """Return a concrete member file and its one- or two-edge route to the group."""
    for membership in _adjacent(state, node, MEMBERSHIP_FOR[kind], "reverse"):
        member = membership["src"]
        if state.node_type(member) == "file":
            return member, [_reverse(membership)]
        for work_member in _adjacent(state, member, "IN_WORK", "reverse"):
            return work_member["src"], [_reverse(work_member), _reverse(membership)]
    return None


def _confidence(steps):
    return prod(step["confidence"] for step in steps)


def _graph_hit(state, source, target, steps):
    kind = state.node_type(target)
    if kind == "file":
        path = state.files[target][0]
        name = path.rsplit("/", 1)[-1]
    else:
        path = None
        # A bounded display name is the only user-defined node property returned.
        name = state.db.execute("SELECT substr(name,1,?) FROM nodes WHERE id=?",
                                (NAME_LIMIT + 1, target)).fetchone()[0]
    confidence = _confidence(steps)
    return {"id": target, "type": kind, "path": path, "file_id": target if kind == "file" else None,
            "name": name[:NAME_LIMIT], "name_truncated": len(name) > NAME_LIMIT,
            "score": confidence, "confidence": confidence, "why": [step["rel"] for step in steps],
            "match_kind": "graph", "via": {
                "source_id": source, "seed_file_id": source if state.node_type(source) == "file" else None,
                "hops": len(steps), "steps": steps}}


def _list_groups(state, kind, limit):
    hits = []
    checked = 0
    for group_type in (_PREFIX if kind == "all" else (kind,)):
        prefix = _PREFIX[group_type]
        rows = state.db.execute(
            """SELECT id FROM nodes WHERE id>=? AND id<? AND type=? ORDER BY id LIMIT ?""",
            (prefix, prefix[0] + ";", group_type, MAP_METADATA_LIMIT - checked + 1))
        for row in rows:
            if checked == MAP_METADATA_LIMIT:
                state.reasons.add("metadata_budget")
                return hits
            checked += 1
            node = row["id"]
            witness = _group_witness(state, node, group_type)
            if witness:
                source, steps = witness
                hits.append(_graph_hit(state, source, node, steps))
                if len(hits) > limit:
                    return hits
    return hits


def _project_routes(state, node, kind):
    if kind == "file":
        for step in _adjacent(state, node, "IN_PROJECT", "forward"):
            yield step["dst"], [step]
        for work in _adjacent(state, node, "IN_WORK", "forward"):
            for project in _adjacent(state, work["dst"], "IN_PROJECT", "forward"):
                yield project["dst"], [work, project]
    else:
        for member in _adjacent(state, node, "IN_PROJECT", "reverse"):
            source = member["src"]
            if state.node_type(source) == "file":
                yield source, [member]
            else:
                for file in _adjacent(state, source, "IN_WORK", "reverse"):
                    yield file["src"], [member, file]


def _project(state, params):
    if "file_id" not in params and "project_id" not in params:
        return _list_groups(state, "project", params["limit"])
    kind = "file" if "file_id" in params else "project"
    source = params[kind + "_id"]
    if state.node_type(source) != kind:
        return []
    # Keep one verified path per target. A direct membership takes priority.
    best = {}
    for target, steps in _project_routes(state, source, kind):
        order = (len(steps), -_confidence(steps), tuple((s["src"], s["rel"], s["dst"]) for s in steps))
        if target not in best or order < best[target][0]:
            best[target] = order, steps
    return [_graph_hit(state, source, target, best[target][1])
            for target in sorted(best, key=lambda n: (best[n][0], n))]


def _versions(state, file_id, hops):
    if not hops or state.node_type(file_id) != "file" or not state.resolve_file(file_id):
        return []
    routes = _expand(state, [file_id], hops, ("NEXT_VERSION", "IN_WORK"))
    hits = []
    for node, route in routes.items():
        hit = _hit(node, state.files[node], route)
        name = hit["path"].rsplit("/", 1)[-1]
        hit.update(id=node, type="file", name=name[:NAME_LIMIT], name_truncated=len(name) > NAME_LIMIT)
        hit["via"]["source_id"] = file_id
        hits.append(hit)
    return sorted(hits, key=lambda hit: (-hit["score"], hit["via"]["hops"], hit["path"], hit["id"]))


def _why(state, source, target, hops, relations):
    if not hops or not relations or not state.node_type(source) or not state.node_type(target):
        return []
    direct = _direct(state, source, target, relations)
    if direct:
        return [_graph_hit(state, source, target, [direct])]
    if hops == 2:
        for direction, candidate in state.neighbors(source, relations):
            first = _step(state, candidate, direction)
            if first is None:
                continue
            intermediate = _end(first)
            if intermediate in (source, target):
                continue
            last = _direct(state, intermediate, target, relations)
            if last:
                return [_graph_hit(state, source, target, [first, last])]
    return []


def run_graph_tool(store, name, args):
    """Run one curated graph view in a single read transaction and authorized root."""
    started = perf_counter()
    params = _request(name, args)
    with store._transaction() as db, store.scope.open_root() as root_fd:
        generation = db.execute("SELECT generation FROM config").fetchone()[0]
        state = _Retrieval(db, store.scope, root_fd, params["max_edges"], params["max_checks"])
        if name == "map":
            hits = _list_groups(state, params["kind"], params["limit"])
        elif name == "project":
            hits = _project(state, params)
        elif name == "versions":
            hits = _versions(state, params["file_id"], params["hops"])
        else:
            hits = _why(state, params["source_id"], params["target_id"], params["hops"], params["rel_types"])
    limit = params.get("limit", 1)
    result_limited = len(hits) > limit
    reasons = sorted(state.reasons)
    if result_limited:
        reasons.append("result_limit")
    return {"hits": hits[:limit], "meta": {
        "index_generation": generation, "ms": round((perf_counter() - started) * 1000, 3),
        "tokens": None, "token_count_method": "not_measured", "checked_locations": state.checks,
        "examined_edges": len(state.edges), "evidence_bytes": state.evidence_bytes,
        "max_edges": params["max_edges"], "max_checks": params["max_checks"],
        "truncated": bool(reasons), "has_more": True if result_limited else (None if state.reasons else False),
        "exploration_incomplete": bool(state.reasons), "result_limit_reached": result_limited,
        "stop_reasons": reasons, "confidence_kind": "rule_and_edge_strength",
    }}
