"""Parser contract tests for ProseDAG (specification.md).

Pins all formal behavioral contracts:
- F1 [node-declaration] to F6 [cross-boundary-edge] & AST Matching
- S1 [canonical-id] to S3 [alias-resolution]: ID Construction, slugify-capped(64), and Alias indexing
- S4 [header-grammar], S6 [citation-grammar], S7 [edge-block-grammar]: grammars, delimiters, softbreaks, and inline code handling
- S8 [scope-stack] & S9 [supersession]: ScopeStack, SECTION_LEAD lifecycle, and the Explicit Supersession Rule
- S11 [config-contract] Configuration Contract & S13 [containment-precedence] Precedence Rules
- S10 [hierarchy-dag-separation]: Structural Index (parent_id, children_ids) vs Causal Edges
- X1 [single-document-example]: Worked Examples (storage.md end-to-end)
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import pickle  # noqa: S403
import textwrap
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from prosedag.ir import (
    DuplicateNodeError,
    GraphIR,
    bind_targets,
    build_resolver,
    merge,
    validate_workspace,
)
from prosedag.parsers import markdown_parser
from prosedag.parsers.markdown_parser import (
    _BUNDLED_DEFAULTS,
    ConfigError,
    load_config,
    parse,
    slugify_capped,
)

# ---------------------------------------------------------------------------
# Standard Test Configuration conforming strictly to S11 [config-contract] schema
# ---------------------------------------------------------------------------

_TEST_CONFIG: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "types": [
        "Goal",
        "Claim",
        "Decision",
        "Risk",
        "Constraint",
        "Evidence",
        "Requirement",
        "Question",
        "Sub-question",
    ],
    "qualifiers": {"Sub-question": ["Empirical", "Formal", "Conceptual"]},
    "relations": [
        "supports",
        "refutes",
        "depends_on",
        "implements",
        "mitigates",
        "threatens",
        "satisfies",
        "resolves",
        "qualifies",
        "contains",
    ],
    "containment_defaults": [
        {"parent": "Goal", "child": "Decision", "relation": "realized_by"},
        {"parent": "Goal", "child": "Claim", "relation": "supported_by"},
        {"parent": "Decision", "child": "Risk", "relation": "threatened_by"},
        {"parent": "Decision", "child": "Evidence", "relation": "supported_by"},
        {"parent": "Decision", "child": "Constraint", "relation": "constrained_by"},
        {"parent": "Claim", "child": "Evidence", "relation": "supported_by"},
        {"parent": "*", "child": "*", "relation": "contains"},
    ],
}


def _parse_doc(
    text: str, tmp_path: Path, config: dict[str, Any] = _TEST_CONFIG
) -> GraphIR:
    doc = tmp_path / "test_doc.md"
    doc.write_text(textwrap.dedent(text), encoding="utf-8")
    return parse(str(doc), config=config)


# ===========================================================================
# 1. Heading Scoping & Section Boundaries (F1 [node-declaration] to F6 [cross-boundary-edge], S8 [scope-stack] walkthrough)
# ===========================================================================


def test_untyped_headings_produce_no_nodes(tmp_path: Path) -> None:
    """Untyped headings are structural scope delimiters, not graph nodes."""
    ir = _parse_doc(
        """\
        # Top Heading
        ## Sub Heading
        Some ordinary text.
    """,
        tmp_path,
    )
    assert not ir.nodes, "Untyped headings must not create content nodes"
    assert not ir.attrs, "Untyped headings must not create node attributes"


def test_typed_heading_emits_node(tmp_path: Path) -> None:
    """A heading starting with a valid strong declaration emits a Node (F1 [node-declaration])."""
    ir = _parse_doc(
        """\
        ## **Goal (Latency SLA):** System response must remain under 200ms.
    """,
        tmp_path,
    )
    nid = "@goal:latency-sla"
    assert nid in ir.nodes
    assert ir.attrs[nid].type == "Goal"
    assert ir.attrs[nid].topic == "Latency SLA"


def test_untyped_heading_severs_cross_edge_fallback_scope(tmp_path: Path) -> None:
    """S8 [scope-stack]: an untyped heading closes the scopes it ends, and a citation's
    source is only an enclosing node (EC2 [nested-typed-citation], fallback-scope), so
    the edge after it never sources from the closed Core Engine lead."""
    ir = _parse_doc(
        """\
        **Decision (Core Engine):** Primary engine choice.

        # Appendix / Untyped Heading

        > [edge: implements] -> specs/core.md#@req:zero-copy
    """,
        tmp_path,
    )
    # The cross-boundary edge following the untyped heading has no active source node
    # so it falls back to document root, never incorrectly sourcing from Core Engine
    assert any(v == "specs/core.md#@req:zero-copy" for _, v, _ in ir.edges)
    assert not any(
        u == "@decision:core-engine" and v == "specs/core.md#@req:zero-copy"
        for u, v, _ in ir.edges
    )


# ===========================================================================
# 2. Node Declarations, Qualifiers, Aliases & Delimiters (Forms F1 [node-declaration] & F2 [qualified-declaration], S4 [header-grammar])
# ===========================================================================


def test_node_declaration_basic(tmp_path: Path) -> None:
    """F1 [node-declaration]: Canonical ID construction and attribute population."""
    ir = _parse_doc(
        """\
        **Claim (Throughput SLA):** Sustained 100k writes/sec.
    """,
        tmp_path,
    )
    nid = "@claim:throughput-sla"
    assert nid in ir.nodes
    attr = ir.attrs[nid]
    assert attr.type == "Claim"
    assert attr.topic == "Throughput SLA"
    assert attr.qualifier is None


def test_qualified_node_declaration_stores_qualifier(tmp_path: Path) -> None:
    """F2 [qualified-declaration]: Qualifier in brackets stores directly in NodeAttr.qualifier."""
    ir = _parse_doc(
        """\
        **Sub-question [Empirical] (Hit Rate):** What is the p99 cache hit rate?
    """,
        tmp_path,
    )
    nid = "@sub-question:hit-rate"
    assert nid in ir.nodes
    attr = ir.attrs[nid]
    assert attr.type == "Sub-question"
    assert attr.qualifier == "Empirical"
    assert attr.topic == "Hit Rate"


def test_node_alias_registration_and_symbol_table(tmp_path: Path) -> None:
    """S3 [alias-resolution]: Aliases [@Alias] are stored in ir.attrs and resolve in symbol table."""
    ir = _parse_doc(
        """\
        **Decision (Store Engine) [@DEC-01]:** We select LMDB.
    """,
        tmp_path,
    )
    nid = "@decision:store-engine"
    assert nid in ir.nodes
    assert "@DEC-01" in ir.attrs[nid].aliases
    assert ir.attrs["@DEC-01"] == ir.attrs[nid]


def _cpu_time_per_call(run: Callable[[], object]) -> float:
    """CPU seconds per call of run: the fastest of up to three readings, each of as many
    calls as take 0.05 s or more, so a fast call does not read 0.0 (P5-70).

    CPU time, not wall clock, so time the process is preempted does not count (P5-66).
    A reading of half a second or more is not repeated.
    """
    best = float("inf")
    for _ in range(3):
        calls, start = 0, time.process_time()
        while (elapsed := time.process_time() - start) < 0.05 or not calls:
            run()
            calls += 1
        best = min(best, elapsed / calls)
        if elapsed >= 0.5:
            break
    return best


def test_cpu_time_per_call_reads_a_fast_call_on_a_coarse_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P5-70): on a clock that ticks every 1/64 s, as a Windows CPU clock does,
    one 2 ms call can read 0.0, and a ratio of two such readings divides by zero."""
    spent = 0.0

    def call() -> None:
        nonlocal spent
        spent += 0.002

    monkeypatch.setattr(time, "process_time", lambda: int(spent * 64) / 64)
    assert 0.0015 < _cpu_time_per_call(call) < 0.003


def test_header_with_long_alias_tag_run_parses_in_linear_time(tmp_path: Path) -> None:
    """P4-25: a run of alias tags not at the header's end is scanned once, not from every start.

    Sixteen times the tags take 14-19 times the CPU time with the fix and 118-151
    times before it (P5-67, measured idle and under load); the bound sits between.
    """
    small, big = tmp_path / "small.md", tmp_path / "big.md"
    for path, n in ((small, 300), (big, 4800)):
        path.write_text("**Decision (" + " [@a]" * n + " x:** y.\n", encoding="utf-8")
    assert parse(str(small), _TEST_CONFIG).nodes == set()
    ratio = _cpu_time_per_call(lambda: parse(str(big), _TEST_CONFIG)) / _cpu_time_per_call(
        lambda: parse(str(small), _TEST_CONFIG)
    )
    assert ratio < 40


def test_colon_outside_strong_parses_node(tmp_path: Path) -> None:
    """S4 [header-grammar] AST Step 2: Colon immediately adjacent as sibling text parses correctly."""
    ir = _parse_doc(
        """\
        **Decision (Storage Engine)**: Colon is outside strong delimiters.
    """,
        tmp_path,
    )
    nid = "@decision:storage-engine"
    assert nid in ir.nodes
    assert ir.attrs[nid].topic == "Storage Engine"


def test_no_colon_treated_as_ordinary_prose(tmp_path: Path) -> None:
    """S4 [header-grammar] AST Step 2: Missing colon halts parsing; treated as ordinary emphasis."""
    ir = _parse_doc(
        """\
        **Decision (Storage Engine)** Body without colon delimiter.
    """,
        tmp_path,
    )
    assert len(ir.nodes) == 0


def test_unknown_type_treated_as_prose(tmp_path: Path) -> None:
    """S4 [header-grammar] Core Compiler Pass: Non-configured types are ignored without error."""
    ir = _parse_doc(
        """\
        **Proposal (Storage Engine):** Not in configured types.
    """,
        tmp_path,
    )
    assert len(ir.nodes) == 0


def test_nested_parentheses_in_topic(tmp_path: Path) -> None:
    """S4 [header-grammar]: Balanced-parentheses scanner handles nested parens in topics."""
    ir = _parse_doc(
        """\
        **Decision (Eviction Policy (LRU)):** Use LRU algorithm.
    """,
        tmp_path,
    )
    nid = "@decision:eviction-policy-lru"
    assert nid in ir.nodes
    assert ir.attrs[nid].topic == "Eviction Policy (LRU)"


@pytest.mark.parametrize(
    "header",
    [
        "**Decision ( ):** z.",
        "**Decision (a(b):** z.",
        "**Decision (a) b):** z.",
        "**Decision (a)(b):** z.",
    ],
    ids=["blank", "unbalanced-open", "unbalanced-close", "two-groups"],
)
def test_malformed_topic_declares_no_node(tmp_path: Path, header: str) -> None:
    """Regression (P3-35, topic-grammar): TopicName is balanced and not blank."""
    doc = tmp_path / "t.md"
    doc.write_text(header + "\n", encoding="utf-8")
    assert parse(str(doc), _TEST_CONFIG).nodes == set()


@pytest.mark.parametrize(
    "header",
    ["**Claim\n(A):** a.", "**Claim\\\n(A):** a.", "**Claim  \n(A):** a."],
    ids=["softbreak", "hardbreak-backslash", "hardbreak-spaces"],
)
def test_line_break_in_header_reads_as_one_space(tmp_path: Path, header: str) -> None:
    """Regression (P3-29, S4 [header-grammar] softbreak normalization): a hard break is one space too."""
    doc = tmp_path / "t.md"
    doc.write_text(header + "\n", encoding="utf-8")
    ir = parse(str(doc), _TEST_CONFIG)
    assert ir.nodes == {"@claim:a"}


@pytest.mark.parametrize(
    "body",
    ["one\ntwo.", "one  \ntwo.", "one\\\ntwo."],
    ids=["softbreak", "hardbreak-spaces", "hardbreak-backslash"],
)
@pytest.mark.parametrize("item", [False, True], ids=["paragraph", "list-item"])
def test_line_break_in_body_reads_as_one_space(tmp_path: Path, body: str, item: bool) -> None:
    """Regression (P4-13): a line break in a declaration's body is one space, as in the header."""
    text = f"**Claim (A):** {body}"
    doc = tmp_path / "t.md"
    doc.write_text(("- " + text.replace("\n", "\n  ") if item else text) + "\n", encoding="utf-8")
    assert parse(str(doc), _TEST_CONFIG).attrs["@claim:a"].lead_sentence == "one two."


def test_lead_sentence_spans_a_line_break(tmp_path: Path) -> None:
    """Regression (P4-13): a lead sentence, and a citation in it, may wrap across lines."""

    def leads(text: str) -> dict[str, str]:
        doc = tmp_path / "t.md"
        doc.write_text(text, encoding="utf-8")
        return {nid: a.lead_sentence for nid, a in parse(str(doc), _TEST_CONFIG).attrs.items()}

    assert leads(
        "**Claim (A):** first line\nends here. Second sentence.\n\n**Claim (B):**\n\n"
        "**Claim (C):** one line. Second.\n"
    ) == {"@claim:a": "first line ends here.", "@claim:b": "B", "@claim:c": "one line."}
    wrapped = leads("**Claim (A):** a\n[-> @claim:b\n(supports)] rest. More.\n\n**Claim (B):** b.\n")
    one_line = leads("**Claim (A):** a [-> @claim:b (supports)] rest. More.\n\n**Claim (B):** b.\n")
    assert wrapped == one_line
    assert "->" not in wrapped["@claim:a"]
    adr = parse(str(Path(__file__).parent.parent / "samples" / "adr.md"))
    lead = " ".join(a.lead_sentence for a in adr.attrs.values())
    assert "latency must remain" in lead and "Redis for" in lead


def test_lead_sentence_reads_a_run_of_spaces_as_one(tmp_path: Path) -> None:
    """Regression (P5-38): a hard break's space and a removed citation leave no run of
    spaces in the lead sentence; the topic keeps its run (P3-29)."""

    def attr(text: str, nid: str = "@claim:a") -> tuple[str, str]:
        doc = tmp_path / "t.md"
        doc.write_text(text, encoding="utf-8")
        a = parse(str(doc), _TEST_CONFIG).attrs[nid]
        return a.lead_sentence, a.topic

    assert attr("**Claim (A):** one \\\ntwo.\n") == ("one two.", "A")
    assert attr("- **Claim (A):** one \\\n  two.\n") == ("one two.", "A")
    assert attr("**Claim (A):** x [-> @claim:a (supports)] y.\n") == ("x y.", "A")
    assert attr("**Claim (A):** a  b.\n") == ("a b.", "A")
    assert attr("**Claim (A):** a [-> @claim:a]  [→ @claim:a] b.\n") == ("a b.", "A")
    assert attr("**Claim (One \\\nTwo):**\n", "@claim:one-two")[1] == "One  Two"


def test_codespan_inside_strong_extracts_payload(tmp_path: Path) -> None:
    """FR6 [code-fence-isolation] Isolation Rule 3: Inline backticks in header preserve technical text."""
    ir = _parse_doc(
        """\
        **Decision (`LMDB` Engine):** Directly maps virtual memory.
    """,
        tmp_path,
    )
    nid = "@decision:lmdb-engine"
    assert nid in ir.nodes
    assert ir.attrs[nid].topic == "LMDB Engine"


