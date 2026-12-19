"""CLI — wires parser → engine.

Usage:
  python -m prosedag.cli.query <document> [--config PATH] [--parser MODULE] <command>

Commands:  check | cycles | chain | edges | ancestors <id> | descendants <id>
           | export [--format NAME] | refs | lint

--parser  accepts any importable module exporting parse(doc_path, config=None) -> GraphIR.
          Default: prosedag.parsers.markdown_parser
--config  path passed through to the parser (defaults to graph_config.json lookup)
--format  built-in names: json, mermaid. Entry-point names or 'pkg.module:fn'.
"""

from __future__ import annotations

import argparse
import codecs
import contextlib
import importlib
import os
import stat
import sys
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prosedag import engine
from prosedag.engine import Graph
from prosedag.ir import (
    DuplicateNodeError,
    GraphIR,
    ValidationResult,
    _bound_endpoint,
    _name_owners,
    _provenance_matches,
    _refs,
    _split_target,
    _unique_owners,
    bind_targets,
    merge,
    ref_binder,
    resolve_target,
    target_resolver,
    validate_workspace,
)
from prosedag.linter import _one_line
from prosedag.parsers.markdown_parser import (
    ConfigError,
    _explicit_config_path,
    _stat_found,
    load_config,
)

_EXCLUDE_DIRS = frozenset(
    {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__"}
)


def _raise(e: OSError) -> None:
    """os.walk's onerror: the directory named as the found files are, so root '.'
    gives 'ws/lock', not './ws/lock'."""
    e.filename = str(Path(e.filename))
    raise e


def _discover_files(root: Path) -> list[Path]:
    """The .md files under root. OSError for a directory it cannot list, or
    for a found path that is not a regular file once links are followed: it is
    never opened, so a FIFO does not block."""
    found: list[Path] = []
    for folder, dirs, names in os.walk(root, onerror=_raise):
        # Only the names below root: a workspace that itself sits under an
        # excluded name (~/build/notes) is still searched. Sorted in place, so the walk
        # is depth-first in sorted order and the unlistable directory named does not
        # depend on the listing order.
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDE_DIRS)
        found += [Path(folder, name) for name in names if name.endswith(".md")]
    found.sort()
    for path in found:
        try:
            mode = os.stat(path).st_mode
        except OSError:  # missing or unreadable: read as before
            continue
        if not stat.S_ISREG(mode):
            raise OSError(0, "not a regular file", str(path))
    return found


def _src_loc(src: str, line: int, ir: GraphIR) -> str:
    """Human-readable provenance string for a ref site, a line break in the file name
    as a character reference."""
    if src.endswith(":root"):
        return f"{_one_line(src[:-5])}:{line}"
    attr = ir.attrs.get(src)
    prefix = f"{_one_line(attr.source_file)}:" if attr and attr.source_file else ""
    return f"{prefix}{line} ← {src}"


# ---------------------------------------------------------------------------
# Schema / self-documentation
# ---------------------------------------------------------------------------


def _print_schema() -> None:
    """Print manifest as JSON and exit. Called when --schema is in sys.argv."""
    import json as _json

    from prosedag.cli._manifest import COMMANDS, GLOBAL_FLAGS, NOTES

    cmd_names = {c["name"] for c in COMMANDS}
    mentioned = next((a for a in sys.argv[1:] if a in cmd_names), None)
    if mentioned:
        payload = next(c for c in COMMANDS if c["name"] == mentioned)
    else:
        payload = {"commands": COMMANDS, "global_flags": GLOBAL_FLAGS, "notes": NOTES}
    print(_json.dumps(payload, indent=2))


# ---------------------------------------------------------------------------
# Argument parser (introspected by tests/meta/test_manifest_drift.py)
# ---------------------------------------------------------------------------


_DEFAULT_PARSER = "prosedag.parsers.markdown_parser"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="prosedag graph query engine")
    p.add_argument("document", help="Path to document or workspace directory")
    p.add_argument(
        "--config",
        default=None,
        help="Config file path (defaults to graph_config.json)",
    )
    p.add_argument(
        "--parser",
        default=_DEFAULT_PARSER,
        help="Importable module implementing parse(doc, config=None) -> GraphIR",
    )

    sub = p.add_subparsers(dest="command", required=True)

    # check
    chk = sub.add_parser("check")
    chk.add_argument(
        "--json", dest="json_out", action="store_true", help="Output as JSON"
    )
    chk.add_argument(
        "--strict-qualifiers",
        action="store_true",
        help="Halt compilation with error if unknown qualifiers are used (S12 [qualifier-policy])",
    )
    chk.add_argument(
        "--strict-metadata",
        action="store_true",
        help=(
            "Fail with E_UNKNOWN_METADATA_KEY or E_INVALID_METADATA_VALUE when a node's "
            "metadata breaks the config's metadata schema (S19 [metadata-policy])"
        ),
    )

    # graph queries
    sub.add_parser("cycles")
    sub.add_parser("chain")
    sub.add_parser("edges")
    refs = sub.add_parser("refs")
    refs.add_argument(
        "--json",
        dest="json_out",
        action="store_true",
        help="One entry per citation site, with the node its target resolves to",
    )

    anc = sub.add_parser("ancestors")
    anc.add_argument("node_id", help="Canonical ID (@type:slug) or alias (@ALIAS)")

    des = sub.add_parser("descendants")
    des.add_argument("node_id", help="Canonical ID (@type:slug) or alias (@ALIAS)")

    exp = sub.add_parser("export")
    exp.add_argument(
        "--format",
        default="mermaid",
        help="json, mermaid, entry-point name, or 'pkg.module:fn'",
    )

    # lint (S4 [header-grammar])
    lint_parser = sub.add_parser("lint")
    lint_parser.add_argument(
        "--strict-lint",
        action="store_true",
        help=(
            "Exit with code 1 if any advisory linter warnings are found (S4 [header-grammar]); "
            "hints (H_ codes) never count"
        ),
    )
    return p


