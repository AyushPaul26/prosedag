"""
Meta-test: what user-facing docs state by hand agrees with its source.

R13 [doc-guards] in local_docs/code_audit_criteria.md: each doc names its guard;
this file holds the guards that are tests. The forms its bullets name as read or
not read are examples, not an exhaustive list.

- docs/agent_annotation_guide.md names only diagnostic codes with a row in the
  spec's section 7.1 table (annotation-guide-trim; its slugs and form IDs are
  checked by test_spec_slug_consistency.py, which scans docs/).
- docs/syntax_reference.md names every form the spec defines, with its slug
  (syntax-forms-once), so a form added to the spec fails until the reference
  covers it.
- Every backticked prosedag/, samples/ or tests/ path in the scanned docs
  exists, after ./, file: or a flag's = too and with a trailing line reference
  dropped, and a stray backtick, which can hide a span, is reported (a
  backtick escaped by a backslash outside a span opens none); a backticked
  bare call is defined in prosedag/ or scripts/, and a qualified call inside
  the module or class its qualifier names, except the foreign names that
  _FOREIGN_CALLS skips (`len`, `xfail`, `pytest.mark.xfail`, `Frame`): `len(x)`
  passes (docs-path-guard).
- A shell block (bash, sh, shell, console) is read one command at a time: each
  command of a line, split at ;, &, |, &&, ||, |& and a subshell's parentheses,
  is read on its own. A command runs proseDAG when, after any NAME=value
  assignments, it starts with `prosedag`, a path to prosedag_cli.py, or `python`
  or `python3` (any path) followed by `-m prosedag` or a path to prosedag_cli.py.
  Each such command parses against a parser built from the manifest and names
  existing samples/ paths, the file's for a file-qualified node argument; a
  proseDAG line with an
  unbalanced quote or a bash syntax error (a redirection without its target, an
  operator without a command before it, an unmatched parenthesis, a word after a
  subshell, a ( where no command starts) is reported, as is one that ends in |,
  |&, && or ||, which bash would continue on the next line (docs-cli-guard,
  cli-guard-trailing-operator). A proseDAG line holding an unquoted $(
  (`echo $(prosedag samples/argument.md check)`,
  `FOO=$(echo a) prosedag samples/argument.md check`) or a function definition
  before its command (`f() { :; }; prosedag samples/argument.md check`) is
  reported too, as a ( where no command starts, though bash accepts it. Not
  read, as no live doc writes them: a command after a reserved word or `!`
  (`if`, `for`, `while`, `{`, a function body); one run by another command
  (`time`, `exec`, `command`, `env`, `nice`, `timeout`, `xargs`, `bash -c`,
  `sh -c`); one inside a double-quoted substitution
  (`echo "$(prosedag ...)"`) or at the start of a backtick substitution
  (``echo `prosedag ...` ``); one after an assignment whose unquoted backtick
  substitution holds a blank (``FOO=`echo a b` prosedag ...``) or whose
  double-quoted substitution holds a quoted blank
  (`FOO="$(echo "a b")" prosedag ...`); a python with an option or a version
  (`python -u`, `python -B`, `python3.12`); `-mprosedag`;
  `-m prosedag.cli.query`; and prosedag run by its path (`.venv/bin/prosedag`).
  Read, though: a command after an assignment of a double-quoted substitution
  with a bare blank (`FOO="$(echo a b)" prosedag ...`) or of a double-quoted
  backtick substitution (``FOO="`echo a b`" prosedag ...``); and a command after
  an operator inside backticks
  (``echo `cd x; prosedag samples/argument.md check` ``), read with the closing
  backtick stuck to its last word (reported as invalid choice: ``'check`'``).
  Nothing is run; the manifest is imported, as in test_manifest_drift.py.
- The docs/architecture.md "File layout" tree names every .py file under
  prosedag/, and every prosedag/ file it names exists; the README "CLI
  reference" table has one row per manifest command (docs-one-home).
- The docs/extension_guide.md NodeAttr and GraphIR listings name exactly the
  fields of prosedag/ir.py, and the docs/architecture.md Graph listing names
  exactly the methods of engine.Graph, every public one included
  (docs-one-home). Both read the source with ast, not by import.
- The spec's S11 example config, the section's only json block, parses and
  loads through load_config (docs-one-home).
- The README "Docs" index links every docs/*.md file (P5-9).
- Before its decision history, the spec has one definition of each nonterminal
  over all its ebnf blocks, and each rule quoted in a code span of its prose
  equals that definition, the (* comments *) dropped and whitespace aside,
  except inside a quoted literal or a bracket class, where it is kept (P5-29).
- S6's CitationBlock, read as a regex, matches each bracket '[-> <body>]' of
  1 to 5 tokens exactly when citation_clauses reads a target in it and the items
  citation_non_targets lists for it are exactly the relation texts of its
  relation-only clauses (leading commas, then one relation, whitespace around
  them aside), as a multiset (P7-4).
- Each character str.isspace() accepts, the set CitationWs admits, before the
  relation or after it inside a citation clause's parentheses still gives the
  typed edge (TargetClause) and matches both the parser and CitationBlock in a
  relation-only clause (OtherClause).
- S4's HeaderWs, read as a regex, admits a separator exactly where parse declares
  the header with its aliases, at each HeaderWs site, the empty separator
  tried too; the site inside a two-word qualifier is read against S4's
  Qualifier on the qualifier text instead, as the empty separator makes one
  word there. S4's and S5's wording says spaces or tabs (P7-37).

The path and CLI guards scan README.md and every docs/*.md except
docs/roadmap.md, whose commands and API are planned, not built. A fenced block
is read where a fence line starts, after at most three spaces, with three or
more backticks or tildes: a backtick fence's info string holds no backtick, so
a line that starts with a triple-backtick span is prose, and a fence left open
runs to the document's end. A fence that CommonMark reads inside a blockquote,
on a list marker line, or four or more spaces into a list item is not read. The
guards do not know a fence's container: a fence ends for them only at its
closing fence line, never at the end of the list item or blockquote that holds
it, as CommonMark ends it. So the indented closing fence of a list-marker fence
they do not read opens a block for them, and that block, or a fence left open in
a list item, runs on and swallows the next shell block, whose lines go unread.
"""

from __future__ import annotations

import argparse
import ast
import functools
import json
import re
import shlex
import sys
from collections import Counter
from pathlib import Path
from typing import Any, NoReturn

