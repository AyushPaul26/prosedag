"""Manifest vs argparse drift guard - P7 [`cli-contract`] (H4).

`prosedag --schema` is the agent bootstrap contract. Its command names,
positional arguments, flags and defaults must match the parser that
`prosedag.cli.query._build_parser()` builds, and every subparser must have a
command function. The parser uses nothing the manifest cannot state (choices,
a required flag, an nargs, allow_abbrev=False) and takes a value for exactly
the flags that are not boolean, so the docs CLI guard's parser, built from the
manifest, is the real one (P6-56).
"""

from __future__ import annotations

import argparse
import copy
from typing import Any

from prosedag.cli._manifest import COMMANDS, GLOBAL_FLAGS
from prosedag.cli.query import _GRAPH_COMMANDS, _build_parser

# Handled in query._main() before argparse runs.
_PRE_ARGPARSE_FLAGS = {"--schema"}


def _subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    action = next(
        a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
    )
    return dict(action.choices)


def _flags(parser: argparse.ArgumentParser) -> dict[str, Any]:
    """Long option -> default, without --help."""
    return {
        opt: a.default
        for a in parser._actions
        for opt in a.option_strings
        if opt.startswith("--") and opt != "--help"
    }


def _positionals(parser: argparse.ArgumentParser) -> list[str]:
    return [
        a.dest
        for a in parser._actions
        if not a.option_strings and not isinstance(a, argparse._SubParsersAction)
    ]


def _drift(
    commands: list[dict[str, Any]],
    global_flags: dict[str, dict[str, Any]],
    parser: argparse.ArgumentParser,
) -> list[str]:
    problems: list[str] = []
    subs = _subcommands(parser)
    manifest = {c["name"]: c for c in commands}
    if set(manifest) != set(subs):
        problems.append(f"commands: manifest {sorted(manifest)} != argparse {sorted(subs)}")

    for name in sorted(set(manifest) & set(subs)):
        entry, sub = manifest[name], subs[name]
        want = {f: spec.get("default") for f, spec in entry["flags"].items()}
        if want != _flags(sub):
            problems.append(f"{name} flags: manifest {want} != argparse {_flags(sub)}")
        args = [a["name"] for a in entry["positional_args"]]
        if args != _positionals(sub):
            problems.append(f"{name} args: manifest {args} != argparse {_positionals(sub)}")

    want_global = {
        f: spec.get("default")
        for f, spec in global_flags.items()
        if f not in _PRE_ARGPARSE_FLAGS
    }
    if want_global != _flags(parser):
        problems.append(f"global flags: manifest {want_global} != argparse {_flags(parser)}")
    return problems


def _unstated(
    commands: list[dict[str, Any]],
    global_flags: dict[str, dict[str, Any]],
    parser: argparse.ArgumentParser,
) -> list[str]:
    """What *parser* uses that the manifest cannot state or states otherwise, so a
    parser built from the manifest (the docs CLI guard's) would differ: a flag whose
    taking a value disagrees with its type (boolean: no value), choices, a required
    flag, an nargs on a flag other than none or 0 or on a positional, a positional
    whose required disagrees, and allow_abbrev=False."""
    problems: list[str] = []
    manifest = {c["name"]: c for c in commands}
    # The top parser's document positional is the guard's own, required.
    parsers = [("global", parser, global_flags, [{"name": "document", "required": True}])] + [
        (name, sub, manifest[name]["flags"], manifest[name]["positional_args"])
        for name, sub in sorted(_subcommands(parser).items())
        if name in manifest
    ]
    for where, p, flags, positionals in parsers:
        if not p.allow_abbrev:
            problems.append(f"{where}: allow_abbrev=False")
        required = {a["name"]: a.get("required") for a in positionals}
        for a in p._actions:
            if isinstance(a, (argparse._SubParsersAction, argparse._HelpAction)):
                continue
            label = f"{where} {a.option_strings[0] if a.option_strings else a.dest}"
            if a.choices is not None:
                problems.append(f"{label}: choices {list(a.choices)}")
            if not a.option_strings:
                if a.nargs is not None:
                    problems.append(f"{label}: nargs {a.nargs!r}")
                if a.dest in required and a.required != required[a.dest]:
                    problems.append(f"{label}: required {a.required}, manifest {required[a.dest]}")
                continue
            flag = next((o for o in a.option_strings if o in flags), None)
            if flag is None:
                continue  # a flag the manifest lacks: _drift reports it
            if a.required:
                problems.append(f"{label}: required")
            if a.nargs not in (None, 0):
                problems.append(f"{label}: nargs {a.nargs!r}")
            if (a.nargs != 0) != (flags[flag]["type"] != "boolean"):
                problems.append(f"{label}: takes a value: {a.nargs != 0}, manifest type {flags[flag]['type']}")
    return problems


