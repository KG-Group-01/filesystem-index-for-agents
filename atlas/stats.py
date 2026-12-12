"""Report graph size and quality from the last committed snapshot."""

from collections import defaultdict
import json

from .database import active_edges
from .version_cycles import cyclic_version_edges


LOW_CONFIDENCE = 0.5


def _cyclic_version_edges(edges):
    """Count distinct directed version edges that belong to cycles."""
    return len(cyclic_version_edges(edges))


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def graph_stats(db):
    directories = db.execute("SELECT id,parent_id FROM directories WHERE active=1").fetchall()
    placements = db.execute(
        "SELECT DISTINCT dir_id,file_id FROM locations WHERE active=1"
    ).fetchall()
    files = db.execute("SELECT COUNT(*) FROM locations WHERE active=1").fetchone()[0]
    file_ids = {row["file_id"] for row in placements}
    active = file_ids | {row["id"] for row in directories}
    active.update(row[0] for row in db.execute("SELECT id FROM nodes WHERE type NOT IN ('file','directory')"))
    connected = set()
    structural = len(placements)
    for directory in directories:
        if directory["parent_id"] is not None:
            structural += 1
            connected.update(directory)
    for row in placements:
        connected.update(row)

    semantic = low = 0
    memberships = defaultdict(int)
    versions = []
    for edge in active_edges(db):
        evidence = json.loads(edge["evidence"])
        if any(ref not in active for item in evidence for ref in item["refs"]):
            continue
        src, dst = edge["src"], edge["dst"]
        semantic += 1
        low += edge["confidence"] < LOW_CONFIDENCE
        connected.update((src, dst))
        if edge["rel"] == "NEXT_VERSION":
            versions.append((src, dst))
        elif edge["rel"] == "IN_WORK":
            memberships[src] += 1
    conflicts = _cyclic_version_edges(versions)
    conflicts += sum(count for count in memberships.values() if count > 1)
    isolated = len(active - connected)
    return {
        "files": files,
        "file_nodes": len(file_ids),
        "directories": len(directories),
        "nodes": len(active),
        "edges": structural + semantic,
        "containment_edges": structural,
        "semantic_edges": semantic,
        "isolated_nodes": isolated,
        "isolated_node_rate": _ratio(isolated, len(active)),
        "conflict_edges": conflicts,
        "conflict_edge_rate": _ratio(conflicts, semantic),
        "low_confidence_edges": low,
        "low_confidence_edge_rate": _ratio(low, structural + semantic),
    }