from prosedag.cli._manifest import COMMANDS, GLOBAL_FLAGS
from prosedag.linter import lint_text
from prosedag.parsers.markdown_parser import (
    _CONFIG_KEY_SHAPES,
    citation_clauses,
    citation_non_targets,
    load_config,
    parse,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC = _REPO_ROOT / "docs" / "specification.md"
_ANNOTATION_GUIDE = _REPO_ROOT / "docs" / "agent_annotation_guide.md"
_SYNTAX_REFERENCE = _REPO_ROOT / "docs" / "syntax_reference.md"
_SPEC_TEXT = _SPEC.read_text(encoding="utf-8")
_README = _REPO_ROOT / "README.md"
_ARCHITECTURE = _REPO_ROOT / "docs" / "architecture.md"
_EXTENSION_GUIDE = _REPO_ROOT / "docs" / "extension_guide.md"
_SCANNED_DOCS = [_README] + [
    p for p in sorted((_REPO_ROOT / "docs").glob("*.md")) if p.name != "roadmap.md"
]

_CODE = re.compile(r"\b[EWH]_[A-Z][A-Z0-9_]*\b")
# | `E_CYCLE` | emitted | ...: a row of the spec's diagnostics table.
_CODE_ROW = re.compile(r"^\|\s*`([EWH]_[A-Z][A-Z0-9_]*)`\s*\|", re.M)
# **F6 [`cross-boundary-edge`]**: a form definition in the spec.
_FORM_DEFINITION = re.compile(r"\*\*(F\d+) \[`([a-z0-9-]+)`\]\*\*")
# A fence: a backtick fence's info string holds no backtick, so '```a``` is a span.'
# is prose; a tilde fence's may hold one.
_FENCE = re.compile(r"^ {0,3}(`{3,}(?=[^`]*$)|~{3,})")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_BACKTICKS = re.compile(r"`+")
# A repo path inside a code span, bare or quoted: `"samples/workspace/auth_service.md"`,
# or after ./, file: or a flag's =: `--config=./samples/argument_config.json`.
_REPO_PATH = re.compile(
    r"""(?:^|(?<=[\s"'(]))(?:--?[\w-]+=)?(?:file:)?(?:\./)?((?:prosedag|samples|tests)/[^\s"'`()]*)"""
)
# A line reference that ends a path: prosedag/ir.py:10-20, tests/x.py#L10-L20.
_LINE_REFERENCE = re.compile(r"(?::\d+(?:-\d+)?|#L\d+(?:-L?\d+)?)$")
# A call in a code span: `engine.build(ir)`, `Graph.find_cycle()`.
_CALL = re.compile(r"^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\(.*\)")
# Called names that are not proseDAG's: Python builtins/stdlib helpers, pytest
# helpers (including those cited in docs/code_audit_criteria.md), and the
# illustrative state machine's frames in spec section 4.
_FOREIGN_CALLS = frozenset(
    {
        "len",
        "set",
        "field",
        "copy.deepcopy",
        "text.replace",
        "ep.load",
        "xfail",
        "pytest.mark.xfail",
        "pytest.xfail",
        "pytest.skip",
        "Frame",
    }
)
_SHELL_LANGUAGES = frozenset({"bash", "sh", "shell", "console"})
# A word: plain text, an escaped character and quoted parts, in any order.
_SHELL_WORD = r"""(?:[^\s;|&()<>"'\\]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+"""
# One token of a shell line. Nothing matches an unbalanced quote or a final
# backslash. A # is a comment only where a word would start. A redirection, its
# file-descriptor number included, comes before the operators, so &>, &>> and >|
# are one redirection, not & or | after it. &> and &>> take no number: the 2 of
# 2&> x is a word, as bash reads it.
_SHELL_TOKEN = re.compile(
    r"""[ \t]+|(?P<redirection>&>>|&>|\d*(?:>\||<<<|<<-|<<|<>|<&|>&|>>|<|>))"""
    rf"""|(?P<operator>&&|\|\||\|&|[;|&])|(?P<paren>[()])|(?P<comment>\#.*)|(?P<word>{_SHELL_WORD})"""
)
# After >& or <&, a run of digits that a redirection follows with no blank is the
# target word, not that redirection's file-descriptor number: the 1 of 2>&1>out.txt.
# The groups that never match give it the names of a _SHELL_TOKEN match.
_DUP_TARGET = re.compile(r"(?P<word>\d+)(?=[<>])|(?P<redirection>(?!))(?P<operator>)(?P<paren>)(?P<comment>)")
# The operators a line may not end in: bash would read the next line as their command.
_CONTINUING_OPERATORS = frozenset({"|", "|&", "&&", "||"})
# The blanks that end a line. One after a backslash is escaped: an argument, not a blank.
_LINE_END_BLANKS = re.compile(r"(?<!\\)\s+$")
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_AMALGAM = re.compile(r"(?:.*/)?prosedag_cli\.py")
_PYTHON = re.compile(r"(?:.*/)?python3?")
_SPEC_HISTORY = "\n## Appendix: Decision history"
# The start of a rule, in an ebnf block or a code span: CitationWs ::= [\s]*
_EBNF_RULE = re.compile(r"^[ \t]*([A-Za-z]\w*)[ \t]*::=", re.M)
_EBNF_COMMENT = re.compile(r"\(\*.*?\*\)", re.S)


def _codes(text: str) -> set[str]:
    return set(_CODE.findall(text))


def _table_codes(spec: str) -> set[str]:
    """The codes of the rows of the diagnostics table, in *spec*'s section 7.1."""
    return set(_CODE_ROW.findall(_section(spec, "### 7.1 Diagnostic Codes")))


def _unknown_codes(doc: str, spec: str) -> list[str]:
    """Diagnostic codes *doc* names that *spec*'s diagnostics table has no row for."""
    return sorted(_codes(doc) - _table_codes(spec))


def _spec_forms(spec: str) -> list[tuple[str, str]]:
    """(form ID, slug) for every form the spec defines, in spec order."""
    return _FORM_DEFINITION.findall(spec)


def _missing_forms(doc: str, spec: str) -> list[str]:
    """Spec forms that *doc* does not name as `F<n> [slug]` (slug backticked or not)."""
    return [
        f"{form} [{slug}]" for form, slug in _spec_forms(spec)
        if not re.search(rf"\b{form} \[`?{re.escape(slug)}`?\]", doc)
    ]


def _fenced_blocks(doc: str) -> list[tuple[str, list[str]]]:
    """(info string, lines) for every fenced code block in *doc*; a block left open
    runs to the document's end. A block ends only at its closing fence line, not at
    the end of the list item or blockquote (its container) that holds it."""
    blocks: list[tuple[str, list[str]]] = []
    fence, info = "", ""
    body: list[str] = []
    for line in doc.splitlines():
        m = _FENCE.match(line)
        if not fence:
            if m:
                fence, info, body = m.group(1), line[m.end():].strip(), []
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not line[m.end():].strip():
            blocks.append((info, body))
            fence = ""
        else:
            body.append(line)
    return [*blocks, (info, body)] if fence else blocks


def _shell_tokens(line: str) -> tuple[list[re.Match[str]], str]:
    """The tokens of one shell *line*, blanks dropped, and the text the scan stopped
    at: '' at the line's end, a lone backslash when the line continues, else an
    unbalanced quote. A blank is dropped, so after >& or <& the next token, blanks
    skipped, is tried as a digit target first."""
    tokens: list[re.Match[str]] = []
    pos = 0
    while m := (
        tokens and tokens[-1].group().endswith((">&", "<&")) and _DUP_TARGET.match(line, pos)
    ) or _SHELL_TOKEN.match(line, pos):
        pos = m.end()
        if m.lastgroup:
            tokens.append(m)
    return tokens, line[pos:]


def _shell_syntax_error(tokens: list[re.Match[str]]) -> str:
    """The first bash syntax error of one line's *tokens*, '' if none: a redirection
    whose target word is missing, an operator with no command before it, a line that
    ends in an operator that continues it, a ( where no command starts, a ) that
    closes nothing or follows no command, ; or &, and a ( left open."""
    errors: list[str] = []
    target = ""  # the redirection whose target is the next word
    command = False  # the current command has a word or a redirection
    closed = False  # a ) has just closed a subshell
    after = ""  # the operator or ( before the current command
    depth = 0
    for m in tokens:
        text = m.group()
        if target and not m["word"]:
            errors.append(f"no target after {target}")
            target = ""
        if m["word"]:
            if target:
                target = ""
            elif closed:
                errors.append(f"{text} after a subshell")
            command = True
        elif m["redirection"]:
            target, command = text, True
        elif text == "(":
            if command or closed:
                errors.append("( where no command starts")
            after, command, closed, depth = "(", False, False, depth + 1
        elif text == ")":
            if not depth:
                errors.append(") with no ( open")
            elif not (command or closed or after in (";", "&")):
                errors.append(f") after {after}")
            command, closed, depth = False, True, max(depth - 1, 0)
        elif m["operator"]:
            if not (command or closed):
                errors.append(f"{text} with no command before it")
            after, command, closed = text, False, False
    if target:
        errors.append(f"no target after {target}")
    if depth:
        errors.append("( left open")
    if not (command or closed) and after in _CONTINUING_OPERATORS:
        errors.append(f"the line ends in {after}")
    return errors[0] if errors else ""


def _shell_scan(line: str) -> tuple[list[list[str]], str]:
    """The commands of one shell *line*, each a list of words (redirections, their
    targets and comments dropped), and what is wrong with the line: '' if nothing,
    else an unbalanced quote (or a final backslash) or its first syntax error."""
    tokens, rest = _shell_tokens(line)
    commands: list[list[str]] = [[]]
    target = False
    for m in tokens:
        if m["word"] and not target:
            commands[-1] += shlex.split(m["word"])
        elif m["operator"] or m["paren"]:
            commands.append([])
        target = bool(m["redirection"])
    error = _shell_syntax_error(tokens)
    problem = "unbalanced quote" if rest else error and f"syntax error: {error}"
    return [c for c in commands if c], problem


def _shell_lines(body: list[str], console: bool) -> list[str]:
    """The lines a shell block runs, a '$ ' prompt dropped and the line of a final
    backslash joined to the next; a backslash before a blank escapes the blank. In a
    *console* block only '$ ' lines run; the rest is output."""
    lines: list[str] = []
    pending = ""
    for raw in body:
        if not pending:
            raw = raw.lstrip()
            if not raw.startswith("$ ") and console:
                continue
            raw = raw.removeprefix("$ ")
        line = pending + _LINE_END_BLANKS.sub("", raw)
        pending = line[:-1] if _shell_tokens(line)[1] == "\\" else ""
        if not pending:
            lines.append(line)
    return [*lines, pending] if pending else lines


def _cli_args(words: list[str]) -> list[str] | None:
    """The arguments of a command that runs proseDAG, None for any other command."""
    while words and _ASSIGNMENT.match(words[0]):
        words = words[1:]
    head, rest = words[0] if words else "", words[1:]
    if head == "prosedag" or _AMALGAM.fullmatch(head):
        return rest
    if not _PYTHON.fullmatch(head):
        return None
    if rest[:2] == ["-m", "prosedag"]:
        return rest[2:]
    return rest[1:] if rest and _AMALGAM.fullmatch(rest[0]) else None


def _cli_lines(doc: str) -> list[tuple[str, list[str] | str]]:
    """(line, arguments) for every proseDAG command in *doc*'s shell blocks, and
    (line, problem) for a proseDAG line with an unbalanced quote or a syntax error."""
    lines: list[tuple[str, list[str] | str]] = []
    for info, body in _fenced_blocks(doc):
        language = info.split()[0] if info else ""
        if language not in _SHELL_LANGUAGES:
            continue
        for line in _shell_lines(body, language == "console"):
            commands, problem = _shell_scan(line)
            args = [a for a in map(_cli_args, commands) if a is not None]
            lines += [(line, a) for a in args]
            if args and problem:
                lines.append((line, problem))
    return lines


class _ManifestParser(argparse.ArgumentParser):
    """The runners' argparse, that reports a bad line instead of ending the run."""

    def error(self, message: str) -> NoReturn:
        raise ValueError(message)

    def print_help(self, file: Any = None) -> None:
        pass  # exit() follows, as SystemExit: --help stops the parse, as in the runners


def _add_flags(parser: argparse.ArgumentParser, flags: dict[str, Any]) -> None:
    for flag, spec in flags.items():
        parser.add_argument(flag, action="store_true" if spec["type"] == "boolean" else "store")


def _manifest_parser(commands: list[dict[str, Any]], global_flags: dict[str, Any]) -> argparse.ArgumentParser:
    """A parser of the shape of cli.query._build_parser(), built from the manifest."""
    parser = _ManifestParser()
    parser.add_argument("document")
    _add_flags(parser, {f: spec for f, spec in global_flags.items() if f != "--schema"})
    sub = parser.add_subparsers(dest="command", required=True)
    for command in commands:
        subparser = sub.add_parser(command["name"])
        for positional in command["positional_args"]:
            subparser.add_argument(positional["name"])
        _add_flags(subparser, command["flags"])
    return parser


def _cli_problems(
    args: list[str], commands: list[dict[str, Any]], global_flags: dict[str, Any], root: Path
) -> list[str]:
    """What is wrong with one CLI line's *args* against the manifest. An argument after
    the command can be a node qualified by its file, file.md#@id: its file is the path."""
    names = {c["name"] for c in commands}
    command = next((i for i, a in enumerate(args) if a in names), len(args))
    paths = [
        (a.partition("=")[2] if a.startswith("--") else a.partition("#")[0] if i > command else a).removeprefix("./")
        for i, a in enumerate(args)
    ]
    problems = [f"no such sample: {p}" for p in paths if p.startswith("samples/") and not (root / p).exists()]
    if "--schema" in args:  # handled before argparse, wherever it stands
        rest = [a for a in args if a != "--schema"]
        if rest and (len(rest) > 1 or rest[0] not in names):
            problems.append(f"--schema takes at most a command name, not {rest}")
        return problems
    try:
        _manifest_parser(commands, global_flags).parse_args(args)
    except ValueError as e:
        problems.append(f"{e}: {args}")
    except SystemExit:
        pass  # --help
    return problems


def _doc_cli_problems(doc: str, root: Path) -> list[str]:
    """Each problem of the proseDAG lines in *doc*'s shell blocks, with its line."""
    return [
        f"{line}: {problem}"
        for line, args in _cli_lines(doc)
        for problem in ([args] if isinstance(args, str) else _cli_problems(args, COMMANDS, GLOBAL_FLAGS, root))
    ]


def _section(doc: str, heading: str) -> str:
    """*doc* from the line *heading* up to the next heading of the same or a higher level."""
    level = heading.split(" ", 1)[0]
    m = re.search(rf"^{re.escape(heading)}[ \t]*$", doc, re.M)
    if not m:
        return ""
    end = re.search(rf"^#{{1,{len(level)}}} ", doc[m.end():], re.M)
    return doc[m.start(): m.end() + end.start()] if end else doc[m.start():]


def _tree_files(section: str) -> list[str]:
    """The file paths of the first fenced tree in *section* ('dir/' lines nest by indent)."""
    blocks = _fenced_blocks(section)
    dirs: list[tuple[int, str]] = []
    files: list[str] = []
    for line in blocks[0][1] if blocks else []:
        if not line.strip():
            continue
        indent, name = len(line) - len(line.lstrip()), line.split()[0]
        dirs = [(i, d) for i, d in dirs if i < indent]
        if name.endswith("/"):
            dirs.append((indent, name))
        else:
            files.append("".join(d for _, d in dirs) + name)
    return files


def _tree_problems(section: str, root: Path) -> list[str]:
    """Package files the tree in *section* omits, and prosedag/ files it names that do not exist."""
    named = _tree_files(section.partition("**Dependency directions**")[0])
    modules = sorted(
        p.relative_to(root).as_posix() for p in (root / "prosedag").rglob("*.py") if "__pycache__" not in p.parts
    )
    return [f"not in the tree: {m}" for m in modules if m not in named] + [
        f"does not exist: {n}" for n in named if n.startswith("prosedag/") and not (root / n).is_file()
    ]


def _cli_table_commands(readme: str) -> list[str]:
    """The backticked command name that starts each row of the README CLI reference table."""
    return re.findall(r"(?m)^\|\s*`([a-z][a-z-]*)", _section(readme, "## CLI reference"))


def _class_def(source: str, name: str) -> ast.ClassDef:
    return next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == name)


