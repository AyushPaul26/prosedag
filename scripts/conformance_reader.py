"""Reader for the conformance examples in docs/specification.md.

Format: local_docs/conformance/format.md (sections 1 to 3). Shared by
tests/meta/test_spec_conformance.py, tests/meta/test_doc_examples.py and
scripts/build_conformance.py.

Examples live in the spec (one per rule) and in one file per rule under
docs/conformance/ (format.md section 1a). `read_all` reads both.

An example is a group of fences, one after the other with only blank lines
between them: one or more ``markdown`` input fences (``file=<path>`` on each for
a workspace), an optional ``json config`` fence, and a ``json expected`` fence.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

EXPECTED_KEYS = frozenset({"nodes", "edges", "refs", "check", "lint", "fatal"})
NODE_FIELDS = frozenset({"type", "topic", "qualifier", "aliases", "parent", "metadata", "line"})
NODE_REQUIRED = ("type", "topic", "line")
SINGLE_DOC = "example.md"
SPEC_PATH = "docs/specification.md"
FOLDER = "docs/conformance"
README = "README.md"

_OPEN = re.compile(r"^(?P<fence>`{3,}|~{3,})(?P<info>[^\n]*)$")
_NESTED_OPEN = re.compile(
    r"^(?:[ \t>]|[-*+][ \t]|\d+[.)][ \t])*(?:`{3,}|~{3,})[ \t]*json[ \t]+(?:expected|config)\b"
)
_DEFINITION = re.compile(
    r"^(?:#{1,6}[ \t]+.*|\|[ \t]*\*\*)\b(?P<label>S|EC|X|FR|F)(?P<num>\d+) \[`(?P<slug>[a-z0-9-]+)`\]"
)
_HEADING = re.compile(r"^(?P<hashes>#{1,6})[ \t]+(?P<text>.*?)\s*$")
_RULE = re.compile(r"\b(?P<label>S|EC|X|FR|F)(?P<num>\d+) \[`(?P<slug>[a-z0-9-]+)`\]")


class SpecFormatError(Exception):
    """A malformed example group; `line` is the line (1-based) in `source`
    (the repo-relative file, set once the file is known)."""

    def __init__(self, line: int, message: str, source: str | None = None) -> None:
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message
        self.source = source

    def __str__(self) -> str:
        where = f"{self.source}:{self.line}" if self.source else f"line {self.line}"
        return f"{where}: {self.message}"


@dataclass(frozen=True)
class Fence:
    start: int  # 1-based line of the opening fence
    end: int  # 1-based line of the closing fence
    info: str
    body: str
    rule: str | None  # "S9 supersession": the enclosing rule heading
    slug: str | None


@dataclass
class Example:
    id: str
    rule: str
    source: str  # repo-relative file the group is in
    line: int  # first fence of the group, in `source`
    files: dict[str, str]
    workspace: bool
    config: dict[str, Any] | None
    expected: dict[str, Any]  # normal form, defaults filled
    fence_lines: list[int] = field(default_factory=list)  # opening line of every fence


# ---------------------------------------------------------------------------
# Fences
# ---------------------------------------------------------------------------


def _scan(text: str) -> tuple[list[Fence], list[tuple[int, str]]]:
    """Every top-level fence, and every rule heading as (line, slug)."""
    headings: list[tuple[int, str]] = []
    lines = text.replace("\r\n", "\n").split("\n")
    fences: list[Fence] = []
    rule: tuple[int, str, str] | None = None  # heading level, label, slug
    i = 0
    while i < len(lines):
        line = lines[i]
        m = _OPEN.match(line)
        if m:
            fence, info = m.group("fence"), m.group("info").strip()
            if fence[0] == "`" and "`" in info:  # inline code, not a fence
                i += 1
                continue
            close = re.compile(rf"^{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$")
            j = i + 1
            while j < len(lines) and not close.match(lines[j]):
                j += 1
            if j >= len(lines):
                raise SpecFormatError(i + 1, "fence is never closed (the rest of the file would be swallowed)")
            body = "\n".join(lines[i + 1 : j])
            fences.append(
                Fence(
                    start=i + 1,
                    end=min(j, len(lines) - 1) + 1,
                    info=info,
                    body=body + "\n" if j > i + 1 else "",
                    rule=f"{rule[1]} {rule[2]}" if rule else None,
                    slug=rule[2] if rule else None,
                )
            )
            i = j + 1
            continue
        h = _HEADING.match(line)
        if h:
            level = len(h.group("hashes"))
            r = _RULE.search(h.group("text"))
            if r:
                rule = (level, f"{r.group('label')}{r.group('num')}", r.group("slug"))
                headings.append((i + 1, r.group("slug")))
            elif rule and level <= rule[0]:
                rule = None
        i += 1
    return fences, headings


def _gap_is_blank(text_lines: list[str], prev_end: int, next_start: int) -> bool:
    return all(not ln.strip() for ln in text_lines[prev_end : next_start - 1])


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _safe_path(line: int, path: str) -> str:
    p = PurePosixPath(path)
    if (
        not path
        or p.is_absolute()
        or "\\" in path
        or ".." in p.parts
        or "." in p.parts
        or not path.endswith(".md")
    ):
        raise SpecFormatError(line, f"unsafe or invalid file path {path!r}")
    return str(p)


def _input_file(fence: Fence) -> str | None:
    """The `file=` value of a `markdown` fence; None for a plain one."""
    words = fence.info.split()
    if words[0] != "markdown":
        raise AssertionError(fence.info)  # caller checked
    if len(words) == 1:
        return None
    if len(words) == 2 and words[1].startswith("file=") and len(words[1]) > 5:
        return _safe_path(fence.start, words[1][5:])
    raise SpecFormatError(fence.start, f"unknown input fence attributes: {fence.info!r}")


def _is_str_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _normalize_node(line: int, nid: str, node: Any) -> dict[str, Any]:
    if not isinstance(node, dict):
        raise SpecFormatError(line, f"node {nid!r} is not an object")
    unknown = sorted(set(node) - NODE_FIELDS)
    if unknown:
        raise SpecFormatError(line, f"node {nid!r}: unknown field(s) {unknown}")
    for req in NODE_REQUIRED:
        if req not in node:
            raise SpecFormatError(line, f"node {nid!r}: missing required field {req!r}")
    out = {
        "type": node["type"],
        "topic": node["topic"],
        "qualifier": node.get("qualifier"),
        "aliases": node.get("aliases", []),
        "parent": node.get("parent"),
        "metadata": node.get("metadata", {}),
        "line": node["line"],
    }
    ok = (
        isinstance(out["type"], str)
        and isinstance(out["topic"], str)
        and (out["qualifier"] is None or isinstance(out["qualifier"], str))
        and _is_str_list(out["aliases"])
        and (out["parent"] is None or isinstance(out["parent"], str))
        and isinstance(out["metadata"], dict)
        and all(isinstance(k, str) and isinstance(v, str) for k, v in out["metadata"].items())
        and isinstance(out["line"], int)
        and not isinstance(out["line"], bool)
    )
    if not ok:
        raise SpecFormatError(line, f"node {nid!r}: a field has the wrong type")
    return out


def site_key(site: list[Any]) -> tuple[int, str]:
    """Sort key of a ref site [line, source]; a root-level source (None) sorts first."""
    return (site[0], site[1] or "")


def edge_key(edge: list[Any]) -> tuple[str, str, str]:
    """Sort key of an edge [source, target, relation]; an orphan edge's source (None) sorts first."""
    return (edge[0] or "", edge[1], edge[2])