def test_backtick_at_toplevel_is_inert(tmp_path: Path) -> None:
    """FR6 [code-fence-isolation] Isolation Rule 2: Top-level backtick spans cannot trigger node declarations."""
    ir = _parse_doc(
        """\
        `**Decision (Should Not Parse):** Backtick-wrapped code block`
    """,
        tmp_path,
    )
    assert len(ir.nodes) == 0


# ===========================================================================
# 3. Compound Citations (Forms F4 [untyped-citation] & F5 [typed-citation], S6 [citation-grammar])
# ===========================================================================


def test_untyped_citation_is_soft_reference_only(tmp_path: Path) -> None:
    """F4 [untyped-citation] & S14 [immutable-syntax]: Untyped citation [-> @target] adds to refs with ZERO edges."""
    ir = _parse_doc(
        """\
        **Evidence (Telemetry):** Telemetry verified in [-> @benchmark-telemetry].
    """,
        tmp_path,
    )
    assert "@benchmark-telemetry" in ir.refs
    assert not any(v == "@benchmark-telemetry" for _, v, _ in ir.edges)


def test_typed_citation_emits_dependency_edge(tmp_path: Path) -> None:
    """F5 [typed-citation]: Typed citation emits directed edge and records in refs."""
    ir = _parse_doc(
        """\
        **Decision (Storage Engine):** Primary storage choice.

        **Claim (Read SLA):** Guarantees [-> @decision:storage-engine (depends_on)].
    """,
        tmp_path,
    )
    assert ("@claim:read-sla", "@decision:storage-engine", "depends_on") in ir.edges
    assert "@decision:storage-engine" in ir.refs


def test_typed_citation_resolves_declared_alias(tmp_path: Path) -> None:
    """S3 [alias-resolution]: Citations targeting declared aliases resolve to canonical ID.

    The parser emits the alias as written; the workspace resolver binds it
    (D3, H4 item 8), so a citation of an alias another file also declares
    binds to neither node.
    """
    ir = _parse_doc(
        """\
        **Decision (Storage Engine Choice) [@DEC-01]:** Core decision.

        **Claim (Read SLA):** Builds upon [-> @DEC-01 (depends_on)].
    """,
        tmp_path,
    )
    assert ("@claim:read-sla", "@DEC-01", "depends_on") in ir.edges
    ir = bind_targets(ir)
    # The compiled edge must target the canonical ID, not the alias string
    assert (
        "@claim:read-sla",
        "@decision:storage-engine-choice",
        "depends_on",
    ) in ir.edges


def test_multi_target_and_mixed_relations(tmp_path: Path) -> None:
    """Grammar S6 [citation-grammar]: Comma-separated shared relations and semicolon clauses."""
    ir = _parse_doc(
        """\
        **Decision (Choice):** Core choice.

        **Claim (Eval):** Analysis [-> @t1, @t2 (supports); @t3 (refutes)].
    """,
        tmp_path,
    )
    assert ("@claim:eval", "@t1", "supports") in ir.edges
    assert ("@claim:eval", "@t2", "supports") in ir.edges
    assert ("@claim:eval", "@t3", "refutes") in ir.edges


def test_citation_arrows_accept_ascii_and_unicode(tmp_path: Path) -> None:
    """F4 [untyped-citation] and F5 [typed-citation] accept either ASCII '->' or Unicode '→'."""
    ir = _parse_doc(
        """\
        **Claim (C1):** First claim.

        **Claim (C2):** Reference [-> @claim:c1 (supports)].

        **Claim (C3):** Reference [→ @claim:c1 (supports)].
    """,
        tmp_path,
    )
    assert ("@claim:c2", "@claim:c1", "supports") in ir.edges
    assert ("@claim:c3", "@claim:c1", "supports") in ir.edges


# ===========================================================================
# 4. Cross-Boundary Edge Blocks (F6 [cross-boundary-edge], S7 [edge-block-grammar])
# ===========================================================================


def test_cross_boundary_edge_blockquote(tmp_path: Path) -> None:
    """F6 [cross-boundary-edge]: Blockquote cross-edge block emits edge from active node in scope."""
    ir = _parse_doc(
        """\
        **Decision (Raft Consensus):** Core coordination layer.

        > [edge: implements] -> specs/governance.md#@AUD-01
    """,
        tmp_path,
    )
    expected = ("@decision:raft-consensus", "specs/governance.md#@AUD-01", "implements")
    assert expected in ir.edges


def test_callout_alerts_are_ignored(tmp_path: Path) -> None:
    """FR5 [markdown-pattern-collision] & EC7 [alert-in-blockquote]: Markdown alert callouts like [!NOTE] emit no edges or nodes."""
    ir = _parse_doc(
        """\
        > [!NOTE]
        > This is an informative callout, not a ProseDAG node or edge.
    """,
        tmp_path,
    )
    assert len(ir.nodes) == 0
    assert len(ir.edges) == 0


# ===========================================================================
# 5. AST ScopeStack, Containment & Supersession (S8 [scope-stack], S9 [supersession])
# ===========================================================================


def test_nested_list_item_containment_and_structural_index(tmp_path: Path) -> None:
    """F3 [containment-edge] & S15 [data-model]: Nested list item infers containment edge and populates parent_id."""
    ir = _parse_doc(
        """\
        * **Decision (Primary Storage):** Storage choice.
          * **Risk (Memory Preallocation):** May exhaust virtual address space.
    """,
        tmp_path,
    )
    p_nid = "@decision:primary-storage"
    c_nid = "@risk:memory-preallocation"

    assert p_nid in ir.nodes
    assert c_nid in ir.nodes

    # Containment edge emitted according to containment_defaults (Decision -> Risk: threatened_by)
    assert (p_nid, c_nid, "threatened_by") in ir.edges

    # Structural index populated (S15 [data-model])
    assert ir.attrs[c_nid].parent_id == p_nid
    assert c_nid in ir.attrs[p_nid].children_ids


def test_sibling_paragraph_scoping_section_lead(tmp_path: Path) -> None:
    """S8 [scope-stack] walkthrough: sibling paragraphs share parent heading; list attaches to immediately preceding lead."""
    ir = _parse_doc(
        """\
        ## **Goal (Latency):** System SLA.

        **Decision (Cache):** Cache in memory.

        **Claim (Eviction):** Negligible overhead.

        * **Risk (Memory):** Exhaustion risk.
    """,
        tmp_path,
    )
    # Goal is parent of Decision and Claim
    assert ir.attrs["@decision:cache"].parent_id == "@goal:latency"
    assert ir.attrs["@claim:eviction"].parent_id == "@goal:latency"
    # Risk attaches to immediately preceding paragraph node Claim
    assert ir.attrs["@risk:memory"].parent_id == "@claim:eviction"


def test_explicit_supersession_rule_prevents_2_cycles(tmp_path: Path) -> None:
    """S9 [supersession]: Child citing parent suppresses reciprocal candidate containment edge."""
    ir = _parse_doc(
        """\
        **Decision (Storage Engine Choice) [@DEC-01]:** Core selection.

        * **Risk (Virtual Memory Exhaustion):** Exhausts 32-bit addresses.
          [-> @DEC-01 (threatens)]
    """,
        tmp_path,
    )
    p_nid = "@decision:storage-engine-choice"
    c_nid = "@risk:virtual-memory-exhaustion"
    ir = bind_targets(ir)  # binds the @DEC-01 alias (D3)

    # Explicit edge is emitted
    assert (c_nid, p_nid, "threatens") in ir.edges

    # Implicit candidate containment (p_nid -> c_nid) must be SUPPRESSED by supersession rule
    containment_edges = [(u, v) for u, v, _ in ir.edges if u == p_nid and v == c_nid]
    assert containment_edges == [], (
        "Implicit containment edge was not suppressed by reciprocal citation"
    )

    # Structural hierarchy is preserved despite edge suppression (S15 [data-model])
    assert ir.attrs[c_nid].parent_id == p_nid
    assert c_nid in ir.attrs[p_nid].children_ids


# ===========================================================================
# 6. ID Construction & Slugify Invariants (S1 [canonical-id])
# ===========================================================================


def test_slugify_capped_word_boundary() -> None:
    """S1 [canonical-id] Algorithm: Word boundary truncation at index >= 32 when length > 64."""
    long_text = "alpha-beta-gamma-delta-epsilon-zeta-eta-theta-iota-kappa-lambda-mu"
    slug = slugify_capped(long_text, 64)
    assert len(slug) <= 64
    assert slug == "alpha-beta-gamma-delta-epsilon-zeta-eta-theta-iota-kappa-lambda"
    assert not slug.endswith("-")


def test_slugify_capped_strict_truncation_when_no_boundary() -> None:
    """S1 [canonical-id] Algorithm: Strict truncation at 64 when no hyphen exists at index >= 32."""
    unbroken = "a" * 31 + "-" + "b" * 40
    slug = slugify_capped(unbroken, 64)
    assert len(slug) == 64


def test_slugify_capped_non_latin_and_symbols_deterministic_digest() -> None:
    """S1 [canonical-id] Step 4: Non-Latin and symbol topics produce deterministic 'u-' SHA-256 slugs."""
    slug_cjk1 = slugify_capped("ストレージ構成", 64)
    slug_cjk2 = slugify_capped("キャッシュ設計", 64)
    assert slug_cjk1.startswith("u-")
    assert slug_cjk2.startswith("u-")
    assert slug_cjk1 != slug_cjk2

    slug_sym1 = slugify_capped("+++", 64)
    slug_sym2 = slugify_capped(">>>", 64)
    assert slug_sym1.startswith("u-")
    assert slug_sym2.startswith("u-")
    assert slug_sym1 != slug_sym2


# ===========================================================================
# 7. End-to-End Specification Worked Example (X1 [single-document-example] storage.md)
# ===========================================================================


def test_storage_md_worked_example_end_to_end(tmp_path: Path) -> None:
    """Exact end-to-end execution of the specification's X1 [single-document-example] storage.md example."""
    storage_md = """\
        # Storage Engine Evaluation

        We are evaluating local embedded storage engines for the high-throughput ingest pipeline.

        **Decision (Storage Engine Choice) [@DEC-01]:** We select LMDB as the primary storage engine.

        * **Risk (Virtual Memory Exhaustion):** LMDB requires large virtual allocation.
          [-> @DEC-01 (threatens)]

        * **Evidence (Sustained Ingest Benchmarks):** Benchmark runs over 48 hours.
          Raw telemetry data in [-> @benchmark-telemetry].
          [-> @DEC-01 (supports)]

        * **Constraint (Zero Copy Requirement):** Storage engine reads must not copy buffer memory.
          [-> @DEC-01 (satisfies)]

        * **Risk (Disk Space Preallocation):** LMDB map size growth requires disk volume pre-allocation.

        **Claim (Read Latency SLA):** Read latency under peak ingest will remain below 1.5ms.
        [-> @constraint:zero-copy-requirement, @evidence:sustained-ingest-benchmarks (depends_on)]
    """
    ir = _parse_doc(storage_md, tmp_path)

    # 1. Verify Nodes
    expected_nodes = {
        "@decision:storage-engine-choice",
        "@risk:virtual-memory-exhaustion",
        "@evidence:sustained-ingest-benchmarks",
        "@constraint:zero-copy-requirement",
        "@risk:disk-space-preallocation",
        "@claim:read-latency-sla",
    }
    assert ir.nodes == expected_nodes

    # 2. Verify Structural Hierarchy (X1 [single-document-example] Output)
    p_id = "@decision:storage-engine-choice"
    assert ir.attrs[p_id].parent_id is None
    assert set(ir.attrs[p_id].children_ids) == {
        "@risk:virtual-memory-exhaustion",
        "@evidence:sustained-ingest-benchmarks",
        "@constraint:zero-copy-requirement",
        "@risk:disk-space-preallocation",
    }

    # 3. Verify Semantic Edges (X1 [single-document-example] Output), after alias binding (D3)
    ir = bind_targets(ir)
    expected_edges = {
        ("@risk:virtual-memory-exhaustion", p_id, "threatens"),
        ("@evidence:sustained-ingest-benchmarks", p_id, "supports"),
        ("@constraint:zero-copy-requirement", p_id, "satisfies"),
        (
            p_id,
            "@risk:disk-space-preallocation",
            "threatened_by",
        ),  # unsuperseded containment
        ("@claim:read-latency-sla", "@constraint:zero-copy-requirement", "depends_on"),
        (
            "@claim:read-latency-sla",
            "@evidence:sustained-ingest-benchmarks",
            "depends_on",
        ),
    }
    assert set(ir.edges) == expected_edges

    # 4. Verify Citation Index (X1 [single-document-example] Output)
    assert "@benchmark-telemetry" in ir.refs


# ===========================================================================
# 8. Config loading (H8)
# ===========================================================================