def _source_fields(source: str, cls: str) -> list[str]:
    """The annotated fields of class *cls* in *source*."""
    return [
        n.target.id for n in _class_def(source, cls).body
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
    ]


def _source_methods(source: str, cls: str) -> list[str]:
    return [n.name for n in _class_def(source, cls).body if isinstance(n, ast.FunctionDef)]


def _python_listing(doc: str, cls: str) -> str:
    """The ```python block of *doc* that defines class *cls* ('' if none)."""
    return next(
        ("\n".join(b) for info, b in _fenced_blocks(doc) if info == "python" and f"class {cls}" in "\n".join(b)), ""
    )


def _listed_fields(listing: str, cls: str) -> list[str]:
    """The `name:` lines of class *cls* in *listing*, up to the next unindented line."""
    body = re.search(rf"^class {cls}\b.*\n((?:[ \t]+.*\n?|\n)*)", listing, re.M)
    return re.findall(r"(?m)^[ \t]+(\w+)\s*:", body.group(1)) if body else []


def _field_problems(listing: str, source: str, cls: str) -> list[str]:
    listed, real = _listed_fields(listing, cls), _source_fields(source, cls)
    return [f"{cls} lacks {f}" for f in real if f not in listed] + [
        f"{cls} has no field {f}" for f in listed if f not in real
    ]


def _method_problems(listing: str, source: str) -> list[str]:
    listed, real = re.findall(r"\bdef (\w+)\(", listing), _source_methods(source, "Graph")
    return [f"Graph listing lacks {m}" for m in real if not m.startswith("_") and m not in listed] + [
        f"Graph has no method {m}" for m in listed if m not in real
    ]


def _s11_config_problems(spec: str) -> list[str]:
    """Why the S11 section's json block is not one config that load_config accepts,
    with only S11 keys (load_config ignores an unknown, e.g. misspelled, key: P5-17)."""
    s11 = re.search(r"^## 5\. \*\*S11 .*?(?=^#{1,3} )", spec, re.M | re.S)
    blocks = [b for info, b in _fenced_blocks(s11.group(0) if s11 else "") if info == "json"]
    if len(blocks) != 1:
        return [f"S11 has {len(blocks)} json blocks, not 1"]
    try:
        raw = json.loads("\n".join(blocks[0]))
        load_config(raw)
    except ValueError as e:  # json.JSONDecodeError and ConfigError are ValueErrors
        return [f"{type(e).__name__}: {e}"]
    return [f"S11 example has unknown key '{k}'" for k in raw if k not in _CONFIG_KEY_SHAPES]


def _unindexed_docs(readme: str, docs: list[str]) -> list[str]:
    """Names in *docs* that the README "Docs" section does not link as (docs/<name>)."""
    index = _section(readme, "## Docs")
    return [d for d in docs if f"](docs/{d})" not in index and f"](docs/{d}#" not in index]


def _prose(doc: str) -> str:
    """*doc* without its fenced code blocks, one left open included."""
    lines: list[str] = []
    fence = ""
    for line in doc.splitlines():
        m = _FENCE.match(line)
        if not fence:
            if m:
                fence = m.group(1)
            else:
                lines.append(line)
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not line[m.end():].strip():
            fence = ""
    return "\n".join(lines)


def _code_spans(doc: str) -> tuple[list[str], list[str]]:
    """The code spans of *doc*'s prose, one line at a time, and the lines holding a
    stray backtick: a run that no run of the same length closes on its line. Outside
    a span, a backtick after an odd run of backslashes is a literal, so the rest of
    its run is a run one shorter (CommonMark); inside a span a backslash is literal."""
    spans: list[str] = []
    strays: list[str] = []
    for line in _prose(doc).splitlines():
        pos = 0
        while opener := _BACKTICKS.search(line, pos):
            run = opener.group()
            escapes = len(line[pos:opener.start()]) - len(line[pos:opener.start()].rstrip("\\"))
            pos = opener.end()
            if escapes % 2:
                run = run[1:]
                if not run:
                    continue
            closer = re.compile(rf"(?<!`){run}(?!`)").search(line, pos)
            if closer:
                spans.append(line[pos:closer.start()])
                pos = closer.end()
            else:
                strays.append(line)
    return spans, strays


def _glob_pattern(path: str) -> str:
    """*path* as a glob pattern that reads the same on every Python: a run of two or
    more * inside a component is *, as bash without globstar and Python 3.13+ read
    it (3.12 and earlier raise ValueError); a component that is exactly ** stays
    recursive."""
    return "/".join(c if c == "**" else re.sub(r"\*{2,}", "*", c) for c in path.split("/"))


def _missing_paths(doc: str, root: Path) -> list[str]:
    """Backticked prosedag/, samples/ or tests/ paths in *doc* that match nothing under
    *root*, as written, and each line with a stray backtick, which can hide a span
    behind it. A path with a * is a glob (_glob_pattern)."""
    spans, strays = _code_spans(doc)
    missing: list[str] = []
    for span in spans:
        for path in _REPO_PATH.findall(span):
            path = _LINE_REFERENCE.sub("", path.split("::")[0].rstrip(".,;:"))
            found = any(root.glob(_glob_pattern(path))) if "*" in path else (root / path).exists()
            if not found:
                missing.append(path)
    return missing + [f"stray backtick: {line}" for line in strays]


def _inner_names(node: ast.AST) -> set[str]:
    """Every def and class name inside *node*."""
    return {
        n.name for n in ast.walk(node)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not node
    }


@functools.cache
def _defined_names(root: Path) -> dict[str, set[str]]:
    """The names defined inside each module and class of the .py files under
    root/prosedag and root/scripts, a leading underscore dropped from its key;
    the key '' holds every name."""
    defined: dict[str, set[str]] = {"": set()}
    for folder in ("prosedag", "scripts"):
        for py in (root / folder).rglob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            defined[""] |= _inner_names(tree)
            scopes = [(py.stem, tree), *((n.name, n) for n in ast.walk(tree) if isinstance(n, ast.ClassDef))]
            for name, node in scopes:
                defined.setdefault(name.removeprefix("_"), set()).update(_inner_names(node))
    return defined


def _unknown_calls(doc: str, defined: dict[str, set[str]]) -> list[str]:
    """Backticked calls in *doc* that are not foreign, and whose last name the name
    before it does not define (a bare name: is defined nowhere in *defined*). The
    spans are _code_spans', so an escaped backtick opens none; the path guard
    reports the lines with a stray backtick."""
    unknown: list[str] = []
    for span in _code_spans(doc)[0]:
        m = _CALL.match(span.strip())
        if not m:
            continue
        name = m.group(1)
        qualifier, _, last = name.rpartition(".")
        if name not in _FOREIGN_CALLS and last not in defined.get(qualifier.rpartition(".")[2].removeprefix("_"), ()):
            unknown.append(name)
    return unknown


_EBNF_KEPT = re.compile(r"('[^']*'|\[(?:\\.|[^\]\\])*\])|\s+")


