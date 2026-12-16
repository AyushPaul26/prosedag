"""Linter tests — strictly verifies ProseDAG specification diagnostic rules.

Tests all advisory diagnostic codes:
- W_SUSPECTED_TYPO (S4 [header-grammar])
- W_MISSING_COLON (S4 [header-grammar] Step 2)
- W_UNKNOWN_QUALIFIER (S12 [qualifier-policy])
- W_UNQUOTED_PATH_WITH_SPACES (S7 [edge-block-grammar])
- W_UNSPACED_ARROW (S6 [citation-grammar])
- W_EMPHASIS_HEADER (S5 [compiler-linter-split], emphasis-header)
- W_UNKNOWN_RELATION (S11 [config-contract], relation-vocabulary)
- W_CONTINUATION_HEADER, W_MISALIGNED_INDENT, W_INDENTED_CODE_HEADER (S20
  [indentation-guards])
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from prosedag.linter import LintWarning, lint, lint_text
from prosedag.parsers.markdown_parser import (
    ConfigError,
    citation_clauses,
    load_config,
    parse,
)

_CONFIG = {
    "types": ["Decision", "Claim", "Sub-question", "Requirement", "Risk", "Goal"],
    "qualifiers": {"Sub-question": ["Empirical", "Formal", "Conceptual"]},
}


def _lint(text: str) -> list[LintWarning]:
    return lint_text(textwrap.dedent(text), _CONFIG, file_path="test.md")


# ===========================================================================
# Scanner 1: W_SUSPECTED_TYPO (S4 [header-grammar])
# ===========================================================================


def test_suspected_typo_fires_on_near_miss_strong_header() -> None:
    """Strong header with Levenshtein <= 2 emits W_SUSPECTED_TYPO."""
    ws = _lint("""\
        # Section
        - **Decisoin (auth):** Migrate to OAuth2.
    """)
    assert any(w.code == "W_SUSPECTED_TYPO" for w in ws)
    assert any("Did you mean 'Decision'?" in w.message for w in ws)


def test_suspected_typo_qualified_header() -> None:
    """Qualified strong header with typo emits W_SUSPECTED_TYPO."""
    ws = _lint("""\
        - **Sub-questoin [Empirical] (Threshold):** Does it scale?
    """)
    assert any(w.code == "W_SUSPECTED_TYPO" for w in ws)
    assert any("Did you mean 'Sub-question'?" in w.message for w in ws)


def test_known_type_no_warning() -> None:
    """Configured type emits no warning."""
    ws = _lint("""\
        - **Decision (auth):** Migrate to OAuth2.
    """)
    assert not any(w.code == "W_SUSPECTED_TYPO" for w in ws)


def test_completely_unknown_type_ignored() -> None:
    """Unrelated bold prose (Levenshtein > 2) is ignored as ordinary emphasis."""
    ws = _lint("""\
        - **Introduction (Overview):** This is just a section summary.
    """)
    assert not any(w.code == "W_SUSPECTED_TYPO" for w in ws)


# ===========================================================================
# Scanner 2: W_MISSING_COLON (S4 [header-grammar] AST Step 2)
# ===========================================================================


def test_missing_colon_fires() -> None:
    """Candidate declaration lacking terminal colon emits W_MISSING_COLON."""
    ws = _lint("""\
        - **Decision (auth)** Missing colon here.
    """)
    assert any(w.code == "W_MISSING_COLON" for w in ws)


def test_colon_inside_strong_no_warning() -> None:
    """Colon inside Strong span satisfies delimiter precondition."""
    ws = _lint("""\
        - **Decision (auth):** Valid declaration.
    """)
    assert not any(w.code == "W_MISSING_COLON" for w in ws)


def test_colon_outside_strong_no_warning() -> None:
    """Colon immediately adjacent outside Strong satisfies delimiter precondition."""
    ws = _lint("""\
        - **Decision (auth)**: Valid declaration.
    """)
    assert not any(w.code == "W_MISSING_COLON" for w in ws)


@pytest.mark.parametrize("brk", ["\n", "\\\n", "  \n"], ids=["softbreak", "hardbreak-backslash", "hardbreak-spaces"])
@pytest.mark.parametrize(
    ("header", "code"),
    [
        ("**Decision{brk}(auth)** no colon.", "W_MISSING_COLON"),
        ("**Decisoin{brk}(auth):** typo.", "W_SUSPECTED_TYPO"),
        ("*Decision{brk}(auth):* emphasis.", "W_EMPHASIS_HEADER"),
    ],
    ids=["missing-colon", "typo", "emphasis"],
)
def test_line_break_in_header_reads_as_one_space(brk: str, header: str, code: str) -> None:
    """Regression (P3-29): a hard break in a header span is one space, like a soft break."""
    ws = lint_text(header.format(brk=brk) + "\n", _CONFIG, file_path="test.md")
    assert [w.code for w in ws] == [code]


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("**Decision ( ):** z.\n", ["W_MALFORMED_HEADER"]),
        ("**Decision (a(b):** z.\n", ["W_MALFORMED_HEADER"]),
        ("**Decision (a) b):** z.\n", ["W_MALFORMED_HEADER"]),
        ("**Decisoin (a(b)** z.\n", ["W_MISSING_COLON"]),
        ("**Decision ( )** z.\n", ["W_MISSING_COLON"]),
        ("*Decision (a(b):* z.\n", ["W_EMPHASIS_HEADER"]),
        ("**Decision (c (d)):** v.\n", []),
        ("**Note ( ):** unconfigured type is prose.\n", []),
    ],
    ids=[
        "blank",
        "unbalanced-open",
        "unbalanced-close",
        "typo-no-colon",
        "blank-no-colon",
        "emphasis",
        "nested-ok",
        "unconfigured",
    ],
)
def test_malformed_topic_is_flagged_and_hides_nothing(text: str, codes: list[str]) -> None:
    """Regression (P3-35, topic-grammar): an unbalanced or blank topic declares no node.

    A configured type with a colon gets W_MALFORMED_HEADER; without a colon, or in
    single asterisks, the span gets the warning it would get with a good topic.
    """
    assert [w.code for w in _lint(text)] == codes


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("**Claim (1) and Claim (2)** prose.\n", []),
        ("**Risk (a) (b) (c)** text.\n", []),
        ("**Decision (a) (b):** x.\n", ["W_MALFORMED_HEADER"]),
        ("**Claim (1) and Claim (2):** z.\n", ["W_MALFORMED_HEADER"]),
    ],
    ids=["two-groups-no-colon", "three-groups-no-colon", "two-groups", "claim-and-claim"],
)
def test_topic_of_several_groups_needs_the_colon(text: str, codes: list[str]) -> None:
    """Regression (P4-26, header-topic-groups): a topic of several parenthesised groups
    is prose without the terminal colon; with it, W_MALFORMED_HEADER names the rule."""
    ws = _lint(text)
    assert [w.code for w in ws] == codes
    assert all("one parenthesised group" in w.message for w in ws)


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("**Claim (A) [@REQ#3]:** a.\n", ["W_MALFORMED_HEADER"]),
        ("**Claim (C) [@ok] [@REQ!4]:** c.\n", ["W_MALFORMED_HEADER"]),
        ("**Claim (D) [@a b]:** d.\n", ["W_MALFORMED_HEADER"]),
        ("**Decision [Q-x] (E) [@]:** e.\n", ["W_MALFORMED_HEADER"]),
        ("**Claim (F) [REQ]:** f.\n", ["W_MALFORMED_HEADER"]),
        ("**Claim (B):** b. [-> @REQ#3 (supports)]\n", []),
        ("**Claim (G) [@REQ_3]:** g.\n", []),
        ("**Claim (H) [@x.y:z-1] [@W2]:** h.\n", []),
        ("**Note (D) [@REQ#9]:** unconfigured type is prose.\n", []),
    ],
    ids=[
        "hash",
        "one-good-one-bad",
        "space",
        "empty",
        "no-at",
        "citation-stays-prose",
        "good",
        "two-good",
        "unconfigured",
    ],
)
def test_malformed_alias_is_flagged(text: str, codes: list[str]) -> None:
    """Regression (P4-9, header-alias-grammar / header-alias-scope): a header whose alias
    tag breaks the Alias grammar declares no node and gets W_MALFORMED_HEADER."""
    ws = _lint(text)
    assert [w.code for w in ws] == codes
    assert all("alias" in w.message for w in ws)


@pytest.mark.parametrize(
    ("text", "code", "quote"),
    [
        ("__Decision (a(b):__ x.\n", "W_MALFORMED_HEADER", "__Decision (a(b):__"),
        ("**Decision (a(b)**: x.\n", "W_MALFORMED_HEADER", "**Decision (a(b)**:"),
        ("__Decision ( )__: x.\n", "W_MALFORMED_HEADER", "__Decision ( )__:"),
        ("**Decision (a) (b)**: x.\n", "W_MALFORMED_HEADER", "**Decision (a) (b)**:"),
        ("**Claim (A) [@REQ#3]**: x.\n", "W_MALFORMED_HEADER", "**Claim (A) [@REQ#3]**:"),
        ("__Claim (A) [@REQ#3]:__ x.\n", "W_MALFORMED_HEADER", "__Claim (A) [@REQ#3]:__"),
        ("**Decisoin ( ):** x.\n", "W_SUSPECTED_TYPO", "**Decisoin ( ):**"),
        ("**Decisoin [Core] (a):** x.\n", "W_SUSPECTED_TYPO", "**Decisoin [Core] (a):**"),
        ("**Decisoin (a) [@x]:** x.\n", "W_SUSPECTED_TYPO", "**Decisoin (a) [@x]:**"),
        ("__Decisoin (a)__: x.\n", "W_SUSPECTED_TYPO", "__Decisoin (a)__:"),
        ("__Decision (a)__ x.\n", "W_MISSING_COLON", "__Decision (a)__"),
    ],
)
def test_strong_header_message_quotes_the_header_as_written(
    text: str, code: str, quote: str
) -> None:
    """Regression (P4-27, lint-message-fixes): the quote keeps the header's own
    delimiters, its spaces, its qualifier and alias, and the colon where it stands."""
    ws = _lint(text)
    assert [w.code for w in ws] == [code]
    assert f"'{quote}'" in ws[0].message
    if code == "W_SUSPECTED_TYPO":
        assert "Did you mean 'Decision'?" in ws[0].message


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


@pytest.mark.parametrize(
    ("opening", "tag", "closing"),
    [
        ("**Decision (", " [@a]", " x:** y.\n"),
        ("**Claim (", " [a]", " x:** y.\n"),
        ("*Decision (", " [@a]", " x:* y.\n"),
    ],
    ids=["strong-alias-tags", "strong-bare-tags", "emphasis-alias-tags"],
)
def test_header_with_long_alias_tag_run_lints_in_linear_time(
    opening: str, tag: str, closing: str
) -> None:
    """Regression (P4-25, P5-44, P5-53): a run of alias tags not at the header's end,
    in a Strong or an emphasis header, is scanned once, not from every start.

    Sixteen times the tags take 14-18 times the CPU time with the fix and 103-200
    times before it (P5-67, measured idle and under load); the bound sits between.
    """
    small, big = (opening + tag * n + closing for n in (300, 4800))
    assert lint_text(small, _CONFIG, file_path="test.md") == []
    ratio = _cpu_time_per_call(lambda: lint_text(big, _CONFIG)) / _cpu_time_per_call(
        lambda: lint_text(small, _CONFIG)
    )
    assert ratio < 40


def test_citation_list_item_that_is_not_a_target_is_reported() -> None:
    """Regression (P5-40, citation-list-items, citation-list-items-scope): each non-empty
    list item that is not a target is W_MALFORMED_CITATION, quoted, at its citation's
    line, only in a bracket that holds a valid target; empty items and clauses are not."""

    def found(text: str) -> list[tuple[int, str]]:
        return [
            (w.line, w.message.split("'")[1])
            for w in lint_text("**Claim (A):** a.\n\n" + text + "\n", _CONFIG)
            if w.code == "W_MALFORMED_CITATION"
        ]

    assert found("x [-> @claim:a, junk, , @claim:b (supports)].") == [(3, "junk")]
    assert found("x [-> @claim:a, junk1, junk2 (supports)].") == [(3, "junk1"), (3, "junk2")]
    assert found("x [-> junk (supports); @claim:a].") == [(3, "junk")]
    assert found("x [-> @claim:a, @REQ#3].") == [(3, "@REQ#3")]
    assert found("y\nx [-> @claim:a,\njunk].") == [(4, "junk")]
    assert found("x [-> @claim:a;; @claim:b (refines);].") == []
    assert found("x [-> @claim:a, file.md#@x, @claim:b].") == []
    for prose in (
        "x [-> @REQ#3 (supports)].",
        "x [-> not a target (bogus)].",
        "x [-> @claim:a (Supports)].",
        "x `[-> @claim:a, junk]`.",
    ):
        assert found(prose) == []


@pytest.mark.parametrize("citation", ["[-> ,; @claim:a]", "[-> @claim:a; ,]"])
def test_clause_of_empty_list_items_is_ignored(citation: str) -> None:
    """Regression (P6-33, citation-list-items): a clause made only of empty list items
    is ignored like an empty clause: the target stands and nothing is reported."""
    prose = f"x {citation}."
    assert [t for _, targets, _ in citation_clauses(prose) for t in targets] == ["@claim:a"]
    warnings = lint_text("**Claim (A):** a.\n\n" + prose + "\n", _CONFIG)
    assert [w for w in warnings if w.code == "W_MALFORMED_CITATION"] == []


def test_relation_only_clause_keeps_the_parse_and_is_reported() -> None:
    """Regression (P6-39, relation-only-clause): a clause that holds only a relation keeps
    the parse: the other clauses stand, the relation gives no edge and no
    W_UNKNOWN_RELATION, and lint reports W_MALFORMED_CITATION quoting it. A bracket with
    no valid target stays prose."""
    config = {**_CONFIG, "relations": ["supports"]}
    prose = "x [-> @claim:a (supports); (refutes)]."
    clauses = citation_clauses(prose)
    assert [(rel, t) for rel, targets, _ in clauses for t in targets] == [("supports", "@claim:a")]
    warnings = lint_text("**Claim (A):** a.\n\n" + prose + "\n", config)
    malformed = [
        (w.line, w.message.split("'")[1]) for w in warnings if w.code == "W_MALFORMED_CITATION"
    ]
    assert malformed == [(3, "(refutes)")]
    assert not any(w.code == "W_UNKNOWN_RELATION" for w in warnings)
    bare = lint_text("**Claim (A):** a.\n\nx [-> (refutes)].\n", config)
    assert [w for w in bare if w.code == "W_MALFORMED_CITATION"] == []


def test_brackets_after_topic_that_are_no_alias_tag_run_are_malformed_header() -> None:
    """Regression (P5-41, header-alias-scope): a configured type, a colon and brackets
    after the topic that are no run of ' [@Alias]' tags give one W_MALFORMED_HEADER."""
    for header in (
        "**Claim (A) [@a[b]]:**",
        "**Claim (A) [[@a]]:**",
        "**Claim (A) [@a]]:**",
        "**Claim (A) [@ok][@b#]:**",
        "**Claim (A)[@REQ#3]:**",
        "**Claim (A) [@a#] x:**",
    ):
        ws = _lint(header + " a.\n")
        assert [w.code for w in ws] == ["W_MALFORMED_HEADER"], header
        assert f"'{header}'" in ws[0].message
    for text in (
        "**Claim (A) and more:** x.",
        "**Claim (A) [@ok] [@b]:** x.",
        "**Claim (A):** [x] y.",
        "**Foo (A) [@a[b]]:** a.",
    ):
        assert _lint(text + "\n") == [], text


def test_broken_alias_tag_hides_no_other_header_warning() -> None:
    """Regression (P5-49, alias-warnings-shown): a header whose alias tag is broken gets
    the warnings its span would get otherwise, each quoting the header."""
    cases = {
        "**Requirement [Zzz] (E) [@a#]:** e.": ["W_MALFORMED_HEADER", "W_UNKNOWN_QUALIFIER"],
        "**Requirement [Zzz] (E) [REQ]:** e.": ["W_MALFORMED_HEADER", "W_UNKNOWN_QUALIFIER"],
        "**Claimm (A) [@REQ#3]:** a.": ["W_SUSPECTED_TYPO"],
        "**Claim (A) [@REQ#3]** a.": ["W_MISSING_COLON"],
        "**Claimm (A) [@REQ#3]** a.": ["W_MISSING_COLON"],
        "**Claimm (A) [@a[b]]:** a.": ["W_SUSPECTED_TYPO"],
        "**Claim (A) [@a[b]]** a.": ["W_MISSING_COLON"],
    }
    for text, codes in cases.items():
        ws = _lint(text + "\n")
        assert [w.code for w in ws] == codes, text
        header = text.rsplit(" ", 1)[0]
        assert f"'{header}'" in ws[0].message, text
    assert [w.code for w in _lint("**Note (D) [@REQ#9]:** x.\n")] == []


def test_lazy_prose_line_with_no_valid_edge_line_gets_no_warning() -> None:
    """Regression (P5-47): a lazy line is reported when it is an '[edge:' line, not for
    being lazy; a lazy line of prose is reported only beside a valid edge line."""
    assert _lint("> Context\nlazy prose\n") == []


def test_topic_with_two_closes_below_the_outer_pair_breaks_the_balance_rule() -> None:
    """Regression (P5-47): a topic of several groups closes the outer '(' once; one that
    closes it twice is unbalanced, though its counts end equal."""
    ws = _lint("**Decision (a)) ((b):** x.\n")
    assert [w.code for w in ws] == ["W_MALFORMED_HEADER"]
    assert "have balanced parentheses" in ws[0].message
    assert "one parenthesised group" not in ws[0].message


def test_edge_line_with_fewer_quote_markers_than_its_depth_lints_as_lazy() -> None:
    """Regression (P5-42, P5-43, lazy-line-depth): '> [edge: ...]' after '> > Context'
    gets one W_MALFORMED_EDGE as a lazy line, the codes a lazy line with no '>' gets;
    the prose beside it gets none."""
    head = "**Claim (A):** a.\n\n> > Context\n"
    for line in (
        "[edge: supports] -> @claim:a",
        "[edge: Supports] -> @claim:a",
        "[edge: supports] -> my dir/x.md#@claim:a",
        "[edge: frobs] -> @claim:a",
    ):
        ws = _lint(head + "> " + line + "\n")
        lazy = [w for w in ws if w.code == "W_MALFORMED_EDGE"]
        assert [w.line for w in lazy] == [4], line
        assert "lazy continuation line" in lazy[0].message
        assert "no '>' of its own" not in lazy[0].message
        assert [w.code for w in ws] == [w.code for w in _lint(head + line + "\n")], line
        assert all(w.line == 4 for w in ws), line
    ws = _lint(head + "> [edge: supports] -> @claim:a\n")
    assert "as many '>' as the blockquote's depth" in ws[0].message


def test_lazy_edge_line_hint_depends_on_whether_it_has_a_gt() -> None:
    """Regression (P6-40, lazy-line-hint): a lazy '[edge:' line with some '>' but fewer
    than its depth gets the hint to write it with as many '>' as the depth; a lazy line
    with no '>' gets the add-the-'>' hint."""
    head = "**Claim (A):** a.\n\n> > > Context\n"
    with_gt = _lint(head + "> > [edge: supports] -> @claim:a\n")
    edge = [w for w in with_gt if w.code == "W_MALFORMED_EDGE"]
    assert [w.line for w in edge] == [4]
    assert "as many '>' as the blockquote's depth" in edge[0].message
    assert "Add the '>'" not in edge[0].message
    no_gt = _lint(head + "[edge: supports] -> @claim:a\n")
    edge = [w for w in no_gt if w.code == "W_MALFORMED_EDGE"]
    assert [w.line for w in edge] == [4]
    assert "Add the '>'" in edge[0].message
    assert "as many" not in edge[0].message


def test_lazy_invalid_edge_line_hint_depends_on_whether_it_has_a_gt() -> None:
    """Regression (P6-40, lazy-line-hint-scope): a lazy '[edge:' line with some '>' whose
    form is no valid edge names the depth where a lazy line with no '>' names the '>', and
    each keeps what follows those words: the line's own message, or 'fix the line too'
    beside the W_UNQUOTED_PATH_WITH_SPACES it keeps. A line with two '>' at depth 3 has
    some '>' too, and the note says which the line has (P7-43)."""
    with_gt = "Writing it with as many '>' as the blockquote's depth does not make it one"
    no_gt = "Adding the '>' does not make it one"
    for line, follows, others in (
        ("[edge: Supports] -> @claim:a", ": ", []),
        ("[edge: supports] -> my dir/x.md#@claim:a", ": fix the line too.", ["W_UNQUOTED_PATH_WITH_SPACES"]),
    ):
        own = next(
            (
                w.message
                for w in _lint("**Claim (A):** a.\n\n> " + line + "\n")
                if w.code == "W_MALFORMED_EDGE"
            ),
            "",
        )
        for head, marker, hint, other, has in (
            ("> > Context\n", "> ", with_gt, no_gt, "fewer '>' than its blockquote depth"),
            ("> > > Context\n", "> > ", with_gt, no_gt, "fewer '>' than its blockquote depth"),
            ("> Context\n", "", no_gt, with_gt, "no '>' of its own"),
        ):
            ws = _lint("**Claim (A):** a.\n\n" + head + marker + line + "\n")
            edge = [w for w in ws if w.code == "W_MALFORMED_EDGE"]
            assert [w.line for w in edge] == [4], line
            assert f"{hint}{follows}{own}" in edge[0].message
            assert other not in edge[0].message
            assert f"' has {has} (a lazy continuation line)" in edge[0].message, (head, line)
            assert [w.code for w in ws if w.code != "W_MALFORMED_EDGE"] == others


def test_malformed_edge_line_says_it_gives_no_edge_not_that_it_is_ignored() -> None:
    """Regression (P6-38, H14g): a W_MALFORMED_EDGE for a prose line beside a valid edge
    line, or for an '[edge:' line that is not valid, says the line gives no edge: the
    citations on a prose line still count, so 'is ignored' would mislead."""
    beside = _lint(
        "**Claim (A):** a.\n\n> [edge: supports] -> @claim:a\n> see [-> @claim:a (refutes)]\n"
    )
    assert [w.line for w in beside if w.code == "W_MALFORMED_EDGE"] == [4]
    alone = _lint("**Claim (A):** a.\n\n> [edge: supports] @claim:a\n")
    for ws in (beside, alone):
        message = next(w.message for w in ws if w.code == "W_MALFORMED_EDGE")
        assert "gives no F6" in message
        assert "is ignored" not in message


def test_emphasis_suggestion_keeps_a_backslash_before_the_topic_close(tmp_path: Path) -> None:
    """Regression (P6-20): the suggested Strong header declares what the Strong form of the
    header declares; a backslash before the topic's ')' keeps its escape, and the bracket
    escape stays in the topic."""
    for text in (
        "*Decision (C:\\\\):* x.",
        "*Decision (\\\\):* x.",
        "*Decision [Accepted] (C:\\\\):* x.",
        "*Claim (A) [@ok]:* x.",
        "*Decision [Accepted] (a \\[x\\](y) b):* x.",
    ):
        message = _lint(text + "\n")[0].message
        suggested = message.split("Use '", 1)[1][: -len("'.")]
        strong = "*" + text.split(":*")[0] + ":**" + text.split(":*")[1]
        declared = []
        for source in (suggested + " x.", strong):
            doc = tmp_path / "d.md"
            doc.write_text(source + "\n", encoding="utf-8")
            ir = parse(str(doc), _CONFIG)
            declared.append(
                [(n, a.topic, a.qualifier, a.aliases, a.lead_sentence) for n, a in ir.attrs.items()]
            )
        assert declared[0] == declared[1] != [], text
    assert "Use '**Claim (A) [@ok]:**'." in _lint("*Claim (A) [@ok]:* x.\n")[0].message


def test_header_warning_quotes_an_escaped_or_encoded_colon_as_written() -> None:
    """Regression (P6-21): the terminal colon after the closer is quoted as the source
    writes it, also as '\\:' or a character reference."""
    for text, quote in (
        ("**Decisoin (a)**\\: x.", "**Decisoin (a)**\\:"),
        ("**Decisoin (a)**&#58; x.", "**Decisoin (a)**&#58;"),
        ("*Decision (a)*&#58; x.", "*Decision (a)*&#58;"),
        ("**Claim (A) [@a#]**&#58; a.", "**Claim (A) [@a#]**&#58;"),
        ("**Decisoin (a)**&colon; x.", "**Decisoin (a)**&colon;"),
        ("**Decisoin (a)**&#x3A; x.", "**Decisoin (a)**&#x3A;"),
        ("**Decisoin (a)**: x.", "**Decisoin (a)**:"),
        ("*Decision (a)*: x.", "*Decision (a)*:"),
    ):
        ws = _lint(text + "\n")
        assert len(ws) == 1, text
        assert ws[0].message.startswith(f"'{quote}' "), (text, ws[0].message)


def test_hard_break_header_declaration_lints_clean() -> None:
    """P3-29 control: '**Claim\\' + newline + '(A):** a.' declares @claim:a, so nothing is flagged."""
    assert lint_text("**Claim\\\n(A):** a.\n", _CONFIG, file_path="test.md") == []


# ===========================================================================
# Scanner 3: W_UNKNOWN_QUALIFIER (S12 [qualifier-policy])
# ===========================================================================


def test_unknown_qualifier_fires() -> None:
    """Unconfigured qualifier emits advisory W_UNKNOWN_QUALIFIER."""
    ws = _lint("""\
        **Sub-question [Design] (Hit Rate):** What is the hit rate?
    """)
    assert any(w.code == "W_UNKNOWN_QUALIFIER" for w in ws)
    assert any("Qualifier 'Design' is not configured" in w.message for w in ws)


def test_known_qualifier_no_warning() -> None:
    """Configured qualifier emits no warning."""
    ws = _lint("""\
        **Sub-question [Empirical] (Hit Rate):** What is the hit rate?
    """)
    assert not any(w.code == "W_UNKNOWN_QUALIFIER" for w in ws)


# ===========================================================================
# Scanner 4: Citation Arrow Delimiters (F4 [untyped-citation] to F6 [cross-boundary-edge], S6 [citation-grammar])
# ===========================================================================


def test_ascii_arrow_is_valid_and_emits_no_warning() -> None:
    """F4 [untyped-citation] to F6 [cross-boundary-edge]: ASCII -> is first-class and must NOT produce warnings."""
    ws = _lint("""\
        **Decision (auth):** Migrate. [-> @requirement:compliance]
    """)
    assert [w.code for w in ws] == ["H_UNTYPED_ARROW"]  # a hint, no warning


def test_unicode_arrow_is_valid_and_emits_no_warning() -> None:
    """F4 [untyped-citation] to F6 [cross-boundary-edge]: Unicode → is first-class and emits no warnings."""
    ws = _lint("""\
        **Decision (auth):** Migrate. [→ @requirement:compliance]
    """)
    assert [w.code for w in ws] == ["H_UNTYPED_ARROW"]  # a hint, no warning


def test_unspaced_arrow_fires_warning() -> None:
    """Missing whitespace between arrow and target emits W_UNSPACED_ARROW."""
    ws_ascii = _lint("""\
        **Decision (auth):** Migrate. [->@requirement:compliance]
    """)
    assert any(w.code == "W_UNSPACED_ARROW" for w in ws_ascii)

    ws_unicode = _lint("""\
        **Decision (auth):** Migrate. [→@requirement:compliance]
    """)
    assert any(w.code == "W_UNSPACED_ARROW" for w in ws_unicode)


def test_unspaced_arrow_fires_only_in_a_closed_bracket_with_a_valid_target() -> None:
    """Regression (P6-32, unspaced-arrow-scope): W_UNSPACED_ARROW is reported only in a
    closed bracket that holds a valid target, the citation the parser reads; a bracket
    with no valid target, or an unclosed one, is prose and gets no warning."""

    def unspaced(prose: str) -> list[int]:
        warnings = lint_text("**Claim (A):** a.\n\n" + prose + "\n", _CONFIG)
        return [w.line for w in warnings if w.code == "W_UNSPACED_ARROW"]

    assert unspaced("x [->@claim:a, junk].") == [3]
    assert unspaced("x [->junk (supports)].") == []
    assert unspaced("x [->@REQ#3].") == []
    assert unspaced("x [->@claim:a") == []


# ===========================================================================
# Scanner 5: W_UNQUOTED_PATH_WITH_SPACES (S7 [edge-block-grammar] F6 [cross-boundary-edge])
# ===========================================================================


def test_unquoted_path_with_spaces_fires() -> None:
    """F6 [cross-boundary-edge] file paths containing whitespace emit W_UNQUOTED_PATH_WITH_SPACES."""
    ws = _lint("""\
        > [edge: implements] -> specs/core systems/storage.md#@req:audit
    """)
    assert any(w.code == "W_UNQUOTED_PATH_WITH_SPACES" for w in ws)


def test_unspaced_arrow_inside_code_span_is_not_flagged() -> None:
    """H14c: `[->@x]` in a code span is not a citation, so it is not a W_UNSPACED_ARROW."""
    ws = _lint("""\
        # Doc

        **Claim (B):** b. Example: `[->@claim:a]`
    """)
    assert not any(w.code == "W_UNSPACED_ARROW" for w in ws)


def test_unicode_arrow_edge_block_path_check_fires() -> None:
    """H11: the path check reads a `→` line through the loose pattern.

    The strict pattern rejects a path with spaces, so a linter that used it would
    report nothing here. The line is reported once, as a path problem.
    """
    ws = _lint("""\
        > [edge: implements] → specs/core systems/storage.md#@req:audit
    """)
    assert [w.code for w in ws] == ["W_UNQUOTED_PATH_WITH_SPACES"]


# ===========================================================================
# Scanner 6: W_MALFORMED_EDGE (H14g, `[edge:` lines; edge-block-quote)
# ===========================================================================


@pytest.mark.parametrize(
    "line",
    [
        "> [edge: supports] → @claim:a (see appendix)",
        "> [edge: supports] => @claim:a",
        "> [edge: supports] -→ @claim:a",
        "> [edge: supports] ⟶ @claim:a",
        "> [edge: Supports] -> @claim:a",
        "> [edge: supports] -> claim:a",
        "> [edge: supports] - > @claim:a",
    ],
    ids=["appendix", "fat-arrow", "dash-unicode-arrow", "long-arrow", "capital-rel", "no-at", "dash-gt"],
)
def test_blockquote_edge_line_the_parser_drops_is_flagged(line: str) -> None:
    """H14g: a blockquote `[edge:` line that the parser does not turn into an edge is flagged."""
    ws = _lint("# Doc\n\n**Claim (A):** a.\n\n" + line + "\n")
    assert [w.code for w in ws] == ["W_MALFORMED_EDGE"]


def test_valid_blockquote_edge_lines_are_not_flagged() -> None:
    """H14g control: well-formed edge lines, including consecutive ones, are not flagged."""
    ws = _lint("""\
        # Doc

        **Claim (A):** a.

        > [edge: supports] -> @claim:a
        > [edge: refines] → @claim:a
    """)
    assert not any(w.code == "W_MALFORMED_EDGE" for w in ws)


def test_edge_line_after_nested_blockquote_is_flagged() -> None:
    """H14g: an edge line of the outer blockquote after a nested one is still checked."""
    ws = _lint("""\
        # Doc

        **Claim (A):** a.

        > outer text
        >
        > > inner text
        >
        > [edge: supports] => @claim:a
    """)
    assert [w.code for w in ws] == ["W_MALFORMED_EDGE"]


def test_edge_line_mixed_with_prose_is_flagged() -> None:
    """P2-2: the valid edge line counts; the prose line beside it is flagged (H14g)."""
    ws = _lint("""\
        # Doc

        **Claim (A):** a.

        > Prose line
        > [edge: supports] -> @claim:a
    """)
    assert [w.code for w in ws] == ["W_MALFORMED_EDGE"]


def test_blockquote_edge_warnings_name_their_own_line() -> None:
    """Regression (P2-3): each warning names its line, not the paragraph's first line."""
    ws = _lint("""\
        # Doc

        **Claim (A):** a.

        > [edge: supports] -> @claim:a
        > [edge: supports] => @claim:a
        > Prose line
        > [edge: implements] -> specs/core systems/storage.md#@req:audit
    """)
    assert [(w.code, w.line) for w in ws] == [
        ("W_MALFORMED_EDGE", 6),
        ("W_MALFORMED_EDGE", 7),
        ("W_UNQUOTED_PATH_WITH_SPACES", 8),
    ]