# ---------------------------------------------------------------------------
# Graph compilation pass
# ---------------------------------------------------------------------------


@dataclass
class _Workspace:
    """A compiled document or workspace: what every graph command reads."""

    target: Path
    files: list[Path]
    ir: GraphIR
    result: ValidationResult
    dag: Graph
    config: Any  # what the parser received: see _parser_config
    # The citation index as parsed, each target as written (ir.refs is bound).
    written_refs: dict[str, list[tuple[int, str]]]
    # root_relative_names(): each file's path as given to the parser → the name a
    # file part is matched against (EC6 [file-qualified-citation]).
    root_paths: dict[str, str]


def _parser_config(args: argparse.Namespace) -> Any:
    """The config for the parser. The default parser gets the loaded config, read
    once per command, not once per file; a --parser module gets the
    --config value unchanged (a path or None).
    """
    if args.parser == _DEFAULT_PARSER:
        return load_config(args.config)
    return args.config


def _load_parser(args: argparse.Namespace) -> Any:
    """The --parser module. One that cannot be imported, or that has no callable
    parse, is an error line, checked before the config or the
    path is looked at; exceptions raised inside parse() propagate. Each line is
    written through _one_line, reason included, so it stays one line. An empty or
    relative name, which import_module rejects with ValueError or TypeError, is
    checked before the import; only ImportError is caught around it, so a plugin
    module's own exceptions propagate."""
    if not args.parser:
        sys.exit(_one_line(f"Cannot import parser '{args.parser}': empty module name"))
    if args.parser.startswith("."):
        sys.exit(
            _one_line(
                f"Cannot import parser '{args.parser}': "
                "relative module names are not supported"
            )
        )
    try:
        parser_mod = importlib.import_module(args.parser)
    except ImportError as e:
        sys.exit(_one_line(f"Cannot import parser '{args.parser}': {e}"))
    if not callable(getattr(parser_mod, "parse", None)):
        sys.exit(
            _one_line(f"Cannot import parser '{args.parser}': module has no callable 'parse'")
        )
    return parser_mod


def root_relative_names(document: str, files: list[Path]) -> dict[str, str]:
    """Each file's path as given to the parser → the name a file part is matched
    against (EC6 [file-qualified-citation]): its path from the workspace root
    *document*, or, for a single document (files == [Path(document)]), its file
    name. Never the path as typed, so findings do not depend on the working
    directory. The keys are the paths _compile passes to parse(): *document*
    itself for a single document, str(f) for each workspace file.
    """
    root = Path(document)
    if files == [root]:
        return {document: root.name}
    return {str(f): f.relative_to(root).as_posix() for f in files}


def compile_ir(
    ir: GraphIR, *, root_paths: Mapping[str, str]
) -> tuple[GraphIR, ValidationResult, Graph]:
    """Validate, bind and build parsed IR: the graph every command reads.

    Returns the bound IR, the findings and the DAG. root_paths is
    validate_workspace's, from root_relative_names(). The test harness
    (tests/harness.py) builds graphs through this too.
    """
    # Validate, then bind file-qualified and alias targets (S16 [path-provenance], EC6 [file-qualified-citation])
    result = validate_workspace(ir, root_paths=root_paths)
    ir = bind_targets(ir)
    dag = engine.build(ir)
    return ir, result, dag


def _read_error(path: str, e: OSError | UnicodeDecodeError) -> str:
    """The error for a document that cannot be read or is not UTF-8 text."""
    if isinstance(e, UnicodeDecodeError):
        return (
            f"Error: '{_one_line(path)}' is not UTF-8 text: "
            f"cannot decode at byte offset {e.start}"
        )
    return f"Error: cannot read '{_one_line(path)}': {e.strerror or e}"


def _parse_document(parser_mod: Any, path: str, config: Any, default: bool) -> GraphIR:
    """parser_mod.parse(path, config); a document the default parser cannot read is an
    error, not a traceback. A --parser module's own exceptions
    propagate."""
    if not default:
        return parser_mod.parse(path, config)
    try:
        return parser_mod.parse(path, config)
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(_read_error(path, e))