def _ebnf_definitions(text: str) -> list[tuple[str, str]]:
    """(nonterminal, right-hand side) per rule of *text*, comments dropped and whitespace
    too, except inside a quoted literal or a bracket class (ebnf-literal-whitespace).
    A rule runs up to the next rule, so it may wrap."""
    text = _EBNF_COMMENT.sub("", text)
    starts = list(_EBNF_RULE.finditer(text))
    ends = [m.start() for m in starts[1:]] + [len(text)]
    return [
        (m.group(1), _EBNF_KEPT.sub(lambda k: k.group(1) or "", text[m.end():end]))
        for m, end in zip(starts, ends, strict=False)
    ]


def _ebnf_rules(spec: str) -> list[tuple[str, str]]:
    """The rules of the ebnf blocks of *spec*, before its decision history."""
    blocks = _fenced_blocks(spec.partition(_SPEC_HISTORY)[0])
    return [r for info, body in blocks if info.split()[:1] == ["ebnf"] for r in _ebnf_definitions("\n".join(body))]


def _ebnf_problems(spec: str) -> list[str]:
    """Each nonterminal *spec* defines twice, and each rule its prose quotes in a code
    span that is not its definition; the decision history is not read."""
    rules = _ebnf_rules(spec)
    names = [name for name, _ in rules]
    defined = dict(rules)
    quotes = [q for span in _code_spans(spec.partition(_SPEC_HISTORY)[0])[0] for q in _ebnf_definitions(span)]
    return sorted({f"two definitions: {n}" for n in names if names.count(n) > 1}) + [
        f"quote is not its definition: {n} ::= {rhs}" for n, rhs in quotes if defined.get(n) != rhs
    ]


_EBNF_TOKEN = re.compile(r"\s+|'[^']*'|\[(?:\\.|[^\]\\])*\]|[A-Za-z]\w*|[()|*+?]")


def _ebnf_raw_rules(spec: str) -> dict[str, str]:
    """Nonterminal to right-hand side per rule of the spec's ebnf blocks, comments
    dropped and every inner whitespace kept, so a literal or a bracket class reads as
    written for _ebnf_regex."""
    blocks = _fenced_blocks(spec.partition(_SPEC_HISTORY)[0])
    rules: dict[str, str] = {}
    for info, body in blocks:
        if info.split()[:1] == ["ebnf"]:
            text = _EBNF_COMMENT.sub("", "\n".join(body))
            starts = list(_EBNF_RULE.finditer(text))
            ends = [m.start() for m in starts[1:]] + [len(text)]
            rules.update((m.group(1), text[m.end():end].strip()) for m, end in zip(starts, ends, strict=False))
    return rules


def _ebnf_regex(rules: dict[str, str], name: str) -> str:
    """The rule *name* as a regular expression: a quoted literal is escaped, a bracket
    class is a regex class, a nonterminal is expanded, ( ) | * + ? are kept."""
    rhs = rules[name]
    out: list[str] = []
    pos = 0
    while pos < len(rhs):
        m = _EBNF_TOKEN.match(rhs, pos)
        assert m is not None, f"{name}: cannot read {rhs[pos:]!r}"
        tok, pos = m.group(), m.end()
        if tok[0] == "'":
            out.append(re.escape(tok[1:-1]))
        elif tok[0] == "[" or tok in "()|*+?":
            out.append(tok)
        elif not tok.isspace():
            out.append(f"(?:{_ebnf_regex(rules, tok)})")
    return "".join(out)


# Structural token alphabet for the depth-5 Cartesian sweep. Whitespace variants
# inside relation parentheses (ASCII, line breaks, U+001C..U+001F, U+00A0, etc.)
# are covered exhaustively across all 29 str.isspace() characters for both
# TargetClause and OtherClause in test_citation_relation_admits_every_isspace_character.
_CITATION_TOKENS = ("@a", "@b", ",", ";", " ", "(supports)", "junk")
_CLAUSE_RELATION = re.compile(r"[,\s]*(\(\s*[a-z][a-z0-9_-]*\s*\))\s*")


def _citation_bodies(n: int) -> list[str]:
    bodies = [""]
    for _ in range(n):
        bodies = [b + t for b in bodies for t in _CITATION_TOKENS]
    return bodies


def _citation_parsed(body: str) -> bool:
    """The parser reads '[-> <body>]' as a citation of grammatical clauses: citation_clauses
    gives it a target and the items citation_non_targets lists for it are exactly the
    relation texts of its relation-only clauses (leading commas, then one relation,
    whitespace around them aside), as a multiset (citation-guard-oracle)."""
    prose = f"[-> {body}]"
    relations = Counter(m.group(1) for c in body.split(";") if (m := _CLAUSE_RELATION.fullmatch(c)))
    return any(targets for _, targets, _ in citation_clauses(prose)) and Counter(
        item for item, _ in citation_non_targets(prose)
    ) == relations


def _citation_block_mismatches(spec: str) -> list[str]:
    """Each bracket '[-> <body>]', its body 1 to 5 tokens, that S6's CitationBlock
    matches while the parser does not read it as a grammatical citation, or the reverse."""
    block = re.compile(_ebnf_regex(_ebnf_raw_rules(spec), "CitationBlock"))
    mismatches: list[str] = []
    for n in range(1, 6):
        for body in _citation_bodies(n):
            prose = f"[-> {body}]"
            parsed = _citation_parsed(body)
            if parsed != bool(block.fullmatch(prose)):
                mismatches.append(f"{prose!r}: parser {parsed}")
    return mismatches


def test_annotation_guide_names_codes() -> None:
    assert _codes(_ANNOTATION_GUIDE.read_text(encoding="utf-8")), "no code found in the guide"


def test_annotation_guide_codes_are_in_spec() -> None:
    unknown = _unknown_codes(_ANNOTATION_GUIDE.read_text(encoding="utf-8"), _SPEC_TEXT)
    assert not unknown, f"docs/agent_annotation_guide.md names codes the spec does not: {unknown}"


def test_spec_defines_forms() -> None:
    assert len(_spec_forms(_SPEC_TEXT)) >= 6, "fewer than six form definitions found in the spec"


def test_syntax_reference_names_every_spec_form() -> None:
    missing = _missing_forms(_SYNTAX_REFERENCE.read_text(encoding="utf-8"), _SPEC_TEXT)
    assert not missing, f"docs/syntax_reference.md does not name these spec forms: {missing}"


def test_docs_name_paths() -> None:
    spans = [s for d in _SCANNED_DOCS for s in _CODE_SPAN.findall(d.read_text(encoding="utf-8"))]
    assert any(_REPO_PATH.search(s) for s in spans), "no backticked repo path found in the docs"
    assert any(_CALL.match(s) for s in spans), "no backticked call found in the docs"


def test_backticked_paths_exist() -> None:
    missing = {
        d.name: m for d in _SCANNED_DOCS if (m := _missing_paths(d.read_text(encoding="utf-8"), _REPO_ROOT))
    }
    assert not missing, f"backticked paths that do not exist: {missing}"


def test_backticked_calls_are_defined() -> None:
    defined = _defined_names(_REPO_ROOT)
    unknown = {
        d.name: u for d in _SCANNED_DOCS if (u := _unknown_calls(d.read_text(encoding="utf-8"), defined))
    }
    assert not unknown, f"backticked calls not defined in prosedag/ or scripts/, or not in their qualifier: {unknown}"


def test_docs_have_cli_lines() -> None:
    assert sum(len(_cli_lines(d.read_text(encoding="utf-8"))) for d in _SCANNED_DOCS) >= 10


def test_bash_cli_lines_match_manifest() -> None:
    problems = {
        d.name: p for d in _SCANNED_DOCS if (p := _doc_cli_problems(d.read_text(encoding="utf-8"), _REPO_ROOT))
    }
    assert not problems, f"shell lines that do not match the --schema manifest: {problems}"


def test_architecture_tree_matches_package() -> None:
    section = _section(_ARCHITECTURE.read_text(encoding="utf-8"), "## File layout")
    assert "prosedag/ir.py" in _tree_files(section), "no file tree found under 'File layout'"
    problems = _tree_problems(section, _REPO_ROOT)
    assert not problems, f"docs/architecture.md file tree vs prosedag/: {problems}"


def test_readme_cli_table_lists_manifest_commands() -> None:
    table = _cli_table_commands(_README.read_text(encoding="utf-8"))
    assert sorted(table) == sorted(c["name"] for c in COMMANDS)


def test_extension_guide_listing_matches_ir() -> None:
    guide = _EXTENSION_GUIDE.read_text(encoding="utf-8")
    source = (_REPO_ROOT / "prosedag" / "ir.py").read_text(encoding="utf-8")
    problems: list[str] = []
    for cls in ("NodeAttr", "GraphIR"):
        listing = _python_listing(guide, cls)
        assert _listed_fields(listing, cls), f"no {cls} listing in docs/extension_guide.md"
        problems += _field_problems(listing, source, cls)
    assert not problems, f"docs/extension_guide.md listing vs prosedag/ir.py: {problems}"


def test_architecture_graph_listing_matches_engine() -> None:
    engine = _section(_ARCHITECTURE.read_text(encoding="utf-8"), "### 3. Engine — `Graph`")
    listing = _python_listing(engine, "Graph")
    assert "def find_cycle(" in listing, "no Graph listing under '### 3. Engine'"
    problems = _method_problems(listing, (_REPO_ROOT / "prosedag" / "engine.py").read_text(encoding="utf-8"))
    assert not problems, f"docs/architecture.md Graph listing vs prosedag/engine.py: {problems}"


def test_spec_s11_example_loads() -> None:
    assert _s11_config_problems(_SPEC_TEXT) == []


