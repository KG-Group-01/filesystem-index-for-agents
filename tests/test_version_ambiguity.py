"""Version ambiguity in pure graph inference and SQLite rebuild output."""

from contextlib import closing
import json
import unittest

# The indexed fixture scopes its Windows import shims to module loading. Its
# GraphStore, relations module and SQLite schema all come from the same checkout.
if __package__:
    from . import test_version_rebuild as indexed
else:
    import test_version_rebuild as indexed


def record(number, path):
    return {"file_id": f"f:{number:016x}", "path": path}


def version_candidates(graph):
    # The production CLI serializes ranks to JSON arrays.
    return json.loads(json.dumps([c for c in graph["candidates"] if c["type"] == "version_order"]))


def edges_of(graph, relation):
    return {(e["src"], e["dst"]) for e in graph["edges"] if e["rel"] == relation}


class VersionAmbiguityTests(unittest.TestCase):
    def test_same_content_at_two_ranks_reports_both_without_a_work(self):
        files = [record(1, "drafts/report_v1.md"), record(1, "drafts/report_v2.md")]
        file_id = files[0]["file_id"]
        graph = indexed.relations.build_graph(files, {"drafts": "Editorial project"})
        candidates = version_candidates(graph)
        self.assertEqual([c["rank"] for c in candidates], [[1], [2]])
        for rank, (row, candidate) in enumerate(zip(files, candidates), 1):
            self.assertIsNone(candidate["work_id"])
            self.assertEqual(candidate["family"], {"scope": "drafts", "name": "report", "extension": "md"})
            self.assertEqual(candidate["file_ids"], [file_id])
            self.assertEqual(candidate["reasons"], ["content_at_multiple_ranks"])
            self.assertEqual(candidate["observations"], [{"rank": [rank], **row}])
        self.assertFalse([n for n in graph["nodes"] if n["type"] == "work"])
        self.assertFalse(edges_of(graph, "IN_WORK"))
        self.assertFalse(edges_of(graph, "NEXT_VERSION"))
        project, = [n for n in graph["nodes"] if n["type"] == "project"]
        self.assertEqual(project["name"], "Editorial project")
        self.assertEqual(edges_of(graph, "IN_PROJECT"), {(file_id, project["id"])})
        self.assertEqual({src for src, dst in edges_of(graph, "IN_CLASS")}, {file_id})

    def test_equivalent_rank_labels_on_one_content_are_unambiguous(self):
        files = [record(1, "notes_v1.md"), record(1, "notes_v1.0.md")]
        graph = indexed.relations.build_graph(files)
        self.assertEqual(version_candidates(graph), [])
        self.assertFalse(edges_of(graph, "IN_WORK"))
        self.assertFalse(edges_of(graph, "NEXT_VERSION"))

    def test_each_rank_keeps_its_observations_in_stable_order(self):
        # First two files at rank 2 share bytes but have different real paths.
        files = [record(1, "team/z/report_v2.md"), record(1, "team/a/report_v2.0.md"),
                 record(2, "team/b/report_v2.md"), record(1, "team/z/report_v10.md")]
        roots = {"team": "Team"}
        graph = indexed.relations.build_graph(files, roots)
        work, = [n for n in graph["nodes"] if n["type"] == "work"]
        candidates = version_candidates(graph)
        self.assertEqual([c["rank"] for c in candidates], [[2], [10]])
        for c in candidates:
            self.assertEqual(c["work_id"], work["id"])
            self.assertEqual(c["family"], {"scope": "team", "name": "report", "extension": "md"})
        first, last = candidates
        self.assertEqual(first["file_ids"], [files[0]["file_id"], files[2]["file_id"]])
        self.assertCountEqual(first["reasons"], ["multiple_contents_at_rank", "content_at_multiple_ranks"])
        self.assertEqual(first["observations"], [{"rank": [2], **files[i]} for i in (1, 0, 2)])
        self.assertEqual(last["file_ids"], [files[3]["file_id"]])
        self.assertEqual(last["reasons"], ["content_at_multiple_ranks"])
        self.assertEqual(last["observations"], [{"rank": [10], **files[3]}])
        self.assertFalse(edges_of(graph, "NEXT_VERSION"))
        for reordered in (list(reversed(files)), files + files):
            self.assertEqual(version_candidates(indexed.relations.build_graph(reordered, roots)), candidates)

    def test_single_content_in_multiple_families_does_not_gain_membership(self):
        files = [record(1, f"course/{family}_v{rank}.md")
                 for family in ("lecture", "reading") for rank in (1, 2)]
        graph = indexed.relations.build_graph(files)
        candidates = version_candidates(graph)
        self.assertCountEqual([(c["family"]["name"], c["rank"]) for c in candidates],
                              [(family, [rank]) for family in ("lecture", "reading") for rank in (1, 2)])
        self.assertTrue(all(c["work_id"] is None for c in candidates))
        self.assertFalse([n for n in graph["nodes"] if n["type"] == "work"])
        self.assertFalse(edges_of(graph, "IN_WORK"))
        self.assertFalse(edges_of(graph, "NEXT_VERSION"))

    def test_shared_content_remains_excluded_from_competing_real_families(self):
        files = [record(1, "a_v1.md"), record(2, "a_v2.md"), record(3, "a_v3.md"),
                 record(1, "b_v1.md"), record(4, "b_v2.md"), record(5, "b_v3.md")]
        graph = indexed.relations.build_graph(files)
        proposals = [c for c in graph["candidates"] if c["type"] == "work"]
        self.assertEqual([c["file_id"] for c in proposals], [files[0]["file_id"]])
        members = {src for src, dst in edges_of(graph, "IN_WORK")}
        self.assertEqual(members, {files[i]["file_id"] for i in (1, 2, 4, 5)})
        self.assertEqual(edges_of(graph, "NEXT_VERSION"), {
            (files[1]["file_id"], files[2]["file_id"]), (files[4]["file_id"], files[5]["file_id"]),
        })

    def test_ambiguous_middle_rank_does_not_create_a_shortcut(self):
        files = [record(1, "course/report_v1.md"), record(2, "course/report_v2.md"),
                 record(3, "course/report_v2.0.md"), record(4, "course/report_v3.md"),
                 record(5, "course/report_v4.md")]
        graph = indexed.relations.build_graph(files)
        candidate, = version_candidates(graph)
        self.assertEqual(candidate["rank"], [2])
        self.assertEqual(candidate["reasons"], ["multiple_contents_at_rank"])
        work, = [n for n in graph["nodes"] if n["type"] == "work"]
        self.assertEqual(candidate["work_id"], work["id"])
        self.assertEqual(edges_of(graph, "NEXT_VERSION"), {(files[3]["file_id"], files[4]["file_id"])})

    def test_numeric_order_and_normal_chain_evidence_are_preserved(self):
        files = [record(3, "report_v10.md"), record(1, "report_v1.md"), record(2, "report_v2.md")]
        graph = indexed.relations.build_graph(files)
        self.assertEqual(version_candidates(graph), [])
        self.assertEqual(edges_of(graph, "NEXT_VERSION"), {
            (files[1]["file_id"], files[2]["file_id"]), (files[2]["file_id"], files[0]["file_id"]),
        })
        self.assertTrue(all(e["evidence"] for e in graph["edges"]))


class RebuildAmbiguityTests(unittest.TestCase):
    def test_rebuild_returns_the_same_candidates_and_no_self_edge(self):
        # Reuse indexed metadata and simulated lstat, without inheriting tests or
        # pretending to exercise the scanner.
        indexed.VersionRebuildTests.setUp(self)
        old, new = self.files[:2]
        indexed.relations.rebuild(self.store)
        self.assertTrue(self.store.query([old], ["NEXT_VERSION"], 1)["edges"])
        with closing(indexed.database.connect(self.store.path)) as db, db:
            db.execute("UPDATE locations SET file_id=? WHERE file_id=?", (old, new))
            db.execute("UPDATE config SET generation=generation+1")
        first = indexed.relations.rebuild(self.store)
        candidates = version_candidates(first)
        self.assertEqual([c["rank"] for c in candidates], [[1], [2]])
        self.assertTrue(all(c["file_ids"] == [old] and c["work_id"] is None for c in candidates))
        self.assertEqual(self.store.query([old], ["NEXT_VERSION", "IN_WORK"], 2)["edges"], [])
        self.assertEqual(indexed.relations.rebuild(self.store), first)
        self.assertFalse(edges_of(self.store.export(), "NEXT_VERSION"))