def test_manifest_matches_argparse() -> None:
    assert _drift(COMMANDS, GLOBAL_FLAGS, _build_parser()) == []


def test_every_subcommand_dispatches() -> None:
    assert set(_subcommands(_build_parser())) == set(_GRAPH_COMMANDS) | {"lint"}


def test_discovery_is_non_empty() -> None:
    parser = _build_parser()
    assert len(_subcommands(parser)) >= 9
    assert "--strict-qualifiers" in _flags(_subcommands(parser)["check"])
    assert _flags(parser)


def test_canary_detects_drift() -> None:
    parser = _build_parser()
    mutants: list[tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]] = []

    extra = copy.deepcopy(COMMANDS) + [{"name": "bogus-extra", "flags": {}, "positional_args": []}]
    mutants.append((extra, GLOBAL_FLAGS))

    no_flag = copy.deepcopy(COMMANDS)
    next(c for c in no_flag if c["name"] == "check")["flags"].pop("--strict-qualifiers")
    mutants.append((no_flag, GLOBAL_FLAGS))

    bad_default = copy.deepcopy(COMMANDS)
    next(c for c in bad_default if c["name"] == "export")["flags"]["--format"]["default"] = "json"
    mutants.append((bad_default, GLOBAL_FLAGS))

    no_arg = copy.deepcopy(COMMANDS)
    next(c for c in no_arg if c["name"] == "ancestors")["positional_args"] = []
    mutants.append((no_arg, GLOBAL_FLAGS))

    globals_ = copy.deepcopy(GLOBAL_FLAGS)
    globals_.pop("--parser")
    mutants.append((COMMANDS, globals_))

    for commands, global_flags in mutants:
        assert _drift(commands, global_flags, parser)


def test_parser_uses_only_what_the_manifest_states() -> None:
    """Regression (P6-56): the docs CLI guard builds its parser from the manifest, which
    states each flag's name, type and default and each positional's name and required;
    the real parser uses nothing more, so the guard's parser is the real one."""
    assert _unstated(COMMANDS, GLOBAL_FLAGS, _build_parser()) == []


def _parser_of(parser: argparse.ArgumentParser, command: str) -> argparse.ArgumentParser:
    """The subparser of *command*, or *parser* itself for ''."""
    return _subcommands(parser)[command] if command else parser


def test_canary_detects_an_unstated_parser_option() -> None:
    mutants: list[tuple[str, str, str, Any]] = [
        ("export", "--format", "choices", ["json", "mermaid"]),
        ("", "--parser", "choices", ["x"]),
        ("check", "--json", "nargs", None),
        ("export", "--format", "required", True),
        ("", "--config", "required", True),
        ("export", "--format", "nargs", "?"),
        ("ancestors", "node_id", "nargs", "?"),
        ("descendants", "node_id", "nargs", "*"),
    ]
    for command, name, attribute, value in mutants:
        parser = _build_parser()
        action = next(a for a in _parser_of(parser, command)._actions if name in a.option_strings or a.dest == name)
        setattr(action, attribute, value)
        assert _unstated(COMMANDS, GLOBAL_FLAGS, parser), (command, name, attribute, value)
    for command in ("", "check"):
        parser = _build_parser()
        _parser_of(parser, command).allow_abbrev = False
        assert _unstated(COMMANDS, GLOBAL_FLAGS, parser), command


def test_export_json_entry_names_every_graphir_key() -> None:
    """H13b: the manifest export json entry lists every key of GraphIR.to_json()."""
    import json

    from prosedag.ir import GraphIR

    entry = next(c for c in COMMANDS if c["name"] == "export")["output"]["json"]
    for key in json.loads(GraphIR().to_json()):
        assert key in entry, key


def test_lint_note_names_the_alias_tag_shapes_after_the_topic() -> None:
    """Regression (P6-35): the lint note's W_MALFORMED_HEADER clause names the brackets after the topic that S4 names."""
    note = next(c for c in COMMANDS if c["name"] == "lint")["description"]
    for shape in ("'[@REQ#3]'", "'[@a[b]]'", "'(A)[@a]'", "'[@a] x'"):
        assert shape in note, shape
