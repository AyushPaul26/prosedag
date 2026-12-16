"""Integration test suite — full pipeline validation across all reference samples.

Verifies that the canonical demo documents, multi-file workspaces, and domain
samples (RCA, CPM, GSN, Recipe) parse cleanly, maintain strict acyclicity,
and correctly execute graph queries (ancestors, descendants, longest_path).
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from harness import compile_docs
from test_linter import check_emphasis_message, emphasis_header_doc
from test_parser_contract import INLINE_PROSE_CASES, inline_prose_doc

from prosedag.cli.query import main
from prosedag.engine import build
from prosedag.ir import (
    DuplicateNodeError,
    GraphIR,
    NodeAttr,
    bind_targets,
    build_resolver,
    merge,
    resolve_target,
    target_resolver,
    validate_workspace,
)
from prosedag.parsers.markdown_parser import parse

# Sample paths
SAMPLES_DIR = Path(__file__).parent.parent / "samples"
DEMO = SAMPLES_DIR / "argument.md"
ADR = SAMPLES_DIR / "adr.md"
POLICY_MEMO = SAMPLES_DIR / "policy_memo.md"
INVALID_GRAPH = SAMPLES_DIR / "invalid_graph.md"
RECIPE = SAMPLES_DIR / "recipe.md"
RECIPE_CONFIG = SAMPLES_DIR / "recipe_config.json"
WORKSPACE_DIR = SAMPLES_DIR / "workspace"
DB_MIGRATION = SAMPLES_DIR / "db_migration.md"
POSTMORTEM = SAMPLES_DIR / "postmortem.md"
SAFETY_CASE = SAMPLES_DIR / "safety_case.md"
SAFETY_CONFIG = SAMPLES_DIR / "safety_case_config.json"


# ===========================================================================
# 1. Canonical Demo Document (samples/argument.md)
# ===========================================================================


def test_demo_parses_without_crash() -> None:
    assert DEMO.exists(), f"argument.md not found at {DEMO}"
    c = compile_docs(DEMO)
    c.assert_valid()
    assert set(c.dag.nodes) == c.ir.nodes  # no phantom alias nodes (H12b)


def test_demo_is_acyclic() -> None:
    cycle = compile_docs(DEMO).dag.find_cycle()
    assert cycle is None, f"Unexpected cycle in argument.md: {cycle}"


def test_demo_node_count() -> None:
    ir = parse(str(DEMO))
    assert len(ir.nodes) == 15, (
        f"argument.md content node count changed: expected 15, got {len(ir.nodes)}"
    )


def test_demo_no_orphans() -> None:
    orphans = compile_docs(DEMO).dag.orphans()
    assert orphans == [], f"Unexpected orphans in argument.md: {orphans}"


def test_demo_has_longest_path() -> None:
    path = compile_docs(DEMO).dag.longest_path()
    assert len(path) >= 3, f"Longest path suspiciously short: {path}"


# ===========================================================================
# 2. CLI Contract & Schema Tests
# ===========================================================================


def test_check_json_output() -> None:
    sys.argv = ["prosedag", str(DEMO), "check", "--json"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main()
    result = json.loads(buf.getvalue())
    assert result["files"] == 1
    assert result["nodes"] == 15
    assert result["cycles"] is None
    assert result["orphans"] == []
    assert result["dangling_edges"] == []


def test_schema_full() -> None:
    sys.argv = ["prosedag", "--schema"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        with pytest.raises(SystemExit) as exc:
            main()
    assert exc.value.code == 0
    data = json.loads(buf.getvalue())
    names = [c["name"] for c in data["commands"]]
    assert "check" in names
    assert "ancestors" in names
    assert "export" in names


def test_schema_single_command() -> None:
    sys.argv = ["prosedag", "--schema", "check"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        with pytest.raises(SystemExit) as exc:
            main()
    assert exc.value.code == 0
    data = json.loads(buf.getvalue())
    assert data["name"] == "check"
    assert "--json" in data["flags"]


# ===========================================================================
# 3. Single-File Amalgam Verification
# ===========================================================================


def test_amalgam_not_stale() -> None:
    """standalone/prosedag_cli.py must be regenerated after any package change."""
    build_script = Path(__file__).parent.parent / "scripts" / "build_amalgam.py"
    if not build_script.exists():
        pytest.skip("build_amalgam.py script not found")
    result = subprocess.run(
        [sys.executable, str(build_script), "--verify"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"standalone/prosedag_cli.py is stale — run: python3 scripts/build_amalgam.py\n"
        f"{result.stderr.strip()}"
    )


ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("bad_config", ['{"edges": 5}', "{not json"])
def test_amalgam_build_rejects_invalid_packaged_config(
    bad_config: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (H7): a config the package would reject must fail the build."""
    spec = importlib.util.spec_from_file_location(
        "build_amalgam", ROOT / "scripts" / "build_amalgam.py"
    )
    assert spec is not None and spec.loader is not None
    build_amalgam = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_amalgam)
    config = tmp_path / "graph_config.json"
    config.write_text(bad_config, encoding="utf-8")
    monkeypatch.setattr(build_amalgam, "PACKAGED_CONFIG", config)
    with pytest.raises(SystemExit) as exc:
        build_amalgam._embedded_config_literal()
    assert "is not a valid config" in str(exc.value.code)


def _load_build_amalgam() -> object:
    spec = importlib.util.spec_from_file_location(
        "build_amalgam", ROOT / "scripts" / "build_amalgam.py"
    )
    assert spec is not None and spec.loader is not None
    build_amalgam = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_amalgam)
    return build_amalgam


def _mutate_nested(value: Any) -> None:
    """Append to every list and add a key to every dict, at any depth."""
    items = list(value.values()) if isinstance(value, dict) else list(value)
    for item in items:
        if isinstance(item, (dict, list)):
            _mutate_nested(item)
    if isinstance(value, dict):
        value["ZZZ"] = ["ZZZ"]
    else:
        value.append("ZZZ")


@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_load_config_results_share_no_mutable_state(
    runner: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2-40: a load_config() result shares no list or dict with the defaults,
    the caller's dict or another result."""
    if runner == "package":
        from prosedag.parsers import markdown_parser as module
    else:
        spec = importlib.util.spec_from_file_location(
            "prosedag_amalgam", ROOT / "standalone" / "prosedag_cli.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, "prosedag_amalgam", module)  # for @dataclass
        spec.loader.exec_module(module)
    user = {"types": ["Claim"], "qualifiers": {"Claim": ["X"]}}
    for src in (None, {}, user):
        snap = json.dumps(module.load_config(src))
        _mutate_nested(module.load_config(src))
        assert json.dumps(module.load_config(src)) == snap, src
    assert user == {"types": ["Claim"], "qualifiers": {"Claim": ["X"]}}
    if runner == "package":
        # No packaged config: the last resort, _BUNDLED_DEFAULTS.
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(module, "__file__", str(tmp_path / "markdown_parser.py"))
        snap = json.dumps(module._BUNDLED_DEFAULTS)
        _mutate_nested(module.load_config())
        assert json.dumps(module._BUNDLED_DEFAULTS) == snap


def test_amalgam_build_fails_on_missing_parser_dispatch_anchor() -> None:
    """Medium / low: a reformatted parser-dispatch block fails the build."""
    build_amalgam: Any = _load_build_amalgam()
    with pytest.raises(SystemExit) as exc:
        build_amalgam._transform_cli("parser_mod = importlib.import_module(args.parser)\n")
    assert "parser-dispatch" in str(exc.value.code)


def test_amalgam_build_fails_on_missing_engine_build_anchor() -> None:
    """P2-36: a reformatted 'dag = engine.build(ir)' line fails the build."""
    build_amalgam: Any = _load_build_amalgam()
    src = (ROOT / "prosedag" / "cli" / "query.py").read_text(encoding="utf-8")
    assert "dag = build(ir)" in build_amalgam._transform_cli(src)
    with pytest.raises(SystemExit) as exc:
        build_amalgam._transform_cli(
            src.replace("dag = engine.build(ir)", "dag = engine.build( ir)")
        )
    assert "engine-build" in str(exc.value.code)


def test_amalgam_build_fails_when_output_does_not_compile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """H9 MINOR: the build compile()s its output before writing it."""
    build_amalgam: Any = _load_build_amalgam()
    monkeypatch.setattr(build_amalgam, "HEADER", build_amalgam.HEADER + "def broken(:\n")
    with pytest.raises(SystemExit) as exc:
        build_amalgam.build()
    assert "does not compile" in str(exc.value.code)


# (first module, third module) sources; the middle module defines nothing shared.
# The failing cases define 'shared_name' at module level in both.
_DUP_FAILING = {
    "def": ("def shared_name():\n    pass\n", "def shared_name():\n    pass\n"),
    "class": ("class shared_name:\n    pass\n", "class shared_name:\n    pass\n"),
    "async-def": (
        "async def shared_name():\n    pass\n",
        "async def shared_name():\n    pass\n",
    ),
    "assign": ("shared_name = 1\n", "shared_name = 2\n"),
    "annotated-assign": ("shared_name: int = 1\n", "shared_name: int = 2\n"),
    "chained-assign": ("other_a = shared_name = 1\n", "shared_name = 2\n"),
    "tuple-target": ("shared_name = 0\n", "other_a, shared_name = 1, 2\n"),
    "list-target": ("[other_a, shared_name] = 1, 2\n", "shared_name = 0\n"),
    "nested-starred-target": (
        "other_a, (other_b, *shared_name) = 1, (2, 3)\n",
        "shared_name = 0\n",
    ),
    "def-in-if": ("if True:\n    def shared_name():\n        pass\n", "def shared_name():\n    pass\n"),
    "assign-in-elif": (
        "if False:\n    pass\nelif True:\n    shared_name = 1\n",
        "shared_name = 2\n",
    ),
    "assign-in-else": ("if False:\n    pass\nelse:\n    shared_name = 1\n", "shared_name = 2\n"),
    "assign-in-try": (
        "try:\n    shared_name = 1\nexcept ImportError:\n    pass\n",
        "shared_name = 2\n",
    ),
    "assign-in-except": (
        "try:\n    pass\nexcept ImportError:\n    shared_name = 1\n",
        "shared_name = 2\n",
    ),
    "assign-in-try-else": (
        "try:\n    pass\nexcept ImportError:\n    pass\nelse:\n    shared_name = 1\n",
        "shared_name = 2\n",
    ),
    "assign-in-finally": (
        "try:\n    pass\nfinally:\n    shared_name = 1\n",
        "shared_name = 2\n",
    ),
    "if-in-try": (
        "try:\n    if True:\n        shared_name = 1\nexcept ImportError:\n    pass\n",
        "shared_name = 2\n",
    ),
    "def-vs-assign": ("def shared_name():\n    pass\n", "shared_name = 1\n"),
}
_DUP_BUILDING = {
    "repeated-import": (
        "import os\nfrom pathlib import Path\n",
        "import os\nfrom pathlib import Path\n",
    ),
    "twice-in-one-module": (
        "shared_name = 1\nshared_name = 2\n\n\ndef shared_name():\n    pass\n\n\n"
        "def shared_name():\n    pass\n",
        "other_a = 1\n",
    ),
    "function-and-class-body": (
        "def other_f():\n    shared_name = 1\n    return shared_name\n",
        "class OtherC:\n    shared_name = 2\n",
    ),
}


@pytest.mark.parametrize("case", [*_DUP_FAILING, *_DUP_BUILDING])
def test_amalgam_build_fails_on_duplicate_module_level_name(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P4-31a (amalgam-dup-guard): two flattened modules defining the same
    module-level name fail the build with an ERROR line naming both."""
    build_amalgam: Any = _load_build_amalgam()
    first_src, third_src = (_DUP_FAILING | _DUP_BUILDING)[case]
    (tmp_path / "sub").mkdir()
    paths = [tmp_path / "first.py", tmp_path / "middle.py", tmp_path / "sub" / "third.py"]
    for path, src in zip(paths, (first_src, "middle_only = 1\n", third_src), strict=True):
        path.write_text(src, encoding="utf-8")
    monkeypatch.setattr(build_amalgam, "ROOT", tmp_path)
    monkeypatch.setattr(
        build_amalgam, "SECTIONS", [(f"{n}. Module", p) for n, p in enumerate(paths, 1)]
    )
    if case in _DUP_BUILDING:
        assert isinstance(build_amalgam.build(), str)
        return
    with pytest.raises(SystemExit) as exc:
        build_amalgam.build()
    message = exc.value.code
    assert isinstance(message, str) and message.startswith("ERROR:")
    for part in ("shared_name", "first.py", "sub/third.py"):
        assert part in message


# (first module, third module, name) for an import in one against a definition
# in the other; the middle module binds nothing shared.
_IMPORT_FAILING = {
    "from-import-as-before-def": (
        "from os import sep as shared_name\n",
        "def shared_name():\n    pass\n",
        "shared_name",
    ),
    "def-before-import-as": (
        "def shared_name():\n    pass\n",
        "import json as shared_name\n",
        "shared_name",
    ),
    "from-import-vs-class": ("from os import sep\n", "class sep:\n    pass\n", "sep"),
    "dotted-import-first-segment": ("import xml.dom\n", "xml = 1\n", "xml"),
    "dotted-import-as": ("import os.path as shared_name\n", "def shared_name():\n    pass\n", "shared_name"),
    "import-in-try": (
        "try:\n    import json as shared_name\nexcept ImportError:\n    pass\n",
        "shared_name = 1\n",
        "shared_name",
    ),
    "import-in-except": (
        "def shared_name():\n    pass\n",
        "try:\n    pass\nexcept ImportError:\n    import json as shared_name\n",
        "shared_name",
    ),
    "import-in-if-else": (
        "if False:\n    pass\nelse:\n    from os import sep as shared_name\n",
        "shared_name: int = 1\n",
        "shared_name",
    ),
    "import-vs-tuple-target": (
        "other_a, shared_name = 1, 2\n",
        "import json as shared_name\n",
        "shared_name",
    ),
}
_IMPORT_BUILDING = {
    "two-imports-other-objects": (
        "from os import sep as shared_name\n",
        "from sys import path as shared_name\n",
    ),
    "import-and-def-in-one-module": (
        "import json as shared_name\n\n\ndef shared_name():\n    pass\n",
        "other_a = 1\n",
    ),
    "import-in-def-body": (
        "def other_f():\n    import json as shared_name\n    return shared_name\n",
        "def shared_name():\n    pass\n",
    ),
    "import-in-class-body": (
        "shared_name = 1\n",
        "class OtherC:\n    import json as shared_name\n",
    ),
    "stripped-prosedag-submodule-import": (
        "def shared_name():\n    pass\n",
        "from prosedag.engine import shared_name\n",
    ),
    "stripped-prosedag-import": (
        "from prosedag import shared_name\n",
        "shared_name = 1\n",
    ),
    "stripped-future-import": ("from __future__ import annotations\n", "annotations = 1\n"),
}


@pytest.mark.parametrize("case", [*_IMPORT_FAILING, *_IMPORT_BUILDING])
def test_amalgam_build_fails_on_import_against_definition(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P4-31f (amalgam-import-guard): a module-level import in one flattened module
    binding a name another defines fails the build with an ERROR line naming the
    name and both modules; two imports of one name still build."""
    build_amalgam: Any = _load_build_amalgam()
    if case in _IMPORT_FAILING:
        first_src, third_src, name = _IMPORT_FAILING[case]
    else:
        first_src, third_src = _IMPORT_BUILDING[case]
    (tmp_path / "sub").mkdir()
    paths = [tmp_path / "first.py", tmp_path / "middle.py", tmp_path / "sub" / "third.py"]
    for path, src in zip(paths, (first_src, "middle_only = 1\n", third_src), strict=True):
        path.write_text(src, encoding="utf-8")
    monkeypatch.setattr(build_amalgam, "ROOT", tmp_path)
    monkeypatch.setattr(
        build_amalgam, "SECTIONS", [(f"{n}. Module", p) for n, p in enumerate(paths, 1)]
    )
    if case in _IMPORT_BUILDING:
        assert isinstance(build_amalgam.build(), str)
        return
    with pytest.raises(SystemExit) as exc:
        build_amalgam.build()
    message = exc.value.code
    assert isinstance(message, str) and message.startswith("ERROR:")
    for part in (name, "first.py", "sub/third.py"):
        assert part in message


# No PYTHONHASHSEED pin: output must not depend on the seed (P8,
# test_output_is_seed_independent). Only the package run gets the repo on
# PYTHONPATH, so it imports from any cwd.
_AMALGAM_ENV = dict(os.environ)
_PACKAGE_ENV = {
    **_AMALGAM_ENV,
    "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT), os.environ.get("PYTHONPATH", "")) if p
    ),
}


def _run_amalgam(
    *args: str, cwd: Path | None = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # fixed argv: sys.executable + repo script
        [sys.executable, str(ROOT / "standalone" / "prosedag_cli.py"), *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**_AMALGAM_ENV, **(env or {})},
    )


def _run_package(
    *args: str, cwd: Path | None = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # fixed argv: sys.executable + repo package
        [sys.executable, "-m", "prosedag", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**_PACKAGE_ENV, **(env or {})},
    )


_TYPO_DOC = "# Doc\n\n**Rial (x):** typo.\n"
_CYCLE_3 = ROOT / "tests" / "graph" / "05_cycle_3_node.md"
_SEED_CASES = {
    "argument-chain": (DEMO, ["chain"]),
    "cycle-check-json": (_CYCLE_3, ["check", "--json"]),
    "cycle-cycles": (_CYCLE_3, ["cycles"]),
    "invalid-check-json": (INVALID_GRAPH, ["check", "--json"]),
    "adr-check": (ADR, ["check"]),
    "argument-edges": (DEMO, ["edges"]),
    "argument-refs": (DEMO, ["refs"]),
    "argument-refs-json": (DEMO, ["refs", "--json"]),
    "argument-export-json": (DEMO, ["export", "--format", "json"]),
    "argument-export-mermaid": (DEMO, ["export"]),
    "workspace-check-json": (WORKSPACE_DIR, ["check", "--json"]),
    "workspace-edges": (WORKSPACE_DIR, ["edges"]),
    "workspace-refs": (WORKSPACE_DIR, ["refs"]),
    "workspace-refs-json": (WORKSPACE_DIR, ["refs", "--json"]),
    "workspace-export-json": (WORKSPACE_DIR, ["export", "--format", "json"]),
    "typo-lint": (None, ["lint"]),
}


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("case", list(_SEED_CASES))
def test_output_is_seed_independent(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, case: str
) -> None:
    """P8, P2-34: every command, in both runners (standalone/prosedag_cli.py too), gives
    the same output under every PYTHONHASHSEED."""
    doc, args = _SEED_CASES[case]
    if doc is None:
        doc = tmp_path / "t.md"
        doc.write_text(_TYPO_DOC, encoding="utf-8")
    outputs = set()
    for seed in ("1", "2", "3", "4", "5", "6"):
        result = runner(str(doc), *args, env={"PYTHONHASHSEED": seed})
        assert "Traceback" not in result.stderr, result.stderr
        outputs.add((result.returncode, result.stdout, result.stderr))
    assert len(outputs) == 1, outputs


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    "target", [DEMO, DB_MIGRATION, POSTMORTEM, WORKSPACE_DIR], ids=lambda p: p.name
)
def test_library_longest_path_matches_cli_chain(
    runner: Callable[..., subprocess.CompletedProcess[str]], target: Path
) -> None:
    """Regression (P2-35): the library Graph.longest_path() and the CLI 'chain' agree."""
    files = sorted(target.rglob("*.md")) if target.is_dir() else [target]
    library = compile_docs(*files).dag.longest_path()
    proc = runner(str(target), "chain")
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == f"Longest path ({len(library)} nodes):"
    assert [ln.split()[1] for ln in lines[1:]] == library
    assert len(library) > 1


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_duplicate_node_id_is_seed_independent(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P2-33): merge() names the first colliding ID in sorted order."""
    for name in ("a", "b"):
        (tmp_path / f"{name}.md").write_text(
            "# X\n\n"
            + "".join(f"**Claim ({n}):** {n}.\n\n" for n in ("Delta", "Beta", "Gamma", "Alpha")),
            encoding="utf-8",
        )
    for seed in ("1", "2", "3", "4", "5", "6"):
        proc = runner(str(tmp_path), "check", env={"PYTHONHASHSEED": seed})
        assert proc.returncode == 1
        assert "E_DUPLICATE_NODE_ID: Colliding ID '@claim:alpha'" in proc.stderr, proc.stderr


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_workspace_under_excluded_dir_name_is_searched(
    tmp_path: Path, runner: Callable[..., subprocess.CompletedProcess[str]]
) -> None:
    """Medium / low: only the parts below the workspace root are excluded."""
    ws = tmp_path / "node_modules" / "ws"
    (ws / "build").mkdir(parents=True)
    (ws / "a.md").write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    (ws / "build" / "b.md").write_text("# B\n\n**Claim (B):** b.\n", encoding="utf-8")
    result = runner(str(ws), "check")
    assert "No .md files found" not in result.stderr, result.stderr
    assert result.stdout.startswith("=== Audit (1 nodes"), result.stdout


def test_amalgam_lint_runs() -> None:
    """Regression (H2): `--verify` only proves freshness; the linter must be bundled."""
    from prosedag.linter import lint

    expected = len(lint(str(ADR)))
    assert expected > 0  # else this test cannot tell the bundled config apart
    result = _run_amalgam(str(ADR), "lint")
    assert "Traceback" not in result.stderr, result.stderr
    assert result.returncode == 0
    assert result.stdout.endswith(f"\n{expected} warning(s).\n"), result.stdout


@pytest.mark.parametrize("case", list(INLINE_PROSE_CASES))
def test_amalgam_inline_prose_parity(tmp_path: Path, case: str) -> None:
    """P2-26: package and amalgam read the same inline prose stream."""
    doc = tmp_path / "t.md"
    doc.write_text(inline_prose_doc(case), encoding="utf-8")
    pkg, amalgam = _run_package(str(doc), "edges"), _run_amalgam(str(doc), "edges")
    assert pkg.returncode == amalgam.returncode == 0, amalgam.stderr
    assert pkg.stdout == amalgam.stdout
    assert ("@claim:x" in pkg.stdout) == INLINE_PROSE_CASES[case][1], pkg.stdout


def test_amalgam_check_strict_qualifiers_runs() -> None:
    result = _run_amalgam(str(ADR), "check", "--strict-qualifiers")
    assert "Traceback" not in result.stderr, result.stderr
    assert result.stdout.startswith("=== Audit (")
    assert "Qualifiers:" in result.stdout, result.stdout


# Regression (H6): the amalgam must use the packaged graph_config.json, not
# _BUNDLED_DEFAULTS. An unknown qualifier on a type only the packaged config
# qualifies (Requirement) must fail strict modes in both runners.
_UNKNOWN_QUALIFIER_DOC = (
    "# Doc\n\n"
    "**Claim (base):** Base claim.\n\n"
    "**Requirement [Bogus] (fast):** Must be fast. [-> @claim:base (supports)]\n"
)
# Qualified only by the user config below, never by the packaged one.
_USER_QUALIFIER_DOC = (
    "# Doc\n\n"
    "**Claim (base):** Base claim.\n\n"
    "**Requirement [Speed] (fast):** Must be fast. [-> @claim:base (supports)]\n"
)
_USER_CONFIG = '{"qualifiers": {"Requirement": ["Speed"]}}\n'
_PARITY_COMMANDS = [
    ["check"],
    ["check", "--strict-qualifiers"],
    ["check", "--json"],
    ["lint"],
    ["lint", "--strict-lint"],
]
_PARITY_DOCS = {
    "adr": None,
    "unknown-qualifier": _UNKNOWN_QUALIFIER_DOC,
    "user-qualifier": _USER_QUALIFIER_DOC,
}
# Regression (H7, H8): one entry per load_config branch. cwd-config and
# explicit-config must win over the packaged config; missing-config and
# invalid-config must fail in both runners, never fall back to the defaults.
_CONFIG_BRANCHES = [
    "packaged",
    "cwd-config",
    "explicit-config",
    "missing-config",
    "invalid-config",
]


@pytest.fixture
def unknown_qualifier_doc(tmp_path: Path) -> Path:
    doc = tmp_path / "q.md"
    doc.write_text(_UNKNOWN_QUALIFIER_DOC, encoding="utf-8")
    return doc


def _parity_setup(tmp_path: Path, doc_name: str, branch: str) -> tuple[list[str], Path]:
    """Return (argv prefix, cwd) for one doc under one config branch."""
    text = _PARITY_DOCS[doc_name]
    doc = ADR if text is None else tmp_path / f"{doc_name}.md"
    if text is not None:
        doc.write_text(text, encoding="utf-8")
    argv, cwd = [str(doc)], ROOT
    if branch == "cwd-config":
        cwd = tmp_path / "work"
        cwd.mkdir()
        (cwd / "graph_config.json").write_text(_USER_CONFIG, encoding="utf-8")
    elif branch == "explicit-config":
        config = tmp_path / "custom.json"
        config.write_text(_USER_CONFIG, encoding="utf-8")
        argv += ["--config", str(config)]
    elif branch == "missing-config":
        argv += ["--config", str(tmp_path / "missing.json")]
    elif branch == "invalid-config":
        config = tmp_path / "invalid.json"
        config.write_text('{"qualifiers": ', encoding="utf-8")
        argv += ["--config", str(config)]
    return argv, cwd


@pytest.mark.parametrize("command", _PARITY_COMMANDS, ids=" ".join)
@pytest.mark.parametrize("doc_name", list(_PARITY_DOCS))
@pytest.mark.parametrize("branch", _CONFIG_BRANCHES)
def test_amalgam_matches_package(
    branch: str, doc_name: str, command: list[str], tmp_path: Path
) -> None:
    argv, cwd = _parity_setup(tmp_path, doc_name, branch)
    amalgam = _run_amalgam(*argv, *command, cwd=cwd)
    package = _run_package(*argv, *command, cwd=cwd)
    assert "Traceback" not in package.stderr, package.stderr
    assert (amalgam.returncode, amalgam.stdout, amalgam.stderr) == (
        package.returncode,
        package.stdout,
        package.stderr,
    )


@pytest.mark.parametrize(
    ("branch", "expected"),
    [
        ("packaged", 1),  # packaged config: Requirement has no Speed qualifier
        ("cwd-config", 0),
        ("explicit-config", 0),
        ("missing-config", 1),  # H8: config error, not _BUNDLED_DEFAULTS
        ("invalid-config", 1),
    ],
)
def test_config_branch_decides_strict_qualifiers(
    branch: str, expected: int, tmp_path: Path
) -> None:
    """The parity matrix can only catch a wrong branch if branches disagree."""
    argv, cwd = _parity_setup(tmp_path, "user-qualifier", branch)
    for result in (
        _run_package(*argv, "check", "--strict-qualifiers", cwd=cwd),
        _run_amalgam(*argv, "check", "--strict-qualifiers", cwd=cwd),
    ):
        assert result.returncode == expected, result.stdout + result.stderr


@pytest.mark.parametrize(
    "argv",
    [
        ["--parser", "json", "check"],  # a parser that never reads the config
        ["edges"],
        ["lint"],
    ],
    ids=" ".join,
)
@pytest.mark.parametrize("layout", ["file", "empty-dir"])
def test_missing_config_checked_before_dispatch(
    layout: str, argv: list[str], tmp_path: Path
) -> None:
    """H4 item 7: a missing --config fails for every parser, command and target."""
    doc = tmp_path / "ws"
    doc.mkdir()
    if layout == "file":
        doc = doc / "a.md"
        doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    missing = str(tmp_path / "missing.json")
    for result in (
        _run_package(str(doc), "--config", missing, *argv),
        _run_amalgam(str(doc), "--config", missing, *argv),
    ):
        assert result.returncode == 1
        assert result.stdout == ""
        assert result.stderr.startswith(f"Error: config file not found: '{missing}'")


@pytest.mark.parametrize("command", _PARITY_COMMANDS, ids=" ".join)
@pytest.mark.parametrize(
    ("branch", "message"),
    [
        ("missing-config", "Error: config file not found: '{path}'"),
        ("invalid-config", "Error: invalid config file '{path}': "),
    ],
)
def test_explicit_config_error_exits_nonzero(
    branch: str, message: str, command: list[str], tmp_path: Path
) -> None:
    """Regression (H8): a bad --config path fails loudly in both runners."""
    argv, cwd = _parity_setup(tmp_path, "unknown-qualifier", branch)
    expected = message.format(path=argv[argv.index("--config") + 1])
    for result in (
        _run_package(*argv, *command, cwd=cwd),
        _run_amalgam(*argv, *command, cwd=cwd),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(expected), result.stderr
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "command", [["check"], ["edges"], ["ancestors", "@claim:a"], ["lint"]], ids=" ".join
)
@pytest.mark.parametrize("layout", ["file", "workspace"])
@pytest.mark.parametrize("branch", ["missing", "invalid", "directory", "empty"])
def test_explicit_config_error_every_command_and_layout(
    branch: str, layout: str, command: list[str], tmp_path: Path
) -> None:
    """R: Config errors: graph queries and workspaces fail like check / lint on a file."""
    doc = tmp_path / "ws"
    doc.mkdir()
    (doc / "a.md").write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    if layout == "file":
        doc = doc / "a.md"
    config = tmp_path / "c.json"
    expected = {
        "missing": f"config file not found: '{config}'",
        "invalid": f"invalid config file '{config}': ",
        "directory": f"config path is a directory, not a file: '{tmp_path}'",
        "empty": "config file path is empty: ''",
    }[branch]
    if branch == "invalid":
        config.write_text('{"types": ', encoding="utf-8")
    path = {"directory": str(tmp_path), "empty": ""}.get(branch, str(config))
    for result in (
        _run_package(str(doc), "--config", path, *command),
        _run_amalgam(str(doc), "--config", path, *command),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(f"Error: {expected}"), result.stderr
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize("command", [["lint"], ["lint", "--strict-lint"]], ids=" ".join)
def test_lint_missing_file_reports_e_file_not_found(
    command: list[str], tmp_path: Path
) -> None:
    """P2-10 (lint-missing-file): an E_FILE_NOT_FOUND line and exit 1, both runners."""
    missing = tmp_path / "nope.md"
    for result in (
        _run_package(str(missing), *command),
        _run_amalgam(str(missing), *command),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == f"{missing}:1 [E_FILE_NOT_FOUND] File not found: {missing}\n"
        assert result.stderr == ""


@pytest.mark.parametrize("parser", ["json", "tests.harness"])
def test_lint_with_non_default_parser_exits_1(parser: str, tmp_path: Path) -> None:
    """lint-parser-flag: lint checks the default grammar only, so --parser is an error."""
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    for result in (
        _run_package(str(doc), "--parser", parser, "lint"),
        _run_amalgam(str(doc), "--parser", parser, "lint"),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(
            f"Error: lint checks the default grammar only; --parser '{parser}' "
        ), result.stderr
    default = ["--parser", "prosedag.parsers.markdown_parser", "lint"]
    for result in (_run_package(str(doc), *default), _run_amalgam(str(doc), *default)):
        assert (result.returncode, result.stdout) == (0, "0 warnings.\n")


# Runs the CLI with importlib.metadata.entry_points replaced: argv is
# <failure> <runner> <cli args...>, where runner is "package" or the amalgam path.
_BROKEN_PLUGIN_PROBE = """
import importlib.metadata as md
import runpy
import sys

failure, runner = sys.argv[1], sys.argv[2]


def entry_points(**kw):
    if failure == "metadata":
        raise RuntimeError("broken entry-point metadata")
    return [md.EntryPoint("boom", "no_such_module_p2_37:fmt", "prosedag.formatters")]


md.entry_points = entry_points
sys.argv = [runner, *sys.argv[3:]]
if runner == "package":
    runpy.run_module("prosedag", run_name="__main__")
else:
    runpy.run_path(runner, run_name="__main__")
"""


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (
            "metadata",
            "Export error: cannot read formatter entry points: "
            "RuntimeError: broken entry-point metadata\n",
        ),
        (
            "load",
            "Export error: cannot load formatter plugin 'boom': ModuleNotFoundError: "
            "No module named 'no_such_module_p2_37'\n",
        ),
    ],
)
@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_export_broken_formatter_plugin_is_a_cli_error(
    runner: str, failure: str, message: str, tmp_path: Path
) -> None:
    """P2-37: broken entry-point metadata or plugin is an export error, not a traceback."""
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    target = "package" if runner == "package" else str(ROOT / "standalone" / "prosedag_cli.py")
    env = _PACKAGE_ENV if runner == "package" else _AMALGAM_ENV
    result = subprocess.run(  # fixed argv: sys.executable + probe
        [sys.executable, "-c", _BROKEN_PLUGIN_PROBE, failure, target, str(doc),
         "export", "--format", "boom"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == message


@pytest.mark.parametrize(
    ("export_format", "message"),
    [
        (
            "no_such_module_p3_1:fmt",
            "Export error: cannot load formatter 'no_such_module_p3_1:fmt': "
            "ModuleNotFoundError: No module named 'no_such_module_p3_1'\n",
        ),
        (
            "json:no_such_fn_p3_1",
            "Export error: cannot load formatter 'json:no_such_fn_p3_1': AttributeError: ",
        ),
    ],
)
def test_export_bad_module_path_is_a_cli_error(
    export_format: str, message: str, tmp_path: Path
) -> None:
    """P3-1: a 'pkg.module:fn' format that does not import or names no function is
    an export error (exit 1), not a traceback, in both runners."""
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    for result in (
        _run_package(str(doc), "export", "--format", export_format),
        _run_amalgam(str(doc), "export", "--format", export_format),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(message), result.stderr
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_empty_directory_reports_an_invalid_config(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P4-7: a graph command on a directory with no .md file reports an invalid
    explicit --config (exit 1, naming the file); with a valid config or none it
    stays 'No .md files found'. P4-5: 'missing.md --config <bad> lint' exits 1."""
    empty = tmp_path / "empty"
    empty.mkdir()
    bad = tmp_path / "shape.json"
    bad.write_text('{"types": 5}', encoding="utf-8")
    good = tmp_path / "good.json"
    good.write_text("{}", encoding="utf-8")
    for command in ("edges", "check", "export"):
        result = run(str(empty), "--config", str(bad), command, cwd=tmp_path)
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stderr.startswith(f"Error: invalid config file '{bad}': "), result.stderr
        for config in (["--config", str(good)], []):
            result = run(str(empty), *config, command, cwd=tmp_path)
            assert result.returncode == 1
            assert result.stderr == f"No .md files found under '{empty}'\n"
    result = run("missing.md", "--config", str(bad), "lint", cwd=tmp_path)
    assert result.returncode == 1
    assert "Traceback" not in result.stderr


_CONFIG_RECORDING_PARSER = (
    "import sys\n"
    "from types import SimpleNamespace\n\n"
    "def parse(doc_path, config=None):\n"
    "    print(f'config={config!r}', file=sys.stderr)\n"
    "    return SimpleNamespace(nodes={'@claim:a'}, edges=[])\n"
)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_cli_reads_the_config_once(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P4-6: a command reads the config once, so an invalid cwd graph_config.json
    warns once, and the output is that of the same command without the file; a
    --parser module still receives the --config value unchanged."""
    docs = {
        "a.md": "**Claim (A):** a. [-> @claim:b (supports)]\n",
        "b.md": "**Claim (B):** b.\n",
    }
    with_bad, without = tmp_path / "bad", tmp_path / "none"
    for d in (with_bad, without):
        d.mkdir()
        for name, text in docs.items():
            (d / name).write_text(text, encoding="utf-8")
    (with_bad / "graph_config.json").write_text('{"types": ', encoding="utf-8")
    commands = [["check"], ["lint"], ["edges"], ["check", "--strict-qualifiers"]]
    for target in (".", "a.md"):
        for command in commands:
            got = run(target, *command, cwd=with_bad)
            want = run(target, *command, cwd=without)
            assert got.stderr.count("Warning:") == 1, (target, command, got.stderr)
            assert (got.returncode, got.stdout) == (want.returncode, want.stdout)
    (tmp_path / "recparser_p4_6.py").write_text(_CONFIG_RECORDING_PARSER, encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(ROOT), str(tmp_path)])}
    config = tmp_path / "c.json"
    config.write_text("{}", encoding="utf-8")
    for extra, seen in (([], "config=None"), (["--config", str(config)], f"config={str(config)!r}")):
        result = run(
            "a.md", "--parser", "recparser_p4_6", *extra, "edges", cwd=without, env=env
        )
        assert result.returncode == 0, result.stderr
        assert result.stderr.splitlines() == [seen]


_FORMATTER_MODULE = (
    "notcallable = 5\n\n"
    "def boom(ir, **kw):\n    raise ValueError('mine')\n\n"
    "def kerr(ir, **kw):\n    raise KeyError('k')\n"
)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("export_format", "message"),
    [
        ("fmtmod_p4_4:notcallable", "is not callable: int"),
        ("fmtmod_p4_4:boom", "failed: ValueError: mine"),
        ("fmtmod_p4_4:kerr", "failed: KeyError: 'k'"),
    ],
)
def test_export_formatter_failure_is_a_cli_error(
    run: Callable[..., subprocess.CompletedProcess[str]],
    export_format: str,
    message: str,
    tmp_path: Path,
) -> None:
    """P4-4: a non-callable formatter, or any exception a non-built-in formatter
    raises, is 'Export error' naming the format (exit 1), not a traceback."""
    (tmp_path / "fmtmod_p4_4.py").write_text(_FORMATTER_MODULE, encoding="utf-8")
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(ROOT), str(tmp_path)])}
    result = run(str(doc), "export", "--format", export_format, cwd=tmp_path, env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == f"Export error: formatter '{export_format}' {message}\n"


def test_builtin_formatter_exception_is_not_an_export_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """P4-4: a built-in formatter's exception is an internal bug (R6), not caught."""
    from prosedag import formatters

    def broken(ir: GraphIR, **kw: Any) -> str:
        raise ValueError("internal bug")

    monkeypatch.setitem(formatters._BUILTINS, "json", broken)
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["prosedag", str(doc), "export", "--format", "json"])
    with pytest.raises(ValueError, match="internal bug"):
        main()


@pytest.mark.parametrize(
    "export_format",
    [
        "mermaid",
        "prosedag.formatters.mermaid:format_mermaid",
        "prosedag.formatters:format_mermaid",
        "json",
        "prosedag.formatters:_format_json",
    ],
)
def test_builtin_formatter_by_module_path_is_not_an_export_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, export_format: str
) -> None:
    """P5-32: a built-in is known by the callable get_formatter returns, so its
    exception propagates (R6) also when a module path reaches it."""
    from prosedag.formatters import mermaid

    def broken(*args: Any, **kw: Any) -> str:
        raise RuntimeError("internal bug")

    monkeypatch.setattr(mermaid, "_sanitize_id", broken)
    monkeypatch.setattr(GraphIR, "to_json", broken)
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv", ["prosedag", str(doc), "export", "--format", export_format]
    )
    with pytest.raises(RuntimeError, match="internal bug"):
        main()


