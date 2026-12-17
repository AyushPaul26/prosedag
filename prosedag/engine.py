"""Graph engine — pure graph algorithms over a GraphIR.

No parser imports.  No markdown awareness.  Build a Graph from a
GraphIR, then run any combination of algorithms against it.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator

from prosedag.ir import GraphIR, NodeAttr, _relation_classes, bind_targets, is_flow

# ---------------------------------------------------------------------------
# DAG
# ---------------------------------------------------------------------------


class Graph:
    """A directed multigraph of typed edges.

    ``adj`` and ``pred`` hold every edge, one neighbour per pair. A relation the
    ``classes`` map (relation -> "causal" | "flow") does not name is causal. The
    causal subgraph (S17 [causal-acyclicity]) holds a pair when any of its edges is
    causal; the flow subgraph holds every flow edge. Cycle detection, topological
    order and the longest path read the causal subgraph; ancestors, descendants,
    degrees and orphans read every edge.
    """

    def __init__(self, classes: dict[str, str] | None = None) -> None:
        self.classes: dict[str, str] = dict(classes or {})
        self._causal: dict[str, list[str]] = {}
        self._causal_pred: dict[str, list[str]] = {}
        self._flow: dict[str, list[str]] = {}
        self.nodes: dict[str, NodeAttr] = {}
        self._declared: set[str] = set()  # nodes explicitly declared in ir.nodes
        self.adj: dict[str, list[str]] = {}
        self.pred: dict[str, list[str]] = {}
        self.edges: list[tuple[str, str, str]] = []

    def add_node(self, node_id: str, attr: NodeAttr | None = None) -> None:
        if node_id not in self.nodes:
            self.nodes[node_id] = attr or NodeAttr()
            self.adj[node_id] = []
            self.pred[node_id] = []
            self._causal[node_id] = []
            self._causal_pred[node_id] = []
            self._flow[node_id] = []
        elif attr is not None:
            self.nodes[node_id] = attr

    def add_edge(self, u: str, v: str, relation: str = "contains") -> None:
        self.add_node(u)
        self.add_node(v)
        if v not in self.adj[u]:
            self.adj[u].append(v)
        if u not in self.pred[v]:
            self.pred[v].append(u)
        self.edges.append((u, v, relation))
        if is_flow(self.classes, relation):
            if v not in self._flow[u]:
                self._flow[u].append(v)
        else:
            if v not in self._causal[u]:
                self._causal[u].append(v)
            if u not in self._causal_pred[v]:
                self._causal_pred[v].append(u)

    def in_degree(self, n: str) -> int:
        return len(self.pred.get(n, []))

    def out_degree(self, n: str) -> int:
        return len(self.adj.get(n, []))

    # ------------------------------------------------------------------
    # Algorithms
    # ------------------------------------------------------------------

    def find_cycle(self) -> list[tuple[str, str]] | None:
        """One cycle of the causal subgraph, or None."""
        state: dict[str, int] = {n: 0 for n in self.nodes}
        parent: dict[str, str] = {}
        for start in sorted(self.nodes):  # start point independent of insertion
            if state[start] != 0:
                continue
            stack = [(start, 0)]
            while stack:
                u, idx = stack[-1]
                neighbors = self._causal.get(u, [])
                if state[u] == 0:
                    state[u] = 1
                if idx < len(neighbors):
                    v = neighbors[idx]
                    stack[-1] = (u, idx + 1)
                    if state[v] == 1:
                        cycle = [(u, v)]
                        curr = u
                        while curr != v and curr in parent:
                            p = parent[curr]
                            cycle.append((p, curr))
                            curr = p
                        cycle.reverse()
                        return cycle
                    elif state[v] == 0:
                        parent[v] = u
                        stack.append((v, 0))
                else:
                    state[u] = 2
                    stack.pop()
        return None

    def cyclic_components(self) -> list[list[tuple[str, str]]]:
        """One cycle per strongly connected component of the causal subgraph that has one.

        A self-loop counts. Each cycle is the shortest one through the
        component's smallest node, neighbours taken in sorted order, and the
        list is sorted by that node, so it does not depend on the seed.
        """
        return self._cyclic(self._causal)

    def flow_cycles(self) -> list[list[tuple[str, str]]]:
        """One cycle per strongly connected component of the flow subgraph that has one.

        The flow subgraph holds the flow edges only. Same form and order as
        cyclic_components(). A flow cycle is reported for information, never a finding.
        """
        return self._cyclic(self._flow)

    def _cyclic(self, adj: dict[str, list[str]]) -> list[list[tuple[str, str]]]:
        return [
            self._cycle_through(adj, comp[0], set(comp))
            for comp in self._components(adj)
            if len(comp) > 1 or comp[0] in adj[comp[0]]
        ]

    def _components(self, adj: dict[str, list[str]]) -> list[list[str]]:
        """The strongly connected components of adj, each sorted, in sorted order (Tarjan)."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        comps: list[list[str]] = []

        def visit(n: str) -> None:
            index[n] = low[n] = len(index)
            stack.append(n)
            on_stack.add(n)
            work.append((n, iter(sorted(adj[n]))))

        for root in sorted(self.nodes):
            if root in index:
                continue
            work: list[tuple[str, Iterator[str]]] = []
            visit(root)
            while work:
                u, neighbours = work[-1]
                for v in neighbours:
                    if v not in index:
                        visit(v)
                        break
                    if v in on_stack:
                        low[u] = min(low[u], index[v])
                else:
                    work.pop()
                    if work:
                        parent = work[-1][0]
                        low[parent] = min(low[parent], low[u])
                    if low[u] == index[u]:
                        comp: list[str] = []
                        while not comp or comp[-1] != u:
                            comp.append(stack.pop())
                            on_stack.discard(comp[-1])
                        comps.append(sorted(comp))
        return sorted(comps)

    def _cycle_through(
        self, adj: dict[str, list[str]], start: str, members: set[str]
    ) -> list[tuple[str, str]]:
        """The shortest cycle in adj from start back to start inside members (BFS)."""
        parent: dict[str, str] = {}
        queue: deque[str] = deque([start])
        while queue:
            u = queue.popleft()
            for v in sorted(adj[u]):
                if v == start:
                    path = [u]
                    while path[-1] != start:
                        path.append(parent[path[-1]])
                    path.reverse()
                    return list(zip(path, [*path[1:], start], strict=True))
                if v in members and v not in parent:
                    parent[v] = u
                    queue.append(v)
        raise ValueError(f"no cycle through {start!r}")

    def topological_order(self) -> list[str] | None:
        """The causal subgraph's topological order, or None when it has a cycle."""
        if self.find_cycle():
            return None
        in_deg = {n: len(self._causal_pred.get(n, [])) for n in self.nodes}
        queue: deque = deque([n for n, d in in_deg.items() if d == 0])
        order: list[str] = []
        while queue:
            u = queue.popleft()
            order.append(u)
            for v in self._causal.get(u, []):
                in_deg[v] -= 1
                if in_deg[v] == 0:
                    queue.append(v)
        return order

    def longest_path(self) -> list[str]:
        """The longest path of the causal subgraph; [] when it is cyclic or empty.

        Ties go to the lexicographically smallest sequence of node IDs, compared
        element by element from the start node in plain ``str`` order (as
        ``sorted()``). The result is a function of the graph alone: it does not
        depend on node or edge insertion order.
        """
        order = self.topological_order()
        if not order:
            return []
        # height[n]: the number of nodes on the longest path that starts at n.
        height: dict[str, int] = {}
        for u in reversed(order):
            height[u] = 1 + max((height[v] for v in self._causal[u]), default=0)
        # Greedy walk: the smallest ID at each step gives the smallest sequence,
        # since every step keeps a longest path available.
        best = max(height.values())
        curr = min(n for n in height if height[n] == best)
        path = [curr]
        while height[curr] > 1:
            curr = min(v for v in self._causal[curr] if height[v] == height[curr] - 1)
            path.append(curr)
        return path

    def ancestors(self, node_id: str) -> set[str]:
        visited: set[str] = set()
        queue: deque = deque(self.pred.get(node_id, []))
        while queue:
            curr = queue.popleft()
            if curr not in visited:
                visited.add(curr)
                queue.extend(self.pred.get(curr, []))
        return visited

    def descendants(self, node_id: str) -> set[str]:
        visited: set[str] = set()
        queue: deque = deque(self.adj.get(node_id, []))
        while queue:
            curr = queue.popleft()
            if curr not in visited:
                visited.add(curr)
                queue.extend(self.adj.get(curr, []))
        return visited

    def orphans(self) -> list[str]:
        return [
            n
            for n in sorted(self._declared)
            if self.in_degree(n) == 0 and self.out_degree(n) == 0
        ]


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def build(ir: GraphIR) -> Graph:
    """Construct a Graph from a GraphIR.

    Edge endpoints are bound first (bind_targets: the workspace resolver
    used by validate_workspace), so parse() output builds without phantom
    alias or file-qualified nodes. Raises DuplicateNodeError when an
    alias equals another node's canonical ID. build() reports nothing: run
    validate_workspace() for dangling, orphan and ambiguous targets.
    """
    dag = Graph(_relation_classes(ir))
    bound = bind_targets(ir)  # attrs is optional on ir; bound always has it
    # ir.nodes is a set: sorted, so vertex order (and with it the topological
    # order) does not depend on the hash seed.
    for node_id in sorted(ir.nodes):
        dag.add_node(node_id, bound.attrs.get(node_id))
        dag._declared.add(node_id)
    for u, v, relation in bound.edges:
        dag.add_edge(u, v, relation)
    # Apply attrs to nodes absent from ir.nodes (display metadata only)
    for node_id, attr in bound.attrs.items():
        if node_id in dag.nodes:
            dag.add_node(node_id, attr)
    return dag
