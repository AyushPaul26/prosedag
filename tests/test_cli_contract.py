"""CLI command semantics, JSON/text output formats, error escaping, plugins, cycles, metadata, and hints."""

from __future__ import annotations

import contextlib
import importlib
import importlib.metadata
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _cli_helpers import (
    _EMPTY_AUDIT,
    _FF,
    DEMO,
    INVALID_GRAPH,
    ROOT,
    _empty_parser_run,
    _query_module,
    _run_amalgam_inproc,
    _run_bytes_inproc,
    _run_package_inproc,
)

from prosedag.cli.query import main
from prosedag.engine import build
from prosedag.ir import (
    DuplicateNodeError,
    GraphIR,
    NodeAttr,
    bind_targets,
    build_resolver,
    merge,
    validate_workspace,
)
from prosedag.parsers.markdown_parser import parse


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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("command", [["lint"], ["lint", "--strict-lint"]], ids=" ".join)
def test_lint_missing_file_reports_e_file_not_found(
    command: list[str], tmp_path: Path
) -> None:
    """P2-10 (lint-missing-file): an E_FILE_NOT_FOUND line and exit 1, both runners."""
    missing = tmp_path / "nope.md"
    for result in (
        _run_package_inproc(str(missing), *command),
        _run_amalgam_inproc(str(missing), *command),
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
        _run_package_inproc(str(doc), "--parser", parser, "lint"),
        _run_amalgam_inproc(str(doc), "--parser", parser, "lint"),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(
            f"Error: lint checks the default grammar only; --parser '{parser}' "
        ), result.stderr
    default = ["--parser", "prosedag.parsers.markdown_parser", "lint"]
    for result in (_run_package_inproc(str(doc), *default), _run_amalgam_inproc(str(doc), *default)):
        assert (result.returncode, result.stdout) == (0, "0 warnings.\n")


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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_export_broken_formatter_plugin_is_a_cli_error(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    failure: str,
    message: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P2-37: broken entry-point metadata or plugin is an export error, not a traceback."""
    doc = tmp_path / "a.md"
    doc.write_text("# A\n\n**Claim (A):** a.\n", encoding="utf-8")

    def entry_points(**kw: Any) -> list[importlib.metadata.EntryPoint]:
        if failure == "metadata":
            raise RuntimeError("broken entry-point metadata")
        return [
            importlib.metadata.EntryPoint(
                "boom", "no_such_module_p2_37:fmt", "prosedag.formatters"
            )
        ]

    monkeypatch.setattr(importlib.metadata, "entry_points", entry_points)
    result = runner(str(doc), "export", "--format", "boom", cwd=tmp_path)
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
        _run_package_inproc(str(doc), "export", "--format", export_format),
        _run_amalgam_inproc(str(doc), "export", "--format", export_format),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(message), result.stderr
        assert "Traceback" not in result.stderr


_FORMATTER_MODULE = (
    "notcallable = 5\n\n"
    "def boom(ir, **kw):\n    raise ValueError('mine')\n\n"
    "def kerr(ir, **kw):\n    raise KeyError('k')\n"
)


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
        _run_package_inproc(target, "check", cwd=tmp_path),
        _run_amalgam_inproc(target, "check", cwd=tmp_path),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(
            "E_DUPLICATE_NODE_ID: Colliding ID '@claim:same'"
        ), result.stderr
        assert "Traceback" not in result.stderr


_ALIAS_COLLISION_LAYOUTS: dict[str, tuple[dict[str, str], str, list[str]]] = {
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


@pytest.mark.parametrize("layout", list(_ALIAS_COLLISION_LAYOUTS))
def test_alias_equal_to_canonical_id_exits_1(layout: str, tmp_path: Path) -> None:
    """Regression (alias-canonical-collision): an alias naming another node's canonical ID is fatal."""
    files, nid, sites = _ALIAS_COLLISION_LAYOUTS[layout]
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    target = "doc.md" if layout == "in-file" else "."
    for result in (
        _run_package_inproc(target, "check", cwd=tmp_path),
        _run_amalgam_inproc(target, "check", cwd=tmp_path),
    ):
        assert result.returncode == 1, result.stdout + result.stderr
        assert result.stdout == ""
        assert result.stderr.startswith(
            f"E_DUPLICATE_NODE_ID: Colliding ID '{nid}'"
        ), result.stderr
        for site in sites:
            assert site in result.stderr.replace("./", ""), result.stderr
        assert "Traceback" not in result.stderr


def test_canonical_form_alias_resolves(tmp_path: Path) -> None:
    """alias-canonical-collision: an alias in canonical form is valid while no node owns that ID (S3 [alias-resolution])."""
    (tmp_path / "a.md").write_text(
        "# A\n\n**Sub-question (Truncation) [@oq:legacy-truncated-slug]:** q.\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text(
        "# B\n\n**Claim (Answer):** a. [-> @oq:legacy-truncated-slug (supports)]\n",
        encoding="utf-8",
    )
    for result in (
        _run_package_inproc(".", "edges", cwd=tmp_path),
        _run_amalgam_inproc(".", "edges", cwd=tmp_path),
    ):
        assert result.returncode == 0, result.stdout + result.stderr
        assert "@claim:answer" in result.stdout
        assert "@sub-question:truncation" in result.stdout
        assert "legacy-truncated-slug" not in result.stdout
    for result in (
        _run_package_inproc(".", "check", cwd=tmp_path),
        _run_amalgam_inproc(".", "check", cwd=tmp_path),
    ):
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize(("other_alias", "canonical_citation"), [
    ("@OTHER", ""),
    ("@X", ""),
    ("@X", " [-> @decision:d (threatens)]"),
])
def test_workspace_supersession_requires_a_bound_edge(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path,
    other_alias: str, canonical_citation: str,
) -> None:
    (tmp_path / "a.md").write_text(
        "**Decision (D) [@X]:** d.\n\n"
        f"- **Risk (R):** r [-> @X (threatens)].{canonical_citation}\n",
        encoding="utf-8",
    )
    (tmp_path / "b.md").write_text(
        f"**Claim (Other) [{other_alias}]:** o.\n", encoding="utf-8",
    )
    edges = run(str(tmp_path), "edges").stdout
    restored = other_alias == "@X" and not canonical_citation
    assert ("--(threatened_by)--> @risk:r" in edges) is restored
    assert ("--(threatens)--> @X" in edges) is (other_alias == "@X")
    report = json.loads(run(str(tmp_path), "check", "--json").stdout)
    assert report["orphans"] == ["@claim:other"]
    assert ("@X" in report["ambiguous_targets"]) is (other_alias == "@X")


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_check_json_one_cycle_finding_per_component(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P3-9, cycle-findings): one E_CYCLE per cyclic SCC, self-loop included, sorted."""
    path = tmp_path / "t.md"
    path.write_text(_TWO_CYCLES_AND_SELF_LOOP, encoding="utf-8")
    proc = run(str(path), "check", "--json")
    assert proc.returncode == 1
    findings = [f for f in json.loads(proc.stdout)["findings"] if f["code"] == "E_CYCLE"]
    assert [f["message"] for f in findings] == [
        "Cycle: @claim:a -> @claim:b -> @claim:a",
        "Cycle: @claim:c -> @claim:d -> @claim:c",
        "Cycle: @claim:e -> @claim:e",
    ]
    assert findings[2]["cycle"] == [["@claim:e", "@claim:e"]]


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
    report = json.loads(run(str(path), "check", "--json").stdout)
    (finding,) = [f for f in report["findings"] if f["code"] == "E_CYCLE"]
    assert report["cycles"] == finding["cycle"] == expected
    text = run(str(path), "check").stdout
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


def _file_part_report(
    run: Callable[..., subprocess.CompletedProcess[str]], target: str, cwd: Path
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str | None]], set[str]]:
    """check --json findings as (category, code, site or target), refs --json as
    (target, resolved), and the actual_file values: the parts of a report that
    do not, and the part that does, show the path as typed."""
    proc = run(target, "check", "--json", cwd=cwd)
    findings = json.loads(proc.stdout)["findings"]
    assert proc.returncode == (1 if findings else 0), proc.stdout + proc.stderr
    codes = sorted(
        (f["category"], f["code"], f.get("location") or f.get("target")) for f in findings
    )
    refs = json.loads(run(target, "refs", "--json", cwd=cwd).stdout)["citations"]
    resolved = sorted((c["target"], c["resolved"]) for c in refs)
    shown = {f["actual_file"] for f in findings if "actual_file" in f}
    return codes, resolved, shown


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("cwd", "target"),
    [("repo", "docs"), ("repo", "ABS"), ("repo/docs", ".")],
    ids=["relative", "absolute", "inside"],
)
def test_file_part_matches_path_from_workspace_root(
    run: Callable[..., subprocess.CompletedProcess[str]], cwd: str, target: str, tmp_path: Path
) -> None:
    """EC6 [file-qualified-citation]: a file part is matched against each file's path
    from the workspace root, so every spelling of the workspace path and every
    working directory gives the same findings. A part that adds the directory the
    workspace was typed from (docs/specs/gov.md) names no file, in a typed,
    untyped or reference citation, an F6 block and a query argument alike. The
    displayed path stays as typed."""
    docs = tmp_path / "repo" / "docs"
    (docs / "specs").mkdir(parents=True)
    (docs / "specs" / "gov.md").write_text("# Gov\n\n**Claim (Q):** q.\n", encoding="utf-8")
    (docs / "b.md").write_text(
        "# B\n\n"
        "**Claim (A):** a [-> specs/gov.md#@claim:q (supports)] [-> gov.md#@claim:q].\n\n"
        "**Claim (B):** b [-> docs/specs/gov.md#@claim:q (supports)].\n\n"
        "> [edge: refines] -> docs/specs/gov.md#@claim:q\n\n"
        "**Claim (C):** c [-> docs/specs/gov.md#@claim:none (supports)] "
        "[-> specs/gov.md#@claim:none (supports)].\n\n"
        "**Claim (D):** d [-> docs/specs/gov.md#@claim:none] "
        "[ref: docs/specs/gov.md#@claim:q] [-> @claim:q (supports)].\n",
        encoding="utf-8",
    )
    target = str(docs) if target == "ABS" else target
    codes, resolved, shown = _file_part_report(run, target, tmp_path / cwd)
    assert codes == [
        ("dangling_edges", "E_FILE_NOT_FOUND", "docs/specs/gov.md#@claim:none"),
        ("dangling_edges", "E_TARGET_NOT_FOUND_IN_FILE", "specs/gov.md#@claim:none"),
        ("dangling_refs", "E_FILE_NOT_FOUND", "docs/specs/gov.md#@claim:none"),
        ("provenance_mismatches", "E_FILE_NOT_FOUND", "@claim:b:5"),
        ("provenance_mismatches", "E_FILE_NOT_FOUND", "@claim:d:11"),
        ("provenance_mismatches", "E_FILE_NOT_FOUND", "edge:@claim:b"),
    ]
    assert resolved == [
        ("@claim:q", "@claim:q"),
        ("docs/specs/gov.md#@claim:none", None),
        ("docs/specs/gov.md#@claim:none", None),
        ("docs/specs/gov.md#@claim:q", None),
        ("docs/specs/gov.md#@claim:q", None),
        ("gov.md#@claim:q", "@claim:q"),
        ("specs/gov.md#@claim:none", None),
        ("specs/gov.md#@claim:q", "@claim:q"),
    ]
    assert shown == {str(Path(target) / "specs" / "gov.md")}
    over = run(target, "ancestors", "docs/specs/gov.md#@claim:q", cwd=tmp_path / cwd)
    assert over.returncode == 1, over.stdout
    assert "not found in graph" in over.stderr, over.stderr
    rooted = run(target, "ancestors", "specs/gov.md#@claim:q", cwd=tmp_path / cwd)
    assert rooted.returncode == 0, rooted.stdout + rooted.stderr


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("cwd", "target"),
    [
        ("deep", "er/doc.md"),
        ("deep/er", "doc.md"),
        # Pins the displayed path: './doc.md' is shown as typed, not normalised.
        ("deep/er", "./doc.md"),
        (".", "deep/er/doc.md"),
        (".", "ABS"),
    ],
    ids=["parent", "inside", "dot-inside", "grandparent", "absolute"],
)
def test_single_document_file_part_matches_file_name(
    run: Callable[..., subprocess.CompletedProcess[str]], cwd: str, target: str, tmp_path: Path
) -> None:
    """EC6 [file-qualified-citation]: in a single document a file part is matched
    against the file name, never against the directories the path was typed
    with: er/doc.md names no file from any directory, absolute invocations
    included. The displayed path stays as typed."""
    doc = tmp_path / "deep" / "er" / "doc.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(
        "**Claim (Q):** q.\n\n"
        "**Claim (R):** r [-> er/doc.md#@claim:q (supports)] [-> doc.md#@claim:q] "
        "[-> er/doc.md#@claim:none (supports)] [-> doc.md#@claim:none (supports)].\n",
        encoding="utf-8",
    )
    target = str(doc) if target == "ABS" else target
    codes, resolved, shown = _file_part_report(run, target, tmp_path / cwd)
    assert codes == [
        ("dangling_edges", "E_FILE_NOT_FOUND", "er/doc.md#@claim:none"),
        ("dangling_edges", "E_TARGET_NOT_FOUND_IN_FILE", "doc.md#@claim:none"),
        ("provenance_mismatches", "E_FILE_NOT_FOUND", "@claim:r:3"),
    ]
    assert resolved == [
        ("doc.md#@claim:none", None),
        ("doc.md#@claim:q", "@claim:q"),
        ("er/doc.md#@claim:none", None),
        ("er/doc.md#@claim:q", None),
    ]
    assert shown == {target}


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


def test_check_text_lists_orphan_ids(tmp_path: Path) -> None:
    """Text-mode check names the isolated nodes, not only their count."""
    path = tmp_path / "t.md"
    path.write_text("# Doc\n\n**Claim (Lonely):** alone.\n", encoding="utf-8")
    proc = _run_package_inproc(str(path), "check")
    assert proc.returncode == 1
    assert "Orphans:       [FAIL] 1\n  @claim:lonely\n" in proc.stdout


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc])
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
    proc = _run_package_inproc(str(DEMO), "check")
    assert proc.stdout.startswith("=== Audit (")
    assert "Warning: no nodes found." not in proc.stderr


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
) -> subprocess.CompletedProcess[bytes]:
    """command on a workspace whose names hold breaks gives, byte for byte, what it
    gives on the twin whose names hold their character references; the odd result."""
    from prosedag.linter import _one_line

    _write_odd_workspace(tmp_path / "odd", files, breaks)
    _write_odd_workspace(tmp_path / "twin", files, _one_line(breaks))
    odd = _run_bytes_inproc(runner, "ws", *command, cwd=tmp_path / "odd")
    twin = _run_bytes_inproc(runner, "ws", *command, cwd=tmp_path / "twin")
    assert (odd.returncode, odd.stdout, odd.stderr) == (
        twin.returncode,
        twin.stdout,
        twin.stderr,
    ), command
    return odd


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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_line_break_in_a_file_name_stays_on_one_check_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, breaks: str
) -> None:
    """Regression (P7-10): check's 'Dangling refs:' site, in a node and at a document's
    root, and its 'Provenance:' line write each line-splitting character of a file name
    as a character reference, as the lint and 'Error:' lines do (P6-25)."""
    dangling = _assert_odd_name_is_its_twin(
        runner, tmp_path / "dangling", _DANGLING_SITE_FILES, _ODD_BREAKS[breaks], "check"
    ).stdout
    provenance = _assert_odd_name_is_its_twin(
        runner, tmp_path / "prov", _PROVENANCE_SITE_FILES, _ODD_BREAKS[breaks], "check"
    ).stdout
    if breaks == "lf":
        assert b"\n  @claim:gone  (ws/we&#10;ird.md:1)\n" in dangling, dangling
        assert b"\n  @claim:nope  (ws/we&#10;ird.md:3 \xe2\x86\x90 @claim:a)\n" in dangling
        assert b"defined in 'ws/we&#10;ird.md'  (ws/ro&#10;ot.md:root:1)\n" in provenance
        assert b"defined in 'ws/we&#10;ird.md'  (@claim:b:1)\n" in provenance, provenance
    else:
        escaped = b"&#10;\\udcff&#13;&#8232;"
        assert b"  @claim:gone  (ws/we" + escaped + b"ird.md:1)\n" in dangling, dangling
        assert b"  (ws/ro" + escaped + b"ot.md:root:1)\n" in provenance, provenance


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
    ).stdout
    assert b"\n  " + printed + b" \xe2\x86\x92(supports)\xe2\x86\x92 @claim:zz: " in check
    refs = _assert_odd_name_is_its_twin(
        runner, tmp_path / "refs", _ROOT_EDGE_FILES, _ODD_BREAKS[breaks], "refs"
    ).stdout
    assert b"\n    line 1  \xe2\x86\x90 " + printed + b"\n" in refs, refs

    # edges is checked against the written-out table rather than a twin.
    _write_odd_workspace(tmp_path / "edges", _ROOT_EDGE_FILES, _ODD_BREAKS[breaks])
    proc = _run_bytes_inproc(runner, "ws", "edges", cwd=tmp_path / "edges")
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
    if runner is _run_package_inproc:  # the amalgam imports this path as a plugin (P8-17)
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


# A line feed, a carriage return and U+2028 in a file name (P8-13, P8-18).
_NAME_BREAKS = {"lf": "\n", "cr": "\r", "ls": "\u2028"}


_DUPLICATE_SITE_CASES = {
    "cross-file": {"we{b}ird.md": "**Claim (A):** a.\n", "b.md": "**Claim (A):** b.\n"},
    "in-file": {"we{b}ird.md": "**Claim (A):** a.\n\n**Claim (A):** b.\n"},
    "alias": {"q{b}q.md": "**Claim (Q):** q.\n", "a.md": "**Claim (A) [@claim:q]:** a.\n"},
}


@pytest.mark.parametrize("case", list(_DUPLICATE_SITE_CASES))
@pytest.mark.parametrize("breaks", list(_NAME_BREAKS))
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
        proc = _assert_odd_name_is_its_twin(runner, root, files, _NAME_BREAKS[breaks], *command)
        assert (proc.returncode, proc.stdout) == (1, b""), proc.stderr
        name = next(iter(files)).format(b={"lf": "&#10;", "cr": "&#13;", "ls": "&#8232;"}[breaks])
        topic = "Q" if case == "alias" else "A"
        assert f"\n  - '{topic}' (ws/{name}:1)\n".encode() in proc.stderr, proc.stderr
        assert len(proc.stderr.splitlines()) == 5, proc.stderr


@pytest.mark.parametrize("breaks", list(_NAME_BREAKS))
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
    proc = _run_bytes_inproc(runner, "w", "chain", cwd=tmp_path)
    assert (proc.returncode, proc.stderr) == (0, b""), proc.stderr
    assert proc.stdout == (
        "Longest path (2 nodes):\n"
        f"  1. w/we{_one_line(brk)}ird.md:root [] — \n"
        "  2. @claim:a [Claim] — A\n"
    ).encode()


@pytest.mark.parametrize("cites", ["@claim:c, @claim:b", "@claim:b, @claim:c"])
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_chain_tie_break_is_the_smallest_id_sequence(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, cites: str
) -> None:
    """Regression (#21): on a diamond, chain prints the path with the smallest node-ID
    sequence, whatever the order of the targets inside the citation."""
    (tmp_path / "doc.md").write_text(
        f"**Claim (A):** a [-> {cites} (supports)].\n\n"
        "**Claim (B):** b [-> @claim:d (supports)].\n\n"
        "**Claim (C):** c [-> @claim:d (supports)].\n\n"
        "**Claim (D):** d.\n",
        encoding="utf-8",
    )
    proc = runner("doc.md", "chain", cwd=tmp_path)
    assert (proc.returncode, proc.stderr) == (0, ""), proc.stderr
    assert proc.stdout == (
        "Longest path (3 nodes):\n"
        "  1. @claim:a [Claim] — A\n"
        "  2. @claim:b [Claim] — B\n"
        "  3. @claim:d [Claim] — D\n"
    )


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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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
@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_parser_name_empty_or_relative_is_an_import_error_line(
    runner: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression (P11-7, parser-name-precheck): an empty --parser name and one that
    starts with '.' give a Cannot import parser line, exit 1, checked before the import
    and before the path is looked at; only ImportError is caught around the import, so
    a plugin module whose own code raises ValueError still propagates uncaught."""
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
    with pytest.raises(ValueError, match="^s75 parser import$"):
        runner("--parser", "s75valerr", "ok.md", "check", cwd=tmp_path, env=env)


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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_formatter_load_lines_write_the_exception_text(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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
    lines = {
        "metadata": "Export error: cannot read formatter entry points: {}\n",
        "load": "Export error: cannot load formatter plugin 's75ep': {}\n",
    }
    for where, line in lines.items():
        for kind, text in texts.items():
            def entry_points(
                _where: str = where, _kind: str = kind, **kw: Any
            ) -> list[importlib.metadata.EntryPoint]:
                if _where == "metadata":
                    raise getattr(importlib.import_module("s75loadexc"), _kind)("x")
                return [
                    importlib.metadata.EntryPoint(
                        "s75ep", f"s75load_{_kind}:fn", "prosedag.formatters"
                    )
                ]

            monkeypatch.setattr(importlib.metadata, "entry_points", entry_points)
            proc = runner(
                "ok.md", "export", "--format", "s75ep", cwd=tmp_path,
                env={"PYTHONPATH": path},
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("meta_line", "code"),
    [("> [meta: bogus] x", "E_UNKNOWN_METADATA_KEY"), ("> [meta: due] soon", "E_INVALID_METADATA_VALUE")],
    ids=["only-unknown-key", "only-invalid-value"],
)
def test_check_strict_metadata_exits_1_for_either_kind_alone(
    run: Callable[..., subprocess.CompletedProcess[str]], meta_line: str, code: str, tmp_path: Path
) -> None:
    """S19 [metadata-policy] item 6: each kind fails a strict run on its own. B cites A, so
    no E_ORPHAN_NODE finding holds the exit at 1."""
    ws = _meta_workspace(
        tmp_path,
        f"# D\n\n**Claim (A):** a.\n\n{meta_line}\n\n**Claim (B):** b. [-> @claim:a (supports)]\n",
    )
    plain = run("a.md", "check", "--json", cwd=ws)
    assert plain.returncode == 0, plain.stdout + plain.stderr
    assert json.loads(plain.stdout)["findings"] == []
    strict = run("a.md", "check", "--json", "--strict-metadata", cwd=ws)
    assert [f["code"] for f in json.loads(strict.stdout)["findings"]] == [code]
    assert strict.returncode == 1, strict.stdout + strict.stderr


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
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


_HINT_DOC = "**Claim (A):** a.\n\n**Claim (B):** b [-> @claim:a, @claim:a] [-> @claim:a (supports)].\n"


_HINT_LINE = (
    "t.md:3 [H_UNTYPED_ARROW] hint: '[-> @claim:a, @claim:a]' cites @claim:a, @claim:a "
    "with no relation, which adds no edge; write '[ref: @claim:a, @claim:a]'\n"
)


_BOTH_RUNNERS = pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])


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


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_check_dangling_ref_from_root_formats_file_and_line(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """A workspace dangling citation at document root formats provenance as '<file>:<line>'."""
    (tmp_path / "a.md").write_text(
        "# A\n\nSee [-> @claim:ghost].\n\n**Claim (A):** a.\n", encoding="utf-8"
    )
    (tmp_path / "b.md").write_text(
        "# B\n\n**Claim (B):** b. [-> @claim:a (supports)]\n", encoding="utf-8"
    )
    proc = run(str(tmp_path), "check")
    assert proc.returncode == 1
    assert f"@claim:ghost  ({tmp_path / 'a.md'}:3)" in proc.stdout, proc.stdout


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_refs_text_truncates_beyond_three_sites(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Text-mode refs shows at most 3 sites per target and appends '… N more' for the rest."""
    doc = tmp_path / "many.md"
    doc.write_text(
        "# Many\n\n"
        "**Claim (T):** target.\n\n"
        "**Claim (A):** a. [-> @claim:t (supports)]\n\n"
        "**Claim (B):** b. [-> @claim:t (supports)]\n\n"
        "**Claim (C):** c. [-> @claim:t (supports)]\n\n"
        "**Claim (D):** d. [-> @claim:t (supports)]\n",
        encoding="utf-8",
    )
    proc = run(str(doc), "refs")
    assert proc.returncode == 0, proc.stderr
    assert "@claim:t  (4 citations)" in proc.stdout, proc.stdout
    assert proc.stdout.count("    line ") == 3, proc.stdout
    assert "    … 1 more\n" in proc.stdout, proc.stdout


_NO_ATTR_REF_PARSER = """\
from prosedag.ir import GraphIR


def parse(doc_path, config=None):
    return GraphIR(
        nodes={"@claim:a"},
        edges=[],
        attrs={},
        refs={"@claim:a": [(2, "@claim:no_attr_src")]},
    )
"""


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_refs_json_site_file_is_none_without_attr_or_root(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """refs --json records file=null when a citation source has no NodeAttr and is not ':root'."""
    (tmp_path / "no_attr_ref_parser.py").write_text(_NO_ATTR_REF_PARSER, encoding="utf-8")
    (tmp_path / "a.md").write_text("**Claim (A):** a.\n", encoding="utf-8")
    env = {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])}
    proc = run("--parser", "no_attr_ref_parser", "a.md", "refs", "--json", cwd=tmp_path, env=env)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["citations"] == [
        {
            "file": None,
            "line": 2,
            "source": "@claim:no_attr_src",
            "target": "@claim:a",
            "resolved": "@claim:a",
            "declared": None,
        }
    ]


def test_written_targets_falls_back_when_dangling_edge_targets_absent() -> None:
    """_written_targets falls back to each dangling edge's target when dangling_edge_targets is empty."""
    from prosedag.cli.query import _written_targets
    from prosedag.ir import ValidationResult

    result = ValidationResult(
        dangling_edges=[("@claim:a", "@claim:missing", "supports")],
        dangling_cites={},
        provenance_mismatches=[],
    )
    assert _written_targets(result) == [["@claim:missing"]]


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
def test_check_reads_a_file_with_a_bom_like_its_copy_without_one(
    run: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path
) -> None:
    """Regression: a leading UTF-8 byte-order mark is an encoding signature (S14
    [immutable-syntax]), so it does not hide the orphan declared on line 1."""
    text = (
        b"**Claim (Lonely):** cited by nothing.\n\n"
        b"**Claim (A):** a [-> @claim:b (supports)].\n\n"
        b"**Claim (B):** b.\n"
    )
    verdicts = []
    for name, data in (("bom", b"\xef\xbb\xbf" + text), ("plain", text)):
        (tmp_path / name).mkdir()
        doc = tmp_path / name / "doc.md"
        doc.write_bytes(data)
        proc = run(str(doc), "check", "--json")
        verdicts.append((proc.returncode, json.loads(proc.stdout)["nodes"]))
    assert verdicts == [(1, 3), (1, 3)]
