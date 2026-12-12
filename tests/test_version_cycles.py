from contextlib import ExitStack
import os
import sys
import unittest
from unittest.mock import patch

# Import the pure graph algorithms on Windows without exercising the POSIX
# scanner. Restore process globals and imported modules after the scoped import.
with ExitStack() as import_scope:
    if os.name == "nt":
        import_scope.enter_context(patch.dict(sys.modules))
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"):
            if not hasattr(os, flag):
                import_scope.enter_context(patch.object(os, flag, 0, create=True))
    from atlas.stats import _cyclic_version_edges
    from atlas.version_cycles import cyclic_version_edges
    from atlas.w3_evaluate import evaluate


class VersionCycleTests(unittest.TestCase):
    def check_edges(self, pairs, expected):
        self.assertEqual(cyclic_version_edges(iter(pairs)), expected)
        self.assertEqual(_cyclic_version_edges(iter(pairs)), len(expected))

    def test_three_node_cycle_excludes_outgoing_edge(self):
        cycle = {("a", "b"), ("b", "c"), ("c", "a")}
        self.check_edges([*cycle, ("c", "later")], cycle)

    def test_two_node_cycle_and_repeated_pair(self):
        self.check_edges([("a", "b"), ("b", "a"), ("a", "b")], {("a", "b"), ("b", "a")})

    def test_self_loop_and_incoming_edge(self):
        self.check_edges([("x", "a"), ("a", "a")], {("a", "a")})

    def test_long_chain(self):
        self.assertEqual(cyclic_version_edges((i, i + 1) for i in range(5000)), set())

    def test_multiple_components_exclude_one_way_bridges(self):
        left = {(0, 1), (1, 0)}
        right = {(2, 3), (3, 4), (4, 2), (2, 4)}
        self.check_edges([*left, *right, (1, 2), (4, 5), (6, 7)], left | right)

    def test_empty_graph(self):
        self.check_edges([], set())
        result = evaluate({"nodes": [], "edges": [], "candidates": []}, {}, set())
        self.assertEqual(result["counts"]["conflict_edges"], 0)
        self.assertIsNone(result["conflict_edges_ratio"])

    def test_evaluation_counts_cyclic_edges_and_each_conflicting_membership(self):
        triples = [
            ("a", "NEXT_VERSION", "b"), ("b", "NEXT_VERSION", "c"),
            ("c", "NEXT_VERSION", "a"), ("c", "NEXT_VERSION", "d"),
            ("a", "IN_WORK", "first"), ("a", "IN_WORK", "second"),
            ("b", "IN_WORK", "first"), ("d", "IN_CLASS", "documents"),
        ]
        edges = [{"src": src, "rel": rel, "dst": dst,
                  "evidence": [{"kind": "manual", "refs": [src, dst]}]}
                 for src, rel, dst in triples]
        result = evaluate({"nodes": [], "edges": edges, "candidates": []}, {}, set())
        self.assertEqual(result["counts"]["conflict_edges"], 5)
        self.assertEqual(result["conflict_edges_ratio"], 5 / 8)


if __name__ == "__main__":
    unittest.main()