def _is_edge(e: Any) -> bool:
    """[source, target, relation]; the source is None for an orphan edge (EC1)."""
    return (
        isinstance(e, list)
        and len(e) == 3
        and (e[0] is None or isinstance(e[0], str))
        and isinstance(e[1], str)
        and isinstance(e[2], str)
    )


def normalize_expected(line: int, raw: Any) -> dict[str, Any]:
    """Validate an expected block and return its normal form (defaults filled,
    edges, check, lint and ref sites sorted). Raises SpecFormatError."""
    if not isinstance(raw, dict):
        raise SpecFormatError(line, "expected block is not a JSON object")
    unknown = sorted(set(raw) - EXPECTED_KEYS)
    if unknown:
        raise SpecFormatError(line, f"unknown top-level key(s) {unknown}")
    if "fatal" in raw:
        if set(raw) != {"fatal"}:
            raise SpecFormatError(line, "'fatal' cannot be combined with other keys")
        if not isinstance(raw["fatal"], str) or not raw["fatal"]:
            raise SpecFormatError(line, "'fatal' must be a code string")
        return {"fatal": raw["fatal"]}
    if "nodes" not in raw:
        raise SpecFormatError(line, "missing required key 'nodes'")
    nodes_raw = raw["nodes"]
    if not isinstance(nodes_raw, dict):
        raise SpecFormatError(line, "'nodes' must be an object")
    nodes = {nid: _normalize_node(line, nid, n) for nid, n in nodes_raw.items()}

    edges_raw = raw.get("edges", [])
    if not (
        isinstance(edges_raw, list)
        and all(_is_edge(e) for e in edges_raw)
    ):
        raise SpecFormatError(line, "'edges' must be a list of [source, target, relation]")
    refs_raw = raw.get("refs", {})
    if not isinstance(refs_raw, dict):
        raise SpecFormatError(line, "'refs' must be an object")
    refs: dict[str, list[list[Any]]] = {}
    for target, sites in refs_raw.items():
        good = isinstance(sites, list) and all(
            isinstance(s, list)
            and len(s) == 2
            and isinstance(s[0], int)
            and not isinstance(s[0], bool)
            and (s[1] is None or isinstance(s[1], str))  # None: a root-level citation (EC1)
            for s in sites
        )
        if not good:
            raise SpecFormatError(line, f"'refs' {target!r}: expected a list of [line, source]")
        refs[target] = sorted(sites, key=site_key)
    out: dict[str, Any] = {
        "nodes": nodes,
        "edges": sorted(edges_raw, key=edge_key),
        "refs": refs,
    }
    for key in ("check", "lint"):
        v = raw.get(key, [])
        if not _is_str_list(v):
            raise SpecFormatError(line, f"{key!r} must be a list of code strings")
        out[key] = sorted(v)
    return out


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------


