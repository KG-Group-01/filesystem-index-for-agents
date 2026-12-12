"""Root project inference and CLI validation over real SQLite transactions."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from hashlib import sha1
from io import StringIO
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

if __package__:
    from . import test_version_rebuild as indexed_fixture
else:
    import test_version_rebuild as indexed_fixture

with ExitStack() as import_scope:
    if os.name == "nt":
        import_scope.enter_context(patch.dict(sys.modules))
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
            if not hasattr(os, flag):
                import_scope.enter_context(patch.object(os, flag, 0, create=True))
    from atlas import cli, relations, store
    from atlas.contract import project_id
    from atlas.scope import Scope


def record(path, content=None):
    digest = sha1((path if content is None else content).encode("utf-8")).hexdigest()
    return {"file_id": "f:" + digest[:16], "path": path}


class ProjectRootInferenceTests(unittest.TestCase):
    def projects(self, graph):
        return [node for node in graph["nodes"] if node["type"] == "project"]

    def test_root_config_assigns_direct_and_nested_files_with_manual_evidence(self):
        files = [record("readme.md"), record("课程/drafts/notes.md")]
        graph = relations.build_graph(files, {".": "课程项目"})
        project, = self.projects(graph)
        expected_uuid = uuid5(NAMESPACE_URL, "atlas-project:.")
        self.assertEqual(project, {"id": project_id(expected_uuid), "type": "project",
                                   "name": "课程项目", "props": {"root": ".", "uuid": str(expected_uuid)}})
        edges = [edge for edge in graph["edges"] if edge["rel"] == "IN_PROJECT"]
        self.assertEqual({edge["src"] for edge in edges}, {row["file_id"] for row in files})
        for edge in edges:
            self.assertEqual(edge["dst"], project["id"])
            self.assertEqual(edge["confidence"], 1.0)
            evidence, = edge["evidence"]
            self.assertEqual(evidence["kind"], "manual")
            self.assertEqual(evidence["refs"], [edge["src"], project["id"]])
            self.assertEqual(json.loads(evidence["detail"][len(relations.EVIDENCE_PREFIX):]),
                             {"configured_root": "."})
        self.assertEqual(graph, relations.build_graph(reversed(files), {".": "课程项目"}))
        self.assertFalse(any(c["type"] == "project" for c in graph["candidates"]))

    def test_manual_root_overrides_marker_name_but_keeps_its_id(self):
        files = [record("pyproject.toml"), record("src/main.py")]
        automatic = relations.build_graph(files)
        manual = relations.build_graph(files, {".": "Confirmed"})
        before, = self.projects(automatic)
        after, = self.projects(manual)
        self.assertEqual((before["id"], before["props"]), (after["id"], after["props"]))
        self.assertEqual(after["name"], "Confirmed")
        self.assertTrue(all(e["evidence"][0]["kind"] == "manual" for e in manual["edges"]
                            if e["rel"] == "IN_PROJECT"))

    def test_nearest_nested_marker_or_config_wins_without_prefix_leakage(self):
        paths = ["root.md", "library/a.py", "library/nested/package.json",
                 "library/nested/b.js", "libraryish/c.py"]
        files = [record(path) for path in paths]
        graph = relations.build_graph(files, {".": "Root", "library": "Library"})
        by_id = {n["id"]: n["props"]["root"] for n in self.projects(graph)}
        roots = {e["src"]: by_id[e["dst"]] for e in graph["edges"] if e["rel"] == "IN_PROJECT"}
        self.assertEqual([roots[row["file_id"]] for row in files],
                         [".", "library", "library/nested", "library/nested", "."])

    def test_same_content_in_root_and_nested_project_stays_ambiguous(self):
        files = [record("a.md", "same"), record("nested/a.md", "same")]
        graph = relations.build_graph(files, {".": "Root", "nested": "Nested"})
        self.assertFalse(any(e["rel"] == "IN_PROJECT" for e in graph["edges"]))
        candidate, = [c for c in graph["candidates"] if c["type"] == "project"]
        self.assertEqual(candidate, {"type": "project", "file_id": files[0]["file_id"],
                                     "roots": [".", "nested"]})

    def test_confirmed_root_scopes_cross_directory_versions(self):
        files = [record("old/report_v1.md"), record("new/report_v2.md")]
        self.assertFalse(any(e["rel"] == "NEXT_VERSION" for e in relations.build_graph(files)["edges"]))
        graph = relations.build_graph(files, {".": "Root"})
        edge, = [e for e in graph["edges"] if e["rel"] == "NEXT_VERSION"]
        self.assertEqual((edge["src"], edge["dst"]), tuple(row["file_id"] for row in files))
        work, = [n for n in graph["nodes"] if n["type"] == "work"]
        self.assertEqual(work["props"]["scope"], ".")

    def test_invalid_project_roots_remain_rejected(self):
        for path in ("", "./", "../", "a/../b", "/outside", "C:/outside", "C:outside",
                     "\\\\server\\share", "..\\outside"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                relations.build_graph([record("a.md")], {path: "Root"})
        with self.assertRaises(ValueError):
            relations.build_graph([record("a.md")], {".": " "})

    def test_root_exception_does_not_allow_directory_or_escape_as_file(self):
        for path in (".", "", "./", "../a.md", "/a.md", "C:/a.md", "\\\\server\\a.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                relations.build_graph([record(path)], {".": "Root"})


class ProjectRootStoreTests(unittest.TestCase):
    def setUp(self):
        with patch.object(indexed_fixture, "GraphStore", store.GraphStore):
            indexed_fixture.VersionRebuildTests.setUp(self)
        # Keep synthetic lstat for this already-indexed fixture, but use the
        # actual CLI authorization validator, including excluded paths.
        self.store.scope.parts = Scope(".", 1, 1, [".git"]).parts

    def test_root_rebuild_persists_queryable_members_and_is_repeatable(self):
        first = relations.rebuild(self.store, {".": "Root"})
        graph = self.store.export()
        project, = [n for n in graph["nodes"] if n["type"] == "project"]
        edges = self.store.query(self.files, ["IN_PROJECT"], 1)["edges"]
        self.assertEqual(len(edges), len(self.files))
        self.assertTrue(all(e["dst"] == project["id"] for e in edges))
        self.assertEqual(first, relations.rebuild(self.store, {".": "Root"}))
        self.assertEqual(graph, self.store.export())

    def call_cli(self, roots):
        config = Path(self.store.path).parent / "projects.json"
        config.write_text(json.dumps(roots, ensure_ascii=False), encoding="utf-8")
        out, err = StringIO(), StringIO()
        with patch.object(cli, "GraphStore", return_value=self.store), redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["build", "--db", str(self.store.path), "--project-roots", str(config)])
        return code, out.getvalue(), err.getvalue()

    def test_cli_root_config_builds_into_actual_database(self):
        code, out, err = self.call_cli({".": "课程项目"})
        self.assertEqual((code, err), (0, ""))
        self.assertGreater(json.loads(out)["edges"], 0)
        projects = [n for n in self.store.export()["nodes"] if n["type"] == "project"]
        self.assertEqual([(n["name"], n["props"]["root"]) for n in projects], [("课程项目", ".")])

    def test_cli_invalid_or_excluded_roots_do_not_change_graph(self):
        relations.rebuild(self.store, {"drafts": "Existing"})
        before = self.store.export()
        for path in ("", "./", "../", "/outside", "C:/outside", ".git", ".git/private"):
            with self.subTest(path=path):
                code, out, err = self.call_cli({path: "Invalid"})
                self.assertEqual((code, out), (1, ""))
                self.assertIn("atlas:", err)
                self.assertEqual(self.store.export(), before)


if __name__ == "__main__":
    unittest.main()
