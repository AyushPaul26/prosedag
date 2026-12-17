"""Shared CLI runner, parity setup, and path helpers for split integration test modules."""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import io
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from prosedag.cli.query import main

# Sample paths
SAMPLES_DIR = Path(__file__).parent.parent / "samples"


DEMO = SAMPLES_DIR / "argument.md"


ADR = SAMPLES_DIR / "adr.md"


INVALID_GRAPH = SAMPLES_DIR / "invalid_graph.md"


WORKSPACE_DIR = SAMPLES_DIR / "workspace"


ROOT = Path(__file__).parent.parent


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


@functools.cache
def _cached_amalgam_module() -> Any:
    """Load standalone/prosedag_cli.py once in-process."""
    spec = importlib.util.spec_from_file_location(
        "prosedag_amalgam", ROOT / "standalone" / "prosedag_cli.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["prosedag_amalgam"] = module  # for @dataclass
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def _cli_process_state(
    args: tuple[str, ...],
    cwd: Path | None,
    env: dict[str, str] | None = None,
    *,
    clear_io_env: bool = False,
) -> Iterator[None]:
    """Isolate argv, cwd, sys.path, env, and non-prosedag sys.modules for in-process runs."""
    saved_argv = sys.argv
    saved_cwd = Path.cwd() if cwd is not None else None
    saved_path = list(sys.path)
    saved_modules = set(sys.modules)
    saved_env: dict[str, str | None] = {}
    if clear_io_env:
        for key in ("PYTHONIOENCODING", "PYTHONUTF8"):
            saved_env[key] = os.environ.pop(key, None)
    sys.argv = ["prosedag", *args]
    if cwd is not None:
        os.chdir(cwd)
    if env:
        if "PYTHONPATH" in env:
            extra = [p for p in env["PYTHONPATH"].split(os.pathsep) if p]
            sys.path[:0] = extra
            importlib.invalidate_caches()
        for key, val in env.items():
            if key != "PYTHONPATH":
                saved_env.setdefault(key, os.environ.get(key))
                os.environ[key] = val
    try:
        yield
    finally:
        sys.argv = saved_argv
        if saved_cwd is not None:
            os.chdir(saved_cwd)
        sys.path[:] = saved_path
        for key, old_val in saved_env.items():
            if old_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_val
        for name in list(sys.modules):
            if name not in saved_modules and not name.startswith("prosedag"):
                sys.modules.pop(name, None)


def _run_main_capturing(main_fn: Callable[[], None], out: Any, err: Any) -> int:
    """Invoke main_fn() with redirected stdout/stderr and return its exit code."""
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main_fn()
        except SystemExit as exc:
            if isinstance(exc.code, int):
                return exc.code
            if exc.code is None:
                return 0
            err.write(str(exc.code) + "\n")
            return 1
    return 0


def _invoke_main(
    main_fn: Callable[[], None],
    args: tuple[str, ...],
    cwd: Path | None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    out, err = io.StringIO(), io.StringIO()
    with _cli_process_state(args, cwd, env):
        code = _run_main_capturing(main_fn, out, err)
    return subprocess.CompletedProcess(
        args=["prosedag", *args], returncode=code, stdout=out.getvalue(), stderr=err.getvalue()
    )


def _run_package_inproc(
    *args: str, cwd: Path | None = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return _invoke_main(main, args, cwd, env)


def _run_amalgam_inproc(
    *args: str, cwd: Path | None = ROOT, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return _invoke_main(_cached_amalgam_module().main, args, cwd, env)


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
    ["check", "--strict-qualifiers"],
    ["lint"],
]


_PARITY_DOCS = {
    "unknown-qualifier": _UNKNOWN_QUALIFIER_DOC,
    "user-qualifier": _USER_QUALIFIER_DOC,
}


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


def _one_error_line(proc: subprocess.CompletedProcess[str], line: str) -> None:
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", line + "\n")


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


def _empty_parser_run(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    """runner(--parser empty_parser, *args) in tmp_path: a parser that opens no file."""
    (tmp_path / "empty_parser.py").write_text(_EMPTY_PARSER, encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    return runner("--parser", "empty_parser", *args, cwd=tmp_path, env=env)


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
    if runner in (_run_package, _run_package_inproc):
        base = _PACKAGE_ENV
        argv = [sys.executable, "-m", "prosedag"]
    elif runner in (_run_amalgam, _run_amalgam_inproc):
        base = _AMALGAM_ENV
        argv = [sys.executable, str(ROOT / "standalone" / "prosedag_cli.py")]
    else:
        raise ValueError(f"Unknown runner: {runner!r}")
    cleared = {k: v for k, v in base.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    return subprocess.run(  # fixed argv: sys.executable + repo package or script
        [*argv, *args], capture_output=True, cwd=cwd, env={**cleared, **env}
    )


def _run_bytes_inproc(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    *args: str,
    cwd: Path | None = ROOT,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run runner's main() in-process, capturing raw UTF-8 stdout and stderr bytes.

    Clears PYTHONIOENCODING/PYTHONUTF8 before applying env (matching _run_bytes),
    wraps stdout with errors='strict' so main()'s reconfigure(errors='backslashreplace')
    is exercised, and wraps stderr with errors='backslashreplace' (matching CPython's
    stderr and SystemExit(str) encoding), both with newline='\n' to preserve raw '\r'.
    """
    if runner in (_run_package, _run_package_inproc):
        main_fn: Callable[[], None] = main
    elif runner in (_run_amalgam, _run_amalgam_inproc):
        main_fn = _cached_amalgam_module().main
    else:
        raise ValueError(f"Unknown runner: {runner!r}")
    out_buf, err_buf = io.BytesIO(), io.BytesIO()
    out = io.TextIOWrapper(out_buf, encoding="utf-8", errors="strict", newline="\n")
    err = io.TextIOWrapper(err_buf, encoding="utf-8", errors="backslashreplace", newline="\n")
    try:
        with _cli_process_state(args, cwd, env, clear_io_env=True):
            code = _run_main_capturing(main_fn, out, err)
    finally:
        if not out.closed:
            out.flush()
            out.detach()
        if not err.closed:
            err.flush()
            err.detach()
    return subprocess.CompletedProcess(
        args=["prosedag", *args],
        returncode=code,
        stdout=out_buf.getvalue(),
        stderr=err_buf.getvalue(),
    )


_FF = os.fsdecode(b"\xff")  # '\udcff'


def _query_module(runner: str, monkeypatch: pytest.MonkeyPatch) -> Any:
    """prosedag.cli.query, or the amalgam loaded as a module."""
    del monkeypatch
    if runner == "package":
        from prosedag.cli import query

        return query
    return _cached_amalgam_module()