def _compile(args: argparse.Namespace) -> _Workspace:
    parser_mod = _load_parser(args)

    # Loaded before the path is looked at, so an invalid
    # config is reported even for a missing path or a directory with no .md file.
    config = _parser_config(args)
    target = Path(args.document)
    try:
        found = _stat_found(target)  # not exists(): from Python 3.14 it hides an OSError
    except OSError as e:  # a path the OS cannot inspect, e.g. a name too long
        # An OSError with no errno writes its text, as _read_error does.
        sys.exit(f"Error: path cannot be read: '{_one_line(str(target))}': {e.strerror or e}")
    if found is None:
        sys.exit(f"Error: path does not exist: '{_one_line(str(target))}'")

    default = args.parser == _DEFAULT_PARSER
    if stat.S_ISDIR(found.st_mode):
        try:
            files = _discover_files(target)
        except OSError as e:
            sys.exit(_read_error(e.filename, e))
        if not files:
            sys.exit(f"No .md files found under '{_one_line(str(target))}'")
        ir = merge([_parse_document(parser_mod, str(f), config, default) for f in files])
    else:
        files = [target]
        ir = _parse_document(parser_mod, args.document, config, default)

    root_paths = root_relative_names(args.document, files)
    written_refs = {t: list(sites) for t, sites in _refs(ir).items()}
    ir, result, dag = compile_ir(ir, root_paths=root_paths)
    return _Workspace(target, files, ir, result, dag, config, written_refs, root_paths)


# ---------------------------------------------------------------------------
# Commands — each returns the exit code
# ---------------------------------------------------------------------------


def _cmd_lint(args: argparse.Namespace) -> int:
    from prosedag.linter import _doc_path_exists, lint

    if args.parser != _DEFAULT_PARSER:
        # The linter knows only the default grammar.
        # _one_line keeps the line one line, whatever the --parser name holds.
        sys.exit(
            _one_line(
                f"Error: lint checks the default grammar only; --parser '{args.parser}' "
                f"is not supported (omit --parser, or pass {_DEFAULT_PARSER})"
            )
        )
    # An explicit --config is loaded, so validated, even with no file to lint.
    # Loaded once, so a discovered config is read (and warned about) once.
    # Loaded before the path is looked at, as _compile does.
    config = load_config(args.config)
    target = Path(args.document)
    try:
        exists = _doc_path_exists(target)
    except OSError as e:  # the line _compile prints
        sys.exit(f"Error: path cannot be read: '{_one_line(str(target))}': {e.strerror or e}")
    if not exists:
        # The linter's E_FILE_NOT_FOUND line; always fails.
        for w in lint(str(target), config):
            print(f"{_one_line(w.file)}:{w.line} [{w.code}] {w.message}")
        return 1
    try:
        names = (
            [str(f) for f in _discover_files(target)] if target.is_dir() else [args.document]
        )
    except OSError as e:
        sys.exit(_read_error(e.filename, e))
    all_warnings = []
    for name in names:
        try:
            all_warnings.extend(lint(name, config))
        except (OSError, UnicodeDecodeError) as e:
            sys.exit(_read_error(name, e))

    if not all_warnings:
        print("0 warnings.")
        return 0
    # S5 [compiler-linter-split]: an H_ code is a hint, an advisory level below a warning.
    hints = [w for w in all_warnings if w.code.startswith("H_")]
    warnings = [w for w in all_warnings if not w.code.startswith("H_")]
    for w in all_warnings:
        label = "hint: " if w.code.startswith("H_") else ""
        print(f"{_one_line(w.file)}:{w.line} [{w.code}] {label}{w.message}")
    summary = f"{len(warnings)} warning(s)"
    if hints:
        summary += f", {len(hints)} hint(s)"
    print(f"\n{summary}.")
    # A found path that is a dangling or looping
    # link is E_FILE_NOT_FOUND, which always fails, as an explicit missing input does.
    # So does any other E_ code: the error class of S5 [compiler-linter-split].
    if any(w.code.startswith("E_") for w in all_warnings):
        return 1
    # Strict mode enforcement (S4 [header-grammar]); a hint never counts.
    return 1 if args.strict_lint and warnings else 0


def _unknown_qualifiers(args: argparse.Namespace, ws: _Workspace) -> list[Any]:
    """W_UNKNOWN_QUALIFIER warnings, collected only under --strict-qualifiers (S12 [qualifier-policy])."""
    if not args.strict_qualifiers:
        return []
    return _lint_warnings(args, ws, {"W_UNKNOWN_QUALIFIER"})


def _strict_metadata_warnings(
    args: argparse.Namespace, ws: _Workspace
) -> tuple[list[Any], list[Any]]:
    """The W_UNKNOWN_METADATA_KEY and W_INVALID_METADATA_VALUE warnings, in that order,
    collected only under --strict-metadata (S19 [metadata-policy])."""
    if not args.strict_metadata:
        return [], []
    found = _lint_warnings(args, ws, {"W_UNKNOWN_METADATA_KEY", "W_INVALID_METADATA_VALUE"})
    return (
        [w for w in found if w.code == "W_UNKNOWN_METADATA_KEY"],
        [w for w in found if w.code == "W_INVALID_METADATA_VALUE"],
    )


