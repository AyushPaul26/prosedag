"""
Meta-test: diagnostic codes agree across the code, the spec and the manifest (T4).

R12 [audit-searchability]: a code the tool emits but the spec does not name is
invisible to readers of the spec; a code the spec names but nothing emits is a
stale promise; a code missing from the manifest is invisible to agents.

Three sets, asserted equal (RESERVED excepted):
- emitted: every string literal in prosedag/ that starts with a diagnostic code
  (`"E_..."`, `"W_..."`). Literals count, not `code="..."` keywords, so codes
  picked by a helper (`code=_target_not_found(v)`) are found too;
- spec: the diagnostics table in docs/specification.md (section 7.1), with each
  row marked `emitted` or `reserved`, and no other status (a row with another
  status would escape every check below);
- manifest: every code named in prosedag.cli._manifest (commands, global flags, notes).

RESERVED: codes the spec names for future use and the tool does not emit yet.

Behavioural check (P2-11): a literal proves nothing about reachability, so
every code the spec marks emitted also has at least one case in
BEHAVIOURAL_CASES: a small fixture and a command (check --json, lint, or a
fatal error) that must produce the code through the CLI, in both runners.
A code with no case, or whose case does not produce it, fails.

Scope and plan: local_docs/archived/pass1/naming_and_spec_cleanup.md Part B and Part D (T4).
"""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from prosedag.cli import _manifest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_spec_conformance import _UNNAMED_CODES  # noqa: E402
from test_spec_conformance import RUNNERS as _CONFORMANCE_RUNNERS  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC = _REPO_ROOT / "docs" / "specification.md"
_PACKAGE = _REPO_ROOT / "prosedag"

# FR4 [invisible-breakage] reserves E_UNRESOLVED_TARGET (2026-10-18 note).
RESERVED = frozenset({"E_UNRESOLVED_TARGET"})
_CLI_FLAG_ONLY_CODES = frozenset(_UNNAMED_CODES) - RESERVED

_LITERAL_CODE = re.compile(r"[\"']([EWH]_[A-Z][A-Z0-9_]*)")
_TABLE_ROW = re.compile(r"^\| `([EWH]_[A-Z0-9_]+)` \| (emitted|reserved)", re.MULTILINE)
_ANY_TABLE_ROW = re.compile(r"^\| `([EWH]_[A-Z0-9_]+)` \| ([^|]*?) *\|", re.MULTILINE)
_ANY_CODE = re.compile(r"\b([EWH]_[A-Z][A-Z0-9_]*)\b")


def _emitted_codes(text: str) -> set[str]:
    return set(_LITERAL_CODE.findall(text))


def _spec_rows(spec_text: str) -> dict[str, str]:
    """code -> status ('emitted' or 'reserved') from the diagnostics table."""
    return dict(_TABLE_ROW.findall(spec_text))


def _manifest_codes() -> set[str]:
    payload = json.dumps(
        [_manifest.COMMANDS, _manifest.GLOBAL_FLAGS, _manifest.NOTES], default=str
    )
    return set(_ANY_CODE.findall(payload))


_EMITTED = set().union(
    *(_emitted_codes(p.read_text(encoding="utf-8")) for p in _PACKAGE.rglob("*.py"))
)
_SPEC_ROWS = _spec_rows(_SPEC.read_text(encoding="utf-8"))
_MANIFEST = _manifest_codes()


def test_discovery_is_non_empty() -> None:
    assert len(_EMITTED) >= 10, f"only {len(_EMITTED)} emitted codes found"
    assert len(_SPEC_ROWS) >= 10, f"only {len(_SPEC_ROWS)} rows in the spec table"
    assert len(_MANIFEST) >= 10, f"only {len(_MANIFEST)} codes in the manifest"