def test_explicit_missing_config_raises(tmp_path: Path) -> None:
    """Regression (H8): an explicit path never falls back to the defaults."""
    missing = tmp_path / "missing.json"
    with pytest.raises(ConfigError, match="config file not found") as exc:
        load_config(str(missing))
    assert str(missing) in str(exc.value)
    doc = tmp_path / "doc.md"
    doc.write_text("# Doc\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        parse(str(doc), str(missing))


def test_explicit_config_directory_or_empty_path_raises(tmp_path: Path) -> None:
    """R: Config errors: a directory says so; an empty path is named, not '.'."""
    with pytest.raises(ConfigError) as exc:
        load_config(str(tmp_path))
    assert str(exc.value) == f"config path is a directory, not a file: '{tmp_path}'"
    with pytest.raises(ConfigError) as exc:
        load_config("")
    assert str(exc.value) == "config file path is empty: ''"


def test_config_internal_error_is_not_reported_as_invalid_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R: Config errors: only read / JSON / shape errors become ConfigError."""
    config = tmp_path / "c.json"
    config.write_text("{}", encoding="utf-8")

    def broken(raw: Any, origin: str) -> dict[str, Any]:
        raise KeyError("internal bug")

    monkeypatch.setattr(markdown_parser, "_merge_file_config", broken)
    with pytest.raises(KeyError, match="internal bug"):
        load_config(str(config))


def test_explicit_config_not_utf8_raises(tmp_path: Path) -> None:
    config = tmp_path / "c.json"
    config.write_bytes(b'{"types": ["\xff"]}')
    with pytest.raises(ConfigError, match=f"^invalid config file '{config}': "):
        load_config(str(config))


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
def test_unreadable_config_file_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (P8-11, config-read-error): an OSError reading a config file says
    'cannot be read' with its strerror, as _explicit_config_path does, not 'invalid'."""
    monkeypatch.chdir(tmp_path)
    unread = tmp_path / "unread.json"
    unread.write_text("{}", encoding="utf-8")
    unread.chmod(0)
    try:
        with pytest.raises(ConfigError) as exc:
            load_config("unread.json")
    finally:
        unread.chmod(0o644)
    assert str(exc.value) == "config file cannot be read: 'unread.json': Permission denied"


def test_config_read_error_without_strerror_writes_its_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression (P9-7, config-read-error): an OSError with no strerror writes its
    text in 'cannot be read', not 'None', explicit or discovered, read or stat."""
    monkeypatch.chdir(tmp_path)
    for name in ("ok.json", "graph_config.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    real_read_text, real_stat = Path.read_text, Path.stat

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        if str(self) in ("ok.json", "graph_config.json"):
            raise OSError("boom")
        return real_read_text(self, *args, **kwargs)

    def stat(self: Path, *args: Any, **kwargs: Any) -> os.stat_result:
        if str(self) in ("ok.json", "graph_config.json"):
            raise OSError("weird")
        return real_stat(self, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", read_text)
        with pytest.raises(ConfigError) as exc:
            load_config("ok.json")
        assert str(exc.value) == "config file cannot be read: 'ok.json': boom"
        capsys.readouterr()
        load_config()
        assert capsys.readouterr().err == (
            "Warning: graph_config.json: config file cannot be read: "
            "'graph_config.json': boom\n"
        )
    with monkeypatch.context() as m:
        m.setattr(Path, "stat", stat)
        with pytest.raises(ConfigError) as exc:
            load_config("ok.json")
        assert str(exc.value) == "config file cannot be read: 'ok.json': weird"
        load_config()
        assert capsys.readouterr().err == (
            "Warning: graph_config.json: config file cannot be read: "
            "'graph_config.json': weird\n"
        )


def test_dict_config_merges_qualifiers_like_a_file(tmp_path: Path) -> None:
    """Medium / low: load_config(dict) deep-merges qualifiers, as a file config does."""
    user = {"qualifiers": {"Requirement": ["X"]}}
    path = tmp_path / "c.json"
    path.write_text(json.dumps(user), encoding="utf-8")
    from_dict = load_config(user)["qualifiers"]
    assert from_dict == load_config(str(path))["qualifiers"]
    assert from_dict["Requirement"] == ["X"]
    for type_name in _BUNDLED_DEFAULTS["qualifiers"]:
        assert type_name in from_dict


@pytest.mark.parametrize("text", ['{"qualifiers": ', '{"edges": 5}'])
def test_explicit_invalid_config_raises(tmp_path: Path, text: str) -> None:
    """Regression (H8): bad JSON or bad shape is an error, not a warning."""
    config = tmp_path / "bad.json"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid config file") as exc:
        load_config(str(config))
    assert str(config) in str(exc.value)
    assert isinstance(exc.value, ValueError)


_BAD_SHAPES = {
    "not-object": ("[]", "top level must be an object, not list"),
    "string": ('"Claim"', "top level must be an object, not str"),
    "types": ('{"types": "Claim"}', "'types' must be a list of strings"),
    "relations": ('{"relations": [1]}', "'relations' must be a list of strings"),
    "qualifiers": ('{"qualifiers": {"Claim": "X"}}', "'qualifiers' must be an object"),
    "containment": (
        '{"containment_defaults": [{"parent": "*", "child": "*"}]}',
        "'containment_defaults' must be a list of objects",
    ),
    "schema": ('{"$schema": 1}', "'$schema' must be a string"),
}
_LEGACY_KEYS = {
    "node_types": "use 'types'",  # retired-term-ok: rejected legacy key
    "qualified_node_types": "use 'types'",  # retired-term-ok: rejected legacy key
    "edges": "use 'containment_defaults'",
    "identity": "remove it",
    "default_citation_relation": "remove it",
}


def test_workspace_root_is_an_unknown_key(tmp_path: Path) -> None:
    """P5-18 (workspace-root-unused): no code reads 'workspace_root', so it is not a
    default and any value loads, ignored, from a dict or a file, like any unknown key."""
    assert "workspace_root" not in load_config({})
    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n")
    expected = parse(str(doc), {}).to_json()
    for value in (".", "/no/such/dir", ["."], 5):
        config = tmp_path / "w.json"
        config.write_text(json.dumps({"workspace_root": value}), encoding="utf-8")
        for source in ({"workspace_root": value}, str(config)):
            assert load_config(source) == {**load_config({}), "workspace_root": value}
            assert parse(str(doc), source).to_json() == expected


@pytest.mark.parametrize("name", list(_BAD_SHAPES))
def test_config_with_wrong_shape_raises(tmp_path: Path, name: str) -> None:
    """config-json-shape: a non-object or a known key of the wrong type is a ConfigError."""
    text, message = _BAD_SHAPES[name]
    config = tmp_path / "bad.json"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(str(config))
    assert str(exc.value).startswith(f"invalid config file '{config}': {message}")
    raw = json.loads(text)
    if isinstance(raw, dict):  # the same check for a dict passed in
        with pytest.raises(ConfigError) as exc:
            load_config(raw)
        assert str(exc.value).startswith(f"invalid config: {message}")


@pytest.mark.parametrize("key", list(_LEGACY_KEYS))
def test_config_with_legacy_key_raises(tmp_path: Path, key: str) -> None:
    """P2-23 (legacy-config-keys): a legacy key is an error naming its replacement."""
    config = tmp_path / "legacy.json"
    config.write_text(json.dumps({key: ["Claim"]}), encoding="utf-8")
    expected = f"invalid config file '{config}': legacy key '{key}' is not supported; "
    with pytest.raises(ConfigError) as exc:
        load_config(str(config))
    assert str(exc.value) == expected + _LEGACY_KEYS[key]
    with pytest.raises(ConfigError, match=f"legacy key '{key}'"):
        load_config({key: ["Claim"]})


def test_unknown_config_keys_are_ignored() -> None:
    """Only the S11 keys and the legacy keys are checked; other keys pass through."""
    assert load_config({"x-note": 1})["x-note"] == 1


def test_discovered_config_with_bad_shape_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """config-json-shape: discovery validates too, and keeps warning and falling back."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text('{"edges": {}}', encoding="utf-8")
    cfg = load_config()
    err = capsys.readouterr().err
    assert err.startswith("Warning: graph_config.json: ")
    assert "legacy key 'edges'" in err
    packaged = Path(markdown_parser.__file__).parent / "graph_config.json"
    assert cfg == load_config(str(packaged))


def test_discovered_invalid_config_still_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Discovery mode (no path given) keeps the warn-and-continue behaviour."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text('{"types": ', encoding="utf-8")
    cfg = load_config()
    assert "Warning: graph_config.json:" in capsys.readouterr().err
    # Next candidate: the packaged config, not an error.
    packaged = Path(markdown_parser.__file__).parent / "graph_config.json"
    assert cfg == load_config(str(packaged))
    # config-defaults-source: the packaged config and the defaults hold the same data.
    assert cfg == _BUNDLED_DEFAULTS


_PACKAGED_CONFIG = Path(markdown_parser.__file__).parent / "graph_config.json"


def test_bundled_defaults_are_the_packaged_config() -> None:
    """P4-54 (config-defaults-source): _BUNDLED_DEFAULTS holds the packaged config's data."""
    assert _BUNDLED_DEFAULTS == json.loads(_PACKAGED_CONFIG.read_text(encoding="utf-8"))


def test_config_omitting_a_key_takes_the_packaged_value(tmp_path: Path) -> None:
    """P4-54 (config-defaults-source): a dict or file is overlaid on the packaged
    config; 'relations' stays open when omitted, 'qualifiers' merge per type."""
    packaged = json.loads(_PACKAGED_CONFIG.read_text(encoding="utf-8"))
    open_vocabulary = {k: v for k, v in packaged.items() if k != "relations"}
    cases: list[tuple[dict[str, Any], dict[str, Any]]] = [
        ({}, open_vocabulary),
        ({"relations": ["supports"]}, {**packaged, "relations": ["supports"]}),
        ({"types": ["Claim"]}, {**open_vocabulary, "types": ["Claim"]}),
        (
            {"qualifiers": {"Requirement": ["X"]}},
            {
                **open_vocabulary,
                "qualifiers": {**packaged["qualifiers"], "Requirement": ["X"]},
            },
        ),
    ]
    for user, expected in cases:
        assert load_config(user) == expected, user
        path = tmp_path / "c.json"
        path.write_text(json.dumps(user), encoding="utf-8")
        assert load_config(str(path)) == expected, user


def _nested_dict(depth: int) -> dict[str, Any]:
    root: dict[str, Any] = {}
    node = root
    for _ in range(depth):
        node["k"] = {}
        node = node["k"]
    return root


_DEEP_LIST = "[" * 600 + "]" * 600
_UNCOPYABLE_CONFIGS = {
    "unknown-key": '{"x": ' + _DEEP_LIST + "}",
    "containment-rule-key": (
        '{"containment_defaults": [{"parent": "*", "child": "*", '
        '"relation": "contains", "x": ' + _DEEP_LIST + "}]}"
    ),
}


def test_config_too_deep_to_copy_is_a_config_error(tmp_path: Path) -> None:
    """P4-2: a config json.loads accepts but deepcopy cannot copy is a ConfigError
    from load_config, parse, lint and lint_text, never a RecursionError."""
    from prosedag.linter import lint, lint_text

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    sources: list[Any] = [_nested_dict(5000)]
    for name, text in _UNCOPYABLE_CONFIGS.items():
        path = tmp_path / f"{name}.json"
        path.write_text(text, encoding="utf-8")
        sources += [json.loads(text), str(path)]
    calls: list[Callable[[Any], object]] = [
        load_config,
        lambda c: parse(str(doc), c),
        lambda c: lint(str(doc), c),
        lambda c: lint_text("**Claim (A):** a.\n", c),
    ]
    for source in sources:
        for call in calls:
            with pytest.raises(ConfigError, match="nested too deeply"):
                call(source)


def _at_depth(frames: int, call: Callable[[], object]) -> object:
    """*call*() run *frames* stack frames deeper than the caller."""
    return call() if frames == 0 else _at_depth(frames - 1, call)


def _loads(source: Any) -> bool:
    try:
        load_config(source)
    except ConfigError:
        return False
    return True


def test_config_nesting_limit_does_not_depend_on_stack_depth(tmp_path: Path) -> None:
    """P5-30: whether a config loads does not depend on the caller's stack depth, so
    the CLI's commands, which load it at different depths, agree."""
    config = tmp_path / "c.json"
    for n in range(10, 800, 10):
        config.write_text('{"x": ' + "[" * n + "]" * n + "}", encoding="utf-8")
        assert _loads(str(config)) == _at_depth(400, lambda: _loads(str(config))), n


def test_shared_value_counts_at_its_deepest_path_and_a_cycle_is_too_deep() -> None:
    """P6-12, config-cycle: the depth of a shared value does not depend on the key
    order, and a config that holds a cycle has no finite depth."""
    shallow: list[Any] = []
    for _ in range(59):
        shallow = [shallow]
    deep = shallow
    for _ in range(48):
        deep = [deep]
    for config in ({"a": shallow, "b": deep}, {"b": deep, "a": shallow}):
        with pytest.raises(ConfigError, match="nested too deeply"):
            load_config(config)
    assert load_config({"a": shallow, "b": shallow, "c": [shallow]})["a"] == shallow
    cycle: dict[str, Any] = {}
    cycle["self"] = cycle
    with pytest.raises(ConfigError, match="nested too deeply"):
        load_config(cycle)


def test_loaded_config_is_not_validated_or_copied_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P5-30, P5-34: parse, lint and lint_text use a config load_config returned as it
    is: no second validation (a ConfigError naming no file) and no per-file copy."""
    from prosedag.linter import lint, lint_text

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n")
    config = tmp_path / "c.json"
    config.write_text('{"x": [[1]], "relations": ["supports"]}', encoding="utf-8")
    cfg = load_config(str(config))
    expected = (parse(str(doc), {"x": [[1]], "relations": ["supports"]}).to_json(),)

    def no_second_validation(raw: Any, origin: str) -> dict[str, Any]:
        raise AssertionError(f"validated again: {origin}")

    monkeypatch.setattr(markdown_parser, "_validate_config", no_second_validation)
    assert (parse(str(doc), cfg).to_json(),) == expected
    assert lint(str(doc), cfg) == []
    assert lint_text(doc.read_text(), cfg) == []


def test_changed_loaded_config_is_validated_again(tmp_path: Path) -> None:
    """P6-10, loaded-config-mutation: a top-level change of a load_config result clears
    its mark before dict's method runs, so parse, lint and lint_text validate it again
    at every call, and it reads like the same content in a plain dict."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")

    def outcome(config: dict[str, Any]) -> object:
        try:
            return (
                parse(str(doc), config).to_json(),
                lint(str(doc), config),
                lint_text(text, config),
            )
        except ConfigError as e:
            return str(e)

    def assign(c: dict[str, Any]) -> None:
        c["relations"] = ["supports"]

    def delete(c: dict[str, Any]) -> None:
        del c["types"]

    def merge(c: dict[str, Any]) -> None:
        before = c
        c |= {"x": 5}
        assert c is before

    changes: dict[str, Callable[[dict[str, Any]], object]] = {
        "__setitem__": assign,
        "__delitem__": delete,
        "pop": lambda c: c.pop("types"),
        "popitem": lambda c: c.popitem(),
        "clear": lambda c: c.clear(),
        "update": lambda c: c.update({"x": 5}),
        "setdefault": lambda c: c.setdefault("x", 5),
        "__ior__": merge,
    }
    for name, change in changes.items():
        cfg = load_config()
        change(cfg)
        for _ in range(2):  # the mark stays off: every call merges the defaults again
            assert markdown_parser._config_in_use(cfg) is not cfg, name
            assert outcome(cfg) == outcome(dict(cfg)), name

    def merge_halfway(c: dict[str, Any]) -> None:
        c |= [("types", 5), 1]  # type: ignore[list-item]

    halfway: dict[str, Callable[[dict[str, Any]], object]] = {
        "update": lambda c: c.update([("types", 5), 1]),  # type: ignore[list-item]
        "__ior__": merge_halfway,
    }
    for name, change in halfway.items():
        cfg = load_config()
        with pytest.raises(TypeError):
            change(cfg)
        assert cfg["types"] == 5, name
        with pytest.raises(ConfigError, match="'types' must be"):
            parse(str(doc), cfg)

    changed = load_config()
    changed["types"] = 5
    calls: list[Callable[[Any], object]] = [
        lambda c: parse(str(doc), c),
        lambda c: lint(str(doc), c),
        lambda c: lint_text(text, c),
    ]
    for made in (
        changed,
        copy.copy(changed),
        copy.deepcopy(changed),
        pickle.loads(pickle.dumps(changed)),  # noqa: S301
    ):
        for call in calls:
            with pytest.raises(ConfigError, match="'types' must be"):
                call(made)
    plain = load_config()
    for made in (dict(plain), plain.copy(), plain | {"x": 1}):
        assert type(made) is dict
    with pytest.raises(TypeError):
        plain.fromkeys(["types"], 5)


def test_unchanged_loaded_config_is_the_object_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P6-14, P5-34: parse, lint and lint_text make no copy of an unchanged load_config
    result, whole or per file: it is the object they use."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")
    cfg = load_config()

    def no_copy(value: Any, memo: Any = None) -> Any:
        raise AssertionError("copied")

    with monkeypatch.context() as patched:
        patched.setattr(copy, "deepcopy", no_copy)
        assert parse(str(doc), cfg).nodes == {"@claim:a", "@claim:b"}
        assert lint(str(doc), cfg) == []
        assert lint_text(text, cfg) == []
    assert markdown_parser._config_in_use(cfg) is cfg


def test_loaded_config_update_takes_a_self_keyword() -> None:
    """P7-24: update takes self positional-only, so a keyword named self is a key, as on
    a dict."""
    for expected, args, kwargs in (
        (1, (), {"self": 1}),
        (2, ({"self": 1},), {"self": 2}),
    ):
        cfg = load_config()
        plain = dict(cfg)
        assert cfg.update(*args, **kwargs) is None
        plain.update(*args, **kwargs)
        assert cfg["self"] == expected
        assert cfg == plain
        assert not cfg._validated  # type: ignore[attr-defined]