_ALL_COMMANDS = [
    ["check"],
    ["cycles"],
    ["chain"],
    ["edges"],
    ["refs"],
    ["ancestors", "@claim:a"],
    ["descendants", "@claim:a"],
    ["export"],
    ["lint"],
]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_config_error_comes_before_a_missing_path(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P5-33 (config-error-first): every command loads the config before it looks at
    the input path; with a valid config or none, the missing path is reported."""
    (tmp_path / "shape.json").write_text('{"types": 5}', encoding="utf-8")
    (tmp_path / "ok.json").write_text("{}", encoding="utf-8")
    for command in _ALL_COMMANDS:
        result = run("missing.md", "--config", "shape.json", *command, cwd=tmp_path)
        assert result.returncode == 1, (command, result.stdout + result.stderr)
        assert "invalid config file 'shape.json'" in result.stderr, (command, result.stderr)
        assert "path does not exist" not in result.stderr + result.stdout, command
    for config in (["--config", "ok.json"], []):
        for command in (["check"], ["edges"], ["lint"]):
            result = run("missing.md", *config, *command, cwd=tmp_path)
            assert result.returncode == 1, (command, result.stdout + result.stderr)
            if command == ["lint"]:
                assert "[E_FILE_NOT_FOUND]" in result.stdout, result.stdout
            else:
                assert result.stderr == "Error: path does not exist: 'missing.md'\n"
    (tmp_path / "graph_config.json").write_text('{"types": 5}', encoding="utf-8")
    for command in (["check"], ["lint"]):
        result = run("missing.md", *command, cwd=tmp_path)
        assert result.returncode == 1, (command, result.stdout + result.stderr)
        assert result.stderr.count("Warning:") == 1, result.stderr
        assert result.stderr.startswith("Warning: graph_config.json: "), result.stderr


_UNINSPECTABLE_NAMES = ["a" * 5000, "b" * 300 + "/c"]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_uninspectable_config_path_is_a_config_error(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P5-35: a --config path the OS cannot inspect (a name too long) is a
    ConfigError from load_config and, through the CLI, 'Error:' naming it, exit 1."""
    from prosedag.parsers.markdown_parser import ConfigError, load_config

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    for name in _UNINSPECTABLE_NAMES:
        config = name + ".json"
        with pytest.raises(ConfigError, match="config file"):
            load_config(config)
        for command in (["check"], ["lint"], ["edges"], ["export"]):
            result = run("a.md", "--config", config, *command, cwd=tmp_path)
            assert result.returncode == 1, (command, result.stdout + result.stderr)
            assert result.stderr.startswith("Error: "), result.stderr
            assert config in result.stderr, command
            assert "Traceback" not in result.stderr


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_uninspectable_input_path_is_an_error(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P6-9: an input path the OS cannot inspect (a name too long) is an error, exit 1,
    no traceback: an 'Error' line, or for lint E_FILE_NOT_FOUND."""
    for name in _UNINSPECTABLE_NAMES:
        doc = name + ".md"
        for command in (["check"], ["lint"], ["edges"], ["export"], ["ancestors", "@claim:a"]):
            result = run(doc, *command, cwd=tmp_path)
            assert result.returncode == 1, (command, result.stdout + result.stderr)
            assert "Traceback" not in result.stderr, command
            if command == ["lint"]:
                assert "[E_FILE_NOT_FOUND]" in result.stdout, result.stdout
            else:
                assert result.stderr.startswith("Error: "), result.stderr


_BAD_SHAPE_CONFIGS = {
    "not-object": ("[]", "top level must be an object, not list"),
    "wrong-type": ('{"types": "Claim"}', "'types' must be a list of strings"),
    "legacy-key": (
        '{"node_types": ["Claim"]}',  # retired-term-ok: rejected legacy key
        "legacy key 'node_types' is not supported; use 'types'",  # retired-term-ok: message
    ),
}


@pytest.mark.parametrize("command", [["check"], ["edges"], ["lint"]], ids=" ".join)
@pytest.mark.parametrize("layout", ["file", "workspace"])
@pytest.mark.parametrize("name", list(_BAD_SHAPE_CONFIGS))
def test_config_with_bad_shape_exits_1(
    name: str, layout: str, command: list[str], tmp_path: Path
) -> None:
    """config-json-shape, legacy-config-keys: a ConfigError naming the file, both runners."""
    text, message = _BAD_SHAPE_CONFIGS[name]
    config = tmp_path / "bad.json"
    config.write_text(text, encoding="utf-8")
    doc = tmp_path / "ws"
    doc.mkdir()
    (doc / "a.md").write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    if layout == "file":
        doc = doc / "a.md"
    for result in (
        _run_package(str(doc), "--config", str(config), *command),
        _run_amalgam(str(doc), "--config", str(config), *command),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr == f"Error: invalid config file '{config}': {message}\n"


@pytest.mark.parametrize("name", [*_BAD_SHAPE_CONFIGS, "missing", "undecodable"])
def test_lint_validates_config_with_no_files(name: str, tmp_path: Path) -> None:
    """P3-3: lint on a directory with no .md files still validates an explicit
    --config: a missing, undecodable or wrongly shaped one exits 1, both runners."""
    empty = tmp_path / "empty"
    empty.mkdir()
    config = tmp_path / "bad.json"
    if name == "missing":
        expected = f"Error: config file not found: '{config}'\n"
    elif name == "undecodable":
        config.write_text('{"types": ', encoding="utf-8")
        expected = f"Error: invalid config file '{config}': "
    else:
        text, message = _BAD_SHAPE_CONFIGS[name]
        config.write_text(text, encoding="utf-8")
        expected = f"Error: invalid config file '{config}': {message}\n"
    for result in (
        _run_package(str(empty), "--config", str(config), "lint"),
        _run_amalgam(str(empty), "--config", str(config), "lint"),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(expected), result.stderr
    # Must hold: without --config an empty directory lints clean.
    for result in (_run_package(str(empty), "lint"), _run_amalgam(str(empty), "lint")):
        assert (result.returncode, result.stdout) == (0, "0 warnings.\n")


_UNDECODABLE_CONFIGS = {
    "int-digits": '{"x": 1' + "0" * 5000 + "}",  # ValueError from json.loads
    "deep": "[" * 20000 + "]" * 20000,  # RecursionError from json.loads
}


@pytest.mark.parametrize("name", list(_UNDECODABLE_CONFIGS))
def test_undecodable_config_is_a_config_error(name: str, tmp_path: Path) -> None:
    """P3-2: an explicit --config json.loads cannot decode exits 1 without a
    traceback; as a discovered cwd graph_config.json it warns and falls back."""
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n- **Goal (P):** p.\n  - **Claim (A):** a.\n", encoding="utf-8")
    config = tmp_path / "big.json"
    config.write_text(_UNDECODABLE_CONFIGS[name], encoding="utf-8")
    for result in (
        _run_package(str(doc), "--config", str(config), "check"),
        _run_amalgam(str(doc), "--config", str(config), "check"),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(f"Error: invalid config file '{config}': ")
        assert "Traceback" not in result.stderr
    (tmp_path / "graph_config.json").write_text(
        _UNDECODABLE_CONFIGS[name], encoding="utf-8"
    )
    for result in (
        _run_package("a.md", "check", cwd=tmp_path),
        _run_amalgam("a.md", "check", cwd=tmp_path),
    ):
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stderr.startswith("Warning: graph_config.json: "), result.stderr
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_config_too_deep_to_copy_is_a_config_error_in_cli(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P4-2: an explicit --config deepcopy cannot copy exits 1 naming the file, no
    traceback; as a discovered cwd graph_config.json it warns and falls back."""
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n- **Goal (P):** p.\n  - **Claim (A):** a.\n", encoding="utf-8")
    text = '{"x": ' + "[" * 600 + "]" * 600 + "}"
    config = tmp_path / "deep.json"
    config.write_text(text, encoding="utf-8")
    for command in (["check"], ["edges"], ["lint"]):
        result = run(str(doc), "--config", str(config), *command, cwd=tmp_path)
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stderr.startswith(f"Error: invalid config file '{config}': ")
        assert "Traceback" not in result.stderr
    (tmp_path / "graph_config.json").write_text(text, encoding="utf-8")
    result = run("a.md", "check", cwd=tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr.startswith("Warning: graph_config.json: "), result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    ("command", "marker"),
    [
        (["check", "--strict-qualifiers"], "Qualifiers:    [FAIL] 1"),
        (["lint", "--strict-lint"], "[W_UNKNOWN_QUALIFIER]"),
    ],
    ids=["check", "lint"],
)
def test_amalgam_strict_modes_fail_from_any_cwd(
    command: list[str], marker: str, unknown_qualifier_doc: Path
) -> None:
    result = _run_amalgam(
        unknown_qualifier_doc.name, *command, cwd=unknown_qualifier_doc.parent
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert marker in result.stdout


@pytest.mark.parametrize("layout", ["in-file", "cross-file"])
def test_duplicate_node_id_exits_1(layout: str, tmp_path: Path) -> None:
    """Regression (D1): duplicate canonical IDs are fatal in both runners."""
    if layout == "in-file":
        (tmp_path / "doc.md").write_text(
            (ROOT / "tests" / "fixtures" / "duplicate_slug_ids.md").read_text(
                encoding="utf-8"
            ),
            encoding="utf-8",
        )
        target = "doc.md"
    else:
        (tmp_path / "a.md").write_text(
            "# A\n\n**Claim (same):** one.\n", encoding="utf-8"
        )
        (tmp_path / "b.md").write_text(
            "# B\n\n**Claim (same):** two.\n", encoding="utf-8"
        )
        target = "."
    for result in (
        _run_package(target, "check", cwd=tmp_path),
        _run_amalgam(target, "check", cwd=tmp_path),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(
            "E_DUPLICATE_NODE_ID: Colliding ID '@claim:same'"
        ), result.stderr
        assert "Traceback" not in result.stderr


_H9B_LAYOUTS: dict[str, tuple[dict[str, str], str, list[str]]] = {
    # name -> (files, colliding ID, sites "file:line" naming both nodes)
    "in-file": (
        {
            "doc.md": "# Doc\n\n"
            "**Claim (A):** A depends on B. [-> @claim:b (depends_on)]\n\n"
            "**Claim (B):** B depends on A. [-> @claim:a (depends_on)]\n\n"
            "**Claim (C) [@claim:a]:** C.\n"
        },
        "@claim:a",
        ["'A' (doc.md:3)", "'C' (doc.md:7)"],
    ),
    "cross-file": (
        {
            "a.md": "# A\n\n## **Claim (Old name):** old.\n\n"
            "**Claim (Child):** a child under old.\n",
            "b.md": "# B\n\n**Claim (New name) [@claim:old-name]:** new. "
            "[-> @claim:child (supports)]\n",
        },
        "@claim:old-name",
        ["'Old name' (a.md:3)", "'New name' (b.md:3)"],
    ),
}


@pytest.mark.parametrize("layout", list(_H9B_LAYOUTS))
def test_alias_equal_to_canonical_id_exits_1(layout: str, tmp_path: Path) -> None:
    """Regression (H9b): an alias naming another node's canonical ID is fatal."""
    files, nid, sites = _H9B_LAYOUTS[layout]
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    target = "doc.md" if layout == "in-file" else "."
    for result in (
        _run_package(target, "check", cwd=tmp_path),
        _run_amalgam(target, "check", cwd=tmp_path),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(
            f"E_DUPLICATE_NODE_ID: Colliding ID '{nid}'"
        ), result.stderr
        for site in sites:
            assert site in result.stderr.replace("./", ""), result.stderr
        assert "Traceback" not in result.stderr


def test_legacy_canonical_form_alias_resolves(tmp_path: Path) -> None:
    """H9b: an alias in canonical form is valid while no node owns that ID (S3 [alias-resolution])."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Sub-question (Truncation) [@oq:legacy-truncated-slug]:** q.\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text(
        "# B\n\n**Claim (Answer):** a. [-> @oq:legacy-truncated-slug (supports)]\n",
        encoding="utf-8",
    )
    for result in (
        _run_package(".", "edges", cwd=tmp_path),
        _run_amalgam(".", "edges", cwd=tmp_path),
    ):
        assert result.returncode == 0, result.stdout + result.stderr
        assert "@claim:answer" in result.stdout
        assert "@sub-question:truncation" in result.stdout
        assert "legacy-truncated-slug" not in result.stdout
    for result in (
        _run_package(".", "check", cwd=tmp_path),
        _run_amalgam(".", "check", cwd=tmp_path),
    ):
        assert result.returncode == 0, result.stdout + result.stderr


# ===========================================================================
# 4. Domain Sample Documents
# ===========================================================================


def test_adr_parses_cleanly() -> None:
    assert ADR.exists(), f"adr.md not found at {ADR}"
    c = compile_docs(ADR)
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert set(c.dag.nodes) == c.ir.nodes  # no phantom alias nodes (H12b)
    assert len(c.dag.longest_path()) == 4


def test_policy_memo_parses_cleanly() -> None:
    assert POLICY_MEMO.exists(), f"policy_memo.md not found at {POLICY_MEMO}"
    c = compile_docs(POLICY_MEMO)
    c.assert_valid()
    ir, dag = c.ir, c.dag
    assert dag.find_cycle() is None
    assert dag.orphans() == []
    assert len(ir.nodes) == 9
    assert "@sub-question:grid-interconnection-delays" in ir.nodes
    assert "@sub-question:resale-value-volatility" in ir.nodes


def test_invalid_graph_exits_1() -> None:
    sys.argv = ["prosedag", str(INVALID_GRAPH), "check"]
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1


def test_invalid_graph_has_cycle_and_orphan() -> None:
    dag = compile_docs(INVALID_GRAPH).dag
    cycle_result = dag.find_cycle()
    assert cycle_result is not None
    assert "@decision:disconnected" in dag.orphans()
    cycle_nodes: set[str] = {n for edge in cycle_result for n in edge}
    assert {"@decision:service-alpha", "@decision:service-beta"}.issubset(cycle_nodes)


def test_recipe_parses_cleanly_and_traces_descendants() -> None:
    assert RECIPE.exists(), f"recipe.md not found at {RECIPE}"
    assert RECIPE_CONFIG.exists(), f"recipe_config.json not found at {RECIPE_CONFIG}"
    c = compile_docs(RECIPE, config=str(RECIPE_CONFIG))
    c.assert_valid()
    ir, dag = c.ir, c.dag
    assert dag.find_cycle() is None
    assert dag.orphans() == []
    assert len(ir.nodes) == 13

    # Resting window failure affects baking and shell outcome downstream
    descendants = set(dag.descendants("@constraint:resting-window"))
    assert {"@step:bake-shells", "@outcome:macaron-shells"}.issubset(descendants)


# ===========================================================================
# 5. Workspace Multi-File Resolution & Provenance Validation (S15 [data-model], S16 [path-provenance])
# ===========================================================================


def test_file_qualified_citation_resolves_cleanly() -> None:
    ir = GraphIR()
    ir.nodes.add("@decision:foo")
    ir.attrs["@decision:foo"] = NodeAttr(source_file="docs/auth.md")
    ir.refs["docs/auth.md#@decision:foo"] = [(1, "@claim:bar")]
    result = validate_workspace(ir)
    assert result.dangling_cites == {}
    assert result.provenance_mismatches == []


def test_file_qualified_citation_provenance_mismatch() -> None:
    ir = GraphIR()
    ir.nodes.add("@decision:foo")
    ir.attrs["@decision:foo"] = NodeAttr(source_file="docs/auth.md")
    ir.refs["docs/wrong.md#@decision:foo"] = [(1, "@claim:bar")]
    result = validate_workspace(ir)
    assert result.dangling_cites == {}
    assert len(result.provenance_mismatches) == 1
    nid, cited_file, actual_file, _ = result.provenance_mismatches[0]
    assert nid == "@decision:foo"
    assert "wrong.md" in cited_file
    assert "auth.md" in actual_file


def test_file_qualified_edge_target_normalized_and_checked() -> None:
    ir = GraphIR()
    ir.nodes.add("@risk:x")
    ir.nodes.add("@decision:foo")
    ir.attrs["@risk:x"] = NodeAttr(source_file="docs/a.md")
    ir.attrs["@decision:foo"] = NodeAttr(source_file="docs/auth.md")
    ir.edges.append(("@risk:x", "docs/auth.md#@decision:foo", "threatens"))
    result = validate_workspace(ir)
    assert result.dangling_edges == []
    assert result.provenance_mismatches == []
    assert bind_targets(ir).edges == [("@risk:x", "@decision:foo", "threatens")]


def _parse_workspace() -> tuple:
    c = compile_docs(*sorted(WORKSPACE_DIR.glob("*.md")))
    return c.ir, c.result, c.dag


def test_workspace_parses_cleanly() -> None:
    assert WORKSPACE_DIR.exists(), f"samples/workspace/ not found at {WORKSPACE_DIR}"
    ir, result, dag = _parse_workspace()
    assert dag.find_cycle() is None
    assert dag.orphans() == []
    assert result.dangling_edges == []
    assert result.dangling_cites == {}
    assert result.provenance_mismatches == []
    assert len(ir.nodes) == 7


def test_workspace_cross_file_dependency_reachable() -> None:
    ir, _, dag = _parse_workspace()
    descendants = dag.descendants("@requirement:tenant-isolation")
    assert "@invariant:jwt-schema" in descendants, (
        f"Cross-file edge not traversable; descendants: {descendants}"
    )


# --- H1: cross-file aliases canonicalise through one resolver (EC5 [alias-citation], D3) ---


def _write_alias_workspace(tmp_path: Path, b_target: str = "a.md#@ALPHA") -> Path:
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (Alpha thesis) [@ALPHA]:** Alpha depends on beta.\n\n"
        "> [edge: depends_on] -> b.md#@BETA\n\n"
        "**Claim (Gamma) [@GAMMA]:** Gamma cites beta. [-> @BETA (supports)]\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text(
        "# B\n\n**Claim (Beta thesis) [@BETA]:** Beta depends on alpha.\n\n"
        f"> [edge: depends_on] -> {b_target}\n",
        encoding="utf-8",
    )
    return tmp_path


def _run_main(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    monkeypatch.setattr(sys, "argv", ["prosedag", *argv])
    code = 0
    try:
        main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    return code, capsys.readouterr().out


def test_cross_file_alias_cycle_fails_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression (H1): a two-file alias cycle is caught, as in a single file."""
    ws = _write_alias_workspace(tmp_path)
    code, out = _run_main([str(ws), "check", "--json"], monkeypatch, capsys)
    report = json.loads(out)
    assert code == 1
    assert report["nodes"] == 3
    assert report["dangling_edges"] == []
    assert {n for edge in report["cycles"] for n in edge} == {
        "@claim:alpha-thesis",
        "@claim:beta-thesis",
    }


def test_cross_file_alias_edges_and_refs_use_canonical_ids(tmp_path: Path) -> None:
    """Regression (H1): no phantom alias nodes; edges and refs carry canonical IDs."""
    ws = _write_alias_workspace(tmp_path)
    c = compile_docs(ws / "a.md", ws / "b.md")
    result, dag, bound = c.result, c.dag, c.ir
    assert set(dag.nodes) == bound.nodes
    assert {(u, v) for u, v, _ in bound.edges} == {
        ("@claim:alpha-thesis", "@claim:beta-thesis"),
        ("@claim:beta-thesis", "@claim:alpha-thesis"),
        ("@claim:gamma", "@claim:beta-thesis"),
    }
    assert set(bound.refs) == {"@claim:beta-thesis"}
    assert result.dangling_edges == []
    assert result.dangling_cites == {}
    assert result.provenance_mismatches == []


def test_cross_file_alias_cli_queries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression (H1): `edges` shows canonical IDs; aliases resolve in queries."""
    ws = _write_alias_workspace(tmp_path)
    _, out = _run_main([str(ws), "edges"], monkeypatch, capsys)
    assert "@BETA" not in out and "@ALPHA" not in out
    assert "@claim:alpha-thesis" in out and "@claim:beta-thesis" in out
    _, out = _run_main([str(ws), "descendants", "@GAMMA"], monkeypatch, capsys)
    assert "@claim:beta-thesis" in out and "@BETA" not in out


def test_cross_file_alias_provenance_checked_after_resolution(tmp_path: Path) -> None:
    """EC5 [alias-citation] / EC6 [file-qualified-citation]: the alias resolves first, then the file is checked."""
    ws = _write_alias_workspace(tmp_path, b_target="wrong.md#@ALPHA")
    ir = merge([parse(str(ws / f)) for f in ("a.md", "b.md")])
    result = validate_workspace(ir)
    assert result.dangling_edges == []
    assert [(nid, cited) for nid, cited, _, _ in result.provenance_mismatches] == [
        ("@claim:alpha-thesis", "wrong.md")
    ]
    edge = ("@claim:beta-thesis", "@claim:alpha-thesis", "depends_on")
    assert edge in bind_targets(ir).edges


def test_unknown_cross_file_alias_stays_dangling(tmp_path: Path) -> None:
    """D3: an unresolvable target is reported, never silently auto-created."""
    ws = _write_alias_workspace(tmp_path, b_target="a.md#@NOPE")
    ir = merge([parse(str(ws / f)) for f in ("a.md", "b.md")])
    result = validate_workspace(ir)
    assert result.dangling_edges == [
        ("@claim:beta-thesis", "a.md#@NOPE", "depends_on")
    ]


def test_ambiguous_alias_is_not_resolved() -> None:
    """An alias declared by two nodes binds to neither: E_AMBIGUOUS_TARGET (H4 item 8)."""
    ir = GraphIR()
    for nid, src in (("@claim:x", "a.md"), ("@claim:y", "b.md"), ("@claim:z", "c.md")):
        ir.nodes.add(nid)
        ir.attrs[nid] = NodeAttr(source_file=src, aliases=["@DUP"] if src != "c.md" else [])
    ir.edges.append(("@claim:z", "@DUP", "supports"))
    ir.refs["@DUP"] = [(3, "@claim:z")]
    ir.attrs["@DUP"] = ir.attrs["@claim:y"]  # as the parser keys aliases
    result = validate_workspace(ir)
    assert result.ambiguous_targets == {"@DUP": ["@claim:x", "@claim:y"]}
    assert result.dangling_edges == []
    assert result.dangling_cites == {}
    assert ("@claim:z", "@DUP", "supports") in bind_targets(ir).edges


def test_build_binds_parse_output_aliases(tmp_path: Path) -> None:
    """Regression (H12a): engine.build(parse()) binds aliases; no phantom @AA."""
    doc = tmp_path / "t.md"
    doc.write_text(
        "**Claim (A) [@AA]:** a [-> @claim:b (supports)].\n\n"
        "**Claim (B):** b [-> @AA (supports)].\n",
        encoding="utf-8",
    )
    dag = build(parse(str(doc)))
    assert set(dag.nodes) == {"@claim:a", "@claim:b"}
    assert {n for edge in dag.find_cycle() or [] for n in edge} == set(dag.nodes)


def test_build_leaves_ambiguous_alias_unbound(tmp_path: Path) -> None:
    """H12a: build() binds through the workspace resolver, so @DUP binds to neither."""
    (tmp_path / "a.md").write_text("**Claim (X) [@DUP]:** x.\n", encoding="utf-8")
    (tmp_path / "b.md").write_text(
        "**Claim (Y) [@DUP]:** y.\n\n**Claim (Z):** z. [-> @DUP (supports)]\n",
        encoding="utf-8",
    )
    ir = merge([parse(str(tmp_path / f)) for f in ("a.md", "b.md")])
    assert ("@claim:z", "@DUP", "supports") in build(ir).edges


def test_validate_workspace_does_not_modify_ir(tmp_path: Path) -> None:
    """H12a: validate_workspace is repeatable; bind_targets is a fixed point."""
    ws = _write_alias_workspace(tmp_path, b_target="wrong.md#@ALPHA")
    ir = merge([parse(str(ws / f)) for f in ("a.md", "b.md")])
    edges, refs = list(ir.edges), dict(ir.refs)
    first = validate_workspace(ir)
    assert (ir.edges, ir.refs) == (edges, refs)
    assert validate_workspace(ir) == first
    assert first.provenance_mismatches
    bound = bind_targets(ir)
    again = bind_targets(bound)
    assert (again.edges, again.refs) == (bound.edges, bound.refs)
    assert set(build(ir).edges) == set(build(bound).edges)


def test_typed_citation_provenance_reported_at_its_site() -> None:
    """Regression (P4-1): a typed citation is one mismatch, at its refs site."""
    a, b = "@claim:a", "@claim:b"
    attrs = {a: NodeAttr(source_file="a.md"), b: NodeAttr(source_file="b.md")}
    edge = (a, "c.md#@claim:b", "supports")
    at_site = (b, "c.md", "b.md", f"{a}:1")
    at_edge = (b, "c.md", "b.md", f"edge:{a}")
    refs = {"c.md#@claim:b": [(1, a)]}
    sited = GraphIR(nodes={a, b}, edges=[edge], attrs=attrs, refs=refs)
    assert validate_workspace(sited).provenance_mismatches == [at_site]
    # An edge with no refs site at all (a parser that writes no refs) is still reported.
    bare = GraphIR(nodes={a, b}, edges=[edge], attrs=attrs)
    assert validate_workspace(bare).provenance_mismatches == [at_edge]
    # An F6 block next to the typed citation has no site: two written forms, two findings.
    both = GraphIR(nodes={a, b}, edges=[edge, edge], attrs=attrs, refs=refs, cross_edges=[edge])
    assert validate_workspace(both).provenance_mismatches == [at_site, at_edge]
    other = (a, "c.md#@claim:b", "refines")
    mixed = GraphIR(
        nodes={a, b}, edges=[edge, other], attrs=attrs, refs=refs, cross_edges=[other]
    )
    assert validate_workspace(mixed).provenance_mismatches == [at_site, at_edge]


def _hash_id_ir() -> GraphIR:
    """A third-party IR whose node IDs and one alias contain '#' (H13a)."""
    return GraphIR(
        nodes={"spec#intro", "spec#design", "plain"},
        edges=[
            ("spec#intro", "spec#design", "supports"),
            ("spec#design", "intro#alias", "supports"),
            ("plain", "a.md#spec#intro", "supports"),
        ],
        attrs={"spec#intro": NodeAttr(aliases=["intro#alias"])},
        refs={"spec#design": [(1, "plain")], "intro#alias": [(2, "plain")]},
    )


def test_declared_id_with_hash_binds_whole() -> None:
    """Regression (hash-in-node-ids, H13a): a declared ID or alias binds before any '#' split."""
    ir = _hash_id_ir()
    assert build_resolver(ir)["intro#alias"] == "spec#intro"
    assert resolve_target(ir, "spec#intro") == "spec#intro"
    assert resolve_target(ir, "intro#alias") == "spec#intro"
    bound = bind_targets(ir)
    assert bound.edges == [
        ("spec#intro", "spec#design", "supports"),
        ("spec#design", "spec#intro", "supports"),
        ("plain", "spec#intro", "supports"),
    ]
    assert set(bound.refs) == {"spec#design", "spec#intro"}
    assert set(build(ir).nodes) == ir.nodes
    result = validate_workspace(ir)
    assert (result.dangling_edges, result.orphan_edges, result.dangling_cites) == ([], [], {})
    # A qualifier that is not part of a declared name still splits off.
    assert result.provenance_mismatches == []


def test_bind_targets_is_a_fixed_point() -> None:
    """Regression (P3-19): binding bind_targets() output again changes nothing."""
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
    assert once.edges == [
        ("@claim:a", "f.md#g.md#x", "r"),
        ("@claim:a", "f.md#g.md#@claim:x", "r"),
        ("@claim:a", "@claim:z", "r"),
        ("a#b#c.md:root", "@claim:a", "r"),
    ]
    # An undeclared target is never rerouted to a declared node by binding twice.
    assert build(once).edges == build(ir).edges == once.edges


def test_validate_workspace_classifies_edges_as_bound() -> None:
    """Regression (P4-11, edge-set): one finding per bind_targets() edge."""
    edges = [("s", "a.md#g.md#x", "r"), ("s", "b.md#g.md#x", "r")]
    assert validate_workspace(GraphIR(nodes={"s"}, edges=edges)).dangling_edges == edges
    assert validate_workspace(GraphIR(nodes={"t"}, edges=edges)).orphan_edges == edges
    assert len(bind_targets(GraphIR(nodes={"s"}, edges=edges)).edges) == 2
    # dangling-written-targets: written targets that bind to one triple stay one entry.
    one = [("s", "f.md#@claim:x", "r"), ("s", "@claim:x", "r")]
    assert validate_workspace(GraphIR(nodes={"s"}, edges=one)).dangling_edges == one[:1]
    # ...and keep every written target, for one finding per code (conformance-triage-5).
    result = validate_workspace(GraphIR(nodes={"s"}, edges=[*one, one[0]]))
    assert result.dangling_edge_targets == [["f.md#@claim:x", "@claim:x"]]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_frontmatter_lines_end_only_at_line_feeds_and_returns(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (conformance-triage-6, S-2): frontmatter is found on the lines the
    parser counts; a form feed ends no line, so the node and the lint warning after
    the frontmatter keep their source lines (4 and 6)."""
    doc = tmp_path / "d.md"
    doc.write_text(
        "---\n**Claim (I):** a.\n\f---\n**Claim (A):** a.\n\n**Claim (B)** no colon.\n",
        encoding="utf-8",
    )
    exported = json.loads(run(str(doc), "export", "--format", "json").stdout)
    assert {n: exported["attrs"][n]["line"] for n in exported["nodes"]} == {"@claim:a": 4}
    assert re.findall(r":(\d+) \[W_MISSING_COLON\]", run(str(doc), "lint").stdout) == ["6"]



@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    "body",
    [
        "> x [-> other.md#@claim:x (supports)]\n> [edge: supports] -> @claim:x\n",
        "> [edge: supports] -> @claim:x\n> x [-> other.md#@claim:x (supports)]\n",
        "x [-> @claim:x (supports)] [-> other.md#@claim:x (supports)] [-> @claim:x (supports)]\n",
    ],
    ids=["inline-first", "f6-first", "repeated"],
)
def test_dangling_edge_gives_one_finding_per_code(
    run: Callable[..., subprocess.CompletedProcess[str]], body: str, tmp_path: Path
) -> None:
    """Regression (conformance-triage-5, D-5 (f)): one dangling edge written with and
    without a missing file part is one dangling_edges entry and one finding per code,
    whatever the order of its copies; a repeated copy adds nothing."""
    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** t.\n\n" + body, encoding="utf-8")
    report = json.loads(run(str(doc), "check", "--json").stdout)
    codes = sorted(f["code"] for f in report["findings"] if f["category"] == "dangling_edges")
    assert codes == ["E_FILE_NOT_FOUND", "E_TARGET_NOT_FOUND"]
    assert len(report["dangling_edges"]) == 1


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_root_sources_with_hash_are_two_orphan_edges(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P4-11): root sources that differ before the first '#' are two edges."""
    for d in ("a#y#z", "b#y#z"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "d.md").write_text("Intro [-> @claim:x (supports)].\n", encoding="utf-8")
    (tmp_path / "x.md").write_text(
        "**Claim (X):** x.\n\n**Claim (S):** s. [-> f.md#@claim:gone (supports)] "
        "[-> @claim:gone (supports)]\n",
        encoding="utf-8",
    )
    report = json.loads(run(str(tmp_path), "check", "--json").stdout)
    sources = [f"{tmp_path / d / 'd.md'}:root" for d in ("a#y#z", "b#y#z")]
    assert [e[0] for e in report["orphan_edges"]] == sources
    assert [f["source"] for f in report["findings"] if f["code"] == "E_ORPHAN_EDGE"] == sources
    assert report["dangling_edges"] == [["@claim:s", "f.md#@claim:gone", "supports"]]


def test_default_grammar_hash_only_in_root_source(tmp_path: Path) -> None:
    """Regression (P3-18): docs/extension_guide.md on '#' in default-grammar IDs.

    Node IDs and aliases never contain '#'; the root source '<path>:root' does
    when the document path has one.
    """
    doc = tmp_path / "x#y" / "t.md"
    doc.parent.mkdir()
    doc.write_text(
        "# Doc\n\nIntro [-> @claim:a (supports)].\n\n**Claim (A) [@A-1]:** a.\n",
        encoding="utf-8",
    )
    ir = parse(str(doc))
    names = set(ir.nodes) | {a for attr in ir.attrs.values() for a in attr.aliases}
    assert names == {"@claim:a", "@A-1"}
    assert [u for u, _, _ in ir.edges] == [f"{doc}:root"]
    guide = (ROOT / "docs" / "extension_guide.md").read_text(encoding="utf-8")
    assert "The default Markdown grammar's IDs never contain `#`." not in guide
    assert "`<path>:root`" in guide


_HASH_SOURCE_WORKSPACES = {
    "qualified": {
        "x/a{h}b.md": (
            "See [-> @claim:a (supports)] and [-> c.md#@claim:c (refutes)].\n\n"
            "**Claim (A):** a [-> x/c.md#@claim:c (refines)].\n"
        ),
        "x/c.md": "**Claim (C):** c.\n",
    },
    "f6-root": {
        "x/a{h}b.md": "> [edge: supports] -> y.md#@claim:c\n\n**Claim (A):** a.\n",
        "y.md": "**Claim (C):** c.\n",
    },
    "f6-provenance": {
        "x/a{h}b.md": "> [edge: supports] -> z.md#@claim:c\n\n**Claim (A):** a.\n",
        "y.md": "**Claim (C):** c.\n",
    },
    "two-roots": {
        "a{h}y/d.md": "Intro [-> @claim:x (supports)].\n",
        "b{h}y/d.md": "Intro [-> @claim:x (supports)].\n",
        "x.md": "**Claim (X):** x.\n",
    },
}

_HASH_SOURCE_COMMANDS = [
    ["edges"],
    ["chain"],
    ["ancestors", "@claim:c"],
    ["ancestors", "@claim:x"],
    ["export"],
    ["export", "--format", "json"],
    ["check"],
    ["check", "--json"],
    ["refs"],
    ["lint"],
    ["cycles"],
]


@pytest.mark.parametrize("workspace", list(_HASH_SOURCE_WORKSPACES))
@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_root_source_with_hash_keeps_its_written_form(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, workspace: str
) -> None:
    """Regression (P8-16, edge-source-written-form): binding never cuts the
    '<file>:root' source of a file whose path holds '#' at that '#'; every
    command shows what its twin, with '+' in place of '#', shows."""
    outputs = {}
    for h in ("#", "+"):
        root = tmp_path / ("hash" if h == "#" else "plus")
        for name, text in _HASH_SOURCE_WORKSPACES[workspace].items():
            path = root / "ws" / name.format(h=h)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        outputs[h] = [
            (proc.returncode, proc.stdout, proc.stderr)
            for proc in (run("ws", *command, cwd=root) for command in _HASH_SOURCE_COMMANDS)
        ]
    twin = [(code, out.replace("+", "#"), err) for code, out, err in outputs["+"]]
    assert outputs["#"] == twin
    edges = outputs["#"][0][1]
    assert "b.md:root" not in edges.replace("a#b.md:root", "")
    assert "y/d.md:root" not in edges.replace("a#y/d.md:root", "").replace("b#y/d.md:root", "")
    if workspace == "f6-provenance":
        assert "edge:ws/x/a#b.md:root" in outputs["#"][7][1]


_SOURCE_PARSER = '''\
from types import SimpleNamespace

from prosedag.ir import NodeAttr

def parse(doc_path, config=None):
    return SimpleNamespace(
        nodes={"@claim:a", "@claim:b"},
        edges=[
            ("f.md#@claim:zz", "@claim:a", "supports"),
            ("g.md#@claim:b", "@claim:a", "supports"),
            ("@B", "@claim:a", "refutes"),
            ("x#y#z.md:root", "@claim:a", "supports"),
            ("u#v.md:root", "@claim:a", "supports"),
            ("@claim:a", "h.md#@B", "supports"),
        ],
        attrs={"@claim:b": NodeAttr(aliases=["@B"])},
        refs={},
        cross_edges=[],
    )
'''


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_plugin_edge_source_binds_only_to_a_declared_node(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P8-16, edge-source-written-form): a plugin parser's source binds
    when it names a declared node (whole, qualified or an alias); any other keeps
    its written form; its targets bind as before."""
    (tmp_path / "srcparser.py").write_text(_SOURCE_PARSER, encoding="utf-8")
    (tmp_path / "a.md").write_text("x\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = run("a.md", "--parser", "srcparser", "export", "--format", "json", cwd=tmp_path, env=env)
    assert proc.returncode == 0, proc.stderr
    edges = [(e[0], e[1]) for e in json.loads(proc.stdout)["edges"]]
    assert edges == [
        ("f.md#@claim:zz", "@claim:a"),
        ("@claim:b", "@claim:a"),
        ("@claim:b", "@claim:a"),
        ("x#y#z.md:root", "@claim:a"),
        ("u#v.md:root", "@claim:a"),
        ("@claim:a", "@claim:b"),
    ]
    proc = run("a.md", "--parser", "srcparser", "edges", cwd=tmp_path, env=env)
    sources = [line.split()[0] for line in proc.stdout.splitlines()[2:]]
    assert sources == [
        "f.md#@claim:zz", "@claim:b", "@claim:b", "x#y#z.md:root", "u#v.md:root", "@claim:a"
    ]


def test_bind_targets_keeps_an_undeclared_source_whole() -> None:
    """Regression (P8-16, edge-source-written-form): bind_targets binds a source
    only when it names a declared node, and stays a fixed point."""
    ir = GraphIR(
        nodes={"@claim:a", "@claim:b"},
        edges=[
            ("f.md#@claim:zz", "@claim:a", "r"),
            (" g.md#@claim:b", "@claim:a", "r"),
            ("@B", "@claim:a", "s"),
            ("u#v.md:root", "@claim:a", "r"),
            ("a#y/d.md:root", "@claim:a", "r"),
            ("b#y/d.md:root", "@claim:a", "r"),
            ("@claim:a", "h.md#@B", "r"),
        ],
        attrs={"@claim:b": NodeAttr(aliases=["@B"], source_file="b.md")},
        cross_edges=[("u#v.md:root ", "@claim:a", "r")],
    )
    once = bind_targets(ir)
    assert once.edges == [
        ("f.md#@claim:zz", "@claim:a", "r"),
        ("@claim:b", "@claim:a", "r"),
        ("@claim:b", "@claim:a", "s"),
        ("u#v.md:root", "@claim:a", "r"),
        ("a#y/d.md:root", "@claim:a", "r"),
        ("b#y/d.md:root", "@claim:a", "r"),
        ("@claim:a", "@claim:b", "r"),
    ]
    assert once.cross_edges == [("u#v.md:root", "@claim:a", "r")]
    twice = bind_targets(once)
    assert (twice.edges, twice.cross_edges) == (once.edges, once.cross_edges)


_HASH_PARSER = '''\
from types import SimpleNamespace

def parse(doc_path, config=None):
    return SimpleNamespace(
        nodes={"spec#intro", "spec#design"},
        edges=[("spec#intro", "spec#design", "supports"), ("spec#design", "spec#intro", "supports")],
        attrs={},
        refs={},
        cross_edges=[],
    )
'''


def _duck_ir(**fields: Any) -> Any:
    """A third-party IR object with no cross_edges field (cross-edges-ir: optional)."""
    from types import SimpleNamespace

    return SimpleNamespace(**{"attrs": {}, "refs": {}, **fields})


def test_ir_without_cross_edges_works_in_library() -> None:
    """Regression (R: Third-party parsers): merge, bind, validate and build accept it."""
    a = _duck_ir(nodes={"a", "b"}, edges=[("a", "b", "supports"), ("ghost", "b", "x")])
    b = _duck_ir(nodes={"c"}, edges=[("c", "f.md#a", "supports")])
    for ir in (a, merge([a, b])):
        assert validate_workspace(ir).orphan_cross_edges == []
        assert bind_targets(ir).cross_edges == []
        assert "b" in build(ir).nodes
    assert bind_targets(merge([a, b])).edges[-1] == ("c", "a", "supports")


def test_ir_with_only_nodes_and_edges_works_in_library() -> None:
    """Regression (P3-20): attrs and refs are optional, as the ir.py docstring says."""
    from types import SimpleNamespace

    def minimal(**fields: Any) -> Any:
        return SimpleNamespace(**fields)

    a = minimal(nodes={"a", "b"}, edges=[("a", "b", "supports"), ("ghost", "b", "x")])
    b = minimal(nodes={"c"}, edges=[("c", "f.md#a", "supports")])
    for ir in (a, merge([a, b])):
        assert validate_workspace(ir).orphan_edges == [("ghost", "b", "x")]
        assert bind_targets(ir).refs == {} and bind_targets(ir).attrs == {}
        assert {"a", "b"} <= set(build(ir).nodes)
    assert merge([a, b]).edges == a.edges + b.edges
    assert bind_targets(merge([a, b])).edges[-1] == ("c", "a", "supports")


_MINIMAL_PARSER = '''\
from types import SimpleNamespace

def parse(doc_path, config=None):
    stem = doc_path.rsplit("/", 1)[-1].split(".")[0]
    return SimpleNamespace(nodes={stem, stem + "-2"}, edges=[(stem, stem + "-2", "supports")])
'''


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("layout", ["single", "workspace"])
@pytest.mark.parametrize("command", [["check"], ["edges"], ["refs"], ["export"]])
def test_cli_accepts_ir_with_only_nodes_and_edges(
    run: Callable[..., subprocess.CompletedProcess[str]],
    layout: str,
    command: list[str],
    tmp_path: Path,
) -> None:
    """Regression (P3-20): a parser whose IR has no attrs or refs runs through the CLI."""
    (tmp_path / "minparser.py").write_text(_MINIMAL_PARSER, encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in ("a", "b"):
        (docs / f"{name}.md").write_text("x\n", encoding="utf-8")
    target = docs if layout == "workspace" else docs / "a.md"
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = run(str(target), "--parser", "minparser", *command, env=env)
    assert "Traceback" not in proc.stderr, proc.stderr
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_alias_collision_names_each_site_once() -> None:
    """R: Third-party parsers: an alias key that overwrote a declared ID's attr is not its first site."""
    x = NodeAttr(topic="X", aliases=["y"], line=7, source_file="x.md")
    ir = GraphIR(nodes={"x", "y"}, attrs={"x": x, "y": x})
    for run in (build_resolver, lambda ir: merge([ir])):
        with pytest.raises(DuplicateNodeError) as exc:
            run(ir)
        assert str(exc.value).count("'X' (x.md:7)") == 1, exc.value
        assert "<unknown>" in str(exc.value)


_DUCK_PARSER = '''\
from types import SimpleNamespace

def parse(doc_path, config=None):
    stem = doc_path.rsplit("/", 1)[-1].split(".")[0]
    return SimpleNamespace(
        nodes={stem, stem + "-2"},
        edges=[(stem, stem + "-2", "supports")],
        attrs={},
        refs={},
    )
'''


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("layout", ["file", "workspace"])
@pytest.mark.parametrize(
    "command", [["check", "--json"], ["check"], ["edges"], ["export", "--format", "json"]],
    ids=" ".join,
)
def test_cli_accepts_ir_without_cross_edges(
    run: Callable[..., subprocess.CompletedProcess[str]],
    layout: str,
    command: list[str],
    tmp_path: Path,
) -> None:
    """R: Third-party parsers: a parser whose IR has no cross_edges runs through the CLI."""
    (tmp_path / "duckparser.py").write_text(_DUCK_PARSER, encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in ("a", "b"):
        (docs / f"{name}.md").write_text("x\n", encoding="utf-8")
    target = docs if layout == "workspace" else docs / "a.md"
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = run(str(target), "--parser", "duckparser", *command, env=env)
    assert "Traceback" not in proc.stderr, proc.stderr
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "a-2" in proc.stdout or command[0] == "check", proc.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_cli_binds_hash_node_ids_whole(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """hash-in-node-ids through the CLI: edges stay on the declared IDs, the cycle is found."""
    (tmp_path / "hashparser.py").write_text(_HASH_PARSER, encoding="utf-8")
    doc = tmp_path / "t.adoc"
    doc.write_text("x\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = run(str(doc), "--parser", "hashparser", "check", "--json", env=env)
    report = json.loads(proc.stdout)
    assert proc.returncode == 1
    assert report["orphan_edges"] == [] and report["dangling_edges"] == []
    assert report["cycles"] == [["spec#design", "spec#intro"], ["spec#intro", "spec#design"]]
    edges = run(str(doc), "--parser", "hashparser", "edges", env=env)
    assert "spec#intro" in edges.stdout and " intro\n" not in edges.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("layout", ["cross-file", "in-file", "uncited"])
def test_ambiguous_alias_citation_fails_check(
    run: Callable[..., subprocess.CompletedProcess[str]], layout: str, tmp_path: Path
) -> None:
    """H4 item 8: citing an alias two nodes declare is E_AMBIGUOUS_TARGET, exit 1."""
    one = "**Claim (One) [@DUP]:** one.\n\n"
    two = "**Claim (Two) [@DUP]:** two. [-> @claim:one (supports)]\n"
    cite = "" if layout == "uncited" else "**Claim (Three):** three. [-> @DUP (supports)]\n\n"
    if layout == "cross-file":
        (tmp_path / "a.md").write_text(f"# A\n\n{one}{cite}", encoding="utf-8")
        (tmp_path / "b.md").write_text(f"# B\n\n{two}", encoding="utf-8")
    else:
        (tmp_path / "a.md").write_text(f"# A\n\n{one}{cite}{two}", encoding="utf-8")
    proc = run(str(tmp_path), "check", "--json")
    report = json.loads(proc.stdout)
    ambiguous = [f for f in report["findings"] if f["code"] == "E_AMBIGUOUS_TARGET"]
    if layout == "uncited":
        assert proc.returncode == 0, proc.stdout
        assert ambiguous == []
        return
    assert proc.returncode == 1
    assert ambiguous == [
        {
            "code": "E_AMBIGUOUS_TARGET",
            "category": "ambiguous_targets",
            "message": "Alias '@DUP' is declared by 2 nodes: @claim:one, @claim:two",
            "target": "@DUP",
            "candidates": ["@claim:one", "@claim:two"],
        }
    ]
    assert report["ambiguous_targets"] == {"@DUP": ["@claim:one", "@claim:two"]}
    assert report["dangling_edges"] == [] and report["dangling_refs"] == {}
    # Bound to neither declaration.
    edges = run(str(tmp_path), "edges").stdout
    assert "@claim:three" in edges
    assert "@claim:three                       --(supports)--> @claim:" not in edges


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["ancestors", "@NOPE"], None),  # phantom endpoint of a dangling edge
        (["descendants", "@NOPE"], None),
        (["ancestors", "@claim:gamma"], "Ancestors of @claim:gamma: none"),
        (
            ["descendants", "a.md#@claim:gamma"],
            "Descendants of a.md#@claim:gamma: ['@NOPE']",
        ),
        (["descendants", "b.md#@claim:gamma"], None),  # wrong file
    ],
)
def test_query_argument_resolves_to_declared_node(
    run: Callable[..., subprocess.CompletedProcess[str]],
    argv: list[str],
    expected: str | None,
    tmp_path: Path,
) -> None:
    """Regression (H9c): query arguments go through the workspace resolver."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (Gamma):** g. [-> @NOPE (supports)]\n", encoding="utf-8"
    )
    proc = run(str(tmp_path), *argv)
    if expected is None:
        assert proc.returncode == 1
        assert "not found" in proc.stderr
    else:
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == expected


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("doc", "message"),
    [
        (
            "# Doc\n\nRoot cites. [-> @claim:x (supports)]\n\n**Claim (X):** x.\n",
            "Typed edge 'supports' has no source node",
        ),
        (
            "# Doc\n\n**Claim (X):** x.\n\n# Appendix\n\n> [edge: supports] -> @claim:x\n",
            "Cross-boundary edge 'supports' has no source node",
        ),
        (
            "# Doc\n\n> [edge: supports] -> @claim:x\n\n**Claim (X):** x.\n",
            "Cross-boundary edge 'supports' has no source node",
        ),
        (
            "# Doc\n\n## Notes [-> @claim:x (supports)]\n\n**Claim (X):** x.\n",
            "Typed edge 'supports' has no source node",
        ),
    ],
    ids=[
        "root-citation",
        "cross-edge-after-untyped-heading",
        "cross-edge-before-any-node",
        "citation-in-untyped-heading",  # P2-7 decision (d), heading-typed-citation
    ],
)
def test_sourceless_edge_is_orphan_edge(
    run: Callable[..., subprocess.CompletedProcess[str]],
    doc: str,
    message: str,
    tmp_path: Path,
) -> None:
    """Regression (D5, EC1 [root-level-citation], H12e): E_ORPHAN_EDGE, exit 1, the spec message per form."""
    path = tmp_path / "t.md"
    path.write_text(doc, encoding="utf-8")
    proc = run(str(path), "check", "--json")
    report = json.loads(proc.stdout)
    assert proc.returncode == 1
    assert report["dangling_edges"] == []
    assert report["orphan_edges"] == [[f"{path}:root", "@claim:x", "supports"]]
    assert report["findings"] == [
        {
            "code": "E_ORPHAN_EDGE",
            "category": "orphan_edges",
            "message": message,
            "source": f"{path}:root",
            "target": "@claim:x",
            "relation": "supports",
        }
    ]
    text = run(str(path), "check")
    assert text.returncode == 1
    assert "Orphan edges:  [FAIL] 1" in text.stdout
    assert message in text.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            "- **Claim (A):** a.\n\n> [edge: supports] -> @claim:x\n",
            "Cross-boundary edge 'supports' has no source node",
        ),
        (
            "- **Claim (A):** a.\n\nRoot prose cites [-> @claim:x (supports)]\n",
            "Typed edge 'supports' has no source node",
        ),
        (
            "- **Claim (A):** a.\n- ## Appendix\n\n  > [edge: supports] -> @claim:x\n",
            "Cross-boundary edge 'supports' has no source node",
        ),
        (
            "- **Goal (P):** p.\n  ## Notes\n  Cites [-> @claim:x (supports)]\n",
            "Typed edge 'supports' has no source node",
        ),
    ],
    ids=[
        "cross-edge-after-closed-item",
        "citation-after-closed-item",
        "cross-edge-after-heading-in-sibling-item",
        "citation-after-heading-in-own-item",
    ],
)
def test_no_source_fallback_to_closed_item(
    run: Callable[..., subprocess.CompletedProcess[str]],
    body: str,
    message: str,
    tmp_path: Path,
) -> None:
    """Regression (fallback-scope, both runners): a citation the item no longer encloses is E_ORPHAN_EDGE."""
    path = tmp_path / "t.md"
    path.write_text(f"# Doc\n\n{body}\n**Claim (X):** x.\n", encoding="utf-8")
    proc = run(str(path), "check", "--json")
    report = json.loads(proc.stdout)
    assert proc.returncode == 1
    assert report["orphan_edges"] == [[f"{path}:root", "@claim:x", "supports"]]
    assert [f["message"] for f in report["findings"] if f["code"] == "E_ORPHAN_EDGE"] == [message]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("layout", ["file", "workspace"])
@pytest.mark.parametrize("order", ["citation-first", "block-first"])
def test_orphan_edge_written_in_both_forms_is_one_cross_boundary_edge(
    run: Callable[..., subprocess.CompletedProcess[str]],
    layout: str,
    order: str,
    tmp_path: Path,
) -> None:
    """edge-set (H12e, H13 MINOR): one triple, one finding, labelled by the F6 copy, in both modes."""
    cite, block = "Root cites. [-> @claim:x (supports)]", "> [edge: supports] -> @claim:x"
    first, second = (cite, block) if order == "citation-first" else (block, cite)
    path = tmp_path / "t.md"
    path.write_text(f"# Doc\n\n{first}\n\n{second}\n\n**Claim (X):** x.\n", encoding="utf-8")
    report = json.loads(run(str(tmp_path if layout == "workspace" else path), "check", "--json").stdout)
    assert [f["message"] for f in report["findings"]] == [
        "Cross-boundary edge 'supports' has no source node"
    ]
    assert report["edges"] == 1


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("layout", ["file", "workspace"])
def test_edges_are_a_set_after_binding(
    run: Callable[..., subprocess.CompletedProcess[str]], layout: str, tmp_path: Path
) -> None:
    """Regression (decision edge-set): an alias and a canonical citation give one edge."""
    a = "**Claim (A):** a. [-> @BB (supports)] [-> b.md#@claim:b (supports)] [-> @claim:b (supports)]"
    b = "**Claim (B) [@BB]:** b."
    if layout == "file":
        (tmp_path / "b.md").write_text(f"# B\n\n{a}\n\n{b}\n", encoding="utf-8")
    else:
        (tmp_path / "a.md").write_text(f"# A\n\n{a}\n", encoding="utf-8")
        (tmp_path / "b.md").write_text(f"# B\n\n{b}\n", encoding="utf-8")
    target = tmp_path if layout == "workspace" else tmp_path / "b.md"
    edges = run(str(target), "edges").stdout.splitlines()[2:]
    assert edges == [f"{'@claim:a':<35} --(supports)--> @claim:b"]
    report = json.loads(run(str(target), "check", "--json").stdout)
    assert (report["edges"], report["findings"]) == (1, [])
    exported = json.loads(run(str(target), "export", "--format", "json").stdout)
    assert exported["edges"] == [["@claim:a", "@claim:b", "supports"]]


def test_bound_cross_edges_stay_a_subset_of_edges(tmp_path: Path) -> None:
    """edge-set: two identical F6 blocks are one edge and one cross edge, in both modes."""
    doc = tmp_path / "t.md"
    doc.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n> [edge: supports] -> @claim:b\n\n"
        "> [edge: supports] -> @claim:b\n\n**Claim (B):** b.\n",
        encoding="utf-8",
    )
    for ir in (parse(str(doc)), merge([parse(str(doc))])):
        assert len(ir.cross_edges) == 2 and len(ir.edges) >= 2
        bound = bind_targets(ir)
        assert bound.cross_edges == [("@claim:a", "@claim:b", "supports")]
        assert set(bound.cross_edges) <= set(bound.edges)
        assert len(bound.edges) == len(set(bound.edges))


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    "target",
    ["storage.md#@DEC-01", "storage.md#@decision:storage-engine-choice"],
    ids=["alias", "canonical"],
)
def test_file_qualified_parent_citation_supersedes_containment(
    run: Callable[..., subprocess.CompletedProcess[str]], target: str, tmp_path: Path
) -> None:
    """Regression (H12d, S9 [supersession]): a file-qualified citation of the parent is explicit."""
    path = tmp_path / "storage.md"
    path.write_text(
        "# Storage\n\n**Decision (Storage Engine Choice) [@DEC-01]:** We select LMDB.\n\n"
        "* **Risk (Virtual Memory Exhaustion):** big alloc.\n"
        f"  [-> {target} (threatens)]\n",
        encoding="utf-8",
    )
    proc = run(str(path), "check", "--json")
    report = json.loads(proc.stdout)
    assert proc.returncode == 0, proc.stdout
    assert (report["nodes"], report["edges"], report["cycles"]) == (2, 1, None)
    edges = [line.split() for line in run(str(path), "edges").stdout.splitlines()]
    assert [
        "@risk:virtual-memory-exhaustion",
        "--(threatens)-->",
        "@decision:storage-engine-choice",
    ] in edges


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    "argv",
    [["chain", "foo"], [], ["ancestors"]],
    ids=["unrecognized-argument", "no-command", "missing-node-id"],
)
def test_usage_error_exits_2(
    run: Callable[..., subprocess.CompletedProcess[str]], argv: list[str], tmp_path: Path
) -> None:
    """Regression (H12c): argparse usage errors exit 2, as the manifest says."""
    (tmp_path / "a.md").write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")
    proc = run(str(tmp_path), *argv)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "usage:" in proc.stderr
    schema = json.loads(run("--schema").stdout)
    assert any("2 = usage error (argparse" in note for note in schema["notes"])


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_schema_pins_the_lint_wording(run: Callable[..., subprocess.CompletedProcess[str]]) -> None:
    """Regression (P4-53): the P4-15 W_MALFORMED_EDGE clause and the P4-41 label removal."""
    proc = run("--schema")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Design-B" not in proc.stdout
    schema = json.loads(proc.stdout)
    (lint,) = [c for c in schema["commands"] if c["name"] == "lint"]
    desc = lint["description"]
    clause = desc[desc.index("W_MALFORMED_EDGE") : desc.index("W_UNKNOWN_QUALIFIER")]
    assert "heading" in clause, clause
    assert "list item inside a blockquote" in clause, clause


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_closing_nested_list_edge_reaches_the_cli(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (H10a, both runners): the outer item's edge to a later sibling."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n- **Goal (P):** p.\n  - **Claim (A):** a.\n    - **Claim (B):** b.\n"
        "  - **Claim (W):** w. [-> @claim:b (refines)]\n",
        encoding="utf-8",
    )
    proc = run(str(path), "edges")
    edges = [line.split() for line in proc.stdout.splitlines()]
    assert ["@goal:p", "--(supported_by)-->", "@claim:w"] in edges


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_heading_opening_item_edges_reach_the_cli(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (H10b, both runners): a heading-led item is scoped under its parent."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n- **Goal (P):** p.\n  - ## **Claim (X):** x.\n  - **Claim (W):** w.\n\n"
        "**Claim (Y):** y. [-> @goal:p (supports)]\n",
        encoding="utf-8",
    )
    edges = [line.split() for line in run(str(path), "edges").stdout.splitlines()]
    assert ["@goal:p", "--(supported_by)-->", "@claim:x"] in edges
    assert ["@goal:p", "--(supported_by)-->", "@claim:w"] in edges
    assert not any(e[0] == "@claim:x" and e[2] == "@claim:w" for e in edges)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_heading_in_item_cut_ends_with_its_item_in_cli(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-24, item-heading-cut, both runners): the enclosing lead and item
    keep their later siblings and text after a nested item holding an untyped heading.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Goal (L):** l.\n\n- **Goal (P):** p.\n  - **Claim (A):** a.\n    ## Notes\n"
        "  - **Claim (B):** b.\n\n  P prose [-> @claim:x (supports)]\n"
        "- **Claim (C):** c.\n  ## Notes\n- **Claim (D):** d.\n\n**Claim (X):** x.\n",
        encoding="utf-8",
    )
    edges = [line.split() for line in run(str(path), "edges").stdout.splitlines()]
    assert ["@goal:p", "--(supported_by)-->", "@claim:b"] in edges
    assert ["@goal:p", "--(supports)-->", "@claim:x"] in edges
    assert ["@goal:l", "--(supported_by)-->", "@claim:d"] in edges
    proc = run(str(path), "check")
    assert proc.returncode == 0, proc.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_unicode_arrow_edge_block_is_an_edge_and_lints_clean(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (H11, both runners): a `→` F6 [cross-boundary-edge] block gives the edge; lint is clean."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [edge: supports] → @claim:a\n",
        encoding="utf-8",
    )
    edges = [line.split() for line in run(str(path), "edges").stdout.splitlines()]
    assert ["@claim:b", "--(supports)-->", "@claim:a"] in edges
    lint = run(str(path), "lint")
    assert lint.returncode == 0, lint.stdout
    assert "0 warnings." in lint.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_heading_citation_cycle_fails_check(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (H14b, both runners): a citation in a list-led heading closes a cycle."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n- **Claim (Y):** y. [-> @claim:x (supports)]\n"
        "- ## **Claim (X):** x. [-> @claim:y (supports)]\n",
        encoding="utf-8",
    )
    proc = run(str(path), "check")
    assert proc.returncode == 1, proc.stdout
    assert any("Cycles:" in ln and "[FAIL]" in ln for ln in proc.stdout.splitlines())


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_valid_edge_line_beside_prose_closes_cycle(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P2-2, both runners): a F6 [cross-boundary-edge] line in a mixed paragraph counts.

    Spec S7 [edge-block-grammar] matches CrossEdgeBlock per line, so the edge line closes the A-B cycle;
    the prose line is flagged by the linter, not dropped silently.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a. [-> @claim:b (supports)]\n\n"
        "**Claim (B):** b.\n\n> [edge: supports] -> @claim:a\n> (see appendix)\n",
        encoding="utf-8",
    )
    proc = run(str(path), "check")
    assert proc.returncode == 1, proc.stdout
    assert any("Cycles:" in ln and "[FAIL]" in ln for ln in proc.stdout.splitlines())
    lint = run(str(path), "lint")
    assert "[W_MALFORMED_EDGE]" in lint.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_malformed_edge_line_after_valid_one_is_reported_at_its_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P2-3, P2-7, both runners): W_MALFORMED_EDGE names the offending line.

    The malformed line follows a valid one in the same blockquote paragraph, so the
    paragraph starts one line earlier.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [edge: supports] -> @claim:a\n> [edge: supports] => @claim:a\n",
        encoding="utf-8",
    )
    lint = run(str(path), "lint")
    assert f"{path}:8 [W_MALFORMED_EDGE]" in lint.stdout, lint.stdout
    assert f"{path}:7 " not in lint.stdout, lint.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_unquoted_spaced_path_after_valid_edge_line_is_reported_at_its_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-33, both runners): W_UNQUOTED_PATH_WITH_SPACES names its own line.

    The spaced-path edge line is the blockquote's second line, not its first.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> [edge: supports] -> @claim:a\n"
        "> [edge: implements] -> specs/core systems/storage.md#@req:audit\n",
        encoding="utf-8",
    )
    lint = run(str(path), "lint")
    assert f"{path}:8 [W_UNQUOTED_PATH_WITH_SPACES]" in lint.stdout, lint.stdout
    assert f"{path}:7 " not in lint.stdout, lint.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_emphasis_header_cases_through_the_cli(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P4-24, emphasis-header, both runners): the whole W_EMPHASIS_HEADER
    case table (tests/test_linter.py) as one document: each warning's code, line,
    quote, shape and suggestion, one output line each; comments lint no warning."""
    text, flagged = emphasis_header_doc()
    path = tmp_path / "t.md"
    path.write_text(text, encoding="utf-8")
    lines = run(str(path), "lint").stdout.splitlines()
    assert lines[len(flagged) :] == ["", f"{len(flagged)} warning(s)."], lines
    for out, (line, case) in zip(lines, flagged, strict=False):
        prefix = f"{path}:{line} [W_EMPHASIS_HEADER] "
        assert out.startswith(prefix), (out, prefix)
        check_emphasis_message(out[len(prefix) :], case)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_emphasis_header_suggestion_keeps_escapes_through_the_cli(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P5-61, P5-58, both runners): the suggested Strong header keeps the backslashes."""
    path = tmp_path / "t.md"
    path.write_text("# D\n\n*Decision (a\\*b\\*c):* x.\n", encoding="utf-8")
    lines = run(str(path), "lint").stdout.splitlines()
    assert lines[1:] == ["", "1 warning(s)."], lines
    assert lines[0].startswith(f"{path}:3 [W_EMPHASIS_HEADER] "), lines
    assert lines[0].endswith(" Use '**Decision (a\\*b\\*c):**'."), lines


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_comment_holding_an_arrow_exports_no_edge_or_ref(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P5-62, both runners): an html-block comment and an inline comment
    holding an arrow give no edge and no ref."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "<!-- @claim:a [-> @claim:b (supports)] -->\n\n"
        "Text <!-- [-> @claim:b (supports)] --> here.\n",
        encoding="utf-8",
    )
    proc = run(str(path), "export", "--format", "json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    ir = json.loads(proc.stdout)
    assert sorted(ir["nodes"]) == ["@claim:a", "@claim:b"], ir["nodes"]
    assert ir["edges"] == []
    assert ir["refs"] == {}


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_one_letter_type_name_declares_and_lints(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P2-25, both runners): TypeName ::= [A-Z] [a-zA-Z0-9_-]*, in parser and linter."""
    config = tmp_path / "types.json"
    config.write_text('{"types": ["A", "Ab", "Claim"]}\n', encoding="utf-8")
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**A (x):** single.\n\n**Ab (y):** two.\n\n"
        "**Claim (B):** b [-> @a:x (supports)]\n\n*A (z):* emphasis.\n",
        encoding="utf-8",
    )
    proc = run("--config", str(config), str(path), "check", "--json")
    report = json.loads(proc.stdout)
    assert report["nodes"] == 3, proc.stdout
    assert not any(f["code"] == "E_TARGET_NOT_FOUND" for f in report["findings"])
    lint = run("--config", str(config), str(path), "lint").stdout
    assert [ln.split(" ")[0] for ln in lint.splitlines() if "[W_EMPHASIS_HEADER]" in ln] == [
        f"{path}:9"
    ], lint


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_list_item_declaration_past_fence_reports_its_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (local_docs/roadmap_notes.md "Line numbers", both runners): the
    declaration's own line.

    The item opens with a fenced block, so its declaration is three lines below the
    item; the duplicate-ID message names that line.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (X):** a.\n\n- ```\n  code\n  ```\n  **Claim (X):** b.\n",
        encoding="utf-8",
    )
    proc = run(str(path), "check")
    assert proc.returncode == 1, proc.stdout
    assert f"({path}:8)" in proc.stderr, proc.stderr


def _cli_edges(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, text: str
) -> list[list[str]]:
    """The edge rows of `edges` on a file holding text, each split into its words."""
    path = tmp_path / "t.md"
    path.write_text(text, encoding="utf-8")
    proc = run(str(path), "edges")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return [line.split() for line in proc.stdout.splitlines() if " --(" in line]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("brk", ["\n", "  \n", "\\\n"], ids=["softbreak", "hardbreak-spaces", "hardbreak-backslash"])
def test_citation_wrapped_after_its_comma_gives_both_edges(
    run: Callable[..., subprocess.CompletedProcess[str]], brk: str, tmp_path: Path
) -> None:
    """Regression (P5-29, S6 [citation-grammar]): a soft or hard break is a line feed in
    the prose stream, and CitationWs admits it, so a wrapped citation keeps its targets."""
    text = f"**Claim (A):** a.\n\n**Claim (B):** b.\n\n**Claim (S):** s. [-> @claim:a,{brk}@claim:b (supports)]\n"
    assert sorted(_cli_edges(run, tmp_path, text)) == [
        ["@claim:s", "--(supports)-->", "@claim:a"],
        ["@claim:s", "--(supports)-->", "@claim:b"],
    ]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_edge_form_may_lose_its_spaces_but_not_its_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P5-29, S7 [edge-block-grammar]): EdgeWs may be empty and admits no
    line break, so an edge split across two lines is none."""
    head = "**Claim (A):** a.\n\n**Claim (S):** s.\n\n"
    for line in ("> [edge: supports] -> @claim:a\n", "> [edge:supports]->@claim:a\n"):
        assert _cli_edges(run, tmp_path, head + line) == [["@claim:s", "--(supports)-->", "@claim:a"]], line
    for lines in ("> [edge: supports]\n> -> @claim:a\n", "> [edge: supports] ->\n> @claim:a\n"):
        assert _cli_edges(run, tmp_path, head + lines) == [], lines


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_a_tab_is_edge_and_citation_whitespace(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-65, S6 [citation-grammar], S7 [edge-block-grammar]): a tab counts
    as EdgeWs at each of its three places and as CitationWs after a target's comma."""
    head = "**Claim (A):** a.\n\n**Claim (B):** b.\n\n**Claim (S):** s."
    edge = head + "\n\n> [edge:\tsupports]\t->\t@claim:a\n"
    assert _cli_edges(run, tmp_path, edge) == [["@claim:s", "--(supports)-->", "@claim:a"]]
    citation = head + " [-> @claim:a,\t@claim:b (supports)]\n"
    assert sorted(_cli_edges(run, tmp_path, citation)) == [
        ["@claim:s", "--(supports)-->", "@claim:a"],
        ["@claim:s", "--(supports)-->", "@claim:b"],
    ]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    "item",
    ["-\n  **Claim (X):** b.", "1.\n   ## **Claim (X):** b."],
    ids=["bare-bullet-paragraph", "bare-ordered-heading"],
)
def test_bare_marker_item_declaration_reports_its_header_line(
    run: Callable[..., subprocess.CompletedProcess[str]], item: str, tmp_path: Path
) -> None:
    """Regression (P3-31, item-declaration-line, both runners): the header's line, not the marker's.

    The marker stands alone on line 5, the header is on line 6; the duplicate-ID
    message names line 6, as the linter does for the same header.
    """
    path = tmp_path / "t.md"
    path.write_text(f"# Doc\n\n**Claim (X):** a.\n\n{item}\n", encoding="utf-8")
    proc = run(str(path), "check")
    assert proc.returncode == 1, proc.stdout
    assert f"({path}:6)" in proc.stderr, proc.stderr


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_edge_line_outside_blockquote_gives_no_edge(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (edge-block-quote, both runners): F6 [cross-boundary-edge] needs the blockquote.

    In a plain paragraph and in a list item the line would close the A-B cycle; it
    gives no edge, and lint reports each line once.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n\n"
        "[edge: supports] -> @claim:a\n\n- [edge: refines] -> @claim:a\n",
        encoding="utf-8",
    )
    proc = run(str(path), "check")
    assert proc.returncode == 0, proc.stdout
    edges = run(str(path), "edges")
    assert "--(supports)--> @claim:a" not in edges.stdout
    assert "--(refines)--> @claim:a" not in edges.stdout
    lint = run(str(path), "lint")
    assert lint.stdout.count("[W_MALFORMED_EDGE]") == 2, lint.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_edge_line_in_heading_or_item_inside_blockquote_gives_no_edge(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-22, P3-28 blockquote-list-edge, both runners): only a blockquote paragraph is F6.

    A heading or a list item inside a blockquote gives no edge and lints
    W_MALFORMED_EDGE; a blockquote inside a list item stays an edge and lints clean.
    """
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n**Claim (B):** b.\n\n"
        "> ## [edge: supports] -> @claim:a\n\n> - [edge: refines] -> @claim:a\n",
        encoding="utf-8",
    )
    edges = run(str(path), "edges").stdout
    assert "--(supports)--> @claim:a" not in edges
    assert "--(refines)--> @claim:a" not in edges
    lint = run(str(path), "lint").stdout
    assert [ln.split(" ")[0] for ln in lint.splitlines() if "[W_MALFORMED_EDGE]" in ln] == [
        f"{path}:7",
        f"{path}:9",
    ], lint
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\n\n- **Claim (D):** d.\n\n  > [edge: supports] -> @claim:a\n",
        encoding="utf-8",
    )
    edges_lines = [ln.split() for ln in run(str(path), "edges").stdout.splitlines()]
    assert ["@claim:d", "--(supports)-->", "@claim:a"] in edges_lines
    assert "0 warnings." in run(str(path), "lint").stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_hard_break_in_header_declares_and_lints(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-29, both runners): a hard break in a header span reads as one space."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim\\\n(A):** a.\n\n**Decision  \n(auth)** no colon.\n", encoding="utf-8"
    )
    report = json.loads(run(str(path), "check", "--json").stdout)
    assert report["nodes"] == 1
    lint = run(str(path), "lint").stdout
    assert [ln.split(" ")[:2] for ln in lint.splitlines() if "[W_" in ln] == [
        [f"{path}:6", "[W_MISSING_COLON]"]
    ], lint


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_malformed_topic_declares_no_node_and_lints(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-35, topic-grammar, both runners): balanced, non-blank topics only."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Decision (c (d)):** v.\n\n**Decision ( ):** z.\n\n"
        "**Decision (a(b):** z.\n\n**Decisoin (a(b)** z.\n\n"
        "*Decision (a(b):* z.\n",
        encoding="utf-8",
    )
    report = json.loads(run(str(path), "export", "--format", "json").stdout)
    assert report["nodes"] == ["@decision:c-d"], report
    lint = run(str(path), "lint").stdout
    assert [ln.split(" ")[:2] for ln in lint.splitlines() if "[W_" in ln] == [
        [f"{path}:5", "[W_MALFORMED_HEADER]"],
        [f"{path}:7", "[W_MALFORMED_HEADER]"],
        [f"{path}:9", "[W_MISSING_COLON]"],
        [f"{path}:11", "[W_EMPHASIS_HEADER]"],
    ], lint


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_findings_carry_codes(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """D2: every finding of a failing category carries one stable spec code."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (A):** a. [-> @NOPE (supports)]\n\n"
        "> [edge: depends_on] -> b.md#@claim:missing\n\n"
        "**Claim (C):** c. [-> wrong.md#@claim:b (supports)] [-> b.md#@claim:gone]\n\n"
        "**Requirement [Bogus] (fast):** f. [-> @claim:a (supports)]\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text(
        "# B\n\n**Claim (B):** b. [-> @claim:a (supports)]\n", encoding="utf-8"
    )
    proc = run(str(tmp_path), "check", "--json", "--strict-qualifiers")
    report = json.loads(proc.stdout)
    assert proc.returncode == 1
    codes = sorted((f["category"], f["code"]) for f in report["findings"])
    assert codes == [
        ("dangling_edges", "E_TARGET_NOT_FOUND"),
        ("dangling_edges", "E_TARGET_NOT_FOUND_IN_FILE"),
        # The typed [-> @NOPE (supports)] is its dangling_edges finding only (T-15).
        ("dangling_refs", "E_TARGET_NOT_FOUND_IN_FILE"),
        # qualified-missing-file: wrong.md is not compiled, so EC6 item 1 wins.
        # One finding per typed citation, at its site (P4-1).
        ("provenance_mismatches", "E_FILE_NOT_FOUND"),
        ("unknown_qualifiers", "E_UNKNOWN_QUALIFIER"),
    ]
    assert len(report["unknown_qualifiers"]) == 1
    # Existing keys keep their shape (P7: adding keys only).
    assert len(report["dangling_edges"]) == 2
    assert len(report["provenance_mismatches"]) == 1


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("b_text", "expected"),
    [
        ("**Claim (B):** b [-> @claim:ghost (supports)].\n",
         [("dangling_edges", "E_TARGET_NOT_FOUND")]),
        ("**Claim (B):** b [-> a.md#@claim:ghost (supports)].\n",
         [("dangling_edges", "E_TARGET_NOT_FOUND_IN_FILE")]),
        ("**Claim (B):** b [-> nofile.md#@claim:ghost (supports)].\n",
         [("dangling_edges", "E_FILE_NOT_FOUND")]),
        # Typed twice in one bracket: one edge, one finding.
        ("**Claim (B):** b [-> @claim:ghost, @claim:ghost (supports)].\n",
         [("dangling_edges", "E_TARGET_NOT_FOUND")]),
        # An untyped clause beside the typed one is its own finding.
        ("**Claim (B):** b [-> @claim:ghost; @claim:ghost (supports)].\n",
         [("dangling_edges", "E_TARGET_NOT_FOUND"), ("dangling_refs", "E_TARGET_NOT_FOUND")]),
        # With no source node the typed citation is an orphan edge only (EC1).
        ("[-> @claim:ghost (supports)]\n\n**Claim (B):** b.\n",
         [("orphan_edges", "E_ORPHAN_EDGE")]),
        ("[-> @claim:ghost]\n\n**Claim (B):** b.\n",
         [("dangling_refs", "E_TARGET_NOT_FOUND")]),
    ],
    ids=["bare", "in-file", "no-file", "typed-twice", "typed-and-untyped", "root-typed", "root-untyped"],
)
def test_typed_miss_is_one_finding_in_a_workspace(
    run: Callable[..., subprocess.CompletedProcess[str]],
    b_text: str,
    expected: list[tuple[str, str]],
    tmp_path: Path,
) -> None:
    """Regression (T-15, local_docs/conformance/triage.md): in a workspace, a typed
    citation that binds to no node is one finding, as in a single file (section 7),
    not a second one under dangling_refs; the dangling_refs key still lists its site."""
    (tmp_path / "a.md").write_text("**Claim (A):** a [-> @claim:b (supports)].\n", encoding="utf-8")
    (tmp_path / "b.md").write_text(b_text, encoding="utf-8")
    proc = run(str(tmp_path), "check", "--json")
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    assert sorted((f["category"], f["code"]) for f in report["findings"]) == expected
    assert report["dangling_refs"]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_codes_cycles_and_isolated_nodes(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P2-9, d2-structural-codes): E_CYCLE and E_ORPHAN_NODE findings, in order."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (Z):** z.\n\n**Claim (A):** a. [-> @claim:b (supports)]\n\n"
        "**Claim (B):** b. [-> @claim:a (supports)]\n\n**Claim (M):** m.\n",
        encoding="utf-8",
    )
    proc = run(str(path), "check", "--json")
    report = json.loads(proc.stdout)
    assert proc.returncode == 1
    # The old keys stay.
    assert report["cycles"] == [["@claim:a", "@claim:b"], ["@claim:b", "@claim:a"]]
    assert report["orphans"] == ["@claim:m", "@claim:z"]
    assert report["findings"] == [
        {
            "code": "E_CYCLE",
            "category": "cycles",
            "message": "Cycle: @claim:a -> @claim:b -> @claim:a",
            "cycle": [["@claim:a", "@claim:b"], ["@claim:b", "@claim:a"]],
        },
        {
            "code": "E_ORPHAN_NODE",
            "category": "orphans",
            "message": "Node '@claim:m' has no incoming or outgoing edge",
            "node": "@claim:m",
        },
        {
            "code": "E_ORPHAN_NODE",
            "category": "orphans",
            "message": "Node '@claim:z' has no incoming or outgoing edge",
            "node": "@claim:z",
        },
    ]
    text = run(str(path), "check")
    assert text.returncode == 1
    assert "Orphans:       [FAIL] 2\n  @claim:m\n  @claim:z\n" in text.stdout
    assert "Cycles:        [FAIL]" in text.stdout


