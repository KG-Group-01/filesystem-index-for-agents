"""Public retrieval behavior on a scanned temporary corpus and a real SQLite graph."""

from contextlib import closing, redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO, StringIO, TextIOWrapper
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atlas.cli import main
from atlas.contract import directory_id
from atlas.store import GraphStore


GROUPS = {
    "IN_WORK": ("w:000000000001", "work", 0.9),
    "IN_PROJECT": ("p:00000002", "project", 0.7),
    "IN_CLASS": ("c:0003", "file_class", 0.3),
}


def edge(src, rel, dst, *witnesses, confidence=1.0, detail="已核对"):
    return {"src": src, "rel": rel, "dst": dst, "confidence": confidence,
            "evidence": [{"kind": "manual", "refs": [src, dst, *witnesses], "detail": detail}]}


def paths(result):
    return [hit["path"] for hit in result["hits"]]


class GraphRetrievalTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "语料"
        self.root.mkdir()
        self.db = base / "atlas.sqlite"
        self.store = GraphStore.create(self.db, self.root)

    def index(self, names, *, aliases=None):
        for name in names:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((aliases or {}).get(name, name), encoding="utf-8")
        self.store.scan()
        return [self.store.locate(name) for name in names]

    def attach(self, *edges, groups=()):
        nodes = [{"id": GROUPS[rel][0], "type": GROUPS[rel][1], "name": rel} for rel in groups]
        self.store.apply_graph(nodes=nodes, edges=edges)

    def assert_via(self, hit, seed, traversed):
        via = hit["via"]
        self.assertEqual((via["seed_file_id"], via["hops"]), (seed, len(traversed)))
        self.assertEqual(len(via["steps"]), len(traversed))
        for step, (relationship, direction) in zip(via["steps"], traversed):
            self.assertEqual(step["direction"], direction)
            for name in ("src", "rel", "dst", "confidence"):
                self.assertEqual(step[name], relationship[name])
            self.assertEqual(len(step["evidence"]), len(relationship["evidence"]))
            for shown, actual in zip(step["evidence"], relationship["evidence"]):
                self.assertEqual({name: shown[name] for name in actual}, actual)

    def test_two_hop_memberships_find_different_names_with_scored_evidence(self):
        names = ["资料/起点.txt", "作品.md", "项目.csv", "类别.py"]
        seed, *members = self.index(names)
        memberships = {}
        for (rel, (group, _, _)), member in zip(GROUPS.items(), members):
            memberships[rel] = (edge(seed, rel, group), edge(member, rel, group))
        self.attach(*(e for pair in memberships.values() for e in pair), groups=GROUPS)

        result = self.store.search_graph(names[0])
        self.assertEqual(paths(result), names)
        first, *others = result["hits"]
        self.assert_via(first, seed, [])
        self.assertEqual(first["score"], 100)
        for hit, (rel, (to_group, from_member)) in zip(others, memberships.items()):
            self.assert_via(hit, seed, [(to_group, "forward"), (from_member, "reverse")])
            self.assertAlmostEqual(hit["score"], 49 * (0.8 * GROUPS[rel][2]) ** 2, places=4)
            self.assertTrue(hit["why"])
            self.assertEqual(hit["match_kind"], "graph")
            self.assertTrue({"lexical_score", "graph_strength", "graph_boost"} <= hit["score_components"].keys())
            self.assertTrue(0 <= hit["confidence"] <= 1)
        meta = result["meta"]
        self.assertEqual(meta["seed_ids"], [seed])
        self.assertEqual(meta["index_generation"], 1)
        self.assertEqual(meta["ranking_scope"], "validated_candidates")
        self.assertGreaterEqual(meta["ms"], 0)
        self.assertIsNone(meta["tokens"])
        self.assertEqual(meta["token_count_method"], "not_measured")
        self.assertIs(meta["has_more"], False)
        self.assertFalse(meta["truncated"])
        for options in ({"hops": 0}, {"hops": 1}, {"rel_types": []}):
            with self.subTest(options=options):
                self.assertEqual(paths(self.store.expand_files([seed], **options)), [names[0]])
        filtered = self.store.expand_files([seed], rel_types=["IN_PROJECT"])
        self.assertEqual(paths(filtered), [names[0], names[2]])

    def test_both_directions_keep_original_version_edge_and_strongest_path(self):
        a, b, c = self.index(["old.txt", "middle.md", "latest.txt"])
        weak = edge(a, "NEXT_VERSION", c, confidence=0.3)
        first = edge(a, "NEXT_VERSION", b, confidence=1.0)
        second = edge(b, "NEXT_VERSION", c, confidence=0.9)
        self.attach(weak, first, second)
        for start, end, steps in (
            (a, c, [(first, "forward"), (second, "forward")]),
            (c, a, [(second, "reverse"), (first, "reverse")]),
        ):
            with self.subTest(start=start):
                result = self.store.expand_files(iter([start, start]), rel_types=["NEXT_VERSION"])
                self.assertEqual(result["meta"]["seed_ids"], [start])
                winner, = [hit for hit in result["hits"] if hit["file_id"] == end]
                self.assert_via(winner, start, steps)
                self.assertAlmostEqual(winner["score"], 49 * 0.8 ** 2 * 0.9, places=4)

    def test_lexical_hits_outrank_graph_hits_and_weak_lexical_hit_can_be_boosted(self):
        names = ["a/needle.txt", "needle-boosted.md", "needle-other.md", "unrelated.txt"]
        seed, boosted, _, unrelated = self.index(names)
        self.attach(edge(seed, "NEXT_VERSION", boosted, confidence=0.5),
                    edge(seed, "NEXT_VERSION", unrelated))
        lexical = self.store.search_files("needle")
        old_graph = self.store.query([seed], ["NEXT_VERSION"], 1)
        result = self.store.search_graph("needle", seed_limit=1)
        self.assertEqual(paths(result), [names[0], names[1], names[3]])
        self.assertEqual(result["meta"]["seed_ids"], [seed])
        for hit, score in zip(result["hits"], [80, 70 + 5 * 0.9 * 0.8 * 0.5, 49 * 0.9 * 0.8]):
            self.assertAlmostEqual(hit["score"], score, places=4)
        combined = result["hits"][1]["score_components"]
        self.assertEqual(combined["lexical_score"], 70)
        self.assertAlmostEqual(combined["graph_boost"], 1.8, places=4)
        self.assertEqual(result["hits"], self.store.search_graph("needle", seed_limit=1)["hits"])
        self.assertEqual(self.store.search_files("needle")["hits"], lexical["hits"])
        self.assertEqual(self.store.query([seed], ["NEXT_VERSION"], 1), old_graph)
        self.assertNotIn("unrelated.txt", paths(lexical))
        self.assertNotIn("hits", old_graph)

    def test_content_dedup_preserves_explicit_alias_and_uses_live_alternative(self):
        alias = "备份/Ａ.md"
        names = ["备份/A.md", alias, "另一个版本.md"]
        first, same, final = self.index(names, aliases={names[0]: "same", alias: "same"})
        self.assertEqual(first, same)
        self.attach(edge(first, "NEXT_VERSION", final))
        self.assertEqual(paths(self.store.search_graph(alias)), [alias, names[2]])
        (self.root / names[0]).unlink()
        self.assertEqual(paths(self.store.expand_files([first, same])), [alias, names[2]])

    def test_disappeared_matching_alias_cannot_seed_or_boost_another_live_path(self):
        seed_path, stale, live = "资料/needle.txt", "needle-older.md", "同内容/仍在.md"
        seed, stale_id, live_id = self.index([seed_path, stale, live], aliases={stale: "same", live: "same"})
        self.assertEqual(stale_id, live_id)
        self.attach(edge(seed, "NEXT_VERSION", live_id))
        (self.root / stale).unlink()
        self.assertEqual(self.store.search_graph(stale)["hits"], [])

        result = self.store.search_graph("needle", seed_limit=1)
        self.assertEqual(paths(result), [seed_path, live])
        candidate = result["hits"][1]
        self.assertEqual(candidate["match_kind"], "graph")
        self.assertFalse(candidate["score_components"]["lexical_score"])
        self.assertAlmostEqual(candidate["score"], 49 * 0.9 * 0.8, places=4)
        self.assertNotIn(stale, candidate["why"])

    def test_inactive_edges_changed_files_and_disappeared_evidence_are_filtered(self):
        names = ["seed.md", "inactive.md", "changed.md", "with-file.md", "with-dir.md", "witness.txt"]
        (self.root / "证据目录").mkdir()
        seed, inactive, changed, file_ref, dir_ref, witness = self.index(names)
        # A missing witness beyond the display preview invalidates the whole
        # edge, both for long reference lists and for long lists of evidence.
        directory_edge = edge(seed, "NEXT_VERSION", dir_ref)
        directory_edge["evidence"] *= 4
        directory_edge["evidence"].append({"kind": "manual", "refs": [directory_id("证据目录")]})
        self.attach(edge(seed, "NEXT_VERSION", inactive), edge(seed, "NEXT_VERSION", changed),
                    edge(seed, "NEXT_VERSION", file_ref, *([seed] * 6), witness), directory_edge)
        self.assertEqual(set(paths(self.store.expand_files([seed]))), set(names[:-1]))
        self.store.apply_graph(invalidate=[(seed, "NEXT_VERSION", inactive)])
        (self.root / "changed.md").write_bytes(b"changed in length")
        (self.root / "witness.txt").unlink()
        (self.root / "证据目录").rmdir()
        self.assertEqual(paths(self.store.expand_files([seed])), [names[0]])

    def test_semantic_witness_cycle_needs_independent_live_anchor(self):
        seed, grouped, anchor = self.index(["seed", "peer", "anchor"])
        project, class_id = GROUPS["IN_PROJECT"][0], GROUPS["IN_CLASS"][0]
        # A and B only prove each other's memberships. The visible version link
        # cites both groups; its file endpoints alone cannot support those refs.
        a = edge(seed, "IN_PROJECT", project, class_id)
        b = edge(grouped, "IN_CLASS", class_id, project)
        version = edge(seed, "NEXT_VERSION", grouped, project, class_id)
        self.attach(a, b, version, groups=["IN_PROJECT", "IN_CLASS"])
        def expand(**options):
            return self.store.expand_files([seed], rel_types=["NEXT_VERSION"], **options)

        self.assertEqual(paths(expand()), ["seed"])
        anchor_edge = edge(anchor, "IN_CLASS", class_id)
        self.attach(anchor_edge)
        self.assertEqual(paths(expand()), ["seed", "peer"])
        small = expand(max_edges=1)
        self.assertEqual(paths(small), ["seed"])
        self.assertLessEqual(small["meta"]["examined_edges"], 1)
        self.assertTrue(small["meta"]["truncated"])
        self.assertIsNone(small["meta"]["has_more"])
        self.store.apply_graph(invalidate=[(anchor, "IN_CLASS", class_id)])
        self.assertEqual(paths(expand()), ["seed"])

    def test_fanout_budgets_and_three_states_of_has_more(self):
        seed, *neighbors = self.index(["seed"] + [f"file-{n}" for n in range(30)])
        self.attach(*(edge(seed, "NEXT_VERSION", n) for n in neighbors))
        enough = self.store.expand_files([seed], limit=50)
        self.assertEqual(len(enough["hits"]), 31)
        self.assertIs(enough["meta"]["has_more"], False)
        small_page = self.store.expand_files([seed], limit=1)
        self.assertEqual(paths(small_page), ["seed"])
        self.assertTrue(small_page["meta"]["truncated"])
        self.assertIs(small_page["meta"]["has_more"], True)
        for options, counter in (({"max_edges": 2}, "examined_edges"), ({"max_checks": 2}, "checked_locations")):
            with self.subTest(options=options), patch.object(self.store.scope, "lstat", wraps=self.store.scope.lstat) as observed:
                limited = self.store.expand_files([seed], limit=50, **options)
                self.assertLess(len(limited["hits"]), 31)
                self.assertLessEqual(limited["meta"][counter], 2)
                if "max_checks" in options:
                    self.assertLessEqual(observed.call_count, options["max_checks"])
                self.assertTrue(limited["meta"]["truncated"])
                self.assertIsNone(limited["meta"]["has_more"])
                self.assertTrue(limited["meta"]["stop_reasons"])

    def test_evidence_must_fit_per_edge_and_total_byte_budgets(self):
        seed, too_large, *peers = self.index(["seed", "oversized"] + [f"peer-{n}" for n in range(24)])
        self.attach(edge(seed, "NEXT_VERSION", too_large, detail="大" * 6000))
        oversized = self.store.expand_files([seed])
        self.assertEqual(paths(oversized), ["seed"])
        self.assertTrue(oversized["meta"]["truncated"])
        self.assertIsNone(oversized["meta"]["has_more"])
        self.store.apply_graph(invalidate=[(seed, "NEXT_VERSION", too_large)])
        self.attach(*(edge(seed, "NEXT_VERSION", peer, detail="x" * 14000) for peer in peers))
        capped = self.store.expand_files([seed], hops=1, limit=50)
        self.assertGreater(len(capped["hits"]), 1)
        self.assertLess(len(capped["hits"]), 25)
        self.assertIsNone(capped["meta"]["has_more"])
        self.assertTrue(capped["meta"]["truncated"])
        self.assertTrue(capped["meta"]["stop_reasons"])
        self.assertLessEqual(capped["meta"]["evidence_bytes"], 256 * 1024)
        # Every returned peer must have paid for the complete stored detail,
        # regardless of how much of its evidence is displayed to the user.
        self.assertGreaterEqual(capped["meta"]["evidence_bytes"], 14000 * (len(capped["hits"]) - 1))

    def test_ctime_only_requires_rescan_without_hashing_file(self):
        seed, changed = self.index(["seed", "changed"])
        self.attach(edge(seed, "NEXT_VERSION", changed))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE locations SET ctime_ns=ctime_ns-1000 WHERE file_id=?", (changed,))
        with patch.object(hashlib, "file_digest", side_effect=AssertionError("unexpected file hash")):
            for result in (self.store.expand_files([seed]), self.store.search_graph("changed")):
                self.assertNotIn("changed", paths(result))
                self.assertTrue(result["meta"]["truncated"])
                self.assertTrue(result["meta"]["stop_reasons"])
                self.assertIsNone(result["meta"]["has_more"])

    def test_one_sqlite_snapshot_survives_generation_change_during_validation(self):
        seed, old, new = self.index(["seed", "old", "new"])
        self.attach(edge(seed, "NEXT_VERSION", old), edge(seed, "NEXT_VERSION", new))
        self.store.apply_graph(invalidate=[(seed, "NEXT_VERSION", new)])
        with closing(sqlite3.connect(self.db)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            original = self.store.scope.lstat
            published = False

            def commit_after_first_stat(*args, **kwargs):
                nonlocal published
                info = original(*args, **kwargs)
                if not published:
                    with writer:
                        writer.execute("UPDATE config SET generation=generation+1")
                        writer.execute("UPDATE edges SET active=(dst=?) WHERE rel='NEXT_VERSION'", (new,))
                    published = True
                return info

            with patch.object(self.store.scope, "lstat", side_effect=commit_after_first_stat):
                before = self.store.search_graph("seed")
        self.assertTrue(published)
        self.assertEqual(before["meta"]["index_generation"], 1)
        self.assertEqual(paths(before), ["seed", "old"])
        after = self.store.search_graph("seed")
        self.assertEqual(after["meta"]["index_generation"], 2)
        self.assertEqual(paths(after), ["seed", "new"])

    def test_arguments_validate_types_and_bounds(self):
        seed, = self.index(["seed"])
        for method, required in ((self.store.search_graph, "seed"), (self.store.expand_files, [seed])):
            for field, invalid in (("limit", (True, 0, 51)), ("hops", (False, -1, 3)),
                                   ("max_edges", (True, 0, 5001)), ("max_checks", (False, 0, 5001)),
                                   ("rel_types", ("IN_WORK", ["CONTAINS"], ["REFERENCES"]))):
                for value in invalid:
                    with self.subTest(field=field, value=value), self.assertRaises((ValueError, TypeError)):
                        method(required, **{field: value})
            self.assertEqual(paths(method(required, limit=50, hops=0, max_edges=5000, max_checks=5000)), ["seed"])
        for bad in (0, True, 11):
            with self.assertRaises((ValueError, TypeError)):
                self.store.search_graph("seed", seed_limit=bad)
        for bad in (" ", "a\0b", "a" * 513):
            with self.assertRaises((ValueError, TypeError)):
                self.store.search_graph(bad)
        for bad in (seed, [None], ["w:000000000001"], [f"f:{i:016x}" for i in range(11)]):
            with self.assertRaises((ValueError, TypeError)):
                self.store.expand_files(bad)

    def test_cli_search_and_explicit_expansion_round_trip_json(self):
        names = ["课程/项目 讲义.md", "配套📄.txt"]
        seed, peer = self.index(names)
        self.attach(edge(seed, "NEXT_VERSION", peer))
        for cmd, trailing in (("search", ["--seed-limit", "1", "项目", "讲义"]),
                              ("expand", [seed, seed])):
            with self.subTest(cmd=cmd), BytesIO() as sink, TextIOWrapper(sink, encoding="ascii") as out:
                args = [cmd, "--db", str(self.db), "--limit", "5", "--hops", "1", "--max-edges", "4",
                        "--max-checks", "8", "--rel", "NEXT_VERSION", "--rel", "IN_WORK", *trailing]
                err = StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    status = main(args)
                out.flush()
                self.assertEqual(status, 0, err.getvalue())
                self.assertEqual(paths(json.loads(sink.getvalue())), names)
