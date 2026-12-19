"""
Meta-test: the executable examples in docs/specification.md and in the
per-rule files of docs/conformance/.

Every example group (format: local_docs/conformance/format.md) is run by two
runners, and the normal form of each result is compared with the `json expected`
block:

  package   prosedag.cli.query.main(), called in-process with the same argv the
            CLI takes (export --format json, check --json, lint). The code
            paths are the CLI's own, so the result is what the CLI reports.
  amalgam   standalone/prosedag_cli.py loaded once in-process via importlib
            (plus test_amalgam_subprocess_smoke for __main__ / no-PYTHONPATH).

Each example runs in a fresh temp directory that is the working directory, with
its config (when given) passed through --config, so no graph_config.json of the
repo is ever discovered.

P2 [verdict-integrity]: expected outputs are written from the spec, never taken
from a run of the product. run_example also enforces P2 item 2 for every example
on both runners: `check` exits 1 exactly when `check --json` lists a finding. The
same check applies where tests/reference/test_reference_parser.py calls
run_example.
"""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import build_conformance  # noqa: E402
from conformance_reader import (  # noqa: E402
    FOLDER,
    README,
    SINGLE_DOC,
    SPEC_PATH,
    Example,
    SpecFormatError,
    codes_named,
    diagnostic_codes,
    edge_key,
    folder_example_counts,
    read_all,
    read_examples,
    read_folder,
    read_repo,
    readme_count_errors,
    rule_definitions,
    rule_slugs,
    site_key,
    slugs_without_spec_example,
)

_SPEC = _REPO_ROOT / "docs" / "specification.md"
_FOLDER = _REPO_ROOT / "docs" / "conformance"
_AMALGAM = _REPO_ROOT / "standalone" / "prosedag_cli.py"
_FATAL = re.compile(r"^(E_[A-Z0-9_]+):", re.MULTILINE)
_LINT_LINE = re.compile(r"^.*:\d+ \[([EWH]_[A-Z0-9_]+)\] ", re.MULTILINE)


class RunnerError(Exception):
    """The runner could not produce a result (not a mismatch)."""


class VerdictMismatchError(Exception):
    """`check`'s exit code disagrees with the findings it lists (P2 [verdict-integrity])."""


@dataclass
class Run:
    code: int
    out: str
    err: str


# ---------------------------------------------------------------------------
# Runners
# ---------------------------------------------------------------------------


def _invoke_main(main_fn: Callable[[], None], argv: list[str], cwd: Path) -> Run:
    out, err = io.StringIO(), io.StringIO()
    saved_argv, saved_cwd = sys.argv, os.getcwd()
    code = 0
    os.chdir(cwd)
    sys.argv = ["prosedag", *argv]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main_fn()
            except SystemExit as e:
                if isinstance(e.code, int):
                    code = e.code
                elif e.code is None:
                    code = 0
                else:  # sys.exit("message"): the message goes to stderr, exit 1
                    err.write(str(e.code) + "\n")
                    code = 1
    finally:
        sys.argv = saved_argv
        os.chdir(saved_cwd)
    return Run(code, out.getvalue(), err.getvalue())


def _run_package(argv: list[str], cwd: Path) -> Run:
    from prosedag.cli import query

    return _invoke_main(query.main, argv, cwd)


@functools.cache
def _amalgam_main() -> Callable[[], None]:
    """Load standalone/prosedag_cli.py once in-process (mirrors main()'s in-process contract)."""
    spec = importlib.util.spec_from_file_location("_prosedag_amalgam_conformance", _AMALGAM)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    main_fn: Callable[[], None] = mod.main
    return main_fn


def _run_amalgam(argv: list[str], cwd: Path) -> Run:
    return _invoke_main(_amalgam_main(), argv, cwd)