@pytest.mark.parametrize(
    "block",
    [
        "[edge: supports] -> @claim:a",
        "- [edge: supports] -> @claim:a",
        "[edge: implements] -> specs/core systems/storage.md#@req:audit",
        "> ## [edge: supports] -> @claim:a",
        "> - [edge: supports] -> @claim:a",
    ],
    ids=[
        "paragraph",
        "list-item",
        "path-with-spaces",
        "heading-in-blockquote",
        "list-item-in-blockquote",
    ],
)
def test_edge_line_outside_blockquote_is_flagged(block: str) -> None:
    """edge-block-quote: an `[edge:` line outside a blockquote paragraph gives no edge and is flagged once.

    A heading (P3-22) or list item (blockquote-list-edge, P3-28) inside a blockquote
    is not a blockquote paragraph.
    """
    ws = _lint("# Doc\n\n**Claim (A):** a.\n\n" + block + "\n")
    assert [(w.code, w.line) for w in ws] == [("W_MALFORMED_EDGE", 5)]


@pytest.mark.parametrize(
    "block",
    [
        "> [edge: supports] -> @claim:a",
        "- **Claim (D):** d.\n\n  > [edge: supports] -> @claim:a",
    ],
    ids=["blockquote", "blockquote-in-item"],
)
def test_blockquote_paragraph_edge_line_is_clean(block: str) -> None:
    """blockquote-list-edge control: a blockquote paragraph, also inside a list item, is F6."""
    assert _lint("# Doc\n\n**Claim (A):** a.\n\n" + block + "\n") == []