_TWO_CYCLES_AND_SELF_LOOP = (
    "# Doc\n\n**Claim (D):** d. [-> @claim:c (supports)]\n\n"
    "**Claim (C):** c. [-> @claim:d (supports)]\n\n"
    "**Claim (A):** a. [-> @claim:b (supports)]\n\n"
    "**Claim (B):** b. [-> @claim:a (supports)] [-> @claim:c (supports)]\n\n"
    "**Claim (E):** e. [-> @claim:a (supports)]\n\n> [edge: supports] -> @claim:e\n"
)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_one_cycle_finding_per_component(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-9, cycle-findings): one E_CYCLE per cyclic SCC, self-loop included, sorted."""
    path = tmp_path / "t.md"
    path.write_text(_TWO_CYCLES_AND_SELF_LOOP, encoding="utf-8")
    outputs = set()
    for seed in ("1", "2", "3"):
        proc = run(str(path), "check", "--json", env={"PYTHONHASHSEED": seed})
        assert proc.returncode == 1
        outputs.add(proc.stdout)
    assert len(outputs) == 1
    findings = [f for f in json.loads(outputs.pop())["findings"] if f["code"] == "E_CYCLE"]
    assert [f["message"] for f in findings] == [
        "Cycle: @claim:a -> @claim:b -> @claim:a",
        "Cycle: @claim:c -> @claim:d -> @claim:c",
        "Cycle: @claim:e -> @claim:e",
    ]
    assert findings[2]["cycle"] == [["@claim:e", "@claim:e"]]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_cycles_key_matches_cycle_finding(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-16): 'cycles', the E_CYCLE finding and the text show one cycle."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a. [-> @claim:c (supports)] [-> @claim:b (supports)]\n\n"
        "**Claim (B):** b. [-> @claim:a (supports)]\n\n"
        "**Claim (C):** c. [-> @claim:b (supports)]\n",
        encoding="utf-8",
    )
    expected = [["@claim:a", "@claim:b"], ["@claim:b", "@claim:a"]]
    for seed in ("1", "2", "3", "4"):
        report = json.loads(
            run(str(path), "check", "--json", env={"PYTHONHASHSEED": seed}).stdout
        )
        (finding,) = [f for f in report["findings"] if f["code"] == "E_CYCLE"]
        assert report["cycles"] == finding["cycle"] == expected
        text = run(str(path), "check", env={"PYTHONHASHSEED": seed}).stdout
        cycle = str([tuple(pair) for pair in expected])
        assert f"Cycles:        [FAIL] {cycle}\n" in text, text


_DFS_FINDS_OTHER_CYCLE = {
    # The P4-8 repro: DFS from @claim:a finds a -> c -> b -> a, not a -> b -> a.
    "longer-cycle": (
        "**Claim (A):** a. [-> @claim:c (supports)] [-> @claim:b (supports)]\n\n"
        "**Claim (B):** b. [-> @claim:a (supports)]\n\n"
        "**Claim (C):** c. [-> @claim:b (supports)]\n"
    ),
    # Two components: DFS from @claim:a reaches the c-d component first.
    "other-component": (
        "**Claim (A):** a. [-> @claim:c (supports)] [-> @claim:b (supports)]\n\n"
        "**Claim (B):** b. [-> @claim:a (supports)]\n\n"
        "**Claim (C):** c. [-> @claim:d (supports)]\n\n"
        "**Claim (D):** d. [-> @claim:c (supports)]\n"
    ),
    # A self-loop next to a 2-cycle: DFS from @claim:a reaches the self-loop first.
    "self-loop": (
        "**Claim (A):** a. [-> @claim:c (supports)] [-> @claim:b (supports)]\n\n"
        "**Claim (B):** b. [-> @claim:a (supports)]\n\n"
        "**Claim (C):** c.\n\n> [edge: supports] -> @claim:c\n"
    ),
}


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_cycles_command_prints_check_cycle(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P4-8, cycle-findings): `cycles` prints the first E_CYCLE finding's cycle."""
    paths = [INVALID_GRAPH]
    for name, text in _DFS_FINDS_OTHER_CYCLE.items():
        paths.append(tmp_path / f"{name}.md")
        paths[-1].write_text(f"# Doc\n\n{text}", encoding="utf-8")
    for path in paths:
        report = json.loads(run(str(path), "check", "--json").stdout)
        assert report["cycles"], path
        proc = run(str(path), "cycles")
        assert proc.returncode == 1
        expected = str([tuple(pair) for pair in report["cycles"]])
        assert proc.stdout == f"DAG: NO — {expected}\n", path
    proc = run(str(DEMO), "cycles")
    assert (proc.returncode, proc.stdout) == (0, "DAG: yes (0 cycles)\n")