# Calls of _LoadedConfig's eight mutators, as (name, args, kwargs): normal ones and
# ones that fail on their arguments or halfway (loaded-config-dict-errors).
_MUTATOR_CALLS: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = [
    ("__setitem__", ("x", 1), {}),
    ("__setitem__", (), {"key": "x", "value": 1}),
    ("__setitem__", ("x",), {}),
    ("__setitem__", ("x", 1, 2), {}),
    ("__setitem__", ([], 1), {}),
    ("__delitem__", ("types",), {}),
    ("__delitem__", ("missing",), {}),
    ("__delitem__", (), {"key": "types"}),
    ("__delitem__", (), {}),
    ("pop", ("types",), {}),
    ("pop", ("missing",), {}),
    ("pop", ("missing", 1), {}),
    ("pop", ("types", 1), {}),
    ("pop", ("t",), {"default": 1}),
    ("pop", (), {"key": "types"}),
    ("pop", (), {}),
    ("pop", ("a", "b", "c"), {}),
    ("popitem", (), {}),
    ("popitem", (1,), {}),
    ("popitem", (), {"x": 1}),
    ("clear", (), {}),
    ("clear", (1,), {}),
    ("clear", (), {"x": 1}),
    ("update", ({"x": 5},), {}),
    ("update", ([("x", 5)],), {}),
    ("update", (), {"types": 5}),
    ("update", (), {"self": 1}),
    ("update", ({"self": 1},), {"self": 2}),
    ("update", ([("types", 5), 1],), {}),
    ("update", (5,), {}),
    ("update", ({}, {}), {}),
    ("setdefault", ("x", 5), {}),
    ("setdefault", ("x",), {}),
    ("setdefault", ("types", 5), {}),
    ("setdefault", ("x",), {"default": 5}),
    ("setdefault", (), {}),
    ("setdefault", ([], 5), {}),
    ("__ior__", ({"x": 5},), {}),
    ("__ior__", ([("x", 5)],), {}),
    ("__ior__", ([("types", 5), 1],), {}),
    ("__ior__", (), {"other": {}}),
    ("__ior__", (), {}),
    ("__ior__", ({}, {}), {}),
    ("__ior__", (5,), {}),
]


def _mutator_outcome(
    mapping: dict[str, Any], name: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> tuple[object, ...]:
    """What getattr(*mapping*, *name*)(*args, **kwargs) returns or raises, and the
    content after it; a dict's error text names the class as _LoadedConfig's does."""
    try:
        result = getattr(mapping, name)(*args, **kwargs)
    except Exception as e:  # noqa: BLE001  # compared with dict's own
        text = str(e) if type(mapping) is not dict else str(e).replace("dict.", "_LoadedConfig.")
        return ("raised", type(e), text, copy.deepcopy(dict(mapping)))
    returned = "itself" if result is mapping else result
    return ("returned", returned, copy.deepcopy(dict(mapping)))


def test_loaded_config_mutators_take_and_raise_what_dict_does() -> None:
    """P7-25, loaded-config-dict-errors: each mutator of a load_config result returns,
    raises (type and text, the class named _LoadedConfig) and leaves what dict's method
    does on a plain dict with the same content, and clears the mark, also when the call
    fails on its arguments."""
    for name, args, kwargs in _MUTATOR_CALLS:
        cfg = load_config()
        plain = copy.deepcopy(dict(cfg))
        case = (name, args, kwargs)
        assert _mutator_outcome(cfg, *case) == _mutator_outcome(plain, *case), case
        assert not cfg._validated, case  # type: ignore[attr-defined]


@dataclasses.dataclass
class _ConfigHolder:
    cfg: dict[str, Any]


def _reinit(c: Any, merged: Any) -> Any:
    c.__init__(merged)
    return c


def _pickled(protocol: int) -> Callable[[Any], Any]:
    """A pickle round trip at *protocol*."""
    return lambda c: pickle.loads(pickle.dumps(c, protocol))  # noqa: S301


def _config_rebuilds() -> dict[str, Callable[[Any], Any]]:
    """The routes that rebuild a config with the same content, by name; the last two
    run __init__ again on the config itself (loaded-config-mark)."""
    routes: dict[str, Callable[[Any], Any]] = {
        "type(c)(c)": lambda c: type(c)(c),
        "_LoadedConfig(dict(c))": lambda c: markdown_parser._LoadedConfig(dict(c)),
        "copy.copy": copy.copy,
        "copy.deepcopy": copy.deepcopy,
        "dataclasses.asdict": lambda c: dataclasses.asdict(_ConfigHolder(c))["cfg"],
    }
    for p in range(pickle.HIGHEST_PROTOCOL + 1):
        routes[f"pickle {p}"] = _pickled(p)
    routes["c.__init__({})"] = lambda c: _reinit(c, {})
    routes["c.__init__(c)"] = lambda c: _reinit(c, c)
    return routes


def test_every_load_config_result_is_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P7-26, loaded-config-mark: load_config marks every result, from the bundled
    defaults, the packaged (or the amalgam's embedded) config, a dict, an explicit file
    and a discovered one, so parse, lint and lint_text use it as it is."""
    config = tmp_path / "c.json"
    config.write_text('{"relations": ["supports"]}', encoding="utf-8")
    results = [load_config(), load_config({}), load_config(str(config))]
    monkeypatch.chdir(tmp_path)
    results.append(load_config())  # no cwd config: the packaged or embedded one
    (tmp_path / "graph_config.json").write_text("{}", encoding="utf-8")
    results.append(load_config())
    (tmp_path / "graph_config.json").unlink()
    monkeypatch.setattr(markdown_parser, "__file__", str(tmp_path / "markdown_parser.py"))
    results.append(load_config())  # no packaged config either: the bundled defaults
    for cfg in results:
        assert type(cfg) is markdown_parser._LoadedConfig
        assert markdown_parser._config_in_use(cfg) is cfg


def test_rebuilt_loaded_config_is_unmarked_and_validated_again(tmp_path: Path) -> None:
    """P7-26, loaded-config-mark: only load_config sets the mark, so a config rebuilt
    with the same content (its type called, a copy, a pickle at any protocol, asdict,
    __init__ run again) is unmarked, and reads in parse, lint and lint_text as the
    same content in a plain dict."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")

    def outcome(config: dict[str, Any]) -> object:
        try:
            return (
                parse(str(doc), config).to_json(),
                lint(str(doc), config),
                lint_text(text, config),
            )
        except ConfigError as e:
            return str(e)

    def delete(c: dict[str, Any]) -> None:
        del c["types"]

    def assign(c: dict[str, Any]) -> None:
        c["types"] = 5

    for name, rebuild in _config_rebuilds().items():
        cfg = load_config()
        content = copy.deepcopy(dict(cfg))
        made = rebuild(cfg)
        assert type(made) is markdown_parser._LoadedConfig, name
        assert made == content, name
        assert not made._validated, name
        assert markdown_parser._config_in_use(made) is not made, name
        for change in (delete, assign):
            changed = load_config()
            change(changed)
            made = rebuild(changed)
            assert not made._validated, name
            assert outcome(made) == outcome(dict(made)), name
    changed = load_config()
    delete(changed)
    assert {"@claim:a", "@claim:b"} <= parse(str(doc), type(changed)(changed)).nodes
    assign(changed)
    with pytest.raises(ConfigError, match="'types' must be"):
        parse(str(doc), dataclasses.asdict(_ConfigHolder(changed))["cfg"])


def test_config_in_use_leaves_the_callers_dict_unchanged(tmp_path: Path) -> None:
    """P7-32, R11: parse, lint and lint_text merge a plain dict config into a new
    result and leave the caller's dict as it was."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")
    calls: dict[str, Callable[[Any], object]] = {
        "parse": lambda c: parse(str(doc), c),
        "lint": lambda c: lint(str(doc), c),
        "lint_text": lambda c: lint_text(text, c),
    }
    for name, call in calls.items():
        user: dict[str, Any] = {"relations": ["supports"], "x": [1]}
        call(user)
        assert user == {"relations": ["supports"], "x": [1]}, name
        assert type(user) is dict, name


def test_changed_loaded_config_reads_as_dict_after_each_mutator(tmp_path: Path) -> None:
    """P7-32, loaded-config-mutation: after a keyword-only update, a pop, popitem or
    setdefault, the config is validated again and reads as a plain dict; the mutators
    return dict's values, and a pickle at protocols 0 and 1 is unmarked too."""
    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    cfg = load_config()
    cfg.update(types=5)
    with pytest.raises(ConfigError, match="'types' must be"):
        parse(str(doc), cfg)
    cfg = load_config()
    assert cfg.setdefault("types", 5) == load_config()["types"]
    assert cfg.setdefault("x", 5) == 5
    assert cfg.pop("x") == 5
    assert cfg.pop("x", 6) == 6
    with pytest.raises(KeyError):
        cfg.pop("missing")
    last = list(load_config().items())[-1]
    assert cfg.popitem() == last
    assert markdown_parser._config_in_use(cfg) is not cfg
    assert parse(str(doc), cfg).to_json() == parse(str(doc), dict(cfg)).to_json()
    for protocol in (0, 1):
        made = pickle.loads(pickle.dumps(load_config(), protocol))  # noqa: S301
        assert made == load_config(), protocol
        assert markdown_parser._config_in_use(made) is not made, protocol


class _SubConfig(markdown_parser._LoadedConfig):
    """A _LoadedConfig subclass, at module level so pickle finds it."""


def test_copy_and_pickle_keep_instance_attributes_but_not_the_mark() -> None:
    """Regression (P8-24, loaded-config-mark): a copy, a deepcopy and a pickle at every
    protocol keep the instance attributes, a subclass's too, and stay unmarked."""
    routes: dict[str, Callable[[Any], Any]] = {
        "copy.copy": copy.copy,
        "copy.deepcopy": copy.deepcopy,
    }
    for p in range(pickle.HIGHEST_PROTOCOL + 1):
        routes[f"pickle {p}"] = _pickled(p)
    for name, route in routes.items():
        cfg = load_config()
        cfg.note = "x"  # type: ignore[attr-defined]
        made = route(cfg)
        assert type(made) is markdown_parser._LoadedConfig, name
        assert vars(made).get("note") == "x", name
        assert made == cfg, name
        assert markdown_parser._config_in_use(made) is not made, name
        assert markdown_parser._config_in_use(cfg) is cfg, name

        sub = _SubConfig(dict(load_config()))
        sub._validated = True
        sub.extra = [1]  # type: ignore[attr-defined]
        made = route(sub)
        assert type(made) is _SubConfig, name
        assert vars(made).get("extra") == [1], name
        assert made == sub, name
        assert markdown_parser._config_in_use(made) is not made, name


def _recording_read(name: str, readers: list[object]) -> Callable[..., Any]:
    """dict's method *name*, appending the mapping it reads to *readers*."""
    original = getattr(dict, name)

    def read(self: Any, *args: Any) -> Any:
        readers.append(self)
        return original(self, *args)

    return read


def test_parse_and_lint_read_the_unchanged_loaded_config_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P7-33, P5-34: parse, lint and lint_text read an unchanged load_config result
    itself, never a copy of it (dict(), a JSON or a pickle round trip)."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")
    cfg = load_config()
    readers: list[object] = []
    for name in ("get", "__getitem__", "__contains__"):
        monkeypatch.setattr(markdown_parser._LoadedConfig, name, _recording_read(name, readers))
    calls: dict[str, Callable[[], object]] = {
        "parse": lambda: parse(str(doc), cfg).nodes,
        "lint": lambda: lint(str(doc), cfg),
        "lint_text": lambda: lint_text(text, cfg),
    }
    expected = {"parse": {"@claim:a", "@claim:b"}, "lint": [], "lint_text": []}
    for name, call in calls.items():
        readers.clear()
        assert call() == expected[name], name
        assert readers, name
        assert all(reader is cfg for reader in readers), name


_TOO_DEEP = (
    "invalid config: a value is nested too deeply "
    "(more than 100 levels of objects and arrays)"
)


def _nest(levels: int, kinds: tuple[type[Any], ...]) -> Any:
    """*levels* nested containers, the outermost first of *kinds* (cycled); a dict
    kind holds the next level under the key 'k'."""
    value: Any = kinds[(levels - 1) % len(kinds)]()
    for i in range(levels - 2, -1, -1):
        kind = kinds[i % len(kinds)]
        value = kind({"k": value}) if issubclass(kind, dict) else kind([value])
    return value


def test_config_cycle_through_a_tuple_is_too_deep(tmp_path: Path) -> None:
    """P7-29, config-cycle-tuples: the depth and cycle walk enters tuples as it enters
    lists, so a cycle through a tuple is the ConfigError 'nested too deeply' from
    load_config, parse, lint and lint_text, after a shape error, and a value nested
    through tuples loads exactly when the same nesting of lists does."""
    from prosedag.linter import lint, lint_text

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    through_tuple: dict[str, Any] = {}
    through_tuple["t"] = (through_tuple,)
    list_cycle: list[Any] = []
    list_cycle.append((list_cycle,))
    nested: dict[str, Any] = {}
    nested["x"] = [({"y": nested},)]
    calls: list[Callable[[Any], object]] = [
        load_config,
        lambda c: parse(str(doc), c),
        lambda c: lint(str(doc), c),
        lambda c: lint_text("**Claim (A):** a.\n", c),
    ]
    for config in (through_tuple, {"x": list_cycle}, nested):
        for call in calls:
            with pytest.raises(ConfigError) as exc:
                call(config)
            assert str(exc.value) == _TOO_DEEP
    through_tuple["types"] = 5
    with pytest.raises(ConfigError, match="'types' must be"):
        load_config(through_tuple)
    for levels in (98, 99, 100, 101):
        expected = _loads({"x": _nest(levels, (list,))})
        assert expected == (levels <= 99), levels
        for kinds in ((tuple,), (list, tuple), (tuple, list), (tuple, dict)):
            assert _loads({"x": _nest(levels, kinds)}) == expected, (levels, kinds)


class _SubList(list):
    pass


class _SubTuple(tuple):
    __slots__ = ()


class _CountedList(list):
    """A list that counts how often it is iterated, all instances together, and fails
    past _CountedList.limit, so a walk that enters a shared value once per path stops
    instead of running for 2**levels steps."""

    iterated = 0
    limit = 1000

    def __iter__(self) -> Iterator[Any]:
        type(self).iterated += 1
        if type(self).iterated > type(self).limit:
            raise AssertionError("a shared value was entered once per path")
        return super().__iter__()

    def __repr__(self) -> str:  # list's repr takes every path, as pytest's report would
        return f"<_CountedList of {len(self)}>"


def test_config_nesting_limit_is_100_levels_whatever_the_containers() -> None:
    """P7-31, P6-12: a config nested 100 levels deep loads and one 101 levels deep is a
    ConfigError, the top-level object being level 1, through objects, arrays and
    tuples alike."""
    for kinds in ((dict,), (dict, list), (dict, tuple), (dict, list, tuple, dict)):
        assert _loads(_nest(100, kinds)), kinds
        assert not _loads(_nest(101, kinds)), kinds
        with pytest.raises(ConfigError) as exc:
            load_config(_nest(101, kinds))
        assert str(exc.value) == _TOO_DEEP
    assert _loads({"a": _nest(99, (list,)), "b": _nest(98, (tuple,))})
    assert not _loads({"a": _nest(99, (list,)), "b": [_nest(100, (tuple,))]})


