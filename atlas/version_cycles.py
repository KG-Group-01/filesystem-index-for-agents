"""Identify version edges belonging to directed cycles."""

from collections import defaultdict


def cyclic_version_edges(edges):
    """Return (source, target) pairs on cycles, including self-loops.

    The two iterative DFS passes find strongly connected components. An edge
    is cyclic exactly when both ends are in the same component. The input can
    be a one-shot iterable and neither pass depends on Python's recursion limit.
    """
    forward, reverse = defaultdict(list), defaultdict(list)
    for source, target in edges:
        forward[source].append(target)
        reverse[target].append(source)

    visited, finish_order = set(), []
    for start in forward:
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, iter(forward[start]))]
        while stack:
            node, children = stack[-1]
            for child in children:
                if child not in visited:
                    visited.add(child)
                    stack.append((child, iter(forward.get(child, ()))))
                    break
            else:
                finish_order.append(node)
                stack.pop()

    component = {}
    for start in reversed(finish_order):
        if start in component:
            continue
        component[start] = start
        pending = [start]
        while pending:
            for parent in reverse.get(pending.pop(), ()):
                if parent not in component:
                    component[parent] = start
                    pending.append(parent)

    return {
        (source, target)
        for source, targets in forward.items()
        for target in targets
        if component[source] == component[target]
    }
