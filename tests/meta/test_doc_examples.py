"""
Meta-test: every Markdown example in README, docs and the spec actually parses.

P2 [verdict-integrity] / P4 [compiler-linter-parity]: an example that the parser
silently ignores teaches syntax that produces an empty graph which still passes
`check`.

Each fenced ```markdown (or ```md) block is one test case. An optional
annotation on the nearest non-blank line before the fence sets the expectation:

    (none)                              >= 1 node and 0 lint warnings
    <!-- example: nodes=N edges=M -->   exactly N nodes and M edges
    <!-- example: fragment -->          parses, records >= 1 citation ref
    <!-- example: invalid -->           counter-example: >= 1 lint warning or 0 nodes

HTML comments are invisible on GitHub and are not ProseDAG syntax under Design B.

Plan: local_docs/archived/pass1/naming_and_spec_cleanup.md Part D (T2).
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from prosedag.linter import LintWarning, lint_text
from prosedag.parsers.markdown_parser import load_config, parse

_REPO_ROOT = Path(__file__).resolve().parents[2]
# docs/*.md includes the canonical spec (docs/specification.md).
_DOC_FILES = sorted([_REPO_ROOT / "README.md", *(_REPO_ROOT / "docs").glob("*.md")])

sys.path.insert(0, str(_REPO_ROOT / "scripts"))

from conformance_reader import SpecFormatError, group_fence_lines  # noqa: E402

# A fence may be indented (inside a list item, as in docs/syntax_reference.md); its
# body is read with the fence's indent removed, and only a fence at that indent (plus
# up to 3 spaces) closes it. Fences are expected to be space-indented: tabs are not expanded.
_FENCE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<fence>`{3,}|~{3,})(?:markdown|md)[ \t]*\r?\n"
    r"(?P<body>.*?)^(?P=indent)[ ]{0,3}(?P=fence)[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_ANNOTATION = re.compile(r"^<!--\s*example:\s*(?P<spec>.*?)\s*-->$")
_COUNTS = re.compile(r"^nodes=(?P<nodes>\d+)\s+edges=(?P<edges>\d+)$")


@dataclass(frozen=True)
class Example:
    source: str  # display path
    ordinal: int  # 1-based block index within the file
    line: int  # line of the opening fence
    body: str
    kind: str  # default | counts | fragment | invalid | malformed:<text>
    nodes: int | None = None
    edges: int | None = None

    @property
    def case_id(self) -> str:
        return f"{self.source}#{self.ordinal}"


def _annotation_for(text: str, fence_start: int) -> tuple[str, int | None, int | None]:
    before = [ln for ln in text[:fence_start].splitlines() if ln.strip()]
    if not before:
        return "default", None, None
    m = _ANNOTATION.match(before[-1].strip())
    if not m:
        return "default", None, None
    spec = m.group("spec")
    counts = _COUNTS.match(spec)
    if counts:
        return "counts", int(counts.group("nodes")), int(counts.group("edges"))
    if spec in ("fragment", "invalid"):
        return spec, None, None
    return f"malformed:{spec}", None, None


def _conformance_lines(text: str) -> frozenset[int]:
    """Opening lines of the fences that belong to a conformance group (format.md
    section 1): tests/meta/test_spec_conformance.py runs those, so each example is
    tested once. A malformed group is reported there; here its fences stay."""
    try:
        return frozenset(group_fence_lines(text))
    except SpecFormatError:
        return frozenset()


def _dedent(body: str, width: int) -> str:
    """body with up to width leading blanks removed from each line."""
    return "".join(
        line[min(width, len(line) - len(line.lstrip(" \t"))) :] for line in body.splitlines(True)
    )


def _extract_examples(text: str, source: str, skip_groups: bool = False) -> list[Example]:
    text = text.replace("\r\n", "\n")
    skip = _conformance_lines(text) if skip_groups else frozenset()
    examples: list[Example] = []
    matches = [m for m in _FENCE.finditer(text) if text[: m.start()].count("\n") + 1 not in skip]
    for ordinal, m in enumerate(matches, 1):
        kind, nodes, edges = _annotation_for(text, m.start())
        examples.append(
            Example(
                source=source,
                ordinal=ordinal,
                line=text[: m.start()].count("\n") + 1,
                body=_dedent(m.group("body"), len(m.group("indent"))),
                kind=kind,
                nodes=nodes,
                edges=edges,
            )
        )
    return examples


def _all_examples() -> list[Example]:
    out: list[Example] = []
    for fpath in _DOC_FILES:
        rel = str(fpath.relative_to(_REPO_ROOT))
        out.extend(_extract_examples(fpath.read_text(encoding="utf-8"), rel, skip_groups=True))
    return out


def _lint_warnings(text: str) -> list[LintWarning]:
    """The lint warnings of text, without its hints: a hint (an H_ code) is advisory,
    not a warning (S5 [compiler-linter-split])."""
    return [w for w in lint_text(text, load_config()) if not w.code.startswith("H_")]


def _check(example: Example, workdir: Path) -> str | None:
    """Return a failure message, or None when the example meets its expectation."""
    if example.kind.startswith("malformed:"):
        return f"unknown annotation '{example.kind.split(':', 1)[1]}'"
    doc = workdir / "example.md"
    doc.write_text(example.body, encoding="utf-8")
    ir = parse(str(doc))
    warnings = _lint_warnings(example.body)
    n_nodes, n_edges, n_refs = len(ir.nodes), len(ir.edges), len(ir.refs)
    summary = f"nodes={n_nodes} edges={n_edges} refs={n_refs} lint={[w.code for w in warnings]}"

    if example.kind == "default":
        if n_nodes >= 1 and not warnings:
            return None
        return f"expected >= 1 node and no lint warnings; got {summary}"
    if example.kind == "counts":
        if (n_nodes, n_edges) == (example.nodes, example.edges):
            return None
        return f"expected nodes={example.nodes} edges={example.edges}; got {summary}"
    if example.kind == "fragment":
        return None if n_refs >= 1 else f"expected >= 1 citation ref; got {summary}"
    if example.kind == "invalid":
        if warnings or n_nodes == 0:
            return None
        return f"counter-example parses cleanly; got {summary}"
    raise AssertionError(f"unhandled example kind {example.kind!r}")  # R4 backstop


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------


def test_discovery_is_non_empty() -> None:
    examples = _all_examples()
    assert len(examples) >= 10, f"Expected >= 10 doc examples, found {len(examples)}"


def test_doc_examples_canary(tmp_path: Path) -> None:
    text = (
        "Intro.\n\n"
        "```markdown\n**Claim (Live):** Parses.\n```\n\n"
        "```markdown\n- *Claim (dead):* in emphasis, no node.\n```\n\n"
        "<!-- example: invalid -->\n"
        "```markdown\n**Claim (Too Good):** Parses cleanly.\n```\n\n"
        "<!-- example: fragment -->\n\n"
        "```md\nSee [-> @claim:live].\n```\n\n"
        "<!-- example: nodes=1 edges=0 -->\n"
        "```markdown\n**Claim (Counted):** One.\n```\n\n"
        "<!-- example: bogus -->\n"
        "```markdown\n**Claim (X):** y\n```\n"
    )
    # Fed as CRLF: extraction must tolerate Windows line endings (R7 line-ending rule).
    examples = _extract_examples(text.replace("\n", "\r\n"), "canary.md")
    assert [e.kind for e in examples] == [
        "default",
        "default",
        "invalid",
        "fragment",
        "counts",
        "malformed:bogus",
    ]
    results = [_check(e, tmp_path) for e in examples]
    assert results[0] is None  # live default block passes
    assert results[1] is not None  # dead block (header in emphasis) is caught
    assert results[2] is not None  # counter-example that parses is caught
    assert results[3] is None  # fragment with a ref passes
    assert results[4] is None  # exact counts match
    assert results[5] is not None and "unknown annotation" in results[5]


def test_indented_fence_canary(tmp_path: Path) -> None:
    """A fence inside a list item is extracted, its body without the fence's indent."""
    text = (
        "* **Aliases:** declared after the topic:\n"
        "  ```markdown\n"
        "  **Claim (Nested):** In a list item.\n"
        "    Indented deeper.\n"
        "  ```\n"
        "  Prose after.\n"
    )
    (example,) = _extract_examples(text, "canary.md")
    assert example.line == 2
    assert example.body == "**Claim (Nested):** In a list item.\n  Indented deeper.\n"
    assert _check(example, tmp_path) is None
    # A fence indented deeper than the opener's indent plus 3 spaces does not close it.
    deeper = "* Item:\n  ```markdown\n  A.\n        ```\n  B.\n  ```\n"
    assert [e.body for e in _extract_examples(deeper, "canary.md")] == ["A.\n      ```\nB.\n"]