def _first_word(info: str) -> str:
    return info.split()[0] if info.split() else ""


def _build_group(
    inputs: list[Fence], config: Fence | None, expected: Fence, source: str, need_rule: bool
) -> Example:
    first = inputs[0]
    plain = [_input_file(f) is None for f in inputs]
    if any(plain) and not all(plain):
        raise SpecFormatError(first.start, "input fences mix file= and plain fences")
    if all(plain):
        if len(inputs) > 1:
            raise SpecFormatError(first.start, "several input fences need file= on each")
        files = {SINGLE_DOC: inputs[0].body}
        workspace = False
    else:
        files = {}
        for f in inputs:
            path = _input_file(f)
            assert path is not None
            if path in files:
                raise SpecFormatError(f.start, f"duplicate file {path!r}")
            files[path] = f.body
        workspace = True
    cfg: dict[str, Any] | None = None
    if config is not None:
        try:
            cfg = json.loads(config.body)
        except json.JSONDecodeError as e:
            raise SpecFormatError(config.start, f"invalid JSON in config fence: {e}") from e
        if not isinstance(cfg, dict):
            raise SpecFormatError(config.start, "config fence is not a JSON object")
    try:
        raw = json.loads(expected.body)
    except json.JSONDecodeError as e:
        raise SpecFormatError(expected.start, f"invalid JSON in expected fence: {e}") from e
    norm = normalize_expected(expected.start, raw)
    if need_rule and (first.rule is None or first.slug is None):
        raise SpecFormatError(first.start, "example is not under a rule heading (S, EC, X, F, FR)")
    return Example(
        id="",  # numbered by `_number`
        rule=first.rule or "",
        source=source,
        line=first.start,
        files=files,
        workspace=workspace,
        config=cfg,
        expected=norm,
        fence_lines=[f.start for f in [*inputs, *([config] if config else []), expected]],
    )


def _groups(text: str, source: str, need_rule: bool = True) -> tuple[list[Example], list[tuple[int, str]]]:
    """Every example group in `text` (IDs not yet set) and its rule headings.
    Raises SpecFormatError, with `source` set, on a malformed group."""
    try:
        return _groups_unsourced(text, source, need_rule)
    except SpecFormatError as e:
        if e.source is None:
            e.source = source
        raise