def test_each_edge_line_outside_blockquote_is_flagged_at_its_line() -> None:
    """edge-block-quote: one W_MALFORMED_EDGE per `[edge:` line; the prose line is not flagged."""
    ws = _lint("""\
        # Doc

        **Claim (A):** a.
        [edge: supports] -> @claim:a
        Prose line
        [edge: refines] → @claim:a
    """)
    assert [(w.code, w.line) for w in ws] == [
        ("W_MALFORMED_EDGE", 4),
        ("W_MALFORMED_EDGE", 6),
    ]


def test_each_unspaced_arrow_is_flagged_at_its_line() -> None:
    """Regression (P4-37): one W_UNSPACED_ARROW per unspaced arrow, at its own line,
    also two on one line and in a list item; '[->]' and spaced arrows get none."""
    ws = _lint("""\
        **Claim (A):** a.

        **Claim (B):** b [->@claim:a]
        more prose
        and [->@claim:a] again [→@claim:a].

        - item [->@claim:a]
          next [->@claim:a] and [-> @claim:a] and [->]
    """)
    assert [(w.code, w.line) for w in ws if w.code != "H_UNTYPED_ARROW"] == [
        ("W_UNSPACED_ARROW", n) for n in (3, 5, 5, 7, 8)
    ]


_SRC = "**Claim (S):** s.\n\n"


@pytest.mark.parametrize(
    ("text", "edges", "warned"),
    [
        ("> **Claim (E):** e.\n[edge: supports] -> @claim:a\n", [], [2]),
        (
            _SRC + "> [edge: supports] -> @claim:a\n[edge: supports] -> @claim:b\n",
            [("@claim:s", "@claim:a", "supports")],
            [4],
        ),
        ("- > **Claim (G):** g.\n  [edge: supports] -> @claim:a\n", [], [2]),
        (
            _SRC + "> [edge: supports] -> @claim:b\n   [edge: zzz] -> @claim:b\n",
            [("@claim:s", "@claim:b", "supports")],
            [4],
        ),
        ("---\ntitle: t\n---\n> **Claim (E):** e.\n[edge: supports] -> @claim:a\n", [], [5]),
        ("> **Claim (E):** e.\r\n[edge: supports] -> @claim:a\r\n", [], [2]),
        ("> **Claim (E):** e.\r[edge: supports] -> @claim:a\r", [], [2]),
    ],
    ids=[
        "after-declaration",
        "after-valid-edge",
        "blockquote-in-item",
        "unknown-relation",
        "frontmatter",
        "crlf",
        "cr",
    ],
)
def test_lazy_edge_line_is_not_f6(
    tmp_path: Path, text: str, edges: list[tuple[str, str, str]], warned: list[int]
) -> None:
    """Regression (P4-29, edge-block-lazy-line): an F6 line needs its own '>'.

    A lazy continuation line of a blockquote paragraph gives no edge and no
    W_UNKNOWN_RELATION; it lints W_MALFORMED_EDGE at its own line with a hint to
    add the '>', in parser and linter alike, and the line above is not flagged.
    """
    doc = tmp_path / "lazy.md"
    doc.write_bytes(text.encode("utf-8"))
    assert parse(str(doc)).cross_edges == edges
    ws = lint_text(text, load_config(None), file_path="lazy.md")
    assert [(w.code, w.line) for w in ws] == [("W_MALFORMED_EDGE", n) for n in warned]
    assert all("'>'" in w.message and "own" in w.message for w in ws)


def test_valid_path_no_warning() -> None:
    """Hyphenated or underscored paths emit no warning."""
    ws = _lint("""\
        > [edge: implements] -> specs/core-systems/storage.md#@req:audit
    """)
    assert not any(w.code == "W_UNQUOTED_PATH_WITH_SPACES" for w in ws)


# ===========================================================================
# Isolation Rules (FR5 [markdown-pattern-collision], FR6 [code-fence-isolation])
# ===========================================================================


def test_code_fences_completely_isolated() -> None:
    """FR6 [code-fence-isolation]: Declarations inside fenced code blocks never emit linter warnings."""
    ws = _lint("""\
        ```markdown
        - **Decisoin (auth):** Inside code block.
        - **Decision (auth)** Missing colon inside fence.
        > [edge: implements] -> path with spaces/doc.md#@node
        [->@unspaced]
        ```
    """)
    assert len(ws) == 0


def test_gfm_alerts_ignored_by_linter() -> None:
    """FR5 [markdown-pattern-collision]: Alerts like [!NOTE] or [!TIP] are prose blockquotes, not node typos."""
    ws = _lint("""\
        > [!NOTE]
        > This is an ordinary note.
        > [!TIP]
        > Helpful tip.
    """)
    assert len(ws) == 0


def test_line_number_accuracy_with_frontmatter() -> None:
    """Line numbers accurately reflect source lines after YAML frontmatter."""
    ws = _lint("""\
        ---
        title: Frontmatter
        author: Team
        ---

        # Section

        - **Decision (ok):** Line 8.
        - **Decisoin (typo):** Line 9.
    """)
    typos = [w for w in ws if w.code == "W_SUSPECTED_TYPO"]
    assert len(typos) == 1
    assert typos[0].line == 9


# ===========================================================================
# W_EMPHASIS_HEADER (S5 [compiler-linter-split], emphasis-header)
# ===========================================================================


class EmphasisCase(NamedTuple):
    """One paragraph or block, linted with the packaged config (emphasis-header).

    line is the line of its one W_EMPHASIS_HEADER in the block, None when it lints
    no warning; quote and shape are the header as the message quotes it and the
    shape it names. suggestion is the Strong header the message suggests and node
    the node that header declares; with no suggestion, wrong is the part of the
    header the message names as malformed too ('topic' or 'alias').
    """

    block: str
    line: int | None = None
    quote: str = ""
    shape: str = ""
    suggestion: str | None = None
    node: str | None = None
    wrong: str = ""


_ASTERISKS = "single asterisks"
_UNDERSCORES = "single underscores"
_AROUND_STRONG = "emphasis around Strong"


def _flagged(
    block: str, quote: str, shape: str, suggestion: str, node: str, line: int = 1
) -> EmphasisCase:
    return EmphasisCase(block, line, quote, shape, suggestion, node)


def _malformed(block: str, quote: str, shape: str, wrong: str) -> EmphasisCase:
    return EmphasisCase(block, 1, quote, shape, wrong=wrong)