def test_no_lint_warnings_check_ignores_hints_and_counts_warnings(tmp_path: Path) -> None:
    """Regression (RK-23, M28): an untyped arrow citation draws only a hint, which the
    'no lint warnings' check ignores; a warning still counts."""
    head = "**Claim (A):** a.\n\n**Claim (B):** b"
    hinted = head + " [-> @claim:a].\n"
    warned = head + " [-> @claim:a, junk].\n"
    assert [w.code for w in lint_text(hinted, load_config())] == ["H_UNTYPED_ARROW"]
    assert _lint_warnings(hinted) == []
    assert [w.code for w in _lint_warnings(warned)] == ["W_MALFORMED_CITATION"]
    as_example = [Example("x.md", n, 1, body, "default") for n, body in enumerate((hinted, warned), 1)]
    assert _check(as_example[0], tmp_path) is None
    assert _check(as_example[1], tmp_path) is not None


def test_doc_examples_skip_conformance_groups() -> None:
    """A markdown fence that belongs to a conformance group is tested by
    test_spec_conformance.py, not here (format.md section 1)."""
    text = (
        "### **S9 [`supersession`]** Rule\n\n"
        "```markdown\n**Claim (Grouped):** In a group.\n```\n\n"
        '```json expected\n{"nodes": {}}\n```\n\n'
        "```markdown file=a.md\n**Claim (A):** Workspace file.\n```\n\n"
        "```markdown file=b.md\n**Claim (B):** Workspace file.\n```\n\n"
        '```json expected\n{"nodes": {}}\n```\n\n'
        "```markdown\n**Claim (Plain):** Not in a group.\n```\n"
    )
    assert len(_extract_examples(text, "x.md")) == 2  # no skipping by default: file= does not match
    kept = _extract_examples(text, "x.md", skip_groups=True)
    assert [e.body for e in kept] == ["**Claim (Plain):** Not in a group.\n"]
    assert kept[0].ordinal == 1


# ---------------------------------------------------------------------------
# One case per example
# ---------------------------------------------------------------------------


def _cases() -> list[object]:
    return [pytest.param(ex, id=ex.case_id) for ex in _all_examples()]


@pytest.mark.parametrize("example", _cases())
def test_doc_example_is_live(example: Example, tmp_path: Path) -> None:
    failure = _check(example, tmp_path)
    if failure:
        pytest.fail(f"{example.source}:{example.line} ({example.kind}): {failure}")