def test_syntax_guide_gate_pattern_runs_under_its_config(tmp_path: Path) -> None:
    """The AND / OR gate recipe needs its own config: the doc-example test parses it
    with the packaged one, where `Gate` is no type and the gates are prose."""
    guide = (_REPO_ROOT / "docs" / "syntax_guide.md").read_text(encoding="utf-8")
    blocks = _fenced_blocks(_section(guide, "## 5. Pattern: AND / OR Gates"))
    configs = [b for info, b in blocks if info == "json"]
    examples = [b for info, b in blocks if info == "markdown"]
    assert len(configs) == 1 and len(examples) == 1, "the gate section holds one config and one example"
    config = load_config(json.loads("\n".join(configs[0])))
    body = "\n".join(examples[0]) + "\n"
    doc = tmp_path / "faults.md"
    doc.write_text(body, encoding="utf-8")
    ir = parse(str(doc), config)
    assert lint_text(body, config) == []
    assert ir.attrs["@gate:dual-cache-loss"].qualifier == "AND"
    assert ir.attrs["@gate:region-fault"].qualifier == "OR"
    assert len(ir.nodes) == 8
    assert sorted(ir.edges) == sorted([
        ("@risk:cache-outage", "@gate:dual-cache-loss", "contains"),
        ("@gate:dual-cache-loss", "@risk:primary-down", "contains"),
        ("@gate:dual-cache-loss", "@risk:replica-down", "contains"),
        ("@risk:region-loss", "@gate:region-fault", "contains"),
        ("@gate:region-fault", "@risk:power-loss", "depends_on"),
        ("@gate:region-fault", "@risk:network-partition", "depends_on"),
    ])


def test_readme_docs_index_links_every_doc() -> None:
    docs = sorted(p.name for p in (_REPO_ROOT / "docs").glob("*.md"))
    assert "specification.md" in docs
    assert _unindexed_docs(_README.read_text(encoding="utf-8"), docs) == []


def test_spec_ebnf_rules_are_defined_once_and_quoted_as_defined() -> None:
    assert _SPEC_HISTORY in _SPEC_TEXT, "the spec's decision history moved"
    assert len(_ebnf_rules(_SPEC_TEXT)) >= 10, "fewer than ten ebnf rules found in the spec"
    assert _ebnf_problems(_SPEC_TEXT) == []


# Canaries: each checker must fire on a synthetic bad input, or a silent
# checker would pass every file.


def test_canary_unknown_code_fires() -> None:
    doc = "A cycle is `E_CYCLE`; a typo is `W_NO_SUCH_CODE`."
    assert _unknown_codes(doc, _SPEC_TEXT) == ["W_NO_SUCH_CODE"]


def test_canary_hint_code_is_checked_like_other_codes() -> None:
    """An H_ hint code is checked against the spec 7.1 table, as E_ and W_ codes are."""
    assert "H_UNTYPED_ARROW" in _table_codes(_SPEC_TEXT)
    assert _unknown_codes("`H_UNTYPED_ARROW`", _SPEC_TEXT) == []
    assert _unknown_codes("`H_NO_SUCH_HINT`", _SPEC_TEXT) == ["H_NO_SUCH_HINT"]


def test_canary_code_without_table_row_fires() -> None:
    assert "W_LEGACY_SYNTAX" in _SPEC_TEXT
    assert _unknown_codes("`W_LEGACY_SYNTAX`, `E_UNRESOLVED_TARGET`", _SPEC_TEXT) == ["W_LEGACY_SYNTAX"]
    spec = (
        "| `E_ABOVE` | row before the section |\n\n"
        "### 7.1 Diagnostic Codes\n\nProse names `E_PROSE`.\n\n"
        "| Code | Status |\n| :--- | :--- |\n| `E_ROW` | emitted |\n| `E_RESERVED` | reserved |\n"
        "| x | `E_CELL` |\n\n## 8. Next\n\n| `E_BELOW` | row after the section |\n"
    )
    doc = "`E_ABOVE` `E_BELOW` `E_CELL` `E_PROSE` `E_RESERVED` `E_ROW`"
    assert _unknown_codes(doc, spec) == ["E_ABOVE", "E_BELOW", "E_CELL", "E_PROSE"]


def test_canary_missing_form_fires() -> None:
    n = 7  # built, so test_spec_slug_consistency.py does not read the canary as a citation
    spec = f"| **F1 [`node-declaration`]** | a |\n| **F{n} [`new-form`]** | b |"
    doc = f"| **F1 [`node-declaration`]** | a |\n| F{n} [renamed-form] | b |"
    assert _missing_forms(doc, spec) == [f"F{n} [new-form]"]


def test_canary_missing_path_fires() -> None:
    doc = (
        "See `prosedag/ir.py`, `tests/graph/*.md`, `tests/test_cli_contract.py::test_x`,\n"
        '`"samples/workspace/auth_service.md"` and `"samples/workspace/auth.md"`, `tests/no_*.py`.\n'
        "```\nprosedag/in_a_fence.py\n```\n"
    )
    assert _missing_paths(doc, _REPO_ROOT) == ["samples/workspace/auth.md", "tests/no_*.py"]


def test_canary_path_guard_reads_a_double_star_inside_a_name_as_a_star() -> None:
    """Regression (P6-52, glob-double-star): a ** that is not a whole path component
    reads as *, on every Python, and raises nothing; a whole-component ** stays
    recursive. A missing path is reported as written."""
    for path in ("samples/no_such**.md", "samples/a**/x.md", "samples/**/no_such.md", "tests/no_*.py"):
        assert _missing_paths(f"`{path}`", _REPO_ROOT) == [path], path
    for path in ("samples/arg**.md", "samples/arg***.md", "samples/**/argument.md", "samples/**", "tests/graph/*.md"):
        assert _missing_paths(f"`{path}`", _REPO_ROOT) == [], path


def test_canary_path_after_prefix_fires() -> None:
    for form in ("`./{}.md`", "`--config={}.md`", "`file:{}.md`", "`prosedag samples/argument.md --config={}.md check`",
                 "`--config=./{}.md`", '`--config="{}.md"`'):
        assert _missing_paths(form.format("samples/no_such"), _REPO_ROOT) == ["samples/no_such.md"], form
        assert _missing_paths(form.format("samples/argument"), _REPO_ROOT) == [], form


def test_canary_path_with_line_reference_fires() -> None:
    for tail in (":231", ":10-20", "#L10", "#L10-L20"):
        assert _missing_paths(f"`prosedag/ir.py{tail}`, `tests/meta/test_packaging.py{tail}`.", _REPO_ROOT) == [], tail
        assert _missing_paths(f"`prosedag/no_such.py{tail}`", _REPO_ROOT) == ["prosedag/no_such.py"], tail


def test_canary_path_not_at_a_word_start_passes() -> None:
    doc = "`notes/samples/no_such.md`, `https://example.com/samples/no_such.md`, `https://x.org/?f=samples/no_such.md`."
    assert _missing_paths(doc + " `../samples/no_such.md`", _REPO_ROOT) == []


def test_canary_stray_backtick_fires() -> None:
    assert _missing_paths("A stray ` then `samples/no_such.md`.", _REPO_ROOT)
    two_lines = _missing_paths("stray ` here\nthen `samples/no_such.md` there\n", _REPO_ROOT)
    assert "samples/no_such.md" in two_lines
    assert _missing_paths("``a ` b`` and `samples/argument.md`", _REPO_ROOT) == []
    assert _missing_paths("``a ` b`` and `samples/no_such.md`", _REPO_ROOT) == ["samples/no_such.md"]


def test_canary_path_guard_reads_a_span_after_an_escaped_backtick() -> None:
    """Regression (P6-50): outside a span a backtick after an odd run of backslashes is
    a literal, which opens no span and is no stray, and the rest of its run is a run
    one shorter; inside a span a backslash is literal."""
    for doc in ("x \\` ``samples/no_such.md`` \\` y", "x \\` `samples/no_such.md` \\` y", "\\``samples/no_such.md`",
                "\\```samples/no_such.md``", "\\` ``a ` b`` `samples/no_such.md`", "\\\\`samples/no_such.md`",
                "`a\\` and `samples/no_such.md`"):
        assert _missing_paths(doc, _REPO_ROOT) == ["samples/no_such.md"], doc
    for doc in ("x \\` y `samples/argument.md`", "\\` alone", "\\`samples/argument.md\\`"):
        assert _missing_paths(doc, _REPO_ROOT) == [], doc


def test_canary_unknown_call_fires() -> None:
    doc = "`engine.build(ir)`, `Graph.find_cycle()`, `len(ir.nodes)`, `_no_such_helper()`, `parse(p) -> GraphIR`."
    assert _unknown_calls(doc, _defined_names(_REPO_ROOT)) == ["_no_such_helper"]


def test_canary_call_guard_reads_a_span_after_an_escaped_backtick() -> None:
    """Regression (P7-45): the calls guard reads the spans the path guard reads, so a
    backtick escaped by a backslash outside a span opens none and hides no call."""
    for doc in ("x \\` ``no_such_call()`` \\` y", "x \\` `no_such_call()` \\` y", "\\``no_such_call()`",
                "\\```no_such_call()``", "\\` ``a ` b`` `no_such_call()`", "\\\\`no_such_call()`",
                "`a\\` and `no_such_call()`"):
        assert _unknown_calls(doc, _defined_names(_REPO_ROOT)) == ["no_such_call"], doc


def test_canary_call_is_checked_against_its_qualifier() -> None:
    bad = ["Graph.load_config", "nosuchmodule.build", "engine.load_config", "ir.find_cycle", "Graph.to_json",
           "ScopeStack.no_such", "engine.Graph.no_such", "Graph.no_such", "Graph.len", "nosuchmodule.xfail"]
    good = ["engine.build", "ir.to_json", "Graph.find_cycle", "GraphIR.to_json", "engine.Graph.find_cycle",
            "prosedag.engine.build", "markdown_parser.load_config", "build_amalgam.build",
            "ScopeStack.current_source_node", "_ScopeStack.current_source_node", "pytest.mark.xfail", "len", "xfail"]
    doc = " ".join(f"`{name}(x)`" for name in bad + good)
    assert _unknown_calls(doc, _defined_names(_REPO_ROOT)) == bad