def test_config_walk_enters_each_shared_value_once() -> None:
    """P7-31, P6-12: a value shared by many paths is entered once, so x = [x, x] nested
    98 times (2**98 paths) loads at once, and is copied once."""
    shared = _CountedList()
    for _ in range(98):
        shared = _CountedList([shared, shared])
    _CountedList.iterated = 0
    loaded = load_config({"x": shared})
    assert _CountedList.iterated <= 2 * 99  # the walk and the copy, once per list
    assert loaded["x"][0] is loaded["x"][1]  # the copy shares as the original does
    _CountedList.iterated = 0
    shared = _CountedList([shared, shared])  # 101 levels: too deep, still at once
    with pytest.raises(ConfigError) as exc:
        load_config({"x": shared})
    assert str(exc.value) == _TOO_DEEP
    assert _CountedList.iterated <= 100


def test_config_walk_reads_dict_and_sequence_subclasses() -> None:
    """P7-31, P6-12: a dict subclass (such as an OrderedDict, the config itself or a
    value in it) is walked by its values, and list and tuple subclasses by their items,
    at every level."""
    for kinds in (
        (OrderedDict,),
        (dict, OrderedDict),
        (dict, _SubList),
        (dict, _SubTuple),
        (OrderedDict, _SubList, _SubTuple),
    ):
        assert _loads(_nest(100, kinds)), kinds
        assert not _loads(_nest(101, kinds)), kinds
    cycle: Any = _SubList()
    cycle.append(_SubTuple([OrderedDict(k=cycle)]))
    assert not _loads(OrderedDict(x=cycle))


def test_discovered_config_too_deep_to_copy_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """P4-2: discovery warns on such a config and falls back to the packaged one."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text(
        _UNCOPYABLE_CONFIGS["unknown-key"], encoding="utf-8"
    )
    cfg = load_config()
    err = capsys.readouterr().err
    assert err.startswith("Warning: graph_config.json: ")
    assert "nested too deeply" in err
    assert cfg == load_config(str(_PACKAGED_CONFIG))


def test_discovery_propagates_a_non_config_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """P4-3: discovery warns and falls back on a ConfigError only; any other error
    from validation (a bug) propagates instead of reading as a bad config."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text("{}", encoding="utf-8")
    cwd_config = Path("graph_config.json")
    validate = markdown_parser._validate_config

    def broken(raw: Any, origin: str) -> dict[str, Any]:
        if origin == f"config file '{cwd_config}'":
            raise ValueError("internal bug")
        return validate(raw, origin)

    monkeypatch.setattr(markdown_parser, "_validate_config", broken)
    with pytest.raises(ValueError, match="internal bug") as exc:
        load_config()
    assert not isinstance(exc.value, ConfigError)
    assert capsys.readouterr().err == ""

    def config_error(raw: Any, origin: str) -> dict[str, Any]:
        if origin == f"config file '{cwd_config}'":
            raise ConfigError("bad shape")
        return validate(raw, origin)

    monkeypatch.setattr(markdown_parser, "_validate_config", config_error)
    assert load_config() == load_config(str(_PACKAGED_CONFIG))
    assert capsys.readouterr().err == "Warning: graph_config.json: bad shape\n"


_UNDECODABLE_CONFIGS = {
    "int-digits": ('{"x": 1' + "0" * 5000 + "}", "Exceeds the limit"),  # ValueError
    "deep": ("[" * 20000 + "]" * 20000, "recursion"),  # RecursionError
}


@pytest.mark.parametrize("name", list(_UNDECODABLE_CONFIGS))
def test_explicit_undecodable_config_raises(tmp_path: Path, name: str) -> None:
    """P3-2: every json.loads failure of an explicit config is a ConfigError."""
    text, message = _UNDECODABLE_CONFIGS[name]
    config = tmp_path / "big.json"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(str(config))
    assert str(exc.value).startswith(f"invalid config file '{config}': ")
    assert message in str(exc.value)


@pytest.mark.parametrize("name", list(_UNDECODABLE_CONFIGS))
def test_discovered_undecodable_config_warns_and_falls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    """P3-2: a discovered config json.loads cannot decode warns and falls back."""
    monkeypatch.chdir(tmp_path)
    text, message = _UNDECODABLE_CONFIGS[name]
    (tmp_path / "graph_config.json").write_text(text, encoding="utf-8")
    cfg = load_config()
    err = capsys.readouterr().err
    assert err.startswith("Warning: graph_config.json: ")
    assert message in err
    packaged = Path(markdown_parser.__file__).parent / "graph_config.json"
    assert cfg == load_config(str(packaged))


_FIXTURES = Path(__file__).parent / "fixtures"


def test_in_file_duplicate_id_raises() -> None:
    """Regression (D1): a repeated canonical ID in one file is fatal."""
    doc = _FIXTURES / "duplicate_slug_ids.md"
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        parse(str(doc))
    msg = str(exc.value)
    assert "'@claim:same'" in msg
    assert f"'same' ({doc}:7)" in msg
    assert f"'same' ({doc}:8)" in msg
    assert isinstance(exc.value, ValueError)


def test_cross_file_duplicate_id_raises(tmp_path: Path) -> None:
    """D1: merge() raises the same error type as the parser."""
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# A\n\n**Claim (same):** one.\n", encoding="utf-8")
    b.write_text("# B\n\n**Claim (same):** two.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        merge([parse(str(a)), parse(str(b))])
    assert f"({a}:3)" in str(exc.value)
    assert f"({b}:3)" in str(exc.value)


@pytest.mark.parametrize(
    "item",
    [
        "- ## **Claim (X):** body",
        "- - **Claim (X):** body",
        "-\n  - **Claim (X):** body",
        "- 1. **Claim (X):** body",
    ],
    ids=[
        "heading-in-item",
        "nested-item-same-line",
        "nested-item-next-line",
        "nested-ordered-item",  # pins ordered_list_open in _ITEM_SCAN_STOP (H10 MINOR)
    ],
)
def test_list_item_first_block_declares_once(tmp_path: Path, item: str) -> None:
    """Regression (H9a): a heading or nested item opening a list item is one node."""
    doc = tmp_path / "t.md"
    doc.write_text(
        f"# Doc\n\n{item}\n\n**Claim (Y):** cites. [-> @claim:x (supports)]\n",
        encoding="utf-8",
    )
    ir = parse(str(doc))
    assert ir.nodes == {"@claim:x", "@claim:y"}
    assert ir.attrs["@claim:x"].line == 3 + item.count("\n")
    assert ("@claim:y", "@claim:x", "supports") in ir.edges
    assert all(u != v for u, v, _ in ir.edges)


@pytest.mark.parametrize(
    ("item", "line"),
    [
        ("- **Claim (X):** body", 3),
        ("- > **Claim (X):** body", 3),
        ("- ```\n  code\n  ```\n  **Claim (X):** body", 6),
        ("- <div>\n  html\n  </div>\n\n  **Claim (X):** body", 7),
        ("- ***\n  **Claim (X):** body", 4),
        ("-\n  **Claim (X):** body", 4),
        ("1.\n   **Claim (X):** body", 4),
        ("-\n  ## **Claim (X):** body", 4),
        ("1.\n   ## **Claim (X):** body", 4),
        ("-\n  > **Claim (X):** body", 4),
    ],
    ids=[
        "opens-item",
        "quote-opens-item",
        "past-fence",
        "past-html-block",
        "past-break",
        "bare-bullet-paragraph",
        "bare-ordered-paragraph",
        "bare-bullet-heading",
        "bare-ordered-heading",
        "bare-bullet-quote",
    ],
)
def test_list_item_declaration_line_is_its_own(
    tmp_path: Path, item: str, line: int
) -> None:
    """Regression (local_docs/roadmap_notes.md "Line numbers", P3-31 / P3-32
    item-declaration-line): a list-item declaration's line is its header's line (spec
    6.1). Past a non-stop first block or under a bare item marker that is not the item's
    line; on the marker's line it is.
    """
    indent = "   " if item.startswith("1.") else "  "  # the item's content column
    ir = _parse_text(
        tmp_path,
        f"# Doc\n\n{item}\n{indent}- **Claim (Child):** c.\n\n**Claim (Y):** y.\n",
    )
    assert ir.attrs["@claim:x"].line == line
    assert ("@claim:x", "@claim:child", "contains") in ir.edges


def test_list_item_declaration_inside_blockquote_keeps_containment(
    tmp_path: Path,
) -> None:
    """H9a fix stops the look-ahead only at headings and nested lists."""
    doc = tmp_path / "t.md"
    doc.write_text(
        "# Doc\n\n- **Claim (Parent):** p.\n  - > **Claim (Quoted):** q.\n",
        encoding="utf-8",
    )
    ir = parse(str(doc))
    assert ir.nodes == {"@claim:parent", "@claim:quoted"}
    assert ("@claim:parent", "@claim:quoted", "contains") in ir.edges


def _parse_text(tmp_path: Path, text: str) -> GraphIR:
    doc = tmp_path / "t.md"
    doc.write_text(text, encoding="utf-8")
    return parse(str(doc))


def test_closing_nested_list_keeps_enclosing_item(tmp_path: Path) -> None:
    """Regression (H10a, S8 [scope-stack] rule 1): a nested list's close leaves the outer item open."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n- **Goal (P):** p.\n  - **Claim (A):** a.\n"
        "    - **Claim (B):** b.\n  - **Claim (W):** w. [-> @claim:b (refines)]\n",
    )
    assert ("@goal:p", "@claim:a", "supported_by") in ir.edges
    assert ("@goal:p", "@claim:w", "supported_by") in ir.edges
    assert ir.attrs["@claim:w"].parent_id == "@goal:p"
    assert ir.attrs["@claim:b"].parent_id == "@claim:a"


def test_empty_nested_item_does_not_exit_outer_item(tmp_path: Path) -> None:
    """Regression (H10a): the H9a shape, an item opening with a nested item."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n- **Goal (P):** p.\n  - - **Claim (X):** x.\n  - **Claim (W):** w.\n",
    )
    assert ir.attrs["@claim:x"].parent_id == "@goal:p"
    assert ir.attrs["@claim:w"].parent_id == "@goal:p"


def test_heading_opening_item_is_its_declaration(tmp_path: Path) -> None:
    """Regression (H10b, S8 [scope-stack] rule 2): a heading that opens an item scopes like `- **T (x):**`."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n- **Goal (P):** p.\n  - ## **Claim (X):** x.\n"
        "  - **Claim (W):** w.\n\n**Claim (Y):** y. [-> @goal:p (supports)]\n",
    )
    assert ir.nodes == {"@goal:p", "@claim:x", "@claim:w", "@claim:y"}
    assert ("@goal:p", "@claim:x", "supported_by") in ir.edges
    assert ("@goal:p", "@claim:w", "supported_by") in ir.edges
    assert ("@claim:y", "@goal:p", "supports") in ir.edges
    assert not any(u in ("@claim:x", "@claim:w") and v == "@claim:y" for u, v, _ in ir.edges)
    assert not any(u == "@claim:x" and v == "@claim:w" for u, v, _ in ir.edges)
    assert ir.attrs["@claim:y"].parent_id is None


def test_declaration_in_undeclared_item_uses_declared_parent(tmp_path: Path) -> None:
    """Regression (H10c, S8 [scope-stack] rule 3): the second declaration paragraph is not dropped."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n- **Goal (P):** p.\n  - plain text\n\n    **Claim (X):** x.\n\n"
        "**Claim (Y):** y. [-> @claim:x (supports)]\n",
    )
    assert ir.attrs["@claim:x"].parent_id == "@goal:p"
    assert ("@goal:p", "@claim:x", "supported_by") in ir.edges
    assert ("@claim:y", "@claim:x", "supports") in ir.edges


def test_lead_paragraphs_of_declared_item_are_siblings(tmp_path: Path) -> None:
    """H10c (c): declaration paragraphs in one item are siblings, and a nested list attaches to the one before it."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n- **Goal (P):** p.\n\n  **Claim (A):** a.\n\n"
        "  **Claim (B):** b.\n\n  - **Claim (C):** c.\n",
    )
    assert ir.nodes == {"@goal:p", "@claim:a", "@claim:b", "@claim:c"}
    assert ir.attrs["@claim:a"].parent_id == "@goal:p"
    assert ir.attrs["@claim:b"].parent_id == "@goal:p"
    assert ir.attrs["@claim:c"].parent_id == "@claim:b"


def test_blockquote_edge_with_unicode_arrow_is_parsed(tmp_path: Path) -> None:
    """Regression (H11, S7 [edge-block-grammar]): F6 [cross-boundary-edge] accepts `→` like `->`."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [edge: supports] → @claim:a\n",
    )
    assert ("@claim:b", "@claim:a", "supports") in ir.edges
    assert ("@claim:b", "@claim:a", "supports") in ir.cross_edges