def _run_amalgam_subprocess(argv: list[str], cwd: Path) -> Run:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run(
        [sys.executable, str(_AMALGAM), *argv],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    return Run(proc.returncode, proc.stdout, proc.stderr)


RUNNERS: dict[str, Callable[[list[str], Path], Run]] = {
    "package": _run_package,
    "amalgam": _run_amalgam,
}


def _materialize(example: Example, base: Path) -> tuple[Path, str, list[str]]:
    """Write the example's files into <base>/ws. Returns (cwd, target, config argv)."""
    ws = base / "ws"
    ws.mkdir(parents=True)
    for rel, text in example.files.items():
        path = ws / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    config_argv: list[str] = []
    if example.config is not None:
        cfg = base / "config.json"  # outside the workspace
        cfg.write_text(json.dumps(example.config), encoding="utf-8")
        config_argv = ["--config", str(cfg)]
    target = "." if example.workspace else SINGLE_DOC
    return ws, target, config_argv


def _fatal_code(run: Run) -> str | None:
    if run.code == 0:
        return None
    m = _FATAL.search(run.err) or _FATAL.search(run.out)
    return m.group(1) if m else None


def _json_out(run: Run, what: str) -> Any:
    try:
        return json.loads(run.out)
    except json.JSONDecodeError as e:
        raise RunnerError(
            f"{what}: no JSON on stdout (exit {run.code}): {e}\n"
            f"stdout: {run.out[:300]!r}\nstderr: {run.err[:300]!r}"
        ) from e


def _source(source: str) -> str | None:
    """A root-level source (`<file>:root`, EC1) reads as None, in refs and edges: no file paths."""
    return None if not source.startswith("@") and source.endswith(":root") else source


def run_example(
    example: Example,
    runner: str,
    base: Path,
    *,
    include_lint: bool = True,
) -> dict[str, Any]:
    """The normal form of what `runner` reports for the example."""
    invoke = RUNNERS[runner]
    cwd, target, cfg = _materialize(example, base)

    def call(*command: str) -> Run:
        return invoke([target, *cfg, *command], cwd)

    exported = call("export", "--format", "json")
    fatal = _fatal_code(exported)
    if fatal is not None:
        return {"fatal": fatal}
    if exported.code != 0:
        raise RunnerError(
            f"export failed (exit {exported.code}): {exported.err.strip() or exported.out.strip()}"
        )
    data = _json_out(exported, "export")
    attrs = data["attrs"]
    nodes = {
        nid: {
            "type": attrs[nid]["type"],
            "topic": attrs[nid]["topic"],
            "qualifier": attrs[nid]["qualifier"],
            "aliases": list(attrs[nid]["aliases"]),
            "parent": attrs[nid]["parent_id"],
            # .get: an export from before node metadata (S18 [metadata-grammar]) has no key.
            "metadata": dict(attrs[nid].get("metadata", {})),
            "line": attrs[nid]["line"],
        }
        for nid in data["nodes"]
    }
    check_run = call("check", "--json")
    checked = _json_out(check_run, "check --json")
    # P2 [verdict-integrity] item 2: `check` exits 1 exactly when it lists a finding.
    want_code = 1 if checked["findings"] else 0
    if check_run.code != want_code:
        raise VerdictMismatchError(
            f"check --json exit {check_run.code}, but it lists "
            f"{len(checked['findings'])} finding(s): want exit {want_code}"
        )
    result: dict[str, Any] = {
        "nodes": nodes,
        "edges": sorted(([_source(u), v, rel] for u, v, rel in data["edges"]), key=edge_key),
        "refs": {
            t: sorted(([ln, _source(src)] for ln, src in sites), key=site_key)
            for t, sites in data["refs"].items()
        },
        "check": sorted(f["code"] for f in checked["findings"]),
    }
    if include_lint:
        linted = call("lint")
        if linted.code not in (0, 1):
            raise RunnerError(f"lint failed (exit {linted.code}): {linted.err.strip()}")
        result["lint"] = sorted(_LINT_LINE.findall(linted.out))
    return result


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def _list_diff(key: str, want: list[Any], got: list[Any]) -> list[str]:
    w = Counter(json.dumps(x) for x in want)
    g = Counter(json.dumps(x) for x in got)
    out = [f"  {key}: missing {k}" for k in sorted((w - g).elements())]
    out += [f"  {key}: unexpected {k}" for k in sorted((g - w).elements())]
    return out


def diff(want: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """Key-level differences between two normal forms; empty when equal."""
    lines: list[str] = []
    for key in sorted(set(want) | set(got)):
        if want.get(key) == got.get(key):
            continue
        if key not in want or key not in got:
            lines.append(f"  {key}: expected {want.get(key, '<absent>')!r}, got {got.get(key, '<absent>')!r}")
        elif key == "nodes":
            for nid in sorted(set(want[key]) | set(got[key])):
                w, g = want[key].get(nid), got[key].get(nid)
                if w is None or g is None:
                    lines.append(f"  nodes[{nid}]: {'unexpected node' if w is None else 'missing node'}")
                    continue
                lines += [
                    f"  nodes[{nid}].{f}: expected {w[f]!r}, got {g[f]!r}"
                    for f in sorted(w)
                    if w[f] != g[f]
                ]
        elif key == "refs":
            for t in sorted(set(want[key]) | set(got[key])):
                w, g = want[key].get(t), got[key].get(t)
                if w != g:
                    lines.append(f"  refs[{t}]: expected {w!r}, got {g!r}")
        elif isinstance(want[key], list):
            lines += _list_diff(key, want[key], got[key])
        else:
            lines.append(f"  {key}: expected {want[key]!r}, got {got[key]!r}")
    return lines


def check_example(example: Example, runner: str, base: Path) -> str | None:
    """A failure message, or None when the runner's output equals the expected block."""
    try:
        got = run_example(example, runner, base)
    except RunnerError as e:
        return f"[{runner}] runner error: {e}"
    except VerdictMismatchError as e:
        return f"[{runner}] verdict mismatch: {e}"
    lines = diff(example.expected, got)
    if not lines:
        return None
    return f"[{runner}] output differs from the expected block:\n" + "\n".join(lines)


# ---------------------------------------------------------------------------
# The spec and the example files
# ---------------------------------------------------------------------------


def _examples() -> list[Example]:
    return read_repo(_REPO_ROOT)


def test_example_groups_are_well_formed() -> None:
    try:
        examples = _examples()
    except SpecFormatError as e:
        pytest.fail(str(e))
    ids = [ex.id for ex in examples]
    assert len(ids) == len(set(ids)), "duplicate example IDs"


# Examples the spec states ahead of the product: each fails on it until the code
# change lands (red first), as a known bug does (tests/test_known_bugs.py). When the
# change lands the example XPASSes and strict mode fails the run: delete its entry.
# Empty since the indentation guards of S20 [indentation-guards] landed
# (containment step 5c).
PENDING: dict[str, str] = {}


def _cases() -> Iterator[object]:
    try:
        examples = _examples()
    except SpecFormatError:
        return  # reported by test_example_groups_are_well_formed
    for ex in examples:
        marks = [pytest.mark.xfail(strict=True, reason=PENDING[ex.id])] if ex.id in PENDING else []
        for runner in RUNNERS:
            yield pytest.param(ex, runner, id=f"{ex.id}-{runner}", marks=marks)


def test_pending_examples_exist() -> None:
    """A PENDING entry names an example that exists, so none outlives its example."""
    assert set(PENDING) <= {ex.id for ex in _examples()}


@pytest.mark.parametrize(("example", "runner"), list(_cases()))
def test_spec_example(example: Example, runner: str, tmp_path: Path) -> None:
    failure = check_example(example, runner, tmp_path)
    if failure:
        pytest.fail(f"{example.source}:{example.line} ({example.id}, {example.rule})\n{failure}")


def test_readme_links_every_example_file_once_in_spec_order() -> None:
    files = read_folder(_FOLDER)
    names = sorted(n for n in files if n != README)
    if not names:
        return  # nothing to list yet
    assert README in files, f"{FOLDER}/{README} is missing"
    order = rule_definitions(_SPEC.read_text(encoding="utf-8"))
    expected = [s for s in order if f"{s}.md" in names]
    assert len(expected) == len(names), "an example file is named for no rule slug of the spec"
    assert _readme_links(files[README]) == expected


def _readme_links(readme: str) -> list[str]:
    return re.findall(r"\(([a-z0-9-]+)\.md\)", readme)


def test_readme_counts_the_examples_of_each_file() -> None:
    """Regression (#24): each README entry's "(N more examples)" is the number of
    example groups in its file, so adding or removing an example cannot leave the
    README stale. scripts/build_conformance.py --verify runs the same check."""
    files = read_folder(_FOLDER)
    if README not in files:
        return  # test_readme_links_every_example_file_once_in_spec_order reports it
    counts = folder_example_counts(_SPEC.read_text(encoding="utf-8"), files)
    errors = readme_count_errors(files[README], counts)
    assert not errors, "\n".join(errors)


# ---------------------------------------------------------------------------
# Canary
# ---------------------------------------------------------------------------

_DECISION = "**Decision (Engine):** Use LMDB.\n\n- **Risk (Map Size):** Growth needs space.\n"
_DECISION_EXPECTED = (
    '{"nodes": {'
    '"@decision:engine": {"type": "Decision", "topic": "Engine", "line": 1},'
    '"@risk:map-size": {"type": "Risk", "topic": "Map Size", '
    '"parent": "@decision:engine", "line": 3}},'
    '"edges": [["@decision:engine", "@risk:map-size", "threatened_by"]]}'
)


def _group(inputs: str, expected: str, config: str | None = None, rule: str = "S9") -> str:
    out = f"## **{rule} [`supersession`]** Rule\n\nProse.\n\n{inputs}\n"
    if config is not None:
        out += f"\n```json config\n{config}\n```\n"
    return out + f"\n```json expected\n{expected}\n```\n"


def _md(body: str, info: str = "markdown") -> str:
    return f"```{info}\n{body}```\n"


def test_spec_conformance_canary(tmp_path: Path) -> None:
    good = _group(_md(_DECISION), _DECISION_EXPECTED)
    wrong = _group(_md(_DECISION), _DECISION_EXPECTED.replace('"line": 3', '"line": 4'))
    workspace = _group(
        _md(_DECISION, "markdown file=a.md")
        + "\n"
        + _md("**Goal (Speed):** Be fast. See [-> @decision:engine].\n", "markdown file=sub/b.md"),
        '{"nodes": {'
        '"@decision:engine": {"type": "Decision", "topic": "Engine", "line": 1},'
        '"@risk:map-size": {"type": "Risk", "topic": "Map Size", '
        '"parent": "@decision:engine", "line": 3},'
        '"@goal:speed": {"type": "Goal", "topic": "Speed", "line": 1}},'
        '"edges": [["@decision:engine", "@risk:map-size", "threatened_by"]],'
        '"refs": {"@decision:engine": [[1, "@goal:speed"]]},'
        '"check": ["E_ORPHAN_NODE"],'
        '"lint": ["H_UNTYPED_ARROW"]}',
    )
    with_config = _group(
        _md("**Widget (Cog):** A part.\n"),
        '{"nodes": {"@widget:cog": {"type": "Widget", "topic": "Cog", "line": 1}},'
        '"check": ["E_ORPHAN_NODE"]}',
        config='{"types": ["Widget"]}',
    )
    fatal = _group(
        _md("**Decision (Engine):** A.\n\n**Decision (Engine):** B.\n"),
        '{"fatal": "E_DUPLICATE_NODE_ID"}',
    )
    text = "\n".join([good, wrong, workspace, with_config, fatal])
    examples = read_examples(text)
    assert [e.id for e in examples] == ["supersession-" + str(n) for n in range(1, 6)]
    assert [e.workspace for e in examples] == [False, False, True, False, False]
    assert examples[3].config == {"types": ["Widget"]}
    assert examples[2].files.keys() == {"a.md", "sub/b.md"}
    assert examples[0].expected["nodes"]["@risk:map-size"]["qualifier"] is None  # defaults
    assert examples[0].expected["check"] == []
    assert examples[4].expected == {"fatal": "E_DUPLICATE_NODE_ID"}

    for runner in RUNNERS:
        for n, ex in enumerate(examples):
            failure = check_example(ex, runner, tmp_path / f"{runner}{n}")
            if n == 1:
                assert failure is not None and f"[{runner}]" in failure, runner
                assert "nodes[@risk:map-size].line" in failure
            else:
                assert failure is None, (runner, ex.id, failure)


_ORPHAN = _group(
    _md("**Goal (A):** x.\n"),
    '{"nodes": {"@goal:a": {"type": "Goal", "topic": "A", "line": 1}}, "check": ["E_ORPHAN_NODE"]}',
)


@pytest.mark.parametrize("runner", sorted(RUNNERS))
@pytest.mark.parametrize(
    ("group", "forced", "needle"),
    [
        (_ORPHAN, 0, "check --json exit 0, but it lists 1 finding(s): want exit 1"),
        (_group(_md(_DECISION), _DECISION_EXPECTED), 1, "check --json exit 1, but it lists 0 finding(s): want exit 0"),
    ],
    ids=["finding-exit-0", "clean-exit-1"],
)
def test_check_exit_code_canary(
    runner: str, group: str, forced: int, needle: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A runner whose `check` exit code disagrees with the findings it lists fails the example."""
    real = RUNNERS[runner]

    def forced_check(argv: list[str], cwd: Path) -> Run:
        got = real(argv, cwd)
        return Run(forced, got.out, got.err) if "check" in argv else got

    example = read_examples(group)[0]
    assert check_example(example, runner, tmp_path / "real") is None
    monkeypatch.setitem(RUNNERS, runner, forced_check)
    failure = check_example(example, runner, tmp_path / "mutant")
    assert failure is not None and f"[{runner}] verdict mismatch: {needle}" in failure, failure


_FORM: dict[str, Any] = {
    "nodes": {
        "@goal:a": {"type": "Goal", "topic": "A", "line": 1},
        "@goal:b": {"type": "Goal", "topic": "B", "line": 3},
    },
    "edges": [["@goal:b", "@goal:a", "supports"]],
    "refs": {"@goal:a": [[3, "@goal:b"]]},
    "check": ["E_ORPHAN_NODE"],
    "lint": ["W_MALFORMED_EDGE"],
}


def test_diff_of_an_unchanged_normal_form_is_empty() -> None:
    assert diff(_FORM, dict(_FORM)) == []
    assert diff({"fatal": "E_A"}, {"fatal": "E_A"}) == []


@pytest.mark.parametrize(
    ("changed", "needle"),
    [
        ({"nodes": {**_FORM["nodes"], "@goal:a": {"type": "Goal", "topic": "A", "line": 2}}}, "nodes[@goal:a].line"),
        ({"nodes": {"@goal:a": _FORM["nodes"]["@goal:a"]}}, "nodes[@goal:b]"),
        ({"nodes": {**_FORM["nodes"], "@goal:z": _FORM["nodes"]["@goal:a"]}}, "nodes[@goal:z]"),
        ({"edges": [["@goal:b", "@goal:a", "refutes"]]}, "edges"),
        ({"edges": []}, "edges"),
        ({"edges": [*_FORM["edges"], ["@goal:a", "@goal:b", "supports"]]}, "edges"),
        ({"refs": {"@goal:a": [[4, "@goal:b"]]}}, "refs[@goal:a]"),
        ({"refs": {"@goal:a": [[3, None]]}}, "refs[@goal:a]"),
        ({"refs": {"@goal:b": [[3, "@goal:b"]]}}, "refs[@goal:b]"),
        ({"check": ["E_CYCLE"]}, "check"),
        ({"check": []}, "check"),
        ({"check": ["E_ORPHAN_NODE", "E_CYCLE"]}, "check"),
        ({"lint": ["W_MISALIGNED_INDENT"]}, "lint"),
        ({"lint": []}, "lint"),
        ({"lint": ["W_MALFORMED_EDGE", "W_MISALIGNED_INDENT"]}, "lint"),
        ({"lint": None}, "lint"),
    ],
    ids=[
        "node-field",
        "missing-node",
        "extra-node",
        "edge-relation",
        "missing-edge",
        "extra-edge",
        "ref-line",
        "ref-source",
        "ref-target",
        "check-code",
        "check-missing",
        "check-extra",
        "lint-code",
        "lint-missing",
        "lint-extra",
        "key-absent",
    ],
)
def test_diff_canary_sees_each_compared_key(changed: dict[str, Any], needle: str) -> None:
    """diff() sees a one-value change in every key of the normal form, not only nodes[].line."""
    got = {k: v for k, v in {**_FORM, **changed}.items() if v is not None}
    lines = diff(_FORM, got)
    assert any(ln.strip().startswith(needle) for ln in lines), lines


def test_diff_canary_sees_a_changed_fatal_code() -> None:
    lines = diff({"fatal": "E_A"}, {"fatal": "E_B"})
    assert any(ln.strip().startswith("fatal") for ln in lines), lines


def test_ids_follow_the_nearest_rule_heading() -> None:
    inp = _md("**Goal (A):** x.\n")
    exp = '{"nodes": {"@goal:a": {"type": "Goal", "topic": "A", "line": 1}}}'
    text = (
        "### 4.4 **S9 [`supersession`]** Rule\n\n"
        + f"{inp}\n```json expected\n{exp}\n```\n\n"
        + "#### Sub heading\n\n"
        + f"{inp}\n```json expected\n{exp}\n```\n\n"
        + "#### F1 [`node-declaration`] examples\n\n"
        + f"{inp}\n```json expected\n{exp}\n```\n\n"
        + "### **EC2 [`nested-typed-citation`]** Rule\n\n"
        + f"{inp}\n```json expected\n{exp}\n```\n"
    )
    got = [(e.id, e.rule) for e in read_examples(text)]
    assert got == [
        ("supersession-1", "S9 supersession"),
        ("supersession-2", "S9 supersession"),
        ("node-declaration-1", "F1 node-declaration"),
        ("nested-typed-citation-1", "EC2 nested-typed-citation"),
    ]


_NODE = '{"nodes": {"@goal:a": {"type": "Goal", "topic": "A", "line": 1}}}'
_IN = _md("**Goal (A):** x.\n")


@pytest.mark.parametrize(
    ("label", "inputs", "expected", "config", "needle"),
    [
        ("no input", "", _NODE, None, "no input"),
        ("bad JSON", _IN, '{"nodes": ', None, "invalid JSON"),
        ("unknown key", _IN, '{"nodes": {}, "bogus": 1}', None, "unknown top-level"),
        (
            "unknown node field",
            _IN,
            '{"nodes": {"@goal:a": {"type": "Goal", "topic": "A", "line": 1, "x": 1}}}',
            None,
            "unknown field",
        ),
        (
            "missing node field",
            _IN,
            '{"nodes": {"@goal:a": {"type": "Goal", "line": 1}}}',
            None,
            "missing required field 'topic'",
        ),
        ("fatal with others", _IN, '{"fatal": "E_X", "nodes": {}}', None, "cannot be combined"),
        ("not an object", _IN, "[]", None, "not a JSON object"),
        ("no nodes", _IN, '{"edges": []}', None, "missing required key 'nodes'"),
        ("null edge target", _IN, '{"nodes": {}, "edges": [["@a", null, "r"]]}', None, "'edges' must be"),
        ("null edge relation", _IN, '{"nodes": {}, "edges": [[null, "@a", null]]}', None, "'edges' must be"),
        (
            "mixed file= and plain",
            _md("x\n", "markdown file=a.md") + "\n" + _md("y\n"),
            _NODE,
            None,
            "mix",
        ),
        ("two plain inputs", _md("x\n") + "\n" + _md("y\n"), _NODE, None, "need file="),
        ("absolute path", _md("x\n", "markdown file=/etc/a.md"), _NODE, None, "unsafe"),
        ("parent path", _md("x\n", "markdown file=../a.md"), _NODE, None, "unsafe"),
        ("nested parent path", _md("x\n", "markdown file=a/../../b.md"), _NODE, None, "unsafe"),
        ("unknown attribute", _md("x\n", "markdown foo=a.md"), _NODE, None, "attributes"),
        ("duplicate file", _md("x\n", "markdown file=a.md") + "\n" + _md("y\n", "markdown file=a.md"), _NODE, None, "duplicate"),
        ("config not JSON", _IN, _NODE, "{", "invalid JSON in config"),
        ("config not object", _IN, _NODE, "[]", "not a JSON object"),
    ],
)
def test_malformed_groups_fail_with_their_file_and_line(
    label: str, inputs: str, expected: str, config: str | None, needle: str
) -> None:
    text = _group(inputs, expected, config)
    with pytest.raises(SpecFormatError) as exc:
        read_examples(text)
    assert needle in exc.value.message, (label, exc.value.message)
    assert exc.value.line >= 5, label  # a line of the group, below the heading
    assert exc.value.source == SPEC_PATH and str(exc.value).startswith(f"{SPEC_PATH}:{exc.value.line}:")


def test_group_outside_a_rule_heading_is_malformed() -> None:
    text = f"# Title\n\n{_IN}\n```json expected\n{_NODE}\n```\n"
    with pytest.raises(SpecFormatError, match="not under a rule heading"):
        read_examples(text)


def test_config_with_no_expected_is_malformed() -> None:
    text = f"### **S9 [`supersession`]** R\n\n{_IN}\n```json config\n{{}}\n```\n\nProse.\n"
    with pytest.raises(SpecFormatError, match="no expected fence"):
        read_examples(text)


def test_spec_with_no_groups_reads_as_empty() -> None:
    assert read_examples("# Spec\n\n```markdown\n**Goal (A):** x.\n```\n") == []
    assert read_examples("") == []


# ---------------------------------------------------------------------------
# The conformance file (tests/conformance/spec_examples.json)
# ---------------------------------------------------------------------------


def test_conformance_file_is_current() -> None:
    """Stale file: run python3 scripts/build_conformance.py (as build_amalgam.py)."""
    assert build_conformance.main(["--verify"]) == 0


def test_conformance_file_content() -> None:
    text = _group(_md(_DECISION), _DECISION_EXPECTED)
    payload = json.loads(build_conformance.build(text, {}))
    assert payload["format_version"] == 3
    assert payload["optional_keys"] == ["lint"]
    packaged = json.loads(build_conformance.PACKAGED_CONFIG.read_text(encoding="utf-8"))
    assert payload["packaged_config"] == packaged  # T-16: the config of `"config": null`
    (entry,) = payload["examples"]
    assert entry["id"] == "supersession-1"
    assert entry["rule"] == "S9 supersession"
    assert entry["source"] == SPEC_PATH and entry["line"] == 5 and "spec_line" not in entry
    assert entry["files"] == {"example.md": _DECISION}
    assert entry["config"] is None
    assert entry["expected"]["nodes"]["@decision:engine"] == {
        "type": "Decision",
        "topic": "Engine",
        "qualifier": None,
        "aliases": [],
        "parent": None,
        "metadata": {},
        "line": 1,
    }
    assert entry["expected"]["refs"] == {} and entry["expected"]["lint"] == []
    assert build_conformance.build(text, {}) == build_conformance.build(text, {})  # deterministic
    assert build_conformance.build(text, {}).endswith("}\n")


@pytest.mark.parametrize(
    "block",
    [
        "- item\n\n  ```markdown\n  **Goal (A):** x.\n  ```\n\n  ```json expected\n  {}\n  ```\n",
        "> ```markdown\n> **Goal (A):** x.\n> ```\n>\n> ```json expected\n> {}\n> ```\n",
        "- item\n  ~~~json config\n  {}\n  ~~~\n",
        "- ```json expected\n  {}\n  ```\n",
        "* ```json config\n  {}\n  ```\n",
        "1. ```json expected\n   {}\n   ```\n",
        "> - ```json expected\n>   {}\n>   ```\n",
        "  + ```json expected\n    {}\n    ```\n",
    ],
    ids=["list", "blockquote", "tilde-config", "dash-marker", "star-marker", "ordered-marker", "quote-marker", "indented-plus"],
)
def test_nested_expected_or_config_fence_is_rejected(block: str) -> None:
    text = "### 4.4 **S9 [`supersession`]** Rule\n\n" + block
    with pytest.raises(SpecFormatError, match="outside a column-0") as exc:
        read_examples(text)
    assert exc.value.line >= 3


def test_expected_fence_inside_another_fence_is_not_flagged() -> None:
    text = "### **S9 [`supersession`]** R\n\n````markdown\n```json expected\n{}\n```\n````\n"
    assert read_examples(text) == []


def test_amalgam_subprocess_smoke(tmp_path: Path) -> None:
    """Verify standalone/prosedag_cli.py executes cleanly as a standalone subprocess
    (no PYTHONPATH, __main__ entry point) across single-doc, workspace, and fatal cases.
    All 605 conformance cases run against the amalgam in-process via _amalgam_main()."""
    by_id = {ex.id: ex for ex in _examples()}
    single_doc = next(ex for ex in by_id.values() if not ex.workspace and "fatal" not in ex.expected)
    workspace = next(ex for ex in by_id.values() if ex.workspace and "fatal" not in ex.expected)
    fatal = next(ex for ex in by_id.values() if "fatal" in ex.expected)
    saved = RUNNERS["amalgam"]
    RUNNERS["amalgam"] = _run_amalgam_subprocess
    try:
        for ex in (single_doc, workspace, fatal):
            base = tmp_path / ex.id
            base.mkdir()
            assert check_example(ex, "amalgam", base) is None
    finally:
        RUNNERS["amalgam"] = saved


def test_edges_with_and_without_a_source_sort_together() -> None:
    edges: list[list[Any]] = [["@b", "@c", "r"], [None, "@a", "r"], ["@a", "@b", "r"]]
    assert sorted(edges, key=edge_key) == [[None, "@a", "r"], ["@a", "@b", "r"], ["@b", "@c", "r"]]


# ---------------------------------------------------------------------------
# Example files (format.md section 1a)
# ---------------------------------------------------------------------------

_SPEC_TEXT = (
    "# Spec\n\n"
    "| **F1 [`node-declaration`]** | row |\n\n"
    "### 4.4 **S9 [`supersession`]** Rule\n\n"
    + _IN
    + f"\n```json expected\n{_NODE}\n```\n\n"
    "### **EC2 [`nested-typed-citation`]** Rule\n\nProse.\n"
)


def _file(slug: str = "supersession", body: str | None = None, heading: str | None = None) -> str:
    heading = heading or f"# S9 [`{slug}`] - The Rule"
    body = _IN + f"\n```json expected\n{_NODE}\n```\n" if body is None else body
    return f"{heading}\n\nSee the spec.\n\nWhat the next example tests.\n\n{body}"


def test_ids_number_the_spec_first_then_the_file() -> None:
    files = {"supersession.md": _file() + "\n" + _IN + f"\n```json expected\n{_NODE}\n```\n"}
    examples = read_all(_SPEC_TEXT, files)
    assert [(e.id, e.source) for e in examples] == [
        ("supersession-1", SPEC_PATH),
        ("supersession-2", f"{FOLDER}/supersession.md"),
        ("supersession-3", f"{FOLDER}/supersession.md"),
    ]
    assert examples[1].line == 7 and examples[2].line == 15  # first fence of each group
    assert examples[0].line == 7


def test_a_file_for_a_slug_with_no_spec_example_numbers_from_one() -> None:
    files = {"nested-typed-citation.md": _file("nested-typed-citation")}
    (spec_ex, file_ex) = read_all(_SPEC_TEXT, files)
    assert (spec_ex.id, file_ex.id) == ("supersession-1", "nested-typed-citation-1")


def test_a_file_for_an_f_row_slug_is_accepted() -> None:
    files = {"node-declaration.md": _file("node-declaration")}
    assert [e.id for e in read_all(_SPEC_TEXT, files)] == ["supersession-1", "node-declaration-1"]


def test_read_all_with_no_folder_or_only_a_readme() -> None:
    assert [e.id for e in read_all(_SPEC_TEXT, {})] == ["supersession-1"]
    assert [e.id for e in read_all(_SPEC_TEXT, {README: "# Examples\n\nNo groups here.\n"})] == [
        "supersession-1"
    ]
    assert read_folder(Path("/nonexistent/folder")) == {}


def test_folder_files_are_read_in_name_order() -> None:
    files = {
        "supersession.md": _file(),
        "nested-typed-citation.md": _file("nested-typed-citation"),
    }
    sources = [e.source for e in read_all(_SPEC_TEXT, files)]
    assert sources == [
        SPEC_PATH,
        f"{FOLDER}/nested-typed-citation.md",
        f"{FOLDER}/supersession.md",
    ]


def _fails(files: dict[str, str], needle: str) -> SpecFormatError:
    with pytest.raises(SpecFormatError) as exc:
        read_all(_SPEC_TEXT, files)
    assert needle in exc.value.message, exc.value.message
    return exc.value


def test_group_under_another_rules_heading_is_malformed() -> None:
    err = _fails({"supersession.md": _file(heading="# EC2 [`nested-typed-citation`] - Rule")}, "not of 'supersession'")
    assert err.source == f"{FOLDER}/supersession.md" and err.line == 7
    assert str(err).startswith(f"{FOLDER}/supersession.md:7:")


def test_group_under_a_second_heading_of_another_rule_is_malformed() -> None:
    body = (
        _IN + f"\n```json expected\n{_NODE}\n```\n\n"
        "# EC2 [`nested-typed-citation`] - Rule\n\n"
        + _IN + f"\n```json expected\n{_NODE}\n```\n"
    )
    err = _fails({"supersession.md": _file(body=body)}, "not of 'supersession'")
    assert err.line == 17


def test_group_under_no_rule_heading_is_malformed() -> None:
    text = f"# Just a title\n\n{_IN}\n```json expected\n{_NODE}\n```\n"
    err = _fails({"supersession.md": text}, "not under a rule heading")
    assert err.source == f"{FOLDER}/supersession.md" and err.line == 3


def test_heading_slug_that_is_no_rule_slug_is_malformed() -> None:
    err = _fails({"made-up.md": _file(heading="# S9 [" + "`made-up`] - Rule", body="")}, "no rule slug")
    assert err.source == f"{FOLDER}/made-up.md" and err.line == 1


def test_group_in_the_readme_is_malformed() -> None:
    text = f"# Examples\n\n{_IN}\n```json expected\n{_NODE}\n```\n"
    err = _fails({README: text}, "holds no example group")
    assert err.source == f"{FOLDER}/{README}" and err.line == 3


def test_malformed_group_in_a_file_names_the_file() -> None:
    err = _fails({"supersession.md": _file(body=_IN + '\n```json expected\n{"nodes": \n```\n')}, "invalid JSON")
    assert err.source == f"{FOLDER}/supersession.md"


def test_malformed_spec_group_names_the_spec() -> None:
    bad = _SPEC_TEXT.replace(_NODE, '{"nodes": ')
    with pytest.raises(SpecFormatError) as exc:
        read_all(bad, {})
    assert exc.value.source == SPEC_PATH


def test_rule_slugs_are_in_order_of_first_appearance() -> None:
    assert rule_slugs(_SPEC_TEXT) == ["node-declaration", "supersession", "nested-typed-citation"]
    text = "S9 [" + "`b`] then EC1 [" + "`a`] then S9 [" + "`b`] and FR3 [" + "`c`]"
    assert rule_slugs(text) == ["b", "a", "c"]


@pytest.mark.parametrize(
    ("readme", "ok"),
    [
        ("[a](node-declaration.md)\n[b](supersession.md)\n", True),
        ("[b](supersession.md)\n[a](node-declaration.md)\n", False),  # wrong order
        ("[a](node-declaration.md)\n", False),  # missing
        ("[a](node-declaration.md)\n[b](supersession.md)\n[b](supersession.md)\n", False),  # twice
    ],
)
def test_readme_link_rule(readme: str, ok: bool) -> None:
    expected = ["node-declaration", "supersession"]
    assert (_readme_links(readme) == expected) is ok


_COUNTS = {"node-declaration": 1, "supersession": 3, "nested-typed-citation": 0}


@pytest.mark.parametrize(
    ("readme", "errors"),
    [
        (
            "- [a](node-declaration.md) (1 more example)\n"
            "- [b](supersession.md) (3 more examples)\n"
            "- [c](nested-typed-citation.md) (0 more examples)\n",
            [],
        ),
        (
            "- [b](supersession.md) (2 more examples)\n",
            ["README.md: supersession.md says (2 more examples), the file has 3; write (3 more examples)"],
        ),
        (
            "- [b](supersession.md)\n",
            ["README.md: supersession.md has no count; add (3 more examples) after the link"],
        ),
        (
            "- [a](node-declaration.md) (1 more examples)\n",
            [
                "README.md: node-declaration.md says (1 more examples), the file has 1; "
                "write (1 more example)"
            ],
        ),
        (
            "- [b](supersession.md) (3 more example)\n",
            ["README.md: supersession.md says (3 more example), the file has 3; write (3 more examples)"],
        ),
        (
            "- [c](nested-typed-citation.md) (0 more example)\n",
            [
                "README.md: nested-typed-citation.md says (0 more example), the file has 0; "
                "write (0 more examples)"
            ],
        ),
        (
            "- [d](alias-resolution.md) (2 more examples)\n",
            ["README.md: alias-resolution.md is listed, but there is no such file"],
        ),
        (
            "- [Argument (`storage.md`)](node-declaration.md) (1 more example)\n",
            [],  # a file name in the link text is no entry
        ),
    ],
    ids=["ok", "stale", "missing", "singular-as-plural", "plural-as-singular", "zero", "no-file", "link-text"],
)
def test_readme_count_rule(readme: str, errors: list[str]) -> None:
    assert readme_count_errors(readme, _COUNTS) == errors


def test_folder_example_counts_count_each_file_and_skip_the_readme() -> None:
    group = _IN + f"\n```json expected\n{_NODE}\n```\n"
    files = {
        "supersession.md": _file() + "\n" + group,
        "nested-typed-citation.md": _file("nested-typed-citation", body=""),
        README: "# Examples\n\n- [b](supersession.md) (2 more examples)\n",
    }
    assert folder_example_counts(_SPEC_TEXT, files) == {"supersession": 2, "nested-typed-citation": 0}


def test_the_folder_may_be_absent_or_hold_only_a_readme(tmp_path: Path) -> None:
    assert read_folder(tmp_path / "docs" / "conformance") == {}
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "specification.md").write_text(_SPEC_TEXT, encoding="utf-8")
    assert [e.id for e in read_repo(tmp_path)] == ["supersession-1"]
    folder = tmp_path / "docs" / "conformance"
    folder.mkdir()
    (folder / "README.md").write_text("# Examples\n", encoding="utf-8")
    assert [e.id for e in read_repo(tmp_path)] == ["supersession-1"]
    (folder / "supersession.md").write_text(_file(), encoding="utf-8")
    assert [e.id for e in read_repo(tmp_path)] == ["supersession-1", "supersession-2"]


def test_conformance_file_entries_carry_source_and_line() -> None:
    files = {"supersession.md": _file()}
    payload = json.loads(build_conformance.build(_SPEC_TEXT, files))
    got = [(e["id"], e["source"], e["line"]) for e in payload["examples"]]
    assert got == [
        ("supersession-1", SPEC_PATH, 7),
        ("supersession-2", f"{FOLDER}/supersession.md", 7),
    ]


def test_rule_definitions_use_headings_and_table_rows_not_mentions() -> None:
    text = (
        "Prose first cites EC2 [" + "`nested-typed-citation`] early.\n\n"
        "| **F1 [" + "`node-declaration`]** | row |\n\n"
        "#### F1 [" + "`node-declaration`] example\n\n"
        "### 4.4 **S9 [" + "`supersession`]** Rule\n\n"
        "### **EC2 [" + "`nested-typed-citation`]** Rule\n"
    )
    assert rule_definitions(text) == ["node-declaration", "supersession", "nested-typed-citation"]
    assert rule_slugs(text)[0] == "nested-typed-citation"  # first mention differs


def test_the_real_spec_defines_rules_in_label_order() -> None:
    order = rule_definitions(_SPEC.read_text(encoding="utf-8"))
    assert order[:3] == ["node-declaration", "qualified-declaration", "containment-edge"]
    assert order.index("canonical-id") < order.index("false-positive-parse") < order.index("root-level-citation")
    assert order[-2:] == ["single-document-example", "workspace-example"]


def test_unclosed_fence_is_malformed_in_the_spec_and_in_a_file() -> None:
    open_fence = "```markdown\n**Goal (A):** x.\n"
    with pytest.raises(SpecFormatError, match="never closed") as exc:
        read_all(_SPEC_TEXT + "\n" + open_fence, {})
    assert exc.value.source == SPEC_PATH and exc.value.line == _SPEC_TEXT.count("\n") + 2
    err = _fails({"supersession.md": _file(body=open_fence)}, "never closed")
    assert err.source == f"{FOLDER}/supersession.md" and err.line == 7


@pytest.mark.parametrize("text", ["", "\n", "Just prose.\n", "```markdown\nx\n```\n"])
def test_folder_file_with_no_rule_heading_is_malformed(text: str) -> None:
    err = _fails({"supersession.md": text}, "no rule heading")
    assert err.source == f"{FOLDER}/supersession.md" and err.line == 1


def test_readme_needs_no_rule_heading() -> None:
    assert [e.id for e in read_all(_SPEC_TEXT, {README: ""})] == ["supersession-1"]


# ---------------------------------------------------------------------------
# Gates: every rule has a spec example; every emitted code is named by an example
# ---------------------------------------------------------------------------


def test_every_rule_has_an_example_in_the_spec() -> None:
    spec = _SPEC.read_text(encoding="utf-8")
    assert len(rule_definitions(spec)) >= 37, "the spec's rule definitions no longer read: the gate would pass vacuously"
    missing = slugs_without_spec_example(spec)
    assert not missing, (
        f"rule(s) {missing} have no example group in {SPEC_PATH}: add one under the rule's "
        "heading (an F-row rule under its `#### F<n> [slug] examples` heading). "
        f"Examples in {FOLDER}/ do not count."
    )


def test_gate_reports_only_the_rule_with_no_spec_example() -> None:
    ex = _IN + f"\n```json expected\n{_NODE}\n```\n"
    text = (
        "# Spec\n\n"
        "| **F1 [`node-declaration`]** | row |\n\n"
        "#### F1 [`node-declaration`] examples\n\n" + ex + "\n"
        "### 4.4 **S9 [`supersession`]** Rule\n\n" + ex + "\n"
        "### **EC2 [`nested-typed-citation`]** Rule\n\nProse.\n"
    )
    assert slugs_without_spec_example(text) == ["nested-typed-citation"]


# Codes the spec table lists that no example names yet, each with its reason.
_UNNAMED_CODES = {
    "E_UNRESOLVED_TARGET": "reserved (FR4); never emitted",
    "E_UNKNOWN_QUALIFIER": "emitted only under `check --strict-qualifiers`, a CLI flag the format does not carry (T-17)",
    "E_UNKNOWN_METADATA_KEY": "emitted only under `check --strict-metadata`, a CLI flag the format does not carry",
    "E_INVALID_METADATA_VALUE": "emitted only under `check --strict-metadata`, a CLI flag the format does not carry",
}


def test_every_emitted_code_is_named_by_an_example() -> None:
    table = diagnostic_codes(_SPEC.read_text(encoding="utf-8"))
    assert len(table) >= 21, "the section 7.1 code table no longer reads: the gate would pass vacuously"
    named = codes_named(_examples())
    stale = sorted(set(_UNNAMED_CODES) - set(table))
    assert not stale, f"exemption(s) {stale} name no code of the spec section 7.1 table: remove them"
    landed = sorted(c for c in _UNNAMED_CODES if c in named)
    assert not landed, (
        f"code(s) {landed} are exempt but now named by an example: remove them from _UNNAMED_CODES"
    )
    missing = [c for c in table if c not in named and c not in _UNNAMED_CODES]
    assert not missing, (
        f"code(s) {missing} are named by no example: add an example under the rule that enforces "
        f"each (the table's third column) in {SPEC_PATH} or {FOLDER}/<slug>.md, with the code in "
        "`check`, `lint` or `fatal`"
    )


def test_diagnostic_code_table_parser() -> None:
    text = (
        "### 7 Before\n\n| `E_NOT_IN_SECTION` | emitted | X |\n\n"
        "### 7.1 Diagnostic Codes\n\n"
        "| Code | Status | Enforced by |\n| :--- | :--- | :--- |\n"
        "| `E_UNRESOLVED_TARGET` | reserved (FR4) | FR4 [`invisible-breakage`] |\n"
        "| `E_CYCLE` | emitted | diagnostic reporting |\n"
        "| `W_UNKNOWN_RELATION` | emitted | S11 [`config-contract`]: a `relation` not in `relations` (lint, advisory) |\n"
        "| `H_UNTYPED_ARROW` | emitted | S6 [`citation-grammar`], *Hint* (lint hint) |\n\n"
        "---\n\n## 8. Next\n\n| `E_AFTER` | emitted | Y |\n"
    )
    assert diagnostic_codes(text) == {
        "E_UNRESOLVED_TARGET": "reserved (FR4)",
        "E_CYCLE": "emitted",
        "W_UNKNOWN_RELATION": "emitted",
        "H_UNTYPED_ARROW": "emitted",
    }
    assert diagnostic_codes("no section\n") == {}


def test_diagnostic_code_table_of_the_spec_holds_the_hint() -> None:
    """Regression (RK-5, RK-23 M24): the table's H_ row is read, so a hint is a code
    that some example must name, as a warning is."""
    assert diagnostic_codes(_SPEC.read_text(encoding="utf-8")).get("H_UNTYPED_ARROW") == "emitted"


def test_codes_named_reads_check_lint_and_fatal() -> None:
    text = _SPEC_TEXT + (
        "\n```markdown\nx\n```\n\n"
        '```json expected\n{"nodes": {}, "check": ["E_CYCLE"], "lint": ["W_MISSING_COLON"]}\n```\n\n'
        '```markdown\ny\n```\n\n```json expected\n{"fatal": "E_FILE_NOT_FOUND"}\n```\n'
    )
    # appended groups sit under the last heading (EC2), which is fine for reading
    assert codes_named(read_examples(text)) == {"E_CYCLE", "W_MISSING_COLON", "E_FILE_NOT_FOUND"}