def test_every_spec_row_is_emitted_or_reserved() -> None:
    """Each row of the diagnostics table has the status `emitted` or `reserved`, which
    _TABLE_ROW reads: a row with any other status (the retired `planned`) would be
    checked by nothing."""
    spec = _SPEC.read_text(encoding="utf-8")
    other = {
        code: status
        for code, status in _ANY_TABLE_ROW.findall(spec)
        if not status.startswith(("emitted", "reserved"))
    }
    assert not other, f"rows with a status other than emitted or reserved: {other}"


def test_spec_rows_are_emitted_or_reserved() -> None:
    spec_emitted = {code for code, status in _SPEC_ROWS.items() if status == "emitted"}
    spec_reserved = {code for code, status in _SPEC_ROWS.items() if status == "reserved"}
    assert spec_emitted == _EMITTED, (
        f"spec says emitted but code does not emit: {sorted(spec_emitted - _EMITTED)}; "
        f"code emits but spec lacks: {sorted(_EMITTED - spec_emitted)}"
    )
    assert spec_reserved == RESERVED, (
        f"spec reserved codes {sorted(spec_reserved)} differ from RESERVED {sorted(RESERVED)}"
    )


def test_manifest_documents_every_emitted_code() -> None:
    undocumented = sorted(_EMITTED - _MANIFEST)
    stale = sorted(_MANIFEST - _EMITTED)
    assert not undocumented, f"emitted but missing from the manifest: {undocumented}"
    assert not stale, f"in the manifest but not emitted: {stale}"


def test_linter_docstring_names_every_advisory_code() -> None:
    """Regression (P6-34): the module docstring of prosedag/linter.py lists the W_ codes
    its source emits, so a code dropped from it, a stale name or a new literal fails."""
    source = (_PACKAGE / "linter.py").read_text(encoding="utf-8")
    docstring = ast.get_docstring(ast.parse(source)) or ""
    named = {
        code for code in _ANY_CODE.findall(docstring) if code.startswith(("W_", "H_"))
    }
    emitted = {code for code in _emitted_codes(source) if code.startswith(("W_", "H_"))}
    assert named == emitted, (
        f"emitted but not in the docstring: {sorted(emitted - named)}; "
        f"in the docstring but not emitted: {sorted(named - emitted)}"
    )


# --- Behavioural check (P2-11) ----------------------------------------------


@dataclass(frozen=True)
class _Case:
    """A fixture workspace and the command that must report the code.

    via: 'check' (a check --json finding), 'lint' (a '[CODE]' lint line) or
    'fatal' (exit 1 with the code in the error message). target names the
    CLI input; '.' is the workspace directory itself.
    """

    via: str
    files: dict[str, str]
    target: str = "t.md"
    flags: tuple[str, ...] = field(default=())


def _doc(body: str) -> dict[str, str]:
    return {"t.md": f"# Doc\n\n{body}"}


# A config file in the fixture directory, which discovery finds: Claim allows a date `due`.
_METADATA_CONFIG = {"graph_config.json": '{"metadata": {"Claim": {"due": {"kind": "date"}}}}'}

# Conformance examples (tests/meta/test_spec_conformance.py::test_spec_example) already
# prove CLI reachability on both package and amalgam for every emitted code except the
# CLI-flag-only codes listed in _CLI_FLAG_ONLY_CODES. Keep behavioural cases for those
# flag-gated codes here so every emitted code remains proven reachable through the CLI.
BEHAVIOURAL_CASES: dict[str, list[_Case]] = {
    "E_UNKNOWN_QUALIFIER": [
        _Case(
            "check",
            _doc("**Sub-question [Bogus] (Q):** q.\n"),
            flags=("--strict-qualifiers",),
        )
    ],
    "E_UNKNOWN_METADATA_KEY": [
        _Case(
            "check",
            {**_doc("**Claim (A):** a.\n\n> [meta: bogus] x\n"), **_METADATA_CONFIG},
            flags=("--strict-metadata",),
        )
    ],
    "E_INVALID_METADATA_VALUE": [
        _Case(
            "check",
            {**_doc("**Claim (A):** a.\n\n> [meta: due] soon\n"), **_METADATA_CONFIG},
            flags=("--strict-metadata",),
        )
    ],
}