def test_canary_cli_problem_fires() -> None:
    doc = (
        "```bash\n"
        "prosedag samples/argument.md --config samples/argument_config.json lint --strict-lint\n"
        "prosedag mydoc.md ancestors @decision:auth   # an illustrative path is not checked\n"
        "prosedag --schema check\n"
        "pip install -e .\n"
        "prosedag samples/argument.md no_such_command\n"
        "prosedag samples/argument.md check --no-such-flag\n"
        "prosedag samples/argument.md edges --strict-lint\n"
        "python standalone/prosedag_cli.py samples/no_such_sample.md check\n"
        "prosedag --schema bogus\n"
        "```\n"
        "```text\nprosedag doc.md bogus\n```\n"
    )
    problems = _doc_cli_problems(doc, _REPO_ROOT)
    assert len(problems) == 5
    assert [any(p.startswith(line) for p in problems) for line in doc.split("\n")[1:10]] == [False] * 4 + [True] * 5


def _fails(block: str) -> bool:
    return bool(_doc_cli_problems(block, _REPO_ROOT))


def test_canary_cli_guard_reads_every_shell_start() -> None:
    for start in ("$ prosedag", "./standalone/prosedag_cli.py", "standalone/prosedag_cli.py", "prosedag_cli.py",
                  "python3 standalone/prosedag_cli.py", "python ./standalone/prosedag_cli.py",
                  ".venv/bin/python standalone/prosedag_cli.py", "python -m prosedag", "python3 -m prosedag",
                  "PYTHONHASHSEED=0 prosedag", "PYTHONHASHSEED=0 python standalone/prosedag_cli.py",
                  "$ PYTHONHASHSEED=0 python -m prosedag", "A=1 B=2 prosedag"):
        assert _fails(f"```bash\n{start} samples/argument.md no_such\n```\n"), start
        assert not _fails(f"```bash\n{start} samples/argument.md check\n```\n"), start


def test_canary_cli_guard_reads_every_shell_block() -> None:
    for info in ("bash", "sh", "shell", "console", "sh title=x"):
        assert _fails(f"```{info}\n$ prosedag samples/argument.md no_such\n```\n"), info
    assert _fails("```sh\nprosedag samples/argument.md no_such\n```\n")
    assert not _fails("```console\nprosedag samples/argument.md no_such\n$ ls\nprosedag x no_such\n```\n")
    assert _fails("```console\n$ prosedag samples/argument.md \\\n  no_such\nno_such\n```\n")
    for info in ("text", "plain", ""):
        assert not _fails(f"```{info}\nprosedag samples/argument.md no_such\n```\n"), info


def test_canary_cli_guard_reads_each_command_of_a_line() -> None:
    """Regression (P6-57): each line fails for its proseDAG command's bad choice, not
    for another reason (an unbalanced quote) when its operator is not split."""
    for line in ("prosedag samples/argument.md check && prosedag samples/argument.md no_such",
                 "prosedag samples/argument.md check; prosedag samples/argument.md no_such",
                 "cd samples && prosedag argument.md no_such",
                 "cat x | prosedag samples/argument.md no_such"):
        problems = _doc_cli_problems(f"```bash\n{line}\n```\n", _REPO_ROOT)
        assert [p for p in problems if "invalid choice: 'no_such'" in p], (line, problems)


def test_canary_cli_guard_skips_other_commands() -> None:
    for line in ("ls prosedag/", "python -m pytest tests/ -q", "pip install prosedag", "cat standalone/prosedag_cli.py",
                 "python scripts/build_amalgam.py --verify", "echo prosedag samples/argument.md no_such",
                 "git add prosedag/ir.py", "# prosedag samples/argument.md no_such", "echo don't",
                 'echo "unbalanced', 'echo "a; prosedag samples/argument.md no_such'):
        assert not _fails(f"```bash\n{line}\n```\n"), line


def test_canary_cli_guard_accepts_valid_lines() -> None:
    for tail in ("--config=samples/argument_config.json check", "export --format=json",
                 "--parser=prosedag.parsers.markdown_parser check", "check --json | jq .", "check --json > out.json",
                 "check 2>/dev/null", "check 2>&1 | head", "--help", "check --help", "ancestors --help",
                 "\\\n  check", "\\\n  --config=samples/argument_config.json \\\n  check",
                 'ancestors "@claim:a|b"', "ancestors '|'", "ancestors @claim:a#b  # a comment"):
        assert not _fails(f"```bash\nprosedag samples/argument.md {tail}\n```\n"), tail
    for line in ("prosedag --help", "prosedag -h", "python -m prosedag --help", "prosedag --schema check"):
        assert not _fails(f"```bash\n{line}\n```\n"), line


def test_canary_cli_guard_rejects_invalid_lines() -> None:
    for tail in ("--config=samples/no_such.json check", "check --format=json", "check --no-such=1", "check --json=1",
                 "\\\n  no_such", "check \\\n  --no-such-flag", "no_such --help", "check extra", "ancestors",
                 "check --config=samples/argument_config.json"):
        assert _fails(f"```bash\nprosedag samples/argument.md {tail}\n```\n"), tail
    assert _fails("```bash\nprosedag samples/no_such.md check | jq .\n```\n")
    assert _fails("```bash\nprosedag ./samples/no_such.md check\n```\n")
    assert _fails("```bash\n# a comment \\\nprosedag samples/argument.md no_such\n```\n")


def test_canary_cli_guard_reports_an_unbalanced_quote() -> None:
    line = 'prosedag samples/argument.md check "unterminated'
    assert [p for p in _doc_cli_problems(f"```bash\n{line}\n```\n", _REPO_ROOT) if "unterminated" in p]
    assert not _fails("```bash\nprosedag samples/argument.md check\n```\n")


def test_canary_cli_guard_checks_the_file_of_a_qualified_argument() -> None:
    node = "samples/workspace/auth_service.md#@requirement:key-rotation"
    for line in (f"prosedag samples/workspace ancestors {node}", f"prosedag samples/workspace descendants {node}",
                 f"prosedag samples/workspace ancestors ./{node}",
                 f"python standalone/prosedag_cli.py samples/workspace ancestors {node}",
                 "prosedag samples/argument.md ancestors @claim:a#b  # a comment"):
        assert not _fails(f"```bash\n{line}\n```\n"), line
    for line in (f"prosedag samples/workspace ancestors {node} --no-such", f"prosedag samples/workspace no_such {node}",
                 "prosedag samples/workspace ancestors samples/workspace/no_such.md#@requirement:key-rotation",
                 "prosedag samples/argument.md#x check", "prosedag --config=samples/argument_config.json#x samples check"):
        assert _fails(f"```bash\n{line}\n```\n"), line


def test_canary_cli_guard_reads_on_after_a_combined_redirection() -> None:
    a = "prosedag samples/argument.md"
    for tail in ("check &> out.txt --no-such", "check &> out.txt no_such", "check &>> out.txt --no-such",
                 "check &>out.txt --no-such", "check >& out.txt --no-such", "&> out.txt no_such",
                 f"check &> out.txt && {a} no_such", f"check & {a} no_such", "check --no-such &> out.txt",
                 "check > out.txt --no-such", "check 2> err.txt --no-such", "check 2>&1 --no-such"):
        assert _fails(f"```bash\n{a} {tail}\n```\n"), tail
    for tail in ("check &> out.txt", "check &>> out.txt", "check >& out.txt", "check &>out.txt", "check --json &> out.txt",
                 f"check &> out.txt && {a} check", f"check & {a} check", "check &", "check > out.txt 2>&1",
                 "check >> out.txt", "check < /dev/null"):
        assert not _fails(f"```bash\n{a} {tail}\n```\n"), tail


def test_canary_cli_guard_reads_a_backslash_and_a_space_as_an_argument() -> None:
    a = "prosedag samples/argument.md"
    for block in (f"{a} check \\ ", f"{a} check \\\t", f"{a} check \\  ", f"{a} check \\ \n  --json",
                  f"$ {a} check \\ ", f"{a} \\ \n  check", f"{a} check \\\n  --no-such", f"{a} \\\n  no_such"):
        assert _fails(f"```bash\n{block}\n```\n"), block
    for block in (f"{a} check \\\n  --json", f"{a} \\\n  check", f"{a} check   ", f"{a} check\t", f"    {a} check"):
        assert not _fails(f"```bash\n{block}\n```\n"), block


def test_canary_cli_guard_rejects_a_shell_syntax_error() -> None:
    """Regression (P6-48, cli-guard-trailing-operator): a proseDAG line that bash
    rejects is reported, as is one that ends in an operator bash would continue on
    the next line; a line that runs no proseDAG command stays skipped."""
    a = "prosedag samples/argument.md"
    for line in (f"{a} &> #c check", f"{a} &>#c check", f"{a} > #c check", f"{a} &> 2> x check",
                 f"{a} check >", f"{a} check |", f"{a} check &&", f"{a} check ||", f"{a} check |&",
                 f"{a} check )", f"{a} check;;", f"{a} check > 2> x", f"{a} check > && {a} check",
                 f"{a} check > | cat", f"{a} check 2>", f"{a} check >>", f"{a} check <", f"{a} check >>> x",
                 f"{a} check >< x", f"{a} check > ;", f"{a} check 2>&", f"{a} check >&", f"{a} check | | cat",
                 f"{a} check && && {a} check", f"{a} check ; ; {a} check", f"{a} check & & {a} check",
                 f"{a} check & ; {a} check", f"{a} check ;& {a} check", f"{a} check ;;& {a} check",
                 f"{a} check (", f"{a} check && )", f"| {a} check", f"&& {a} check", f"|| {a} check",
                 f"; {a} check", f"& {a} check", f"( {a} check", f"({a} check))", f"() {a} check",
                 f"( ) && {a} check", f"{a} check |\n  cat"):
        assert _fails(f"```bash\n{line}\n```\n"), line
    for tail in ("> out.txt", ">out.txt", "2> err.txt", "2>&1", "> out.txt 2>&1", ">> out.txt", "< /dev/null",
                 "&> out.txt", ">& out.txt", ">&2", "2>| err.txt", "1> out.txt 2> err.txt", "<<< x", "<> x", "<&0",
                 "0< /dev/null", "> x#y", "> out.txt # a comment", ">&-", "| cat", "|& cat", f"|| {a} check",
                 f"&& {a} check", f"; {a} check", f"& {a} check", "; # c", "& # c", f"&& \\\n  {a} check",
                 "2> 1 > out.txt"):
        assert not _fails(f"```bash\n{a} check {tail}\n```\n"), tail
    for end in (";", " ;", " &"):
        assert not _fails(f"```bash\n{a} check{end}\n```\n"), end
    for line in (f"> out.txt {a} check", f"2>/dev/null {a} check", f"({a} check)", f"( {a} check )",
                 f"({a} check) && {a} check", f"({a} check; {a} check)", f"{a} check && ({a} check)",
                 f"({a} check) | cat", f"({a} check) > out.txt", f"({a} check)&", f"{a} ancestors @claim:a\\;",
                 "ls >", "echo a &&", "cat x | | wc"):
        assert not _fails(f"```bash\n{line}\n```\n"), line