def _groups_unsourced(text: str, source: str, need_rule: bool) -> tuple[list[Example], list[tuple[int, str]]]:
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    examples: list[Example] = []
    inputs: list[Fence] = []
    config: Fence | None = None
    prev: Fence | None = None

    def flush_unterminated() -> None:
        if config is not None:
            raise SpecFormatError(config.start, "config fence with no expected fence after it")

    all_fences, headings = _scan(text)
    covered = {n for f in all_fences for n in range(f.start, f.end + 1)}
    for n, line in enumerate(lines, 1):
        if n not in covered and _NESTED_OPEN.match(line):
            raise SpecFormatError(
                n, "expected or config fence outside a column-0 example group "
                "(indented, in a list or in a blockquote): it would never run"
            )

    for f in all_fences:
        if prev is not None and not _gap_is_blank(lines, prev.end, f.start):
            flush_unterminated()
            inputs, config = [], None
        prev = f
        word, info = _first_word(f.info), f.info.split()
        if word == "markdown":
            if config is not None:
                raise SpecFormatError(f.start, "input fence after the config fence")
            inputs.append(f)
        elif word == "json" and info[1:] == ["config"]:
            if not inputs:
                raise SpecFormatError(f.start, "config fence with no input fence before it")
            if config is not None:
                raise SpecFormatError(f.start, "two config fences in one example")
            config = f
        elif word == "json" and info[1:] == ["expected"]:
            if not inputs:
                raise SpecFormatError(f.start, "expected fence with no input fence before it")
            examples.append(_build_group(inputs, config, f, source, need_rule))
            inputs, config = [], None
        else:
            flush_unterminated()
            inputs, config = [], None
    flush_unterminated()
    return examples, headings


def _number(examples: list[Example], ordinals: dict[str, int]) -> None:
    """Set each ID to `<slug>-<n>`, n counting per slug across calls (`ordinals`)."""
    for ex in examples:
        slug = ex.rule.split(" ", 1)[1]
        ordinals[slug] = ordinals.get(slug, 0) + 1
        ex.id = f"{slug}-{ordinals[slug]}"


def rule_slugs(spec_text: str) -> list[str]:
    """The rule slugs of the spec (`<label><num> [`slug`]`), in order of first appearance."""
    seen: dict[str, None] = {}
    for m in _RULE.finditer(spec_text.replace("\r\n", "\n")):
        seen.setdefault(m.group("slug"))
    return list(seen)


def rule_definitions(spec_text: str) -> list[str]:
    """The rule slugs in the order the spec defines them: each slug's first rule
    heading (`#... <label><num> [`slug`]`) or table row (`| **F1 [`slug`]** |`)."""
    seen: dict[str, None] = {}
    for line in spec_text.replace("\r\n", "\n").split("\n"):
        m = _DEFINITION.match(line)
        if m:
            seen.setdefault(m.group("slug"))
    return list(seen)


def slugs_without_spec_example(spec_text: str) -> list[str]:
    """The rule slugs (`rule_definitions` order) with no example group in the
    spec itself. Examples under `docs/conformance/` do not count: the spec keeps
    the plain case of every rule (`conformance-example-files`)."""
    have = {ex.rule.split(" ", 1)[1] for ex in read_examples(spec_text)}
    return [slug for slug in rule_definitions(spec_text) if slug not in have]


_CODE_ROW = re.compile(r"^\|[ \t]*`(?P<code>[EWH]_[A-Z0-9_]+)`[ \t]*\|(?P<status>[^|]*)\|")
_CODE_SECTION = re.compile(r"^#{1,6}[ \t]+7\.1\b")


def diagnostic_codes(spec_text: str) -> dict[str, str]:
    """The diagnostic code table of spec section 7.1 (`| `CODE` | status | ... |`):
    code to status (`emitted`, `reserved (FR4)`), in table order. The table is
    the rows between the 7.1 heading and the next heading."""
    codes: dict[str, str] = {}
    in_section = False
    for line in spec_text.replace("\r\n", "\n").split("\n"):
        if _CODE_SECTION.match(line):
            in_section = True
        elif in_section and line.startswith("#"):
            break
        elif in_section:
            m = _CODE_ROW.match(line)
            if m:
                codes[m.group("code")] = m.group("status").strip()
    return codes