def _lint_warnings(args: argparse.Namespace, ws: _Workspace, codes: set[str]) -> list[Any]:
    """The lint warnings with a code in *codes*, over the workspace's files."""
    from prosedag.linter import lint

    # The config the default parser read, not a second discovery per file.
    config = ws.config if args.parser == _DEFAULT_PARSER else load_config(args.config)
    found: list[Any] = []
    for f in ws.files:
        try:
            warnings = lint(str(f), config)
        except (OSError, UnicodeDecodeError) as e:  # lint writes the same line
            sys.exit(_read_error(str(f), e))
        found.extend(w for w in warnings if w.code in codes)
    return found


def _finding(code: str, category: str, message: str, **detail: Any) -> dict[str, Any]:
    return {"code": code, "category": category, "message": message, **detail}


def _file_compiled(file_spec: str, names: Collection[str]) -> bool:
    """True when the 'file.md#' qualifier file_spec names a compiled file; names
    are the files' paths from the workspace root (_Workspace.root_paths)."""
    return any(_provenance_matches(file_spec, name) for name in names)


def _target_not_found(target: str, names: Collection[str]) -> str:
    """The code for a target that names no declared node (EC6 [file-qualified-citation]).

    E_TARGET_NOT_FOUND for a bare target. For 'file.md#@id': E_FILE_NOT_FOUND
    when no compiled file matches the qualifier, else E_TARGET_NOT_FOUND_IN_FILE.
    """
    file_spec, _ = _split_target(target)
    if file_spec is None:
        return "E_TARGET_NOT_FOUND"
    if _file_compiled(file_spec, names):
        return "E_TARGET_NOT_FOUND_IN_FILE"
    return "E_FILE_NOT_FOUND"


def _provenance_code(cited_file: str, names: Collection[str]) -> str:
    """The code for a node cited in the wrong file (EC6 [file-qualified-citation]).

    E_FILE_NOT_FOUND when no compiled file matches the qualifier: item 1
    comes before item 3. Else E_PROVENANCE_MISMATCH.
    """
    if _file_compiled(cited_file, names):
        return "E_PROVENANCE_MISMATCH"
    return "E_FILE_NOT_FOUND"


def _written_targets(result: ValidationResult) -> list[list[str]]:
    """Each dangling edge's distinct written targets; a ValidationResult built by
    hand without them has the one target its dangling_edges entry names."""
    if len(result.dangling_edge_targets) == len(result.dangling_edges):
        return result.dangling_edge_targets
    return [[v] for _, v, _ in result.dangling_edges]


def _codes_of(targets: list[str], names: Collection[str]) -> list[tuple[str, str]]:
    """(code, first written target with that code): one finding per distinct code of
    one dangling edge, so no code hides another and the order of the copies does
    not matter (section 7)."""
    seen: dict[str, str] = {}
    for v in targets:
        seen.setdefault(_target_not_found(v, names), v)
    return list(seen.items())


def _orphan_edge_messages(result: ValidationResult) -> list[str]:
    """The EC1 [root-level-citation] message for each orphan edge, by the form that wrote it."""
    cross = Counter(result.orphan_cross_edges)
    messages = []
    for e in result.orphan_edges:
        kind = "Cross-boundary edge" if cross[e] else "Typed edge"
        cross[e] -= 1
        messages.append(f"{kind} '{e[2]}' has no source node")
    return messages


def _orphan_targets(ws: _Workspace) -> list[str]:
    """Each orphan edge's target as edges shows it, which is what binding keeps,
    whether or not it binds: stripped, an alias as its canonical ID, a 'file.md#'
    qualifier dropped as binding drops it. ws.ir is already
    bound, and binding is a fixed point; the ValidationResult keeps the written form."""
    owners = _name_owners(ws.ir)
    resolver = _unique_owners(owners)
    return [_bound_endpoint(owners, resolver, v) for _, v, _ in ws.result.orphan_edges]


def _rel_text(rel: Any) -> str:
    """A relation as the text lines write it, f'{rel}' (a plugin's relation need not
    be a str), through _one_line."""
    return _one_line(f"{rel}")


