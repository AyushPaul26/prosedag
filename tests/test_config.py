"""CLI config loading, branch precedence, error handling, and isolation tests."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _cli_helpers import (
    _PARITY_COMMANDS,
    ROOT,
    _empty_parser_run,
    _one_error_line,
    _parity_setup,
    _run_amalgam_inproc,
    _run_package_inproc,
)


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
        _run_package_inproc(*argv, "check", "--strict-qualifiers", cwd=cwd),
        _run_amalgam_inproc(*argv, "check", "--strict-qualifiers", cwd=cwd),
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
        _run_package_inproc(str(doc), "--config", missing, *argv),
        _run_amalgam_inproc(str(doc), "--config", missing, *argv),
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
        _run_package_inproc(*argv, *command, cwd=cwd),
        _run_amalgam_inproc(*argv, *command, cwd=cwd),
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
        _run_package_inproc(str(doc), "--config", path, *command),
        _run_amalgam_inproc(str(doc), "--config", path, *command),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(f"Error: {expected}"), result.stderr
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
        _run_package_inproc(str(doc), "--config", str(config), *command),
        _run_amalgam_inproc(str(doc), "--config", str(config), *command),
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
        _run_package_inproc(str(empty), "--config", str(config), "lint"),
        _run_amalgam_inproc(str(empty), "--config", str(config), "lint"),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(expected), result.stderr
    # Must hold: without --config an empty directory lints clean.
    for result in (_run_package_inproc(str(empty), "lint"), _run_amalgam_inproc(str(empty), "lint")):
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
        _run_package_inproc(str(doc), "--config", str(config), "check"),
        _run_amalgam_inproc(str(doc), "--config", str(config), "check"),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(f"Error: invalid config file '{config}': ")
        assert "Traceback" not in result.stderr
    (tmp_path / "graph_config.json").write_text(
        _UNDECODABLE_CONFIGS[name], encoding="utf-8"
    )
    for result in (
        _run_package_inproc("a.md", "check", cwd=tmp_path),
        _run_amalgam_inproc("a.md", "check", cwd=tmp_path),
    ):
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stderr.startswith("Warning: graph_config.json: "), result.stderr
        assert "Traceback" not in result.stderr


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


