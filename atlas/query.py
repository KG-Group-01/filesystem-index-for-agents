"""Scope-checked graph traversal over one database snapshot."""

from collections import defaultdict, deque
import json
import stat

from .scope import ScopeError, file_identity, file_signature


MEMBERSHIP_TARGETS = {"IN_WORK": "work", "IN_PROJECT": "project", "IN_CLASS": "file_class"}


def location_props(row):
    return {"path": row["path"], "size": row["size"], "mtime_ns": row["mtime_ns"]}


def location_signature(row):
    return tuple(row[k] for k in ("device", "inode", "size", "mtime_ns", "ctime_ns"))


def live_location(scope, root_fd, row, *, on_error=None):
    try:
        info = scope.lstat(root_fd, row["path"])
        if not stat.S_ISREG(info.st_mode):
            return False
        current, indexed = file_signature(info), location_signature(row)
        if current == indexed:
            return True
        if current[:-1] != indexed[:-1]:
            return False
        with scope.open_indexed_file(root_fd, row["path"], indexed, row["digest"]):
            return True
    except (FileNotFoundError, NotADirectoryError, ScopeError):
        return False
    except OSError as error:
        if on_error is not None:
            on_error(error)
        return False


class Query:
    def __init__(self, db, scope, root_fd, *, current_only=False):
        self.db = db
        self.scope = scope
        self.root_fd = root_fd
        self.current_only = current_only
        self.cache = {}
        self.current_members = None

    def _raw_node(self, node_id):
        if node_id not in self.cache:
            self.cache[node_id] = self._load_node(node_id)
        return self.cache[node_id]

    def node(self, node_id):
        node = self._raw_node(node_id)
        if self.current_only and node and node["type"] in MEMBERSHIP_TARGETS.values():
            if self.current_members is None:
                self.current_members = self._supported_members()
            if node_id not in self.current_members:
                return None
        return node

    def _supported_members(self):
        """Find the least set supported by live files and valid membership edges.

        A member edge may cite its own target, but every other semantic ref
        needs independent support. Raw visibility is cached separately so
        self references and mutually dependent historical nodes cannot recurse.
        Compute once in this read transaction, regardless of hops/rel filters.
        """
        requirements, waiting, ready = [], defaultdict(list), deque()
        for edge in self.db.execute(
            """SELECT src,rel,dst,evidence FROM edges
               WHERE active=1 AND rel IN ('IN_WORK','IN_PROJECT','IN_CLASS')"""
        ):
            target = self._raw_node(edge["dst"])
            if not target or target["type"] != MEMBERSHIP_TARGETS[edge["rel"]]:
                continue
            evidence = json.loads(edge["evidence"])
            refs = {edge["src"]} | {ref for item in evidence for ref in item["refs"]}
            nodes = {ref: self._raw_node(ref) for ref in refs}
            if any(node is None for node in nodes.values()):
                continue
            # File -> work -> project/class is the only membership direction.
            source_type = nodes[edge["src"]]["type"]
            if source_type != "file" and not (
                source_type == "work" and edge["rel"] != "IN_WORK"
            ):
                continue
            needed = {ref for ref, node in nodes.items()
                      if ref != edge["dst"] and node["type"] in MEMBERSHIP_TARGETS.values()}
            if not needed:
                ready.append(edge["dst"])
            else:
                index = len(requirements)
                requirements.append([edge["dst"], len(needed)])
                for ref in needed:
                    waiting[ref].append(index)
        supported = set()
        while ready:
            node_id = ready.popleft()
            if node_id in supported:
                continue
            supported.add(node_id)
            for index in waiting.get(node_id, ()):
                requirements[index][1] -= 1
                if requirements[index][1] == 0:
                    ready.append(requirements[index][0])
        return supported

    def _load_node(self, node_id):
        row = self.db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if row is None:
            return None
        name = row["name"]
        props = json.loads(row["props"])
        if row["type"] == "file":
            locations = [
                location_props(location)
                for location in self.db.execute(
                    """SELECT l.*,f.digest FROM locations l JOIN files f ON f.id=l.file_id
                       WHERE l.file_id=? AND l.active=1 ORDER BY l.path""", (node_id,),
                )
                if live_location(self.scope, self.root_fd, location)
            ]
            if not locations:
                return None
            props = {"locations": locations}
            name = locations[0]["path"].rsplit("/", 1)[-1]
        elif row["type"] == "directory":
            directory = self.db.execute(
                "SELECT * FROM directories WHERE id=? AND active=1", (node_id,)
            ).fetchone()
            if directory is None:
                return None
            path = directory["path"]
            try:
                info = self.scope.lstat(self.root_fd, path)
            except OSError:
                return None
            if not stat.S_ISDIR(info.st_mode) or file_identity(info) != (
                directory["device"], directory["inode"]
            ):
                return None
            props = {"path": path}
            name = path.rsplit("/", 1)[-1]
        return {"id": node_id, "type": row["type"], "name": name, "props": props}

    def _containment(self, node):
        node_id = node["id"]
        directory = node["type"] == "directory"
        if directory:
            row = self.db.execute(
                "SELECT parent_id FROM directories WHERE id=?", (node_id,)
            ).fetchone()
            if row["parent_id"] is not None:
                yield row["parent_id"], "CONTAINS", node_id, 1.0, None
            for table, column, parent_column in (
                ("directories", "id", "parent_id"), ("locations", "file_id", "dir_id")
            ):
                rows = self.db.execute(
                    f"SELECT DISTINCT {column} FROM {table} WHERE {parent_column}=? AND active=1",
                    (node_id,),
                )
                for child in rows:
                    yield node_id, "CONTAINS", child[0], 1.0, None
        if node["type"] == "file":
            rows = self.db.execute(
                "SELECT DISTINCT dir_id FROM locations WHERE file_id=? AND active=1", (node_id,)
            )
            for parent in rows:
                yield parent[0], "CONTAINS", node_id, 1.0, None

    def _neighbors(self, node, rel_types):
        if rel_types is None or "CONTAINS" in rel_types:
            yield from self._containment(node)
        semantic = None if rel_types is None else rel_types - {"CONTAINS"}
        if semantic == set():
            return
        filters = "" if semantic is None else f" AND rel IN ({','.join('?' for _ in semantic)})"
        bindings = () if semantic is None else tuple(semantic)
        for column in ("src", "dst"):
            yield from self.db.execute(
                f"""SELECT src,rel,dst,confidence,evidence FROM edges
                    WHERE {column}=? AND active=1{filters}""",
                (node["id"], *bindings),
            )

    def _evidence(self, source, target, raw):
        if raw is not None:
            evidence = json.loads(raw)
            if all(self.node(ref) for item in evidence for ref in item["refs"]):
                return evidence
            return None

        if target["type"] == "directory":
            paths = [target["props"]["path"]]
        else:
            paths = [
                loc["path"] for loc in target["props"]["locations"]
                if (loc["path"].rpartition("/")[0] or ".") == source["props"]["path"]
            ]
        if paths:
            return [{"kind": "filesystem", "refs": [source["id"], target["id"]], "paths": paths}]
        return None

    def traverse(self, seeds, rel_types, hops):
        nodes = {seed: self.node(seed) for seed in seeds if self.node(seed)}
        pending = deque((seed, 0) for seed in nodes)
        edges = {}
        while pending:
            node_id, depth = pending.popleft()
            if depth == hops:
                continue
            for src, rel, dst, confidence, raw in self._neighbors(nodes[node_id], rel_types):
                key = (src, rel, dst)
                if key in edges:
                    continue
                source, target = self.node(src), self.node(dst)
                if not source or not target:
                    continue
                evidence = self._evidence(source, target, raw)
                if evidence is None:
                    continue
                edges[key] = {
                    "src": src, "rel": rel, "dst": dst,
                    "confidence": confidence, "evidence": evidence,
                }
                neighbor = dst if src == node_id else src
                if neighbor not in nodes:
                    nodes[neighbor] = self.node(neighbor)
                    pending.append((neighbor, depth + 1))
        return {
            "nodes": [nodes[key] for key in sorted(nodes)],
            "edges": [edges[key] for key in sorted(edges)],
        }