@pytest.mark.parametrize("alias_first",[False, True], ids=["canonical-first", "alias-first"])
def test_in_file_alias_equal_to_canonical_id_raises(
    tmp_path: Path, alias_first: bool
) -> None:
    """Regression (H9b): in-file, in either order, naming both nodes."""
    a = "**Claim (A):** a."
    c = "**Claim (C) [@claim:a]:** c."
    doc = tmp_path / "t.md"
    blocks = [c, a] if alias_first else [a, c]
    doc.write_text("# Doc\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        parse(str(doc))
    msg = str(exc.value)
    a_line, c_line = (5, 3) if alias_first else (3, 5)
    assert "Colliding ID '@claim:a'" in msg
    assert f"'A' ({doc}:{a_line})" in msg
    assert f"'C' ({doc}:{c_line})" in msg


def test_cross_file_alias_equal_to_canonical_id_raises(tmp_path: Path) -> None:
    """Regression (H9b): merge() and the workspace resolver both reject it."""
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# A\n\n## **Claim (Old name):** old.\n", encoding="utf-8")
    b.write_text("# B\n\n**Claim (New name) [@claim:old-name]:** new.\n", encoding="utf-8")
    irs = [parse(str(b)), parse(str(a))]
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        merge(irs)
    msg = str(exc.value)
    assert f"'Old name' ({a}:3)" in msg
    assert msg.index(f"({a}:3)") < msg.index(f"({b}:3)")
    # A parser that skips merge() still hits the same check in the resolver.
    ir = GraphIR(
        nodes=irs[0].nodes | irs[1].nodes,
        attrs={n: i.attrs[n] for i in irs for n in i.nodes},
    )
    with pytest.raises(DuplicateNodeError, match="'@claim:old-name'"):
        build_resolver(ir)


def test_legacy_alias_in_canonical_form_resolves(tmp_path: Path) -> None:
    """H9b: a canonical-form alias that no node owns resolves to its declarer."""
    doc = tmp_path / "t.md"
    doc.write_text(
        "# Doc\n\n**Sub-question (Q) [@oq:legacy-truncated-slug]:** q.\n\n"
        "**Claim (A) [@claim:a]:** own ID as alias. "
        "[-> @oq:legacy-truncated-slug (supports)]\n",
        encoding="utf-8",
    )
    ir = parse(str(doc))
    assert build_resolver(ir)["@oq:legacy-truncated-slug"] == "@sub-question:q"
    assert validate_workspace(ir).dangling_edges == []
    assert ("@claim:a", "@sub-question:q", "supports") in bind_targets(ir).edges


def test_sibling_relation_uses_its_parent_not_previous_sibling(tmp_path: Path) -> None:
    """H14e: each sibling's relation comes from the parent it really gets."""
    ir = _parse_doc(
        """\
        # Doc

        - **Goal (P):** p.

          **Claim (A):** a.

          **Claim (B):** b.
        """,
        tmp_path,
    )
    assert ("@goal:p", "@claim:a", "supported_by") in ir.edges
    assert ("@goal:p", "@claim:b", "supported_by") in ir.edges
    assert not any(rel == "contains" for _, _, rel in ir.edges)


def test_heading_sibling_relation_uses_its_parent(tmp_path: Path) -> None:
    """H14e: after a heading, the paragraph children get the heading's relation."""
    ir = _parse_doc(
        """\
        ## **Goal (P):** p.

        **Decision (D):** d.

        **Claim (C):** c.
        """,
        tmp_path,
    )
    assert ("@goal:p", "@decision:d", "realized_by") in ir.edges
    assert ("@goal:p", "@claim:c", "supported_by") in ir.edges


def test_containment_waits_for_a_later_citation(tmp_path: Path) -> None:
    """H14f (S9 [supersession]): a citation after the item supersedes its containment candidate."""
    ir = _parse_doc(
        """\
        # Doc

        - **Goal (P):** p.
          - **Claim (A):** a.

          P relies on A [-> @claim:a (depends_on)]
        """,
        tmp_path,
    )
    assert [e for e in ir.edges if e[1] == "@claim:a"] == [
        ("@goal:p", "@claim:a", "depends_on")
    ]


def test_typed_heading_inside_item_after_lead_is_declared(tmp_path: Path) -> None:
    """H14 MINOR (mutant 1): a typed heading that is not the item's first block is declared."""
    ir = _parse_doc(
        """\
        # Doc

        - **Goal (P):** p.

          ## **Claim (X):** x.
        """,
        tmp_path,
    )
    assert "@claim:x" in ir.nodes
    assert ("@goal:p", "@claim:x", "supported_by") in ir.edges


def test_closing_item_does_not_leak_lead_into_next_item(tmp_path: Path) -> None:
    """H14 MINOR (mutant 2): a closed item's lead paragraph does not parent the next item."""
    ir = _parse_doc(
        """\
        # Doc

        - **Goal (P):** p.

          **Claim (A):** a.
        - **Claim (B):** b.
        """,
        tmp_path,
    )
    assert not any(v == "@claim:b" and rel == "contains" for _, v, rel in ir.edges)
    assert not any(u == "@claim:a" and v == "@claim:b" for u, v, _ in ir.edges)


def test_nested_lead_is_parented_by_its_own_item_depth(tmp_path: Path) -> None:
    """H14 MINOR (mutant 4): a lead of an outer item does not take a deeper item's paragraph.

    S8 [scope-stack] rule 3: a declaration in an undeclared nested item goes under the lead paragraph
    that precedes the nested list, which is the lead of the enclosing item.
    """
    ir = _parse_doc(
        """\
        # Doc

        - **Goal (P):** p.

          **Claim (A):** a.

          - plain

            **Claim (X):** x.
        """,
        tmp_path,
    )
    assert ("@claim:a", "@claim:x", "contains") in ir.edges
    assert not any(u == "@goal:p" and v == "@claim:x" for u, v, _ in ir.edges)


def test_untyped_heading_inside_item_severs_scope(tmp_path: Path) -> None:
    """fallback-scope (H14d, EC2 [nested-typed-citation]): a closed sibling item is no source.

    After an untyped heading in the next item, the F6 [cross-boundary-edge] block has no
    enclosing node, so its source is the root (E_ORPHAN_EDGE in check).
    """
    ir = _parse_doc(
        """\
        # Doc

        **Claim (Z):** z.

        # Notes

        - **Claim (A):** a.
        - ## Appendix

          > [edge: supports] -> @claim:z
        """,
        tmp_path,
    )
    assert ("@claim:a", "@claim:z", "supports") not in ir.edges
    assert ir.cross_edges == [(f"{tmp_path / 'test_doc.md'}:root", "@claim:z", "supports")]


_ROOT_SOURCE_DOCS = {
    "f6-after-closed-item": "- **Claim (A):** a.\n\n> [edge: supports] -> @claim:x\n",
    "citation-after-closed-item": "- **Claim (A):** a.\n\nRoot prose [-> @claim:x (supports)]\n",
    "citation-in-undeclared-sibling": "- **Claim (A):** a.\n- plain [-> @claim:x (supports)]\n",
    "heading-in-own-item": "- **Goal (P):** p.\n  ## Notes\n  Cites [-> @claim:x (supports)]\n",
    "heading-in-nested-item": (
        "- **Goal (P):** p.\n  - **Claim (A):** a.\n    ## Notes\n"
        "    > [edge: supports] -> @claim:x\n"
    ),
}


@pytest.mark.parametrize("body", list(_ROOT_SOURCE_DOCS.values()), ids=list(_ROOT_SOURCE_DOCS))
def test_citation_with_no_enclosing_node_has_root_source(tmp_path: Path, body: str) -> None:
    """fallback-scope (EC1 [root-level-citation], EC2 [nested-typed-citation]): no last-declared fallback."""
    path = tmp_path / "t.md"
    path.write_text(f"# Doc\n\n{body}\n**Claim (X):** x.\n", encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    sources = [u for u, v, rel in ir.edges if v == "@claim:x" and rel == "supports"]
    assert sources == [f"{path}:root"]


@pytest.mark.parametrize(
    "body",
    [
        "# **Goal (G):** g.\n\n- **Claim (A):** a.\n- ## Notes\n\n  > [edge: supports] -> @claim:x\n",
        "**Goal (G):** g.\n\n- **Claim (A):** a.\n\nG prose [-> @claim:x (supports)]\n",
        "- **Goal (G):** g.\n  - **Claim (A):** a.\n\n  G prose [-> @claim:x (supports)]\n",
    ],
    ids=["enclosing-heading", "enclosing-lead", "enclosing-item"],
)
def test_citation_after_closed_item_uses_enclosing_node(tmp_path: Path, body: str) -> None:
    """fallback-scope control: a node that still encloses the citation is its source."""
    path = tmp_path / "t.md"
    path.write_text(f"{body}\n**Claim (X):** x.\n", encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    sources = [u for u, v, rel in ir.edges if v == "@claim:x" and rel == "supports"]
    assert sources == ["@goal:g"]


@pytest.mark.parametrize(
    ("body", "edge"),
    [
        (
            "**Goal (G):** g.\n\n- **Claim (A):** a.\n  ## Notes\n- **Claim (B):** b.\n",
            ("@goal:g", "@claim:b", "supported_by"),
        ),
        (
            "- **Goal (G):** g.\n  - **Claim (A):** a.\n    ## Notes\n  - **Claim (B):** b.\n",
            ("@goal:g", "@claim:b", "supported_by"),
        ),
        (
            "- **Goal (G):** g.\n  - **Claim (A):** a.\n    ## Notes\n\n"
            "  G prose [-> @claim:b (supports)]\n\n**Claim (B):** b.\n",
            ("@goal:g", "@claim:b", "supports"),
        ),
    ],
    ids=["lead-keeps-later-sibling", "item-keeps-nested-sibling", "item-keeps-own-text"],
)
def test_heading_in_item_cut_ends_with_its_item(
    tmp_path: Path, body: str, edge: tuple[str, str, str]
) -> None:
    """Regression (P3-24, item-heading-cut, spec EC2): the cut ends when the heading's item closes."""
    ir = _parse_text(tmp_path, f"# Doc\n\n{body}")
    assert edge in ir.edges
    if edge[2] == "supported_by":
        assert ir.attrs[edge[1]].parent_id == "@goal:g"
    assert not any(u.endswith(":root") for u, _, _ in ir.edges)


def test_section_lead_stays_hidden_inside_cut_item(tmp_path: Path) -> None:
    """Regression (P3-37, item-heading-containment): the cut hides the enclosing lead too."""
    ir = _parse_text(
        tmp_path,
        "# Doc\n\n**Goal (L):** l.\n\n- **Claim (A):** a.\n  ## Notes\n  **Claim (C):** c.\n",
    )
    assert "@claim:c" in ir.nodes
    assert not any((u, v) == ("@goal:l", "@claim:c") for u, v, _ in ir.edges), ir.edges


def test_one_letter_type_name_declares_a_node(tmp_path: Path) -> None:
    """Regression (P2-25, S4 [header-grammar]): TypeName ::= [A-Z] [a-zA-Z0-9_-]*."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**A (x):** single.\n\n**Ab (y):** two.\n\n"
        "**Claim (B):** b [-> @a:x (supports)]\n",
        encoding="utf-8",
    )
    ir = parse(str(path), {"types": ["A", "Ab", "Claim"]})
    assert ir.nodes == {"@a:x", "@ab:y", "@claim:b"}
    assert ("@claim:b", "@a:x", "supports") in ir.edges


def test_ordered_list_marker_inside_bullet_item_declares_once(tmp_path: Path) -> None:
    """H14 MINOR: `ordered_list_open` stops the item scan, so `- 1. **Claim (X):**` is one node."""
    ir = _parse_doc(
        """\
        # Doc

        - 1. **Claim (X):** x.
        """,
        tmp_path,
    )
    assert ir.nodes == {"@claim:x"}


@pytest.mark.parametrize(
    "item",
    [
        "- ```\n  code\n  ```\n\n  **Claim (X):** x.\n",
        "- <div>x</div>\n\n  **Claim (X):** x.\n",
        "-\n  ***\n\n  **Claim (X):** x.\n",
    ],
    ids=["fence", "html-block", "rule"],
)
def test_non_stop_first_block_declares_once(tmp_path: Path, item: str) -> None:
    """H14 MINOR: a fence, HTML block or rule first in an item does not stop the scan.

    Deliberate (H9a): only headings and nested lists stop it. This pins the three shapes.
    """
    path = tmp_path / "t.md"
    path.write_text("# Doc\n\n" + item, encoding="utf-8")
    ir = parse(str(path))
    assert ir.nodes == {"@claim:x"}


def test_consecutive_edge_lines_in_one_blockquote_all_count(tmp_path: Path) -> None:
    """H14a: every F6 [cross-boundary-edge] line of a blockquote paragraph gives its own edge."""
    ir = _parse_doc(
        """\
        # Doc

        **Claim (A):** a. [-> @claim:b (supports)]

        **Claim (B):** b.

        > [edge: supports] -> @claim:a
        > [edge: refines] -> @claim:a
        """,
        tmp_path,
    )
    assert ("@claim:b", "@claim:a", "supports") in ir.edges
    assert ("@claim:b", "@claim:a", "refines") in ir.edges
    assert len(ir.cross_edges) == 2


def test_edge_line_beside_prose_in_one_paragraph_still_counts(tmp_path: Path) -> None:
    """P2-2: each F6 [cross-boundary-edge] line matches on its own (spec S7 [edge-block-grammar]), beside prose too.

    The prose line gives no edge; the linter flags it (H14g).
    """
    ir = _parse_doc(
        """\
        # Doc

        **Claim (A):** a.

        **Claim (B):** b.

        > Prose line
        > [edge: supports] -> @claim:a
        """,
        tmp_path,
    )
    assert ir.cross_edges == [("@claim:b", "@claim:a", "supports")]
    assert ("@claim:b", "@claim:a", "supports") in ir.edges


@pytest.mark.parametrize(
    "block",
    [
        "[edge: supports] -> @claim:a",
        "Prose line\n[edge: supports] -> @claim:a",
        "- [edge: supports] -> @claim:a",
        "- item\n\n  [edge: supports] → @claim:a",
        "> ## [edge: supports] -> @claim:a",
        "> - [edge: supports] -> @claim:a",
        "> - item\n>\n>   [edge: supports] -> @claim:a",
    ],
    ids=[
        "paragraph",
        "paragraph-beside-prose",
        "list-item",
        "item-continuation",
        "heading-in-blockquote",
        "list-item-in-blockquote",
        "item-continuation-in-blockquote",
    ],
)
def test_edge_line_outside_blockquote_is_no_edge(tmp_path: Path, block: str) -> None:
    """edge-block-quote (S7 [edge-block-grammar]): F6 [cross-boundary-edge] exists only in a blockquote paragraph.

    A heading (P3-22) or a list item (blockquote-list-edge, P3-28) inside a
    blockquote is not one.
    """
    path = tmp_path / "t.md"
    path.write_text(
        f"# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n{block}\n", encoding="utf-8"
    )
    ir = parse(str(path), _TEST_CONFIG)
    assert ir.cross_edges == []
    assert not any(v == "@claim:a" and rel == "supports" for _, v, rel in ir.edges)


@pytest.mark.parametrize(
    "block",
    [
        "> [edge: supports] -> @claim:a",
        "- > [edge: supports] -> @claim:a",
        "> - item\n>\n>   > [edge: supports] -> @claim:a",
    ],
    ids=["blockquote", "blockquote-in-item", "blockquote-in-item-in-blockquote"],
)
def test_edge_line_inside_blockquote_is_an_edge(tmp_path: Path, block: str) -> None:
    """edge-block-quote control: the same line in a blockquote, at any depth, is F6 [cross-boundary-edge]."""
    path = tmp_path / "t.md"
    path.write_text(
        f"# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n{block}\n", encoding="utf-8"
    )
    ir = parse(str(path), _TEST_CONFIG)
    assert ir.cross_edges == [("@claim:b", "@claim:a", "supports")]


def test_blockquote_in_declared_item_is_an_edge_from_the_item(tmp_path: Path) -> None:
    """blockquote-list-edge control: a blockquote inside a list item stays F6 [cross-boundary-edge]."""
    path = tmp_path / "t.md"
    path.write_text(
        "**Claim (A):** a.\n\n- **Claim (D):** d.\n\n  > [edge: supports] -> @claim:a\n",
        encoding="utf-8",
    )
    ir = parse(str(path), _TEST_CONFIG)
    assert ir.cross_edges == [("@claim:d", "@claim:a", "supports")]


@pytest.mark.parametrize(
    "line",
    [
        "**Claim (B):** b. Example: `[-> @claim:a (refines)]`",
        "**Claim (B):** b. Example: `[-> @claim:a]`",
        "- **Claim (B):** b. Example: `[-> @claim:a (refines)]`",
    ],
    ids=["typed-paragraph", "untyped-paragraph", "list-item"],
)
def test_citation_inside_code_span_is_not_an_edge(tmp_path: Path, line: str) -> None:
    """H14c (FR6 [code-fence-isolation] inline immunity): a citation in a code span creates no edge or ref."""
    ir = _parse_doc(
        f"""\
        # Doc

        **Claim (A):** a.

        {line}
        """,
        tmp_path,
    )
    assert not any(v == "@claim:a" for _, v, _ in ir.edges)
    assert "@claim:a" not in ir.refs


@pytest.mark.parametrize(
    "doc",
    [
        "# Doc\n\n- **Claim (Y):** y. [-> @claim:x (supports)]\n"
        "- ## **Claim (X):** x. [-> @claim:y (supports)]\n",
        "# Doc\n\n## **Goal (P):** p.\n\n### **Claim (X):** x. [-> @goal:p (supports)]\n",
    ],
    ids=["heading-opening-item", "top-level-heading"],
)
def test_citations_inside_heading_are_edges(tmp_path: Path, doc: str) -> None:
    """H14b: a citation in a heading gives the edge, with the heading's node as source."""
    path = tmp_path / "t.md"
    path.write_text(doc, encoding="utf-8")
    ir = parse(str(path))
    if "claim:y" in doc:
        assert ("@claim:x", "@claim:y", "supports") in ir.edges
        assert ("@claim:y", "@claim:x", "supports") in ir.edges
    else:
        assert ("@claim:x", "@goal:p", "supports") in ir.edges
        assert "@goal:p" in ir.refs


@pytest.mark.parametrize(
    "prose",
    [
        r"\[-> @claim:a (refines)\]",
        "&#91;-> @claim:a (refines)]",
        "&#x5B;-> @claim:a (refines)&#93;",
        r"[-> @claim:a (refines)\]",
    ],
    ids=["backslash-escaped", "entity-open", "entity-hex-both", "escaped-close"],
)
def test_escaped_or_entity_encoded_brackets_are_literal(tmp_path: Path, prose: str) -> None:
    """P2-1: a backslash-escaped or entity-encoded bracket is text, not a citation."""
    ir = _parse_doc(
        f"""\
        # Doc

        **Claim (A):** a.

        **Claim (B):** b. {prose}
        """,
        tmp_path,
    )
    assert not any(v == "@claim:a" for _, v, _ in ir.edges)
    assert "@claim:a" not in ir.refs


# P2-26 (decision inline-prose-stream, S6 *Inline prose stream*): the cases of
# local_docs/archived/pass1/link_text_citations.md, as (case text, edge expected).
# `{arrow}` is `-> ` for the parser and `->` for the linter parity check.
INLINE_PROSE_CASES = {
    "link-text": ("[{arrow}@claim:x (supports)](https://e.com)", True),
    "nested-in-link-text": ("[see [{arrow}@claim:x (supports)]](u)", True),
    "reference-link": ("[{arrow}@claim:x (supports)][r]\n\n[r]: https://e.com", True),
    "shortcut-plus-definition": (
        "[{arrow}@claim:x (supports)]\n\n[{arrow}@claim:x (supports)]: https://e.com",
        True,
    ),
    "link-title": ('[docs](https://e.com "[{arrow}@claim:x (supports)]")', False),
    "image-alt": ("![{arrow}@claim:x (supports)](i.png)", False),
    "autolink": ("<https://e.com/[{arrow}@claim:x (supports)]>", False),
    "html-attribute": ('<span title="[{arrow}@claim:x (supports)]">t</span>', False),
    "between-html-tags": ("<span>[{arrow}@claim:x (supports)]</span>", True),
}


def inline_prose_doc(case: str, arrow: str = "-> ") -> str:
    text = INLINE_PROSE_CASES[case][0].format(arrow=arrow)
    return f"# Doc\n\n**Claim (A):** a. {text}\n\n**Claim (X):** x.\n"


@pytest.mark.parametrize("case", list(INLINE_PROSE_CASES))
def test_inline_prose_stream(tmp_path: Path, case: str) -> None:
    """P2-26: link text is prose; link titles, image alt, autolinks and HTML attributes are not."""
    path = tmp_path / "t.md"
    path.write_text(inline_prose_doc(case), encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    edge = ("@claim:a", "@claim:x", "supports")
    if INLINE_PROSE_CASES[case][1]:
        assert edge in ir.edges
    else:
        assert edge not in ir.edges
        assert "@claim:x" not in ir.refs


@pytest.mark.parametrize("case", list(INLINE_PROSE_CASES))
def test_unspaced_arrow_lint_agrees_with_parser(tmp_path: Path, case: str) -> None:
    """P2-26 / P4: W_UNSPACED_ARROW fires exactly where the parser sees a citation."""
    from prosedag.linter import lint

    path = tmp_path / "t.md"
    path.write_text(inline_prose_doc(case, arrow="->"), encoding="utf-8")
    edge = ("@claim:a", "@claim:x", "supports")
    has_edge = edge in parse(str(path), _TEST_CONFIG).edges
    warned = any(w.code == "W_UNSPACED_ARROW" for w in lint(str(path)))
    assert has_edge == INLINE_PROSE_CASES[case][1]
    assert warned == has_edge


def _first_inline(text: str) -> tuple[Any, dict]:
    from markdown_it import MarkdownIt

    env: dict = {}
    tokens = MarkdownIt("commonmark").parse(text, env)
    return next(t for t in tokens if t.type == "inline"), env


def test_inline_line_tagging_is_linear_in_the_inline_size() -> None:
    """P4-32: inline_tokens counts each token's line from the last token's, not from the start.

    Sixteen times the lines take 14-22 times the CPU time with the fix and 163-210
    times before it (P5-67, measured idle and under load); the bound sits between.
    The lines are unchanged.
    """
    inlines = [
        _first_inline("".join(f"line {i} of a long paragraph\n" for i in range(n)))
        for n in (700, 11200)
    ]
    (small, small_env), (big, big_env) = inlines
    lines = [c.meta["line"] for c in markdown_parser.inline_tokens(big, big_env)]
    assert lines == [i // 2 for i in range(len(lines))]
    ratio = _cpu_time_per_call(
        lambda: markdown_parser.inline_tokens(big, big_env)
    ) / _cpu_time_per_call(lambda: markdown_parser.inline_tokens(small, small_env))
    assert ratio < 50


def test_line_tagging_counts_back_when_pos_moves_back() -> None:
    """Regression (P5-68): when pos moves back, the line is the new pos's, also after a
    later move forward. No preset rule moves it back, so the state is built here."""
    src = "a\nb\nc\nd\n"
    state = markdown_parser._LinedStateInline(src, markdown_parser._prose_md(), {}, [])
    for pos in (6, 2, 1, 5, 3, 8, 0, 4):
        state.pos = pos
        assert state._current_line() == src.count("\n", 0, pos), pos


@pytest.mark.parametrize("any_alias", [False, True])
def test_header_shape_reads_past_one_final_newline(any_alias: bool) -> None:
    """Regression (P5-68): the alias tags end where '$' matches, before a final newline,
    so such a header reads as it does without one. Both callers strip the span first."""
    shape = markdown_parser.header_shape("Decision (a) [@b]", any_alias)
    assert shape == ("Decision", None, "a", ["@b"])
    assert markdown_parser.header_shape("Decision (a) [@b]\n", any_alias) == shape


def _unclosed_openers_ratio(scan: Callable[[str], object], text: str) -> float:
    """CPU time of scan on 16 times text over 16 times its time on text: about 1 when
    scan is linear in its input, about 16 when it is quadratic."""
    big = text * 16
    return _cpu_time_per_call(lambda: scan(big)) / (
        16 * _cpu_time_per_call(lambda: scan(text))
    )


def test_lead_sentence_split_is_linear_in_unclosed_citation_openers() -> None:
    """P5-39: an opener '[->' with no ']' on its line is scanned past once, not from each one.

    The lead is as before: no citation is removed, and one that closes still is.
    """
    split = markdown_parser._split_lead_sentence
    assert split("x " + "[-> " * 3) == "x [-> [-> [->"
    assert split("a [-> x\n] [-> @b (supports)] c. d.") == "a [-> x\n]  c."
    ratio = _unclosed_openers_ratio(split, "[-> " * 500)
    assert ratio < 4


def test_line_with_fewer_quote_markers_than_its_depth_is_no_edge(tmp_path: Path) -> None:
    """Regression (P5-42, lazy-line-depth): a line with fewer '>' than its blockquote
    depth is a lazy continuation line and gives no edge; with all its '>' it does."""

    def edges(text: str) -> set[tuple[str, str, str]]:
        doc = tmp_path / "t.md"
        doc.write_text("**Claim (A):** a.\n\n**Claim (S):** s.\n\n" + text, encoding="utf-8")
        return set(parse(str(doc), _TEST_CONFIG).edges)

    edge = {("@claim:s", "@claim:a", "supports")}
    assert edges("> > Context.\n> [edge: supports] -> @claim:a\n") == set()
    assert edges("> > > Context\n> > [edge: supports] -> @claim:a\n") == set()
    assert edges("> > Context.\n> > [edge: supports] -> @claim:a\n") == edge
    assert edges("- > Context\n  > [edge: supports] -> @claim:a\n") == edge


def test_citation_scan_is_linear_in_unclosed_citation_openers() -> None:
    """P6-29: once no ']' follows an opener '[->', the scan stops, not restarts at each one.

    The clauses are as before: a citation that closes after the openers is still read.
    """
    clauses = markdown_parser.citation_clauses
    assert clauses("x " + "[-> " * 3) == []
    assert clauses("[-> @a (supports)] [->\n @b] [-> [-> ") == [
        ("supports", ["@a"], 0),
        (None, ["@b"], 19),
    ]
    ratio = _unclosed_openers_ratio(clauses, "[-> " * 500)
    assert ratio < 4


def test_scan_citations_lists_targets_with_their_relations() -> None:
    """P2-5: scan_citations is module level; clauses, shared relations and untyped targets, in order.

    P3-34: each with its own line in the inline, also past a break in a code span.
    """
    tok, env = _first_inline(
        "a [-> @x, @y (supports); @z (refutes)] b `code\n"
        "span` [→ @u]\n"
        "`[-> @code (supports)]` [-> @v (rel)]\n"
    )
    assert markdown_parser.scan_citations(tok, env) == [
        ("@x", "supports", 0),
        ("@y", "supports", 0),
        ("@z", "refutes", 0),
        ("@u", None, 1),
        ("@v", "rel", 2),
    ]


def test_inline_prose_env_is_required() -> None:
    """P2-31: no caller can build the stream without the block parse's env."""
    tok, _ = _first_inline("a [-> @x (supports)]\n")
    with pytest.raises(TypeError):
        markdown_parser.inline_prose(tok)  # type: ignore[call-arg]


def test_inline_prose_reads_the_block_env(tmp_path: Path) -> None:
    """P2-30: the second tokeniser gets the block env, so a definition makes the label inert.

    With an empty env (`parseInline(tok.content, {})`) the label would be prose and
    give the edge.
    """
    doc = "# Doc\n\n**Claim (A):** a. [foo][-> @claim:x (supports)]\n\n**Claim (X):** x.\n"
    definition = "\n[-> @claim:x (supports)]: https://e.com\n"
    tok, env = _first_inline("[foo][-> @claim:x (supports)]\n" + definition)
    assert "@claim:x" not in markdown_parser.inline_prose(tok, env)
    assert "@claim:x" in markdown_parser.inline_prose(tok, {})
    path = tmp_path / "t.md"
    path.write_text(doc + definition, encoding="utf-8")
    assert ("@claim:a", "@claim:x", "supports") not in parse(str(path), _TEST_CONFIG).edges


def test_citation_in_html_comment_is_no_edge(tmp_path: Path) -> None:
    """P2-29: an inline HTML comment is inert, so the citation in it gives no edge or ref."""
    comment = "<!-- [-> @claim:x (supports)] -->"
    ir = _parse_doc(f"# Doc\n\n**Claim (A):** a. {comment} done.\n\n**Claim (X):** x.\n", tmp_path)
    assert not any(rel == "supports" for _, _, rel in ir.edges)
    assert "@claim:x" not in ir.refs


@pytest.mark.parametrize(
    ("prose", "is_citation"),
    [
        (r"[\-> @claim:x (supports)]", True),
        ("[&rarr; @claim:x (supports)]", True),
        ("[-&gt; @claim:x (supports)]", True),
        (r"\[-> @claim:x (supports)\]", False),
        ("&#91;-> @claim:x (supports)&#93;", False),
        ("&lbrack;-> @claim:x (supports)]", False),
        (r"[->\@claim:x (supports)]", True),
    ],
    ids=["escaped-dash", "entity-arrow", "entity-gt", "escaped-brackets", "entity-brackets",
         "named-entity-bracket", "escaped-at"],
)
def test_only_escaped_or_encoded_brackets_are_literal(
    tmp_path: Path, prose: str, is_citation: bool
) -> None:
    """P2-28 (escape-decoding, S6 *Literal*): other escapes and entities read as rendered text."""
    path = tmp_path / "t.md"
    path.write_text(f"# Doc\n\n**Claim (A):** a. {prose}\n\n**Claim (X):** x.\n", encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    assert (("@claim:a", "@claim:x", "supports") in ir.edges) is is_citation
    assert ("@claim:x" in ir.refs) is is_citation


@pytest.mark.parametrize("with_definition", [False, True], ids=["no-definition", "definition"])
@pytest.mark.parametrize(
    ("text", "definition"),
    [
        ("[foo][-> @claim:x (supports)]", "[-> @claim:x (supports)]: https://e.com"),
        ("![-> @claim:x (supports)]", "[-> @claim:x (supports)]: i.png"),
    ],
    ids=["full-reference-label", "shortcut-image"],
)
def test_definition_decides_only_the_two_inert_positions(
    tmp_path: Path, text: str, definition: str, with_definition: bool
) -> None:
    """P2-27 (prose-stream-invariant, S6): a definition makes the label or alt text inert.

    Without the definition the bracket text is prose and gives the edge.
    """
    doc = f"# Doc\n\n**Claim (A):** a. {text}\n\n**Claim (X):** x.\n"
    if with_definition:
        doc += f"\n{definition}\n"
    path = tmp_path / "t.md"
    path.write_text(doc, encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    assert (("@claim:a", "@claim:x", "supports") in ir.edges) is not with_definition


def test_escaped_backslash_before_citation_still_counts(tmp_path: Path) -> None:
    """P2-1 control: `\\\\` is an escaped backslash, so the bracket after it is live."""
    ir = _parse_doc(
        r"""# Doc

**Claim (A):** a.

**Claim (B):** b. \\[-> @claim:a (refines)]
""",
        tmp_path,
    )
    assert ("@claim:b", "@claim:a", "refines") in ir.edges


def test_citation_outside_code_span_still_counts(tmp_path: Path) -> None:
    """H14c control: the same citation outside a code span is an edge and a ref."""
    ir = _parse_doc(
        """\
        # Doc

        **Claim (A):** a.

        **Claim (B):** b. [-> @claim:a (refines)]
        """,
        tmp_path,
    )
    assert ("@claim:b", "@claim:a", "refines") in ir.edges
    assert "@claim:a" in ir.refs


def test_citation_bracket_starts_at_the_last_arrow(tmp_path: Path) -> None:
    """Regression (P7-39, P7-40, citation-bracket-start): a later arrow in an open bracket starts it over."""
    ir = _parse_doc(
        """\
        **Claim (S):** s.

        x [-> @claim:a and then [-> @claim:b (supports)].
        """,
        tmp_path,
    )
    assert ir.edges == [("@claim:s", "@claim:b", "supports")]
    unclosed = _parse_doc("**Claim (D):** d [->@claim:a\n", tmp_path)
    assert unclosed.edges == []


def test_lead_sentence_strips_a_bracket_from_its_last_arrow(tmp_path: Path) -> None:
    """Regression (P7-39, P7-40, citation-lead-start): the text before a later arrow stays in the lead."""

    def lead(text: str, nid: str) -> str:
        return _parse_doc(text, tmp_path).attrs[nid].lead_sentence

    assert (
        lead(
            "**Claim (X):** x [-> @claim:a and then [-> @claim:b (supports)]. More.\n",
            "@claim:x",
        )
        == "x [-> @claim:a and then ."
    )
    assert lead("**Claim (Y):** y [-> @claim:a (supports)] z. More.\n", "@claim:y") == "y z."
    assert lead("**Claim (Z):** z [-> @claim:a. More.\n", "@claim:z") == "z [-> @claim:a."


def test_relation_only_clause_after_commas_keeps_the_parse(tmp_path: Path) -> None:
    """Regression (P7-41, comma-relation-clause): the other clause's edge stands; the relation gives none."""
    ir = _parse_doc(
        """\
        **Claim (S):** s.

        x [-> @claim:a (supports); , (refutes)].
        """,
        tmp_path,
    )
    assert ir.edges == [("@claim:s", "@claim:a", "supports")]


_DUPLICATE_HINT = (
    "Hint: Topics longer than 64 chars must differ within the first "
    "64 characters, or assign explicit aliases [@VAR-A] / [@VAR-B]."
)


@pytest.mark.parametrize(
    ("brk", "ref"), [("\n", "&#10;"), ("\r", "&#13;"), ("\u2028", "&#8232;")]
)
def test_duplicate_message_writes_a_site_file_name_on_one_line(
    tmp_path: Path, brk: str, ref: str
) -> None:
    """Regression (P8-13, duplicate-site-one-line): the E_DUPLICATE_NODE_ID message
    writes each site's file name with its line break as a character reference, so the
    message keeps its lines; nid stays raw and an unknown site stays '<unknown>'."""
    from prosedag.ir import NodeAttr

    odd, b = tmp_path / f"we{brk}ird.md", tmp_path / "b.md"
    shown = f"{tmp_path}/we{ref}ird.md"

    def message(nid: str, first: str, second: str) -> str:
        return (
            f"E_DUPLICATE_NODE_ID: Colliding ID '{nid}'\n"
            f"Generated by:\n{first}\n{second}\n{_DUPLICATE_HINT}"
        )

    odd.write_text("**Claim (A):** a.\n", encoding="utf-8")
    b.write_text("**Claim (A):** b.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError) as exc:
        merge([parse(str(odd)), parse(str(b))])
    assert str(exc.value) == message(
        "@claim:a", f"  - 'A' ({shown}:1)", f"  - 'A' ({b}:1)"
    )

    odd.write_text("**Claim (A):** a.\n\n**Claim (A):** b.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError) as exc:
        parse(str(odd))
    assert str(exc.value) == message("@claim:a", f"  - 'A' ({shown}:1)", f"  - 'A' ({shown}:3)")

    odd.write_text("**Claim (Q):** q.\n", encoding="utf-8")
    b.write_text("**Claim (A) [@claim:q]:** a.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError) as exc:
        merge([parse(str(b)), parse(str(odd))])
    assert str(exc.value) == message("@claim:q", f"  - 'Q' ({shown}:1)", f"  - 'A' ({b}:1)")

    error = DuplicateNodeError(
        f"@claim:x{brk}y", NodeAttr(topic="X", source_file=f"x{brk}.md", line=2), None
    )
    assert error.nid == f"@claim:x{brk}y"
    assert str(error) == message(f"@claim:x{brk}y", f"  - 'X' (x{ref}.md:2)", "  - <unknown>")


# ---------------------------------------------------------------------------
# Relation classes (S11 [config-contract], S17 [causal-acyclicity])
# ---------------------------------------------------------------------------


def _write_json(tmp_path: Path, data: object) -> str:
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_relation_classes_valid_map_loads_and_reaches_the_ir(tmp_path: Path) -> None:
    classes = {"next_state": "flow", "supports": "causal", "not_in_relations": "flow"}
    cfg = load_config(_write_json(tmp_path, {"relations": ["supports"], "relation_classes": classes}))
    assert cfg["relation_classes"] == classes  # a name outside 'relations' loads
    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a [-> @claim:a (next_state)].\n", encoding="utf-8")
    assert parse(str(doc), cfg).relation_classes == classes
    assert parse(str(doc), None).relation_classes == {}


def test_relation_classes_absent_loads_as_before_and_packaged_has_none() -> None:
    assert "relation_classes" not in load_config(None)
    assert "relation_classes" not in _BUNDLED_DEFAULTS


@pytest.mark.parametrize(
    "bad",
    [{"a": "Flow"}, {"a": "loop"}, {"a": 1}, {"a": None}, ["flow"], "flow", 3, {"a": ["flow"]}],
)
def test_relation_classes_bad_shape_is_a_config_error(tmp_path: Path, bad: object) -> None:
    with pytest.raises(ConfigError, match="'relation_classes' must be an object mapping"):
        load_config(_write_json(tmp_path, {"relation_classes": bad}))
    with pytest.raises(ConfigError):
        parse(str(tmp_path / "x.md"), {"relation_classes": bad})


def test_relation_classes_bad_value_exits_1_with_one_error_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys

    from prosedag.cli.query import main

    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    cfg = _write_json(tmp_path, {"relation_classes": {"next_state": "Flow"}})
    monkeypatch.setattr(sys, "argv", ["prosedag", str(doc), "--config", cfg, "check"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code not in (0, None)
    message = str(exc.value.code)
    assert "'relation_classes' must be an object mapping" in message
    assert len(message.splitlines()) == 1
    assert capsys.readouterr().out == ""


def test_relation_classes_does_not_extend_the_lint_vocabulary(tmp_path: Path) -> None:
    from prosedag.linter import lint

    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a [-> @claim:a (next_state)].\n", encoding="utf-8")
    config = {"relations": ["supports"], "relation_classes": {"next_state": "flow"}}
    assert [w.code for w in lint(str(doc), config)].count("W_UNKNOWN_RELATION") == 1


# ---------------------------------------------------------------------------
# Node metadata: F7 [metadata-line], S18 [metadata-grammar]
# ---------------------------------------------------------------------------


def _meta_ir(tmp_path: Path, text: str, config: dict[str, Any] | None = None) -> GraphIR:
    doc = tmp_path / "d.md"
    doc.write_text(textwrap.dedent(text), encoding="utf-8")
    return parse(str(doc), config)


def _metadata(ir: GraphIR) -> dict[str, dict[str, str]]:
    """Each declared node with metadata → its metadata (alias keys of ir.attrs left out)."""
    return {nid: dict(ir.attrs[nid].metadata) for nid in sorted(ir.nodes) if ir.attrs[nid].metadata}


def test_metadata_on_section_lead_and_list_item_and_heading(tmp_path: Path) -> None:
    ir = _meta_ir(
        tmp_path,
        """\
        **Decision (D):** d.

        > [meta: status] accepted

        - **Risk (R):** r.

          > [meta: owner] team

        ## **Goal (G):** g.

        > [meta: due] 2026-01-01
        """,
    )
    assert _metadata(ir) == {
        "@decision:d": {"status": "accepted"},
        "@risk:r": {"owner": "team"},
        "@goal:g": {"due": "2026-01-01"},
    }


def test_metadata_blockquote_after_a_declaration_in_the_same_blockquote_paragraph(
    tmp_path: Path,
) -> None:
    ir = _meta_ir(tmp_path, "**Claim (A):** a.\n\n> [meta: k] v\n> second line\n")
    assert _metadata(ir) == {"@claim:a": {"k": "v"}}


def test_metadata_with_no_active_node_sets_nothing(tmp_path: Path) -> None:
    ir = _meta_ir(tmp_path, "> [meta: status] draft\n\n**Claim (A):** a.\n")
    assert _metadata(ir) == {}
    assert ir.edges == [] and ir.refs == {}


def test_metadata_first_value_wins_across_paragraphs(tmp_path: Path) -> None:
    ir = _meta_ir(
        tmp_path,
        "**Claim (A):** a.\n\n> [meta: s] one\n> [meta: s] two\n\nProse.\n\n> [meta: s] three\n",
    )
    assert _metadata(ir) == {"@claim:a": {"s": "one"}}


def test_metadata_value_is_the_source_text_as_written(tmp_path: Path) -> None:
    ir = _meta_ir(
        tmp_path,
        "**Claim (A):** a.\n\n> [meta: cmd]   `make test`  \n> [meta: note] a &amp; b \\* c\n"
        "> [meta: gap]two  spaces\n> [meta:x_1-y]\t_em_ **b**\n",
    )
    assert _metadata(ir) == {
        "@claim:a": {
            "cmd": "`make test`",
            "note": "a &amp; b \\* c",
            "gap": "two  spaces",
            "x_1-y": "_em_ **b**",
        }
    }


@pytest.mark.parametrize(
    "line",
    ["> [meta: Status] x", "> [meta: ] x", "> [meta: s]", "> [meta: s ] x", "> [meta: 1s] x",
     "> [meta s] x", "> [meta: s]   "],
)
def test_metadata_line_that_breaks_the_grammar_sets_nothing(tmp_path: Path, line: str) -> None:
    assert _metadata(_meta_ir(tmp_path, f"**Claim (A):** a.\n\n{line}\n")) == {}


def test_metadata_citation_in_a_value_gives_no_edge_and_no_ref(tmp_path: Path) -> None:
    ir = _meta_ir(
        tmp_path,
        "**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [meta: basis] see [-> @claim:a (supports)]\n"
        "> citing [-> @claim:a (refutes)] on another line\n",
    )
    assert _metadata(ir) == {"@claim:b": {"basis": "see [-> @claim:a (supports)]"}}
    # The other line of the paragraph keeps its citation.
    assert ir.edges == [("@claim:b", "@claim:a", "refutes")]
    assert ir.refs == {"@claim:a": [(6, "@claim:b")]}


def test_metadata_lazy_line_is_not_f7(tmp_path: Path) -> None:
    ir = _meta_ir(tmp_path, "**Claim (A):** a.\n\n> [meta: s] open\n[meta: o] team\n")
    assert _metadata(ir) == {"@claim:a": {"s": "open"}}


def test_metadata_and_cross_edge_share_a_paragraph(tmp_path: Path) -> None:
    ir = _meta_ir(
        tmp_path,
        "**Claim (A):** a.\n\n**Claim (B):** b.\n\n> [meta: s] open\n> [edge: supports] -> @claim:a\n",
    )
    assert _metadata(ir) == {"@claim:b": {"s": "open"}}
    assert ir.cross_edges == [("@claim:b", "@claim:a", "supports")]


def test_metadata_never_changes_ids_edges_or_scope(tmp_path: Path) -> None:
    plain = "**Goal (G):** g.\n\n**Decision (D):** d.\n\n**Risk (R):** r.\n"
    with_meta = (
        "**Goal (G):** g.\n\n> [meta: a] 1\n\n**Decision (D):** d.\n\n> [meta: b] 2\n\n"
        "## Section\n\n> [meta: c] 3\n\n**Risk (R):** r.\n"
    )
    a, b = _meta_ir(tmp_path, plain), _meta_ir(tmp_path, with_meta)
    assert a.nodes == b.nodes
    assert sorted(a.edges) == sorted(b.edges)
    assert {n: b.attrs[n].parent_id for n in b.nodes} == {n: a.attrs[n].parent_id for n in a.nodes}


def test_metadata_does_not_decode_or_touch_other_attr_fields(tmp_path: Path) -> None:
    ir = _meta_ir(tmp_path, "**Claim (A):** a.\n\n> [meta: s] x\n")
    assert ir.attrs["@claim:a"].extra == {}
    assert ir.attrs["@claim:a"].lead_sentence == "a."


# --- the `metadata` config key (S11 [config-contract], S19 [metadata-policy]) ---

_GOOD_METADATA_SPECS = [
    {},
    {"values": []},
    {"values": ["a", "b"]},
    {"kind": "string"},
    {"kind": "integer"},
    {"kind": "number"},
    {"kind": "boolean"},
    {"kind": "date"},
]


@pytest.mark.parametrize("spec", _GOOD_METADATA_SPECS)
def test_metadata_config_valid_spec_shapes_load(tmp_path: Path, spec: dict[str, Any]) -> None:
    cfg = load_config(_write_json(tmp_path, {"metadata": {"Claim": {"k": spec}, "*": {}}}))
    assert cfg["metadata"] == {"Claim": {"k": spec}, "*": {}}
    assert load_config({"metadata": {"Claim": {"k": spec}}})["metadata"] == {"Claim": {"k": spec}}


@pytest.mark.parametrize(
    "bad",
    [
        [],
        "x",
        3,
        {"Claim": []},
        {"Claim": "x"},
        {"Claim": {"k": []}},
        {"Claim": {"k": "string"}},
        {"Claim": {"k": None}},
        {"Claim": {"k": {"values": "a"}}},
        {"Claim": {"k": {"values": [1]}}},
        {"Claim": {"k": {"kind": "text"}}},
        {"Claim": {"k": {"kind": "Integer"}}},
        {"Claim": {"k": {"kind": 3}}},
        {"Claim": {"k": {"kind": ["date"]}}},
        {"Claim": {"k": {"values": ["a"], "kind": "string"}}},
        {"Claim": {"k": {"other": 1}}},
        {"Claim": {"k": {"kind": "date", "other": 1}}},
        {"*": {"k": {"values": None}}},
    ],
)
def test_metadata_config_bad_shape_is_a_config_error(tmp_path: Path, bad: object) -> None:
    with pytest.raises(ConfigError, match="'metadata' must be an object mapping a type"):
        load_config(_write_json(tmp_path, {"metadata": bad}))
    with pytest.raises(ConfigError, match="'metadata' must be an object mapping a type"):
        load_config({"metadata": bad})
    with pytest.raises(ConfigError):
        parse(str(tmp_path / "x.md"), {"metadata": bad})


def test_metadata_config_merges_per_type_over_the_packaged_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(_BUNDLED_DEFAULTS, "metadata", {"Claim": {"a": {}}, "Risk": {"b": {}}})
    user = {"metadata": {"Claim": {"c": {"kind": "date"}}, "*": {"d": {}}}}
    merged = load_config(user)["metadata"]
    assert merged == {"Claim": {"c": {"kind": "date"}}, "Risk": {"b": {}}, "*": {"d": {}}}
    assert load_config({})["metadata"] == {"Claim": {"a": {}}, "Risk": {"b": {}}}


def test_metadata_config_absent_loads_as_before_and_packaged_has_none() -> None:
    assert "metadata" not in load_config(None)
    assert "metadata" not in _BUNDLED_DEFAULTS
    assert "metadata" not in load_config({"types": ["Claim"]})
    packaged = json.loads(
        (Path(markdown_parser.__file__).parent / "graph_config.json").read_text(encoding="utf-8")
    )
    assert "metadata" not in packaged


def test_metadata_config_bad_value_is_one_error_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys

    from prosedag.cli.query import main

    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    cfg = _write_json(tmp_path, {"metadata": {"Claim": {"k": {"kind": "text"}}}})
    for command in ("check", "lint"):
        monkeypatch.setattr(sys, "argv", ["prosedag", str(doc), "--config", cfg, command])
        with pytest.raises(SystemExit) as exc:
            main()
        message = str(exc.value.code)
        assert exc.value.code not in (0, None)
        assert message.startswith(f"Error: invalid config file '{cfg}': 'metadata' must be ")
        assert len(message.splitlines()) == 1
        assert capsys.readouterr().out == ""