def test_cyclic_components_merge_overlapping_cycles() -> None:
    """cycle-findings: overlapping cycles are one component; an acyclic graph has none."""
    ir = GraphIR(
        nodes={"a", "b", "c", "d"},
        edges=[("c", "a", "r"), ("a", "b", "r"), ("b", "c", "r"), ("b", "a", "r"), ("c", "d", "r")],
    )
    assert build(ir).cyclic_components() == [[("a", "b"), ("b", "a")]]
    assert build(GraphIR(nodes={"a", "b"}, edges=[("a", "b", "r")])).cyclic_components() == []


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_missing_file_target_is_file_not_found(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P2-8, check-missing-file): EC6 item 1 vs item 2."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (A):** a. [-> missing.md#@claim:x (implements)]\n"
        "[-> sub/b.md#@claim:gone] [-> nope.md#@claim:y]\n\n"
        "> [edge: depends_on] -> b.md#@claim:lost\n",
        encoding="utf-8",
    )
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.md").write_text(
        "# B\n\n**Claim (B):** b. [-> @claim:a (supports)]\n", encoding="utf-8"
    )
    proc = run(str(tmp_path), "check", "--json")
    assert proc.returncode == 1
    codes = sorted(
        (f["category"], f["target"], f["code"])
        for f in json.loads(proc.stdout)["findings"]
    )
    assert codes == [
        ("dangling_edges", "b.md#@claim:lost", "E_TARGET_NOT_FOUND_IN_FILE"),
        # The typed citation of missing.md is one finding, not a second under dangling_refs (T-15).
        ("dangling_edges", "missing.md#@claim:x", "E_FILE_NOT_FOUND"),
        ("dangling_refs", "nope.md#@claim:y", "E_FILE_NOT_FOUND"),
        ("dangling_refs", "sub/b.md#@claim:gone", "E_TARGET_NOT_FOUND_IN_FILE"),
    ]
    # Single-file mode: the document itself is the only compiled file.
    single = tmp_path / "sub" / "b.md"
    single.write_text(
        "# B\n\n**Claim (B):** b. [-> other.md#@claim:x (supports)]\n\n"
        "**Claim (C):** c. [-> b.md#@claim:none (supports)]\n",
        encoding="utf-8",
    )
    report = json.loads(run(str(single), "check", "--json").stdout)
    assert sorted((f["target"], f["code"]) for f in report["findings"]) == [
        ("b.md#@claim:none", "E_TARGET_NOT_FOUND_IN_FILE"),
        ("other.md#@claim:x", "E_FILE_NOT_FOUND"),
    ]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_missing_file_before_provenance(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-7, qualified-missing-file): EC6 item 1 comes before item 3."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (A):** a. [-> gone.md#@claim:b (supports)]\n\n"
        "**Claim (C):** c. [-> d.md#@claim:b (supports)]\n\n"
        "**Claim (E):** e. [-> d.md#@claim:none (supports)]\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text("# B\n\n**Claim (B):** b.\n", encoding="utf-8")
    (tmp_path / "d.md").write_text("# D\n\n**Claim (D):** d.\n", encoding="utf-8")
    proc = run(str(tmp_path), "check", "--json")
    assert proc.returncode == 1
    codes = sorted(
        (f["category"], f["location"], f["code"])
        for f in json.loads(proc.stdout)["findings"]
        if f["category"] == "provenance_mismatches"
    )
    assert codes == [
        ("provenance_mismatches", "@claim:a:3", "E_FILE_NOT_FOUND"),
        ("provenance_mismatches", "@claim:c:5", "E_PROVENANCE_MISMATCH"),
    ]
    dangling = [
        (f["target"], f["code"])
        for f in json.loads(proc.stdout)["findings"]
        if f["category"] == "dangling_edges"
    ]
    assert dangling == [("d.md#@claim:none", "E_TARGET_NOT_FOUND_IN_FILE")]
    # Single-file mode: the node is in the document, the qualifier names no compiled file.
    single = tmp_path / "b.md"
    single.write_text(
        "# B\n\n**Claim (B):** b.\n\n**Claim (F):** f. [-> x.md#@claim:b (supports)]\n",
        encoding="utf-8",
    )
    report = json.loads(run(str(single), "check", "--json").stdout)
    assert {f["code"] for f in report["findings"]} == {"E_FILE_NOT_FOUND"}


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_qualified_citation_written_twice_is_one_finding(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-15): no two byte-identical findings, workspace and single file."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (A):** a. [-> c.md#@claim:b (supports)] "
        "and again [-> c.md#@claim:b (supports)].\n\n**Claim (B):** b.\n",
        encoding="utf-8",
    )
    (tmp_path / "c.md").write_text("# C\n\n**Claim (C):** c. [-> @claim:a]\n", encoding="utf-8")
    for target in (tmp_path, tmp_path / "a.md"):
        report = json.loads(run(str(target), "check", "--json").stdout)
        findings = [json.dumps(f, sort_keys=True) for f in report["findings"]]
        assert len(findings) == len(set(findings)), findings
        locations = [
            f["location"]
            for f in report["findings"]
            if f["category"] == "provenance_mismatches"
        ]
        assert locations == ["@claim:a:3"]
        assert len(report["provenance_mismatches"]) == 1


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_typed_citation_provenance_is_one_finding(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P4-1): one finding per written target; an F6 block keeps its own."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Claim (A):** a. [-> c.md#@claim:b (supports)]\n\n"
        "> [edge: supports] -> c.md#@claim:b\n\n"
        "**Claim (D):** d. [-> c.md#@claim:b (supports)]\n\n"
        "> [edge: refines] -> c.md#@claim:b\n\n"
        "**Claim (E):** e. [-> gone.md#@claim:b (supports)]\n\n"
        "**Claim (F):** f. [-> c.md#@claim:b (supports)]\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text("# B\n\n**Claim (B):** b.\n", encoding="utf-8")
    (tmp_path / "c.md").write_text("# C\n\n**Claim (C):** c.\n", encoding="utf-8")
    proc = run(str(tmp_path), "check", "--json")
    assert proc.returncode == 1
    report = json.loads(proc.stdout)
    found = sorted(
        (f["location"], f["code"])
        for f in report["findings"]
        if f["category"] == "provenance_mismatches"
    )
    assert found == [
        ("@claim:a:3", "E_PROVENANCE_MISMATCH"),
        ("@claim:d:7", "E_PROVENANCE_MISMATCH"),
        ("@claim:e:11", "E_FILE_NOT_FOUND"),
        ("@claim:f:13", "E_PROVENANCE_MISMATCH"),
        ("edge:@claim:a", "E_PROVENANCE_MISMATCH"),
        ("edge:@claim:d", "E_PROVENANCE_MISMATCH"),
    ]
    assert len(report["provenance_mismatches"]) == 6
    text = run(str(tmp_path), "check").stdout
    assert "Provenance:    [FAIL] 6" in text, text


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_lint_unknown_relation_is_advisory(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (relation-vocabulary): W_UNKNOWN_RELATION; exit 1 only under --strict-lint."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Goal (G):** g.\n\n- **Claim (A):** a. [-> @claim:b (undermines)]\n"
        "- **Claim (B):** b. [-> @goal:g (supported_by)]\n\n"
        "> [edge: implements] -> @goal:g\n",
        encoding="utf-8",
    )
    proc = run(str(path), "lint", cwd=tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.count("[W_UNKNOWN_RELATION]") == 1
    assert f"{path}:5 [W_UNKNOWN_RELATION] Relation 'undermines'" in proc.stdout
    assert run(str(path), "lint", "--strict-lint", cwd=tmp_path).returncode == 1
    config = tmp_path / "rel.json"
    config.write_text('{"relations": ["undermines", "implements"]}', encoding="utf-8")
    clean = run(str(path), "--config", str(config), "lint", "--strict-lint", cwd=tmp_path)
    assert clean.returncode == 0, clean.stdout
    assert "0 warnings." in clean.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_citation_lines_are_their_own_not_the_paragraphs(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-34, both runners): refs, dangling_refs and relation warnings at the citation line."""
    path = tmp_path / "t.md"
    path.write_text(
        "# Doc\n\n**Claim (A):** a.\nThen `code\nspan` [-> @claim:gone (supports)] here.\n\n"
        "> [edge: supports] -> @claim:b\n> [edge: refutes] -> @claim:b\n\n"
        "**Claim (B):** b.\nLate [->@claim:a] and [-> @claim:a (bogus)].\n",
        encoding="utf-8",
    )
    assert "    line 5  ← @claim:a" in run(str(path), "refs").stdout
    ir = json.loads(run(str(path), "export", "--format", "json").stdout)
    assert ir["refs"]["@claim:gone"] == [[5, "@claim:a"]]
    report = json.loads(run(str(path), "check", "--json").stdout)
    assert report["dangling_refs"] == {"@claim:gone": [[5, "@claim:a"]]}
    config = tmp_path / "rel.json"
    config.write_text('{"relations": ["supports"]}', encoding="utf-8")
    lint = run(str(path), "--config", str(config), "lint", cwd=tmp_path).stdout
    for expected in (
        f"{path}:8 [W_UNKNOWN_RELATION] Relation 'refutes'",
        f"{path}:11 [W_UNKNOWN_RELATION] Relation 'bogus'",
        f"{path}:11 [W_UNSPACED_ARROW]",
    ):
        assert expected in lint, lint


# --- refs --json and check's citation count: where each citation resolves ---

_CITE_A = (
    "# A\n\nIntro cites [-> @claim:alpha-thesis].\n\n"
    "**Claim (Alpha thesis) [@ALPHA]:** Alpha. [-> @DUP]\n\n"
    "**Claim (One) [@DUP]:** one.\n\n"
    "**Claim (Two) [@DUP]:** two. [-> @ALPHA (supports)]\n"
)
_CITE_B = (
    "# B\n\n**Claim (Beta):** b [-> a.md#@claim:one] [-> a.md#@ALPHA] "
    "[-> b.md#@claim:one] [-> nofile.md#@claim:one] [-> @claim:two (supports)] "
    "[-> @claim:gone].\n"
)
_CITE_DECL_ALPHA = {"file": "a.md", "line": 5, "type": "Claim", "topic": "Alpha thesis"}
_CITE_DECL_ONE = {"file": "a.md", "line": 7, "type": "Claim", "topic": "One"}
_CITE_DECL_TWO = {"file": "a.md", "line": 9, "type": "Claim", "topic": "Two"}
# (file, line, source, target, resolved, declared), in refs --json order.
_CITE_EXPECTED = [
    # a root-level citation: the source is '<file>:root', the file is that file's
    ("a.md", 3, "a.md:root", "@claim:alpha-thesis", "@claim:alpha-thesis", _CITE_DECL_ALPHA),
    # an alias that two nodes declare resolves to nothing
    ("a.md", 5, "@claim:alpha-thesis", "@DUP", None, None),
    # an alias, in a typed citation
    ("a.md", 9, "@claim:two", "@ALPHA", "@claim:alpha-thesis", _CITE_DECL_ALPHA),
    # an unknown target
    ("b.md", 3, "@claim:beta", "@claim:gone", None, None),
    # a bare ID declared in another file
    ("b.md", 3, "@claim:beta", "@claim:two", "@claim:two", _CITE_DECL_TWO),
    # file.md#@alias, then file.md#@id
    ("b.md", 3, "@claim:beta", "a.md#@ALPHA", "@claim:alpha-thesis", _CITE_DECL_ALPHA),
    ("b.md", 3, "@claim:beta", "a.md#@claim:one", "@claim:one", _CITE_DECL_ONE),
    # a file part naming the wrong file, and one naming no compiled file
    ("b.md", 3, "@claim:beta", "b.md#@claim:one", None, None),
    ("b.md", 3, "@claim:beta", "nofile.md#@claim:one", None, None),
]


def _cite_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.md").write_text(_CITE_A, encoding="utf-8")
    (ws / "b.md").write_text(_CITE_B, encoding="utf-8")
    return ws


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_refs_json_resolves_each_citation_site(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """refs --json: one entry per site, ordered by file, line, source and target, each
    with the node its target resolves to by check's rule (alias, derived ID, file.md#@id,
    bare cross-file ID; None for an unknown target, an alias two nodes declare, a wrong
    file and a file not compiled); typed and untyped citations, and a root-level one."""
    ws = _cite_workspace(tmp_path)
    proc = run(".", "refs", "--json", cwd=ws)
    assert (proc.returncode, proc.stderr) == (0, "")
    assert proc.stdout.count("\n") == 1
    report = json.loads(proc.stdout)
    assert list(report) == ["sites", "resolved", "citations"]
    assert report["sites"] == len(_CITE_EXPECTED) == 9
    assert report["resolved"] == 5
    keys = ("file", "line", "source", "target", "resolved", "declared")
    assert [tuple(c[k] for k in keys) for c in report["citations"]] == _CITE_EXPECTED
    assert all(list(c) == list(keys) for c in report["citations"])


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_refs_json_single_file_untyped_unknown_target(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """refs --json over one file: an untyped citation of an unknown target is a site
    with resolved null; a file with no citation is {sites: 0, resolved: 0}."""
    doc = tmp_path / "t.md"
    doc.write_text("# D\n\n**Claim (A):** a [-> @claim:nope] [-> @claim:a].\n", encoding="utf-8")
    report = json.loads(run(str(doc), "refs", "--json").stdout)
    assert (report["sites"], report["resolved"]) == (2, 1)
    assert [(c["target"], c["resolved"], c["file"], c["line"]) for c in report["citations"]] == [
        ("@claim:a", "@claim:a", str(doc), 3),
        ("@claim:nope", None, str(doc), 3),
    ]
    assert report["citations"][1]["declared"] is None
    assert report["citations"][0]["declared"] == {
        "file": str(doc), "line": 3, "type": "Claim", "topic": "A",
    }
    empty = tmp_path / "e.md"
    empty.write_text("# D\n\n**Claim (A):** a.\n", encoding="utf-8")
    assert json.loads(run(str(empty), "refs", "--json").stdout) == {
        "sites": 0, "resolved": 0, "citations": [],
    }


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_refs_text_marks_a_target_that_binds_to_no_node(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """refs text is unchanged except that a target binding to no declared node ends in
    '  [unresolved]' (its row stays one line); a resolved one is unmarked."""
    ws = _cite_workspace(tmp_path)
    proc = run(".", "refs", cwd=ws)
    assert (proc.returncode, proc.stderr) == (0, "")
    rows = proc.stdout.splitlines()
    assert "@DUP  (1 citations)  [unresolved]" in rows
    assert "@claim:gone  (1 citations)  [unresolved]" in rows
    assert "@claim:alpha-thesis  (3 citations)" in rows
    assert "@claim:two  (1 citations)" in rows
    # a.md#@claim:one is good; b.md#@claim:one and nofile.md#@claim:one are not
    assert "@claim:one  (3 citations)  [2 unresolved]" in rows
    assert [r for r in rows if "[unresolved]" in r and not r.startswith("@")] == []
    assert sum("[unresolved]" in r for r in rows) == 2
    assert sum("unresolved]" in r for r in rows) == 3


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_refs_text_marks_a_site_naming_the_wrong_or_an_uncompiled_file(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression: a file-qualified citation naming the wrong file or a file not compiled
    folds into its node's refs row, so the row ends in '[N unresolved]' for the N sites
    refs --json gives resolved null; rows with no such site are unmarked. Workspace and
    single file, and a row mixing a good and a bad site."""
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.md").write_text(
        "# A\n\n**Claim (One):** First.\n\n"
        "**Claim (Two):** Second. [-> b.md#@claim:one (supports)]\n",
        encoding="utf-8",
    )
    (ws / "b.md").write_text(
        "# B\n\n**Claim (Three):** Third. [-> @claim:two (supports)]\n", encoding="utf-8"
    )
    proc = run(".", "refs", cwd=ws)
    assert (proc.returncode, proc.stderr) == (0, "")
    assert proc.stdout == (
        "@claim:one  (1 citations)  [1 unresolved]\n"
        "    line 5  ← @claim:two\n"
        "@claim:two  (1 citations)\n"
        "    line 3  ← @claim:three\n"
    )
    report = json.loads(run(".", "refs", "--json", cwd=ws).stdout)
    assert [(c["target"], c["resolved"]) for c in report["citations"]] == [
        ("b.md#@claim:one", None),
        ("@claim:two", "@claim:two"),
    ]

    doc = tmp_path / "t.md"
    doc.write_text(
        "# D\n\n**Claim (A):** a [-> @claim:b (supports)] [-> x.md#@claim:b (supports)] "
        "[-> t.md#@claim:b (supports)].\n\n**Claim (B):** b.\n",
        encoding="utf-8",
    )
    proc = run("t.md", "refs", cwd=tmp_path)
    assert proc.stdout == (
        "@claim:b  (3 citations)  [1 unresolved]\n"
        "    line 3  ← @claim:a\n"
        "    line 3  ← @claim:a\n"
        "    line 3  ← @claim:a\n"
    )
    report = json.loads(run("t.md", "refs", "--json", cwd=tmp_path).stdout)
    assert [c["resolved"] for c in report["citations"]].count(None) == 1