def codes_named(examples: list[Example]) -> set[str]:
    """Every code an example names in `check`, `lint` or `fatal`."""
    named: set[str] = set()
    for ex in examples:
        for key in ("check", "lint"):
            named.update(ex.expected.get(key, []))
        if "fatal" in ex.expected:
            named.add(ex.expected["fatal"])
    return named


def read_examples(text: str, source: str = SPEC_PATH) -> list[Example]:
    """Every example group in one text, numbered within it. Raises SpecFormatError."""
    examples, _ = _groups(text, source)
    _number(examples, {})
    return examples


def read_folder_file(name: str, text: str, slugs: set[str]) -> list[Example]:
    """The groups of one `docs/conformance/<name>` file (IDs not set).
    Raises SpecFormatError when the file is malformed (format.md section 1a)."""
    source = f"{FOLDER}/{name}"
    examples, headings = _groups(text, source, need_rule=name != README)
    if name == README:
        if examples:
            raise SpecFormatError(examples[0].line, f"{README} holds no example group", source)
        return []
    stem = name[:-3] if name.endswith(".md") else name
    if not headings:
        raise SpecFormatError(1, "file has no rule heading (each file opens with one)", source)
    for line, slug in headings:
        if slug not in slugs:
            raise SpecFormatError(line, f"heading slug {slug!r} is no rule slug of the spec", source)
    for ex in examples:
        slug = ex.rule.split(" ", 1)[1]
        if slug != stem:
            raise SpecFormatError(
                ex.line, f"group under the heading of rule {slug!r}, not of {stem!r}", source
            )
    return examples


def read_all(spec_text: str, folder_files: dict[str, str]) -> list[Example]:
    """Every example: the spec's, then each folder file's (sorted by name).
    Per slug the spec's examples come first, numbered from 1. `folder_files`
    maps a file name (`supersession.md`, `README.md`) to its text."""
    spec_examples, _ = _groups(spec_text, SPEC_PATH)
    slugs = set(rule_slugs(spec_text))
    examples = list(spec_examples)
    for name in sorted(folder_files):
        examples += read_folder_file(name, folder_files[name], slugs)
    _number(examples, {})
    return examples


def read_folder(folder: Path) -> dict[str, str]:
    """The `*.md` files of a folder, name to text; empty when it does not exist."""
    if not folder.is_dir():
        return {}
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.md"))}


def folder_example_counts(spec_text: str, folder_files: dict[str, str]) -> dict[str, int]:
    """Slug to the number of example groups in `<slug>.md`, for each folder file."""
    slugs = set(rule_slugs(spec_text))
    return {
        name[:-3]: len(read_folder_file(name, text, slugs))
        for name, text in folder_files.items()
        if name != README
    }


# A README entry: the link to `<slug>.md`, then its count note when it has one.
_README_ENTRY = re.compile(r"\(([a-z0-9-]+)\.md\)(?: +\((\d+) more (examples?)\))?")


def readme_count_errors(readme: str, counts: dict[str, int]) -> list[str]:
    """One message per README entry whose count note is missing, wrong, or of the
    wrong number: `(1 more example)`, but `(N more examples)` for any other N.
    `counts` is folder_example_counts()."""
    errors: list[str] = []
    for m in _README_ENTRY.finditer(readme):
        slug, declared, noun = m.groups()
        if slug not in counts:
            errors.append(f"{README}: {slug}.md is listed, but there is no such file")
            continue
        n = counts[slug]
        expected = f"({n} more example{'' if n == 1 else 's'})"
        if declared is None:
            errors.append(f"{README}: {slug}.md has no count; add {expected} after the link")
        elif f"({declared} more {noun})" != expected:
            errors.append(
                f"{README}: {slug}.md says ({declared} more {noun}), "
                f"the file has {n}; write {expected}"
            )
    return errors


def read_repo(root: Path) -> list[Example]:
    """Every example of the repository at `root`."""
    spec = (root / SPEC_PATH).read_text(encoding="utf-8")
    return read_all(spec, read_folder(root / FOLDER))


def group_fence_lines(text: str) -> set[int]:
    """Opening lines of the fences that belong to a conformance group."""
    return {ln for ex in read_examples(text) for ln in ex.fence_lines}