def test_canary_cli_guard_reads_on_after_a_clobber_redirection() -> None:
    """Regression (P6-61): '>|' is one redirection with its target, so the words after
    it are read, not lost behind an operator |."""
    a = "prosedag samples/argument.md"
    for tail in ("check >| out.txt --no-such", "check >| out.txt no_such", "check >|out.txt --no-such", "check >|"):
        assert _fails(f"```bash\n{a} {tail}\n```\n"), tail
    for tail in ("check >| out.txt", "check >|out.txt"):
        assert not _fails(f"```bash\n{a} {tail}\n```\n"), tail
    assert not _fails("```bash\npython -m prosedag samples/argument.md >| json \\\n  export\n```\n")


def test_canary_cli_guard_reads_digits_before_a_combined_redirection_as_a_word() -> None:
    """Regression (P7-47, shell-fd-target): &> and &>> take no file-descriptor number, so
    digits right before them are a word, as bash reads them: an argument of a proseDAG
    command, or the name of another command."""
    a = "prosedag samples/argument.md"
    for tail in ("check 2&> err.txt", "check 2&>> err.txt", "check 2&>/dev/null", "check 12&>x", "check 2&>x"):
        problems = _doc_cli_problems(f"```bash\n{a} {tail}\n```\n", _REPO_ROOT)
        assert problems and "unrecognized arguments" in problems[0], (tail, problems)
    assert not _fails(f"```bash\n2&> x {a} no_such\n```\n")
    for tail in ("check 2> err.txt", "check 2>> err.txt", "check 2>| err.txt", "check 2<> x", "check 0<<< x",
                 "check 2>&1", "check >&2"):
        assert not _fails(f"```bash\n{a} {tail}\n```\n"), tail


def test_canary_cli_guard_reads_digits_after_a_duplication_as_its_target() -> None:
    """Regression (P7-48, shell-fd-target): after >& or <&, a run of digits is that
    redirection's target, blanks before it or not, also when a redirection follows it with
    no blank; after any other redirection it stays the next one's number, as bash -n says."""
    a = "prosedag samples/argument.md"
    for tail in ("2>&1>out.txt", "2>&1>/dev/null", ">&2>out.txt", "<&0<x", "2>&1>>x", "2>&1>|x", "2>&1<x",
                 "2>&1<>x", "2>&1<<<x", "2>&1&>x", "2>&1&>>x", ">& 1>x", "2>& 1>x", "<& 0<x", ">&  1>x",
                 ">&12>x", "1>&2>x", "2>&1 2>&1>x", ">&1x", ">&1-", '>&1"x"', ">&2-", "2>&1x"):
        assert not _fails(f"```bash\n{a} check {tail}\n```\n"), tail
    for tail, error in (("2>&1>out.txt --no-such", "unrecognized arguments"),
                        (">&2>out.txt --no-such", "unrecognized arguments"),
                        (">& 1>x no_such", "unrecognized arguments"), ("2>&1>", "no target after >"),
                        (">&2>", "no target after >"), ("> 1>x", "no target after"), (">> 1>x", "no target after"),
                        ("< 0<x", "no target after"), ("2> 1>x", "no target after"), (">&", "no target after"),
                        ("2>&", "no target after"), ("<&", "no target after")):
        problems = _doc_cli_problems(f"```bash\n{a} check {tail}\n```\n", _REPO_ROOT)
        assert problems and error in problems[0], (tail, problems)


def test_canary_guards_read_on_after_a_line_starting_with_a_backtick_span() -> None:
    """Regression (P6-51): a backtick fence's info string holds no backtick, so a line
    that starts with a triple-backtick span is prose, and the guards read on after it;
    a tilde fence's info may hold one."""
    doc = (
        "```a``` is a span.\n`samples/no_such.md` and `no_such_call()`\n"
        "```bash\nprosedag samples/argument.md no_such\n```\n"
    )
    assert _missing_paths(doc, _REPO_ROOT) == ["samples/no_such.md"]
    assert _unknown_calls(doc, _defined_names(_REPO_ROOT)) == ["no_such_call"]
    assert _fails(doc)
    assert _fails("``` a `` b\n```bash\nprosedag samples/argument.md no_such\n```\n")
    assert _fenced_blocks("~~~bash `x`\nprosedag\n~~~\n") == [("bash `x`", ["prosedag"])]
    assert _fails("~~~bash `x`\nprosedag samples/argument.md no_such\n~~~\n")


def test_canary_guards_read_a_fence_left_open_at_the_end() -> None:
    """Regression (P6-51): a fence left open at the document's end runs to the end: it
    is a block the CLI guard reads, and its lines are not prose."""
    assert _fenced_blocks("x\n```bash\nprosedag samples/argument.md no_such\n") == [
        ("bash", ["prosedag samples/argument.md no_such"])
    ]
    for doc in ("```bash\nprosedag samples/argument.md no_such\n", "x\n~~~bash\nprosedag samples/argument.md no_such",
                "```bash\nls\n```\n~~~sh\n$ prosedag samples/argument.md no_such\n"):
        assert _fails(doc), doc
    assert not _fails("```bash\nprosedag samples/argument.md check\n")
    assert _missing_paths("x\n```\n`samples/no_such.md`\n", _REPO_ROOT) == []


def test_canary_tree_problem_fires() -> None:
    section = (
        "## File layout\n\n```\nprosedag/\n  ir.py      the IR\n  cli/\n    query.py\n"
        "    zz_missing.py\n  parsers/\n    graph_config.json\nstandalone/\n  prosedag_cli.py\n```\n\n"
        "**Dependency directions**\n\n```\nprosedag/engine.py\n```\n"
    )
    problems = _tree_problems(section, _REPO_ROOT)
    assert "does not exist: prosedag/cli/zz_missing.py" in problems
    assert "not in the tree: prosedag/engine.py" in problems
    assert "not in the tree: prosedag/ir.py" not in problems
    assert not any("graph_config" in p or "prosedag_cli.py" in p for p in problems)


def test_canary_cli_table_fires() -> None:
    readme = (
        "## CLI reference\n\n| Command | Output |\n|---|---|\n| `check` | a |\n"
        "| `export [--format FORMAT]` | b |\n\n## Next\n\n| `lint` | c |\n"
    )
    assert _cli_table_commands(readme) == ["check", "export"]


def test_canary_field_problem_fires() -> None:
    source = "class GraphIR:\n    nodes: set[str]\n    edges: list[str]\n\n    def to_json(self) -> str: ...\n"
    listing = "class GraphIR:\n    nodes: Set[str]   # ids\n    ghost: int\n\nclass Other:\n    edges: int\n"
    assert _field_problems(listing, source, "GraphIR") == ["GraphIR lacks edges", "GraphIR has no field ghost"]


def test_canary_method_problem_fires() -> None:
    source = "class Graph:\n    def add_node(self): ...\n    def orphans(self): ...\n    def _helper(self): ...\n"
    listing = "class Graph:\n    def orphans(...)\n    def ghost(...)\n"
    assert _method_problems(listing, source) == ["Graph listing lacks add_node", "Graph has no method ghost"]


def test_canary_s11_problem_fires() -> None:
    head = "## 5. **S11 [`config-contract`]** Config\n\n"
    tail = "\n### 5.1 **S12 [`qualifier-policy`]**\n\n```json\n{}\n```\n"
    assert _s11_config_problems(head + '```json\n{"types": ["Goal"]}\n```\n' + tail) == []
    for body in ('```json\n{"identity": {}}\n```\n', '```json\n{"types": "Goal"}\n```\n',
                 "```json\n{types: []}\n```\n", "no block\n", '```json\n{}\n```\n```json\n{}\n```\n',
                 '```json\n{"containment_default": []}\n```\n', '```json\n{"workspace_rot": "."}\n```\n'):
        assert _s11_config_problems(head + body + tail), body


def test_canary_unindexed_doc_fires() -> None:
    readme = "## Docs\n\n- [A](docs/a.md)\n- [B](docs/b.md#part)\n\n## Next\n\n- [C](docs/c.md)\n"
    assert _unindexed_docs(readme, ["a.md", "b.md", "c.md"]) == ["c.md"]