_SAME_LINE_PARSER = """\
from prosedag.ir import GraphIR, NodeAttr


def _attr(path):
    return NodeAttr(type="Claim", topic="T", lead_sentence="t.", source_file=path)


def parse(doc_path, config=None):
    attrs = {n: _attr(doc_path) for n in ("@claim:a", "@claim:t", "@claim:z")}
    # two sources cite one target on one line, the later source first
    refs = {"@claim:t": [(3, "@claim:z"), (3, "@claim:a")]}
    return GraphIR(set(attrs), [], attrs, refs, [])
"""


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_refs_json_orders_sites_sharing_file_line_and_target_by_source(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression: refs --json orders by file, line, source, target; two sites with one
    file, line and target and different sources, inserted in reverse, sort by source."""
    (tmp_path / "samelineparser.py").write_text(_SAME_LINE_PARSER, encoding="utf-8")
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "x.md").write_text("x\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = run("--parser", "samelineparser", "d", "refs", "--json", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stderr) == (0, "")
    report = json.loads(proc.stdout)
    assert [(c["line"], c["source"], c["target"]) for c in report["citations"]] == [
        (3, "@claim:a", "@claim:t"),
        (3, "@claim:z", "@claim:t"),
    ]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_counts_citations_without_failing(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """check --json gains citations {sites, resolved} after edges; the text gains
    'Citations:' after the Orphans block. Information only: a single file with an
    untyped citation of an unknown target still exits 0 with resolved < sites."""
    clean = tmp_path / "clean.md"
    clean.write_text("# D\n\n**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n",
                     encoding="utf-8")
    proc = run(str(clean), "check")
    assert (proc.returncode, proc.stderr) == (0, "")
    assert proc.stdout.splitlines()[:4] == [
        "=== Audit (2 nodes, 1 edges) ===",
        "Cycles:        [PASS] 0",
        "Orphans:       [PASS] 0",
        "Citations:     [INFO] 1 sites, 1 resolved (refs --json lists each)",
    ]
    report = json.loads(run(str(clean), "check", "--json").stdout)
    keys = list(report)
    assert report["citations"] == {"sites": 1, "resolved": 1}
    assert keys.index("citations") == keys.index("edges") + 1

    unknown = tmp_path / "unknown.md"
    unknown.write_text(
        "# D\n\n**Claim (A):** a [-> @claim:nope].\n\n**Claim (B):** b. [-> @claim:a (supports)]\n",
        encoding="utf-8",
    )
    proc = run(str(unknown), "check")
    assert (proc.returncode, proc.stderr) == (0, "")
    assert "Citations:     [INFO] 2 sites, 1 resolved (refs --json lists each)\n" in proc.stdout
    proc = run(str(unknown), "check", "--json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["citations"] == {"sites": 2, "resolved": 1}

    ws = _cite_workspace(tmp_path)
    proc = run(".", "check", cwd=ws)
    assert proc.returncode == 1  # other findings; the citation line is not one
    lines = proc.stdout.splitlines()
    # after the Orphans block (its IDs included), before the other findings
    assert lines[2:5] == [
        "Orphans:       [FAIL] 1",
        "  @claim:one",
        "Citations:     [INFO] 9 sites, 5 resolved (refs --json lists each)",
    ]
    report = json.loads(run(".", "check", "--json", cwd=ws).stdout)
    assert report["citations"] == {"sites": 9, "resolved": 5}
    assert not any("itation" in f["code"] for f in report["findings"])


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_citation_count_with_an_empty_parser(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """A parser that records no refs: 0 sites, 0 resolved, in text and --json."""
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "x.md").write_text("x\n", encoding="utf-8")
    proc = _empty_parser_run(run, tmp_path, "d", "check", "--json")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["citations"] == {"sites": 0, "resolved": 0}
    proc = _empty_parser_run(run, tmp_path, "d", "check")
    assert (proc.returncode, proc.stdout) == (0, _EMPTY_AUDIT), proc.stderr
    proc = _empty_parser_run(run, tmp_path, "d", "refs", "--json")
    assert json.loads(proc.stdout) == {"sites": 0, "resolved": 0, "citations": []}


def test_target_resolver_matches_resolve_target(tmp_path: Path) -> None:
    """target_resolver(ir)(t) == resolve_target(ir, t) for every target of the workspace
    above (and a few more), so check, ancestors and refs --json share one rule."""
    ws = _cite_workspace(tmp_path)
    c = compile_docs(ws / "a.md", ws / "b.md")
    resolve = target_resolver(c.ir)
    targets = [e[3] for e in _CITE_EXPECTED] + ["@claim:one", "", "@NOPE", "a.md#", "#@DUP"]
    assert [resolve(t) for t in targets[:9]] == [e[4] for e in _CITE_EXPECTED]
    for t in targets:
        assert resolve(t) == resolve_target(c.ir, t)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_config_without_relations_has_an_open_vocabulary(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P3-8 (relation-vocabulary-scope): a config file that omits 'relations' checks no
    relation; with no config the default list applies; a user list is never merged."""
    doc = "# Doc\n\n**Claim (A):** a. [-> @claim:b ({rel})]\n\n**Claim (B):** b.\n"
    for rel in ("frobnicates", "depends_on"):
        (tmp_path / f"{rel}.md").write_text(doc.format(rel=rel), encoding="utf-8")
    (tmp_path / "open.json").write_text('{"types": ["Claim"]}', encoding="utf-8")
    (tmp_path / "closed.json").write_text(
        '{"types": ["Claim"], "relations": ["supports"]}', encoding="utf-8"
    )

    def unknown(name: str, *config: str) -> int:
        proc = run(str(tmp_path / name), *config, "lint", cwd=tmp_path)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout.count("[W_UNKNOWN_RELATION]")

    assert unknown("frobnicates.md", "--config", str(tmp_path / "open.json")) == 0
    assert unknown("frobnicates.md") == 1
    assert unknown("depends_on.md") == 0
    assert unknown("depends_on.md", "--config", str(tmp_path / "closed.json")) == 1


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_config_setting_only_relations_keeps_packaged_types(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """P4-54 (config-defaults-source): a config that sets only 'relations' takes
    'types' and 'containment_defaults' from the packaged config."""
    doc = tmp_path / "t.md"
    doc.write_text(
        "**Goal (G):** g.\n\n- **Mitigation (M):** m.\n- **Question (Q):** q.\n",
        encoding="utf-8",
    )
    (tmp_path / "rel.json").write_text('{"relations": ["supports"]}', encoding="utf-8")
    packaged = run(str(doc), "edges", cwd=tmp_path)
    with_config = run(str(doc), "--config", str(tmp_path / "rel.json"), "edges", cwd=tmp_path)
    assert "@goal:g" in packaged.stdout and "@mitigation:m" in packaged.stdout
    assert "@question:q" not in packaged.stdout
    assert (with_config.returncode, with_config.stdout) == (0, packaged.stdout)


def test_load_config_keeps_relations_only_where_set() -> None:
    """P3-8: load_config() adds no 'relations' to a config dict or file that omits it."""
    from prosedag.parsers.markdown_parser import load_config

    assert "relations" not in load_config({"types": ["Claim"]})
    assert load_config({"relations": ["x"]})["relations"] == ["x"]
    assert "supports" in load_config()["relations"]


_SAMPLE_CONFIGS = {
    "adr.md": "adr_config.json",
    "adr_agent_transduction.md": "adr_agent_transduction_config.json",
    "argument.md": "argument_config.json",
    "db_migration.md": "db_migration_config.json",
    "invalid_graph.md": None,
    "policy_memo.md": "policy_memo_config.json",
    "postmortem.md": "postmortem_config.json",
    "recipe.md": "recipe_config.json",
    "safety_case.md": "safety_case_config.json",
    "annotated": None,
    "unannotated": None,
    "workspace": "workspace/graph_config.json",
}


def test_sample_config_table_covers_every_sample() -> None:
    samples = ROOT / "samples"
    shipped = {p.name for p in samples.glob("*.md")} | {p.name for p in samples.iterdir() if p.is_dir()}
    assert shipped == set(_SAMPLE_CONFIGS)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize("sample", sorted(_SAMPLE_CONFIGS))
def test_sample_lints_clean_under_strict_lint(
    run: Callable[..., subprocess.CompletedProcess[str]], sample: str, tmp_path: Path
) -> None:
    """P3-8 (sample-relation-configs), P3-41 (samples-lint-clean): each sample, with its
    own config or the default, has no lint warning at all.
    """
    cfg = _SAMPLE_CONFIGS[sample]
    config = ["--config", str(ROOT / "samples" / cfg)] if cfg else []
    proc = run(str(ROOT / "samples" / sample), *config, "lint", "--strict-lint", cwd=tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    # No warning at all; a hint (H_UNTYPED_ARROW) is advisory and is no warning.
    assert re.search(r"^0 warnings?(\(s\))?[.,]", proc.stdout, re.M), proc.stdout


def test_check_text_lists_orphan_ids(tmp_path: Path) -> None:
    """Text-mode check names the isolated nodes, not only their count."""
    path = tmp_path / "t.md"
    path.write_text("# Doc\n\n**Claim (Lonely):** alone.\n", encoding="utf-8")
    proc = _run_package(str(path), "check")
    assert proc.returncode == 1
    assert "Orphans:       [FAIL] 1\n  @claim:lonely\n" in proc.stdout


@pytest.mark.parametrize("run", [_run_package, _run_amalgam])
@pytest.mark.parametrize("json_flag", [[], ["--json"]])
def test_check_warns_without_failing_on_zero_nodes(
    tmp_path: Path, run: Callable[..., subprocess.CompletedProcess[str]], json_flag: list[str]
) -> None:
    """Regression (H5): a document with no nodes used to pass check silently."""
    path = tmp_path / "t.md"
    path.write_text("# Doc\n\n*Decision (auth):* in emphasis.\n", encoding="utf-8")
    proc = run(str(path), "check", *json_flag)
    assert proc.returncode == 0
    assert "Warning: no nodes found." in proc.stderr
    if json_flag:
        assert json.loads(proc.stdout)["nodes"] == 0
    else:
        assert proc.stdout.startswith("=== Audit (0 nodes, 0 edges) ===")


def test_check_does_not_warn_when_nodes_exist() -> None:
    proc = _run_package(str(DEMO), "check")
    assert proc.stdout.startswith("=== Audit (")
    assert "Warning: no nodes found." not in proc.stderr


# Each doc quotes a check command and, as '# ' comment lines after it, its output.
_QUOTED_CHECK_OUTPUTS = [
    ("README.md", "prosedag samples/argument.md check", 4),
    (
        "samples/workspace/billing_service.md",
        "prosedag samples/workspace/ --config samples/workspace/graph_config.json check",
        6,
    ),
]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("doc", "command", "n_lines"), _QUOTED_CHECK_OUTPUTS, ids=[d for d, _, _ in _QUOTED_CHECK_OUTPUTS]
)
def test_quoted_check_output_matches_real_output(
    doc: str, command: str, n_lines: int, run: Callable[..., subprocess.CompletedProcess[str]]
) -> None:
    """Regression (P3-51): the quoted output is the command's real output, line for line.

    P4-39: in both runners, as README.md documents the command through standalone/prosedag_cli.py too.
    """
    lines = (ROOT / doc).read_text(encoding="utf-8").splitlines()
    start = lines.index(command) + 1
    quoted = lines[start : start + n_lines]
    assert all(ln.startswith("# ") for ln in quoted), quoted
    proc = run(*command.split()[1:])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert [ln[2:] for ln in quoted] == proc.stdout.splitlines()


# ===========================================================================
# 6. Database Migration — Critical Path Method (CPM)
# ===========================================================================


def test_db_migration_parses_cleanly() -> None:
    assert DB_MIGRATION.exists(), f"db_migration.md not found at {DB_MIGRATION}"
    c = compile_docs(DB_MIGRATION)
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert len(c.ir.nodes) == 8


def test_db_migration_chain_covers_all_phases() -> None:
    path = compile_docs(DB_MIGRATION).dag.longest_path()
    pipeline = [
        "@requirement:zero-downtime",
        "@decision:dual-write-proxy",
        "@decision:cdc-backfill",
        "@invariant:checksum-parity",
        "@decision:read-cutover",
        "@decision:retire-v14",
    ]
    assert path == pipeline, (
        f"Critical path mismatch:\nExpected: {pipeline}\nGot: {path}"
    )


# ===========================================================================
# 7. SRE Incident Post-Mortem — Root Cause Analysis (RCA)
# ===========================================================================


def test_postmortem_parses_cleanly() -> None:
    assert POSTMORTEM.exists(), f"postmortem.md not found at {POSTMORTEM}"
    c = compile_docs(POSTMORTEM)
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert len(c.ir.nodes) == 7


def test_postmortem_rca_finds_contributing_factors() -> None:
    ancestors = set(compile_docs(POSTMORTEM).dag.ancestors("@claim:checkout-outage"))
    expected = {
        "@argument:pool-exhaustion",
        "@argument:slow-third-party",
        "@argument:retry-amplification",
        "@closure:resilience-guarantee",
        "@requirement:circuit-breaker",
        "@requirement:jittered-backoff",
    }
    assert expected.issubset(ancestors), (
        f"Missing RCA ancestors: {expected - ancestors}"
    )


def test_postmortem_blast_radius() -> None:
    dag = compile_docs(POSTMORTEM).dag
    descendants = set(dag.descendants("@argument:slow-third-party"))
    assert {"@argument:pool-exhaustion", "@claim:checkout-outage"}.issubset(descendants)


# ===========================================================================
# 8. ISO 26262 Safety Case — GSN Assurance Argument
# ===========================================================================


def test_safety_case_parses_cleanly() -> None:
    assert SAFETY_CASE.exists(), f"safety_case.md not found at {SAFETY_CASE}"
    assert SAFETY_CONFIG.exists(), f"safety_case_config.json not found at {SAFETY_CONFIG}"
    c = compile_docs(SAFETY_CASE, config=str(SAFETY_CONFIG))
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert len(c.ir.nodes) == 7


def test_safety_case_evidence_traces_to_goal() -> None:
    dag = compile_docs(SAFETY_CASE, config=str(SAFETY_CONFIG)).dag
    descendants = set(dag.descendants("@evidence:hil-fault-injection-log"))
    expected_path = {
        "@claim:dual-channel-plausibility",
        "@strategy:sensor-actuator-decoupling",
        "@goal:zero-uncommanded-torque",
    }
    assert expected_path.issubset(descendants), (
        f"GSN proof chain broken: {expected_path - descendants}"
    )


_READ_COMMANDS = [
    ["check"],
    ["lint"],
    ["edges"],
    ["export"],
    ["ancestors", "@claim:a"],
]


def _assert_read_error(tmp_path: Path, bad: Path, given: str, name: str) -> None:
    """Each command on `given` exits 1 with an 'Error' line naming `name`, no traceback."""
    for run in (_run_package, _run_amalgam):
        for command in _READ_COMMANDS:
            proc = run(given, *command, cwd=tmp_path)
            out = proc.stdout + proc.stderr
            assert proc.returncode == 1, (run, command, out)
            assert "Traceback" not in out, (run, command, out)
            assert any(
                line.startswith("Error") and name in line for line in out.splitlines()
            ), (run, command, out)


def test_undecodable_document_is_an_error_not_a_traceback(tmp_path: Path) -> None:
    """Regression (P6-19): a document that is not UTF-8 text, given or found in a
    directory, is an 'Error' line naming it, exit 1, in every command."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    bad = docs / "b.md"
    bad.write_bytes(b"**Claim (B):** \xff\xfe.\n")
    _assert_read_error(tmp_path, bad, "docs/b.md", "docs/b.md")
    _assert_read_error(tmp_path, bad, "docs", str(Path("docs") / "b.md"))
    _assert_parser_module_errors_propagate(tmp_path)


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
def test_unreadable_document_is_an_error_not_a_traceback(tmp_path: Path) -> None:
    """Regression (P6-11): a document that can be stat'd but not read, given or found in
    a directory, is an 'Error' line naming it, exit 1, in every command."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    bad = docs / "b.md"
    bad.write_text("**Claim (B):** b.\n", encoding="utf-8")
    bad.chmod(0)
    try:
        _assert_read_error(tmp_path, bad, "docs/b.md", "docs/b.md")
        _assert_read_error(tmp_path, bad, "docs", str(Path("docs") / "b.md"))
    finally:
        bad.chmod(0o644)


def _assert_parser_module_errors_propagate(tmp_path: Path) -> None:
    """P6-11 (R6): only the default parser's read is caught; a --parser module's own
    PermissionError keeps its traceback."""
    (tmp_path / "raising_parser.py").write_text(
        "def parse(doc_path, config=None):\n    raise PermissionError('own error')\n",
        encoding="utf-8",
    )
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for run in (_run_package, _run_amalgam):
        proc = run("--parser", "raising_parser", "a.md", "check", cwd=tmp_path, env=env)
        assert proc.returncode == 1, proc.stderr
        assert "Traceback" in proc.stderr and "PermissionError: own error" in proc.stderr


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_discovery_walks_a_directory_named_like_a_document(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-26): a directory named sub.md is walked, not returned, and the
    rule stays: names ending in .md, case-sensitive, hidden ones too; an excluded
    directory pruned below root, not as root; a link to a file included, a link to a
    directory neither returned nor followed; sorted as paths."""
    from prosedag.cli.query import _discover_files

    ws = tmp_path / "build"
    kept = ["a/y.md", "a-b/x.md", "sub.md/inner.md", ".hidden.md", "a/.md"]
    skipped = ["node_modules/n.md", "a/.git/g.md", "notes.MD", "notes.txt", "elsewhere.md/x.txt"]
    for rel in [*kept, *skipped]:
        (ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (ws / rel).write_text(f"**Claim ({rel}):** text.\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "linked.md").write_text("**Claim (Linked):** text.\n", encoding="utf-8")
    (outside / "behind_link.md").write_text("**Claim (Behind):** text.\n", encoding="utf-8")
    (ws / "file_link.md").symlink_to(outside / "linked.md")
    (ws / "dir_link.md").symlink_to(outside)
    (ws / "dir_link").symlink_to(outside)

    assert _discover_files(ws) == [
        ws / ".hidden.md",
        ws / "a" / ".md",
        ws / "a" / "y.md",
        ws / "a-b" / "x.md",
        ws / "file_link.md",
        ws / "sub.md" / "inner.md",
    ]
    proc = runner("build", "check", "--json", cwd=tmp_path)
    assert "Traceback" not in proc.stderr, proc.stderr
    assert proc.stdout and json.loads(proc.stdout)["files"] == 6, proc.stderr
    linted = runner("build", "lint", cwd=tmp_path)
    assert linted.returncode == 0 and linted.stderr == "", linted.stderr


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_unlistable_directory_is_an_error_not_an_empty_workspace(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-17): a directory that cannot be listed, given or below the root,
    is the 'cannot read' line naming it, exit 1, in lint and the graph commands, as an
    unread file is (P6-11). An excluded one is pruned unopened; an empty one stays."""
    good = "**Claim (A):** a.\n"
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "a.md").write_text(good, encoding="utf-8")
    nest = tmp_path / "nest"
    (nest / "lock").mkdir(parents=True)
    (nest / "a.md").write_text(good, encoding="utf-8")
    ws = tmp_path / "ws"
    (ws / "node_modules").mkdir(parents=True)
    (ws / "a.md").write_text(good, encoding="utf-8")
    (tmp_path / "empty").mkdir()
    closed = [locked, nest / "lock", ws / "node_modules"]
    try:
        for path in closed:
            path.chmod(0)
        for given, name in (("locked", "locked"), ("nest/", "nest/lock")):
            for command in _READ_COMMANDS:
                proc = runner(given, *command, cwd=tmp_path)
                assert proc.returncode == 1, (given, command, proc.stdout, proc.stderr)
                assert proc.stderr == f"Error: cannot read '{name}': Permission denied\n"
                assert proc.stdout == ""
        assert runner("ws", "lint", cwd=tmp_path).returncode == 0
        assert runner("ws", "chain", cwd=tmp_path).returncode == 0
    finally:
        for path in closed:
            path.chmod(0o755)
    assert runner("empty", "lint", cwd=tmp_path).stdout == "0 warnings.\n"
    assert runner("empty", "check", cwd=tmp_path).stderr == "No .md files found under 'empty'\n"


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_lint_reports_a_path_it_cannot_inspect_as_unreadable_not_missing(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P6-15, lint-unreadable-path): a path the OS refuses is the graph
    commands' 'path cannot be read' line, exit 1; a found file behind a directory that
    can be listed but not searched is the 'cannot read' line. What names no file stays
    E_FILE_NOT_FOUND, also where Path.exists() returns False for any OSError (3.14)."""
    import errno

    from prosedag.linter import _doc_path_exists

    good = "**Claim (A):** a.\n"
    (tmp_path / "a.md").write_text(good, encoding="utf-8")
    (tmp_path / "dangling.md").symlink_to(tmp_path / "gone.md")
    (tmp_path / "loop.md").symlink_to(tmp_path / "loop.md")
    long_name = "x" * 300 + ".md"
    for missing in ("gone.md", "a.md/x.md", "dangling.md", "loop.md", long_name):
        proc = runner(missing, "lint", cwd=tmp_path)
        assert proc.returncode == 1, (missing, proc.stdout, proc.stderr)
        assert proc.stdout == f"{missing}:1 [E_FILE_NOT_FOUND] File not found: {missing}\n"
    assert _doc_path_exists(Path("a\0b.md")) is False

    def stat_fails(code: int) -> Callable[..., Any]:
        def stat(self: Path, **kwargs: Any) -> Any:
            raise OSError(code, os.strerror(code))

        return stat

    for code in (errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP, errno.ENAMETOOLONG):
        with monkeypatch.context() as patched:
            patched.setattr(Path, "stat", stat_fails(code))
            assert _doc_path_exists(Path("x.md")) is False
    with monkeypatch.context() as patched, pytest.raises(OSError, match="Input/output"):
        patched.setattr(Path, "stat", stat_fails(errno.EIO))
        _doc_path_exists(Path("x.md"))


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_lint_reports_a_path_behind_a_locked_directory_as_unreadable(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P6-15, P7-23): the mode-bits part of the test above, which root
    skips: a path under a directory that cannot be searched is 'path cannot be read',
    and a found file under one that can be listed but not searched is 'cannot read'."""
    from prosedag.linter import lint

    good = "**Claim (A):** a.\n"
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "x.md").write_text(good, encoding="utf-8")
    listed = tmp_path / "listed"
    listed.mkdir()
    (listed / "x.md").write_text(good, encoding="utf-8")
    try:
        locked.chmod(0)
        listed.chmod(0o600)
        proc = runner("locked/x.md", "lint", cwd=tmp_path)
        assert proc.returncode == 1, proc.stdout
        assert proc.stderr == "Error: path cannot be read: 'locked/x.md': Permission denied\n"
        assert proc.stdout == ""
        proc = runner("listed", "lint", cwd=tmp_path)
        assert proc.returncode == 1, proc.stdout
        assert proc.stderr == "Error: cannot read 'listed/x.md': Permission denied\n"
        assert proc.stdout == ""
        with monkeypatch.context() as patched:
            patched.setattr(Path, "exists", lambda self, **kwargs: False)
            with pytest.raises(PermissionError):
                lint(str(locked / "x.md"))
    finally:
        locked.chmod(0o755)
        listed.chmod(0o755)


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_undecodable_message_gives_a_byte_offset(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-27): the UTF-8 message says 'byte offset' for the 0-based e.start;
    the 0xff here is the 18th byte."""
    (tmp_path / "b.md").write_bytes(b"**Claim (A):** a \xff\xfe.\n")
    for command in (["check"], ["lint"]):
        proc = runner("b.md", *command, cwd=tmp_path)
        assert proc.returncode == 1, proc.stdout
        assert proc.stderr == (
            "Error: 'b.md' is not UTF-8 text: cannot decode at byte offset 17\n"
        )


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_a_file_name_stays_on_one_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-25): a printed line that names a document writes a line break in
    the name as a character reference. Only the text: LintWarning.file and --json keep
    the raw name."""
    from prosedag.linter import lint

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return runner(*args, cwd=tmp_path)

    (tmp_path / "ty\npo.md").write_text(_TYPO_DOC, encoding="utf-8")
    assert run("ty\npo.md", "lint").stdout.startswith("ty&#10;po.md:3 [W_SUSPECTED_TYPO] ")
    assert lint(str(tmp_path / "ty\npo.md"))[0].file == str(tmp_path / "ty\npo.md")

    assert run("miss\ning.md", "lint").stdout == (
        "miss&#10;ing.md:1 [E_FILE_NOT_FOUND] File not found: miss&#10;ing.md\n"
    )
    assert lint(str(tmp_path / "miss\ning.md"))[0].file == str(tmp_path / "miss\ning.md")
    assert run("miss\ning.md", "check").stderr == (
        "Error: path does not exist: 'miss&#10;ing.md'\n"
    )

    (tmp_path / "em\npty").mkdir()
    assert run("em\npty", "check").stderr == "No .md files found under 'em&#10;pty'\n"

    (tmp_path / "b\nad.md").write_bytes(b"**Claim (A):** a \xff\xfe.\n")
    for command in ("check", "lint"):
        assert run("b\nad.md", command).stderr == (
            "Error: 'b&#10;ad.md' is not UTF-8 text: cannot decode at byte offset 17\n"
        )

    (tmp_path / "qu\nal.md").write_text(_USER_QUALIFIER_DOC, encoding="utf-8")
    text = run("qu\nal.md", "check", "--strict-qualifiers").stdout
    assert "\n  qu&#10;al.md:5 " in text, text
    raw = json.loads(run("qu\nal.md", "check", "--strict-qualifiers", "--json").stdout)
    assert raw["unknown_qualifiers"][0][0] == "qu\nal.md"


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_an_unreadable_file_name_stays_on_one_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-25, P7-23): the mode-bits part of the test above, which root
    skips: the 'cannot read' and 'path cannot be read' lines write a line break in the
    name as a character reference."""

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return runner(*args, cwd=tmp_path)

    unread = tmp_path / "un\nread.md"
    unread.write_text("**Claim (A):** a.\n", encoding="utf-8")
    locked = tmp_path / "lo\nck"
    locked.mkdir()
    try:
        unread.chmod(0)
        locked.chmod(0)
        for command in ("check", "lint"):
            assert run("un\nread.md", command).stderr == (
                "Error: cannot read 'un&#10;read.md': Permission denied\n"
            )
        assert run("lo\nck/x.md", "lint").stderr == (
            "Error: path cannot be read: 'lo&#10;ck/x.md': Permission denied\n"
        )
        assert run("lo\nck/x.md", "check").stderr == (
            "Error: path cannot be read: 'lo&#10;ck/x.md': Permission denied\n"
        )
    finally:
        unread.chmod(0o644)
        locked.chmod(0o755)


# Python 3.14's pathlib on any Python: Path.exists, is_dir and is_file read every
# OSError (and ValueError) as False (P7-9). argv[1] is "prosedag" or a script path.
_PY314_PATHLIB_SHIM = """\
import pathlib
import runpy
import sys


def _quiet(method):
    def patched(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except (OSError, ValueError):
            return False

    return patched


for _name in ("exists", "is_dir", "is_file"):
    setattr(pathlib.Path, _name, _quiet(getattr(pathlib.Path, _name)))
_target = sys.argv[1]
sys.argv = [_target, *sys.argv[2:]]
if _target == "prosedag":
    runpy.run_module("prosedag", run_name="__main__", alter_sys=True)
else:
    runpy.run_path(_target, run_name="__main__")
"""


def _run_package_py314(
    *args: str, cwd: Path | None = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # fixed argv: sys.executable + repo package
        [sys.executable, "-c", _PY314_PATHLIB_SHIM, "prosedag", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**_PACKAGE_ENV, **(env or {})},
    )


def _run_amalgam_py314(
    *args: str, cwd: Path | None = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    script = str(ROOT / "standalone" / "prosedag_cli.py")
    return subprocess.run(  # fixed argv: sys.executable + repo script
        [sys.executable, "-c", _PY314_PATHLIB_SHIM, script, *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**_AMALGAM_ENV, **(env or {})},
    )


_PY314_RUNNERS = pytest.mark.parametrize(
    "runner",
    [_run_package, _run_amalgam, _run_package_py314, _run_amalgam_py314],
    ids=["package", "amalgam", "package-py314", "amalgam-py314"],
)


def _quiet_pathlib(patched: pytest.MonkeyPatch) -> None:
    """In-process _PY314_PATHLIB_SHIM."""
    for name in ("exists", "is_dir", "is_file"):
        method = getattr(Path, name)

        def quiet(self: Path, *args: Any, _method: Any = method, **kwargs: Any) -> Any:
            try:
                return _method(self, *args, **kwargs)
            except (OSError, ValueError):
                return False

        patched.setattr(Path, name, quiet)


def _one_error_line(proc: subprocess.CompletedProcess[str], line: str) -> None:
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", line + "\n")


@_PY314_RUNNERS
def test_path_errors_are_read_from_stat_not_exists(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P7-9): the path and --config checks ask stat(), so from Python 3.14,
    whose Path.exists, is_dir and is_file read any OSError as False, a name too long is
    still 'cannot be read', as on 3.12; what names no file stays as it was."""
    from prosedag.parsers.markdown_parser import ConfigError, _explicit_config_path

    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "dangling.md").symlink_to(tmp_path / "gone.md")
    (tmp_path / "loop.md").symlink_to(tmp_path / "loop.md")
    (tmp_path / "dangling.json").symlink_to(tmp_path / "gone.json")
    (tmp_path / "d").mkdir()
    long_name = "x" * 300 + ".md"
    _one_error_line(
        runner(long_name, "check", cwd=tmp_path),
        f"Error: path cannot be read: '{long_name}': File name too long",
    )
    for missing in ("gone.md", "a.md/x.md", "dangling.md", "loop.md"):
        _one_error_line(
            runner(missing, "check", cwd=tmp_path),
            f"Error: path does not exist: '{missing}'",
        )
    long_config = "c" * 300 + ".json"
    for command in ("check", "lint"):
        _one_error_line(
            runner("--config", long_config, "a.md", command, cwd=tmp_path),
            f"Error: config file cannot be read: '{long_config}': File name too long",
        )
    for config, line in (
        ("gone.json", "config file not found: 'gone.json'"),
        ("d", "config path is a directory, not a file: 'd'"),
        ("/dev/null", "config file not found: '/dev/null'"),
        ("dangling.json", "config file not found: 'dangling.json'"),
    ):
        _one_error_line(
            runner("--config", config, "a.md", "check", cwd=tmp_path), f"Error: {line}"
        )

    with monkeypatch.context() as patched:
        _quiet_pathlib(patched)
        with pytest.raises(ConfigError, match="config file cannot be read: .*too long"):
            _explicit_config_path(str(tmp_path / long_config))
        with pytest.raises(ConfigError, match="config file not found"):
            _explicit_config_path("a\0b.json")


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@_PY314_RUNNERS
def test_path_under_a_locked_directory_is_unreadable_from_python_3_14(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P7-9): a path or --config under a directory that cannot be searched
    is 'cannot be read', with its strerror, also where Path.exists, is_dir and is_file
    read any OSError as False (Python 3.14)."""
    import argparse

    from prosedag.cli.query import _compile

    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "x.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (locked / "c.json").write_text("{}", encoding="utf-8")
    try:
        for mode in (0, 0o600):
            locked.chmod(mode)
            _one_error_line(
                runner("locked/x.md", "check", cwd=tmp_path),
                "Error: path cannot be read: 'locked/x.md': Permission denied",
            )
            for command in ("check", "lint"):
                _one_error_line(
                    runner("--config", "locked/c.json", "a.md", command, cwd=tmp_path),
                    "Error: config file cannot be read: 'locked/c.json': Permission denied",
                )
        args = argparse.Namespace(
            parser="prosedag.parsers.markdown_parser",
            config=None,
            document=str(locked / "x.md"),
        )
        with monkeypatch.context() as patched, pytest.raises(SystemExit) as exc:
            _quiet_pathlib(patched)
            _compile(args)
        assert str(exc.value.code).endswith("x.md': Permission denied")
    finally:
        locked.chmod(0o755)


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@_PY314_RUNNERS
def test_unreadable_config_file_cannot_be_read(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P8-11, config-read-error): a mode 000 config file, explicit or
    discovered, 'cannot be read' with its strerror; a discovered one warns, then the
    run is that of a cwd with no graph_config.json."""
    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a. [-> @claim:b (supports)]\n", encoding="utf-8")
    work, plain = tmp_path / "work", tmp_path / "plain"
    work.mkdir()
    plain.mkdir()
    unread = work / "unread.json"
    unread.write_text("{}", encoding="utf-8")
    discovered = work / "graph_config.json"
    discovered.write_text('{"relations": ["refines"]}', encoding="utf-8")
    try:
        unread.chmod(0)
        discovered.chmod(0)
        for command in ("check", "lint"):
            _one_error_line(
                runner("--config", "unread.json", str(doc), command, cwd=work),
                "Error: config file cannot be read: 'unread.json': Permission denied",
            )
            got = runner(str(doc), command, cwd=work)
            want = runner(str(doc), command, cwd=plain)
            warning = (
                "Warning: graph_config.json: config file cannot be read: "
                "'graph_config.json': Permission denied\n"
            )
            assert (got.returncode, got.stdout, got.stderr) == (
                want.returncode,
                want.stdout,
                warning + want.stderr,
            ), command
    finally:
        unread.chmod(0o644)
        discovered.chmod(0o644)


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@_PY314_RUNNERS
def test_discovered_config_the_os_cannot_inspect_warns(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P8-6, discovered-config-unreadable): from a cwd that can be listed
    but not searched, the graph_config.json candidate warns that it cannot be read and
    the run goes on as from a cwd with no config, also where Path.is_file reads any
    OSError as False (Python 3.14). The runner inherits the cwd: subprocess's cwd=
    cannot enter a directory without search permission."""
    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a. [-> @claim:b (supports)]\n", encoding="utf-8")
    locked, plain = tmp_path / "locked", tmp_path / "plain"
    locked.mkdir()
    plain.mkdir()
    (locked / "graph_config.json").write_text('{"relations": ["refines"]}', encoding="utf-8")
    commands = ("check", "lint")
    want = {command: runner(str(doc), command, cwd=plain) for command in commands}
    monkeypatch.chdir(locked)
    locked.chmod(0o600)
    try:
        got = {command: runner(str(doc), command, cwd=None) for command in commands}
    finally:
        locked.chmod(0o755)
    warning = (
        "Warning: graph_config.json: config file cannot be read: "
        "'graph_config.json': Permission denied\n"
    )
    for command in commands:
        assert (got[command].returncode, got[command].stdout, got[command].stderr) == (
            want[command].returncode,
            want[command].stdout,
            warning + want[command].stderr,
        ), command


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_config_error_line_is_one_line(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P8-10): a line-splitting character in a --config name is a numeric
    character reference in the Error: line (P6-25), for every config error, parser and
    command; ConfigError itself keeps the raw name."""
    from prosedag.parsers.markdown_parser import ConfigError, load_config

    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    try:
        json.loads("{")
    except json.JSONDecodeError as e:
        decode_error = str(e)
    for raw in ("\n", "\u2028", "\r"):
        ref = f"&#{ord(raw)};"
        (tmp_path / f"un{raw}read.json").write_text("{}", encoding="utf-8")
        try:
            (tmp_path / f"un{raw}read.json").chmod(0)
            (tmp_path / f"di{raw}r").mkdir()
            (tmp_path / f"in{raw}valid.json").write_text("{", encoding="utf-8")
            lines = {
                f"go{raw}ne.json": f"config file not found: 'go{ref}ne.json'",
                f"un{raw}read.json": f"config file cannot be read: 'un{ref}read.json': "
                "Permission denied",
                f"di{raw}r": f"config path is a directory, not a file: 'di{ref}r'",
                f"in{raw}valid.json": f"invalid config file 'in{ref}valid.json': {decode_error}",
            }
            for config, line in lines.items():
                for command in ("check", "lint"):
                    _one_error_line(
                        runner("--config", config, "a.md", command, cwd=tmp_path),
                        f"Error: {line}",
                    )
                    if config.startswith(("go", "di")):  # the path check, before any parser
                        _one_error_line(
                            _empty_parser_run(
                                runner, tmp_path, "--config", config, "a.md", command
                            ),
                            f"Error: {line}",
                        )
        finally:
            (tmp_path / f"un{raw}read.json").chmod(0o644)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConfigError) as exc:
        load_config("go\nne.json")
    assert str(exc.value) == "config file not found: 'go\nne.json'"


_EMPTY_PARSER = """\
from prosedag.ir import GraphIR


def parse(doc_path, config=None):
    return GraphIR(set(), [], {})
"""
_CITATIONS_NONE = "Citations:     [INFO] 0 sites, 0 resolved (refs --json lists each)\n"
_EMPTY_AUDIT = (
    "=== Audit (0 nodes, 0 edges) ===\nCycles:        [PASS] 0\nOrphans:       [PASS] 0\n"
    + _CITATIONS_NONE
)
_EMPTY_WORKSPACE_AUDIT = (
    "=== Workspace Audit (2 files, 0 nodes, 0 edges) ===\n"
    "Cycles:        [PASS] 0\nOrphans:       [PASS] 0\n"
    + _CITATIONS_NONE
    + "Dangling edges:[PASS] 0\nDangling refs: [PASS] 0\n"
)