def _reported_codes(case: _Case, runner: str, tmp_path: Path) -> set[str]:
    """Run case's command in tmp_path via the shared in-process runner."""
    for name, text in case.files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    command = "lint" if case.via == "lint" else "check"
    json_flag = ("--json",) if case.via == "check" else ()
    run = _CONFORMANCE_RUNNERS[runner]([case.target, command, *json_flag, *case.flags], tmp_path)
    if case.via == "check":
        return {f["code"] for f in json.loads(run.out)["findings"]}
    if case.via == "lint":
        return set(re.findall(r"\[([EWH]_[A-Z0-9_]+)\]", run.out))
    assert run.code == 1, run.out + run.err
    return set(_ANY_CODE.findall(run.err))


def test_every_emitted_code_has_a_behavioural_case() -> None:
    assert set(BEHAVIOURAL_CASES) == _CLI_FLAG_ONLY_CODES, (
        f"CLI-flag-only codes without a case: {sorted(_CLI_FLAG_ONLY_CODES - set(BEHAVIOURAL_CASES))}; "
        f"redundant cases already covered by spec conformance: "
        f"{sorted(set(BEHAVIOURAL_CASES) - _CLI_FLAG_ONLY_CODES)}"
    )


@pytest.mark.parametrize("runner", sorted(_CONFORMANCE_RUNNERS))
@pytest.mark.parametrize(
    ("code", "case"),
    [(code, case) for code, cases in BEHAVIOURAL_CASES.items() for case in cases],
    ids=[
        f"{code}-{case.via}"
        for code, cases in BEHAVIOURAL_CASES.items()
        for case in cases
    ],
)
def test_emitted_code_is_reachable_through_the_cli(
    code: str, case: _Case, runner: str, tmp_path: Path
) -> None:
    """P2-11: CLI-flag-only codes are produced by the CLI, not only present as literals."""
    reported = _reported_codes(case, runner, tmp_path)
    assert code in reported, f"{case.via} on {case.files} reported {sorted(reported)}"


# Canaries: each extractor must fire on a synthetic input, or a silent
# extractor would make every parity check pass vacuously.


def test_canary_literal_code_is_found() -> None:
    assert _emitted_codes('raise X(f"E_NEW_CODE: boom")') == {"E_NEW_CODE"}


def test_canary_unquoted_name_is_ignored() -> None:
    assert _emitted_codes("E_DIRS = frozenset()\n_EXCLUDE_DIRS = 1") == set()


def test_canary_spec_row_is_parsed() -> None:
    row = "| `W_FAKE_CODE` | emitted | S1 [`canonical-id`] |"
    assert _spec_rows(row) == {"W_FAKE_CODE": "emitted"}


def test_canary_hint_code_is_read_by_every_extractor() -> None:
    """RK-5: the H_ row of section 7.1 is read as the W_ and E_ rows are, so the parity
    claim holds for it: the table row, the emitting literal and the manifest."""
    row = "| `H_FAKE_HINT` | emitted | S6 [`citation-grammar`] |"
    assert _spec_rows(row) == {"H_FAKE_HINT": "emitted"}
    assert _emitted_codes('LintWarning(code="H_FAKE_HINT")') == {"H_FAKE_HINT"}
    assert set(_ANY_CODE.findall("A hint, H_FAKE_HINT.")) == {"H_FAKE_HINT"}
    assert _SPEC_ROWS["H_UNTYPED_ARROW"] == "emitted"
    assert "H_UNTYPED_ARROW" in _EMITTED
    assert "H_UNTYPED_ARROW" in _MANIFEST


def test_canary_manifest_code_is_found() -> None:
    assert set(_ANY_CODE.findall("Exit 1 on E_FAKE_CODE.")) == {"E_FAKE_CODE"}