def _check_findings(
    ws: _Workspace,
    cycles: list[list[tuple[str, str]]],
    orphans: list[str],
    unknown_qualifiers: list[Any],
    unknown_keys: list[Any],
    invalid_values: list[Any],
) -> list[dict[str, Any]]:
    """One finding per failure, each with one stable spec code.

    Order is fixed: one cycle per cyclic strongly connected component
    (sorted), isolated nodes (sorted), then the validation
    categories.
    """
    result = ws.result
    findings = [
        _finding(
            code="E_CYCLE",
            category="cycles",
            message="Cycle: " + " -> ".join([u for u, _ in cycle] + [cycle[-1][1]]),
            cycle=[[u, v] for u, v in cycle],
        )
        for cycle in cycles
    ]
    findings += [
        _finding(
            code="E_ORPHAN_NODE",
            category="orphans",
            message=f"Node '{nid}' has no incoming or outgoing edge",
            node=nid,
        )
        for nid in sorted(orphans)
    ]
    # An orphan edge's source shows stripped and its target as edges shows it, as
    # binding keeps them; the ValidationResult keeps the written form.
    findings += [
        _finding(
            code="E_ORPHAN_EDGE",
            category="orphan_edges",
            message=message,
            source=u.strip(),
            target=v,
            relation=rel,
        )
        for (u, _, rel), v, message in zip(
            result.orphan_edges,
            _orphan_targets(ws),
            _orphan_edge_messages(result),
            strict=True,
        )
    ]
    findings += [
        _finding(
            code=code,
            category="dangling_edges",
            message=f"Edge target '{v}' not found",
            source=u,
            target=v,
            relation=rel,
        )
        for (u, _, rel), targets in zip(
            result.dangling_edges, _written_targets(result), strict=True
        )
        for code, v in _codes_of(targets, ws.root_paths.values())
    ]
    # Untyped citations only: a typed one is the dangling_edges finding above, or,
    # with no source node, the E_ORPHAN_EDGE one (section 7, EC1 [root-level-citation]).
    if len(ws.files) > 1:
        findings += [
            _finding(
                code=_target_not_found(t, ws.root_paths.values()),
                category="dangling_refs",
                message=f"Citation target '{t}' not found",
                target=t,
                sites=[[ln, s] for ln, s in sites],
            )
            for t, sites in sorted(result.untyped_dangling_cites.items())
        ]
    findings += [
        _finding(
            code="E_AMBIGUOUS_TARGET",
            category="ambiguous_targets",
            message=f"Alias '{t}' is declared by {len(ids)} nodes: {', '.join(ids)}",
            target=t,
            candidates=ids,
        )
        for t, ids in result.ambiguous_targets.items()
    ]
    findings += [
        _finding(
            code=_provenance_code(cf, ws.root_paths.values()),
            category="provenance_mismatches",
            message=f"'{nid}' cited in '{cf}' but defined in '{af}'",
            node=nid,
            cited_file=cf,
            actual_file=af,
            location=loc,
        )
        for nid, cf, af, loc in result.provenance_mismatches
    ]
    findings += [
        _finding(
            code="E_UNKNOWN_QUALIFIER",
            category="unknown_qualifiers",
            message=w.message,
            file=w.file,
            line=w.line,
        )
        for w in unknown_qualifiers
    ]
    for code, category, warnings in (
        ("E_UNKNOWN_METADATA_KEY", "unknown_metadata_keys", unknown_keys),
        ("E_INVALID_METADATA_VALUE", "invalid_metadata_values", invalid_values),
    ):
        findings += [
            _finding(code=code, category=category, message=w.message, file=w.file, line=w.line)
            for w in warnings
        ]
    return findings


def _witness_text(witness: list[tuple[str, str]]) -> str:
    """A cycle witness as 'a -> b -> a', each name through _one_line."""
    return " -> ".join(_one_line(u) for u, _ in witness) + " -> " + _one_line(witness[0][0])


def _print_check_json(
    ws: _Workspace,
    cycles: list[list[tuple[str, str]]],
    orphans: list[str],
    unknown_qualifiers: list[Any],
    flow_cycles: list[list[tuple[str, str]]],
    unknown_keys: list[Any],
    invalid_values: list[Any],
) -> None:
    import json as _json

    result = ws.result
    print(
        _json.dumps(
            {
                "files": len(ws.files),
                "nodes": len(ws.ir.nodes),
                "edges": len(ws.dag.edges),
                # Information, never a finding: refs --json lists each site.
                "citations": _citation_counts(_citations(ws)),
                "cycles": cycles[0] if cycles else None,
                # Flow cycles are information, never findings (S17 [causal-acyclicity]).
                "flow_cycles": [[[u, v] for u, v in w] for w in flow_cycles],
                "orphans": orphans,
                "dangling_refs": {
                    t: [[ln, s] for ln, s in sites]
                    for t, sites in result.dangling_cites.items()
                },
                "dangling_edges": [[u, v, r] for u, v, r in result.dangling_edges],
                "provenance_mismatches": [
                    [nid, cf, af, loc]
                    for nid, cf, af, loc in result.provenance_mismatches
                ],
                # The source stripped and the target as edges shows it, as binding
                # keeps them.
                "orphan_edges": [
                    [u.strip(), v, r]
                    for (u, _, r), v in zip(result.orphan_edges, _orphan_targets(ws), strict=True)
                ],
                "ambiguous_targets": result.ambiguous_targets,
                "unknown_qualifiers": [
                    [w.file, w.line, w.message] for w in unknown_qualifiers
                ],
                "unknown_metadata_keys": [[w.file, w.line, w.message] for w in unknown_keys],
                "invalid_metadata_values": [
                    [w.file, w.line, w.message] for w in invalid_values
                ],
                "findings": _check_findings(
                    ws, cycles, orphans, unknown_qualifiers, unknown_keys, invalid_values
                ),
            }
        )
    )