def _empty_parser_run(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    """runner(--parser empty_parser, *args) in tmp_path: a parser that opens no file."""
    (tmp_path / "empty_parser.py").write_text(_EMPTY_PARSER, encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    return runner("--parser", "empty_parser", *args, cwd=tmp_path, env=env)


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_strict_qualifiers_reports_a_file_it_cannot_decode(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-11, qualifier-read-error): under check --strict-qualifiers, a file
    the qualifier pass cannot decode, with a --parser module that does not open it, is
    lint's line for it, exit 1, in text and --json; not a traceback. A dangling link is
    still dropped; without --strict-qualifiers nothing changes."""
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "x.md").write_bytes(b"**Claim (A):** a.\n\xff\n")
    line = "Error: 'bad/x.md' is not UTF-8 text: cannot decode at byte offset 18"
    for extra in ([], ["--json"]):
        _one_error_line(
            _empty_parser_run(runner, tmp_path, "bad", "check", "--strict-qualifiers", *extra),
            line,
        )
        # The default parser fails at the parse first, with the same line.
        _one_error_line(runner("bad", "check", "--strict-qualifiers", *extra, cwd=tmp_path), line)
    proc = _empty_parser_run(runner, tmp_path, "bad", "check")
    assert (proc.returncode, proc.stdout) == (0, _EMPTY_AUDIT), proc.stderr

    (tmp_path / "dang").mkdir()
    (tmp_path / "dang" / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "dang" / "x.md").symlink_to("gone.md")
    proc = _empty_parser_run(runner, tmp_path, "dang", "check", "--strict-qualifiers")
    assert (proc.returncode, proc.stdout) == (0, _EMPTY_WORKSPACE_AUDIT), proc.stderr

    (tmp_path / "q").mkdir()
    (tmp_path / "q" / "q.md").write_text(_USER_QUALIFIER_DOC, encoding="utf-8")
    proc = _empty_parser_run(runner, tmp_path, "q", "check", "--strict-qualifiers")
    assert proc.returncode == 1, proc.stderr
    assert proc.stdout.endswith(
        "Qualifiers:    [FAIL] 1\n"
        "  q/q.md:5 Qualifier 'Speed' is not configured for type 'Requirement'.\n"
    ), proc.stdout


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_strict_qualifiers_reports_a_file_it_cannot_read(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-11, qualifier-read-error): under check --strict-qualifiers, a file
    the qualifier pass cannot read, with a --parser module that does not open it, is
    lint's 'cannot read' line for it, exit 1, in text and --json; not a traceback."""
    listed = tmp_path / "listed"
    listed.mkdir()
    (listed / "x.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "k").mkdir()
    (tmp_path / "k" / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    unread = tmp_path / "k" / "b.md"
    unread.write_text("**Claim (B):** b.\n", encoding="utf-8")
    try:
        listed.chmod(0o600)
        unread.chmod(0)
        for given, name, audit in (
            ("listed", "listed/x.md", _EMPTY_AUDIT),
            ("k", "k/b.md", _EMPTY_WORKSPACE_AUDIT),
            ("k/b.md", "k/b.md", _EMPTY_AUDIT),
        ):
            for extra in ([], ["--json"]):
                _one_error_line(
                    _empty_parser_run(
                        runner, tmp_path, given, "check", "--strict-qualifiers", *extra
                    ),
                    f"Error: cannot read '{name}': Permission denied",
                )
            proc = _empty_parser_run(runner, tmp_path, given, "check")
            assert (proc.returncode, proc.stdout) == (0, audit), (given, proc.stderr)
    finally:
        listed.chmod(0o755)
        unread.chmod(0o644)


# stdout-unencodable (P7-7): a UTF-8 stdout, and a C locale (UTF-8 mode, which writes
# a surrogate as its raw byte), each with PYTHONIOENCODING and PYTHONUTF8 cleared.
_STDOUT_ENVS = {
    "utf-8": {"PYTHONIOENCODING": "utf-8"},
    "c-locale": {"LC_ALL": "C"},
}


def _run_bytes(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    *args: str,
    cwd: Path,
    env: dict[str, str],
) -> subprocess.CompletedProcess[bytes]:
    """runner's command with stdout and stderr as bytes (text=True decodes strictly)."""
    base = _PACKAGE_ENV if runner is _run_package else _AMALGAM_ENV
    argv = (
        [sys.executable, "-m", "prosedag"]
        if runner is _run_package
        else [sys.executable, str(ROOT / "standalone" / "prosedag_cli.py")]
    )
    cleared = {k: v for k, v in base.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    return subprocess.run(  # fixed argv: sys.executable + repo package or script
        [*argv, *args], capture_output=True, cwd=cwd, env={**cleared, **env}
    )


_FF = os.fsdecode(b"\xff")  # '\udcff'
_FF_ESCAPED = b"\\udcff"
_FF_FORMATTER = """\
def fn(ir):
    return "x\\udcff"
"""


@pytest.mark.parametrize("stdout_env", list(_STDOUT_ENVS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_stdout_writes_an_unencodable_name_as_a_backslash_escape(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, stdout_env: str
) -> None:
    """Regression (P7-7, stdout-unencodable): a character stdout cannot encode, the
    surrogate a file name that is not UTF-8 decodes to, is written as stderr writes it,
    a backslash escape, on every stdout line and in every locale; not a traceback, not
    the raw byte. --json, the stderr lines and LintWarning.file keep the raw name."""
    from prosedag.linter import lint

    env = _STDOUT_ENVS[stdout_env]

    def run(*args: str, cwd: Path = tmp_path) -> subprocess.CompletedProcess[bytes]:
        return _run_bytes(runner, *args, cwd=cwd, env=env)

    missing = f"no{_FF}.md"
    proc = run(missing, "lint")
    assert (proc.returncode, proc.stderr) == (1, b""), proc.stderr
    assert proc.stdout == (
        b"no\\udcff.md:1 [E_FILE_NOT_FOUND] File not found: no\\udcff.md\n"
    )
    assert run(missing, "check").stderr == b"Error: path does not exist: 'no\\udcff.md'\n"
    assert lint(str(tmp_path / missing))[0].file == str(tmp_path / missing)
    proc = run(f"miss\n{_FF}.md", "lint")
    assert proc.stdout == (
        b"miss&#10;\\udcff.md:1 [E_FILE_NOT_FOUND] File not found: miss&#10;\\udcff.md\n"
    )

    # Each command on a workspace holding w<0xff>.md gives what its twin holding wz.md
    # gives, with that name escaped.
    for root, name in ((tmp_path / "raw", f"w{_FF}.md"), (tmp_path / "twin", "wz.md")):
        (root / "p").mkdir(parents=True)
        (root / "p" / name).write_text("**Claim (W)** w.\n", encoding="utf-8")
        (root / "q").mkdir()
        (root / "q" / name).write_text(
            "**Claim (A):** a.\n\n**Requirement [Zzz] (E):** e. [-> @claim:a (supports)]\n",
            encoding="utf-8",
        )
        (root / "q" / "c.md").write_text(
            "**Claim (B):** b. [-> other.md#@claim:a (supports)]\n", encoding="utf-8"
        )
        (root / "q" / "other.md").write_text("**Claim (O):** o.\n", encoding="utf-8")
    for args in (
        ["p", "lint"],
        ["p/{name}", "lint"],
        ["q", "check"],
        ["q", "check", "--strict-qualifiers"],
        ["q", "check", "--json"],
        ["q", "check", "--strict-qualifiers", "--json"],
    ):
        raw = run(*(a.format(name=f"w{_FF}.md") for a in args), cwd=tmp_path / "raw")
        twin = run(*(a.format(name="wz.md") for a in args), cwd=tmp_path / "twin")
        assert b"wz.md" in twin.stdout, (args, twin.stdout)
        if args[1:] == ["check"]:
            assert b"\nProvenance:    [FAIL] 1\n" in twin.stdout, twin.stdout
        if args[1:] == ["check", "--strict-qualifiers"]:
            assert b"\nQualifiers:    [FAIL] 1\n" in twin.stdout, twin.stdout
        assert raw.returncode == twin.returncode, (args, raw.stderr)
        assert raw.stdout == twin.stdout.replace(b"wz.md", b"w" + _FF_ESCAPED + b".md"), args
        assert raw.stderr == twin.stderr.replace(b"wz.md", b"w" + _FF_ESCAPED + b".md"), args

    (tmp_path / "ff_formatter.py").write_text(_FF_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    proc = _run_bytes(
        runner,
        "a.md",
        "export",
        "--format",
        "ff_formatter:fn",
        cwd=tmp_path,
        env={**env, "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])},
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, b"x\\udcff\n", b"")


# The line-splitting parts of an odd file name: a line feed alone, and a line feed,
# the byte 0xff, a carriage return and U+2028 at once (P7-10, P7-17).
_ODD_BREAKS = {"lf": "\n", "mixed": f"\n{_FF}\r\u2028"}


def _write_odd_workspace(root: Path, files: dict[str, str], breaks: str) -> None:
    """files under root/ws, '{b}' in a name replaced by breaks."""
    (root / "ws").mkdir(parents=True)
    for name, text in files.items():
        (root / "ws" / name.format(b=breaks)).write_text(text, encoding="utf-8")


def _assert_odd_name_is_its_twin(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    files: dict[str, str],
    breaks: str,
    *command: str,
) -> bytes:
    """command on a workspace whose names hold breaks gives, byte for byte, what it
    gives on the twin whose names hold their character references; the odd output."""
    from prosedag.linter import _one_line

    _write_odd_workspace(tmp_path / "odd", files, breaks)
    _write_odd_workspace(tmp_path / "twin", files, _one_line(breaks))
    env = _STDOUT_ENVS["utf-8"]
    odd = _run_bytes(runner, "ws", *command, cwd=tmp_path / "odd", env=env)
    twin = _run_bytes(runner, "ws", *command, cwd=tmp_path / "twin", env=env)
    assert (odd.returncode, odd.stdout, odd.stderr) == (
        twin.returncode,
        twin.stdout,
        twin.stderr,
    ), command
    return odd.stdout


def _json_strings(value: Any) -> list[str]:
    """Every string in a decoded JSON value."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (k, *_json_strings(v))]
    if isinstance(value, list):
        return [s for item in value for s in _json_strings(item)]
    return []


_DANGLING_SITE_FILES = {
    "we{b}ird.md": "See [-> @claim:gone].\n\n**Claim (A):** a [-> @claim:nope].\n",
    "b.md": "**Claim (B):** b.\n",
}
_PROVENANCE_SITE_FILES = {
    "we{b}ird.md": "**Claim (A):** a.\n",
    "ro{b}ot.md": "See [-> other.md#@claim:a].\n",
    "b.md": "**Claim (B):** b [-> other.md#@claim:a].\n",
    "other.md": "**Claim (C):** c.\n",
}


@pytest.mark.parametrize("breaks", list(_ODD_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_a_file_name_stays_on_one_check_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, breaks: str
) -> None:
    """Regression (P7-10): check's 'Dangling refs:' site, in a node and at a document's
    root, and its 'Provenance:' line write each line-splitting character of a file name
    as a character reference, as the lint and 'Error:' lines do (P6-25)."""
    dangling = _assert_odd_name_is_its_twin(
        runner, tmp_path / "dangling", _DANGLING_SITE_FILES, _ODD_BREAKS[breaks], "check"
    )
    provenance = _assert_odd_name_is_its_twin(
        runner, tmp_path / "prov", _PROVENANCE_SITE_FILES, _ODD_BREAKS[breaks], "check"
    )
    if breaks == "lf":
        assert b"\n  @claim:gone  (ws/we&#10;ird.md:1)\n" in dangling, dangling
        assert b"\n  @claim:nope  (ws/we&#10;ird.md:3 \xe2\x86\x90 @claim:a)\n" in dangling
        assert b"defined in 'ws/we&#10;ird.md'  (ws/ro&#10;ot.md:root:1)\n" in provenance
        assert b"defined in 'ws/we&#10;ird.md'  (@claim:b:1)\n" in provenance, provenance
    else:
        escaped = b"&#10;\\udcff&#13;&#8232;"
        assert b"  @claim:gone  (ws/we" + escaped + b"ird.md:1)\n" in dangling, dangling
        assert b"  (ws/ro" + escaped + b"ot.md:root:1)\n" in provenance, provenance


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_json_keeps_a_line_break_in_a_file_name(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-10): only the text escapes the name; check --json keeps it raw."""
    for files in (_DANGLING_SITE_FILES, _PROVENANCE_SITE_FILES):
        root = tmp_path / str(len(files))
        _write_odd_workspace(root, files, "\n")
        proc = runner("ws", "check", "--json", cwd=root)
        strings = _json_strings(json.loads(proc.stdout))
        assert any("we\nird.md" in s for s in strings), strings
        assert not any("&#10;" in s for s in strings), strings


_ROOT_EDGE_FILES = {
    "we{b}ird.md": (
        "See [-> @claim:a (supports)] and [-> @claim:zz (supports)].\n\n"
        "**Claim (A):** a [-> @claim:zz (supports)].\n"
    ),
}


@pytest.mark.parametrize("breaks", list(_ODD_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_a_root_pseudo_node_stays_on_one_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, breaks: str
) -> None:
    """Regression (P7-17): the '<file>:root' pseudo-node in the refs site line, the
    edges source column (the escaped name is what is padded) and check's 'Orphan
    edges:' line writes each line-splitting character as a character reference."""
    from prosedag.linter import _one_line

    pseudo = f"ws/we{_one_line(_ODD_BREAKS[breaks])}ird.md:root"
    printed = pseudo.encode("utf-8", "backslashreplace")
    check = _assert_odd_name_is_its_twin(
        runner, tmp_path / "check", _ROOT_EDGE_FILES, _ODD_BREAKS[breaks], "check"
    )
    assert b"\n  " + printed + b" \xe2\x86\x92(supports)\xe2\x86\x92 @claim:zz: " in check
    refs = _assert_odd_name_is_its_twin(
        runner, tmp_path / "refs", _ROOT_EDGE_FILES, _ODD_BREAKS[breaks], "refs"
    )
    assert b"\n    line 1  \xe2\x86\x90 " + printed + b"\n" in refs, refs

    # edges is checked against the written-out table rather than a twin.
    _write_odd_workspace(tmp_path / "edges", _ROOT_EDGE_FILES, _ODD_BREAKS[breaks])
    proc = _run_bytes(
        runner, "ws", "edges", cwd=tmp_path / "edges", env=_STDOUT_ENVS["utf-8"]
    )
    expected = "\n".join(
        [
            f"{'Source':<35} {'Relation':<16} Target",
            "-" * 75,
            f"{pseudo:<35} --(supports)--> @claim:a",
            f"{pseudo:<35} --(supports)--> @claim:zz",
            f"{'@claim:a':<35} --(supports)--> @claim:zz",
            "",
        ]
    )
    assert (proc.returncode, proc.stderr) == (0, b""), proc.stderr
    assert proc.stdout == expected.encode("utf-8", "backslashreplace"), proc.stdout


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_json_keeps_a_line_break_in_a_root_pseudo_node(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-17): only the text escapes the pseudo-node; check --json and
    export --format json keep the raw name."""
    _write_odd_workspace(tmp_path, _ROOT_EDGE_FILES, "\n")
    for command in (["check", "--json"], ["export", "--format", "json"]):
        strings = _json_strings(json.loads(runner("ws", *command, cwd=tmp_path).stdout))
        assert "ws/we\nird.md:root" in strings, (command, strings)
        assert not any("&#10;" in s for s in strings), (command, strings)


_NON_STRING_TOPIC_PARSER = """\
from prosedag.ir import GraphIR, NodeAttr


def parse(doc_path, config=None):
    topics = {"@claim:a": 123, "@claim:b": ['q"', "r"], "@claim:c": 10**60}
    attrs = {
        nid: NodeAttr(type="Claim", topic=topic, lead_sentence="s.")
        for nid, topic in topics.items()
    }
    return GraphIR(set(attrs), [("@claim:a", "@claim:b", "supports")], attrs)
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_mermaid_labels_a_non_string_topic_from_a_parser_module(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-18): the label is str(topic), before the 50-character cut and the
    escapes, so a --parser module's non-string topic is not a traceback."""
    (tmp_path / "topic_parser.py").write_text(_NON_STRING_TOPIC_PARSER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = runner("--parser", "topic_parser", "a.md", "export", cwd=tmp_path, env=env)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines()[2:5] == [
        '    claim_a["123"]',
        """    claim_b["('q'', 'r')"]""",
        f'    claim_c["1{"0" * 49}"]',
    ]


_NON_STRING_RELATION_PARSER = """\
from prosedag.ir import GraphIR, NodeAttr


def parse(doc_path, config=None):
    attrs = {
        nid: NodeAttr(type="Claim", topic=nid[-1], lead_sentence="s.")
        for nid in ("@claim:a", "@claim:b")
    }
    edges = [
        ("@claim:a", "@claim:b", 7),
        ("@claim:a", "@claim:b", ('q"',)),
        ("@claim:a", "@claim:b", 'sup"ports'),
    ]
    return GraphIR(set(attrs), edges, attrs)
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_mermaid_labels_a_non_string_relation_from_a_parser_module(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-8, mermaid-relation-str): an edge is labelled str(relation),
    before the escape, so a --parser module's non-string relation is not a traceback;
    a string relation's line is unchanged."""
    (tmp_path / "rel_parser.py").write_text(_NON_STRING_RELATION_PARSER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for command in (["export"], ["export", "--format", "mermaid"]):
        proc = runner("--parser", "rel_parser", "a.md", *command, cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stderr) == (0, ""), proc.stderr
        assert proc.stdout.splitlines()[4:7] == [
            '    claim_a -- "7" --> claim_b',
            """    claim_a -- "('q'',)" --> claim_b""",
            """    claim_a -- "sup'ports" --> claim_b""",
        ], proc.stdout


_UNWRITABLE_LABEL_PARSER = """\
import os

from prosedag.ir import GraphIR, NodeAttr


class Boom:
    def __str__(self):
        raise RuntimeError("boom")


class Bye:
    def __str__(self):
        raise SystemExit(3)


def parse(doc_path, config=None):
    case = os.environ["LABEL_CASE"]
    topics = {"@claim:a": "A", "@claim:b": "B", "@claim:c": "C"}
    lead, rel = "s.", "supports"
    if case == "topic":
        topics["@claim:a"] = Boom()
    elif case == "lead":
        topics["@claim:a"], lead = None, Boom()
    elif case == "digits":
        topics["@claim:a"] = 10**5000
    elif case == "relation":
        rel = Boom()
    elif case == "first":
        topics["@claim:b"] = topics["@claim:c"] = rel = Boom()
    elif case == "exit":
        topics["@claim:a"] = Bye()
    attrs = {
        nid: NodeAttr(type="Claim", topic=topic, lead_sentence=lead)
        for nid, topic in topics.items()
    }
    return GraphIR(set(attrs), [("@claim:a", "@claim:b", rel)], attrs)
"""


def _int_digits_message() -> str:
    """The interpreter's own message for str() of an int past its digit limit."""
    try:
        str(10**5000)
    except ValueError as e:
        return str(e)
    raise AssertionError("str(10**5000) did not raise")


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_mermaid_export_reports_a_label_with_no_str(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-20, mermaid-unwritable-label): a label value or relation whose
    str() raises is one 'Export error:' line, nothing on stdout, exit 1, naming the
    first such value in output order; a SystemExit from __str__ propagates."""
    (tmp_path / "label_parser.py").write_text(_UNWRITABLE_LABEL_PARSER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    path = os.pathsep.join([str(tmp_path), str(ROOT)])
    label = "Export error: cannot write the label of '@claim:a': "
    relation = "Export error: cannot write the relation of '@claim:a' -> '@claim:b': "
    cases = {
        "topic": label + "RuntimeError: boom",
        "lead": label + "RuntimeError: boom",
        "digits": label + "ValueError: " + _int_digits_message(),
        "relation": relation + "RuntimeError: boom",
        "first": "Export error: cannot write the label of '@claim:b': RuntimeError: boom",
    }
    commands = [["export"], ["export", "--format", "mermaid"]]
    if runner is _run_package:  # the amalgam imports this path as a plugin (P8-17)
        commands.append(["export", "--format", "prosedag.formatters.mermaid:format_mermaid"])
    for command in commands:
        for case, line in cases.items():
            env = {"PYTHONPATH": path, "LABEL_CASE": case}
            proc = runner("--parser", "label_parser", "a.md", *command, cwd=tmp_path, env=env)
            assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", line + "\n"), (
                command, case, proc.stderr,
            )
        env = {"PYTHONPATH": path, "LABEL_CASE": "exit"}
        proc = runner("--parser", "label_parser", "a.md", *command, cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (3, "", ""), (command, proc)
        env = {"PYTHONPATH": path, "LABEL_CASE": "none"}
        proc = runner("--parser", "label_parser", "a.md", *command, cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stderr) == (0, ""), (command, proc.stderr)
        assert '    claim_a["A"]' in proc.stdout.splitlines(), proc.stdout


_MERMAID_PLUGIN = """\
from prosedag.formatters.mermaid import format_mermaid


def fmt(ir, **kwargs):
    return format_mermaid(ir)
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_plugin_formatter_line_keeps_a_mermaid_label_error(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-20): a plugin formatter that raises the mermaid label error keeps
    the plugin line, 'Export error: formatter '<name>' failed: ...'."""
    (tmp_path / "label_parser.py").write_text(_UNWRITABLE_LABEL_PARSER, encoding="utf-8")
    (tmp_path / "mermaid_plugin.py").write_text(_MERMAID_PLUGIN, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)]), "LABEL_CASE": "topic"}
    proc = runner(
        "--parser", "label_parser", "a.md", "export", "--format", "mermaid_plugin:fmt",
        cwd=tmp_path, env=env,
    )
    assert (proc.returncode, proc.stdout) == (1, ""), proc.stderr
    assert proc.stderr == (
        "Export error: formatter 'mermaid_plugin:fmt' failed: MermaidLabelError: "
        "cannot write the label of '@claim:a': RuntimeError: boom\n"
    )


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_lint_fails_on_a_discovered_dangling_or_looping_link(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-12, lint-discovered-missing): a found path that is a dangling or
    looping link is E_FILE_NOT_FOUND, and lint exits 1 with or without --strict-lint;
    the output is unchanged. Warnings alone keep exit 0; the graph commands keep the
    'cannot read' line."""
    dang = tmp_path / "dang"
    dang.mkdir()
    (dang / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (dang / "w.md").write_text("**Claim (W)** w.\n", encoding="utf-8")
    (dang / "x.md").symlink_to("gone.md")
    (dang / "z.md").symlink_to("z.md")
    expected = (
        "dang/w.md:1 [W_MISSING_COLON] Missing terminal colon after '**Claim (W)**'. "
        "Node declarations must terminate with a colon.\n"
        "dang/x.md:1 [E_FILE_NOT_FOUND] File not found: dang/x.md\n"
        "dang/z.md:1 [E_FILE_NOT_FOUND] File not found: dang/z.md\n"
        "\n3 warning(s).\n"
    )
    for flags in ([], ["--strict-lint"]):
        proc = runner("dang", "lint", *flags, cwd=tmp_path)
        assert (proc.returncode, proc.stdout, proc.stderr) == (1, expected, ""), flags
    warned = tmp_path / "warned"
    warned.mkdir()
    (warned / "w.md").write_text("**Claim (W)** w.\n", encoding="utf-8")
    assert runner("warned", "lint", cwd=tmp_path).returncode == 0
    assert runner("warned", "lint", "--strict-lint", cwd=tmp_path).returncode == 1
    proc = runner("dang/gone.md", "lint", cwd=tmp_path)
    assert (proc.returncode, proc.stdout) == (
        1,
        "dang/gone.md:1 [E_FILE_NOT_FOUND] File not found: dang/gone.md\n",
    )
    for command in (["check"], ["edges"]):
        proc = runner("dang", *command, cwd=tmp_path)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            "Error: cannot read 'dang/x.md': No such file or directory\n",
        ), command


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_unlistable_directory_without_documents_fails_the_workspace(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-14, unlistable-dir): a directory below the root that cannot be
    listed fails the command even when it holds no document, beside a good one."""
    ws = tmp_path / "ws"
    lost = ws / "lost+found"
    lost.mkdir(parents=True)
    (ws / "good.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    lost.chmod(0)
    try:
        for command in (["lint"], ["check"], ["edges"]):
            proc = runner("ws", *command, cwd=tmp_path)
            assert (proc.returncode, proc.stdout, proc.stderr) == (
                1,
                "",
                "Error: cannot read 'ws/lost+found': Permission denied\n",
            ), command
    finally:
        lost.chmod(0o755)


def _run_bounded(
    runner: str, *args: str, cwd: Path, input: str | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """_run_package or _run_amalgam with a timeout, so a command that blocks fails."""
    if runner == "package":
        head, base = [sys.executable, "-m", "prosedag"], _PACKAGE_ENV
    else:
        head, base = [sys.executable, str(ROOT / "standalone" / "prosedag_cli.py")], _AMALGAM_ENV
    return subprocess.run(  # fixed argv: sys.executable + repo package or script
        [*head, *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**base, **(env or {})},
        input=input,
        timeout=10,
    )


_OPENING_PARSER = """\
from prosedag.ir import GraphIR


def parse(doc_path, config=None):
    with open(doc_path, encoding="utf-8") as f:
        f.read()
    return GraphIR(set(), [], {})
"""


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs os.mkfifo")
@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_discovered_path_that_is_not_a_regular_file_is_an_error_not_a_hang(
    runner: str, tmp_path: Path
) -> None:
    """Regression (P7-18, non-regular-file, non-regular-file-line): a found .md path that
    is not a regular file once links are followed (a FIFO, a link to a FIFO, a link to
    /dev/null) is never opened: every command prints the 'cannot read' line, exit 1,
    with any --parser module. An explicit input path is read as before: /dev/stdin,
    /dev/null and a process substitution, <(cat warn.md), through bash (P8-5), whose
    one warning tells a read from empty input (P9-30)."""
    good = "**Claim (A):** a.\n"
    (tmp_path / "a.md").write_text(good, encoding="utf-8")
    (tmp_path / "warn.md").write_text("# D\n\n*Decision (A):* x.\n", encoding="utf-8")
    cases = {"fifo": "p.md", "tofifo": "q.md", "null": "n.md"}
    for folder in cases:
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.md").write_text(good, encoding="utf-8")
    os.mkfifo(tmp_path / "fifo" / "p.md")
    (tmp_path / "tofifo" / "q.md").symlink_to("../fifo/p.md")
    (tmp_path / "null" / "n.md").symlink_to("/dev/null")
    (tmp_path / "opening_parser.py").write_text(_OPENING_PARSER, encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for folder, name in cases.items():
        expected = (1, "", f"Error: cannot read '{folder}/{name}': not a regular file\n")
        for command in _READ_COMMANDS:
            proc = _run_bounded(runner, folder, *command, cwd=tmp_path)
            assert (proc.returncode, proc.stdout, proc.stderr) == expected, (folder, command)
        proc = _run_bounded(
            runner, "--parser", "opening_parser", folder, "check", cwd=tmp_path, env=env
        )
        assert (proc.returncode, proc.stdout, proc.stderr) == expected, folder
    # Explicit inputs are not discovery: read as before.
    proc = _run_bounded(runner, "/dev/stdin", "check", cwd=tmp_path, input=good)
    assert proc.stdout.startswith("=== Audit (1 nodes, 0 edges) ===\n"), proc.stderr
    assert _run_bounded(runner, "/dev/null", "lint", cwd=tmp_path).stdout == "0 warnings.\n"
    bash = shutil.which("bash")
    if bash:  # only this case needs bash
        if runner == "package":
            head, base = [sys.executable, "-m", "prosedag"], _PACKAGE_ENV
        else:
            head, base = [sys.executable, str(ROOT / "standalone" / "prosedag_cli.py")], _AMALGAM_ENV
        bash_env = {k: v for k, v in base.items() if k not in ("BASH_ENV", "ENV")}
        warn_path = shlex.quote(str(tmp_path / "warn.md"))
        proc = subprocess.run(  # fixed argv: bash -c, the runner's quoted command line
            [bash, "-c", f"{shlex.join(head)} <(cat {warn_path}) lint"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            env=bash_env,
            timeout=10,
        )
        assert (
            proc.returncode,
            proc.stdout.count("[W_EMPHASIS_HEADER]"),
            proc.stdout.splitlines()[-2:],
        ) == (0, 1, ["", "1 warning(s)."]), proc.stderr
    # A dangling link keeps lint-discovered-missing and the graph commands' line.
    (tmp_path / "dang").mkdir()
    (tmp_path / "dang" / "x.md").symlink_to("gone.md")
    assert _run_bounded(runner, "dang", "lint", cwd=tmp_path).returncode == 1
    assert _run_bounded(runner, "dang", "check", cwd=tmp_path).stderr == (
        "Error: cannot read 'dang/x.md': No such file or directory\n"
    )


def _query_module(runner: str, monkeypatch: pytest.MonkeyPatch) -> Any:
    """prosedag.cli.query, or the amalgam loaded as a module."""
    if runner == "package":
        from prosedag.cli import query

        return query
    spec = importlib.util.spec_from_file_location(
        "prosedag_amalgam", ROOT / "standalone" / "prosedag_cli.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "prosedag_amalgam", module)  # for @dataclass
    spec.loader.exec_module(module)
    return module


class _ReversedScandir:
    """os.scandir listing in reverse name order: a filesystem whose order is not sorted."""

    def __init__(self, scandir: Callable[..., Any], path: Any) -> None:
        with scandir(path) as entries:
            self._entries = iter(sorted(entries, key=lambda e: e.name, reverse=True))

    def __enter__(self) -> _ReversedScandir:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def __iter__(self) -> _ReversedScandir:
        return self

    def __next__(self) -> Any:
        return next(self._entries)


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_discovery_names_the_first_unlistable_directory_in_sorted_order(
    runner: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (P7-13): the walk is depth-first in sorted order, so of two unlistable
    directories the one named does not depend on the filesystem's listing order."""
    module = _query_module(runner, monkeypatch)
    flat, deep = tmp_path / "flat", tmp_path / "deep"
    closed = [flat / "bb", flat / "aa", deep / "b", deep / "a" / "z"]
    for path in closed:
        path.mkdir(parents=True)
    (deep / "a" / "y.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    try:
        for path in closed:
            path.chmod(0)
        scandir = os.scandir
        monkeypatch.setattr(os, "scandir", lambda path=".": _ReversedScandir(scandir, path))
        for root, name in ((flat, flat / "aa"), (deep, deep / "a" / "z")):
            with pytest.raises(OSError) as raised:
                module._discover_files(root)
            assert raised.value.filename == str(name)
    finally:
        monkeypatch.undo()
        for path in closed:
            path.chmod(0o755)


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_unlistable_directory_is_named_as_found_documents_are(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P7-19): the unlistable directory's name is normalised as found
    documents are: from root '.' it is 'ws5/lock', not './ws5/lock'."""
    n19 = tmp_path / "n19"
    lock = n19 / "ws5" / "lock"
    lock.mkdir(parents=True)
    (n19 / "sub").mkdir()
    (n19 / "ws5" / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    lock.chmod(0)
    try:
        for cwd, root, name in (
            (n19, ".", "ws5/lock"),
            (n19, "./ws5", "ws5/lock"),
            (tmp_path, "n19/", "n19/ws5/lock"),
            (n19 / "sub", "..", "../ws5/lock"),
        ):
            for command in ("lint", "check"):
                proc = runner(root, command, cwd=cwd)
                assert (proc.returncode, proc.stdout, proc.stderr) == (
                    1,
                    "",
                    f"Error: cannot read '{name}': Permission denied\n",
                ), (root, command)
    finally:
        lock.chmod(0o755)


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_manifest_says_lint_exits_1_on_an_error(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Regression (P7-15): the lint entry says lint exits 1 on an error (E_FILE_NOT_FOUND,
    or an 'Error:' line for a path that cannot be read, a found path that is not a
    regular file, a file that is not UTF-8), and the exit-code note's error list names
    the unreadable and the non-regular path."""
    manifest = json.loads(runner("--schema").stdout)
    lint = next(c for c in manifest["commands"] if c["name"] == "lint")["description"]
    kept = "E_FILE_NOT_FOUND (input file missing; always exit 1)"
    assert "Exit 0, or 1 with --strict-lint when any warning is reported." not in lint
    exit_words = lint[lint.index(kept) + len(kept):]
    assert "Exit 1 on an error: E_FILE_NOT_FOUND" in exit_words
    for words in ("cannot be read", "not a regular file", "UTF-8"):
        assert words in exit_words, words
    assert exit_words.endswith(
        "with no error, exit 0, or 1 with --strict-lint when any warning is reported."
    )
    note = next(n for n in manifest["notes"] if n.startswith("Exit codes:"))
    errors = note.split("or an error (", 1)[1].split(")", 1)[0]
    for item in (
        "missing input path",
        "cannot be read",
        "not a regular file",
        "missing or invalid --config",
        "parser import failure",
        "unknown or unloadable export format",
        "node not found",
    ):
        assert item in errors, item
    assert note.endswith(
        "2 = usage error (argparse: no command, unknown argument, missing node ID)."
    )


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_manifest_says_malformed_edge_line_gives_no_f6_edge(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Regression (P8-27, malformed-edge-docstrings): the lint entry's W_MALFORMED_EDGE
    clause says the line gives no F6 edge and a citation on it still gives its edge,
    not that the parser ignores the line (f6-no-edge-words)."""
    manifest = json.loads(runner("--schema").stdout)
    lint = next(c for c in manifest["commands"] if c["name"] == "lint")["description"]
    start = lint.index("W_MALFORMED_EDGE")
    clause = lint[start:lint.index("W_UNKNOWN_QUALIFIER", start)]
    assert clause.startswith(
        "W_MALFORMED_EDGE (a line that gives no F6 [cross-boundary-edge] edge, "
        "a citation on it still gives its edge: in a paragraph whose"
    )
    for words in ("parser ignores", "is ignored", "gives no edge"):
        assert words not in clause, words


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_manifest_lint_error_list_is_open(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Regression (P8-3): the lint entry's 'Error:' list is open and names an invalid
    --config and a --parser other than the default, and exit 0 is for a run with no
    error, not 'otherwise' (which read as exit 0 on any error the list left out)."""
    manifest = json.loads(runner("--schema").stdout)
    lint = next(c for c in manifest["commands"] if c["name"] == "lint")["description"]
    kept = "E_FILE_NOT_FOUND (input file missing; always exit 1)"
    exit_words = lint[lint.index(kept) + len(kept):]
    assert "otherwise exit 0" not in exit_words
    assert exit_words == (
        ". Exit 1 on an error: E_FILE_NOT_FOUND, or an 'Error:' line (among others a "
        "path or directory that cannot be read, a found path that is not a regular "
        "file, a file that is not UTF-8 text, a missing or invalid --config, a "
        "--parser other than the default); with no error, exit 0, or 1 with "
        "--strict-lint when any warning is reported."
    )


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_manifest_names_export_formatter_errors(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Regression (P8-19, mermaid-unwritable-label): the export entry and the exit-code
    note name the exit 1 for a third-party formatter that raises and for a mermaid
    label or relation that cannot be written."""
    manifest = json.loads(runner("--schema").stdout)
    export = next(c for c in manifest["commands"] if c["name"] == "export")["description"]
    assert export.endswith(
        "Exit 1 on an unknown format, a formatter that cannot be loaded, a third-party "
        "formatter that raises an exception, or a mermaid label or relation whose "
        "str() raises."
    )
    note = next(n for n in manifest["notes"] if n.startswith("Exit codes:"))
    errors = note.split("or an error (", 1)[1].split(")", 1)[0]
    assert (
        "unknown or unloadable export format, a third-party formatter that raises, "
        "a mermaid label or relation that cannot be written, node not found"
    ) in errors


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_manifest_names_utf8_and_lint_parser_errors(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    """Regression (P9-3): the exit-code note names the exit 1 for a file that is not
    UTF-8 text and for lint with a --parser other than the default."""
    manifest = json.loads(runner("--schema").stdout)
    note = next(n for n in manifest["notes"] if n.startswith("Exit codes:"))
    errors = note.split("or an error (", 1)[1].split(")", 1)[0]
    assert (
        "a found path that is not a regular file, a file that is not UTF-8 text, "
    ) in errors
    assert (
        "parser import failure, lint with a --parser other than the default, "
    ) in errors


# stdout-explicit-handler (P8-8): the environment, and what stdout writes for the
# surrogate a file name's byte 0xff decodes to.
_HANDLER_CASES = {
    "surrogateescape-utf8": (
        {"PYTHONIOENCODING": "utf-8:surrogateescape", "LC_ALL": "en_US.UTF-8"},
        b"\xff",
    ),
    "surrogateescape-c": ({"PYTHONIOENCODING": "utf-8:surrogateescape", "LC_ALL": "C"}, b"\xff"),
    "replace": ({"PYTHONIOENCODING": ":replace", "LC_ALL": "en_US.UTF-8"}, b"?"),
    "unset-utf8": ({"LC_ALL": "en_US.UTF-8"}, _FF_ESCAPED),
    "unset-c": ({"LC_ALL": "C"}, _FF_ESCAPED),
    "no-handler": ({"PYTHONIOENCODING": "utf-8", "LC_ALL": "en_US.UTF-8"}, _FF_ESCAPED),
    "empty-handler": ({"PYTHONIOENCODING": "utf-8:", "LC_ALL": "en_US.UTF-8"}, _FF_ESCAPED),
    "strict": ({"PYTHONIOENCODING": "utf-8:strict", "LC_ALL": "en_US.UTF-8"}, _FF_ESCAPED),
    "unknown": ({"PYTHONIOENCODING": "utf-8:bogus", "LC_ALL": "en_US.UTF-8"}, _FF_ESCAPED),
}


@pytest.mark.parametrize("case", list(_HANDLER_CASES))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_stdout_keeps_a_handler_pythonioencoding_names(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, case: str
) -> None:
    """Regression (P8-8, stdout-explicit-handler): a handler other than 'strict' named in
    PYTHONIOENCODING is kept, so utf-8:surrogateescape writes the raw byte and :replace
    a '?'; with none named, or 'strict', the backslash escape holds in every locale.
    P9-15 (stdout-unknown-handler): a handler Python does not know (utf-8:bogus)
    counts as none named, so the escape, not a LookupError."""
    env, written = _HANDLER_CASES[case]
    proc = _run_bytes(runner, f"no{_FF}.md", "lint", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stderr) == (1, b""), proc.stderr
    name = b"no" + written + b".md"
    assert proc.stdout == name + b":1 [E_FILE_NOT_FOUND] File not found: " + name + b"\n"

    (tmp_path / "ff_formatter.py").write_text(_FF_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    proc = _run_bytes(
        runner,
        "a.md",
        "export",
        "--format",
        "ff_formatter:fn",
        cwd=tmp_path,
        env={**env, "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])},
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, b"x" + written + b"\n", b"")


# Runs `python -m prosedag` with the tree under test first on sys.path: -E drops
# PYTHONPATH and -I the cwd too, so `-m prosedag` would import the venv's installed
# package instead (P9-13).
_ROOT_PACKAGE_STUB = (
    "import runpy, sys; sys.path.insert(0, {root!r}); "
    "runpy.run_module('prosedag', run_name='__main__', alter_sys=True)"
)


@pytest.mark.parametrize(
    ("runner", "flag"),
    [("package", "-E"), ("package", "-I"), ("amalgam", "-E"), ("amalgam", "-I")],
)
def test_stdout_handler_ignores_an_environment_python_ignores(
    runner: str, flag: str, tmp_path: Path
) -> None:
    """Regression (P8-8, stdout-handler-ignore-env): under -E or -I, PYTHONIOENCODING
    names no handler, so stdout writes the backslash escape, as with it unset. The
    package runs from ROOT, not the venv's install (P9-13)."""
    script = (
        ["-c", _ROOT_PACKAGE_STUB.format(root=str(ROOT))]
        if runner == "package"
        else [str(ROOT / "standalone" / "prosedag_cli.py")]
    )
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env.update({"PYTHONIOENCODING": "utf-8:surrogateescape", "LC_ALL": "en_US.UTF-8"})
    proc = subprocess.run(  # fixed argv: sys.executable + repo package or script
        [sys.executable, flag, *script, f"no{_FF}.md", "lint"],
        capture_output=True,
        cwd=tmp_path,
        env=env,
    )
    assert (proc.returncode, proc.stderr) == (1, b""), proc.stderr
    assert proc.stdout == (
        b"no\\udcff.md:1 [E_FILE_NOT_FOUND] File not found: no\\udcff.md\n"
    )


_INTERRUPTING_FORMATTER = """\
def fn(ir):
    raise KeyboardInterrupt
"""


@pytest.mark.parametrize("handler", ["strict", "surrogateescape", "replace", None])
@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_in_process_main_restores_the_stdout_handler(
    runner: str, handler: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (P8-7, stdout-explicit-handler): main() gives back the stdout error
    handler it found, however it ends: a return, an exit code, a usage, config or
    duplicate-ID error, and an exception a plugin formatter raises. A host's own
    handler ('replace') comes back; a stdout with no reconfigure (None) is untouched."""
    module = _query_module(runner, monkeypatch)
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / "p62_interrupt.py").write_text(_INTERRUPTING_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "dup").mkdir()
    for name in ("a.md", "b.md"):
        (tmp_path / "dup" / name).write_text("**Claim (A):** a.\n", encoding="utf-8")
    ends: list[tuple[list[str], type[BaseException] | None]] = [
        (["a.md", "lint"], None),
        ([f"no{_FF}.md", "lint"], SystemExit),
        ([], SystemExit),
        (["--config", "gone.json", "a.md", "check"], SystemExit),
        (["dup", "check"], SystemExit),
        (["a.md", "export", "--format", "p62_interrupt:fn"], KeyboardInterrupt),
    ]
    for argv, raised in ends:
        stdout: Any = (
            io.StringIO()
            if handler is None
            else io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors=handler)
        )
        monkeypatch.setattr(sys, "stdout", stdout)
        monkeypatch.setattr(sys, "argv", ["prosedag", *argv])
        before = stdout.errors
        if raised is None:
            module.main()
        else:
            with pytest.raises(raised), contextlib.redirect_stderr(io.StringIO()):
                module.main()
        assert stdout.errors == before, (argv, stdout.errors)
        if handler is not None and argv[:1] == [f"no{_FF}.md"]:
            stdout.flush()
            assert stdout.buffer.getvalue().startswith(b"no\\udcff.md:1 "), argv


# A line feed, a carriage return and U+2028 in a file name (P8-13, P8-18).
_NAME_BREAKS = {"lf": "\n", "cr": "\r", "ls": "\u2028"}
_DUPLICATE_SITE_CASES = {
    "cross-file": {"we{b}ird.md": "**Claim (A):** a.\n", "b.md": "**Claim (A):** b.\n"},
    "in-file": {"we{b}ird.md": "**Claim (A):** a.\n\n**Claim (A):** b.\n"},
    "alias": {"q{b}q.md": "**Claim (Q):** q.\n", "a.md": "**Claim (A) [@claim:q]:** a.\n"},
}


@pytest.mark.parametrize("case", list(_DUPLICATE_SITE_CASES))
@pytest.mark.parametrize("breaks", list(_NAME_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_a_file_name_stays_on_one_duplicate_line(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    breaks: str,
    case: str,
) -> None:
    """Regression (P8-13, duplicate-site-one-line): the E_DUPLICATE_NODE_ID 'Generated
    by:' site writes a line break in the file name as a character reference, so check
    and chain print exactly what the twin whose name holds the reference prints."""
    files = _DUPLICATE_SITE_CASES[case]
    commands = [["check"], ["chain"]] if case == "cross-file" else [["check"]]
    for command in commands:
        root = tmp_path / command[0]
        _assert_odd_name_is_its_twin(runner, root, files, _NAME_BREAKS[breaks], *command)
        proc = _run_bytes(runner, "ws", *command, cwd=root / "odd", env=_STDOUT_ENVS["utf-8"])
        assert (proc.returncode, proc.stdout) == (1, b""), proc.stderr
        name = next(iter(files)).format(b={"lf": "&#10;", "cr": "&#13;", "ls": "&#8232;"}[breaks])
        topic = "Q" if case == "alias" else "A"
        assert f"\n  - '{topic}' (ws/{name}:1)\n".encode() in proc.stderr, proc.stderr
        assert len(proc.stderr.splitlines()) == 5, proc.stderr


@pytest.mark.parametrize("breaks", list(_NAME_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_a_root_pseudo_node_stays_on_one_chain_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, breaks: str
) -> None:
    """Regression (P8-18): chain writes a '<file>:root' pseudo-node's line break as a
    character reference, as edges does (P7-17); the rest of the line is unchanged."""
    from prosedag.linter import _one_line

    brk = _NAME_BREAKS[breaks]
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / f"we{brk}ird.md").write_text(
        "See [-> @claim:a (supports)].\n\n**Claim (A):** a.\n", encoding="utf-8"
    )
    proc = _run_bytes(runner, "w", "chain", cwd=tmp_path, env=_STDOUT_ENVS["utf-8"])
    assert (proc.returncode, proc.stderr) == (0, b""), proc.stderr
    assert proc.stdout == (
        "Longest path (2 nodes):\n"
        f"  1. w/we{_one_line(brk)}ird.md:root [] — \n"
        "  2. @claim:a [Claim] — A\n"
    ).encode()


_BROKEN_MESSAGE_PARSER = """\
import os

from prosedag.ir import GraphIR, NodeAttr


class Boom:
    def __str__(self):
        raise RuntimeError(os.environ["BOOM"])


def parse(doc_path, config=None):
    case = os.environ["LABEL_CASE"]
    a = "@claim:a" + (os.environ["BOOM"] if case == "id" else "")
    topics = {a: Boom() if case in ("label", "id") else "A", "@claim:b": "B"}
    rel = Boom() if case == "relation" else "supports"
    attrs = {nid: NodeAttr(type="Claim", topic=t, lead_sentence="s.") for nid, t in topics.items()}
    return GraphIR(set(attrs), [(a, "@claim:b", rel)], attrs)
"""
_BROKEN_MESSAGE_FORMATTER = """\
import os

from prosedag.formatters.mermaid import format_mermaid


def fmt(ir):
    raise RuntimeError(os.environ["BOOM"])


def mer(ir):
    return format_mermaid(ir)
"""


@pytest.mark.parametrize("breaks", list(_NAME_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_error_writes_an_exception_message_on_one_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, breaks: str
) -> None:
    """Regression (P8-20, unwritable-label-one-line): the 'Export error:' line for a
    mermaid label or relation that cannot be written, and for a failing plugin
    formatter, writes the exception's message as _one_line does: one stderr line."""
    from prosedag.linter import _one_line

    brk = _NAME_BREAKS[breaks]
    boom, ref = f"bo{brk}om", _one_line(f"bo{brk}om")
    (tmp_path / "p62parser.py").write_text(_BROKEN_MESSAGE_PARSER, encoding="utf-8")
    (tmp_path / "p62fmt.py").write_text(_BROKEN_MESSAGE_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    label = f"Export error: cannot write the label of '@claim:a': RuntimeError: {ref}"
    relation = (
        "Export error: cannot write the relation of '@claim:a' -> '@claim:b': "
        f"RuntimeError: {ref}"
    )
    plugin = f"Export error: formatter 'p62fmt:fmt' failed: RuntimeError: {ref}"
    plugin_label = "Export error: formatter 'p62fmt:mer' failed: MermaidLabelError: " + (
        label.removeprefix("Export error: ")
    )
    cases = [
        ("label", [], label),
        ("relation", [], relation),
        ("id", [], label.replace("'@claim:a'", f"'@claim:a{ref}'")),
        ("none", ["--format", "p62fmt:fmt"], plugin),
        ("label", ["--format", "p62fmt:mer"], plugin_label),
    ]
    for case, options, line in cases:
        env = {
            "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)]),
            "LABEL_CASE": case,
            "BOOM": boom,
        }
        proc = runner("--parser", "p62parser", "a.md", "export", *options, cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", line + "\n"), (
            case, options, proc.stderr,
        )


# A formatter that raises, bound to a name that holds the line break in BRK.
_BROKEN_NAME_FORMATTER = """\
import os


def _boom(ir):
    raise RuntimeError("boom")


globals()["bo" + os.environ["BRK"] + "om"] = _boom
"""
_FORMAT_VALUE_KINDS = {
    "unknown": "me{b}rmaid",
    "unloadable": "no{b}mod:fmt",
    "plugin": "p69fmt:bo{b}om",
}


@pytest.mark.parametrize("kind", list(_FORMAT_VALUE_KINDS))
@pytest.mark.parametrize("breaks", list(_NAME_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_format_value_stays_on_one_export_error_line(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    breaks: str,
    kind: str,
) -> None:
    """Regression (P9-10, format-name-one-line, export-error-one-line): the 'Export
    error:' line for an unknown, an unloadable or a failing --format value writes a
    line break in that value as _one_line does: one stderr line."""
    from prosedag.linter import _one_line

    brk = _NAME_BREAKS[breaks]
    value, written = (_FORMAT_VALUE_KINDS[kind].format(b=b) for b in (brk, _one_line(brk)))
    line = {
        "unknown": f"Unknown format '{written}'. Built-ins: json, mermaid. "
        "Or pass a module path: 'pkg.module:function'.",
        "unloadable": f"cannot load formatter '{written}': ModuleNotFoundError: "
        f"No module named {'no' + brk + 'mod'!r}",
        "plugin": f"formatter '{written}' failed: RuntimeError: boom",
    }[kind]
    (tmp_path / "p69fmt.py").write_text(_BROKEN_NAME_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)]), "BRK": brk}
    proc = runner("a.md", "export", "--format", value, cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        1, "", f"Export error: {line}\n"
    ), proc.stderr


# Formatters whose output cannot be turned into text.
_UNPRINTABLE_OUTPUT_FORMATTER = """\
class Boom:
    def __str__(self):
        raise RuntimeError("boom")


class BoomStr(str):
    def __str__(self):
        raise RuntimeError("boom")


class IntStr:
    def __str__(self):
        return 1


def ret_obj(ir):
    return Boom()


def ret_str_subclass(ir):
    return BoomStr("x")


def ret_non_string(ir):
    return IntStr()
"""
_UNPRINTABLE_OUTPUTS = {
    "obj": "RuntimeError: boom",
    "str_subclass": "RuntimeError: boom",
    "non_string": "TypeError: __str__ returned non-string (type int)",
}


@pytest.mark.parametrize("kind", list(_UNPRINTABLE_OUTPUTS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_formatter_output_whose_str_raises_gets_one_export_error_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, kind: str
) -> None:
    """Regression (P9-4, formatter-output-str): a plugin formatter whose output's str()
    raises gets the 'formatter ... failed:' line and exit 1, not a traceback."""
    (tmp_path / "p69fmt.py").write_text(_UNPRINTABLE_OUTPUT_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    name = f"p69fmt:ret_{kind}"
    proc = runner("a.md", "export", "--format", name, cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        1, "", f"Export error: formatter '{name}' failed: {_UNPRINTABLE_OUTPUTS[kind]}\n"
    ), proc.stderr


# Line breaks the parser keeps in a topic (it folds \n and \r to a space).
_TOPIC_BREAKS = {"ls": "\u2028", "ps": "\u2029", "nel": "\x85"}


@pytest.mark.parametrize("breaks", list(_TOPIC_BREAKS))
@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_line_break_in_a_topic_stays_on_one_duplicate_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, breaks: str
) -> None:
    """Regression (P9-16, duplicate-topic-one-line): the E_DUPLICATE_NODE_ID 'Generated
    by:' site writes a line break in the topic as a character reference: the message
    keeps its five lines."""
    from prosedag.linter import _one_line

    brk = _TOPIC_BREAKS[breaks]
    (tmp_path / "t").mkdir()
    for name in ("x.md", "y.md"):
        (tmp_path / "t" / name).write_text(f"**Claim (A{brk}B):** a.\n", encoding="utf-8")
    proc = runner("t", "check", cwd=tmp_path)
    topic = f"A{_one_line(brk)}B"
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        1,
        "",
        "E_DUPLICATE_NODE_ID: Colliding ID '@claim:a-b'\n"
        "Generated by:\n"
        f"  - '{topic}' (t/x.md:1)\n"
        f"  - '{topic}' (t/y.md:1)\n"
        "Hint: Topics longer than 64 chars must differ within the first "
        "64 characters, or assign explicit aliases [@VAR-A] / [@VAR-B].\n",
    ), proc.stderr


_INERT_PATH_DOC = """\
**Claim (A):** a.

**Claim (B):** b [-> f`x`.md#@claim:a (supports)].

**Claim (C):** c [-> f![i](p.png).md#@claim:a (supports)].

**Claim (D):** d [-> f<span>.md#@claim:a (supports)].

**Claim (E):** e [-> f<http://x.y>.md#@claim:a (supports)].

**Claim (F):** f [-> f\\[a.md#@claim:a (supports)].

**Claim (G):** g [-> f\\]a.md#@claim:a (supports)].

**Claim (H):** h [-> f&#91;a.md#@claim:a (supports)].

**Claim (I):** i [-> f&#93;a.md#@claim:a (supports)].

**Claim (J):** j [-> `f.md`#@claim:a (supports)].

**Claim (K):** k [->f`x`.md#@claim:a (supports)].

**Claim (L):** l [-> f`x`.md#@claim:a].

**Claim (M):** m [-> f`x`.md#@claim:a, @claim:a (refutes)].

**Claim (N):** n [-> f`x`.md#@claim:a

**Claim (O):** o [-> f[a.md#@claim:a (supports)].
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_inert_part_in_a_cited_path_is_no_target(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P8-30, citation-inert-path): a path holding a code span, image,
    autolink, HTML tag or escaped bracket is no Target; no output holds NUL."""
    (tmp_path / "doc.md").write_text(_INERT_PATH_DOC, encoding="utf-8")
    runs = {
        name: runner("doc.md", *command, cwd=tmp_path)
        for name, command in [
            ("edges", ["edges"]),
            ("lint", ["lint"]),
            ("check", ["check"]),
            ("json", ["check", "--json"]),
            ("refs", ["refs"]),
            ("export", ["export", "--format", "json"]),
        ]
    }
    for proc in runs.values():
        assert "\x00" not in proc.stdout + proc.stderr
        assert "\\u0000" not in proc.stdout
    assert runs["edges"].stdout.splitlines()[2:] == [
        f"{'@claim:m':<35} --(refutes)--> @claim:a",
        f"{'@claim:o':<35} --(supports)--> @claim:a",
    ]
    assert runs["lint"].stdout.splitlines()[0] == (
        "doc.md:25 [W_MALFORMED_CITATION] 'f`x`.md#@claim:a' in a citation is not a "
        "target and is ignored. A target is '@ID' or 'path#@ID', and a relation "
        "follows the targets as '(rel)'."
    )
    assert runs["lint"].stdout.count("[W_") == 1
    report = json.loads(runs["json"].stdout)
    codes = [(f["code"], f.get("node"), f.get("cited_file")) for f in report["findings"]]
    orphans = [("E_ORPHAN_NODE", f"@claim:{c}", None) for c in "bcdefghijkln"]
    assert codes == [*orphans, ("E_FILE_NOT_FOUND", "@claim:a", "f[a.md")]


_CLOSING_FORMATTER = """\
import sys


def boom(ir, **kw):
    sys.stdout.close()
    raise RuntimeError("boom")
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_formatter_that_closes_stdout_gets_one_export_error_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P9-11): main()'s handler restore on a stdout a plugin formatter
    closed raises no ValueError traceback; the formatter's one 'Export error:' line
    and exit 1 stand."""
    (tmp_path / "p68close.py").write_text(_CLOSING_FORMATTER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = runner("a.md", "export", "--format", "p68close:boom", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        1,
        "",
        "Export error: formatter 'p68close:boom' failed: RuntimeError: boom\n",
    )


@pytest.mark.parametrize("unbuffered", [False, True], ids=["buffered", "unbuffered"])
@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_handler_restore_on_a_closed_pipe_gives_no_traceback(
    runner: str, unbuffered: bool, tmp_path: Path
) -> None:
    """Regression (P9-14): main()'s handler restore flushes stdout first; on a pipe
    whose reader is gone that flush's BrokenPipeError is left to the shutdown flush to
    report (exit 120), with no traceback from main()'s finally. The read end is closed
    before the run, so the first flush gets EPIPE.

    Regression (NM-1, local_docs/node_metadata/triage.md): with PYTHONUNBUFFERED set,
    as many Docker images set it, the first print raises the BrokenPipeError inside
    the command; it ends the same way. The variable is set or removed explicitly, so
    the result does not depend on the environment the suite runs in."""
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    script = (
        ["-m", "prosedag"] if runner == "package" else [str(ROOT / "standalone" / "prosedag_cli.py")]
    )
    env = dict(_PACKAGE_ENV if runner == "package" else _AMALGAM_ENV)
    env.pop("PYTHONUNBUFFERED", None)
    if unbuffered:
        env["PYTHONUNBUFFERED"] = "1"
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        proc = subprocess.run(  # fixed argv: sys.executable + repo package or script
            [sys.executable, *script, "a.md", "check"],
            stdout=write_end,
            stderr=subprocess.PIPE,
            text=True,
            cwd=tmp_path,
            env=env,
            timeout=30,
        )
    finally:
        os.close(write_end)
    assert proc.returncode == 120, proc.stderr
    assert "Traceback" not in proc.stderr, proc.stderr
    assert "BrokenPipeError" in proc.stderr, proc.stderr


@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_lint_any_e_code_exits_1_without_strict_lint(
    runner: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Regression (P9-2, lint-error-class): lint exits 1 without --strict-lint on any
    diagnostic whose code starts with E_, not only E_FILE_NOT_FOUND; the printed lines
    and the summary are unchanged."""
    module = _query_module(runner, monkeypatch)
    if runner == "package":
        import prosedag.linter as linter  # _cmd_lint imports lint from it when it runs
    else:
        linter = module
    made_up = linter.LintWarning("E_MADE_UP", "made up", 1, "a.md")
    monkeypatch.setattr(linter, "lint", lambda doc_path, config=None: [made_up])
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["prosedag", "a.md", "lint"])
    with pytest.raises(SystemExit) as raised:
        module.main()
    assert raised.value.code == 1
    assert capsys.readouterr().out == "a.md:1 [E_MADE_UP] made up\n\n1 warning(s).\n"


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_parser_with_no_callable_parse_is_an_import_error(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P10-1, parser-no-parse): a --parser module that imports but has no
    callable parse (missing, or not callable) gives the import failure's line with a
    reason, exit 1, checked when it loads: before the input path is looked at."""
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "s72int.py").write_text("parse = 5\n", encoding="utf-8")
    (tmp_path / "s72none.py").write_text("x = 1\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    cases = [
        ("json", "ok.md", "check"),
        ("json", "missing.md", "check"),
        ("prosedag.parsers", "ok.md", "check"),
        ("s72int", "ok.md", "check"),
        ("s72int", "ok.md", "edges"),
        ("s72int", "ok.md", "export"),
        ("s72none", "ok.md", "check"),
    ]
    for parser, doc, command in cases:
        proc = run("--parser", parser, doc, command, cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Cannot import parser '{parser}': module has no callable 'parse'\n",
        ), (parser, doc, command)


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_parser_name_stays_on_one_error_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P11-2, parser-name-one-line): every line that writes the --parser
    value is written as _one_line writes a name, reason included, so it stays one
    stderr line: both Cannot import parser lines and lint's not-supported line."""
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for brk in ("\n", "\r", "\u2028"):
        ref = f"&#{ord(brk)};"
        name = f"a{brk}b"
        wanted = {
            "check": f"Cannot import parser 'a{ref}b': No module named {name!r}\n",
            "lint": (
                f"Error: lint checks the default grammar only; --parser 'a{ref}b' "
                "is not supported (omit --parser, or pass prosedag.parsers.markdown_parser)\n"
            ),
        }
        for command, stderr in wanted.items():
            proc = run("--parser", name, "ok.md", command, cwd=tmp_path, env=env)
            assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", stderr), (brk, command)
        (tmp_path / f"p{brk}m.py").write_text("x = 1\n", encoding="utf-8")
        proc = run("--parser", f"p{brk}m", "ok.md", "check", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Cannot import parser 'p{ref}m': module has no callable 'parse'\n",
        ), brk
        module = f"s72raise{ord(brk)}"
        (tmp_path / f"{module}.py").write_text(
            f'raise ImportError("x" + chr({ord(brk)}) + "y")\n', encoding="utf-8"
        )
        proc = run("--parser", module, "ok.md", "check", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Cannot import parser '{module}': x{ref}y\n",
        ), brk
    # A name with no line-splitting character prints as before.
    proc = run("--parser", "nosuch", "ok.md", "check", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        1,
        "",
        "Cannot import parser 'nosuch': No module named 'nosuch'\n",
    )


@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_path_error_with_no_errno_writes_the_exception_text(
    runner: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (P10-4, pass10-scope): both path cannot be read lines write
    e.strerror or e, as _read_error does, so an OSError with no errno writes its
    text, not None; one with a strerror keeps it."""
    module = _query_module(runner, monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    stat = Path.stat
    for raised, reason in (
        (OSError("weird"), "weird"),
        (PermissionError(13, "Permission denied"), "Permission denied"),
    ):

        def stat_fails(self: Path, *args: Any, error: OSError = raised, **kwargs: Any) -> Any:
            if str(self) == "a.md":
                raise error
            return stat(self, *args, **kwargs)

        for command in ("check", "lint"):
            with monkeypatch.context() as patched:
                patched.setattr(Path, "stat", stat_fails)
                patched.setattr(sys, "argv", ["prosedag", "a.md", command])
                with pytest.raises(SystemExit) as exited:
                    module.main()
            assert exited.value.code == f"Error: path cannot be read: 'a.md': {reason}", (
                command
            )


@pytest.mark.parametrize("runner", ["package", "amalgam"])
def test_unencodable_handler_name_counts_as_none_named(
    runner: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (P10-8, pass10-scope): a PYTHONIOENCODING handler name that
    codecs.lookup_error rejects with a ValueError (a lone surrogate raises
    UnicodeEncodeError) counts as none named, as an unknown one does: stdout writes a
    backslash escape and gets its 'strict' handler back."""
    module = _query_module(runner, monkeypatch)
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8:" + _FF)
    monkeypatch.chdir(tmp_path)
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "argv", ["prosedag", f"no{_FF}.md", "lint"])
    with pytest.raises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
        module.main()
    stdout.flush()
    assert stdout.buffer.getvalue().startswith(b"no\\udcff.md:1 ")
    assert stdout.errors == "strict"


_FORMAT_OVERRIDING_FORMATTER = """\
class E(Exception):
    def __format__(self, spec):
        raise RuntimeError("no format")


class F(Exception):
    def __format__(self, spec):
        return "FORMATTED"


class Output:
    def __init__(self, error):
        self.error = error

    def __str__(self):
        raise self.error


def e(ir):
    raise E("msg")


def f(ir):
    raise F("msg")


def oe(ir):
    return Output(E("msg"))


def of(ir):
    return Output(F("msg"))
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_error_writes_the_exception_str_not_its_format(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P10-10, export-error-exc-text): the plugin-failure line writes the
    exception text as str(e), never format(e, ""), so a class that overrides __format__
    prints its str() text, whether the formatter raises it or its output's str() does."""
    (tmp_path / "s73exc.py").write_text(_FORMAT_OVERRIDING_FORMATTER, encoding="utf-8")
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for name, kind in (("e", "E"), ("f", "F"), ("oe", "E"), ("of", "F")):
        proc = runner("ok.md", "export", "--format", f"s73exc:{name}", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Export error: formatter 's73exc:{name}' failed: {kind}: msg\n",
        ), name


_TEXTLESS_EXCEPTION_FORMATTER = """\
def _no_text(self):
    raise RuntimeError("no text")


class G(Exception):
    __str__ = _no_text


class H(Exception):
    def __str__(self):
        return 1


Odd = type("G\\u2028x", (Exception,), {"__str__": _no_text})


class Output:
    def __init__(self, error):
        self.error = error

    def __str__(self):
        raise self.error


def g(ir):
    raise G("msg")


def h(ir):
    raise H("msg")


def og(ir):
    return Output(G("msg"))


def oh(ir):
    return Output(H("msg"))


def odd(ir):
    raise Odd("msg")
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_error_ends_at_the_type_name_when_str_raises(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P10-12, export-error-exc-text): when the exception's str() raises,
    the plugin-failure line ends at the type name, exit 1, not a traceback, whether the
    formatter raises it or its output's str() does; the line is still one line."""
    (tmp_path / "s73nostr.py").write_text(_TEXTLESS_EXCEPTION_FORMATTER, encoding="utf-8")
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for name, kind in (("g", "G"), ("h", "H"), ("og", "G"), ("oh", "H"), ("odd", "G&#8232;x")):
        proc = runner("ok.md", "export", "--format", f"s73nostr:{name}", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Export error: formatter 's73nostr:{name}' failed: {kind}\n",
        ), name


_STR_SUBCLASS_FORMATTER = """\
class Inner(str):
    def __str__(self):
        return "INNER-STR"


class Outer:
    def __str__(self):
        return Inner("raw-inner")


def outer(ir):
    return Outer()
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_formatter_output_str_subclass_is_printed_raw(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P10-11, formatter-output-str): a plugin output whose __str__ returns
    a str subclass prints that string's own text, as print writes it, not the text
    the subclass's __str__ gives."""
    (tmp_path / "s73inner.py").write_text(_STR_SUBCLASS_FORMATTER, encoding="utf-8")
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = runner("ok.md", "export", "--format", "s73inner:outer", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, "raw-inner\n", "")


_S75_VALUE_ERROR_PARSER = 'raise ValueError("s75 parser import")\n'


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_parser_name_empty_or_relative_is_an_import_error_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P11-7, parser-name-precheck): an empty --parser name and one that
    starts with '.' give a Cannot import parser line, exit 1, checked before the import
    and before the path is looked at; only ImportError is caught around the import, so
    a plugin module whose own code raises ValueError still ends in a traceback."""
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "s75valerr.py").write_text(_S75_VALUE_ERROR_PARSER, encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    relative = "relative module names are not supported"
    cases = [
        ("", "ok.md", "check", "Cannot import parser '': empty module name"),
        ("", "missing.md", "check", "Cannot import parser '': empty module name"),
        (".x", "ok.md", "check", f"Cannot import parser '.x': {relative}"),
        (".", "ok.md", "check", f"Cannot import parser '.': {relative}"),
        ("..x", "ok.md", "check", f"Cannot import parser '..x': {relative}"),
        (".x", "missing.md", "check", f"Cannot import parser '.x': {relative}"),
        (".x", "ok.md", "export", f"Cannot import parser '.x': {relative}"),
        (".a\u2028b", "ok.md", "check", f"Cannot import parser '.a&#8232;b': {relative}"),
    ]
    for parser, doc, command, line in cases:
        proc = runner("--parser", parser, doc, command, cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", line + "\n"), (
            parser,
            doc,
            command,
        )
    proc = runner("--parser", "s75valerr", "ok.md", "check", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout) == (1, ""), proc.stderr
    assert "Traceback" in proc.stderr
    assert proc.stderr.splitlines()[-1] == "ValueError: s75 parser import"


_S75_STR_SUBCLASS_TEXT_FORMATTER = """\
class T(str):
    def __radd__(self, other):
        raise RuntimeError("radd")


class TH(str):
    def __radd__(self, other):
        return "HRADD"


class TF(str):
    def __format__(self, spec):
        return "TFMT"


class TS(str):
    def __str__(self):
        return "TSTR"


class R(Exception):
    def __str__(self):
        return T("text")


class RH(Exception):
    def __str__(self):
        return TH("text")


class RF(Exception):
    def __str__(self):
        return TF("text")


class RS(Exception):
    def __str__(self):
        return TS("text")


class Output:
    def __str__(self):
        raise R()


def r(ir):
    raise R()


def rh(ir):
    raise RH()


def rf(ir):
    raise RF()


def rs(ir):
    raise RS()


def out(ir):
    return Output()
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_error_text_is_a_plain_str(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P11-10, export-load-exc-text): the plugin-failure line writes str(e)
    made a plain str, so a str subclass the exception's __str__ returns neither breaks
    the line (__radd__) nor changes it (__radd__, __format__, __str__), whether the
    formatter raises it or its output's str() does."""
    (tmp_path / "s75strsub.py").write_text(
        _S75_STR_SUBCLASS_TEXT_FORMATTER, encoding="utf-8"
    )
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for name, kind in (("r", "R"), ("rh", "RH"), ("rf", "RF"), ("rs", "RS"), ("out", "R")):
        proc = runner("ok.md", "export", "--format", f"s75strsub:{name}", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Export error: formatter 's75strsub:{name}' failed: {kind}: text\n",
        ), name


_S75_LOAD_EXCEPTIONS = """\
class G(Exception):
    def __str__(self):
        raise RuntimeError("no text")


class F(Exception):
    def __format__(self, spec):
        return "FORMATTED"


class E(Exception):
    def __format__(self, spec):
        raise RuntimeError("no format")


class T(str):
    def __radd__(self, other):
        raise RuntimeError("radd")


class R(Exception):
    def __str__(self):
        return T("text")
"""

# Runs the CLI with importlib.metadata.entry_points replaced: argv is
# <where> <kind> <runner> <cli args...>. where "metadata" makes entry_points() raise
# s75loadexc.<kind>("x"); "load" gives the entry point s75ep, whose module
# s75load_<kind> raises it at import. runner is "package" or the amalgam path.
_S75_ENTRY_POINT_PROBE = """
import importlib
import importlib.metadata as md
import runpy
import sys

where, kind, runner = sys.argv[1], sys.argv[2], sys.argv[3]


def entry_points(**kw):
    if where == "metadata":
        raise getattr(importlib.import_module("s75loadexc"), kind)("x")
    return [md.EntryPoint("s75ep", f"s75load_{kind}:fn", "prosedag.formatters")]


md.entry_points = entry_points
sys.argv = [runner, *sys.argv[4:]]
if runner == "package":
    runpy.run_module("prosedag", run_name="__main__")
else:
    runpy.run_path(runner, run_name="__main__")
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_formatter_load_lines_write_the_exception_text(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P11-11, export-load-exc-text, export-load-entry-points): the
    cannot load formatter, cannot load formatter plugin and cannot read formatter
    entry points lines write the exception as str(e) made a plain str: never
    format(e, ""), and the type name alone when str(e) raises, exit 1, not a
    traceback."""
    (tmp_path / "s75loadexc.py").write_text(_S75_LOAD_EXCEPTIONS, encoding="utf-8")
    texts = {"G": "G", "F": "F: x", "E": "E: x", "R": "R: text"}
    for kind in texts:
        (tmp_path / f"s75load_{kind}.py").write_text(
            f'from s75loadexc import {kind}\n\nraise {kind}("x")\n', encoding="utf-8"
        )
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    path = os.pathsep.join([str(tmp_path), str(ROOT)])
    for kind, text in texts.items():
        export_format = f"s75load_{kind}:fn"
        proc = runner(
            "ok.md", "export", "--format", export_format, cwd=tmp_path,
            env={"PYTHONPATH": path},
        )
        assert (proc.returncode, proc.stdout, proc.stderr) == (
            1,
            "",
            f"Export error: cannot load formatter '{export_format}': {text}\n",
        ), kind
    target = "package" if runner is _run_package else str(ROOT / "standalone" / "prosedag_cli.py")
    lines = {
        "metadata": "Export error: cannot read formatter entry points: {}\n",
        "load": "Export error: cannot load formatter plugin 's75ep': {}\n",
    }
    for where, line in lines.items():
        for kind, text in texts.items():
            proc = subprocess.run(  # fixed argv: sys.executable + probe
                [sys.executable, "-c", _S75_ENTRY_POINT_PROBE, where, kind, target,
                 "ok.md", "export", "--format", "s75ep"],
                capture_output=True,
                text=True,
                cwd=tmp_path,
                env={**_AMALGAM_ENV, "PYTHONPATH": path},
            )
            assert (proc.returncode, proc.stdout, proc.stderr) == (
                1, "", line.format(text)
            ), (where, kind)


_S75_PADDED_SOURCE_PARSER = """\
from prosedag.ir import GraphIR

EDGES = [
    (" \\t@claim:ww\\u3000 ", "@claim:a", "supports"),
    ("  x#y/t.md:root\\t", "@claim:a", "refutes"),
    (" @claim:w\\u2028w ", "@claim:a", "cites"),
]


def parse(doc_path, config=None):
    return GraphIR(
        nodes={"@claim:a"}, edges=list(EDGES), attrs={}, refs={}, cross_edges=CROSS
    )
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_shows_an_orphan_edge_source_stripped(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P11-1, orphan-source-stripped, orphan-strip-cli): check shows an
    orphan edge's source stripped of surrounding whitespace, as binding keeps it, in
    the Orphan edges: line (still written through _one_line), in check --json's
    orphan_edges array and in the E_ORPHAN_EDGE findings' sources; the target and
    relation stay as they are, and a cross-boundary edge keeps its wording."""
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    (tmp_path / "s75pad.py").write_text(
        _S75_PADDED_SOURCE_PARSER + "\nCROSS = []\n", encoding="utf-8"
    )
    (tmp_path / "s75padx.py").write_text(
        _S75_PADDED_SOURCE_PARSER + "\nCROSS = [EDGES[0]]\n", encoding="utf-8"
    )
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    sources = ["@claim:ww", "x#y/t.md:root", "@claim:w\u2028w"]
    relations = ["supports", "refutes", "cites"]
    for parser, first in (("s75pad", "Typed edge"), ("s75padx", "Cross-boundary edge")):
        messages = [f"{first} 'supports' has no source node"] + [
            f"Typed edge '{rel}' has no source node" for rel in relations[1:]
        ]
        proc = runner("--parser", parser, "ok.md", "check", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stderr) == (1, ""), (parser, proc.stderr)
        lines = proc.stdout.splitlines()
        at = lines.index("Orphan edges:  [FAIL] 3")
        assert lines[at + 1 : at + 4] == [
            f"  {src} →({rel})→ @claim:a: {message}"
            for src, rel, message in zip(
                ["@claim:ww", "x#y/t.md:root", "@claim:w&#8232;w"],
                relations,
                messages,
                strict=True,
            )
        ], parser
        proc = runner("--parser", parser, "ok.md", "check", "--json", cwd=tmp_path, env=env)
        assert (proc.returncode, proc.stderr) == (1, ""), (parser, proc.stderr)
        report = json.loads(proc.stdout)
        assert report["orphan_edges"] == [
            [src, "@claim:a", rel] for src, rel in zip(sources, relations, strict=True)
        ], parser
        findings = [f for f in report["findings"] if f["code"] == "E_ORPHAN_EDGE"]
        assert [(f["source"], f["target"], f["relation"], f["message"]) for f in findings] == [
            (src, "@claim:a", rel, message)
            for src, rel, message in zip(sources, relations, messages, strict=True)
        ], parser


_S77_NAME_EXCEPTIONS = """\
class TH(str):
    def __radd__(self, other):
        return "HRADD"


class TR(str):
    def __radd__(self, other):
        raise RuntimeError("radd")


class TF(str):
    def __format__(self, spec):
        return "TFMT"


class TS(str):
    def __str__(self):
        return "TSTR"


class NHG(Exception):
    def __str__(self):
        raise RuntimeError("no text")


class NHR(Exception):
    def __str__(self):
        raise RuntimeError("no text")


class NHF(Exception):
    pass


class NHS(Exception):
    pass


NHG.__name__ = TH("NHG")
NHR.__name__ = TR("NHR")
NHF.__name__ = TF("NHF")
NHS.__name__ = TS("NHS")


def fn(ir, **kwargs):
    raise globals()[KIND]("x")
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_error_type_name_is_a_plain_str(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P12-3, exc-type-name-plain): the shared export-error helper writes
    the exception's type name as a plain str, so a class whose __name__ is a str
    subclass changes or breaks neither the cannot load formatter line nor the
    formatter failed: line, whether str(e) raises (the type name alone) or works."""
    texts = {"NHG": "NHG", "NHR": "NHR", "NHF": "NHF: x", "NHS": "NHS: x"}
    for kind in texts:
        (tmp_path / f"s77nh_{kind}.py").write_text(
            _S77_NAME_EXCEPTIONS + f'\nKIND = "{kind}"\n', encoding="utf-8"
        )
        (tmp_path / f"s77nhload_{kind}.py").write_text(
            f'from s77nh_{kind} import {kind}\n\nraise {kind}("x")\n', encoding="utf-8"
        )
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    for kind, text in texts.items():
        for export_format, line in (
            (f"s77nhload_{kind}:fn", "cannot load formatter '{}': {}"),
            (f"s77nh_{kind}:fn", "formatter '{}' failed: {}"),
        ):
            proc = runner("ok.md", "export", "--format", export_format, cwd=tmp_path, env=env)
            assert (proc.returncode, proc.stdout, proc.stderr) == (
                1,
                "",
                "Export error: " + line.format(export_format, text) + "\n",
            ), export_format


# A --parser plugin whose node @claim:a has a topic (S77_WHERE=label), or whose edge
# @claim:a -> @claim:b has a relation (S77_WHERE=relation), whose __str__ raises
# the exception class named by S77_KIND.
_S77_MERMAID_LABEL_PARSER = """\
import os

from prosedag.ir import GraphIR, NodeAttr


class T(str):
    def __radd__(self, other):
        raise RuntimeError("radd")


class TH(str):
    def __radd__(self, other):
        return "HRADD"


class TR(str):
    def __radd__(self, other):
        raise RuntimeError("radd")


class TF(str):
    def __format__(self, spec):
        return "TFMT"


class TS(str):
    def __str__(self):
        return "TSTR"


class G(Exception):
    def __str__(self):
        raise RuntimeError("no text")


class F(Exception):
    def __format__(self, spec):
        return "FORMATTED"


class R(Exception):
    def __str__(self):
        return T("text")


class NHG(G):
    pass


class NHR(G):
    pass


class NHF(Exception):
    pass


class NHS(Exception):
    pass


NHG.__name__ = TH("NHG")
NHR.__name__ = TR("NHR")
NHF.__name__ = TF("NHF")
NHS.__name__ = TS("NHS")


class Value:
    def __str__(self):
        raise globals()[os.environ["S77_KIND"]]("x")


def parse(doc_path, config=None):
    where = os.environ["S77_WHERE"]
    topic = Value() if where == "label" else "A"
    rel = Value() if where == "relation" else "supports"
    attrs = {
        "@claim:a": NodeAttr(type="Claim", topic=topic, lead_sentence="a."),
        "@claim:b": NodeAttr(type="Claim", topic="B", lead_sentence="b."),
    }
    return GraphIR(set(attrs), [("@claim:a", "@claim:b", rel)], attrs, {}, [])
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_mermaid_unwritable_label_writes_the_exception_text(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P12-4, mermaid-label-exc-helper): mermaid's cannot write the label
    and cannot write the relation lines write the exception through the shared
    export-error helper: the type name alone when str(e) raises, exit 1, not a
    traceback; neither a __format__ override nor a str subclass (the text's or the
    type name's) changes the line."""
    (tmp_path / "s77mlabel.py").write_text(_S77_MERMAID_LABEL_PARSER, encoding="utf-8")
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    path = os.pathsep.join([str(tmp_path), str(ROOT)])
    texts = {
        "G": "G", "F": "F: x", "R": "R: text",
        "NHG": "NHG", "NHR": "NHR", "NHF": "NHF: x", "NHS": "NHS: x",
    }
    lines = {
        "label": "Export error: cannot write the label of '@claim:a': ",
        "relation": "Export error: cannot write the relation of '@claim:a' -> '@claim:b': ",
    }
    for where, line in lines.items():
        for kind, text in texts.items():
            env = {"PYTHONPATH": path, "S77_WHERE": where, "S77_KIND": kind}
            proc = runner(
                "--parser", "s77mlabel", "ok.md", "export", "--format", "mermaid",
                cwd=tmp_path, env=env,
            )
            assert (proc.returncode, proc.stdout, proc.stderr) == (
                1, "", line + text + "\n"
            ), (where, kind)


# Exception classes whose metaclass's __name__ (and __qualname__) is no str or
# raises, raised with 'x' by the formatter fn, by a --parser plugin's topic or
# relation (S78_WHERE), or at import by s78load; S78_KIND names the class.
_S78_META_EXCEPTIONS = """\
import os

from prosedag.ir import GraphIR, NodeAttr


class MI(type):
    @property
    def __name__(cls):
        return 5


class MR(type):
    @property
    def __name__(cls):
        raise RuntimeError("no name")


class MQ(type):
    def __getattribute__(cls, name):
        if name in ("__name__", "__qualname__"):
            return 5
        return super().__getattribute__(name)


class MPL(Exception, metaclass=type("MP", (type,), {})):
    pass


class MNI(Exception, metaclass=MI):
    pass


class MRE(Exception, metaclass=MR):
    pass


class MNG(Exception, metaclass=MI):
    def __str__(self):
        raise RuntimeError("no text")


class MQI(Exception, metaclass=MQ):
    pass


def _raise():
    raise globals()[os.environ["S78_KIND"]]("x")


def fn(ir, **kwargs):
    _raise()


class Value:
    def __str__(self):
        _raise()


def parse(doc_path, config=None):
    where = os.environ["S78_WHERE"]
    topic = Value() if where == "label" else "A"
    rel = Value() if where == "relation" else "supports"
    attrs = {
        "@claim:a": NodeAttr(type="Claim", topic=topic, lead_sentence="a."),
        "@claim:b": NodeAttr(type="Claim", topic="B", lead_sentence="b."),
    }
    return GraphIR(set(attrs), [("@claim:a", "@claim:b", rel)], attrs, {}, [])
"""


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_error_type_name_from_the_class(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P13-2, exc-type-name-real): the shared export-error helper takes
    the exception's type name from the class itself, so a metaclass whose __name__
    is no str (or __getattribute__ gives no str for __name__ and __qualname__) or
    raises changes or breaks neither the cannot load formatter, the formatter
    failed: nor mermaid's cannot write the label / relation line, exit 1, not a
    traceback, whether str(e) raises (the type name alone) or works."""
    (tmp_path / "s78meta.py").write_text(_S78_META_EXCEPTIONS, encoding="utf-8")
    (tmp_path / "s78load.py").write_text("from s78meta import _raise\n\n_raise()\n", encoding="utf-8")
    (tmp_path / "ok.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    path = os.pathsep.join([str(tmp_path), str(ROOT)])
    texts = {"MNI": "MNI: x", "MRE": "MRE: x", "MNG": "MNG", "MQI": "MQI: x", "MPL": "MPL: x"}
    cases = [
        (("ok.md", "export", "--format", "s78load:fn"), {},
         "cannot load formatter 's78load:fn': "),
        (("ok.md", "export", "--format", "s78meta:fn"), {},
         "formatter 's78meta:fn' failed: "),
        (("--parser", "s78meta", "ok.md", "export", "--format", "mermaid"),
         {"S78_WHERE": "label"}, "cannot write the label of '@claim:a': "),
        (("--parser", "s78meta", "ok.md", "export", "--format", "mermaid"),
         {"S78_WHERE": "relation"}, "cannot write the relation of '@claim:a' -> '@claim:b': "),
    ]
    for args, extra, line in cases:
        for kind, text in texts.items():
            env = {"PYTHONPATH": path, "S78_KIND": kind, **extra}
            proc = runner(*args, cwd=tmp_path, env=env)
            assert (proc.returncode, proc.stdout, proc.stderr) == (
                1, "", "Export error: " + line + text + "\n"
            ), (args, extra, kind)


_S77_ONE_LINE_PARSER = """\
from pathlib import Path

from prosedag.ir import GraphIR, NodeAttr


def _attr(path, aliases=()):
    return NodeAttr(
        type="Claim", topic="T", lead_sentence="t.", aliases=list(aliases),
        source_file=path,
    )


def parse(doc_path, config=None):
    if Path(doc_path).name == "two.md":
        attrs = {"@claim:t": _attr(doc_path)}
        edges = [("@claim:t", "@claim:a", "supports")]
        refs = {"@claim:a": [(3, "@claim:t")]}
    else:
        attrs = {
            "@claim:a": _attr(doc_path, ["@A1"]),
            "@claim:c\\u2028C": _attr(doc_path, ["@AMB\\nX"]),
            "@claim:d": _attr(doc_path, ["@AMB\\nX"]),
            "@claim:e\\nE": _attr(doc_path),
        }
        edges = [
            ("@claim:o1", " \\t@claim:a\\u3000 ", "supports"),
            ("@claim:o2", "f.md#@claim:zz", "supports"),
            ("@claim:o3", "@claim:q\\nFAKE", "sup\\nports"),
            ("@claim:o4", "@A1", "refutes"),
            ("@claim:o5", " f.md#g#x ", "cites"),
            ("@claim:a", "@AMB\\nX", "supports"),
            ("@claim:a", "@claim:gone\\u2028G", "rel\\nx"),
            (" @claim:a\\n", "@claim:gone2", "supports"),
            ("@claim:a", "x\\ny.md#@claim:c\\u2028C", "supports"),
        ]
        refs = {"@claim:gone\\nR": [(5, "@claim:a")]}
    return GraphIR(set(attrs), edges, attrs, refs, [])
"""

_S77_ONE_LINE_CHECK = """\
=== Workspace Audit (2 files, 5 nodes, 10 edges) ===
Cycles:        [PASS] 0
Orphans:       [FAIL] 2
  @claim:d
  @claim:e&#10;E
Citations:     [INFO] 2 sites, 1 resolved (refs --json lists each)
Orphan edges:  [FAIL] 5
  @claim:o1 →(supports)→ @claim:a: Typed edge 'supports' has no source node
  @claim:o2 →(supports)→ @claim:zz: Typed edge 'supports' has no source node
  @claim:o3 →(sup&#10;ports)→ @claim:q&#10;FAKE: Typed edge 'sup&#10;ports' has no source node
  @claim:o4 →(refutes)→ @claim:a: Typed edge 'refutes' has no source node
  @claim:o5 →(cites)→ f.md#g#x: Typed edge 'cites' has no source node
Ambiguous:     [FAIL] 1
  @AMB&#10;X: declared by @claim:c&#8232;C, @claim:d
Dangling edges:[FAIL] 2
  @claim:a →(rel&#10;x)→ @claim:gone&#8232;G
   @claim:a&#10; →(supports)→ @claim:gone2
Dangling refs: [FAIL] 1
  @claim:gone&#10;R  (ws/one.md:5 ← @claim:a)
Provenance:    [FAIL] 1
  @claim:c&#8232;C: cited in 'x&#10;y.md' but defined in 'ws/one.md'  (edge:@claim:a)
"""

_S77_ONE_LINE_ORPHANS = [
    ["@claim:o1", "@claim:a", "supports"],
    ["@claim:o2", "@claim:zz", "supports"],
    ["@claim:o3", "@claim:q\nFAKE", "sup\nports"],
    ["@claim:o4", "@claim:a", "refutes"],
    ["@claim:o5", "f.md#g#x", "cites"],
]


@pytest.mark.parametrize("runner", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_edges_refs_write_names_on_one_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P12-5, edge-endpoints-one-line, check-lines-one-line): check's text
    finding lines and the rows of edges and refs write every name through _one_line,
    so each stays one line; the orphan target shows as edges shows it (stripped, an
    alias as its canonical ID, an unbound file qualifier dropped, a bare name holding
    '#' in its written form), in the text line, orphan_edges and the findings."""
    (tmp_path / "s77oneline.py").write_text(_S77_ONE_LINE_PARSER, encoding="utf-8")
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "one.md").write_text("one\n", encoding="utf-8")
    (tmp_path / "ws" / "two.md").write_text("two\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    args = ("--parser", "s77oneline", "ws")
    proc = runner(*args, "check", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, _S77_ONE_LINE_CHECK, "")
    proc = runner(*args, "check", "--json", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stderr) == (1, "")
    report = json.loads(proc.stdout)
    assert report["orphan_edges"] == _S77_ONE_LINE_ORPHANS
    findings = [f for f in report["findings"] if f["code"] == "E_ORPHAN_EDGE"]
    assert [(f["source"], f["target"], f["relation"], f["message"]) for f in findings] == [
        (u, v, rel, f"Typed edge '{rel}' has no source node")
        for u, v, rel in _S77_ONE_LINE_ORPHANS
    ]
    proc = runner(*args, "edges", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stderr) == (0, "")
    rows = proc.stdout.splitlines()
    assert len(rows) == 12, rows
    assert f"{'@claim:o3':<35} --(sup&#10;ports)--> @claim:q&#10;FAKE" in rows
    assert f"{'@claim:a':<35} --(rel&#10;x)--> @claim:gone&#8232;G" in rows
    assert f"{'@claim:o2':<35} --(supports)--> @claim:zz" in rows
    proc = runner(*args, "refs", cwd=tmp_path, env=env)
    assert (proc.returncode, proc.stdout, proc.stderr) == (
        0,
        "@claim:a  (1 citations)\n"
        "    line 3  ← @claim:t\n"
        "@claim:gone&#10;R  (1 citations)  [unresolved]\n"
        "    line 5  ← @claim:a\n",
        "",
    )


# ---------------------------------------------------------------------------
# Relation classes: CLI (S17 [causal-acyclicity])
# ---------------------------------------------------------------------------

_RC_CONFIG = {"relation_classes": {"next_state": "flow"}}


def _rc_workspace(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str]:
    ws = tmp_path / "ws"
    ws.mkdir(parents=True)
    for name, text in files.items():
        (ws / name).write_text(text, encoding="utf-8")
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps(_RC_CONFIG), encoding="utf-8")
    return ws, str(cfg)


_FLOW_LOOP = (
    "**Decision (C):** c [-> @decision:d (next_state)].\n\n"
    "**Decision (D):** d [-> @decision:c (next_state)].\n"
)
_CAUSAL_LOOP = (
    "**Claim (A):** a [-> @claim:b (supports)].\n\n"
    "**Claim (B):** b [-> @claim:a (supports)].\n"
)


def test_check_reports_a_flow_cycle_without_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, cfg = _rc_workspace(tmp_path, {"a.md": _FLOW_LOOP})
    code, out = _run_main([str(ws), "--config", cfg, "check"], monkeypatch, capsys)
    assert code == 0
    lines = out.splitlines()
    assert "Cycles:        [PASS] 0" in lines
    assert "Flow cycles:   [INFO] 1" in lines
    assert "  @decision:c -> @decision:d -> @decision:c" in lines
    code, out = _run_main([str(ws), "--config", cfg, "check", "--json"], monkeypatch, capsys)
    data = json.loads(out)
    assert code == 0
    assert data["cycles"] is None
    assert data["flow_cycles"] == [
        [["@decision:c", "@decision:d"], ["@decision:d", "@decision:c"]]
    ]
    assert data["findings"] == []
    # without the config the same document is a causal cycle
    code, out = _run_main([str(ws), "check", "--json"], monkeypatch, capsys)
    data = json.loads(out)
    assert code == 1
    assert data["flow_cycles"] == []
    assert [f["code"] for f in data["findings"]] == ["E_CYCLE"]


def test_check_without_flow_cycles_has_no_flow_line_and_empty_json_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, cfg = _rc_workspace(tmp_path, {"a.md": _CAUSAL_LOOP})
    code, out = _run_main([str(ws), "--config", cfg, "check"], monkeypatch, capsys)
    assert code == 1
    assert "Flow cycles" not in out
    _, out = _run_main([str(ws), "--config", cfg, "check", "--json"], monkeypatch, capsys)
    data = json.loads(out)
    assert data["flow_cycles"] == []
    assert [f["code"] for f in data["findings"]] == ["E_CYCLE"]


def test_check_causal_cycle_beside_flow_cycle_fails_with_one_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, cfg = _rc_workspace(tmp_path, {"a.md": _CAUSAL_LOOP + "\n" + _FLOW_LOOP})
    code, out = _run_main([str(ws), "--config", cfg, "check", "--json"], monkeypatch, capsys)
    data = json.loads(out)
    assert code == 1
    assert [f["code"] for f in data["findings"]] == ["E_CYCLE"]
    assert len(data["flow_cycles"]) == 1


def test_cycles_command_flow_cycles_are_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, cfg = _rc_workspace(tmp_path / "flow", {"a.md": _FLOW_LOOP})
    code, out = _run_main([str(ws), "--config", cfg, "cycles"], monkeypatch, capsys)
    assert code == 0
    assert out.splitlines() == [
        "DAG: yes (0 cycles)",
        "Flow cycles (allowed): 1",
        "  @decision:c -> @decision:d -> @decision:c",
    ]
    code, out = _run_main([str(ws), "cycles"], monkeypatch, capsys)  # no config
    assert code == 1
    assert "Flow cycles" not in out
    ws2, cfg2 = _rc_workspace(tmp_path / "both", {"a.md": _CAUSAL_LOOP + "\n" + _FLOW_LOOP})
    code, out = _run_main([str(ws2), "--config", cfg2, "cycles"], monkeypatch, capsys)
    assert code == 1
    assert out.splitlines()[0].startswith("DAG: NO")
    assert "Flow cycles (allowed): 1" in out


def test_chain_ignores_flow_edges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (
        "**Claim (A):** a [-> @claim:b (supports)].\n\n"
        "**Claim (B):** b [-> @claim:c (next_state)].\n\n"
        "**Claim (C):** c [-> @claim:a (next_state)].\n"
    )
    ws, cfg = _rc_workspace(tmp_path, {"a.md": text})
    code, out = _run_main([str(ws), "--config", cfg, "chain"], monkeypatch, capsys)
    assert code == 0
    assert out.splitlines()[0] == "Longest path (2 nodes):"


def test_workspace_causal_cycle_across_files_beside_a_flow_cycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, cfg = _rc_workspace(
        tmp_path,
        {
            "a.md": "**Claim (A):** a [-> @claim:b (supports)].\n",
            "b.md": "**Claim (B):** b [-> @claim:a (supports)].\n\n" + _FLOW_LOOP,
        },
    )
    code, out = _run_main([str(ws), "--config", cfg, "check", "--json"], monkeypatch, capsys)
    data = json.loads(out)
    assert code == 1
    assert [f["code"] for f in data["findings"]] == ["E_CYCLE"]
    assert len(data["flow_cycles"]) == 1


def test_export_mermaid_dashes_flow_edges_and_json_carries_the_classes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ws, cfg = _rc_workspace(tmp_path, {"a.md": _FLOW_LOOP})
    args = [str(ws), "--config", cfg, "export", "--format"]
    _, out = _run_main([*args, "mermaid"], monkeypatch, capsys)
    assert '-. "next_state" .->' in out
    assert '-- "next_state" -->' not in out
    _, out = _run_main([*args, "json"], monkeypatch, capsys)
    assert json.loads(out)["relation_classes"] == {"next_state": "flow"}
    _, out = _run_main([str(ws), "export", "--format", "mermaid"], monkeypatch, capsys)
    assert '-- "next_state" -->' in out


# ---------------------------------------------------------------------------
# Node metadata: check --strict-metadata (S19 [metadata-policy]), export, config errors
# ---------------------------------------------------------------------------

_META_CONFIG = {
    "metadata": {"Claim": {"due": {"kind": "date"}, "status": {"values": ["open", "done"]}}}
}
_META_DOC = (
    "# Doc\n\n"
    "**Claim (A):** a. [-> @claim:b (supports)]\n\n"
    "> [meta: status] open\n"  # 5 ok
    "> [meta: due] soon\n"  # 6 invalid
    "> [meta: due] 2026-01-01\n"  # 7 repeat: duplicate only
    "> [meta: bogus] x\n"  # 8 unknown
    "> [meta: bogus] y\n\n"  # 9 repeat
    "**Claim (B):** b.\n\n"
    "> [meta: status] maybe\n"  # 13 invalid
)


def _meta_workspace(tmp_path: Path, doc: str = _META_DOC) -> Path:
    (tmp_path / "a.md").write_text(doc, encoding="utf-8")
    (tmp_path / "graph_config.json").write_text(json.dumps(_META_CONFIG), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_strict_metadata_json_and_exit_codes(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    ws = _meta_workspace(tmp_path)
    plain = run("a.md", "check", "--json", cwd=ws)
    assert plain.returncode == 0, plain.stdout + plain.stderr
    report = json.loads(plain.stdout)
    assert report["unknown_metadata_keys"] == [] and report["invalid_metadata_values"] == []
    assert "Metadata:" not in run("a.md", "check", cwd=ws).stdout

    strict = run("a.md", "check", "--json", "--strict-metadata", cwd=ws)
    assert strict.returncode == 1, strict.stdout + strict.stderr
    report = json.loads(strict.stdout)
    assert [(f, ln) for f, ln, _ in report["unknown_metadata_keys"]] == [("a.md", 8)]
    assert [(f, ln) for f, ln, _ in report["invalid_metadata_values"]] == [("a.md", 6), ("a.md", 13)]
    assert [(f["code"], f["category"], f["line"]) for f in report["findings"]] == [
        ("E_UNKNOWN_METADATA_KEY", "unknown_metadata_keys", 8),
        ("E_INVALID_METADATA_VALUE", "invalid_metadata_values", 6),
        ("E_INVALID_METADATA_VALUE", "invalid_metadata_values", 13),
    ]
    # The graph is the same as without the flag.
    for key in ("nodes", "edges", "orphans", "cycles"):
        assert report[key] == json.loads(plain.stdout)[key]


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_strict_metadata_text_lists_one_line_per_finding(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    ws = _meta_workspace(tmp_path)
    proc = run("a.md", "check", "--strict-metadata", cwd=ws)
    assert proc.returncode == 1
    lines = proc.stdout.splitlines()
    at = lines.index("Metadata:      [FAIL] 3")
    assert [ln.split()[0] for ln in lines[at + 1 : at + 4]] == ["a.md:8", "a.md:6", "a.md:13"]
    assert len(lines) == at + 4


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_strict_metadata_passes_clean_metadata_and_reads_no_schema_as_open(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    ws = _meta_workspace(
        tmp_path,
        "# D\n\n**Claim (A):** a.\n\n> [meta: status] open\n\n"
        "**Claim (B):** b. [-> @claim:a (supports)]\n\n> [meta: due] 2026-02-28\n",
    )
    proc = run("a.md", "check", "--strict-metadata", cwd=ws)
    assert proc.returncode == 0, proc.stdout
    assert "Metadata:" not in proc.stdout
    # A type with no entry (Goal) and no "*" entry is not checked, in a workspace too.
    (ws / "b.md").write_text(
        "# B\n\n**Goal (G):** g. [-> @claim:a (supports)]\n\n> [meta: any] x\n", encoding="utf-8"
    )
    proc = run(".", "check", "--json", "--strict-metadata", cwd=ws)
    assert proc.returncode == 0, proc.stdout
    assert json.loads(proc.stdout)["unknown_metadata_keys"] == []


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_check_strict_metadata_over_a_workspace_names_each_file(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    ws = _meta_workspace(tmp_path, "# A\n\n**Claim (A):** a.\n\n> [meta: bogus] x\n")
    (ws / "b.md").write_text(
        "# B\n\n**Claim (B):** b. [-> @claim:a (supports)]\n\n> [meta: due] never\n", encoding="utf-8"
    )
    proc = run(".", "check", "--json", "--strict-metadata", cwd=ws)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    assert [(f, ln) for f, ln, _ in report["unknown_metadata_keys"]] == [("a.md", 5)]
    assert [(f, ln) for f, ln, _ in report["invalid_metadata_values"]] == [("b.md", 5)]
    text = run(".", "check", "--strict-metadata", cwd=ws).stdout
    assert "Metadata:      [FAIL] 2" in text


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_export_json_carries_metadata_with_sorted_keys(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    ws = _meta_workspace(tmp_path, "# D\n\n**Claim (A):** a.\n\n> [meta: z] 1\n> [meta: a] 2\n")
    proc = run("a.md", "export", "--format", "json", cwd=ws)
    assert proc.returncode == 0, proc.stderr
    attrs = json.loads(proc.stdout)["attrs"]["@claim:a"]
    assert list(attrs["metadata"]) == ["a", "z"] and attrs["metadata"] == {"a": "2", "z": "1"}
    assert attrs["extra"] == {}


@pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])
def test_malformed_metadata_config_exits_1_with_one_error_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text('{"metadata": {"Claim": {"k": {"kind": "text"}}}}', encoding="utf-8")
    for command in (["check"], ["lint"], ["check", "--strict-metadata"]):
        proc = run("a.md", "--config", str(bad), *command, cwd=tmp_path)
        assert proc.returncode == 1, proc.stdout + proc.stderr
        assert proc.stderr.startswith(f"Error: invalid config file '{bad}': 'metadata' must be ")
        assert len(proc.stderr.strip().splitlines()) == 1
        assert proc.stdout == ""


# ===========================================================================
# F8 [ref-citation] and the H_UNTYPED_ARROW hint through the CLI (ref_keyword step 3)
# ===========================================================================

_HINT_DOC = "**Claim (A):** a.\n\n**Claim (B):** b [-> @claim:a, @claim:a] [-> @claim:a (supports)].\n"
_HINT_LINE = (
    "t.md:3 [H_UNTYPED_ARROW] hint: '[-> @claim:a, @claim:a]' cites @claim:a, @claim:a "
    "with no relation, which adds no edge; write '[ref: @claim:a, @claim:a]'\n"
)
_BOTH_RUNNERS = pytest.mark.parametrize("run", [_run_package, _run_amalgam], ids=["package", "amalgam"])


@_BOTH_RUNNERS
def test_lint_prints_a_hint_with_its_label_and_counts_it_apart_from_warnings(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    (tmp_path / "t.md").write_text(_HINT_DOC, encoding="utf-8")
    proc = run("t.md", "lint", cwd=tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == _HINT_LINE + "\n0 warning(s), 1 hint(s).\n"
    # A warning beside the hint: both lines, both counts.
    (tmp_path / "t.md").write_text(_HINT_DOC + "\nx [->@claim:a (supports)].\n", encoding="utf-8")
    proc = run("t.md", "lint", cwd=tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == _HINT_LINE.rstrip("\n")
    assert lines[1].startswith("t.md:5 [W_UNSPACED_ARROW] ")
    assert lines[-1] == "1 warning(s), 1 hint(s)."


@_BOTH_RUNNERS
def test_lint_with_no_hint_keeps_its_summary(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    (tmp_path / "t.md").write_text("**Claim (A):** a.\n\n**Claim (B):** b [ref: @claim:a].\n")
    assert run("t.md", "lint", cwd=tmp_path).stdout == "0 warnings.\n"
    (tmp_path / "t.md").write_text("**Claim (A):** a [->@claim:a (supports)].\n", encoding="utf-8")
    assert run("t.md", "lint", cwd=tmp_path).stdout.endswith("\n1 warning(s).\n")


@_BOTH_RUNNERS
def test_strict_lint_exits_0_with_hints_only_and_1_with_a_warning(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    doc = tmp_path / "t.md"
    doc.write_text(_HINT_DOC, encoding="utf-8")
    for flags in ([], ["--strict-lint"]):
        proc = run("t.md", "lint", *flags, cwd=tmp_path)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    doc.write_text(_HINT_DOC + "\nx [->@claim:a (supports)].\n", encoding="utf-8")
    assert run("t.md", "lint", cwd=tmp_path).returncode == 0
    proc = run("t.md", "lint", "--strict-lint", cwd=tmp_path)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "1 warning(s), 1 hint(s)." in proc.stdout


@_BOTH_RUNNERS
def test_no_hint_for_a_citation_with_a_dropped_item(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """rk-review-rulings (1): it draws W_MALFORMED_CITATION, and the hint comes after the fix."""
    (tmp_path / "t.md").write_text(
        "**Claim (A):** a.\n\n**Claim (B):** b [-> @claim:a, junk].\n", encoding="utf-8"
    )
    proc = run("t.md", "lint", "--strict-lint", cwd=tmp_path)
    assert proc.returncode == 1
    assert "[W_MALFORMED_CITATION]" in proc.stdout and "H_UNTYPED_ARROW" not in proc.stdout
    assert proc.stdout.endswith("\n1 warning(s).\n")


@_BOTH_RUNNERS
def test_check_is_unchanged_by_hints(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    (tmp_path / "t.md").write_text(_HINT_DOC, encoding="utf-8")
    (tmp_path / "r.md").write_text(_HINT_DOC.replace("[-> @claim:a, @claim:a]", "[ref: @claim:a, @claim:a]"))
    plain = run("t.md", "check", "--json", cwd=tmp_path)
    ref = run("r.md", "check", "--json", cwd=tmp_path)
    assert plain.returncode == ref.returncode == 0, plain.stdout + plain.stderr
    assert json.loads(plain.stdout) == json.loads(ref.stdout)
    assert "H_UNTYPED_ARROW" not in plain.stdout and "hint" not in plain.stdout.lower()


@_BOTH_RUNNERS
def test_lead_sentence_drops_a_citation_ref_bracket_and_keeps_a_prose_one(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """rk-review-rulings (3), through export --format json."""
    (tmp_path / "t.md").write_text(
        "**Claim (A):** a [ref: @claim:b]. More.\n\n"
        "**Claim (B):** see [ref: Smith 2020]. More.\n\n"
        "**Claim (C):** c [ref: @claim:a (supports)]. More.\n",
        encoding="utf-8",
    )
    proc = run("t.md", "export", "--format", "json", cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    attrs = json.loads(proc.stdout)["attrs"]
    assert attrs["@claim:a"]["lead_sentence"] == "a ."
    assert attrs["@claim:b"]["lead_sentence"] == "see [ref: Smith 2020]."
    assert attrs["@claim:c"]["lead_sentence"] == "c ."


# Each opens no reference citation in the inline prose stream (S6 [citation-grammar],
# *Inline prose stream*), so its bracket stays in the lead sentence as rendered.
_LEAD_PROSE_REF_BRACKETS = {
    "`[ref: @claim:a]`": "[ref: @claim:a]",
    "\\[ref: @claim:a]": "[ref: @claim:a]",
    "&#91;ref: @claim:a]": "[ref: @claim:a]",
    "[*ref*: @claim:a]": "[ref: @claim:a]",
    "[**ref:** @claim:a]": "[ref: @claim:a]",
    "[ref: `@claim:a`]": "[ref: @claim:a]",
}


@_BOTH_RUNNERS
def test_lead_sentence_reads_a_ref_bracket_from_the_inline_prose_stream(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (RK-18): a '[ref:' bracket is dropped from the lead sentence only when
    the parser reads it as a citation, not when its rendered text looks like one."""
    kept = list(_LEAD_PROSE_REF_BRACKETS.items())
    lines = ["**Claim (A):** a."]
    lines += [f"**Claim (K{n}):** k {written} z. More." for n, (written, _) in enumerate(kept)]
    lines += [
        "**Claim (R):** r [ref: @claim:a] z. More.",
        "**Claim (M):** m [ref: @claim:a (supports)] z. More.",
    ]
    (tmp_path / "t.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    proc = run("t.md", "export", "--format", "json", cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    attrs = json.loads(proc.stdout)["attrs"]
    for n, (written, shown) in enumerate(kept):
        assert attrs[f"@claim:k{n}"]["lead_sentence"] == f"k {shown} z.", written
    assert attrs["@claim:r"]["lead_sentence"] == "r z."
    assert attrs["@claim:m"]["lead_sentence"] == "m z."


@_BOTH_RUNNERS
def test_reference_citation_gives_a_ref_and_no_edge(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    (tmp_path / "t.md").write_text(
        "**Claim (A):** a.\n\n**Claim (B):** b [ref: @claim:a] [ref: @claim:a (supports)].\n",
        encoding="utf-8",
    )
    data = json.loads(run("t.md", "export", "--format", "json", cwd=tmp_path).stdout)
    assert data["refs"] == {"@claim:a": [[3, "@claim:b"]]}
    assert [e for e in data["edges"] if e[2] != "contains"] == []
