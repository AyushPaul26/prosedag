"""
Meta-test: spec citations use registered `ID [slug]` pairs (T3).

R12 [audit-searchability]: a citation that names a unit by ordinal alone goes
stale on renumbering, and a bare section or form number cannot be grepped back
to the unit it means.

Registry: the spec itself. Every normative unit is defined once in
docs/specification.md as `**S9 [`supersession`]**` (ordinal, then slug in
backticks). Citations everywhere else write `S9 [supersession]`. The slug is the
identity; the ordinal is a hint that must match the registry.

Checks, per scanned file:
- every `ORD [slug]` names a slug in the registry, with the ordinal the registry
  gives it (a stale ordinal after a renumber fails);
- no bare `§n`, `Form n.n`, `FR-n` or `EC-n` outside the spec (the spec's own
  section numbers are headings, not citations).

Scope and plan: local_docs/archived/pass1/naming_and_spec_cleanup.md Part B and Part D (T3).
standalone/prosedag_cli.py is excluded (generated), and so is this file (canary text).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_FILE = Path(__file__).resolve()
_SPEC = _REPO_ROOT / "docs" / "specification.md"
_EXCLUDED = frozenset({_REPO_ROOT / "standalone" / "prosedag_cli.py", _THIS_FILE})

_SCAN_GLOBS = (
    "prosedag/**/*.py",
    "tests/**/*.py",
    "tests/**/*.md",
    "docs/**/*.md",
    "README.md",
    "scripts/build_amalgam.py",
)

# **S9 [`supersession`]**: a registry definition in the spec.
_DEFINITION = re.compile(r"\*\*([A-Z]{1,2}\d+) \[`([a-z0-9-]+)`\]\*\*")
# S9 [supersession] or S9 [`supersession`]: a citation, in the spec or anywhere else.
# The slug may wrap to the next line: after the ID's line ends (optionally closing a
# string literal), and after the next line's indent, an optional comment or quote
# marker (`#`, `>`) and an optional string opening (`"`, `r"`, `f'`, ...).
_CITATION = re.compile(
    r"\b((?:FR|EC|F|S|X)\d+)"
    r"(?: |[ \t]*[\"']?[ \t]*\n[ \t]*(?:[#>][ \t]*)?(?:[rfb]?[\"'])?)"
    r"\[`?([a-z0-9-]+)`?\]"
)
_BARE = re.compile(r"§|\bForms? 2\.[1-6]\b|\bFR-\d|\bEC-\d")


@dataclass(frozen=True)
class Violation:
    line: int
    problem: str


def _definitions(spec_text: str) -> list[tuple[str, str]]:
    """(ordinal, slug) for every registry definition, in spec order."""
    return _DEFINITION.findall(spec_text)


def _violations(text: str, registry: dict[str, str], *, allow_bare: bool) -> list[Violation]:
    found: list[Violation] = []
    # Over the whole text, so a wrapped citation is read; its line is the ID's line.
    for m in _CITATION.finditer(text):
        ordinal, slug = m.groups()
        lineno = text.count("\n", 0, m.start()) + 1
        if slug not in registry:
            found.append(Violation(lineno, f"unknown slug [{slug}]"))
        elif registry[slug] != ordinal:
            found.append(
                Violation(lineno, f"{ordinal} [{slug}] should be {registry[slug]} [{slug}]")
            )
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not allow_bare:
            for match in _BARE.finditer(line):
                found.append(
                    Violation(lineno, f"bare citation {match.group(0)!r}: cite as ID [slug]")
                )
    return sorted(found, key=lambda v: v.line)


def _scanned_files() -> list[Path]:
    files = {p for pattern in _SCAN_GLOBS for p in _REPO_ROOT.glob(pattern) if p.is_file()}
    return sorted(p for p in files if p not in _EXCLUDED)


_FILES = _scanned_files()
_DEFS = _definitions(_SPEC.read_text(encoding="utf-8"))
_REGISTRY = {slug: ordinal for ordinal, slug in _DEFS}


def test_discovery_is_non_empty() -> None:
    assert len(_FILES) >= 20, f"only {len(_FILES)} files scanned"
    assert _SPEC in _FILES


def test_registry_is_well_formed() -> None:
    assert len(_DEFS) >= 30, f"only {len(_DEFS)} registry definitions in the spec"
    slugs = [slug for _, slug in _DEFS]
    ordinals = [ordinal for ordinal, _ in _DEFS]
    duplicate_slugs = sorted({s for s in slugs if slugs.count(s) > 1})
    duplicate_ordinals = sorted({o for o in ordinals if ordinals.count(o) > 1})
    assert not duplicate_slugs, f"slug defined twice in the spec: {duplicate_slugs}"
    assert not duplicate_ordinals, f"ordinal defined twice in the spec: {duplicate_ordinals}"


@pytest.mark.parametrize(
    "path", _FILES, ids=lambda p: p.relative_to(_REPO_ROOT).as_posix()
)
def test_citations_match_registry(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    found = _violations(text, _REGISTRY, allow_bare=path == _SPEC)
    report = [f"{path.relative_to(_REPO_ROOT).as_posix()}:{v.line}: {v.problem}" for v in found]
    assert not found, "\n".join(report)


# Canaries: each checker must fire on a synthetic bad input, or a silent
# checker would pass every file.


def test_canary_unknown_slug_fires() -> None:
    found = _violations("See S9 [supersesion] here.", _REGISTRY, allow_bare=False)
    assert [v.problem for v in found] == ["unknown slug [supersesion]"]


@pytest.mark.parametrize(
    "wrap", ["\n    ", "\n    # ", "\n> ", ' "\n    "'], ids=["indent", "comment", "quote", "string"]
)
def test_canary_wrapped_citation_is_checked(wrap: str) -> None:
    """A citation wrapped between the ID and the slug is checked, on the ID's line."""
    found = _violations(f"Intro.\nSee S10{wrap}[supersession] here.", _REGISTRY, allow_bare=False)
    assert [(v.line, v.problem) for v in found] == [(2, "S10 [supersession] should be S9 [supersession]")]
    assert _violations(f"Intro.\nSee S9{wrap}[supersession] here.", _REGISTRY, allow_bare=False) == []


def test_canary_stale_ordinal_fires() -> None:
    found = _violations("See S10 [supersession] here.", _REGISTRY, allow_bare=False)
    assert [v.problem for v in found] == ["S10 [supersession] should be S9 [supersession]"]


@pytest.mark.parametrize("bare", ["§4.4", "(Form 2.6)", "FR-2", "EC-1"])
def test_canary_bare_citation_fires(bare: str) -> None:
    found = _violations(f"See {bare} for the rule.", _REGISTRY, allow_bare=False)
    assert len(found) == 1, found


def test_canary_bare_citation_allowed_in_spec() -> None:
    assert _violations("Section §4.4 heading.", _REGISTRY, allow_bare=True) == []


def test_canary_valid_citations_pass() -> None:
    text = "Per S9 [supersession], F5 [typed-citation] and FR2 [id-collision] hold."
    assert _violations(text, _REGISTRY, allow_bare=False) == []


def test_canary_definition_parses() -> None:
    spec = "### 4.4 **S9 [`supersession`]** The Explicit Supersession Rule\n**Decision (X):** y"
    assert _definitions(spec) == [("S9", "supersession")]