def _print_check_text(
    ws: _Workspace,
    cycle: list[tuple[str, str]] | None,
    orphans: list[str],
    unknown_qualifiers: list[Any],
    flow_cycles: list[list[tuple[str, str]]],
    unknown_keys: list[Any],
    invalid_values: list[Any],
) -> None:
    result, n_files = ws.result, len(ws.files)
    label = f"Workspace Audit ({n_files} files, " if n_files > 1 else "Audit ("
    print(f"=== {label}{len(ws.ir.nodes)} nodes, {len(ws.dag.edges)} edges) ===")
    print(f"Cycles:        {'[PASS] 0' if cycle is None else f'[FAIL] {cycle}'}")
    if flow_cycles:
        print(f"Flow cycles:   [INFO] {len(flow_cycles)}")
        for witness in flow_cycles:
            print(f"  {_witness_text(witness)}")
    print(f"Orphans:       {'[PASS] 0' if not orphans else f'[FAIL] {len(orphans)}'}")
    # Every name on a finding line goes through _one_line, so each finding stays
    # one line.
    for nid in sorted(orphans):
        print(f"  {_one_line(nid)}")
    # Information, never a finding: a clean check says that citations resolve.
    counts = _citation_counts(_citations(ws))
    print(
        f"Citations:     [INFO] {counts['sites']} sites, {counts['resolved']} resolved "
        "(refs --json lists each)"
    )
    if result.orphan_edges:
        print(f"Orphan edges:  [FAIL] {len(result.orphan_edges)}")
        # The source stripped and the target as edges shows it, as binding keeps
        # them.
        for (u, _, rel), v, message in zip(
            result.orphan_edges,
            _orphan_targets(ws),
            _orphan_edge_messages(result),
            strict=True,
        ):
            print(
                f"  {_one_line(u.strip())} →({_rel_text(rel)})→ {_one_line(v)}: "
                f"{_one_line(message)}"
            )
    if result.ambiguous_targets:
        print(f"Ambiguous:     [FAIL] {len(result.ambiguous_targets)}")
        for tgt, ids in result.ambiguous_targets.items():
            print(f"  {_one_line(tgt)}: declared by {', '.join(map(_one_line, ids))}")
    if result.dangling_edges or n_files > 1:
        de = result.dangling_edges
        print(f"Dangling edges:{'[PASS] 0' if not de else f'[FAIL] {len(de)}'}")
        # The source in its written form, not bound.
        for u, v, rel in de:
            print(f"  {_one_line(u)} →({_rel_text(rel)})→ {_one_line(v)}")
    if n_files > 1:
        dc = result.dangling_cites
        print(f"Dangling refs: {'[PASS] 0' if not dc else f'[FAIL] {len(dc)}'}")
        for tgt, sites in sorted(dc.items()):
            ln, src = sites[0]
            print(f"  {_one_line(tgt)}  ({_src_loc(src, ln, ws.ir)})")
    if result.provenance_mismatches:
        pm = result.provenance_mismatches
        print(f"Provenance:    [FAIL] {len(pm)}")
        for nid, cited_file, actual_file, loc in pm:
            print(
                f"  {_one_line(nid)}: cited in '{_one_line(cited_file)}' but defined in "
                f"'{_one_line(actual_file)}'  ({_one_line(loc)})"
            )
    if unknown_qualifiers:
        print(f"Qualifiers:    [FAIL] {len(unknown_qualifiers)}")
        for w in unknown_qualifiers:
            print(f"  {_one_line(w.file)}:{w.line} {w.message}")
    metadata_findings = unknown_keys + invalid_values
    if metadata_findings:
        print(f"Metadata:      [FAIL] {len(metadata_findings)}")
        for w in metadata_findings:
            print(f"  {_one_line(w.file)}:{w.line} {_one_line(w.message)}")


def _cmd_check(args: argparse.Namespace, ws: _Workspace) -> int:
    # The 'cycles' key and the text show the first E_CYCLE finding's cycle.
    cycles = ws.dag.cyclic_components()
    cycle = cycles[0] if cycles else None
    flow_cycles = ws.dag.flow_cycles()  # information only: never sets the exit code
    orphans = ws.dag.orphans()
    unknown_qualifiers = _unknown_qualifiers(args, ws)
    unknown_keys, invalid_values = _strict_metadata_warnings(args, ws)
    result = ws.result

    failed = (
        cycle is not None
        or bool(orphans)
        or bool(result.dangling_edges)
        or bool(result.orphan_edges)
        or bool(result.ambiguous_targets)
        or bool(result.provenance_mismatches)
        or (len(ws.files) > 1 and bool(result.dangling_cites))
        or bool(unknown_qualifiers)
        or bool(unknown_keys)
        or bool(invalid_values)
    )

    if args.json_out:
        _print_check_json(
            ws, cycles, orphans, unknown_qualifiers, flow_cycles, unknown_keys, invalid_values
        )
    else:
        _print_check_text(
            ws, cycle, orphans, unknown_qualifiers, flow_cycles, unknown_keys, invalid_values
        )
    if not ws.ir.nodes:
        # An empty graph passes every category; say so, without failing.
        print(
            "Warning: no nodes found. A node is a bold label with a colon, "
            "'**Type (Topic):**', with Type in the config 'types'. "
            "Run 'lint' to see near misses.",
            file=sys.stderr,
        )
    return 1 if failed else 0


def _cmd_cycles(args: argparse.Namespace, ws: _Workspace) -> int:
    # Shows the same cycle as check: the first E_CYCLE finding's (_cmd_check).
    # The exit code follows the causal subgraph; flow cycles are listed, allowed.
    cycles = ws.dag.cyclic_components()
    if cycles:
        print(f"DAG: NO — {cycles[0]}")
    else:
        print("DAG: yes (0 cycles)")
    flow_cycles = ws.dag.flow_cycles()
    if flow_cycles:
        print(f"Flow cycles (allowed): {len(flow_cycles)}")
        for witness in flow_cycles:
            print(f"  {_witness_text(witness)}")
    return 1 if cycles else 0