# Shared with the CLI layer on both runners (tests/test_integration.py), which lints
# them as one document (emphasis_header_doc). The unclosed comment runs to the end
# of the document, so it stays last.
EMPHASIS_HEADER_CASES: dict[str, EmphasisCase] = {
    "asterisks": _flagged(
        "*Decision (auth6):* a.", "*Decision (auth6):*", _ASTERISKS,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "underscores": _flagged(
        "_Decision (auth6):_ a.", "_Decision (auth6):_", _UNDERSCORES,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "triple-asterisks": _flagged(
        "***Decision (auth6):*** a.", "***Decision (auth6):***", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "underscore-around-strong": _flagged(
        "_**Decision (auth6):**_ a.", "_**Decision (auth6):**_", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "triple-underscores": _flagged(
        "___Decision (auth6):___ a.", "___Decision (auth6):___", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "asterisk-around-strong-underscores": _flagged(
        "*__Decision (auth6):__* a.", "*__Decision (auth6):__*", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "asterisks-colon-outside": _flagged(
        "*Decision (auth6)*: a.", "*Decision (auth6)*:", _ASTERISKS,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "underscores-colon-outside": _flagged(
        "_Decision (auth6)_: a.", "_Decision (auth6)_:", _UNDERSCORES,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "triple-asterisks-colon-outside": _flagged(
        "***Decision (auth6)***: a.", "***Decision (auth6)***:", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "underscore-around-strong-colon-outside": _flagged(
        "_**Decision (auth6)**_: a.", "_**Decision (auth6)**_:", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "colon-between-closers": _flagged(
        "***Decision (auth6)**:* a.", "***Decision (auth6)**:*", _AROUND_STRONG,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "line-break": _flagged(
        "*Decision\n(auth6):* a.", "*Decision (auth6):*", _ASTERISKS,
        "**Decision (auth6):**", "@decision:auth6",
    ),
    "code-span": _flagged(
        "*Decision (`a`):* a.", "*Decision (`a`):*", _ASTERISKS,
        "**Decision (a):**", "@decision:a",
    ),
    "nested-topic": _flagged(
        "*Decision (a (b)):* a.", "*Decision (a (b)):*", _ASTERISKS,
        "**Decision (a (b)):**", "@decision:a-b",
    ),
    "list-item": _flagged(
        "- *Claim (thesis):* In a list item.", "*Claim (thesis):*", _ASTERISKS,
        "**Claim (thesis):**", "@claim:thesis",
    ),
    "alias": _flagged(
        "*Claim (A) [@ok]:* a.", "*Claim (A) [@ok]:*", _ASTERISKS,
        "**Claim (A) [@ok]:**", "@claim:a",
    ),
    "second-line-of-a-list": _flagged(
        "- One.\n- *Claim (second):* b.", "*Claim (second):*", _ASTERISKS,
        "**Claim (second):**", "@claim:second", line=2,
    ),
    "topic-unbalanced": _malformed(
        "*Decision (a(b):* a.", "*Decision (a(b):*", _ASTERISKS, "topic"
    ),
    "topic-blank": _malformed("*Decision ( ):* a.", "*Decision ( ):*", _ASTERISKS, "topic"),
    "topic-groups": _malformed(
        "*Decision (a) (b):* a.", "*Decision (a) (b):*", _ASTERISKS, "topic"
    ),
    "alias-asterisks": _malformed(
        "*Claim (A) [@REQ#3]:* a.", "*Claim (A) [@REQ#3]:*", _ASTERISKS, "alias"
    ),
    "alias-underscores": _malformed(
        "_Claim (A) [@REQ#3]:_ a.", "_Claim (A) [@REQ#3]:_", _UNDERSCORES, "alias"
    ),
    "alias-triple-asterisks": _malformed(
        "***Claim (A) [@REQ#3]:*** a.", "***Claim (A) [@REQ#3]:***", _AROUND_STRONG, "alias"
    ),
    "alias-colon-outside": _malformed(
        "*Claim (A) [@REQ#3]*: a.", "*Claim (A) [@REQ#3]*:", _ASTERISKS, "alias"
    ),
    # Quiet: no configured type, no terminal colon, not at the start, or Strong.
    "typo": EmphasisCase("*Decisoin (auth6):* a."),
    "unconfigured": EmphasisCase("*Note (aside):* unconfigured type is prose."),
    "unconfigured-bad-alias": EmphasisCase("*Note (D) [@REQ#9]:* d."),
    "bad-alias-no-colon": EmphasisCase("*Claim (A) [@REQ#3]* a."),
    "no-colon": EmphasisCase("*Decision (auth6)* prose."),
    "mid-paragraph": EmphasisCase("Prose with *Decision (auth):* mid-paragraph."),
    "just-emphasis": EmphasisCase("*just emphasis:* text."),
    "strong-groups-no-colon": EmphasisCase("**Claim (1) and Claim (2)** prose."),
    "strong-header": EmphasisCase("**Decision (c (d)):** a node."),
    # Quiet: the qualified form '(Type — Qualifier) Topic' is prose.
    "qualified-asterisks": EmphasisCase("*(Decision — Core) Auth:* f."),
    "qualified-underscores": EmphasisCase("_(Decision — Core) Auth:_ f."),
    "qualified-list-item": EmphasisCase("- *(Sub-question — Empirical) Hit rate:* y."),
    # Quiet: HTML comments are not linted; a citation in one is commented out.
    "comment-tag": EmphasisCase("<!-- @Claim:old -->"),
    "comment-tag-arrow": EmphasisCase("<!-- @Claim [→ @claim:a] -->"),
    "comment-tag-citation": EmphasisCase("<!-- @Claim:base [→ @goal:x (supports)] -->"),
    "comment-arrow": EmphasisCase("<!-- [-> @claim:a] -->"),
    "comment-lowercase-arrow": EmphasisCase("<!-- @claim:a [-> @claim:b (supports)] -->"),
    "comment-todo-arrow": EmphasisCase("<!-- @todo [-> @claim:b (refutes)] -->"),
    "comment-todo": EmphasisCase("<!-- @todo tidy -->"),
    "comment-multiline": EmphasisCase("<!-- note\n[-> @claim:a]\n-->"),
    "comment-tag-multiline": EmphasisCase("<!--\n@Claim:old\n-->"),
    "comment-in-div": EmphasisCase("<div><!-- @claim:a [-> @claim:b] --></div>"),
    "comments-on-a-line": EmphasisCase("<!-- @Claim:a --> <!-- [-> @claim:b] -->"),
    "comment-after-empty": EmphasisCase("<!--> <!-- [-> @claim:b] -->"),
    "comment-long": EmphasisCase(
        "<!-- " + "a long note that goes on " * 4 + "[-> @claim:a] -->"
    ),
    "inline-comment": EmphasisCase("Text <!-- note [→ @claim:a] --> more."),
    "inline-comments": EmphasisCase(
        "Inline <!-- @todo later --> and <!-- @note: x --> and <!-- [-> @claim:a] -->."
    ),
    "inline-comment-multiline": EmphasisCase(
        "First line,\nsecond <!-- [→ @goal:y (supports)] --> tag,\nhard break\\\n"
        "<!-- @Claim:base\n[→ @goal:x] --> then <!-- @Claim:z --> end."
    ),
    "inline-comment-after-span-breaks": EmphasisCase(
        "Code `span\nacross` then <!-- @Claim:a --> tag,\n![alt\ntext](x.png) "
        '<!-- @Claim:b --> and\n[link](u "title\non two lines") <!-- @Claim:c --> end.'
    ),
    "comment-in-code": EmphasisCase(
        "Code `<!-- @todo [-> @claim:b] -->` span.\n\n```\n<!-- note [→ @claim:a] -->\n```"
    ),
    "comment-unclosed": EmphasisCase("<!-- note [-> @claim:a]"),
}

# Words a W_EMPHASIS_HEADER message never holds (emphasis-header).
_FRAMING = re.compile(r"legacy|retired|deprecated|earlier version|old syntax", re.IGNORECASE)


def emphasis_header_doc() -> tuple[str, list[tuple[int, EmphasisCase]]]:
    """Every case as one document, a blank line apart, and each flagged case with its line."""
    text, flagged, first = "", [], 1
    for case in EMPHASIS_HEADER_CASES.values():
        if case.line is not None:
            flagged.append((first + case.line - 1, case))
        text += case.block + "\n\n"
        first += case.block.count("\n") + 2
    return text, flagged


def check_emphasis_message(message: str, case: EmphasisCase) -> None:
    """The message, runs of whitespace as one space: the quote, the shape and the fix."""
    text = " ".join(message.split())
    head = f"'{case.quote}' is in {case.shape}, not a plain Strong span, and declares no node."
    if case.suggestion is not None:
        assert text == f"{head} Use '{case.suggestion}'.", text
    else:
        assert text.startswith(f"{head} Its {case.wrong}"), text
        assert "malformed too" in text and "Use '" not in text, text
    assert not _FRAMING.search(text), text


@pytest.mark.parametrize("name", list(EMPHASIS_HEADER_CASES))
def test_emphasis_header_case(name: str, tmp_path: Path) -> None:
    """Regression (P4-24, emphasis-header): a declaration header in emphasis declares no
    node and gets W_EMPHASIS_HEADER on its line; its suggested Strong header, linted
    alone, gets no header warning and declares the node. Comments and the qualified
    form lint no warning."""
    case = EMPHASIS_HEADER_CASES[name]
    ws = lint_text(case.block + "\n", load_config(), file_path="t.md")
    expected = [] if case.line is None else [("W_EMPHASIS_HEADER", case.line)]
    assert [(w.code, w.line) for w in ws] == expected, ws
    if case.line is None:
        return
    check_emphasis_message(ws[0].message, case)
    doc = tmp_path / "t.md"
    doc.write_text(case.block + "\n", encoding="utf-8")
    assert parse(str(doc)).nodes == set()
    if case.suggestion is not None:
        doc.write_text(case.suggestion + " x.\n", encoding="utf-8")
        assert lint_text(case.suggestion + " x.\n", load_config(), file_path="t.md") == []
        assert parse(str(doc)).nodes == {case.node}


def test_emphasis_header_cases_as_one_document() -> None:
    """P4-24: the whole table in one document, as the CLI layer lints it."""
    text, flagged = emphasis_header_doc()
    ws = lint_text(text, load_config(), file_path="t.md")
    assert [(w.code, w.line) for w in ws] == [("W_EMPHASIS_HEADER", n) for n, _ in flagged]
    for w, (_, case) in zip(ws, flagged, strict=True):
        check_emphasis_message(w.message, case)


@pytest.mark.parametrize(
    ("header", "strong"),
    [
        ("*Decision (a\\*b\\*c):*", "**Decision (a\\*b\\*c):**"),
        ("***Decision (a\\*b\\*c):***", "**Decision (a\\*b\\*c):**"),
        ("_Decision (a\\*b\\*c):_", "**Decision (a\\*b\\*c):**"),
        ("*Decision (a\\`b\\`c):*", "**Decision (a\\`b\\`c):**"),
        ("*Decision (a\\<b\\>c):*", "**Decision (a\\<b\\>c):**"),
        ("*Decision (a &amp;amp; b):*", "**Decision (a &amp;amp; b):**"),
        ("*Decision (a \\*\\*b\\*\\* c):*", "**Decision (a \\*\\*b\\*\\* c):**"),
        ("*Decision (a \\_\\_b\\_\\_ c):*", "**Decision (a \\_\\_b\\_\\_ c):**"),
        ("_Decision (a\\_b\\_c):_", "**Decision (a\\_b\\_c):**"),
        ("*Decision (\\*auth\\*):*", "**Decision (\\*auth\\*):**"),
        ("*Decision (a\\\\b):*", "**Decision (a\\\\b):**"),
        ("*Decision (a \\[x\\] b):*", "**Decision (a \\[x\\] b):**"),
        ("*Decision (a\\_b):*", "**Decision (a\\_b):**"),
        ("*Decision (R&D):*", "**Decision (R&D):**"),
    ],
)
def test_emphasis_header_suggestion_declares_the_strong_node(
    header: str, strong: str, tmp_path: Path
) -> None:
    """Regression (P5-58): the suggested Strong header keeps the escapes and entities the
    span needs, so it declares the node the header declares in Strong."""
    ws = lint_text(header + " x.\n", load_config(), file_path="t.md")
    assert [(w.code, w.line) for w in ws] == [("W_EMPHASIS_HEADER", 1)], ws
    suggestion = ws[0].message.rsplit("Use '", 1)[1].removesuffix("'.")
    assert suggestion.startswith(("**", "__")), ws[0].message
    assert lint_text(suggestion + " x.\n", load_config(), file_path="t.md") == []
    doc = tmp_path / "t.md"
    doc.write_text(strong + " x.\n", encoding="utf-8")
    nodes = parse(str(doc)).nodes
    assert len(nodes) == 1
    doc.write_text(suggestion + " x.\n", encoding="utf-8")
    assert parse(str(doc)).nodes == nodes


@pytest.mark.parametrize("topic", ["a_b", "R&D"], ids=["underscore-in-a-word", "ampersand-no-entity"])
def test_emphasis_header_suggestion_escapes_only_what_it_must(topic: str) -> None:
    """Regression (P5-60): an '_' between word characters and an '&' that starts no entity
    stay as written, so the suggestion is the header the author would write."""
    ws = _lint(f"*Decision ({topic}):* x.\n")
    assert [w.code for w in ws] == ["W_EMPHASIS_HEADER"]
    assert ws[0].message.endswith(f"Use '**Decision ({topic}):**'.")


@pytest.mark.parametrize(
    ("text", "code", "quote"),
    [
        ("**Decisoin\n(a):** x.\n", "W_SUSPECTED_TYPO", "**Decisoin (a):**"),
        ("**Decisoin\\\n(a):** x.\n", "W_SUSPECTED_TYPO", "**Decisoin (a):**"),
        ("**Decisoin (`a`):** x.\n", "W_SUSPECTED_TYPO", "**Decisoin (`a`):**"),
        ("*Decision\n(auth6):* x.\n", "W_EMPHASIS_HEADER", "*Decision (auth6):*"),
        ("*Decision  \n(auth6):* x.\n", "W_EMPHASIS_HEADER", "*Decision (auth6):*"),
        ("*Decision (`a`):* x.\n", "W_EMPHASIS_HEADER", "*Decision (`a`):*"),
    ],
    ids=[
        "strong-softbreak",
        "strong-hardbreak",
        "strong-code-span",
        "emphasis-softbreak",
        "emphasis-hardbreak",
        "emphasis-code-span",
    ],
)
def test_header_quote_keeps_breaks_as_one_space_and_code_spans(
    text: str, code: str, quote: str
) -> None:
    """Regression (P5-55): a Strong or emphasis header is quoted as written, on one line:
    a line break in it as one space, a code span with its backticks."""
    ws = lint_text(text, load_config(), file_path="t.md")
    assert [(w.code, w.line) for w in ws] == [(code, 1)], ws
    assert f"'{quote}'" in ws[0].message, ws[0].message
    assert "\n" not in ws[0].message


def test_one_letter_type_emphasis_header_is_flagged() -> None:
    """Regression (P2-25): a one-letter TypeName is in the header grammar, so its emphasis form lints."""
    ws = lint_text("**A (x):** a.\n\n*A (z):* z.\n", {"types": ["A"]}, file_path="t.md")
    assert [(w.code, w.line) for w in ws] == [("W_EMPHASIS_HEADER", 3)]


def test_linter_source_has_no_framing_words() -> None:
    """Regression (P4-41, P4-24): no message, name, comment or docstring in the linter
    calls a form legacy or retired or names a design draft; the module docstring
    lists W_EMPHASIS_HEADER."""
    import prosedag.linter

    words = re.compile(r"legacy|retired|deprecated|design[- ][ab]\b", re.IGNORECASE)
    source = Path(prosedag.linter.__file__).read_text(encoding="utf-8")
    assert [ln for ln in source.splitlines() if words.search(ln)] == []
    package = Path(prosedag.linter.__file__).parent
    label = re.compile(r"design[- ]b", re.IGNORECASE)
    assert [p for p in package.rglob("*.py") if label.search(p.read_text(encoding="utf-8"))] == []
    doc = prosedag.linter.__doc__ or ""
    entry = doc[doc.index("W_EMPHASIS_HEADER") :]
    for shape in (_ASTERISKS, _UNDERSCORES, _AROUND_STRONG):
        assert shape in entry, entry


def test_emphasis_header_notes_name_the_three_header_shapes() -> None:
    """Regression (P4-51, P4-24): the --schema lint note and the syntax guide name every
    header shape W_EMPHASIS_HEADER flags, and no comment case."""
    from prosedag.cli._manifest import COMMANDS

    lint_entry = next(c for c in COMMANDS if c["name"] == "lint")["description"]
    clause = lint_entry[lint_entry.index("W_EMPHASIS_HEADER") : lint_entry.index("E_FILE_NOT_FOUND")]
    for words in (_ASTERISKS, _UNDERSCORES, _AROUND_STRONG):
        assert words in clause, (words, clause)
    assert "comment" not in clause and not _FRAMING.search(clause), clause
    guide = Path(__file__).resolve().parents[1] / "docs" / "syntax_guide.md"
    paragraph = next(p for p in guide.read_text(encoding="utf-8").split("\n\n") if "W_EMPHASIS_HEADER" in p)
    for words in (_ASTERISKS, _UNDERSCORES, "emphasis around bold"):
        assert words in paragraph, (words, paragraph)
    assert "comment" not in paragraph and not _FRAMING.search(paragraph), paragraph


def test_unconfigured_header_does_not_stop_linting() -> None:
    """Regression (H3): a non-node strong header skips only its own line."""
    ws = _lint("""\
        # Doc

        **Note (aside):** just prose, not a node.

        **Claim (thesis)**
        Missing colon.

        **Claimm (typo):** typo here.

        **Claim (second)**
        Missing colon.

        **Sub-question [Typo] (later):** Unknown qualifier after a typo line.
    """)
    assert [(w.code, w.line) for w in ws] == [
        ("W_MISSING_COLON", 5),
        ("W_SUSPECTED_TYPO", 8),
        ("W_MISSING_COLON", 10),
        ("W_UNKNOWN_QUALIFIER", 13),
    ]


# ===========================================================================
# Scanner: W_UNKNOWN_RELATION (S11 [config-contract], relation-vocabulary)
# ===========================================================================

_REL_CONFIG = {
    **_CONFIG,
    "relations": ["supports", "depends_on"],
    "containment_defaults": [{"parent": "Goal", "child": "Claim", "relation": "realized_by"}],
}


def _lint_rel(text: str) -> list[tuple[str, int, str]]:
    ws = lint_text(textwrap.dedent(text), _REL_CONFIG, file_path="test.md")
    # A hint (H_UNTYPED_ARROW) is not a warning; these tests read the warnings.
    return [(w.code, w.line, w.message.split("'")[1]) for w in ws if w.code != "H_UNTYPED_ARROW"]


def test_unknown_relation_in_typed_citation_and_edge_block() -> None:
    """Regression (relation-vocabulary): each typed clause and F6 [cross-boundary-edge] line is checked."""
    assert _lint_rel("""\
        **Claim (A):** a. [-> @claim:b (supports)] [-> @claim:c (refines); @claim:d (bogus)]

        **Claim (B):** b.

        > [edge: undermines] -> @claim:a
        > [edge: depends_on] -> @claim:a
    """) == [
        ("W_UNKNOWN_RELATION", 1, "refines"),
        ("W_UNKNOWN_RELATION", 1, "bogus"),
        ("W_UNKNOWN_RELATION", 5, "undermines"),
    ]


def test_relation_and_arrow_warnings_are_at_the_citation_line() -> None:
    """Regression (P3-34): a citation or edge line past the paragraph's first is reported at its line."""
    assert _lint_rel("""\
        **Claim (A):** a.
        Then [-> @claim:b (refines)] on line 2,
        `code
        span` and [-> @claim:c (bogus)] on 4.

        **Claim (B):** b.

        > [edge: depends_on] -> @claim:a
        > not an edge
        > [edge: refutes] -> @claim:a

        **Claim (C):** c.
        Late [->@claim:a] arrow.
    """) == [
        ("W_UNKNOWN_RELATION", 2, "refines"),
        ("W_UNKNOWN_RELATION", 4, "bogus"),
        ("W_MALFORMED_EDGE", 9, "not an edge"),
        ("W_UNKNOWN_RELATION", 10, "refutes"),
        ("W_UNSPACED_ARROW", 13, "[-> @target]"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "**Claim (A):** a. [-> @claim:b (realized_by)]\n",  # containment relation
        "**Claim (A):** a. [-> @claim:b]\n",  # untyped citation
        "**Claim (A):** a. [-> not a target (bogus)]\n",  # no edge: no target
        "**Claim (A):** a. `[-> @claim:b (bogus)]`\n",  # FR6 [code-fence-isolation]
        "```\n[-> @claim:b (bogus)]\n```\n",
    ],
    ids=["containment", "untyped", "no-target", "code-span", "fence"],
)
def test_known_or_inert_relation_is_not_flagged(text: str) -> None:
    assert _lint_rel(text) == []


def test_no_relation_vocabulary_means_no_relation_check() -> None:
    """A config dict without 'relations' (library callers) checks nothing."""
    assert _lint("**Claim (A):** a. [-> @claim:b (anything)]\n") == []


# ===========================================================================
# Config dicts go through load_config (P3-4, P3-12)
# ===========================================================================

_DICT_DOC = (
    "**Sub-question [Bogus] (X):** x. [-> @claim:y (bogus)]\n\n**Clam (Y):** y.\n"
)


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        (
            {"types": ["Sub-question"]},
            # bundled qualifiers merged in; no 'relations', so no relation check
            [("W_UNKNOWN_QUALIFIER", 1)],
        ),
        (
            {"relations": ["supports"]},
            # bundled types and qualifiers merged in
            [("W_UNKNOWN_QUALIFIER", 1), ("W_UNKNOWN_RELATION", 1), ("W_SUSPECTED_TYPO", 3)],
        ),
    ],
    ids=["types", "relations"],
)
def test_lint_dict_config_is_merged_like_a_file(
    config: dict[str, Any], expected: list[tuple[str, int]], tmp_path: Path
) -> None:
    """P3-4: lint(path, d) validates and merges d like a config file holding d;
    a dict load_config already returned lints the same (it is idempotent)."""
    doc = tmp_path / "doc.md"
    doc.write_text(_DICT_DOC, encoding="utf-8")
    config_file = tmp_path / "cfg.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    got = [(w.code, w.line) for w in lint(str(doc), config)]
    assert sorted(got) == sorted(expected)
    assert got == [(w.code, w.line) for w in lint(str(doc), str(config_file))]
    assert got == [(w.code, w.line) for w in lint(str(doc), load_config(config))]
    assert got == [(w.code, w.line) for w in lint_text(_DICT_DOC, config)]


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({"types": 5}, "'types' must be a list of strings"),
        (
            {"relations": [], "containment_defaults": [{"parent": "*", "child": "*"}]},
            "'containment_defaults' must be a list of objects",
        ),
        ({"edges": []}, "legacy key 'edges' is not supported"),
    ],
    ids=["wrong-type", "containment-no-relation", "legacy-key"],
)
def test_lint_malformed_dict_config_raises_config_error(
    config: dict[str, Any], message: str, tmp_path: Path
) -> None:
    """P3-4, P3-12: a malformed dict is a ConfigError, never KeyError or TypeError."""
    doc = tmp_path / "doc.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=f"^invalid config: {message}"):
        lint(str(doc), config)
    with pytest.raises(ConfigError, match=f"^invalid config: {message}"):
        lint_text("**Claim (A):** a.\n", config)


def test_lint_loads_config_before_the_path(tmp_path: Path) -> None:
    """P4-5: lint, like parse, loads the config first: a malformed one is a
    ConfigError for a missing path too; a valid one or none gives E_FILE_NOT_FOUND."""
    missing = str(tmp_path / "missing.md")
    with pytest.raises(ConfigError, match="^invalid config: 'types' must be a list"):
        lint(missing, {"types": 5})
    for config in ({"types": ["Claim"]}, None):
        assert [w.code for w in lint(missing, config)] == ["E_FILE_NOT_FOUND"]


def _nodes_and_lint(tmp_path: Path, text: str) -> tuple[dict[str, str], list[LintWarning]]:
    """The nodes (id -> lead sentence) a document declares and its lint warnings."""
    doc = tmp_path / "doc.md"
    doc.write_text(text, encoding="utf-8")
    ir = parse(str(doc))
    return {k: v.lead_sentence for k, v in ir.attrs.items()}, lint(str(doc))


@pytest.mark.parametrize(
    ("text", "node", "lead"),
    [
        ("**Decision (use __init__ files):** x.\n", "@decision:use-init-files", "x."),
        ("**Claim (a __b__ c):** body text. More.\n", "@claim:a-b-c", "body text."),
        ("- **Claim (a __b__ c):** x.\n", "@claim:a-b-c", "x."),
        ("**Claim (a __b__ c)**: x.\n", "@claim:a-b-c", "x."),
        ("**Claim (a __b *c* d__ e):** x.\n", "@claim:a-b-c-d-e", "x."),
    ],
)
def test_strong_header_holding_nested_strong_declares_its_node(
    tmp_path: Path, text: str, node: str, lead: str
) -> None:
    """Regression (P5-52): the header's Strong span ends at its own closer, not at a
    nested Strong span's, so the header declares its node and lints clean."""
    nodes, warnings = _nodes_and_lint(tmp_path, text)
    assert nodes == {node: lead}
    assert warnings == []


@pytest.mark.parametrize(
    ("text", "code", "quote"),
    [
        ("**Claim (a __b__ c(d):** x.\n", "W_MALFORMED_HEADER", "**Claim (a __b__ c(d):**"),
        ("**Claimm (a __b__ c):** x.\n", "W_SUSPECTED_TYPO", "**Claimm (a __b__ c):**"),
        ("**Claim (a __b__ c)** x.\n", "W_MISSING_COLON", "**Claim (a __b__ c)**"),
    ],
)
def test_near_miss_holding_nested_strong_is_flagged(
    tmp_path: Path, text: str, code: str, quote: str
) -> None:
    """Regression (P5-52): a near miss whose Strong span holds a nested one is flagged,
    quoting the header with its nested '__'."""
    nodes, warnings = _nodes_and_lint(tmp_path, text)
    assert nodes == {}
    assert [w.code for w in warnings] == [code]
    assert f"'{quote}'" in warnings[0].message


@pytest.mark.parametrize(
    ("text", "quote", "form", "node"),
    [
        ("_*Decision (nest):*_ x.\n", "_*Decision (nest):*_", "single underscores", "nest"),
        ("_*Decision (a)*_: x.\n", "_*Decision (a)*_:", "single underscores", "a"),
        ("*_Decision (a)_*: x.\n", "*_Decision (a)_*:", "single asterisks", "a"),
        ("*Decision (a *b* c):* x.\n", "*Decision (a *b* c):*", "single asterisks", "a-b-c"),
    ],
)
def test_emphasis_in_emphasis_header_is_quoted_whole(
    tmp_path: Path, text: str, quote: str, form: str, node: str
) -> None:
    """Regression (P5-64): an emphasis header holding emphasis ends at its own closer:
    one W_EMPHASIS_HEADER quotes it whole, is named by the outer delimiter and
    suggests a Strong header that declares the node."""
    nodes, warnings = _nodes_and_lint(tmp_path, text)
    assert nodes == {}
    assert [w.code for w in warnings] == ["W_EMPHASIS_HEADER"]
    message = warnings[0].message
    assert message.startswith(f"'{quote}' is in {form}, "), message
    suggestion = re.search(r"Use '(.*)'\.$", message)
    assert suggestion is not None, message
    nodes, _ = _nodes_and_lint(tmp_path, suggestion.group(1) + " x.\n")
    assert list(nodes) == [f"@decision:{node}"]


@pytest.mark.parametrize(
    "header",
    [
        "**Decision (\\(a):**",
        "**Decision (a [l](u) (c):**",
        "**Decision (a <span>b</span> (c):**",
        "**Decision (a &amp; (c):**",
        "*Decision (a\\*b\\*c):*",
        "**Decisoin (a [l](u)):**",
        "**Claim (a &amp; b)**",
        "*Decision (a <b>x</b> c):*",
    ],
)
def test_header_warning_quotes_the_source_text(header: str) -> None:
    """Regression (P5-54): a header warning quotes the header's source, its escapes,
    links, inline HTML and entities as written, not text rebuilt from tokens."""
    warnings = lint_text(header + " x.\n", load_config(), file_path="t.md")
    assert len(warnings) == 1, warnings
    assert f"'{header}'" in warnings[0].message, warnings[0].message


@pytest.mark.parametrize("entity", ["&#10;", "&#13;", "&#12;", "&#x2028;"])
@pytest.mark.parametrize(
    ("header", "code"),
    [
        ("*Decision (a{}b):*", "W_EMPHASIS_HEADER"),
        ("**Decisoin (a{}b):**", "W_SUSPECTED_TYPO"),
        ("**Claim (a{}b)**", "W_MISSING_COLON"),
    ],
)
def test_entity_line_break_in_a_header_keeps_the_warning_on_one_line(
    tmp_path: Path, entity: str, header: str, code: str
) -> None:
    """Regression (P5-63): an entity-encoded line break stays encoded in the quote and
    in the suggestion, which still declares what the Strong form declares."""
    written = header.format(entity)
    warnings = lint_text(f"# D\n\n{written} x.\n", load_config())
    assert [w.code for w in warnings] == [code]
    message = warnings[0].message
    assert message.splitlines() == [message]
    assert f"'{written}'" in message
    if code == "W_EMPHASIS_HEADER":
        suggestion = re.search(r"Use '(.*)'\.$", message)
        assert suggestion is not None, message
        nodes, _ = _nodes_and_lint(tmp_path, suggestion.group(1) + " x.\n")
        assert list(nodes) == ["@decision:a-b"]


@pytest.mark.parametrize(
    "char", ["\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]
)
def test_missing_file_message_stays_on_one_line(tmp_path: Path, char: str) -> None:
    """Regression (P6-24): a missing file's name holds any line-splitting character, also
    those markdown-it does not decode from an entity, so a path is the way to reach them."""
    warnings = lint(str(tmp_path / f"no{char}such.md"))
    assert [w.code for w in warnings] == ["E_FILE_NOT_FOUND"]
    message = warnings[0].message
    assert message.splitlines() == [message]
    assert f"no&#{ord(char)};such.md" in message


@pytest.mark.parametrize(
    "text",
    [
        "*Decision (a \\[x\\](y) b):* x.\n",
        "*Decision (a &#91;x&#93;(y) b):* x.\n",
        "*Decision (a `[x](y)` b):* x.\n",
        "*Decision (a \\[x\\]\\[y\\] b):* x.\n\n[y]: /u\n",
        "*Decision (a [l](u) b):* x.\n",
        "*Decision [Accepted] (a \\[x\\](y) b):* x.\n",
    ],
)
def test_emphasis_header_suggestion_keeps_topic_brackets_as_text(
    tmp_path: Path, text: str
) -> None:
    """Regression (P5-59): the suggestion declares the node the Strong form declares,
    also when the topic holds brackets that are text, not a link."""
    warnings = lint_text(text, load_config())
    assert [w.code for w in warnings] == ["W_EMPHASIS_HEADER"]
    suggestion = re.search(r"Use '(.*)'\.$", warnings[0].message)
    assert suggestion is not None, warnings[0].message
    rest = text[text.index(":*") + 2 :]
    suggested, _ = _nodes_and_lint(tmp_path, suggestion.group(1) + rest)
    strong, _ = _nodes_and_lint(tmp_path, "*" + text.replace(":*", ":**", 1))
    assert len(strong) == 1
    assert suggested == strong
    if "[Accepted]" in text:
        assert suggestion.group(1).startswith("**Decision [Accepted] (")


@pytest.mark.parametrize(
    "line",
    [
        "[edge: Supports] -> @claim:a",
        "[edge: supports] @claim:a",
        "[edge: supports] -> my dir/x.md#@claim:a",
    ],
)
def test_lazy_edge_line_hint_is_what_its_own_gt_would_give(line: str) -> None:
    """Regression (P5-45): when a '>' alone would not make a lazy `[edge:` line an
    edge, its one W_MALFORMED_EDGE keeps the lazy note but not the add-the-'>' hint:
    it quotes the line's own W_MALFORMED_EDGE message, and the line also gets every
    other warning it gets with its own '>'."""
    lazy = lint_text(f"> Context\n{line}\n", load_config())
    quoted = lint_text(f"> Context\n> {line}\n", load_config())
    edge = [w for w in lazy if w.code == "W_MALFORMED_EDGE"]
    assert [w.line for w in edge] == [2]
    assert "has no '>' of its own" in edge[0].message
    assert "Add the '>'" not in edge[0].message
    for w in quoted:
        if w.code == "W_MALFORMED_EDGE":
            assert w.message in edge[0].message
        else:
            assert (w.code, w.message, w.line) in [(v.code, v.message, v.line) for v in lazy]
    assert quoted


def test_header_quote_from_source_keeps_a_break_as_one_space() -> None:
    """Regression (P5-54): a line break in a header quoted from its source is one space."""
    warnings = lint_text("**Decisoin (a [l](u)\nb):** x.\n", load_config())
    assert [w.code for w in warnings] == ["W_SUSPECTED_TYPO"]
    assert "'**Decisoin (a [l](u) b):**'" in warnings[0].message


def test_header_quote_keeps_a_backslash_in_a_code_span_across_a_break() -> None:
    """Regression (P6-22): a backslash in a code span before a line break is quoted as written."""
    warnings = lint_text("**Decisoin (`a\\\nb`):** x.\n", load_config())
    assert [w.code for w in warnings] == ["W_SUSPECTED_TYPO"]
    assert "'**Decisoin (`a\\ b`):**'" in warnings[0].message


def test_header_quote_keeps_a_code_span_backslash_after_an_escaped_backslash() -> None:
    """Regression (P6-22): a code span after an escaped backslash keeps its backslash across a break."""
    warnings = lint_text("**Decisoin (\\\\`a\\\nb`):** x.\n", load_config())
    assert [w.code for w in warnings] == ["W_SUSPECTED_TYPO"]
    assert "`a\\ b`" in warnings[0].message


def test_malformed_citation_quotes_its_item_from_source() -> None:
    """Regression (P6-30): a code span in a non-target item is not NUL, and an entity is quoted as written."""
    code = _lint("**Claim (A):** a [-> @claim:a, `x`].\n")
    assert [w.code for w in code] == ["W_MALFORMED_CITATION"]
    assert "'`x`' in a citation" in code[0].message
    assert "\x00" not in code[0].message
    entity = _lint("**Claim (A):** a [-> @claim:a, a&amp;b].\n")
    assert "'a&amp;b' in a citation" in entity[0].message


def test_alias_run_message_says_whitespace_not_a_space() -> None:
    """Regression (P6-36): the brackets-after-topic message says the separator is whitespace, as S4's HeaderWs is."""
    ws = _lint("**Claim (A) [@a] x:** a.\n")
    assert [w.code for w in ws] == ["W_MALFORMED_HEADER"]
    assert "each whitespace (spaces or tabs) and then '[@Alias]'" in ws[0].message


def test_emphasis_header_with_brackets_after_the_topic_is_flagged() -> None:
    """Regression (P6-37): a header in emphasis whose brackets after the topic are no run of alias tags is W_EMPHASIS_HEADER."""
    for text, header in (
        ("*Claim (A) [@a[b]]:* a.\n", "*Claim (A) [@a[b]]:*"),
        ("_Claim (A)[@x]:_ a.\n", "_Claim (A)[@x]:_"),
        ("*Claim (A) [@a] x:* a.\n", "*Claim (A) [@a] x:*"),
    ):
        ws = _lint(text)
        assert [w.code for w in ws] == ["W_EMPHASIS_HEADER"], text
        assert ws[0].message.startswith(f"'{header}' is in "), text
    assert _lint("*Foo (A) [@a[b]]:* a.\n") == []


_UNCLOSED = (
    "' starts a citation that no ']' closes before the next opener or the "
    "end of its block, so it gives no edge. Close it with ']'."
)
_UNCLOSED_REF = (
    "' starts a reference citation that no ']' closes before the next opener or the "
    "end of its block, so it gives no ref. Close it with ']'."
)


def test_unclosed_citation_with_a_target_is_malformed() -> None:
    """Regression (P7-39, citation-unclosed, citation-unclosed-target): an arrow no ']' closes, with a target after it, lints once."""
    for text, quote in (
        ("**Claim (D):** d [->@claim:a\n", "[->@claim:a"),
        ("x [-> @claim:a and then\n", "[-> @claim:a"),
        ("x [-> @claim:a, junk\n", "[-> @claim:a"),
        ("x [-> @claim:a(supports)\n", "[-> @claim:a"),
        ("x [-> @claim:a.\n", "[-> @claim:a."),
        ("x [-> t.md#@claim:a\n", "[-> t.md#@claim:a"),
        ("x [→ @claim:a and [→ @claim:b (supports)].\n", "[→ @claim:a"),
        ("see [-> @claim:a (supports) [-> junk]\n", "[-> @claim:a"),
        ("# h [-> @claim:a\n", "[-> @claim:a"),
        ("> q [-> @claim:a\n", "[-> @claim:a"),
        ("see [-> @claim:a\n\nnext ] para\n", "[-> @claim:a"),
    ):
        ws = _lint(text)
        assert [(w.code, w.line, w.message) for w in ws] == [
            ("W_MALFORMED_CITATION", 1, f"'{quote}{_UNCLOSED}")
        ], text
    both = _lint("see [-> @claim:a and [-> @claim:b\n")
    assert [w.message for w in both] == [
        f"'[-> @claim:a{_UNCLOSED}",
        f"'[-> @claim:b{_UNCLOSED}",
    ]
    wrapped = _lint("text.\n\nsee [->\n@claim:a\n")
    assert [(w.code, w.line) for w in wrapped] == [("W_MALFORMED_CITATION", 3)]


def test_unclosed_citation_before_a_later_arrow() -> None:
    """Regression (P7-39, P7-40, citation-bracket-start): a later arrow starts the bracket over; the first lints as unclosed."""
    ws = _lint("x [->@claim:a[->@claim:b]\n")
    assert [(w.code, w.message) for w in ws if w.code == "W_MALFORMED_CITATION"] == [
        ("W_MALFORMED_CITATION", f"'[->@claim:a{_UNCLOSED}")
    ]
    assert [w.code for w in ws].count("W_UNSPACED_ARROW") == 1
    inner = _lint("x [-> @claim:a [->@claim:b]\n")
    assert sorted(w.code for w in inner if w.code != "H_UNTYPED_ARROW") == [
        "W_MALFORMED_CITATION",
        "W_UNSPACED_ARROW",
    ]


def test_unclosed_arrow_with_no_target_after_it_is_prose() -> None:
    """Regression (P7-39, citation-unclosed-target): an unclosed arrow with no target right after it gets no warning."""
    for text in (
        "x [-> @REQ#3\n",
        "x [-> @claim:a)\n",
        "x [-> @claim:a!\n",
        "x [-> junk @claim:a\n",
        "x [-> , @claim:a\n",
        "see [-> junk [-> @claim:a (supports)]\n",
        "x `[-> @claim:a`\n",
        "```\n[-> @claim:a\n```\n",
        "x \\[-> @claim:a\n",
    ):
        assert _lint(text) == [], text


def test_relation_only_clause_after_commas_quotes_the_relation() -> None:
    """Regression (P7-41, comma-relation-clause): commas before a relation-only clause are empty items, not quoted."""
    for text, quote in (
        ("x [-> @claim:a (supports); , (refutes)].\n", "(refutes)"),
        ("x [-> @claim:a (supports); ,, ( refutes )].\n", "( refutes )"),
    ):
        ws = _lint(text)
        assert [w.code for w in ws] == ["W_MALFORMED_CITATION"], text
        assert ws[0].message.startswith(f"'{quote}' in a citation"), text
    assert _lint("x [-> , (refutes)].\n") == []


def test_malformed_citation_quotes_an_image_as_written() -> None:
    """Regression (P7-35): an image item is quoted as the source writes it, not by its alt text alone."""
    for item, below in (
        ("![i](y)", ""),
        ('![i](y "t")', ""),
        ("![i][r]", "\n[r]: y\n"),
        ("![*i*](y)", ""),
        ("`c`", ""),
        ("<b>x</b>", ""),
    ):
        ws = _lint(f"x [-> @claim:a, {item}].\n{below}")
        assert [w.code for w in ws] == ["W_MALFORMED_CITATION"], item
        assert ws[0].message.startswith(f"'{item}' in a citation"), item


def test_malformed_edge_messages_say_the_line_gives_no_f6_edge() -> None:
    """Regression (P7-42, f6-no-edge-words): each W_MALFORMED_EDGE message says the line gives no F6 edge; its hint stays."""
    for text, hint in (
        ("> **Claim (E):** e.\n[edge: supports] -> @claim:a\n", "Add the '>'"),
        ("> > **Claim (E):** e.\n> [edge: supports] -> @claim:a\n", "as many '>'"),
        ("> **Claim (E):** e.\n[edge: supports] @claim:a\n", "Adding the '>' does not make it one"),
        ("[edge: supports] -> @claim:a\n", "Write it as"),
        ("> [edge: supports] @claim:a\n", "Use '> [edge: <rel>] -> @target'"),
    ):
        messages = [w.message for w in _lint(text) if w.code == "W_MALFORMED_EDGE"]
        assert len(messages) == 1, text
        assert "gives no F6" in messages[0], text
        assert hint in messages[0], text
        assert "is ignored" not in messages[0], text
        assert "gives no edge" not in messages[0], text


@pytest.mark.parametrize(
    "path",
    ["f`x`.md", "f![i](p.png).md", "f<span>.md", "f<http://x.y>.md", "f\\[a.md", "f&#93;a.md"],
)
def test_inert_part_in_a_cited_path_is_prose_or_malformed(tmp_path: Path, path: str) -> None:
    """Regression (P8-30, citation-inert-path): alone such an item is prose (no edge,
    no warning, unclosed or unspaced too); beside a valid target it is dropped and
    linted as W_MALFORMED_CITATION, quoted from its source."""
    alone = (
        f"**Claim (A):** a.\n\n**Claim (B):** b [-> {path}#@claim:a (supports)].\n\n"
        f"**Claim (C):** c [->{path}#@claim:a (supports)].\n\n"
        f"**Claim (D):** d [-> {path}#@claim:a\n"
    )
    nodes, warnings = _nodes_and_lint(tmp_path, alone)
    assert warnings == []
    assert parse(str(tmp_path / "doc.md")).edges == []
    beside = f"**Claim (A):** a.\n\n**Claim (B):** b [-> {path}#@claim:a, @claim:a (refutes)].\n"
    nodes, warnings = _nodes_and_lint(tmp_path, beside)
    assert parse(str(tmp_path / "doc.md")).edges == [("@claim:b", "@claim:a", "refutes")]
    assert [(w.code, w.message.split("'")[1]) for w in warnings] == [
        ("W_MALFORMED_CITATION", f"{path}#@claim:a")
    ]


# ===========================================================================
# Node metadata: S18 [metadata-grammar], S19 [metadata-policy]
# ===========================================================================


def _lint_meta(text: str, metadata: dict[str, Any] | None = None) -> list[tuple[int, str]]:
    """(line, code) of each warning, sorted; the config has a `metadata` entry when given."""
    config = {**_CONFIG, **({"metadata": metadata} if metadata is not None else {})}
    found = lint_text(textwrap.dedent(text), config, file_path="t.md")
    return sorted((w.line, w.code) for w in found)


def test_valid_metadata_lines_give_no_warning() -> None:
    assert _lint_meta("**Claim (A):** a.\n\n> [meta: s] open\n> [meta: o] team\n") == []


@pytest.mark.parametrize(
    "line",
    ["> [meta: Bad] x", "> [meta: s]", "> [meta: s ] x", "> [meta: ] x", "> [meta: 1s] x"],
)
def test_malformed_meta_line_in_a_blockquote_paragraph_is_flagged(line: str) -> None:
    assert _lint_meta(f"**Claim (A):** a.\n\n{line}\n") == [(3, "W_MALFORMED_METADATA")]


def test_lazy_meta_line_is_flagged_with_the_add_the_arrow_hint() -> None:
    text = "**Claim (A):** a.\n\n> [meta: s] open\n[meta: o] team\n"
    found = lint_text(text, _CONFIG, file_path="t.md")
    assert [(w.line, w.code) for w in found] == [(4, "W_MALFORMED_METADATA")]
    assert "Add the '>'" in found[0].message


def test_valid_meta_line_with_no_node_is_flagged() -> None:
    assert _lint_meta("> [meta: s] draft\n\n**Claim (A):** a.\n") == [(1, "W_MALFORMED_METADATA")]


def test_meta_line_outside_a_blockquote_paragraph_is_flagged() -> None:
    text = (
        "**Claim (A):** a.\n\n"
        "[meta: s] plain\n\n"  # 3
        "# [meta: s] heading\n\n"  # 5
        "- [meta: s] item\n\n"  # 7
        "> - [meta: s] quoted item\n\n"  # 9
        "> ## [meta: s] quoted heading\n"  # 11
    )
    assert _lint_meta(text) == [(n, "W_MALFORMED_METADATA") for n in (3, 5, 7, 9, 11)]


def test_wrapped_value_beside_a_valid_meta_line_is_flagged() -> None:
    text = "**Claim (A):** a.\n\n> [meta: n] a long\n> value\n> [meta: k] v\n> more\n"
    assert _lint_meta(text) == [(4, "W_MALFORMED_METADATA"), (6, "W_MALFORMED_METADATA")]


def test_edge_line_beside_a_valid_meta_line_is_not_a_malformed_metadata() -> None:
    # An invalid [edge: line beside F7 (and no valid F6): W_MALFORMED_EDGE only.
    text = "**Claim (A):** a.\n\n> [meta: s] open\n> [edge: supports] @claim:a\n"
    assert _lint_meta(text) == [(4, "W_MALFORMED_EDGE")]


def test_bad_meta_line_beside_a_valid_edge_line_is_malformed_metadata_only() -> None:
    """S7 change: a line that starts with `[meta:` is not W_MALFORMED_EDGE."""
    text = (
        "**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [edge: supports] -> @claim:a\n> [meta: Bad] x\n"
    )
    assert _lint_meta(text) == [(6, "W_MALFORMED_METADATA")]


def test_prose_line_beside_valid_edge_and_meta_lines_is_malformed_edge_only() -> None:
    text = (
        "**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [meta: s] open\n> [edge: supports] -> @claim:a\n> stray prose\n"
    )
    assert _lint_meta(text) == [(7, "W_MALFORMED_EDGE")]


def test_a_line_gets_at_most_one_malformed_metadata() -> None:
    # A lazy `[meta:` line is also a line beside a valid F7 line: one warning, not two.
    text = "**Claim (A):** a.\n\n> [meta: s] open\n[meta: Bad] x\n"
    assert _lint_meta(text) == [(4, "W_MALFORMED_METADATA")]


def test_duplicate_key_is_flagged_at_each_repeat() -> None:
    text = "**Claim (A):** a.\n\n> [meta: s] 1\n> [meta: s] 2\n\nprose\n\n> [meta: s] 3\n"
    assert _lint_meta(text) == [(4, "W_DUPLICATE_METADATA_KEY"), (8, "W_DUPLICATE_METADATA_KEY")]


def test_same_key_on_two_nodes_is_no_duplicate() -> None:
    text = "**Claim (A):** a.\n\n> [meta: s] 1\n\n**Claim (B):** b.\n\n> [meta: s] 2\n"
    assert _lint_meta(text) == []


def test_duplicate_key_survives_a_duplicate_declaration() -> None:
    """The linter reads a document that parse() rejects: the walk reaches its end."""
    text = "**Claim (A):** a.\n\n**Claim (A):** again.\n\n> [meta: s] 1\n> [meta: s] 2\n"
    assert _lint_meta(text) == [(6, "W_DUPLICATE_METADATA_KEY")]


def test_valid_meta_line_gets_no_citation_code_with_a_vocabulary() -> None:
    config = {**_CONFIG, "relations": ["supports"]}
    text = (
        "**Claim (A):** a.\n\n"
        "> [meta: b] see [->@claim:a (nope)] and [-> @claim:b (bogus)] and [-> @claim:c, junk]\n"
        "> prose [-> @claim:a (bogus)]\n"
    )
    found = lint_text(text, config, file_path="t.md")
    # Line 4 is prose beside a valid F7 line, so it is also a wrapped value; its own
    # citation is linted as before.
    assert sorted((w.line, w.code) for w in found) == [
        (4, "W_MALFORMED_METADATA"),
        (4, "W_UNKNOWN_RELATION"),
    ]
    # The same value on a line that is not F7 (no `>` of its own, in a plain paragraph) is linted.
    plain = lint_text(
        "**Claim (A):** a.\n\nx [->@claim:a (nope)] [-> @claim:b (bogus)] [-> @claim:c, junk]\n",
        config,
        file_path="t.md",
    )
    assert {w.code for w in plain} == {"W_UNSPACED_ARROW", "W_UNKNOWN_RELATION", "W_MALFORMED_CITATION"}


def test_citation_code_on_a_valid_meta_line_with_no_node_is_also_dropped() -> None:
    config = {**_CONFIG, "relations": ["supports"]}
    found = lint_text("> [meta: b] see [-> @claim:a (bogus)]\n", config, file_path="t.md")
    assert [(w.line, w.code) for w in found] == [(1, "W_MALFORMED_METADATA")]


_SCHEMA = {
    "*": {"owner": {}},
    "Decision": {"status": {"values": ["proposed", "accepted"]}, "n": {"kind": "integer"}},
    "Risk": {"review_by": {"kind": "date"}},
    "Goal": {},
}


def test_unknown_key_and_invalid_value_are_flagged_at_the_setting_line() -> None:
    text = (
        "**Decision (D):** d.\n\n"
        "> [meta: status] accepted\n"  # 3 ok
        "> [meta: owner] team\n"  # 4 ok ("*")
        "> [meta: status] bogus\n"  # 5 repeat: duplicate only, its value is not checked
        "> [meta: priority] 007\n"  # 6 unknown; its value is not checked
        "> [meta: n] 1.5\n"  # 7 invalid
    )
    assert _lint_meta(text, _SCHEMA) == [
        (5, "W_DUPLICATE_METADATA_KEY"),
        (6, "W_UNKNOWN_METADATA_KEY"),
        (7, "W_INVALID_METADATA_VALUE"),
    ]


def test_type_spec_wins_over_the_star_spec_and_star_applies_to_every_type() -> None:
    schema = {"*": {"status": {"values": ["a"]}}, "Decision": {"status": {"values": ["b"]}}}
    text = (
        "**Decision (D):** d.\n\n> [meta: status] b\n\n"
        "**Claim (C):** c.\n\n> [meta: status] b\n"
    )
    assert _lint_meta(text, schema) == [(7, "W_INVALID_METADATA_VALUE")]


def test_a_type_with_no_entry_and_no_star_is_not_checked() -> None:
    text = "**Claim (C):** c.\n\n> [meta: anything] goes\n"
    assert _lint_meta(text, {"Decision": {"s": {}}}) == []
    assert _lint_meta(text, {}) == []


def test_an_empty_entry_allows_no_key() -> None:
    text = "**Goal (G):** g.\n\n> [meta: s] x\n"
    assert _lint_meta(text, _SCHEMA) == [(3, "W_UNKNOWN_METADATA_KEY")]
    assert _lint_meta(text, {"Goal": {}}) == [(3, "W_UNKNOWN_METADATA_KEY")]


def test_no_metadata_key_in_the_config_checks_nothing() -> None:
    assert _lint_meta("**Claim (A):** a.\n\n> [meta: any] value 1\n", None) == []


def _kind_flags(kind: str, values: list[str]) -> list[bool]:
    """Whether each value is flagged W_INVALID_METADATA_VALUE under {"kind": kind}."""
    lines = "".join(f"> [meta: k{i}] {v}\n" for i, v in enumerate(values))
    schema = {"Claim": {f"k{i}": {"kind": kind} for i in range(len(values))}}
    flagged = {
        line for line, code in _lint_meta(f"**Claim (A):** a.\n\n{lines}", schema)
        if code == "W_INVALID_METADATA_VALUE"
    }
    return [3 + i in flagged for i in range(len(values))]


@pytest.mark.parametrize(
    ("kind", "good", "bad"),
    [
        ("string", ["x", "007", "`c`"], []),
        ("integer", ["0", "7", "-12", "10"], ["007", "+7", "7.0", "-0.5", "1e3", "", "\u0663", "- 1", "0x1"]),
        ("number", ["0", "0.5", "-3", "1e6", "1E+6", "2.50e-3"], [".5", "1.", "+1", "00", "1e", "NaN", "\u0661"]),
        ("boolean", ["true", "false"], ["True", "FALSE", "yes", "1", "tru"]),
        (
            "date",
            ["2026-02-28", "2024-02-29", "0001-01-01", "9999-12-31", "2000-02-29"],
            ["2026-02-30", "2026-2-28", "0000-01-01", "2023-02-29", "1900-02-29", "2026-13-01",
             "2026-00-10", "2026-01-00", "2026-04-31", "26-01-01", "2026/01/01", "\uff12\uff10\uff12\uff16-01-01"],
        ),
    ],
)
def test_each_kind_at_its_edges(kind: str, good: list[str], bad: list[str]) -> None:
    # An empty value is no F7 line, so it sets nothing and is no failure of the kind.
    bad = [v for v in bad if v]
    assert _kind_flags(kind, good) == [False] * len(good)
    assert _kind_flags(kind, bad) == [True] * len(bad)


def test_values_compare_exactly() -> None:
    schema = {"Claim": {"s": {"values": ["accepted", "x y"]}, "e": {"values": []}}}
    text = (
        "**Claim (A):** a.\n\n> [meta: s] accepted\n> [meta: s2] Accepted\n"
        "> [meta: e] anything\n"
    )
    # s ok; s2 is an unknown key; e allows no value at all.
    assert _lint_meta(text, schema) == [(4, "W_UNKNOWN_METADATA_KEY"), (5, "W_INVALID_METADATA_VALUE")]
    text = "**Claim (A):** a.\n\n> [meta: s] Accepted\n"
    assert _lint_meta(text, schema) == [(3, "W_INVALID_METADATA_VALUE")]
    assert _lint_meta("**Claim (A):** a.\n\n> [meta: s] x  y\n", schema) == [
        (3, "W_INVALID_METADATA_VALUE")
    ]


def test_metadata_policy_reads_the_first_value_of_a_node_in_a_list_item() -> None:
    schema = {"Risk": {"review_by": {"kind": "date"}}}
    text = "- **Risk (R):** r.\n\n  > [meta: review_by] soon\n"
    assert _lint_meta(text, schema) == [(3, "W_INVALID_METADATA_VALUE")]


# ===========================================================================
# H_UNTYPED_ARROW (S6 [citation-grammar], Hint) and the F8 [ref-citation] shapes
# of W_MALFORMED_CITATION (ref_keyword step 3)
# ===========================================================================


def parse_text_doc(text: str) -> Any:
    """The GraphIR of text, as parse() reads it from a file."""
    with tempfile.TemporaryDirectory() as d:
        doc = Path(d) / "t.md"
        doc.write_text(text, encoding="utf-8")
        return parse(str(doc))


def _hints(text: str) -> list[tuple[int, str]]:
    return [(w.line, w.message) for w in _lint(text) if w.code == "H_UNTYPED_ARROW"]


def _codes_at(text: str) -> list[tuple[int, str]]:
    return [(w.line, w.code) for w in _lint(text)]


_HINT_HEAD = "**Claim (A):** a.\n\n**Claim (B):** b.\n\n"


def test_hint_for_a_plain_untyped_citation_quotes_it_and_gives_the_ref_rewrite() -> (
    None
):
    found = _hints(_HINT_HEAD + "x [-> @claim:a, @claim:b].\n")
    assert found == [
        (
            5,
            "'[-> @claim:a, @claim:b]' cites @claim:a, @claim:b with no relation, which "
            "adds no edge; write '[ref: @claim:a, @claim:b]'",
        )
    ]


def test_hint_for_a_mixed_block_splits_it_and_keeps_the_arrow_as_rendered() -> None:
    assert _hints(_HINT_HEAD + "x [-> @claim:a (supports); @claim:b].\n") == [
        (
            5,
            "'[-> @claim:a (supports); @claim:b]' cites @claim:b with no relation, which "
            "adds no edge; write '[-> @claim:a (supports)] [ref: @claim:b]'",
        )
    ]
    ((line, message),) = _hints(
        _HINT_HEAD + "x [→ @claim:a; @claim:b, @claim:a (refutes)].\n"
    )
    assert line == 5
    assert message.endswith("write '[→ @claim:b, @claim:a (refutes)] [ref: @claim:a]'")
    ((_, message),) = _hints(_HINT_HEAD + "x [\\-> @claim:a (supports);; @claim:b,].\n")
    assert "'[\\-> @claim:a (supports);; @claim:b,]'" in message  # quoted as written
    assert message.endswith("write '[-> @claim:a (supports)] [ref: @claim:b]'")


def test_hint_joins_two_typed_clauses_with_a_semicolon() -> None:
    """Regression (RK-23, M17): the typed clauses of the rewrite are joined by '; ',
    each clause's targets by ', '."""
    head = _HINT_HEAD + "**Claim (C):** c.\n\n**Claim (D):** d.\n\n"
    ((line, message),) = _hints(
        head + "x [-> @claim:a (supports); @claim:b; @claim:c, @claim:d (refutes)].\n"
    )
    assert line == 9
    assert (
        "'[-> @claim:a (supports); @claim:c, @claim:d (refutes)] [ref: @claim:b]'"
        in message
    )


def test_hint_is_at_the_arrows_line_and_quotes_a_wrapped_citation_on_one_line() -> None:
    found = _hints(_HINT_HEAD + "x y\nz [->@claim:a,\n  @claim:b].\n")
    assert [(line, m.split(" cites ")[0]) for line, m in found] == [
        (6, "'[->@claim:a, @claim:b]'")
    ]
    assert found[0][1].endswith("write '[ref: @claim:a, @claim:b]'")


def test_hint_is_once_per_citation_whatever_the_number_of_untyped_targets() -> None:
    text = _HINT_HEAD + "x [-> @claim:a; @claim:b; @claim:a] and [-> @claim:b].\n"
    assert [line for line, _ in _hints(text)] == [5, 5]


def test_hint_keeps_an_escaped_arrow_as_rendered_and_quotes_it_as_written() -> None:
    ((_, message),) = _hints(_HINT_HEAD + "x [&rarr; @claim:a (supports); @claim:b].\n")
    assert message.startswith("'[&rarr; @claim:a (supports); @claim:b]' ")
    assert message.endswith("write '[→ @claim:a (supports)] [ref: @claim:b]'")


@pytest.mark.parametrize(
    "citation",
    [
        "[-> @claim:a (supports)]",  # every target typed
        "[-> @claim:a (supports);]",  # the clause with no relation is empty
        "[ref: @claim:a, @claim:b]",  # a reference citation
        "[-> @claim:a, junk]",  # a dropped list item: W_MALFORMED_CITATION, no hint
        "[-> @claim:a; (refutes)]",  # a relation-only clause
        "[-> @claim:a (supports); @claim:b, junk]",
        "[-> junk]",  # no valid target: prose
        "[-> @claim:a",  # unclosed
        "[ref: @claim:a (supports)]",  # malformed reference citation
        "`[-> @claim:a]`",  # code
    ],
)
def test_no_hint_outside_its_condition(citation: str) -> None:
    assert _hints(_HINT_HEAD + f"x {citation}.\n") == []


def test_citation_with_a_dropped_item_draws_the_warning_and_no_hint() -> None:
    codes = _codes_at(_HINT_HEAD + "x [-> @claim:a, junk].\n")
    assert codes == [(5, "W_MALFORMED_CITATION")]


def test_no_hint_in_a_metadata_value_or_an_html_comment() -> None:
    text = _HINT_HEAD.replace(
        "**Claim (B):** b.\n", "**Claim (B):** b.\n\n> [meta: note] [-> @claim:a]\n"
    )
    assert _hints(text + "<!-- [-> @claim:a] -->\n") == []


def test_hint_does_not_change_the_parse() -> None:
    ir = parse_text_doc(_HINT_HEAD + "x [-> @claim:a (supports); @claim:b].\n")
    assert ir.edges == [("@claim:b", "@claim:a", "supports")]
    assert sorted(ir.refs) == ["@claim:a", "@claim:b"]


def test_reference_citation_with_a_dropped_item_is_reported_once_per_item() -> None:
    codes = _codes_at(_HINT_HEAD + "x [ref: @claim:a, junk, @claim:b, more].\n")
    assert codes == [(5, "W_MALFORMED_CITATION"), (5, "W_MALFORMED_CITATION")]


@pytest.mark.parametrize(
    "citation",
    [
        "[ref: @claim:a (supports)]",
        "[ref: @claim:a, @claim:b (supports)]",
        "[ref: @claim:a, (supports)]",
        "[ref: @claim:a, junk (bogus)]",
        "[ref: @claim:a; @claim:b]",
        "[ref: @claim:a;]",
        "[ref: ; @claim:a]",
    ],
)
def test_malformed_reference_citation_is_one_warning_and_gives_no_ref_or_edge(
    citation: str,
) -> None:
    text = _HINT_HEAD + f"x {citation}.\n"
    assert _codes_at(text) == [(5, "W_MALFORMED_CITATION")]
    assert "gives no ref and no edge" in _lint(text)[0].message
    ir = parse_text_doc(text)
    assert ir.refs == {} and ir.edges == []


@pytest.mark.parametrize(
    "citation",
    [
        "[ref: junk]",
        "[ref: @REQ#3]",
        "[ref: ]",
        "[ref: (supports)]",
        "[ref: @claim:a (Supports)]",
        "[Ref: @claim:a]",
        "[ref : @claim:a]",
        "[refs: @claim:a]",
        "[*ref*: @claim:a]",
    ],
)
def test_reference_shapes_with_no_valid_target_or_opener_are_prose_with_no_warning(
    citation: str,
) -> None:
    text = _HINT_HEAD + f"x {citation}.\n"
    assert _codes_at(text) == []
    assert parse_text_doc(text).refs == {}


def test_unclosed_reference_opener_is_reported_when_a_target_follows() -> None:
    assert _codes_at(_HINT_HEAD + "x [ref: @claim:a and then.\n") == [
        (5, "W_MALFORMED_CITATION")
    ]
    assert _codes_at(_HINT_HEAD + "x [ref: junk.\n") == []


def test_unclosed_opener_message_names_what_each_kind_loses() -> None:
    """Regression (RK-20): an unclosed '[ref:' gives no ref, an unclosed arrow no edge;
    the next opener that cuts either short can be of either kind."""

    def messages(text: str) -> list[str]:
        return [w.message for w in _lint(text) if w.code == "W_MALFORMED_CITATION"]

    assert messages("x [ref: @claim:a and then.\n") == [f"'[ref: @claim:a{_UNCLOSED_REF}"]
    assert messages("x [ref: @claim:a [-> @claim:b (supports)].\n") == [
        f"'[ref: @claim:a{_UNCLOSED_REF}"
    ]
    assert messages("x [-> @claim:a and then.\n") == [f"'[-> @claim:a{_UNCLOSED}"]
    assert messages("x [-> @claim:a [ref: @claim:b].\n") == [f"'[-> @claim:a{_UNCLOSED}"]
    assert messages("x [→ @claim:a and [ref:@claim:b\n") == [
        f"'[→ @claim:a{_UNCLOSED}",
        f"'[ref:@claim:b{_UNCLOSED_REF}",
    ]


def test_reference_citation_draws_no_spacing_warning_and_records_refs_not_edges() -> (
    None
):
    text = _HINT_HEAD + "x [ref:@claim:a,\n@claim:b].\n"
    assert _codes_at(text) == []
    ir = parse_text_doc(text)
    assert ir.edges == []
    assert sorted(ir.refs) == ["@claim:a", "@claim:b"]
    assert [site for sites in ir.refs.values() for site in sites] == [
        (5, "@claim:b"),
        (5, "@claim:b"),
    ]


def test_openers_of_both_kinds_interleave_by_the_last_opener() -> None:
    ir = parse_text_doc(
        _HINT_HEAD + "x [ref: @claim:a and then [-> @claim:a (supports)].\n"
    )
    assert ir.edges == [("@claim:b", "@claim:a", "supports")]
    assert list(ir.refs) == ["@claim:a"] and len(ir.refs["@claim:a"]) == 1
    ir = parse_text_doc(_HINT_HEAD + "x [-> @claim:a and then [ref: @claim:b].\n")
    assert ir.edges == [] and list(ir.refs) == ["@claim:b"]


def test_lead_sentence_drops_a_ref_citation_and_keeps_a_prose_ref_bracket() -> None:
    def lead(body: str) -> str:
        ir = parse_text_doc(f"**Claim (X):** {body}\n")
        return ir.attrs["@claim:x"].lead_sentence

    assert lead("x [ref: @claim:a]. More.") == "x ."
    assert lead("see [ref: Smith 2020]. More.") == "see [ref: Smith 2020]."
    assert (
        lead("x [ref: @claim:a (supports)]. More.") == "x ."
    )  # a malformed one is a citation
    assert lead("x [-> @claim:a and [ref: Smith 2020]. More.") == (
        "x [-> @claim:a and [ref: Smith 2020]."
    )
    assert (
        lead("x [-> junk]. More.") == "x ."
    )  # an arrow bracket is dropped whatever it holds


def test_lead_sentence_drops_a_ref_bracket_as_the_prose_stream_reads_it() -> None:
    """Regression (RK-18): whether a '[ref:' bracket is a citation, and where it ends,
    come from the inline prose stream; an arrow bracket keeps its rendered-text rule."""

    def lead(body: str) -> str:
        ir = parse_text_doc(f"**Claim (X):** {body}\n")
        return ir.attrs["@claim:x"].lead_sentence

    for written in (
        "`[ref: @claim:a]`",
        "\\[ref: @claim:a]",
        "&#91;ref: @claim:a]",
        "[*ref*: @claim:a]",
        "[**ref:** @claim:a]",
        "[ref: `@claim:a`]",
    ):
        assert lead(f"x {written} y. More.") == "x [ref: @claim:a] y.", written
    assert lead("x [ref\\: @claim:a] y. More.") == "x y."  # an escape is text
    assert lead("x [ref:\n@claim:a] y. More.") == "x y."
    # The bracket ends at the ']' the prose stream closes it with: not at an escaped
    # one, and at a link's own ']'; a code span's arrow inside it opens nothing.
    assert lead("x [ref: @claim:a, \\]] y. More.") == "x y."
    assert lead("x [ref: @claim:a, [l](u) y [-> @claim:b] z. More.") == "x y z."
    assert lead("x [ref: @claim:a, `[-> q`] y. More.") == "x y."
    assert lead("x [-> q [ref: @claim:a, `[-> q`] y. More.") == "x [-> q y."
    assert lead("x `[-> @claim:a]` y. More.") == "x y."  # RK-19: as before
    # A heading, a list item and a header holding a code span read their body the same way.
    ir = parse_text_doc(
        "## **Claim (H):** h `[ref: @claim:a]` [ref: @claim:a] z.\n\n"
        "- **Claim (I):** i `[ref: @claim:a]` [ref: @claim:a] z.\n\n"
        "**Claim (`C` [ref: @claim:a]):** c `[ref: @claim:a]` [ref: @claim:a] z.\n"
    )
    leads = sorted(a.lead_sentence for a in ir.attrs.values())
    assert leads == ["c [ref: @claim:a] z.", "h [ref: @claim:a] z.", "i [ref: @claim:a] z."]


# ===========================================================================
# S20 [indentation-guards]: W_CONTINUATION_HEADER, W_MISALIGNED_INDENT,
# W_INDENTED_CODE_HEADER (containment step 5c)
# ===========================================================================

_GUARD_CODES = ("W_CONTINUATION_HEADER", "W_MISALIGNED_INDENT", "W_INDENTED_CODE_HEADER")
_NEW_BLOCK = (
    "Start a new block for it: a blank line before it, at the indentation of the block "
    "it belongs to"
)
_CODE_FIX = "Remove the indentation that makes it code, or put the code in a fenced block."


def _guards(text: str) -> list[tuple[int, str, str]]:
    """(line, code, message) of each S20 warning of text, in the order lint gives them.

    text is not dedented: its indentation and tabs are what is tested.
    """
    return [
        (w.line, w.code, w.message)
        for w in lint_text(text, _CONFIG, file_path="test.md")
        if w.code in _GUARD_CODES
    ]


def test_continuation_header_message_names_the_paragraph_and_the_lost_node() -> None:
    """S20 item 1: the Strong span and its colon as written, the paragraph's first line,
    and the advice; at the continuation line."""
    assert _guards("Intro line.\n**Goal (G):** g.\n    - **Risk (R):** r.\n") == [
        (
            2,
            "W_CONTINUATION_HEADER",
            "'**Goal (G):**' continues the paragraph that starts on line 1, so it declares "
            f"no node. {_NEW_BLOCK}.",
        ),
        (
            3,
            "W_CONTINUATION_HEADER",
            "'**Risk (R):**' continues the paragraph that starts on line 1, so it declares "
            f"no node. {_NEW_BLOCK}.",
        ),
    ]


def test_continuation_header_quotes_a_heading_from_its_first_hash() -> None:
    """S20 item 1: a heading-shaped line that is no declaration is quoted from its '#',
    without trailing whitespace, and is no heading; a typed heading is a declaration."""
    assert _guards("**Decision (D):** d.\n    ##  Background  \t\n    ## **Goal (G)**: g.\n") == [
        (
            2,
            "W_CONTINUATION_HEADER",
            "'##  Background' continues the paragraph that starts on line 1, so it is no "
            f"heading. {_NEW_BLOCK}.",
        ),
        (
            3,
            "W_CONTINUATION_HEADER",
            "'**Goal (G)**:' continues the paragraph that starts on line 1, so it declares "
            f"no node. {_NEW_BLOCK}.",
        ),
    ]


@pytest.mark.parametrize(
    ("text", "line", "first", "quote_line"),
    [
        ("> **Claim (A):** a.\n> **Claim (B):** b.\n", 2, 1, "'>'"),
        ("> > **Claim (A):** a.\n> > **Claim (B):** b.\n", 2, 1, "'> >'"),
        ("Intro.\n\n> > [!TIP]\n> > **Claim (B):** b.\n", 4, 3, "'> >'"),
        ("- > **Claim (A):** a.\n  **Claim (B):** b.\n", 2, 1, "'>'"),
    ],
    ids=["one-deep", "two-deep", "alert-two-deep", "lazy-in-item"],
)
def test_continuation_header_in_a_blockquote_advises_a_quote_line(
    text: str, line: int, first: int, quote_line: str
) -> None:
    """S20 item 1, CN-19: one '>' per blockquote that holds the paragraph; EC7."""
    assert _guards(text) == [
        (
            line,
            "W_CONTINUATION_HEADER",
            f"'**Claim (B):**' continues the paragraph that starts on line {first}, so it "
            f"declares no node. {_NEW_BLOCK}, or a line {quote_line} before it to keep it "
            "in the blockquote.",
        )
    ]


def test_continuation_header_reads_a_setext_heading_text_and_skips_inline_constructs() -> None:
    """S20 item 1: setext heading text lines are a paragraph's lines; a line that starts
    in inline HTML, an image's text or a link title is not read; a line after a hard
    break is."""
    text = (
        "Title\n    **Claim (A):** a.\n===\n\n"
        "x <span title='a\n**Claim (B):** b.'>y</span>\n\n"
        "x ![alt\n**Claim (C):** c.](i.png)\n\n"
        '[l](u "t\n**Claim (D):** d.")\n\n'
        "x\\\n**Claim (E):** e.\n"
    )
    assert [(line, code) for line, code, _ in _guards(text)] == [
        (2, "W_CONTINUATION_HEADER"),
        (15, "W_CONTINUATION_HEADER"),
    ]


def test_misaligned_indent_message_gives_the_columns_and_the_fix() -> None:
    """S20 item 2: indentation, M, C and the item's line; '1 column' in the singular."""
    text = (
        "**Goal (G):** g.\n\n1. **Claim (A):** a.\n  - **Risk (R):** r.\n\n"
        "**Goal (H):** h.\n\n- **Claim (B):** b.\n\n **Risk (S):** s.\n"
    )
    assert _guards(text) == [
        (
            4,
            "W_MISALIGNED_INDENT",
            "indented 2 columns, between the marker (0) and the content (3) of the list item "
            "on line 3, so this block is not in that item. Indent it 3 columns to put it in "
            "the item, or 0 to end the item.",
        ),
        (
            10,
            "W_MISALIGNED_INDENT",
            "indented 1 column, between the marker (0) and the content (2) of the list item "
            "on line 8, so this block is not in that item. Indent it 2 columns to put it in "
            "the item, or 0 to end the item.",
        ),
    ]


def test_misaligned_indent_message_for_an_empty_item() -> None:
    """S20 item 2, cn-spec-choices (1): the empty item ends at the blank line after its
    marker, so the advice is to remove the blank lines."""
    assert _guards("**Goal (G):** g.\n\n  -\n\n   **Claim (C):** c.\n") == [
        (
            5,
            "W_MISALIGNED_INDENT",
            "indented 3 columns, past the marker (2) of the list item on line 3, which holds "
            "only its marker and ends at the blank line after it, so this block is not in "
            "that item. Remove the blank lines between them to put it in the item, or indent "
            "it 2 to end the item.",
        )
    ]


def test_misaligned_indent_counts_in_the_items_blockquote() -> None:
    """S20 item 2, CN-11: the indentations are counted in the frame of the item's
    innermost blockquote, from its content column, here 4 (after '- > ')."""
    text = "- > - **Decision (D):** d.\n  >\n  >  **Risk (R):** r.\n"
    assert _guards(text) == [
        (
            3,
            "W_MISALIGNED_INDENT",
            "indented 1 column, between the marker (0) and the content (2) of the list item "
            "on line 1, so this block is not in that item. Indent it 2 columns to put it in "
            "the item, or 0 to end the item.",
        )
    ]


@pytest.mark.parametrize(
    ("line", "quote", "lost"),
    [
        ("- **Risk (R):** r.", "**Risk (R):**", "declares no node"),
        ("# comment, as in a shell script  ", "# comment, as in a shell script", "is no heading"),
        ("> > [edge: supports] -> @claim:a  ", "> > [edge: supports] -> @claim:a", "gives no edge"),
        ("[meta: status] open", "[meta: status] open", "sets no metadata"),
        (
            "see [-> @claim:a] and [→ @claim:a, junk; @claim:b (refutes)] x",
            "[→ @claim:a, junk; @claim:b (refutes)]",
            "gives no edge",
        ),
    ],
    ids=["declaration", "heading", "f6", "f7", "typed-citation"],
)
def test_indented_code_header_message_quotes_each_shape(line: str, quote: str, lost: str) -> None:
    """S20 item 3: what the line holds, as written, and what it lost."""
    assert _guards(f"**Claim (A):** a.\n\n    {line}\n") == [
        (3, "W_INDENTED_CODE_HEADER", f"'{quote}' is in an indented code block, so it {lost}. {_CODE_FIX}")
    ]


def test_indented_code_header_names_the_first_shape_once_per_line() -> None:
    """S20 item 3: one warning per line, the first of declaration, heading, F6, F7 and
    typed citation; every line of the block is read, at its own line."""
    text = (
        "**Claim (A):** a.\n\n"
        "    ## **Claim (B):** b [-> @claim:a (supports)].\n"
        "    ## See [-> @claim:a (supports)].\n"
        "    plain code\n"
        "\n"
        "    > [edge: supports] -> @claim:a\n"
    )
    assert _guards(text) == [
        (3, "W_INDENTED_CODE_HEADER", f"'**Claim (B):**' is in an indented code block, so it declares no node. {_CODE_FIX}"),
        (
            4,
            "W_INDENTED_CODE_HEADER",
            f"'## See [-> @claim:a (supports)].' is in an indented code block, so it is no heading. {_CODE_FIX}",
        ),
        (
            7,
            "W_INDENTED_CODE_HEADER",
            f"'> [edge: supports] -> @claim:a' is in an indented code block, so it gives no edge. {_CODE_FIX}",
        ),
    ]


def test_continuation_line_that_is_declaration_and_heading_draws_one_warning() -> None:
    """S20 item 1: once per line; a typed heading is quoted as a declaration."""
    assert [(line, code) for line, code, _ in _guards("x.\n    ## **Goal (G):** g.\n")] == [
        (2, "W_CONTINUATION_HEADER")
    ]


def test_code_block_first_line_draws_both_warnings_and_later_lines_one() -> None:
    """S20 *Nothing else*: the first line of an indented code block starts a block, so it
    can draw W_MISALIGNED_INDENT and W_INDENTED_CODE_HEADER, in that order; its other
    lines start no block."""
    text = "-    **Decision (D):** d.\n\n    **Risk (R):** r.\n    **Risk (S):** s.\n"
    assert [(line, code) for line, code, _ in _guards(text)] == [
        (3, "W_MISALIGNED_INDENT"),
        (3, "W_INDENTED_CODE_HEADER"),
        (4, "W_INDENTED_CODE_HEADER"),
    ]


def test_guards_read_crlf_line_endings_as_lf() -> None:
    """The lines and columns are markdown-it's, which reads CRLF and CR as line ends."""
    text = (
        "**Decision (D):** d.\n    - **Risk (R):** r.\n\n"
        "1. **Claim (A):** a.\n  - **Risk (S):** s.\n\n"
        "Text.\n\n    ## Background\n"
    )
    lf = _guards(text)
    assert [(line, code) for line, code, _ in lf] == [
        (2, "W_CONTINUATION_HEADER"),
        (5, "W_MISALIGNED_INDENT"),
        (9, "W_INDENTED_CODE_HEADER"),
    ]
    assert _guards(text.replace("\n", "\r\n")) == lf
    assert _guards(text.replace("\n", "\r")) == lf


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A tab after the marker: C is 4, so 2 columns are between.
        ("-\t**Decision (D):** d.\n  - **Risk (R):** r.\n", [(2, "W_MISALIGNED_INDENT")]),
        ("-\t**Decision (D):** d.\n    - **Risk (R):** r.\n", []),
        # A tab as the line's indentation: column 4, at C of '-\t'.
        ("-\t**Decision (D):** d.\n\t- **Risk (R):** r.\n", []),
        # A tab as the line's indentation under '- ': column 4 is past C, nested.
        ("- **Decision (D):** d.\n\t- **Risk (R):** r.\n", []),
        # Space then a tab: the tab runs to column 4.
        ("1. **Decision (D):** d.\n \t- **Risk (R):** r.\n", []),
        # A tab after '>': '>' takes one column of it; the item has M 2 and C 4.
        (">\t- **Decision (D):** d.\n>    - **Risk (R):** r.\n", [(2, "W_MISALIGNED_INDENT")]),
        (">\t- **Decision (D):** d.\n>\t  - **Risk (R):** r.\n", []),
        # A tab after a list marker in a blockquote: M 0 and C 2 in the blockquote.
        ("> -\t**Decision (D):** d.\n>   - **Risk (R):** r.\n", []),
        ("> -\t**Decision (D):** d.\n>  - **Risk (R):** r.\n", [(2, "W_MISALIGNED_INDENT")]),
        # A tab that opens indented code (4 columns) and one inside a code line.
        ("**Claim (A):** a.\n\n\t-\t**Risk (R):** r.\n", [(3, "W_INDENTED_CODE_HEADER")]),
        # A tab on a continuation line and after an ATX opener.
        ("**Claim (A):** a.\n\t##\t**Risk (R):** r.\n", [(2, "W_CONTINUATION_HEADER")]),
        ("**Claim (A):** a.\n\t#\tBackground\n", [(2, "W_CONTINUATION_HEADER")]),
        # A tab between '>' markers of an F6 line in code.
        ("**Claim (A):** a.\n\n    >\t>\t[edge: supports] -> @claim:a\n", [(3, "W_INDENTED_CODE_HEADER")]),
    ],
    ids=[
        "after-marker-between", "after-marker-at-c", "indent-tab-at-c", "indent-tab-nested",
        "space-tab-indent", "after-gt-between", "after-gt-at-c", "bq-after-marker-at-c",
        "bq-after-marker-between", "code-tabs", "continuation-tabs", "continuation-heading-tab",
        "code-f6-tabs",
    ],
)
def test_guards_count_tabs_to_the_next_multiple_of_four(
    text: str, expected: list[tuple[int, str]]
) -> None:
    """S20 *Columns and indentation*: columns from the line start, a tab to the next
    multiple of 4, a '>' that takes one column of a following tab."""
    assert [(line, code) for line, code, _ in _guards(text)] == expected


def test_misaligned_indent_reads_a_link_reference_definition_as_a_block() -> None:
    """S20 item 2: any block CommonMark starts counts, a link reference definition too."""
    assert [(line, code) for line, code, _ in _guards("- **Claim (A):** a.\n\n [x]: /url\n")] == [
        (3, "W_MISALIGNED_INDENT")
    ]


def test_blank_quote_line_starts_no_block() -> None:
    """S20 *Columns and indentation*: a line of only '>' markers is blank, so it starts no
    block, though CommonMark opens an empty blockquote there."""
    assert _guards("- **Claim (A):** a.\n >\n") == []


def test_frontmatter_lines_start_no_block_and_count_from_the_file_start() -> None:
    """S20 item 2 and S14: frontmatter is no block; lines are the file's lines."""
    text = "---\n title: x\n---\n**Decision (D):** d.\n2. **Risk (R):** r.\n"
    assert [(line, code) for line, code, _ in _guards(text)] == [(5, "W_CONTINUATION_HEADER")]


def test_guard_warnings_are_merged_in_line_order() -> None:
    """The guard warnings come at their line among the other warnings."""
    text = "**Claim (A):** a [->@claim:a (supports)].\n    **Claim (B):** b.\n\n**Claimm (C):** c.\n"
    ws = lint_text(text, _CONFIG, file_path="test.md")
    assert [(w.line, w.code) for w in ws] == [
        (1, "W_UNSPACED_ARROW"),
        (2, "W_CONTINUATION_HEADER"),
        (4, "W_SUSPECTED_TYPO"),
    ]


def test_guards_do_not_change_the_parse(tmp_path: Path) -> None:
    """S20 *Nothing else*: the guards are lint only; the parse is CommonMark's."""
    text = (
        "**Goal (G):** g.\n    - **Risk (R):** r.\n\n1. **Decision (D):** d.\n"
        "  - **Risk (S):** s.\n\nText.\n\n    **Claim (X):** x [-> @goal:g (supports)].\n"
    )
    path = tmp_path / "t.md"
    path.write_text(text, encoding="utf-8")
    ir = parse(str(path), _CONFIG)
    assert sorted(ir.nodes) == ["@decision:d", "@goal:g", "@risk:s"]
    assert sorted((s, t, r) for s, t, r in ir.edges) == [
        ("@goal:g", "@decision:d", "realized_by"),
        ("@goal:g", "@risk:s", "contains"),
    ]


def _guard_doc(n: int) -> str:
    """n units, each drawing all three warnings, with lists, blockquotes and a long
    continued paragraph, so every guard runs over a document of n units."""
    unit = (
        "**Goal (G{k}):** g.\n"
        + "    - **Risk (R{k}):** r.\n" * 3
        + "\n1. **Decision (D{k}):** d.\n  - **Risk (S{k}):** s.\n"
        + "\n> - **Claim (C{k}):** c.\n>\n>  **Risk (T{k}):** t.\n\n"
        + "    **Claim (X{k}):** x.\n" * 3
        + "\n"
    )
    return "".join(unit.format(k=k) for k in range(n))


def test_guards_lint_a_large_document_in_linear_time() -> None:
    """Sixteen times the document takes about sixteen times the CPU time: the item
    chains, the blank-line scan and the inline reads are linear in its size."""
    small, big = _guard_doc(50), _guard_doc(800)
    counts = Counter(code for _, code, _ in _guards(big))
    assert counts == {
        "W_CONTINUATION_HEADER": 2400,
        "W_MISALIGNED_INDENT": 1600,
        "W_INDENTED_CODE_HEADER": 2400,
    }
    ratio = _cpu_time_per_call(lambda: lint_text(big, _CONFIG)) / _cpu_time_per_call(
        lambda: lint_text(small, _CONFIG)
    )
    assert ratio < 40


_ROOT = Path(__file__).resolve().parents[1]


def _run_lint(runner: str, path: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    """`prosedag <path> lint <flags>` on the package or the amalgam, with the packaged
    config (the file's directory holds none)."""
    env = dict(os.environ)
    if runner == "package":
        env["PYTHONPATH"] = os.pathsep.join(p for p in (str(_ROOT), env.get("PYTHONPATH", "")) if p)
        argv = [sys.executable, "-m", "prosedag"]
    else:
        argv = [sys.executable, str(_ROOT / "standalone" / "prosedag_cli.py")]
    return subprocess.run(  # fixed argv: sys.executable + repo entry point
        [*argv, str(path), "lint", *flags],
        capture_output=True,
        text=True,
        cwd=path.parent,
        env=env,
    )


@pytest.mark.parametrize("runner", ["package", "amalgam"])
@pytest.mark.parametrize(
    ("code", "text", "line"),
    [
        ("W_CONTINUATION_HEADER", "**Claim (A):** a.\n**Claim (B):** b.\n", 2),
        ("W_MISALIGNED_INDENT", "- **Claim (A):** a.\n\n **Claim (B):** b.\n", 3),
        ("W_INDENTED_CODE_HEADER", "**Claim (A):** a.\n\n    **Claim (B):** b.\n", 3),
    ],
    ids=["continuation", "misaligned", "indented-code"],
)
def test_strict_lint_exits_1_on_each_guard(
    runner: str, code: str, text: str, line: int, tmp_path: Path
) -> None:
    """S20 *Nothing else*: each code is a warning, exit 0 without --strict-lint and 1
    with it, on both runners; the line is the one the warning is about."""
    path = tmp_path / "t.md"
    path.write_text(text, encoding="utf-8")
    plain = _run_lint(runner, path)
    assert plain.returncode == 0, plain.stdout + plain.stderr
    assert f"{path}:{line} [{code}] " in plain.stdout
    assert plain.stdout.count("[W_") == 1, plain.stdout
    strict = _run_lint(runner, path, "--strict-lint")
    assert strict.returncode == 1, strict.stdout + strict.stderr


def test_empty_inline_tokens_produce_no_warnings() -> None:
    """Empty/whitespace-only inline tokens (e.g. empty heading or blank list item)
    skip header-warning inspection cleanly without crashing or emitting warnings."""
    assert lint_text("# \n\n- \n", _CONFIG, file_path="test.md") == []


def test_unquoted_spaced_path_after_valid_edge_line_is_reported_at_its_line() -> None:
    """Regression (P3-33): W_UNQUOTED_PATH_WITH_SPACES names its own line."""
    ws = _lint(
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [edge: supports] -> @claim:a\n"
        "> [edge: implements] -> specs/core systems/storage.md#@req:audit\n"
    )
    assert [(w.code, w.line) for w in ws] == [("W_UNQUOTED_PATH_WITH_SPACES", 8)]
