"""Amalgam build, staleness, AST-conflict guards, and amalgam-vs-package parity."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from _cli_helpers import (
    _PARITY_COMMANDS,
    _PARITY_DOCS,
    _UNKNOWN_QUALIFIER_DOC,
    ROOT,
    _parity_setup,
    _run_amalgam,
    _run_amalgam_inproc,
    _run_package_inproc,
)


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


@pytest.mark.parametrize("bad_config", ['{"types": 5}', "{not json"])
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


@pytest.mark.parametrize("command", _PARITY_COMMANDS, ids=" ".join)
@pytest.mark.parametrize("doc_name", list(_PARITY_DOCS))
@pytest.mark.parametrize("branch", _CONFIG_BRANCHES)
def test_amalgam_matches_package(
    branch: str, doc_name: str, command: list[str], tmp_path: Path
) -> None:
    argv, cwd = _parity_setup(tmp_path, doc_name, branch)
    amalgam = _run_amalgam_inproc(*argv, *command, cwd=cwd)
    package = _run_package_inproc(*argv, *command, cwd=cwd)
    assert "Traceback" not in package.stderr, package.stderr
    assert (amalgam.returncode, amalgam.stdout, amalgam.stderr) == (
        package.returncode,
        package.stdout,
        package.stderr,
    )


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


