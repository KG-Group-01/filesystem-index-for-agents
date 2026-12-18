"""W2 entry points shared by the scanner, graph writers, and graph readers."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
from time import perf_counter
import tempfile

from . import database, scanner
from .contract import RELATIONS, json_text, valid_id
from .query import Query, live_location, location_props, location_signature
from .scope import DEFAULT_EXCLUDES, Scope, ScopeError, file_identity, inspect_root
from .search import rank_files
from .reader import read_prefix, validate_limits
from .retrieval import retrieve, validate_request
from .stats import graph_stats
from .version_cycles import cyclic_version_edges


def _comparison_path(path):
    """Normalize Windows extended spelling only for physical containment checks."""
    text = str(path)
    if os.name == "nt":
        if text[:8].casefold() == "\\\\?\\unc\\":
            text = "\\\\" + text[8:]
        elif text.startswith("\\\\?\\"):
            text = text[4:]
    return Path(text)


class StaleGenerationError(ValueError):
    """A graph proposal was derived from a superseded scan snapshot."""

    def __init__(self, expected_generation, actual_generation):
        self.expected_generation = expected_generation
        self.actual_generation = actual_generation
        super().__init__(
            f"index generation changed from {expected_generation} to {actual_generation}; "
            "run atlas build again"
        )


class GraphStore:
    def __init__(self, db_path):
        self.path = Path(db_path).resolve()
        with closing(database.connect(self.path, "ro")) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("unsupported Atlas index schema")
            row = db.execute("SELECT * FROM config").fetchone()
            if row is None:
                raise ValueError("Atlas index has no scope configuration")
        self.scope = Scope(row["root"], row["device"], row["inode"], json.loads(row["excludes"]))

    @classmethod
    def create(cls, db_path, root, excludes=None):
        path = Path(db_path).resolve()
        # Inspect the literal Windows path before resolving any junctions.
        # POSIX keeps canonical-root behavior (including macOS /var).
        root = Path(os.path.abspath(root)) if os.name == "nt" else Path(root).resolve(strict=True)
        rules = None if excludes is None else tuple(sorted(set((*DEFAULT_EXCLUDES, *excludes))))
        if rules is not None and any(not rule or rule == "." for rule in rules):
            raise ValueError("exclude rules must be nonempty and cannot exclude the root")
        try:
            identity = file_identity(inspect_root(root))
        except NotADirectoryError as error:
            raise ValueError("scan root must be a directory") from error
        # Resolve aliases only after authorizing the literal root; keep that
        # literal root for all subsequent handle-relative filesystem access.
        if _comparison_path(path).is_relative_to(_comparison_path(root.resolve(strict=True))):
            raise ValueError("store the index outside the scan root")

        def open_existing():
            store = cls(path)
            if root != store.scope.root or identity != store.scope.identity:
                raise ScopeError("index is already bound to another scan root")
            if rules is not None and rules != store.scope.excludes:
                raise ScopeError("index exclusions are fixed at creation")
            return store

        # Reusing a valid index does not require creating files in its directory.
        # This check is only a fast path; publication below still handles races.
        if path.exists():
            return open_existing()

        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".atlas-", suffix=".tmp", dir=path.parent)
        temporary = Path(name)
        try:
            os.close(fd)
            initial_rules = tuple(sorted(DEFAULT_EXCLUDES)) if rules is None else rules
            with closing(database.connect(temporary)) as db, db:
                db.executescript("BEGIN IMMEDIATE;" + database.SCHEMA)
                db.execute(
                    "INSERT INTO config(root,device,inode,excludes) VALUES (?,?,?,?)",
                    (str(root), *identity, json_text(initial_rules)),
                )
            # Publish only a committed, closed database, without replacing an
            # existing index. Both paths share a directory/filesystem. Do not
            # fall back to overwriting if the volume does not support hard links.
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass  # Another creator won; validate its scope and exclusions.
            return open_existing()
        finally:
            temporary.unlink(missing_ok=True)

    @contextmanager
    def _transaction(self, write=False):
        mode = "rw" if write else "ro"
        with closing(database.connect(self.path, mode)) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def scan(self):
        with self._transaction(write=True) as db:
            return scanner.scan(db, self.scope)

    def locate(self, relative_path):
        """Resolve an indexed, unchanged file path to an ID."""
        self.scope.parts(relative_path)
        with self._transaction() as db, self.scope.open_root() as root_fd:
            row = db.execute(
                """SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
                   WHERE l.path=? AND l.active=1""", (relative_path,),
            ).fetchone()
            return row["file_id"] if row and live_location(self.scope, root_fd, row) else None

    def search_files(self, query, limit=10, max_checks=200):
        """Rank indexed names/paths, then validate only candidate locations on disk.

        The old locate(relative_path) remains an exact path-to-ID operation.
        Each result groups identical contents, retaining the best matching path
        and up to three other matching, live paths. No file body is searched.
        """
        started = perf_counter()
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("limit must be an integer from 1 to 50")
        if type(max_checks) is not int or not 1 <= max_checks <= 5000:
            raise ValueError("max_checks must be an integer from 1 to 5000")
        # Validate input before opening the filesystem; this also handles empty DBs.
        rank_files((), query)
        hits, by_content = [], {}
        checked = stale = unavailable = omitted_aliases = 0
        has_more, truncated, stop_reason = False, False, "exhausted"

        def record_unavailable(error):
            nonlocal unavailable
            unavailable += 1

        with self._transaction() as db, self.scope.open_root() as root_fd:
            generation = db.execute("SELECT generation FROM config").fetchone()[0]
            rows = db.execute(
                """SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
                   WHERE l.active=1"""
            ).fetchall()
            # A fresh metadata snapshot avoids stale caches after another scanner
            # commits an update. No disk traversal occurs while ranking these rows.
            ranked = rank_files(rows, query)
            for position, match in enumerate(ranked):
                row = match["row"]
                previous = by_content.get(row["file_id"])
                if previous is not None and len(previous["aliases"]) >= 3:
                    omitted_aliases += 1
                    continue
                if checked >= max_checks:
                    # Remaining aliases of returned contents cannot add a new
                    # content result. Other unchecked IDs may still be stale.
                    unseen_contents = any(
                        item["row"]["file_id"] not in by_content
                        for item in ranked[position:]
                    )
                    has_more = None if unseen_contents else False
                    truncated, stop_reason = True, "check_budget"
                    break
                checked += 1
                unavailable_before = unavailable
                if not live_location(self.scope, root_fd, row, on_error=record_unavailable):
                    if unavailable == unavailable_before:
                        stale += 1
                    continue
                if previous is not None:
                    previous["aliases"].append(row["path"])
                elif len(hits) < limit:
                    hit = {"path": row["path"], "file_id": row["file_id"],
                           "score": match["score"], "why": match["why"],
                           "confidence": match["confidence"],
                           "match_kind": match["match_kind"], "aliases": []}
                    hits.append(hit)
                    by_content[row["file_id"]] = hit
                else:
                    has_more, truncated, stop_reason = True, True, "result_limit"
                    break
        reasons = [] if stop_reason == "exhausted" else [stop_reason]
        if unavailable:
            reasons.append("resource_unavailable")
            if stop_reason == "exhausted":
                stop_reason = "resource_unavailable"
            truncated = True
            if has_more is not True:
                has_more = None
        return {"hits": hits, "meta": {
            "ms": round((perf_counter() - started) * 1000, 3),
            "tokens": None, "token_count_method": "not_measured",
            "search_scope": "filename_and_path", "confidence_kind": "rule_strength",
            "index_generation": generation, "matched_locations": len(ranked),
            "checked_locations": checked, "stale_locations": stale,
            "unavailable_locations": unavailable, "stop_reasons": reasons,
            "exploration_incomplete": bool(unavailable) or stop_reason == "check_budget",
            "truncated": truncated, "has_more": has_more, "stop_reason": stop_reason,
            "aliases_truncated": omitted_aliases > 0 or truncated,
            "limit": limit, "max_checks": max_checks,
        }}

    def search_graph(self, query, *, limit=10, seed_limit=5, hops=2,
                     rel_types=None, max_edges=1000, max_checks=200):
        """Rank filename/path seeds together with their verified graph neighbors."""
        request = validate_request(query=query, limit=limit, seed_limit=seed_limit,
                                   hops=hops, rel_types=rel_types,
                                   max_edges=max_edges, max_checks=max_checks)
        return self._retrieve(request)

    def expand_files(self, seeds, *, limit=10, hops=2, rel_types=None,
                     max_edges=1000, max_checks=200):
        """Expand at most two hops from indexed file IDs with bounded checks."""
        request = validate_request(seeds=seeds, limit=limit, hops=hops,
                                   rel_types=rel_types, max_edges=max_edges,
                                   max_checks=max_checks)
        return self._retrieve(request)

    def _retrieve(self, request):
        started = perf_counter()
        with self._transaction() as db, self.scope.open_root() as root_fd:
            result = retrieve(db, self.scope, root_fd, **request)
        result["meta"]["ms"] = round((perf_counter() - started) * 1000, 3)
        return result

    def iter_files(self):
        """Yield active, scope-checked records for W3. One record per path."""
        with self._transaction() as db, self.scope.open_root() as root_fd:
            yield from self._iter_files(db, root_fd)

    def file_snapshot(self):
        """Materialize records and their scan generation in one read snapshot."""
        with self._transaction() as db:
            generation = db.execute("SELECT generation FROM config").fetchone()[0]
            with self.scope.open_root() as root_fd:
                files = list(self._iter_files(db, root_fd))
        return {"generation": generation, "files": files}

    def _iter_files(self, db, root_fd):
        for row in db.execute(
            """SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
               WHERE l.active=1 ORDER BY l.path"""
        ):
            if live_location(self.scope, root_fd, row):
                yield {"file_id": row["file_id"], **location_props(row)}

    def open_file(self, relative_path):
        """Return a binary stream for an indexed file. The caller closes it."""
        self.scope.parts(relative_path)
        with self._transaction() as db, self.scope.open_root() as root_fd:
            row = db.execute(
                """SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
                   WHERE l.path=? AND l.active=1""", (relative_path,),
            ).fetchone()
            if row is None:
                raise ScopeError("path has no active indexed file")
            try:
                return self.scope.open_indexed_file(
                    root_fd, relative_path, location_signature(row), row["digest"]
                )
            except OSError as error:
                raise ScopeError("indexed path is unavailable or has changed") from error

    def read_text(self, relative_path, *, max_bytes=4096, max_chars=2000,
                  expected_file_id=None):
        """Return a bounded UTF-8 preview of one active, unchanged indexed path."""
        started = perf_counter()
        validate_limits(max_bytes, max_chars)
        if expected_file_id is not None and (
            not isinstance(expected_file_id, str) or not valid_id("file", expected_file_id)
        ):
            raise ValueError("expected_file_id must be a valid file ID")
        self.scope.parts(relative_path)
        with self._transaction() as db, self.scope.open_root() as root_fd:
            generation = db.execute("SELECT generation FROM config").fetchone()[0]
            row = db.execute(
                """SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
                   WHERE l.path=? AND l.active=1""", (relative_path,),
            ).fetchone()
            if row is None:
                raise ScopeError("path has no active indexed file")
            if expected_file_id is not None and row["file_id"] != expected_file_id:
                raise ScopeError("indexed file ID differs from expected_file_id; locate again")
            try:
                preview = read_prefix(self.scope, root_fd, relative_path, location_signature(row),
                                      row["digest"], max_bytes, max_chars)
            except ScopeError:
                raise
            except OSError as error:
                raise ScopeError("indexed path is unavailable or has changed; scan again") from error
        reasons = preview.get("truncation_reasons", [])
        meta = {"ms": round((perf_counter() - started) * 1000, 3),
                "tokens": None, "token_count_method": "not_measured",
                "index_generation": generation, "content_scope": "file_prefix",
                "file_size_bytes": row["size"], "bytes_read": preview["bytes_read"],
                "characters_returned": len(preview.get("text", "")),
                "max_bytes": max_bytes, "max_chars": max_chars,
                "truncated": bool(reasons), "truncation_reasons": reasons}
        if "error" in preview:
            meta["status"] = preview["error"]["code"]
            return {"hits": [], "meta": meta, "error": preview["error"]}
        meta["status"] = "ok"
        return {"hits": [{"path": relative_path, "file_id": row["file_id"],
                          "score": 1.0, "why": ["indexed_path", "identity_verified"],
                          "confidence": 1.0, "text": preview["text"],
                          "encoding": preview["encoding"]}], "meta": meta}

    def apply_graph(self, *, nodes=(), edges=(), invalidate=(), replace_evidence_prefix=None,
                    expected_generation=None):
        """Atomically upsert graph data; producer replacements also defer cycles.

        With replace_evidence_prefix, return the number of uniquely written,
        retained edges and version-conflict candidates. Other-source edges keep
        priority. Ordinary manual writes retain their existing None return and
        are not automatically rewritten or corrected. When expected_generation
        is supplied, reject stale scan output before modifying any graph data.
        """
        if expected_generation is not None and (
            type(expected_generation) is not int or expected_generation < 0
        ):
            raise ValueError("expected_generation must be a nonnegative integer")
        result = None
        with self._transaction(write=True) as db:
            if expected_generation is not None:
                actual = db.execute("SELECT generation FROM config").fetchone()[0]
                if actual != expected_generation:
                    raise StaleGenerationError(expected_generation, actual)
            if replace_evidence_prefix is not None:
                if not isinstance(replace_evidence_prefix, str) or not replace_evidence_prefix.strip():
                    raise ValueError("replacement evidence prefix must be nonempty")
                db.execute(
                    """UPDATE edges SET active=0
                       WHERE active=1 AND substr(json_extract(evidence, '$[0].detail'), 1, ?) = ?""",
                    (len(replace_evidence_prefix), replace_evidence_prefix),
                )
            for node in nodes:
                self._write_node(db, node)
            for src, rel, dst in invalidate:
                if rel not in RELATIONS or rel == "CONTAINS":
                    raise ValueError("only semantic edges can be invalidated")
                db.execute("UPDATE edges SET active=0 WHERE src=? AND rel=? AND dst=?", (src, rel, dst))
            types, written = {}, {}
            for edge in edges:
                if self._write_edge(db, types, edge, replace_evidence_prefix):
                    written[(edge["src"], edge["rel"], edge["dst"])] = edge
            if replace_evidence_prefix is not None:
                candidates = self._defer_version_cycles(db, written)
                result = {"edges": len(written) - len(candidates), "candidates": candidates}
        return result

    @staticmethod
    def _defer_version_cycles(db, written):
        proposed = {key: edge for key, edge in written.items() if key[1] == "NEXT_VERSION"}
        if not proposed:
            return []
        # Use the same latest-scan endpoint/evidence visibility as graph_stats.
        # Historical relations with unavailable evidence must not suppress a
        # currently supported inference. This is not a fresh filesystem scan.
        active = {row[0] for row in db.execute(
            """SELECT id FROM directories WHERE active=1
               UNION SELECT file_id FROM locations WHERE active=1
               UNION SELECT id FROM nodes WHERE type NOT IN ('file','directory')"""
        )}
        pairs = []
        for edge in database.active_edges(db):
            if edge["rel"] != "NEXT_VERSION":
                continue
            evidence = json.loads(edge["evidence"])
            if all(ref in active for item in evidence for ref in item["refs"]):
                pairs.append((edge["src"], edge["dst"]))
        cyclic = cyclic_version_edges(pairs)
        candidates = []
        # Decide for the whole batch, rather than selecting an arbitrary order
        # of competing inferences. Only this transaction's successful writes
        # may be withdrawn; protected/manual relations are never changed here.
        for key, edge in sorted(proposed.items()):
            if (key[0], key[2]) in cyclic:
                db.execute("UPDATE edges SET active=0 WHERE src=? AND rel=? AND dst=?", key)
                candidates.append({"type": "version_conflict", "reason": "directed_cycle",
                                   "edge": edge})
        return candidates

    @staticmethod
    def _write_node(db, node):
        node_id, node_type, name = node["id"], node["type"], node["name"]
        props = node.get("props", {})
        if node_type in ("file", "directory") or not valid_id(node_type, node_id):
            raise ValueError(f"invalid semantic node ID or type: {node_id}")
        if not isinstance(name, str) or not name.strip() or not isinstance(props, dict):
            raise ValueError("node requires a name and object props")
        db.execute(
            """INSERT INTO nodes(id,type,name,props) VALUES (?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, props=excluded.props""",
            (node_id, node_type, name, json_text(props)),
        )

    @staticmethod
    def _write_edge(db, types, edge, evidence_prefix=None):
        src, rel, dst = edge["src"], edge["rel"], edge["dst"]
        confidence, evidence = edge["confidence"], edge["evidence"]
        if rel not in RELATIONS or rel == "CONTAINS" or src == dst:
            raise ValueError(f"invalid semantic relation: {rel}")
        source_types, target_types, kinds = RELATIONS[rel]

        def node_type(node_id):
            if node_id not in types:
                row = db.execute("SELECT type FROM nodes WHERE id=?", (node_id,)).fetchone()
                if row is None:
                    raise ValueError(f"unknown node ID: {node_id}")
                types[node_id] = row["type"]
            return types[node_id]

        if node_type(src) not in source_types or node_type(dst) not in target_types:
            raise ValueError(f"invalid endpoint types for {rel}")
        if type(confidence) not in (float, int) or not 0 <= confidence <= 1:
            raise ValueError("confidence must be a finite number from 0 to 1")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("semantic edges require nonempty evidence")
        for item in evidence:
            if (
                not isinstance(item, dict) or item.get("kind") not in kinds
                or set(item) - {"kind", "refs", "detail"}
                or not isinstance(item.get("refs"), list) or not item["refs"]
                or any(not isinstance(ref, str) for ref in item["refs"])
                or not isinstance(item.get("detail", ""), str)
            ):
                raise ValueError(f"invalid evidence for {rel}")
            for ref in item["refs"]:
                node_type(ref)
        if evidence_prefix is not None and not evidence[0].get("detail", "").startswith(evidence_prefix):
            raise ValueError("replacement edge is missing the producer evidence prefix")
        changed = db.execute(
            """INSERT INTO edges(src,rel,dst,confidence,evidence) VALUES (?,?,?,?,?)
               ON CONFLICT(src,rel,dst) DO UPDATE SET confidence=excluded.confidence,
                   evidence=excluded.evidence, active=1
               WHERE ? IS NULL OR substr(json_extract(edges.evidence, '$[0].detail'), 1, ?) = ?""",
            (src, rel, dst, float(confidence), json_text(evidence), evidence_prefix,
             len(evidence_prefix or ""), evidence_prefix),
        )
        return changed.rowcount == 1

    def query(self, seeds, rel_types=None, hops=1, *, current_only=False):
        """Return a scope-checked subgraph, optionally hiding unsupported entities."""
        if type(current_only) is not bool:
            raise ValueError("current_only must be a boolean")
        if isinstance(seeds, str) or isinstance(rel_types, str):
            raise ValueError("seeds and rel_types must be collections of strings")
        seeds = tuple(seeds)
        if any(not isinstance(seed, str) for seed in seeds):
            raise ValueError("seeds must contain strings")
        if rel_types is not None:
            rel_types = set(rel_types)
            if rel_types - RELATIONS.keys():
                raise ValueError("unknown relation filter")
        if type(hops) is not int or hops < 0:
            raise ValueError("hops must be a nonnegative integer")
        with self._transaction() as db, self.scope.open_root() as root_fd:
            return Query(db, self.scope, root_fd, current_only=current_only).traverse(seeds, rel_types, hops)

    def export(self, *, current_only=False):
        """Export visible data; current_only requires live members for semantic groups."""
        if type(current_only) is not bool:
            raise ValueError("current_only must be a boolean")
        with self._transaction() as db, self.scope.open_root() as root_fd:
            seeds = (row["id"] for row in db.execute("SELECT id FROM nodes ORDER BY id"))
            return Query(db, self.scope, root_fd, current_only=current_only).traverse(seeds, None, 1)

    def stats(self):
        with self._transaction() as db:
            # Count full SQLite pages, including pages holding inactive history.
            size = db.execute("PRAGMA page_count").fetchone()[0] * db.execute(
                "PRAGMA page_size"
            ).fetchone()[0]
            return {"index_bytes": size, **graph_stats(db)}
