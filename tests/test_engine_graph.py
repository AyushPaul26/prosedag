"""Graph engine tests — parametrized over tests/graph/*.md fixtures.

Each fixture embeds its expectations in a YAML-like frontmatter block:

    ---
    expected:
      nodes: 3
      has_cycle: false
      orphans: 0
      longest_path: 4
    ---

Supported keys: nodes (int), has_cycle (bool), orphans (int), longest_path (int),
dangling_edges (int, default 0). Graphs come from tests/harness.py (H12b).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from harness import compile_docs

FIXTURES_DIR = Path(__file__).parent / "graph"
FIXTURES = sorted(FIXTURES_DIR.glob("*.md"))


def _read_expected(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    try:
        end = next(i for i, l in enumerate(lines[1:], 1) if l.strip() == "---")
    except StopIteration:
        return {}
    result: dict = {}
    in_expected = False
    for line in lines[1:end]:
        stripped = line.strip()
        if stripped == "expected:":
            in_expected = True
            continue
        if in_expected and ": " in stripped:
            k, _, v = stripped.partition(": ")
            k = k.strip()
            if v == "true":
                result[k] = True
            elif v == "false":
                result[k] = False
            elif v.lstrip("-").isdigit():
                result[k] = int(v)
            else:
                result[k] = v
    return result


@pytest.mark.parametrize("filepath", FIXTURES, ids=lambda p: p.stem)
def test_graph_properties(filepath: Path) -> None:
    c = compile_docs(filepath)
    exp = _read_expected(filepath)
    c.assert_valid(dangling_edges=exp.get("dangling_edges", 0))
    dag = c.dag

    if "nodes" in exp:
        assert len(dag._declared) == exp["nodes"], (
            f"[{filepath.stem}] node count: expected {exp['nodes']}, "
            f"got {len(dag._declared)} — {sorted(dag._declared)}"
        )

    cycle = dag.find_cycle()
    if "has_cycle" in exp:
        if exp["has_cycle"]:
            assert cycle is not None, (
                f"[{filepath.stem}] expected a cycle but none found"
            )
        else:
            assert cycle is None, f"[{filepath.stem}] unexpected cycle: {cycle}"

    if "orphans" in exp:
        orphans = dag.orphans()
        assert len(orphans) == exp["orphans"], (
            f"[{filepath.stem}] orphan count: expected {exp['orphans']}, "
            f"got {len(orphans)} — {orphans}"
        )

    if "longest_path" in exp:
        path_nodes = dag.longest_path()
        assert len(path_nodes) == exp["longest_path"], (
            f"[{filepath.stem}] longest path: expected {exp['longest_path']} nodes, "
            f"got {len(path_nodes)} — {path_nodes}"
        )


def test_diamond_convergence() -> None:
    """Both branches of the diamond reach the apex; base reaches all three."""
    filepath = FIXTURES_DIR / "03_diamond_dag.md"
    dag = compile_docs(filepath).dag
    desc = dag.descendants("@closure:base")
    assert "@claim:apex" in desc
    assert "@argument:branch-left" in desc
    assert "@argument:branch-right" in desc


def test_blast_radius_ancestor_count() -> None:
    """Hub node accumulates ancestors from multiple spoke chains."""
    filepath = FIXTURES_DIR / "08_deep_blast_radius.md"
    dag = compile_docs(filepath).dag
    anc = dag.ancestors("@claim:hub")
    content_ancestors = anc & dag._declared
    assert len(content_ancestors) >= 5


def test_root_node_not_reported_as_orphan() -> None:
    """A content node with in_degree=0 but out_degree>0 is a DAG root, not an orphan."""
    from prosedag.engine import Graph
    from prosedag.ir import NodeAttr

    dag = Graph()
    dag.add_node("@goal:root", NodeAttr(type="Goal", topic="root"))
    dag.add_node("@risk:child", NodeAttr(type="Risk", topic="child"))
    dag._declared.update(["@goal:root", "@risk:child"])
    dag.add_edge("@goal:root", "@risk:child", "threatens")

    assert dag.in_degree("@goal:root") == 0
    assert dag.out_degree("@goal:root") == 1
    assert dag.orphans() == []


def test_orphans_are_sorted() -> None:
    """Regression (P3-17): orphans() is sorted by ID, so it never shows set order.

    Twelve orphans: an unsorted orphans() comes out sorted by chance under
    about one hash seed in 12! (P8).
    """
    from prosedag.engine import build
    from prosedag.ir import GraphIR

    orphans = [f"@claim:{c}" for c in "lkjihgfedcba"]
    ir = GraphIR(nodes={*orphans, "@goal:g", "@risk:r"}, edges=[("@goal:g", "@risk:r", "r")])
    assert build(ir).orphans() == sorted(orphans)


# ---------------------------------------------------------------------------
# Relation classes (S17 [causal-acyclicity])
# ---------------------------------------------------------------------------

_FLOW = {"next": "flow"}


def _rc_graph(edges: list[tuple[str, str, str]], classes: dict[str, str] | None = None):
    from prosedag.engine import build
    from prosedag.ir import GraphIR

    nodes = {n for u, v, _ in edges for n in (u, v)}
    return build(GraphIR(nodes=nodes, edges=edges, relation_classes=classes or {}))


def test_ir_relation_classes_default_and_json_round_trip() -> None:
    import json

    from prosedag.ir import GraphIR

    assert GraphIR().relation_classes == {}
    ir = GraphIR(nodes={"a"}, relation_classes={"z": "flow", "b": "causal"})
    text = ir.to_json()
    assert list(json.loads(text)["relation_classes"]) == ["b", "z"]  # sorted
    assert GraphIR.from_json(text).relation_classes == {"b": "causal", "z": "flow"}
    assert json.loads(GraphIR().to_json())["relation_classes"] == {}
    legacy = json.dumps({"nodes": ["a"], "edges": []})  # a JSON without the key
    assert GraphIR.from_json(legacy).relation_classes == {}


def test_ir_merge_unions_relation_classes_and_causal_wins() -> None:
    from prosedag.ir import GraphIR, merge

    one = GraphIR(nodes={"a"}, relation_classes={"x": "flow", "y": "flow", "w": "causal"})
    two = GraphIR(nodes={"b"}, relation_classes={"x": "causal", "z": "flow", "w": "flow"})
    assert merge([one, two]).relation_classes == {
        "x": "causal", "y": "flow", "w": "causal", "z": "flow",
    }
    assert merge([two, one]).relation_classes == merge([one, two]).relation_classes


def test_ir_bind_targets_keeps_relation_classes() -> None:
    from prosedag.ir import GraphIR, bind_targets

    ir = GraphIR(nodes={"a", "b"}, edges=[("a", "b", "next")], relation_classes=_FLOW)
    assert bind_targets(ir).relation_classes == _FLOW


def test_ir_object_without_relation_classes_builds_all_causal() -> None:
    from types import SimpleNamespace

    from prosedag.engine import build

    ir = SimpleNamespace(nodes={"a", "b"}, edges=[("a", "b", "next"), ("b", "a", "next")])
    dag = build(ir)  # type: ignore[arg-type]
    assert len(dag.cyclic_components()) == 1
    assert dag.flow_cycles() == []


def test_flow_two_cycle_is_no_causal_cycle() -> None:
    dag = _rc_graph([("a", "b", "next"), ("b", "a", "next")], _FLOW)
    assert dag.cyclic_components() == []
    assert dag.find_cycle() is None
    assert dag.flow_cycles() == [[("a", "b"), ("b", "a")]]


def test_flow_self_loop() -> None:
    dag = _rc_graph([("a", "a", "next")], _FLOW)
    assert dag.cyclic_components() == []
    assert dag.flow_cycles() == [[("a", "a")]]


def test_mixed_cycle_is_neither_causal_nor_flow() -> None:
    dag = _rc_graph([("a", "b", "supports"), ("b", "a", "next")], _FLOW)
    assert dag.cyclic_components() == []
    assert dag.flow_cycles() == []


def test_unnamed_relation_is_causal() -> None:
    dag = _rc_graph([("a", "b", "supports"), ("b", "a", "supports")], _FLOW)
    assert len(dag.cyclic_components()) == 1
    assert dag.flow_cycles() == []


def test_causal_cycle_beside_flow_cycle_reports_one_each() -> None:
    dag = _rc_graph(
        [("a", "b", "s"), ("b", "a", "s"), ("c", "d", "next"), ("d", "c", "next")], _FLOW
    )
    assert dag.cyclic_components() == [[("a", "b"), ("b", "a")]]
    assert dag.flow_cycles() == [[("c", "d"), ("d", "c")]]


def test_pair_with_a_causal_and_a_flow_relation_is_a_causal_edge() -> None:
    dag = _rc_graph([("a", "b", "next"), ("a", "b", "s"), ("b", "a", "s")], _FLOW)
    assert len(dag.cyclic_components()) == 1
    assert dag.flow_cycles() == []
    # The order of the two edges does not matter.
    dag = _rc_graph([("a", "b", "s"), ("a", "b", "next"), ("b", "a", "s")], _FLOW)
    assert len(dag.cyclic_components()) == 1
    # The pair is a causal edge for the order and the path too.
    dag = _rc_graph([("a", "b", "next"), ("a", "b", "s")], _FLOW)
    assert dag.topological_order() == ["a", "b"]
    assert dag.longest_path() == ["a", "b"]


def test_chain_and_topological_order_ignore_flow_edges() -> None:
    dag = _rc_graph(
        [("a", "b", "s"), ("b", "c", "s"), ("c", "a", "next"), ("a", "c", "next")], _FLOW
    )
    assert dag.topological_order() == ["a", "b", "c"]
    assert dag.longest_path() == ["a", "b", "c"]
    dag = _rc_graph([("a", "b", "s"), ("b", "a", "next"), ("c", "d", "next")], _FLOW)
    assert dag.longest_path() == ["a", "b"]  # c -> d is flow only


def test_ancestors_descendants_orphans_degrees_follow_flow_edges() -> None:
    dag = _rc_graph([("a", "b", "next"), ("b", "c", "next")], _FLOW)
    dag._declared.update(["a", "b", "c", "d"])
    dag.add_node("d")
    assert dag.descendants("a") == {"b", "c"}
    assert dag.ancestors("c") == {"a", "b"}
    assert dag.orphans() == ["d"]
    assert (dag.in_degree("b"), dag.out_degree("b")) == (1, 1)
    assert len(dag.edges) == 2


def test_flow_cycles_witnesses_and_order() -> None:
    dag = _rc_graph(
        [
            ("z", "y", "next"), ("y", "x", "next"), ("x", "z", "next"),  # 3-cycle
            ("b", "b", "next"),  # self-loop
            ("m", "n", "next"), ("n", "m", "next"), ("n", "o", "next"), ("o", "n", "next"),
            ("p", "q", "next"),  # no cycle
        ],
        _FLOW,
    )
    assert dag.flow_cycles() == [
        [("b", "b")],
        [("m", "n"), ("n", "m")],
        [("x", "z"), ("z", "y"), ("y", "x")],
    ]


def test_mermaid_draws_flow_edges_dashed() -> None:
    from prosedag.formatters.mermaid import format_mermaid
    from prosedag.ir import GraphIR

    ir = GraphIR(
        nodes={"a", "b"},
        edges=[("a", "b", "supports"), ("b", "a", "next")],
        relation_classes=_FLOW,
    )
    out = format_mermaid(ir)
    assert '    a -- "supports" --> b' in out
    assert '    b -. "next" .-> a' in out
    plain = format_mermaid(GraphIR(nodes={"a", "b"}, edges=[("b", "a", "next")]))
    assert '    b -- "next" --> a' in plain


def test_non_string_relation_is_causal_in_graph_and_mermaid() -> None:
    """A --parser module's non-string relation never raises; it is causal.

    build() cannot take an unhashable relation (bind_targets sets edges), so the
    list case goes through Graph.add_edge and format_mermaid; build() gets a tuple.
    """
    from prosedag.engine import Graph, build
    from prosedag.formatters.mermaid import format_mermaid
    from prosedag.ir import GraphIR

    dag = Graph(_FLOW)
    dag.add_edge("a", "b", ["x"])  # type: ignore[arg-type]
    dag.add_edge("b", "a", ["x"])  # type: ignore[arg-type]
    assert len(dag.cyclic_components()) == 1
    assert dag.flow_cycles() == []

    ir = GraphIR(
        {"a", "b"}, [("a", "b", ["x"]), ("b", "a", ["x"])], relation_classes=_FLOW  # type: ignore[list-item]
    )
    out = format_mermaid(ir)
    assert " -- " in out
    assert " -. " not in out

    tup = GraphIR({"a", "b"}, [("a", "b", ("x",)), ("b", "a", ("x",))], relation_classes=_FLOW)  # type: ignore[list-item]
    assert len(build(tup).cyclic_components()) == 1


# ---------------------------------------------------------------------------
# Node metadata (S15 [data-model], S18 [metadata-grammar])
# ---------------------------------------------------------------------------


def test_node_attr_metadata_defaults_empty_and_is_the_last_field() -> None:
    import dataclasses

    from prosedag.ir import NodeAttr

    assert NodeAttr().metadata == {}
    assert NodeAttr().metadata is not NodeAttr().metadata  # no shared default
    names = [f.name for f in dataclasses.fields(NodeAttr)]
    assert names[-2:] == ["extra", "metadata"]


def test_ir_metadata_json_round_trip_with_sorted_keys() -> None:
    import json

    from prosedag.ir import GraphIR, NodeAttr

    attr = NodeAttr(type="Claim", topic="A", metadata={"z": "1", "a": "two  words", "m": "`x`"})
    ir = GraphIR(nodes={"@claim:a"}, attrs={"@claim:a": attr})
    written = json.loads(ir.to_json())["attrs"]["@claim:a"]["metadata"]
    assert list(written) == ["a", "m", "z"]
    back = GraphIR.from_json(ir.to_json())
    assert back.attrs["@claim:a"].metadata == {"z": "1", "a": "two  words", "m": "`x`"}
    assert back.attrs["@claim:a"].extra == {}


def test_ir_from_json_without_a_metadata_key_reads_empty() -> None:
    import json

    from prosedag.ir import GraphIR

    legacy = json.dumps(
        {"nodes": ["@claim:a"], "edges": [], "attrs": {"@claim:a": {"type": "Claim", "topic": "A"}}}
    )
    assert GraphIR.from_json(legacy).attrs["@claim:a"].metadata == {}


def test_ir_merge_and_bind_targets_keep_metadata() -> None:
    from prosedag.ir import GraphIR, NodeAttr, bind_targets, merge

    a = GraphIR(
        nodes={"@claim:a"},
        attrs={"@claim:a": NodeAttr(type="Claim", topic="A", metadata={"s": "open"})},
    )
    b = GraphIR(
        nodes={"@claim:b"},
        attrs={"@claim:b": NodeAttr(type="Claim", topic="B", metadata={"s": "done"})},
        edges=[("@claim:b", "@claim:a", "supports")],
    )
    for ir in (merge([a, b]), bind_targets(merge([a, b]))):
        assert ir.attrs["@claim:a"].metadata == {"s": "open"}
        assert ir.attrs["@claim:b"].metadata == {"s": "done"}


def test_json_export_writes_metadata_and_an_attr_without_it_exports_empty() -> None:
    import dataclasses
    import json

    from prosedag.formatters import get_formatter
    from prosedag.ir import GraphIR, NodeAttr

    @dataclasses.dataclass
    class ThirdPartyAttr:  # a parser's own attr class: no `metadata` field
        type: str = "Claim"
        topic: str = "T"

    with_meta = NodeAttr(type="Claim", topic="A", metadata={"b": "2", "a": "1"})
    gone = NodeAttr(type="Claim", topic="G")
    del gone.metadata  # the attribute itself is missing
    ir = GraphIR(
        nodes={"@claim:a", "@claim:t", "@claim:g"},
        attrs={"@claim:a": with_meta, "@claim:t": ThirdPartyAttr(), "@claim:g": gone},  # type: ignore[dict-item]
    )
    attrs = json.loads(get_formatter("json")(ir))["attrs"]
    assert list(attrs["@claim:a"]["metadata"]) == ["a", "b"]
    assert attrs["@claim:t"]["metadata"] == {}
    assert attrs["@claim:g"]["metadata"] == {}


def test_validate_workspace_does_not_modify_ir() -> None:
    """H12a: validate_workspace is repeatable and leaves the input GraphIR unchanged."""
    from prosedag.engine import build
    from prosedag.ir import GraphIR, NodeAttr, bind_targets, validate_workspace

    ir = GraphIR(
        nodes={"@claim:a", "@claim:b"},
        edges=[("@claim:a", "wrong.md#@BETA", "depends_on")],
        attrs={
            "@claim:a": NodeAttr(type="Claim", topic="A", source_file="a.md", aliases=["@ALPHA"]),
            "@claim:b": NodeAttr(type="Claim", topic="B", source_file="b.md", aliases=["@BETA"]),
        },
        refs={"wrong.md#@BETA": [(1, "@claim:a")]},
    )
    edges, refs = list(ir.edges), dict(ir.refs)
    first = validate_workspace(ir)
    assert (ir.edges, ir.refs) == (edges, refs)
    assert validate_workspace(ir) == first
    assert first.provenance_mismatches
    bound = bind_targets(ir)
    assert set(build(ir).edges) == set(build(bound).edges)


def test_bind_targets_is_idempotent() -> None:
    """Regression (P3-19): binding bind_targets() output again changes nothing."""
    from prosedag.engine import build
    from prosedag.ir import GraphIR, NodeAttr, bind_targets

    ir = GraphIR(
        nodes={"@claim:a", "@claim:x"},
        edges=[
            ("@claim:a", "f.md#g.md#x", "r"),
            ("@claim:a", "f.md#g.md#@claim:x", "r"),
            ("@claim:a", "m.md#@claim:z", "r"),
            ("a#b#c.md:root", "@claim:a", "r"),
        ],
        attrs={"@claim:a": NodeAttr(source_file="a.md"), "@claim:x": NodeAttr(source_file="x.md")},
        refs={"f.md#g.md#x": [(3, "@claim:a")]},
        cross_edges=[("@claim:a", "f.md#g.md#x", "r")],
    )
    once = bind_targets(ir)
    twice = bind_targets(once)
    assert (twice.nodes, twice.edges, twice.refs, twice.cross_edges) == (
        once.nodes,
        once.edges,
        once.refs,
        once.cross_edges,
    )
    assert build(once).edges == build(ir).edges == once.edges


def test_topological_order_and_longest_path_on_cyclic_and_empty_graphs() -> None:
    """topological_order() returns None on a cycle; longest_path() returns [] on cyclic or empty graphs."""
    from prosedag.engine import build
    from prosedag.ir import GraphIR

    cyclic = build(
        GraphIR(
            nodes={"@claim:a", "@claim:b"},
            edges=[("@claim:a", "@claim:b", "supports"), ("@claim:b", "@claim:a", "supports")],
            attrs={},
        )
    )
    assert cyclic.topological_order() is None
    assert cyclic.longest_path() == []

    empty = build(GraphIR(nodes=set(), edges=[], attrs={}))
    assert empty.topological_order() == []
    assert empty.longest_path() == []


# ---------------------------------------------------------------------------
# longest_path tie-break: the lexicographically smallest node-ID sequence
# ---------------------------------------------------------------------------

_TIE_CASES: dict[str, tuple[list[tuple[str, str]], list[str]]] = {
    "diamond": ([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")], ["a", "b", "d"]),
    "diamond-bottom-up": ([("d", "c"), ("d", "b"), ("c", "a"), ("b", "a")], ["d", "b", "a"]),
    "end-tie-z-first": ([("z", "a"), ("b", "c")], ["b", "c"]),
    "end-tie-b-first": ([("b", "c"), ("z", "a")], ["b", "c"]),
    "three-way-middle-tie": (
        [("s", "e"), ("s", "c"), ("s", "b"), ("c", "d"), ("b", "d"), ("e", "d")],
        ["s", "b", "d"],
    ),
    "tie-resolved-at-the-last-node": (
        [("s", "t"), ("t", "v"), ("t", "u"), ("a", "z")],
        ["s", "t", "u"],
    ),
    "smallest-start-and-successor-off-the-longest-path": (
        [("a", "z"), ("m", "b"), ("m", "p"), ("p", "r"), ("m", "n"), ("n", "x"), ("p", "q")],
        ["m", "n", "x"],
    ),
    "code-point-order": ([("x", "a"), ("x", "B"), ("a", "y"), ("B", "y")], ["x", "B", "y"]),
    "duplicate-edges": ([("a", "c"), ("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")], ["a", "b", "d"]),
}


def _graph_in_order(edges: list[tuple[str, str]]):
    """A graph whose nodes and edges are inserted exactly in the given order."""
    from prosedag.engine import Graph

    dag = Graph()
    for u, v in edges:
        dag.add_edge(u, v, "supports")
    return dag


@pytest.mark.parametrize("case", list(_TIE_CASES))
def test_longest_path_tie_break_is_the_smallest_id_sequence(case: str) -> None:
    """Regression (#21): among the longest paths, chain returns the one whose node-ID
    sequence is lexicographically smallest, whatever the edge insertion order."""
    edges, expected = _TIE_CASES[case]
    for ordered in (edges, edges[::-1], sorted(edges, reverse=True)):
        assert _graph_in_order(ordered).longest_path() == expected, ordered
    assert _rc_graph([(u, v, "supports") for u, v in edges]).longest_path() == expected


def test_longest_path_tie_break_follows_causal_edges_only() -> None:
    """Regression (#26): the walk steps along causal edges. The flow edge a -> b
    reaches a node of the height the walk wants next (b heads b -> e, as c heads
    c -> d) and b < c, so a walk over every edge would return [a, b, e]."""
    edges = [("a", "c", "s"), ("c", "d", "s"), ("b", "e", "s"), ("a", "b", "next")]
    assert _rc_graph(edges, _FLOW).longest_path() == ["a", "c", "d"]


def test_longest_path_of_isolated_nodes_is_the_smallest_id() -> None:
    """With no edge every node is a path of one node, so the smallest ID wins,
    whatever the insertion order (#26)."""
    from prosedag.engine import Graph

    for order in (["b", "a", "c"], ["c", "b", "a"], ["a", "c", "b"]):
        dag = Graph()
        for n in order:
            dag.add_node(n)
        assert dag.longest_path() == ["a"], order


def _brute_force_longest_path(nodes: list[str], edges: list[tuple[str, str]]) -> list[str]:
    succ: dict[str, set[str]] = {n: set() for n in nodes}
    for u, v in edges:
        succ[u].add(v)
    paths: list[list[str]] = []

    def walk(path: list[str]) -> None:
        paths.append(path)
        for v in succ[path[-1]]:
            walk([*path, v])

    for n in nodes:
        walk([n])
    longest = max(map(len, paths))
    return min(p for p in paths if len(p) == longest)


def test_longest_path_matches_brute_force_on_random_dags() -> None:
    """The greedy walk equals the smallest of all longest paths, found by brute force,
    on small random DAGs with shuffled node and edge insertion order."""
    import random

    from prosedag.engine import Graph

    rng = random.Random(21)
    pool = ["a", "b", "c", "d", "B", "a1", "a-b", "z", "@x:1", "@x:10", "@x:2"]
    for _ in range(200):
        nodes = rng.sample(pool, rng.randint(1, 7))
        edges = [
            (u, v)
            for i, u in enumerate(nodes)
            for v in nodes[i + 1 :]
            if rng.random() < 0.4
        ]
        expected = _brute_force_longest_path(nodes, edges)
        for _ in range(2):
            rng.shuffle(edges)
            dag = Graph()
            for n in rng.sample(nodes, len(nodes)):
                dag.add_node(n)
            for u, v in edges:
                dag.add_edge(u, v, "supports")
            assert dag.longest_path() == expected, (nodes, edges)