def _cmd_chain(args: argparse.Namespace, ws: _Workspace) -> int:
    path = ws.dag.longest_path()
    print(f"Longest path ({len(path)} nodes):")
    # A node may be a '<file>:root' pseudo-node; its name is escaped.
    for i, nid in enumerate(path, 1):
        a = ws.dag.nodes[nid]
        print(f"  {i}. {_one_line(nid)} [{a.type}] — {a.topic}")
    return 0


def _cmd_edges(args: argparse.Namespace, ws: _Workspace) -> int:
    print(f"{'Source':<35} {'Relation':<16} Target")
    print("-" * 75)
    # The source may be a '<file>:root' pseudo-node; its name is escaped, as
    # are the relation and the target, so each row stays one line.
    for u, v, rel in ws.dag.edges:
        print(f"{_one_line(u):<35} --({_rel_text(rel)})--> {_one_line(v)}")
    return 0


def _site_file(src: str, ir: GraphIR) -> str | None:
    """The file a citation site is written in: its source node's, or the file of
    a '<file>:root' source; None when the parser records no file."""
    attr = ir.attrs.get(src)
    if attr is not None:
        return getattr(attr, "source_file", "") or None
    if src.endswith(":root"):
        return src[: -len(":root")]
    return None


def _declared_at(attr: Any) -> dict[str, Any] | None:
    """Where a resolved node is declared: file, line, type and topic; None when the
    parser records no attr for it."""
    if attr is None:
        return None
    return {
        "file": getattr(attr, "source_file", "") or None,
        "line": getattr(attr, "line", None),
        "type": getattr(attr, "type", None),
        "topic": getattr(attr, "topic", None),
    }


def _citations(ws: _Workspace) -> list[dict[str, Any]]:
    """One entry per citation site (the refs index, typed and untyped citations):
    its file and line, its source, its target as written, the declared node it
    resolves to (resolve_target's rule: None when the target is unknown, an
    ambiguous alias, or file-qualified with the wrong file) and that node's
    declaration. Ordered by file, line, source and target."""
    resolve = target_resolver(ws.ir, root_paths=ws.root_paths)
    out: list[dict[str, Any]] = []
    for target, sites in ws.written_refs.items():
        resolved = resolve(target)
        attr = ws.ir.attrs.get(resolved) if resolved is not None else None
        for line, src in sites:
            out.append(
                {
                    "file": _site_file(src, ws.ir),
                    "line": line,
                    "source": src,
                    "target": target,
                    "resolved": resolved,
                    "declared": _declared_at(attr),
                }
            )
    out.sort(key=lambda c: (c["file"] or "", c["line"], c["source"], c["target"]))
    return out


def _citation_counts(citations: list[dict[str, Any]]) -> dict[str, int]:
    """{sites, resolved}: how many citation sites, and how many resolve."""
    resolved = sum(1 for c in citations if c["resolved"] is not None)
    return {"sites": len(citations), "resolved": resolved}


def _cmd_refs(args: argparse.Namespace, ws: _Workspace) -> int:
    if args.json_out:
        import json as _json

        citations = _citations(ws)
        print(_json.dumps({**_citation_counts(citations), "citations": citations}))
        return 0
    # The target and the citing source are escaped, so each row stays one line.
    # A row whose key names no declared node keeps its written form, marked
    # '[unresolved]'; a row of a declared node ends in '[N unresolved]' when N of
    # its sites do not resolve (the sites refs --json gives resolved null).
    bind = ref_binder(ws.ir)
    bad: dict[str, int] = {}
    for c in _citations(ws):
        if c["resolved"] is None:
            key = bind(c["target"])
            bad[key] = bad.get(key, 0) + 1
    for target, sites in sorted(ws.ir.refs.items()):
        if target not in ws.ir.nodes:
            mark = "  [unresolved]"
        else:
            mark = f"  [{bad[target]} unresolved]" if bad.get(target) else ""
        print(f"{_one_line(target)}  ({len(sites)} citations){mark}")
        for line, src in sites[:3]:
            print(f"    line {line}  ← {_one_line(src)}")
        if len(sites) > 3:
            print(f"    … {len(sites) - 3} more")
    return 0


# --- ANCESTORS & DESCENDANTS WITH ALIAS RESOLUTION (S3 [alias-resolution], EC5 [alias-citation]) ---


def _query_node(args: argparse.Namespace, ws: _Workspace) -> str:
    """The declared node the argument names, through the workspace resolver."""
    canonical_id = resolve_target(ws.ir, args.node_id, root_paths=ws.root_paths)
    if canonical_id is None:
        sys.exit(f"Error: node '{args.node_id}' not found in graph")
    return canonical_id


def _cmd_ancestors(args: argparse.Namespace, ws: _Workspace) -> int:
    found = ws.dag.ancestors(_query_node(args, ws))
    print(f"Ancestors of {args.node_id}: {sorted(found) or 'none'}")
    return 0


def _cmd_descendants(args: argparse.Namespace, ws: _Workspace) -> int:
    found = ws.dag.descendants(_query_node(args, ws))
    print(f"Descendants of {args.node_id}: {sorted(found) or 'none'}")
    return 0


