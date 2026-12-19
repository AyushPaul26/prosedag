"""OS and subprocess boundary tests: PYTHONHASHSEED, encodings, pipes, FIFOs, permissions, symlinks."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _cli_helpers import (
    _AMALGAM_ENV,
    _CITATIONS_NONE,
    _EMPTY_AUDIT,
    _FF,
    _PACKAGE_ENV,
    _STDOUT_ENVS,
    _USER_QUALIFIER_DOC,
    ADR,
    DEMO,
    ROOT,
    WORKSPACE_DIR,
    _empty_parser_run,
    _one_error_line,
    _query_module,
    _run_amalgam,
    _run_amalgam_inproc,
    _run_bytes,
    _run_package,
    _run_package_inproc,
)

_TYPO_DOC = "# Doc\n\n**Rial (x):** typo.\n"


_CYCLE_3 = ROOT / "tests" / "graph" / "05_cycle_3_node.md"


_SEED_CASES = {
    "argument-chain": (DEMO, ["chain"]),
    "cycle-check-json": (_CYCLE_3, ["check", "--json"]),
    "cycle-cycles": (_CYCLE_3, ["cycles"]),
    "adr-check": (ADR, ["check"]),
    "argument-edges": (DEMO, ["edges"]),
    "workspace-refs-json": (WORKSPACE_DIR, ["refs", "--json"]),
    "argument-export-json": (DEMO, ["export", "--format", "json"]),
    "argument-export-mermaid": (DEMO, ["export"]),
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
    for seed in ("1", "2", "3"):
        result = runner(str(doc), *args, env={"PYTHONHASHSEED": seed})
        assert "Traceback" not in result.stderr, result.stderr
        outputs.add((result.returncode, result.stdout, result.stderr))
    assert len(outputs) == 1, outputs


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
    for seed in ("1", "2", "3"):
        proc = runner(str(tmp_path), "check", env={"PYTHONHASHSEED": seed})
        assert proc.returncode == 1
        assert "E_DUPLICATE_NODE_ID: Colliding ID '@claim:alpha'" in proc.stderr, proc.stderr


_UNINSPECTABLE_NAMES = ["a" * 5000, "b" * 300 + "/c"]


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


_READ_COMMANDS = [
    ["check"],
    ["lint"],
    ["edges"],
    ["export"],
    ["ancestors", "@claim:a"],
]


def _assert_read_error(tmp_path: Path, bad: Path, given: str, name: str) -> None:
    """Each command on `given` exits 1 with an 'Error' line naming `name`, no traceback."""
    for run in (_run_package_inproc, _run_amalgam_inproc):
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_undecodable_message_gives_a_byte_offset(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P6-27): the UTF-8 message says 'byte offset' for the 0-based e.start;
    the 0xff here is the 18th byte. After a leading byte-order mark the offset still
    counts from the start of the file, the mark's three bytes included (S14
    [immutable-syntax])."""
    body = b"**Claim (A):** a \xff\xfe.\n"
    (tmp_path / "b.md").write_bytes(body)
    (tmp_path / "bom.md").write_bytes(b"\xef\xbb\xbf" + body)
    for name, offset in (("b.md", 17), ("bom.md", 20)):
        for command in (["check"], ["lint"]):
            proc = runner(name, *command, cwd=tmp_path)
            assert proc.returncode == 1, proc.stdout
            assert proc.stderr == (
                f"Error: '{name}' is not UTF-8 text: cannot decode at byte offset {offset}\n"
            )


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


def _run_package_inproc_py314(
    *args: str, cwd: Path | None = ROOT
) -> subprocess.CompletedProcess[str]:
    with pytest.MonkeyPatch.context() as mp:
        _quiet_pathlib(mp)
        return _run_package_inproc(*args, cwd=cwd)


def _run_amalgam_inproc_py314(
    *args: str, cwd: Path | None = ROOT
) -> subprocess.CompletedProcess[str]:
    with pytest.MonkeyPatch.context() as mp:
        _quiet_pathlib(mp)
        return _run_amalgam_inproc(*args, cwd=cwd)


_PY314_RUNNERS = pytest.mark.parametrize(
    "runner",
    [
        _run_package_inproc,
        _run_amalgam_inproc,
        _run_package_inproc_py314,
        _run_amalgam_inproc_py314,
    ],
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


_EMPTY_WORKSPACE_AUDIT = (
    "=== Workspace Audit (2 files, 0 nodes, 0 edges) ===\n"
    "Cycles:        [PASS] 0\nOrphans:       [PASS] 0\n"
    + _CITATIONS_NONE
    + "Dangling edges:[PASS] 0\nDangling refs: [PASS] 0\n"
)


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