def test_canary_ebnf_problem_fires() -> None:
    block = "```ebnf\nA  ::= 'x'   B    (* a comment *)\nB ::= [\\s]*\n  | 'y'\nC ::= D ::= E\n```\n"
    quotes = "Quoted: `A ::= 'x' B`, `B ::=[\\s]* | 'y'  (* other *)`.\n"
    history = "\n## Appendix: Decision history\n\n`A ::= old`\n\n```ebnf\nA ::= old\n```\n"
    assert _ebnf_problems(quotes + block + history) == []
    second = "\n```ebnf\nB ::= 'z'\n```\n"
    assert _ebnf_problems(quotes + block + second + history) == [
        "two definitions: B", "quote is not its definition: B ::= [\\s]*|'y'"
    ]
    assert _ebnf_problems(quotes.replace("'x' B", "'x' C") + block + history) == [
        "quote is not its definition: A ::= 'x'C"
    ]
    assert _ebnf_problems(quotes + block.replace("'x'   B", "'x' C") + history) == [
        "quote is not its definition: A ::= 'x'B"
    ]
    assert _ebnf_problems("`Z ::= 'x'`\n" + block + history) == ["quote is not its definition: Z ::= 'x'"]
    assert _ebnf_problems("```text\nA ::= 'x'\nA ::= 'y'\n```\n") == []


def test_canary_ebnf_quote_keeps_whitespace_inside_a_literal_or_a_class() -> None:
    """Regression (P6-66, ebnf-literal-whitespace): whitespace inside a quoted literal or a
    bracket class (a backslash escapes the next character) is kept; outside them it is aside."""
    block = "```ebnf\nW ::= [ \\t]+ | ' x' [^\\] ]\n```\n"
    assert _ebnf_problems("`W ::= [ \\t]+|' x'[^\\] ]` `W  ::=  [ \\t]+  |  ' x'  [^\\] ]  (* c *)`\n" + block) == []
    for quote in ("W ::= [\\t]+ | ' x' [^\\] ]", "W ::= [ \\t]+ | 'x' [^\\] ]", "W ::= [ \\t]+ | ' x' [^\\]]"):
        assert _ebnf_problems(f"`{quote}`\n" + block) == [
            "quote is not its definition: " + quote.replace(" | ", "|").replace("' [", "'[")
        ], quote


def test_canary_ebnf_raw_rules_keep_whitespace_inside_a_class_or_a_literal() -> None:
    """Regression (P9-20): a bracket class with a space first, as the live HeaderWs is
    written, and a quoted literal that starts with a space read as written."""
    rules = _ebnf_raw_rules("```ebnf\nS ::= [ \\t]+  (* c *)\nL ::= ' a'\nX ::= S ' a'\n```\n")
    assert rules == {"S": "[ \\t]+", "L": "' a'", "X": "S ' a'"}
    assert re.fullmatch(_ebnf_regex(rules, "S"), " ")
    assert re.fullmatch(_ebnf_regex(rules, "L"), " a")
    assert re.fullmatch(_ebnf_regex(rules, "X"), " \t a")


def test_spec_citation_block_matches_the_parser() -> None:
    """Regression (P7-4, citation-block-needs-target): S6's CitationBlock, read as a regex,
    matches a bracket exactly when the parser reads it as a citation of grammatical clauses."""
    assert _citation_block_mismatches(_SPEC_TEXT)[:5] == []
    block = re.compile(_ebnf_regex(_ebnf_raw_rules(_SPEC_TEXT), "CitationBlock"))
    for prose in (
        "[-> (refutes)]",
        "[-> ; (refutes);]",
        "[-> , (refutes)]",
        "[-> @a @b]",
        "[-> (supports),@a]",
        "[-> @a;(supports)(supports)]",
    ):
        assert not block.fullmatch(prose), prose
        assert not _citation_parsed(prose[4:-1]), prose
    for prose in (
        "[-> @claim:a (supports); , (refutes)]",
        "[-> (refutes); @a]",
        "[-> @a;; @b (refines);]",
        "[-> ,; @a]",
        "[-> @a, , @b]",
        "[-> @a , @b ( supports ) ]",
        "[-> @a; , ( supports )]",
        "[-> f[a.md#@claim:a (supports)]",
    ):
        assert block.fullmatch(prose), prose
        assert _citation_parsed(prose[4:-1]), prose


def test_citation_relation_admits_every_isspace_character() -> None:
    """Every character str.isspace() accepts, the set \\s matches (CitationWs ::= [\\s]*),
    before the relation or after it inside the clause's parentheses, still gives the
    typed edge (TargetClause) and matches both _citation_parsed (citation_clauses,
    citation_non_targets, _CLAUSE_RELATION) and S6's CitationBlock in a relation-only
    clause (OtherClause)."""
    block = re.compile(_ebnf_regex(_ebnf_raw_rules(_SPEC_TEXT), "CitationBlock"))
    spaces = [chr(i) for i in range(sys.maxunicode + 1) if chr(i).isspace()]
    assert len(spaces) == 29, [f"U+{ord(ch):04X}" for ch in spaces]
    for ch in spaces:
        for where, prose in (("before", f"[-> @a ({ch}supports)]"), ("after", f"[-> @a ( supports{ch})]")):
            got = [(rel, targets) for rel, targets, _ in citation_clauses(prose)]
            assert got == [("supports", ["@a"])], f"U+{ord(ch):04X} {where} the relation: {got}"
            assert block.fullmatch(prose), f"U+{ord(ch):04X} {where} the relation: CitationBlock"
        for where, prose in (("before", f"[-> @a; ({ch}supports)]"), ("after", f"[-> @a; ( supports{ch})]")):
            assert _citation_parsed(prose[4:-1]), f"U+{ord(ch):04X} {where} OtherClause: parser"
            assert block.fullmatch(prose), f"U+{ord(ch):04X} {where} OtherClause: CitationBlock"


_HEADER_SEPARATORS = ("", " ", "\t", "  ", " \t", "\u00a0", "\u3000", "\x0c", "\x0b", "\x1c", "\u200b")
# (header, S4 rule, the text the rule reads): inside a two-word qualifier the empty
# separator makes one word, so the site is read against Qualifier, not HeaderWs.
_HEADER_WS_SITES = (
    ("**Claim{ws}(A):** x.\n", "HeaderWs", "{ws}"),
    ("**Requirement{ws}[Core] (A):** x.\n", "HeaderWs", "{ws}"),
    ("**Requirement [Core{ws}Two] (A) [@a]:** x.\n", "Qualifier", "Core{ws}Two"),
    ("**Claim (A){ws}[@a]:** x.\n", "HeaderWs", "{ws}"),
    ("**Claim (A) [@a]{ws}[@b]:** x.\n", "HeaderWs", "{ws}"),
)


def test_spec_header_ws_matches_the_parser(tmp_path: Path) -> None:
    """Regression (P7-37): S4's HeaderWs, read as a regex, admits a separator exactly where
    the parser declares the header with its aliases, at each HeaderWs site; inside a two-word
    qualifier, S4's Qualifier is read on the qualifier text (P9-23); S4 and S5 say spaces or tabs."""
    rules = _ebnf_raw_rules(_SPEC_TEXT)
    config = {"types": ["Claim", "Requirement"], "qualifiers": {"Requirement": ["Core"]}}
    doc = tmp_path / "t.md"

    def declared(text: str) -> list[tuple[str, list[str]]]:
        doc.write_text(text, encoding="utf-8")
        ir = parse(str(doc), config)
        return sorted((nid, ir.attrs[nid].aliases) for nid in ir.nodes)

    for site, rule, text in _HEADER_WS_SITES:
        admits = re.compile(_ebnf_regex(rules, rule))
        expected = declared(site.format(ws=" "))
        assert expected and expected[0][1] == re.findall(r"@[a-z]\b", site), site
        for ws in _HEADER_SEPARATORS:
            got = declared(site.format(ws=ws)) == expected
            assert got == bool(admits.fullmatch(text.format(ws=ws))), (site, ws)
    s4 = _section(_SPEC_TEXT, "### 3.1 **S4 [`header-grammar`]** Node Declaration Header Grammar (Forms F1 [node-declaration] & F2 [qualified-declaration])")
    assert "`HeaderWs` is one or more spaces or tabs." in s4
    assert "each whitespace (spaces or tabs) and `[@Alias]`" in s4


_FRAMING_RE = re.compile(r"legacy|retired|deprecated|design[- ][ab]\b", re.IGNORECASE)
_EMPHASIS_SHAPES = ("single asterisks", "single underscores", "emphasis around Strong")


def test_linter_source_has_no_framing_words() -> None:
    """Regression (P4-41, P4-24): no message, name, comment or docstring in the linter
    calls a form legacy or retired or names a design draft; the module docstring
    lists W_EMPHASIS_HEADER."""
    import prosedag.linter

    source = Path(prosedag.linter.__file__).read_text(encoding="utf-8")
    assert [ln for ln in source.splitlines() if _FRAMING_RE.search(ln)] == []
    package = Path(prosedag.linter.__file__).parent
    label = re.compile(r"design[- ]b", re.IGNORECASE)
    assert [p for p in package.rglob("*.py") if label.search(p.read_text(encoding="utf-8"))] == []
    doc = prosedag.linter.__doc__ or ""
    entry = doc[doc.index("W_EMPHASIS_HEADER") :]
    for shape in _EMPHASIS_SHAPES:
        assert shape in entry, entry


def test_emphasis_header_notes_name_the_three_header_shapes() -> None:
    """Regression (P4-51, P4-24): the --schema lint note and the syntax guide name every
    header shape W_EMPHASIS_HEADER flags, and no comment case."""
    from prosedag.cli._manifest import COMMANDS

    lint_entry = next(c for c in COMMANDS if c["name"] == "lint")["description"]
    clause = lint_entry[lint_entry.index("W_EMPHASIS_HEADER") : lint_entry.index("E_FILE_NOT_FOUND")]
    for words in _EMPHASIS_SHAPES:
        assert words in clause, (words, clause)
    assert "comment" not in clause and not _FRAMING_RE.search(clause), clause
    guide = Path(__file__).resolve().parents[2] / "docs" / "syntax_guide.md"
    paragraph = next(p for p in guide.read_text(encoding="utf-8").split("\n\n") if "W_EMPHASIS_HEADER" in p)
    for words in (_EMPHASIS_SHAPES[0], _EMPHASIS_SHAPES[1], "emphasis around bold"):
        assert words in paragraph, (words, paragraph)
    assert "comment" not in paragraph and not _FRAMING_RE.search(paragraph), paragraph