def _cmd_export(args: argparse.Namespace, ws: _Workspace) -> int:
    from prosedag.formatters import _exception_text, get_formatter, is_builtin_formatter
    from prosedag.formatters.mermaid import MermaidLabelError

    # Every 'Export error:' line is one line, the --format value included;
    # get_formatter writes its messages, an exception's text through
    # _exception_text, the helper the 'failed:' line uses.
    try:
        formatter = get_formatter(args.format)
    except ValueError as e:  # includes FormatterError: a broken plugin
        sys.exit(f"Export error: {_one_line(str(e))}")
    if is_builtin_formatter(formatter):
        # A built-in's other exceptions are an internal bug; a label with no
        # str() is the IR's error, its message on one line.
        try:
            output = formatter(ws.ir)
        except MermaidLabelError as e:
            sys.exit(f"Export error: {_one_line(str(e))}")
        print(output)
        return 0
    # Any exception from a plugin formatter is its error, its line one line. Its
    # output is turned into text here, so a str() that raises is that error too;
    # str.__str__ keeps a str subclass from a __str__ as print writes it, without
    # calling __str__ again. The exception text is str(e), never format(e, "");
    # when str(e) raises, the line ends at the type name.
    try:
        output = str.__str__(str(formatter(ws.ir)))
    except Exception as e:
        sys.exit(
            "Export error: "
            + _one_line(f"formatter '{args.format}' failed: " + _exception_text(e))
        )
    print(output)
    return 0


# Graph commands, keyed by subparser name. `lint` does not compile the graph.
_GRAPH_COMMANDS: dict[str, Callable[[argparse.Namespace, _Workspace], int]] = {
    "check": _cmd_check,
    "cycles": _cmd_cycles,
    "chain": _cmd_chain,
    "edges": _cmd_edges,
    "refs": _cmd_refs,
    "ancestors": _cmd_ancestors,
    "descendants": _cmd_descendants,
    "export": _cmd_export,
}


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


def _is_known_error_handler(name: str) -> bool:
    """True when codecs knows the error handler *name*. A name it rejects with a
    LookupError or a ValueError (a lone surrogate raises UnicodeEncodeError, a NUL
    ValueError) is not known: it counts as none named."""
    try:
        codecs.lookup_error(name)
    except (LookupError, ValueError):
        return False
    return True


def main() -> None:
    # An explicit --config that is missing or invalid is a usage error, never
    # a silent fallback to the defaults. A duplicate canonical ID, in one
    # file or across files, is fatal.
    # A character stdout cannot encode, such as the surrogate
    # a file name that is not UTF-8 decodes to, is a backslash escape, as on stderr, in
    # every locale. Output only: LintWarning.file and --json keep the raw name.
    # A handler other than 'strict' that PYTHONIOENCODING
    # names is kept; the variable, not the stream's handler, which a C locale sets too.
    # Under -E or -I it names none.
    # A handler Python does not know counts as none
    # named, so no LookupError reaches the user; the restore still gives it back.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    errors = getattr(sys.stdout, "errors", None)
    named = "" if sys.flags.ignore_environment else os.environ.get("PYTHONIOENCODING", "")
    handler = named.partition(":")[2]
    if handler not in ("", "strict") and _is_known_error_handler(handler):
        reconfigure = None
    if reconfigure is not None:
        reconfigure(errors="backslashreplace")
    try:
        _main()
    except ConfigError as e:
        # One line, whatever the --config name holds; the error keeps the raw name.
        sys.exit(f"Error: {_one_line(str(e))}")
    except DuplicateNodeError as e:
        sys.exit(str(e))
    except BrokenPipeError as e:
        # The reader of stdout is gone. With buffered output the shutdown flush
        # reports this (exit 120); with unbuffered output (PYTHONUNBUFFERED, -u) a
        # print raises it here first. Both end the same way: one line, exit 120,
        # no traceback. stdout points at the null device, so no later flush
        # reports it again.
        with contextlib.suppress(OSError, ValueError, AttributeError):
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, sys.stdout.fileno())
            os.close(null)
        print(f"BrokenPipeError: {_one_line(str(e))}", file=sys.stderr)
        sys.exit(120)
    finally:
        # An in-process caller gets back the handler main() found, however it ends.
        # reconfigure() flushes first: a closed pipe is left to the shutdown flush to
        # report, as before, not a traceback from here. A stdout a plugin closed
        # raises ValueError there; the run's own error or exit stands, not that.
        if reconfigure is not None:
            with contextlib.suppress(OSError, ValueError):
                reconfigure(errors=errors)


def _main() -> None:
    if "--schema" in sys.argv:
        _print_schema()
        sys.exit(0)

    args = _build_parser().parse_args()
    # Checked here, before parser dispatch, so that neither --parser nor a
    # command that never loads the config can bypass it.
    if args.config is not None:
        _explicit_config_path(args.config)
    if args.command == "lint":
        code = _cmd_lint(args)
    else:
        code = _GRAPH_COMMANDS[args.command](args, _compile(args))
    if code:
        sys.exit(code)


if __name__ == "__main__":
    main()
