"""Advisory Linter Pass (prosedag lint) — ProseDAG CommonMark Specification.

Implements advisory validation rules:
- S4 [header-grammar]: W_SUSPECTED_TYPO (Levenshtein distance <= 2 on Strong headers)
- S4 [header-grammar]: W_MISSING_COLON (Declaration header missing terminal colon)
- S4 [header-grammar]: W_MALFORMED_HEADER (configured type and colon, but the topic is
  unbalanced, blank or several parenthesised groups, or an alias tag breaks the
  Alias grammar, so no node is declared)
- S6 [citation-grammar]: W_UNSPACED_ARROW (Citation arrow missing whitespace before target)
- S6 [citation-grammar]: W_MALFORMED_CITATION (reports a list item of a citation that is not a target,
  an unclosed citation and a malformed F8 [ref-citation] reference citation)
- S6 [citation-grammar]: H_UNTYPED_ARROW, a hint (an arrow citation with a target in a clause with
  no relation; the message gives the F8 [ref-citation] replacement)
- S7 [edge-block-grammar]: W_UNQUOTED_PATH_WITH_SPACES (F6 [cross-boundary-edge] path containing spaces)
- S7 [edge-block-grammar]: W_MALFORMED_EDGE (a line that gives no F6 edge, a citation on
  it still gives its edge: in a blockquote paragraph, a malformed or lazy `[edge:` line and every other line beside a valid one;
  any `[edge:` line elsewhere)
- S12 [qualifier-policy]: W_UNKNOWN_QUALIFIER (Qualifier unconfigured for node type)
- S11 [config-contract]: W_UNKNOWN_RELATION (typed-citation or F6 [cross-boundary-edge] relation
  that is neither in config 'relations' nor a containment relation)
- S18 [metadata-grammar]: W_MALFORMED_METADATA (an `[meta:` line that gives no metadata: in
  a blockquote paragraph a malformed, lazy or node-less one and, beside a valid F7 line and
  no valid F6 line, every other line that is not an `[edge:` line; any `[meta:` line
  elsewhere), W_DUPLICATE_METADATA_KEY (a valid F7 line whose node already has its key)
- S19 [metadata-policy]: W_UNKNOWN_METADATA_KEY (a key outside the node's schema),
  W_INVALID_METADATA_VALUE (a value its spec rejects)
- S5 [compiler-linter-split]: W_EMPHASIS_HEADER (a declaration header in emphasis
  instead of Strong: single asterisks, single underscores or emphasis around Strong)
- S20 [indentation-guards], from the token stream and the source lines, with no
  graph change: W_CONTINUATION_HEADER (a declaration-shaped or heading-shaped line
  that continues a paragraph or a setext heading's text, so it declares no node or
  opens no heading), W_MISALIGNED_INDENT (a line that starts a block indented
  between the marker and the content of a list item that holds the last non-blank
  line before it, or past the marker of an empty item, so the block is not in that
  item), W_INDENTED_CODE_HEADER (a line of an indented code block that is
  declaration-, heading-, citation-, edge- or metadata-shaped; the one read of code
  for its content, FR6 [code-fence-isolation] rule 1; fenced code is never read)
"""

from __future__ import annotations

import datetime
import errno
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline, emphasis
from markdown_it.token import Token

from prosedag.ir import _one_line
from prosedag.parsers.markdown_parser import (
    _NODE_HEADER_PREFIX_RE,
    CROSS_EDGE_LINE_RE,
    CROSS_EDGE_RE,
    META_LINE_RE,
    MetaSetting,
    _config_in_use,
    _frontmatter_blanked,
    _prose_part,
    _read_document,
    alias_is_well_formed,
    citation_clauses,
    citation_non_targets,
    cross_edge_matches,
    edge_block_inlines,
    edge_meta_inert_lines,
    extract_node_declaration,
    header_shape,
    inline_prose_lines,
    inline_tokens,
    lazy_lines,
    malformed_references,
    meta_line_matches,
    metadata_lines,
    quote_markers,
    source_lines,
    span_close_index,
    topic_is_well_formed,
    unclosed_citations,
    untyped_arrow_citations,
)


@dataclass
class LintWarning:
    code: str
    message: str
    line: int
    file: str = ""


# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

# Arrow immediately followed by non-space (missing whitespace)
_UNSPACED_ARROW_RE = re.compile(r"\[(?:->|→)[^\s\]]")

# A character the suggested Strong header writes with a backslash, so that it reads
# back as the same text: '*', '`' and '<', an '_' not between two letters or digits,
# a '\' before ASCII punctuation, and an '&' that starts an entity.
_MARKUP_CHAR_RE = re.compile(
    r"[*`<]|(?<![^\W_])_|_(?![^\W_])|\\(?=[!-/:-@\[-`{-~])|&(?=#?[0-9A-Za-z]+;)"
)
# The same in a header's topic, and '[' and ']', which are text there.
_TOPIC_MARKUP_CHAR_RE = re.compile(_MARKUP_CHAR_RE.pattern + r"|[\[\]]")

# A line break in a header's source, with the spaces around it and a hard break's
# backslash: a quote writes it as one space. An escaped backslash or backtick is
# passed over whole, so a code span after it still opens; a code span is matched
# first, so a backslash in it is literal and stays.
_BREAK_RE = re.compile(r"\\\\(?!\n)|\\`|(?<!`)(`+)(?s:.*?)(?<!`)\1(?!`)|[ \t]*\\?\n[ \t]*")
_SPAN_BREAK_RE = re.compile(r"[ \t]*\n[ \t]*")

# A colon in a header's source: plain, backslash-escaped or a character reference.
_WRITTEN_COLON_RE = re.compile(r"\\?:|&(?:colon|#0*58|#[xX]0*3[aA]);")

# What stat() fails with for a path that names no file.
_MISSING_ERRNOS = frozenset(
    {errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP, errno.ENAMETOOLONG}
)

# The Alias grammar (S4 [header-grammar]) as a message states it.
_ALIAS_RULE = "'@' followed by letters, digits, '_', '.', ':' or '-'"

# The patterns of the metadata `kind`s that are not any string (S19 [metadata-policy] item 3),
# matched on the whole value, ASCII only.
_KIND_RES = {
    "integer": re.compile(r"-?(0|[1-9][0-9]*)"),
    "number": re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?"),
    "boolean": re.compile(r"true|false"),
    "date": re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})"),
}

# A header topic's ')' and then, past spaces or tabs, a '[': where the topic ends
# when the brackets after it are no run of alias tags.
_TOPIC_THEN_BRACKET_RE = re.compile(r"\)[ \t]*\[")


def _tagged_emphasis(state: StateInline, silent: bool) -> bool:
    """markdown-it's emphasis rule, with each delimiter token's offset in the inline's
    content in meta["pos"], so a header is quoted from its source.

    The rule pushes one token per marker of a run before it moves past the run, so the
    k-th is at the run's start plus k. Pending text is pushed first, so it is not
    counted among them. One pass, so tagging is linear in the inline's size.
    """
    if silent or state.src[state.pos] not in "*_":
        return emphasis.tokenize(state, silent)
    if state.pending:
        state.pushPending()
    first, start = len(state.tokens), state.pos
    found = emphasis.tokenize(state, silent)
    for k in range(first, len(state.tokens)):
        state.tokens[k].meta["pos"] = start + k - first
    return found


def _lint_md() -> MarkdownIt:
    # inline_definitions: a link reference definition is a 'definition' token with
    # its lines, so the indentation guards see the block it starts (S20
    # [indentation-guards] item 2). No other check reads that token type.
    md = MarkdownIt("commonmark", {"inline_definitions": True})
    md.inline.ruler.at("emphasis", _tagged_emphasis)
    return md


# The CommonMark parser the linter reads a document with: its emphasis delimiters
# carry their source offsets (_tagged_emphasis).
_LINT_MD = _lint_md()


# ---------------------------------------------------------------------------
# Levenshtein distance
# ---------------------------------------------------------------------------


def _levenshtein(s1: str, s2: str) -> int:
    if len(s1) > len(s2):
        s1, s2 = s2, s1
    distances = list(range(len(s1) + 1))
    for i2, c2 in enumerate(s2):
        distances_ = [i2 + 1]
        for i1, c1 in enumerate(s1):
            if c1 == c2:
                distances_.append(distances[i1])
            else:
                distances_.append(
                    1 + min(distances[i1], distances[i1 + 1], distances_[-1])
                )
        distances = distances_
    return distances[-1]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _doc_path_exists(path: Path) -> bool:
    """Whether path.stat() finds path. What Path.exists() reads as missing on Python
    3.12, and a name too long, is False, so lint reports E_FILE_NOT_FOUND. Every
    other OSError (permission denied) propagates: the file may exist, so it is not
    reported as missing. stat(), since exists() returns False
    for any OSError from Python 3.14."""
    try:
        path.stat()
    except OSError as e:
        if e.errno in _MISSING_ERRNOS:
            return False
        raise
    except ValueError:  # an embedded NUL, or a name the filesystem encoding rejects
        return False
    return True


def lint(doc_path: str, config: str | dict | None = None) -> list[LintWarning]:
    """Return LintWarnings for near-misses in doc_path.

    *config* is read by load_config, as parse() reads it: a dict is validated and
    merged with the defaults exactly like a config file with the same content; a
    config load_config returned is used as it is while unchanged. The config
    is loaded before the path is looked at, as parse() does.

    A missing doc_path gives one E_FILE_NOT_FOUND warning. Any other path that
    cannot be read raises: an OSError (PermissionError for a mode 000 file or a
    file under a mode 000 parent, IsADirectoryError for a directory), or
    UnicodeDecodeError for a file that is not UTF-8.
    """
    cfg = _config_in_use(config)  # A dict is validated and merged too
    path = Path(doc_path)
    if not _doc_path_exists(path):
        return [
            LintWarning(
                code="E_FILE_NOT_FOUND",
                message=_one_line(f"File not found: {path}"),
                line=1,
                file=str(path),
            )
        ]
    return lint_text(_read_document(path), cfg, file_path=str(path))


def _edge_line_warnings(
    tok: Token, lazy: set[int], inert: set[int], src_lines: list[str], file_path: str
) -> list[LintWarning]:
    """F6 [cross-boundary-edge] checks for one blockquote paragraph (S7 [edge-block-grammar]).

    A `[edge:` line the parser does not turn into an edge is flagged, also a
    lazy line, which has fewer '>' than its blockquote depth. So is a prose
    line beside a valid edge line: each line counts on its own, so the
    prose line gives no F6 edge (a citation on it still gives its edge) and the
    author should know. Each
    warning names the line it is about, not the paragraph's first line. A line in
    inert (edge_meta_inert_lines) is an inert line (S7 [edge-block-grammar]) and is
    not checked.
    """
    warnings: list[LintWarning] = []
    first = tok.map[0] + 1 if tok.map else 1
    lines = [bline.strip() for bline in tok.content.split("\n")]
    has_edge = bool(cross_edge_matches(tok.content, lazy, inert))
    markers = quote_markers(tok, src_lines)
    for n, s in enumerate(lines):
        line_no = first + n
        if n in inert:
            continue
        if not s.startswith("[edge:"):
            # A line that starts with `[meta:` is F7's, valid or not (S18 [metadata-grammar]).
            if has_edge and s and not s.startswith("[meta:"):
                warnings.append(_malformed_edge_warning(s, line_no, file_path))
            continue
        own = _edge_line_own_warnings(s, line_no, file_path)
        if n not in lazy:
            warnings.extend(own)
            continue
        # A line with some '>' has fewer than its depth.
        has = "fewer '>' than its blockquote depth" if markers[n] else "no '>' of its own"
        lazy_note = (
            f"'{s}' has {has} (a lazy continuation line), so it gives no "
            "F6 [cross-boundary-edge] edge."
        )
        if CROSS_EDGE_RE.match(s):
            # With some '>' already, the add-the-'>' hint repeats the form the author wrote.
            hint = (
                "Write it with as many '>' as the blockquote's depth."
                if markers[n]
                else "Add the '>': '> [edge: <rel>] -> @target'."
            )
            own = []
        else:
            # The '>' alone would not make it an edge, so the hint is what the line
            # gets with all its '>'. With some '>' already, the '>' it needs is not one '>'.
            malformed = [w for w in own if w.code == "W_MALFORMED_EDGE"]
            own = [w for w in own if w.code != "W_MALFORMED_EDGE"]
            needs = (
                "Writing it with as many '>' as the blockquote's depth"
                if markers[n]
                else "Adding the '>'"
            )
            hint = f"{needs} does not make it one" + (
                f": {malformed[0].message}" if malformed else ": fix the line too."
            )
        warnings.append(
            LintWarning(
                code="W_MALFORMED_EDGE",
                message=f"{lazy_note} {hint}",
                line=line_no,
                file=file_path,
            )
        )
        warnings.extend(own)
    return warnings


def _edge_line_own_warnings(s: str, line_no: int, file_path: str) -> list[LintWarning]:
    """The warnings for an `[edge:` line with all its '>' (S7 [edge-block-grammar])."""
    m = CROSS_EDGE_LINE_RE.match(s)
    if m and "#" in m.group(2):
        path_part, _ = m.group(2).split("#", 1)
        if " " in path_part:
            return [
                LintWarning(
                    code="W_UNQUOTED_PATH_WITH_SPACES",
                    message=(
                        f"F6 [cross-boundary-edge] edge file path '{path_part}' contains "
                        "spaces. Use hyphens or underscores instead."
                    ),
                    line=line_no,
                    file=file_path,
                )
            ]
    # A line the parser does not turn into an edge is ignored.
    if not CROSS_EDGE_RE.match(s):
        return [_malformed_edge_warning(s, line_no, file_path)]
    return []


def _unquoted_edge_warnings(tok: Token, inert: set[int], file_path: str) -> list[LintWarning]:
    """W_MALFORMED_EDGE for each `[edge:` line outside a blockquote paragraph.

    F6 [cross-boundary-edge] exists only in a paragraph directly inside a blockquote,
    so the parser gives a line elsewhere no edge: outside a blockquote, or in a heading
    or list item inside one (S7 [edge-block-grammar]). A line in inert
    (edge_meta_inert_lines) is literal text, not an edge line.
    """
    first = tok.map[0] + 1 if tok.map else 1
    return [
        LintWarning(
            code="W_MALFORMED_EDGE",
            message=(
                f"'{s}' is not in a blockquote paragraph, so it gives no F6 "
                "[cross-boundary-edge] edge. Write it as "
                "'> [edge: <rel>] -> @target'."
            ),
            line=first + n,
            file=file_path,
        )
        for n, s in enumerate(bline.strip() for bline in tok.content.split("\n"))
        if s.startswith("[edge:") and n not in inert
    ]


def _malformed_edge_warning(s: str, line_no: int, file_path: str) -> LintWarning:
    return LintWarning(
        code="W_MALFORMED_EDGE",
        message=(
            f"'{s}' is not a valid F6 [cross-boundary-edge] edge line, so it gives no "
            "F6 edge. "
            "Use '> [edge: <rel>] -> @target' (or '→'), one edge per line."
        ),
        line=line_no,
        file=file_path,
    )


def _known_relations(config: dict[str, Any]) -> set[str] | None:
    """Config 'relations' plus each containment relation; None when no vocabulary is set."""
    if "relations" not in config:
        return None
    return set(config["relations"]) | {
        rule["relation"] for rule in config.get("containment_defaults", [])
    }


def _relation_warnings(
    prose: str,
    prose_lines: list[int],
    edge_lines: list[tuple[int, re.Match[str]]],
    known: set[str] | None,
    first: int,
    file_path: str,
) -> list[LintWarning]:
    """W_UNKNOWN_RELATION for each typed citation and F6 [cross-boundary-edge] edge.

    The relations are read as the parser reads them: typed-citation clauses that
    name a valid target, and the edge lines of a blockquote (edge_lines, from
    cross_edge_matches). Each warning is at the line of its citation or edge line.
    """
    if known is None:
        return []
    rels = [
        (rel, prose_lines[start])
        for rel, targets, start in citation_clauses(prose)
        if rel and targets
    ]
    rels += [(m.group(1), n) for n, m in edge_lines]
    return [
        LintWarning(
            code="W_UNKNOWN_RELATION",
            message=(
                f"Relation '{rel}' is not in the config 'relations' and is not a "
                "containment relation."
            ),
            line=first + offset,
            file=file_path,
        )
        for rel, offset in rels
        if rel not in known
    ]


def _source_text(c: Token) -> str:
    """What the source writes for one inline token, for a message to quote.

    An escape or an entity is its reference as written; an inert part is its source
    text (a code span, an image, an HTML tag), never NUL. An image is quoted as the
    source writes it, kept by the prose tokeniser.
    """
    if c.type == "text":
        return c.content
    if c.type == "text_special":
        return c.markup or c.content
    if c.type in ("link_open", "link_close"):
        return "[" if c.type == "link_open" else "]"
    if c.type in ("em_open", "em_close", "strong_open", "strong_close"):
        return c.markup
    if c.type in ("softbreak", "hardbreak"):
        return "\n"
    if c.type == "code_inline":
        return c.markup + c.content + c.markup
    if c.type == "image":
        return str(c.meta.get("source", f"![{c.content}]"))
    return c.content  # html_inline


def _inline_prose_sources(tok: Token, env: dict) -> list[str]:
    """The source text of each character of inline_prose_lines' stream.

    A part whose source text is as long as the part gives each character its own
    text; otherwise the text sits on the part's first character and the rest are ''
    (an entity, an inert part). An autolink is its '<href>' on its opening character.
    """
    pieces: list[str] = []
    in_autolink = False
    for c in inline_tokens(tok, env):
        if c.type in ("link_open", "link_close") and c.markup == "autolink":
            in_autolink = c.type == "link_open"
            text = f"<{c.attrGet('href')}>" if in_autolink else ""
            part = "\x00"
        elif in_autolink:
            continue
        else:
            part = _prose_part(c)
            text = _source_text(c)
        if len(text) == len(part):
            pieces.extend(text)
        elif part:
            pieces.extend([text, *("" for _ in part[1:])])
    return pieces


def _malformed_citation_warnings(
    prose: str, prose_lines: list[int], sources: list[str], first: int, file_path: str
) -> list[LintWarning]:
    """W_MALFORMED_CITATION for each list item of a citation that is not a target.

    The parser drops the item; a bracket with no valid target is prose and gets no
    warning. Each warning is at its citation's line. The
    item is quoted from its source (sources): an entity as written, no NUL.
    So is each opener (an arrow, or '[ref:') that no ']' closes when a target follows
    it, from the opener to the target's end; it is not W_UNSPACED_ARROW.
    """
    warnings: list[LintWarning] = []
    cursor = 0
    for item, start in citation_non_targets(prose):
        # The items come in the order of the prose, so each is searched from the last.
        at = prose.find(item, max(cursor, start))
        cursor = at + len(item)
        quoted = "".join(sources[at:cursor])
        warnings.append(
            LintWarning(
                code="W_MALFORMED_CITATION",
                message=(
                    f"'{quoted}' in a citation is not a target and is ignored. A target "
                    "is '@ID' or 'path#@ID', and a relation follows the targets as '(rel)'."
                ),
                line=first + prose_lines[start],
                file=file_path,
            )
        )
    for start, end in malformed_references(prose):
        quoted = _SPAN_BREAK_RE.sub(" ", "".join(sources[start:end]))
        warnings.append(
            LintWarning(
                code="W_MALFORMED_CITATION",
                message=(
                    f"'{quoted}' is a reference citation with a relation or a ';', "
                    "which it cannot have, so it gives no ref and no edge. A reference "
                    "citation is a list of targets, '[ref: @a, @b]'; an edge is a typed "
                    "citation, '[-> @a (rel)]'."
                ),
                line=first + prose_lines[start],
                file=file_path,
            )
        )
    for start, end in unclosed_citations(prose):
        quoted = "".join(sources[start:end])
        # What an unclosed opener loses: a '[ref:' its ref, an arrow its edge.
        kind, lost = (
            ("reference citation", "ref") if prose.startswith("[ref:", start) else ("citation", "edge")
        )
        warnings.append(
            LintWarning(
                code="W_MALFORMED_CITATION",
                message=(
                    f"'{quoted}' starts a {kind} that no ']' closes before the next "
                    f"opener or the end of its block, so it gives no {lost}. "
                    "Close it with ']'."
                ),
                line=first + prose_lines[start],
                file=file_path,
            )
        )
    warnings.sort(key=lambda w: w.line)
    return warnings


def _untyped_arrow_hints(
    prose: str, prose_lines: list[int], sources: list[str], first: int, file_path: str
) -> list[LintWarning]:
    """H_UNTYPED_ARROW for each arrow citation with a target in a clause with no relation.

    S6 [citation-grammar], *Hint*: at the arrow's line, with the citation quoted as
    written (a line break is one space) and its replacement with a reference
    citation, each target as written in the source.
    """

    def written(a: int, b: int) -> str:
        return "".join(sources[a:b])

    hints: list[LintWarning] = []
    for cite in untyped_arrow_citations(prose):
        quoted = _SPAN_BREAK_RE.sub(" ", written(cite.start, cite.end))
        untyped = [written(a, b) for a, b in cite.untyped]
        replacement = "[ref: " + ", ".join(untyped) + "]"
        if cite.typed:
            clauses = "; ".join(
                ", ".join(written(a, b) for a, b in spans) + f" ({rel})"
                for rel, spans in cite.typed
            )
            replacement = f"[{cite.arrow} {clauses}] {replacement}"
        hints.append(
            LintWarning(
                code="H_UNTYPED_ARROW",
                message=(
                    f"'{quoted}' cites {', '.join(untyped)} with no relation, which adds "
                    f"no edge; write '{replacement}'"
                ),
                line=first + prose_lines[cite.start],
                file=file_path,
            )
        )
    return hints


def _emphasis_header_warnings(
    tok: Token, em_idx: int, types: set[str], line: int, file_path: str
) -> list[LintWarning]:
    """W_EMPHASIS_HEADER: a header in emphasis, not Strong, declares no node.

    The header is read by the parser's grammar (S4 [header-grammar]).
    """
    children, content = tok.children or [], tok.content
    span, has_colon = _span_payload(children, em_idx)
    # Any topic, and any alias tag: a malformed one does not hide the emphasis.
    header, alias_rule = _header_and_alias_rule(span)
    if not (has_colon and header and header[0] in types):
        return []
    bad = next((a for a in header[3] if not alias_is_well_formed(a)), None)
    if bad is not None:
        # The same alias in double asterisks would be W_MALFORMED_HEADER.
        fix = (
            f"Its alias tag '[{bad}]' is malformed too: an alias must be {_ALIAS_RULE}. "
            "Fix the alias and write the header in double asterisks."
        )
    elif alias_rule is not None:
        # Brackets after the topic that are no run of alias tags: the same in double
        # asterisks would be W_MALFORMED_HEADER.
        fix = (
            f"Its alias tags are malformed: {alias_rule}. "
            "Fix them and write the header in double asterisks."
        )
    elif topic_is_well_formed(header[2]):
        # The span's text with its markup characters escaped again, so the suggestion
        # declares the node the header declares in Strong.
        # A bracket in the topic is text, so it is escaped too, or '\[x\](y)' would be
        # a link; the qualifier and alias tags stay as written.
        # The span is escaped in one pass, so a backslash before the topic's ')' keeps
        # its escape.
        topic_start = span.index("(") + 1
        topic_end = topic_start + len(header[2])

        def escaped(m: re.Match[str]) -> str:
            in_topic = topic_start <= m.start() < topic_end
            return m.group(0) if m.group(0) in "[]" and not in_topic else "\\" + m.group(0)

        fix = f"Use '**{_TOPIC_MARKUP_CHAR_RE.sub(escaped, span)}:**'."
    else:
        # The same topic in double asterisks would be W_MALFORMED_HEADER.
        fix = (
            f"Its topic is malformed too: it must {_topic_rule(header[2])}. "
            "Fix the topic and write the header in double asterisks."
        )
    # '***Type (Topic):***' is Strong inside emphasis, not single asterisks.
    inner = next(
        (c for c in children[em_idx + 1 :] if c.type != "text" or c.content), None
    )
    # Quoted as written: its own delimiters, '*' or '_', and the colon where it stands.
    written = _written_span(children, em_idx, has_colon, content)
    if inner is not None and inner.type == "strong_open":
        form = "emphasis around Strong"
    elif children[em_idx].markup == "_":
        form = "single underscores"
    else:
        form = "single asterisks"
    return [
        LintWarning(
            code="W_EMPHASIS_HEADER",
            message=(
                f"'{written}' is in {form}, not a plain Strong span, "
                f"and declares no node. {fix}"
            ),
            line=line,
            file=file_path,
        )
    ]


def _header_and_alias_rule(
    span: str,
) -> tuple[tuple[str, str | None, str, list[str]] | None, str | None]:
    """A Strong span's header shape, and the alias rule it breaks, if any.

    Every bracket after the topic is an alias tag (S4 [header-grammar] rule 3), so
    '[REQ]' and '[@REQ#3]' are broken ones, and so are brackets that are no run of
    tags ('[@a[b]]', '[@ok][@b]', '(A)[@a]', '[@a] x'): there the topic ends
    at the first ')' a '[' follows. A broken alias hides no other header warning,
    so the shape is returned with it.
    """
    header = header_shape(span)
    if header:
        return header, None
    header = header_shape(span, any_alias=True)
    if header:
        bad = next(a for a in header[3] if not alias_is_well_formed(a))
        return header, f"its alias tag '[{bad}]' must be {_ALIAS_RULE}"
    pm = _NODE_HEADER_PREFIX_RE.match(span)
    tags = _TOPIC_THEN_BRACKET_RE.search(span, pm.end()) if pm else None
    if pm is None or tags is None:
        return None, None
    topic = span[pm.end() : tags.start()]
    return (pm.group(1), pm.group(2) or None, topic, []), (
        "what follows its topic must be alias tags, each whitespace (spaces or tabs) and then "
        f"'[@Alias]', where an alias is {_ALIAS_RULE}"
    )


def _topic_rule(topic: str) -> str:
    """The TopicName rule a malformed raw topic breaks, as a W_MALFORMED_HEADER message says it."""
    if _topic_is_groups(topic):
        return "be one parenthesised group"
    return "have balanced parentheses and at least one non-blank character"


def _topic_is_groups(topic: str) -> bool:
    """Whether a header's raw topic is several parenthesised groups.

    Its parentheses balance only with the outer pair: '**Decision (a) (b):**' has
    the topic 'a) (b', which closes the outer '(' once and reopens it.
    """
    depth = low = 0
    for ch in topic:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            low = min(low, depth)
    return depth == 0 and low == -1


def _span_payload(children: list[Token], open_idx: int) -> tuple[str, bool]:
    """Text of the span opened at children[open_idx], and whether a terminal colon ends it.

    The colon may close the span or lead the next sibling (S4 [header-grammar]); the
    returned text never includes it. The span ends at its own closer, not a nested
    span's.
    """
    parts: list[str] = []
    idx = span_close_index(children, open_idx)
    for c in children[open_idx + 1 : idx]:
        if c.type in ("softbreak", "hardbreak"):  # Either break is one space
            parts.append(" ")
        elif c.type in ("text", "code_inline"):
            parts.append(c.content)

    span = "".join(parts).strip()
    if span.endswith(":"):
        return span[:-1].strip(), True
    next_idx = idx + 1
    has_colon = (
        next_idx < len(children)
        and children[next_idx].type == "text"
        and children[next_idx].content.startswith(":")
    )
    return span, has_colon


def _written_span(
    children: list[Token], open_idx: int, has_colon: bool, content: str
) -> str:
    """The span opened at children[open_idx] as written, for a message to quote.

    Its source text in content, the inline's content: its own delimiters
    ('**', '__', '*', '_' and any nested ones), its markup as written and the
    terminal colon where the source has it: inside the span, between two closers or
    after the span. Either line break is one space, as in _span_payload. The
    delimiters' offsets are _tagged_emphasis's.
    """
    close_idx = span_close_index(children, open_idx)
    opener = children[open_idx]
    start = opener.meta["pos"] - len(opener.markup) + 1
    end = len(content)
    if close_idx < len(children):
        closer = children[close_idx]
        end = closer.meta["pos"] + len(closer.markup)
    inner = "".join(
        c.content
        for c in children[open_idx + 1 : close_idx]
        if c.type in ("text", "code_inline")
    )
    if has_colon and not inner.rstrip().endswith(":"):
        # The colon after the closer, as written: also escaped or an entity.
        colon = _WRITTEN_COLON_RE.match(content, end)
        end = colon.end() if colon else end + 1
    return _BREAK_RE.sub(_break_as_space, content[start:end])


def _break_as_space(m: re.Match[str]) -> str:
    """A line break outside a code span is one space; inside one, its backslashes stay."""
    if m.group(1) is not None:
        return _SPAN_BREAK_RE.sub(" ", m.group(0))
    if m.group(0) in ("\\\\", "\\`"):
        return m.group(0)
    return " "


def lint_text(
    text: str,
    config: dict[str, Any],
    file_path: str = "",
) -> list[LintWarning]:
    """Lint text content in-memory.

    *config* goes through load_config, so a malformed dict is a ConfigError and a
    partial one is merged with the defaults. A dict load_config
    already returned is used as it is while unchanged, not validated or copied
    again.
    """
    config = _config_in_use(config)
    types: set[str] = set(config.get("types", []))
    qualifiers: dict[str, list[str]] = config.get("qualifiers", {})
    relations = _known_relations(config)
    metadata_schema: dict[str, dict[str, Any]] = config.get("metadata", {})
    # S18 [metadata-grammar]: the node each valid F7 line sets, from the parser's walker.
    meta_by_line = {m.line: m for m in metadata_lines(text, config)}

    text = _frontmatter_blanked(text)

    md_env: dict = {}
    tokens = _LINT_MD.parse(text, md_env)
    warnings: list[LintWarning] = []

    # S7 [edge-block-grammar]: the inlines whose `[edge:` lines the parser reads as F6
    # [cross-boundary-edge], the same set parse() uses.
    edge_inlines = edge_block_inlines(tokens)
    src_lines = source_lines(text)
    for tok_idx, tok in enumerate(tokens):
        line = tok.map[0] + 1 if tok.map else 1

        # FR6 [code-fence-isolation] rule 1: no check reads code for its content; the
        # one exception, W_INDENTED_CODE_HEADER, is in _indentation_guard_warnings.
        if tok.type in ("fence", "code_block"):
            continue

        if tok.type != "inline":
            continue

        warnings.extend(
            _inline_citation_warnings(
                tok,
                tok_idx in edge_inlines,
                src_lines,
                md_env,
                relations,
                line,
                file_path,
                meta_by_line,
                metadata_schema,
            )
        )
        warnings.extend(_header_warnings(tok, types, qualifiers, line, file_path))

    warnings = _merged_by_line(
        warnings, _indentation_guard_warnings(tokens, src_lines, md_env, types, file_path)
    )

    # Each warning on one line: a quote or suggestion holds a line break only as
    # written, an entity, not the character an entity or the source has.
    for w in warnings:
        w.message = _one_line(w.message)
    return warnings


def _inline_citation_warnings(
    tok: Token,
    in_edge_block: bool,
    src_lines: list[str],
    md_env: dict,
    relations: set[str] | None,
    line: int,
    file_path: str,
    meta_by_line: dict[int, MetaSetting],
    metadata_schema: dict[str, dict[str, Any]],
) -> list[LintWarning]:
    """One inline's edge-line or unquoted-edge, metadata, relation, malformed-citation
    and unspaced-arrow warnings, in that order (lint_text).

    in_edge_block: whether the inline is one of edge_block_inlines. A valid F7
    [metadata-line] line gets no citation warning: its value is text (S18
    [metadata-grammar] item 3).
    """
    warnings: list[LintWarning] = []
    edge_lines: list[tuple[int, re.Match[str]]] = []
    meta_at: set[int] = set()
    # FR6 [code-fence-isolation]: a line that starts inside an inline construct is
    # literal text, so it is no F6 or F7 line, as in parse().
    inert = edge_meta_inert_lines(tok, md_env)
    if in_edge_block:
        lazy = lazy_lines(tok, src_lines)
        edge_lines = cross_edge_matches(tok.content, lazy, inert)
        meta_at = {n for n, _ in meta_line_matches(tok.content, lazy, inert)}
        warnings.extend(_edge_line_warnings(tok, lazy, inert, src_lines, file_path))
        warnings.extend(
            _metadata_warnings(
                tok, lazy, inert, bool(edge_lines), meta_by_line, metadata_schema, file_path
            )
        )
    else:
        warnings.extend(_unquoted_edge_warnings(tok, inert, file_path))
        warnings.extend(_unquoted_meta_warnings(tok, inert, file_path))

    # S11 [config-contract]: relations outside the configured vocabulary. F6
    # [cross-boundary-edge] lines count only in a blockquote paragraph, each with as
    # many '>' as its depth.
    prose, prose_lines = inline_prose_lines(tok, md_env)
    citation_warnings = _relation_warnings(
        prose,
        prose_lines,
        edge_lines,
        relations,
        line,
        file_path,
    )
    sources = _inline_prose_sources(tok, md_env)
    citation_warnings.extend(
        _malformed_citation_warnings(prose, prose_lines, sources, line, file_path)
    )

    # S6 [citation-grammar]: Unspaced arrow check, one per arrow, each at its own
    # line. Only a closed bracket with a valid target is a citation.
    cited = {start for _, targets, start in citation_clauses(prose) if targets}
    citation_warnings.extend(
        LintWarning(
            code="W_UNSPACED_ARROW",
            message=(
                "Citation arrow is missing whitespace before target "
                "(e.g. '[-> @target]' or '[→ @target]')."
            ),
            line=line + prose_lines[unspaced.start()],
            file=file_path,
        )
        for unspaced in _UNSPACED_ARROW_RE.finditer(prose)
        if unspaced.start() in cited
    )
    citation_warnings.extend(
        _untyped_arrow_hints(prose, prose_lines, sources, line, file_path)
    )
    meta_lines = {line + n for n in meta_at}
    warnings.extend(w for w in citation_warnings if w.line not in meta_lines)
    return warnings


def _metadata_warnings(
    tok: Token,
    lazy: set[int],
    inert: set[int],
    has_edge: bool,
    meta_by_line: dict[int, MetaSetting],
    schema: dict[str, dict[str, Any]],
    file_path: str,
) -> list[LintWarning]:
    """F7 [metadata-line] checks for one blockquote paragraph (S18 [metadata-grammar], S19 [metadata-policy]).

    One warning per line at most: a `[meta:` line that gives no metadata (malformed,
    lazy, or with no node), a valid line whose key the node already has, a kept
    line whose key or value the config's schema rejects, and, in a paragraph with a
    valid F7 line and no valid F6 line (has_edge), every other line that is not an
    `[edge:` line. The node of each valid line is the parser's (meta_by_line). A
    line in inert (edge_meta_inert_lines) is an inert line (S7 [edge-block-grammar])
    and is not checked.
    """
    warnings: list[LintWarning] = []
    first = tok.map[0] + 1 if tok.map else 1
    valid = {n for n, _ in meta_line_matches(tok.content, lazy, inert)}
    for n, bline in enumerate(tok.content.split("\n")):
        s = bline.strip()
        line_no = first + n
        if n in inert:
            continue
        if n in valid:
            setting = meta_by_line.get(line_no)
            if setting is None:
                continue
            if setting.node_id is None:
                warnings.append(
                    _malformed_metadata_warning(
                        f"'{s}' has no node to set: no declaration is in scope.",
                        line_no,
                        file_path,
                    )
                )
            elif not setting.kept:
                warnings.append(
                    LintWarning(
                        code="W_DUPLICATE_METADATA_KEY",
                        message=(
                            f"Metadata key '{setting.key}' is already set on "
                            f"'{setting.node_id}'; the first value is kept and this one is ignored."
                        ),
                        line=line_no,
                        file=file_path,
                    )
                )
            else:
                warnings.extend(_policy_warnings(setting, schema, file_path))
        elif s.startswith("[meta:"):
            if n in lazy:
                note = (
                    f"'{s}' is a lazy continuation line, so it sets no metadata. "
                    "Add the '>': '> [meta: <key>] <value>'."
                )
            else:
                note = _malformed_meta_text(s)
            warnings.append(_malformed_metadata_warning(note, line_no, file_path))
        elif s and valid and not has_edge and not s.startswith("[edge:"):
            warnings.append(
                _malformed_metadata_warning(
                    f"'{s}' follows a metadata line and sets no metadata: a value is "
                    "one line, so write it on the line of its '[meta: <key>]'.",
                    line_no,
                    file_path,
                )
            )
    return warnings


def _unquoted_meta_warnings(tok: Token, inert: set[int], file_path: str) -> list[LintWarning]:
    """W_MALFORMED_METADATA for each `[meta:` line outside a blockquote paragraph.

    F7 [metadata-line] stands where F6 does (S18 [metadata-grammar] item 1), so a
    line in a plain paragraph, a heading or a list item sets no metadata. A line in
    inert (edge_meta_inert_lines) is literal text, not a metadata line.
    """
    first = tok.map[0] + 1 if tok.map else 1
    return [
        _malformed_metadata_warning(
            f"'{s}' is not in a blockquote paragraph, so it sets no metadata. "
            "Write it as '> [meta: <key>] <value>'.",
            first + n,
            file_path,
        )
        for n, s in enumerate(bline.strip() for bline in tok.content.split("\n"))
        if s.startswith("[meta:") and n not in inert
    ]


def _malformed_meta_text(s: str) -> str:
    return (
        f"'{s}' is not a valid F7 [metadata-line] line, so it sets no metadata. "
        "Use '> [meta: <key>] <value>': a lowercase key, then a value on the same line."
    )


def _malformed_metadata_warning(message: str, line_no: int, file_path: str) -> LintWarning:
    return LintWarning(
        code="W_MALFORMED_METADATA", message=message, line=line_no, file=file_path
    )


def _policy_warnings(
    setting: MetaSetting, schema: dict[str, dict[str, Any]], file_path: str
) -> list[LintWarning]:
    """W_UNKNOWN_METADATA_KEY or W_INVALID_METADATA_VALUE for a kept line (S19 [metadata-policy]).

    The node's schema is its type's entry and the "*" entry, the type's spec winning
    for a key both name; with neither entry there is no schema. An unknown key's
    value is not checked.
    """
    node_type = setting.node_type or ""
    entries = [schema[t] for t in ("*", node_type) if t in schema]
    if not entries:
        return []
    allowed: dict[str, Any] = {}
    for entry in entries:  # "*" first, so the type's spec wins
        allowed.update(entry)
    if setting.key not in allowed:
        return [
            LintWarning(
                code="W_UNKNOWN_METADATA_KEY",
                message=(
                    f"Metadata key '{setting.key}' is not configured for type '{node_type}'."
                ),
                line=setting.line,
                file=file_path,
            )
        ]
    if _value_fits(setting.value, allowed[setting.key]):
        return []
    return [
        LintWarning(
            code="W_INVALID_METADATA_VALUE",
            message=(
                f"Metadata value '{setting.value}' of key '{setting.key}' does not fit "
                f"its configured spec {_spec_text(allowed[setting.key])}."
            ),
            line=setting.line,
            file=file_path,
        )
    ]


def _spec_text(spec: dict[str, Any]) -> str:
    if "values" in spec:
        return "(one of " + ", ".join(f"'{v}'" for v in spec["values"]) + ")"
    return f"(kind '{spec['kind']}')"


def _value_fits(value: str, spec: dict[str, Any]) -> bool:
    """Whether *value* satisfies the value spec (S19 [metadata-policy] item 3)."""
    if "values" in spec:
        return value in spec["values"]
    pattern = _KIND_RES.get(spec.get("kind", "string"))
    if pattern is None:  # {} and "string" accept any value
        return True
    m = pattern.fullmatch(value)
    if m is None or spec["kind"] != "date":
        return m is not None
    year, month, day = (int(g) for g in m.groups())
    try:
        datetime.date(year, month, day)  # a real Gregorian day, year 1 to 9999
    except ValueError:
        return False
    return True


def _header_warnings(
    tok: Token,
    types: set[str],
    qualifiers: dict[str, list[str]],
    line: int,
    file_path: str,
) -> list[LintWarning]:
    """The emphasis- or Strong-header warnings of one inline that opens with a span (lint_text)."""
    children = tok.children or []

    # S4 [header-grammar] / S12 [qualifier-policy]: Strong header checks.
    first_idx = 0
    while (
        first_idx < len(children)
        and children[first_idx].type == "text"
        and not children[first_idx].content.strip()
    ):
        first_idx += 1

    if first_idx >= len(children):
        return []

    if children[first_idx].type == "em_open":
        return _emphasis_header_warnings(tok, first_idx, types, line, file_path)

    if children[first_idx].type != "strong_open":
        return []

    return _strong_header_warnings(tok, first_idx, types, qualifiers, line, file_path)


def _strong_header_warnings(
    tok: Token,
    first_idx: int,
    types: set[str],
    qualifiers: dict[str, list[str]],
    line: int,
    file_path: str,
) -> list[LintWarning]:
    """The warnings of the Strong span opened at tok's children[first_idx]: missing
    colon, suspected typo, malformed header, unknown qualifier, in that order (lint_text).
    """
    children = tok.children or []
    raw_span, has_colon = _span_payload(children, first_idx)
    written = _written_span(children, first_idx, has_colon, tok.content)

    # The header's shape, whatever its topic and alias tags hold: a malformed topic
    # or alias tag hides no warning.
    header, alias_rule = _header_and_alias_rule(raw_span)
    if not header:
        return []

    type_name, qualifier, raw_topic, _ = header

    # W_MISSING_COLON: candidate declaration without terminal colon. A topic of
    # several parenthesised groups without the colon is prose.
    if not has_colon:
        is_candidate = not _topic_is_groups(raw_topic) and (
            type_name in types
            or any(_levenshtein(type_name, t) <= 2 for t in types)
        )
        if is_candidate:
            return [
                LintWarning(
                    code="W_MISSING_COLON",
                    message=(
                        f"Missing terminal colon after '{written}'. "
                        "Node declarations must terminate with a colon."
                    ),
                    line=line,
                    file=file_path,
                )
            ]
        return []

    # W_SUSPECTED_TYPO: known-type near-miss.
    if type_name not in types:
        # The closest type, ties by name: types is a set, so the first
        # match in iteration order would depend on the hash seed.
        near = sorted((_levenshtein(type_name, t), t) for t in types)
        if near and near[0][0] <= 2:
            return [
                LintWarning(
                    code="W_SUSPECTED_TYPO",
                    message=(
                        f"'{written}' is not a configured type. "
                        f"Did you mean '{near[0][1]}'?"
                    ),
                    line=line,
                    file=file_path,
                )
            ]
        return []  # do not cascade to qualifier check on a typo line

    warnings: list[LintWarning] = []

    # W_MALFORMED_HEADER: a configured type and a colon, but an alias tag breaks
    # the Alias grammar or the topic is not a TopicName, so the parser declares no
    # node (S4 [header-grammar]).
    if alias_rule or not topic_is_well_formed(raw_topic):
        rule = alias_rule or f"its topic must {_topic_rule(raw_topic)}"
        warnings.append(
            LintWarning(
                code="W_MALFORMED_HEADER",
                message=f"'{written}' declares no node: {rule}.",
                line=line,
                file=file_path,
            )
        )

    # W_UNKNOWN_QUALIFIER: qualifier not registered for this type.
    if qualifier and type_name in qualifiers:
        if qualifier not in qualifiers[type_name]:
            warnings.append(
                LintWarning(
                    code="W_UNKNOWN_QUALIFIER",
                    message=(
                        f"Qualifier '{qualifier}' is not configured for type '{type_name}'."
                    ),
                    line=line,
                    file=file_path,
                )
            )
    return warnings


# ---------------------------------------------------------------------------
# S20 [indentation-guards]: W_CONTINUATION_HEADER, W_MISALIGNED_INDENT and
# W_INDENTED_CODE_HEADER. They read the token stream and the source lines and
# change no graph: the parser never sees them.
# ---------------------------------------------------------------------------

# *Shapes* step 1: the leading spaces and tabs, then any run of blockquote markers
# ('>') and list markers (each followed by at least one space or tab), with the
# spaces and tabs after them. What is left is the line's rest.
_GUARD_MARKERS_RE = re.compile(r"[ \t]*(?:(?:>|(?:[-+*]|[0-9]{1,9}[.)])[ \t])[ \t]*)*")
# *Shapes* step 3: an ATX heading opener, one to six '#' and a space, a tab or the
# line's end.
_ATX_OPENER_RE = re.compile(r"#{1,6}(?:[ \t]|$)")
# *Shapes* step 2: the opener a declaration is read without, '#' to '######' and a
# space or a tab.
_ATX_DECLARATION_OPENER_RE = re.compile(r"#{1,6}[ \t]")
# *Shapes* step 5: the leading spaces and tabs and a run of '>' markers, each with
# the spaces and tabs after it. A list marker stays.
_QUOTE_RUN_RE = re.compile(r"[ \t]*(?:>[ \t]*)*")
# A list marker as CommonMark reads one: a space, a tab or the line's end after it.
_LIST_MARKER_RE = re.compile(r"(?:[-+*]|[0-9]{1,9}[.)])(?=[ \t]|$)")
# A blank line for S20: spaces, tabs and '>' markers only.
_GUARD_BLANK_RE = re.compile(r"[ \t>]*")
# The tokens of the blocks a line can start (item 2); 'definition' is a link
# reference definition (_lint_md).
_BLOCK_START_TOKENS = frozenset(
    {
        "paragraph_open",
        "heading_open",
        "blockquote_open",
        "bullet_list_open",
        "ordered_list_open",
        "list_item_open",
        "code_block",
        "fence",
        "html_block",
        "hr",
        "definition",
    }
)
_CODE_ADVICE = "Remove the indentation that makes it code, or put the code in a fenced block."


class _ListItem(NamedTuple):
    """A list item as S20 [indentation-guards] item 2 reads it.

    first and end are its token's lines (from 0, end excluded); marker and content
    are M and C in its frame, -1 when its marker is not found on its first line
    (then no line is between them); quotes are the token indexes of the
    blockquotes that hold it, outermost first; parent is the index of the item
    around it in the list of items, -1 for none.
    """

    first: int
    end: int
    marker: int
    content: int
    empty: bool
    quotes: tuple[int, ...]
    parent: int


class _Mark(NamedTuple):
    """A container marker at the start of a source line, columns counted from 0.

    For a '>' (quote True), col is its column and content its blockquote's content
    column. For a list marker, col is the marker's column and content C, both
    counted from the line start; alone is True when only whitespace follows it.
    """

    quote: bool
    col: int
    content: int
    alone: bool


def _next_col(col: int, ch: str) -> int:
    """The column after ch at col: a tab advances to the next multiple of 4."""
    return (col // 4 + 1) * 4 if ch == "\t" else col + 1


def _skip_blank(line: str, i: int, col: int) -> tuple[int, int]:
    """Index and column past the spaces and tabs at line[i]."""
    while i < len(line) and line[i] in " \t":
        col = _next_col(col, line[i])
        i += 1
    return i, col


def _container_marks(line: str) -> list[_Mark]:
    """The blockquote and list markers that open a source line, left to right.

    S20 [indentation-guards], *Columns and indentation*: a '>' takes its own column
    and one column of a space or tab after it, of a tab only its first; a list
    item's C is its marker's column, plus the marker's width, plus the columns of
    whitespace after it, or the width plus one when the line holds only the marker
    or five or more columns of whitespace follow it.
    """
    marks: list[_Mark] = []
    i, col = 0, 0
    while True:
        i, col = _skip_blank(line, i, col)
        if i < len(line) and line[i] == ">":
            i, col = i + 1, col + 1
            content = col + 1 if i < len(line) and line[i] in " \t" else col
            marks.append(_Mark(True, col - 1, content, False))
            continue
        m = _LIST_MARKER_RE.match(line, i)
        if m is None:
            return marks
        width = m.end() - i
        after, after_col = _skip_blank(line, m.end(), col + width)
        alone = after >= len(line)
        space = after_col - col - width
        content = col + width + (1 if alone or space >= 5 else space)
        marks.append(_Mark(False, col, content, alone))
        i, col = m.end(), col + width


def _list_item(
    tok: Token, nth: int, src_lines: list[str], quotes: tuple[int, ...], parent: int
) -> _ListItem:
    """The _ListItem of a list_item_open token, the nth item that starts on its line.

    Nested items that start on one line open left to right, so the nth item is the
    nth list marker of the line. Its frame is the innermost blockquote that holds
    it, whose '>' is the last one before its marker.
    """
    first, end = tok.map or (0, 0)
    line = src_lines[first] if first < len(src_lines) else ""
    marks = _container_marks(line)
    items = [k for k, mark in enumerate(marks) if not mark.quote]
    if nth >= len(items):
        return _ListItem(first, end, -1, -1, False, quotes, parent)
    k = items[nth]
    base = next((mark.content for mark in reversed(marks[:k]) if mark.quote), 0)
    mark = marks[k]
    # An empty item: only its marker, and a blank next line, where it ends.
    empty = (
        mark.alone
        and first + 1 < len(src_lines)
        and _GUARD_BLANK_RE.fullmatch(src_lines[first + 1]) is not None
    )
    return _ListItem(
        first, end, mark.col - base, mark.content - base, empty, quotes, parent
    )


def _frame_indent(line: str, depth: int) -> int | None:
    """A line's indentation in the frame of its depth-th blockquote (0: the top level).

    The column of its first character that is not a space, a tab or one of the
    first depth '>' markers, less the content column of the depth-th one; None when
    the line does not hold depth '>' markers.
    """
    i, col, base = 0, 0, 0
    for _ in range(depth):
        i, col = _skip_blank(line, i, col)
        if i >= len(line) or line[i] != ">":
            return None
        i, col = i + 1, col + 1
        base = col + 1 if i < len(line) and line[i] in " \t" else col
    return _skip_blank(line, i, col)[1] - base


def _guard_rest(line: str) -> str:
    """The line's rest (S20 [indentation-guards], *Shapes* step 1)."""
    m = _GUARD_MARKERS_RE.match(line)
    return line[m.end() :] if m else line


def _declaration_span(rest: str, types: set[str], env: dict) -> str | None:
    """The Strong span and its colon as written, when rest is declaration-shaped.

    *Shapes* step 2: rest, without an ATX heading opener, read on its own as the
    text of a paragraph, declares a node under the parser's own check. Strong is
    its first child only when it starts with '**' or '__'.
    """
    m = _ATX_DECLARATION_OPENER_RE.match(rest)
    text = (rest[m.end() :] if m else rest).strip()
    if not text.startswith(("**", "__")):
        return None
    children = _LINT_MD.parseInline(text, dict(env))[0].children or []
    if extract_node_declaration(children, types) is None:
        return None
    # The Strong span opens at the first child that is not empty text.
    first = next(k for k, c in enumerate(children) if c.type != "text" or c.content.strip())
    _, has_colon = _span_payload(children, first)
    return _written_span(children, first, has_colon, text)


def _typed_citation(rest: str, env: dict) -> str | None:
    """The first bracket of rest, as written, that gives an edge read as a paragraph.

    *Shapes* step 4: a typed clause with a valid target, whatever its relation.
    A bracket runs from its opener to the first ']' after it.
    """
    text = rest.strip()
    if "[" not in text:
        return None
    tok = Token("inline", "", 0)
    tok.content = text
    prose, _ = inline_prose_lines(tok, env)
    for rel, targets, start in citation_clauses(prose):
        if rel and targets:
            end = prose.index("]", start) + 1
            return "".join(_inline_prose_sources(tok, env)[start:end])
    return None


def _code_line_shape(text: str, types: set[str], env: dict) -> tuple[str, str] | None:
    """(quote, what it loses) for a line of indented code with any of the five shapes.

    S20 [indentation-guards] item 3: the first of a declaration, a heading, an F6
    line, an F7 line and a typed citation.
    """
    rest = _guard_rest(text)
    span = _declaration_span(rest, types, env)
    if span is not None:
        return span, "declares no node"
    if _ATX_OPENER_RE.match(rest):
        return rest.rstrip(), "is no heading"
    m = _QUOTE_RUN_RE.match(text)
    unquoted = text[m.end() :] if m else text
    if CROSS_EDGE_RE.match(unquoted):
        return text.strip(), "gives no edge"
    if META_LINE_RE.match(unquoted):
        return text.strip(), "sets no metadata"
    bracket = _typed_citation(rest, env)
    if bracket is not None:
        return bracket, "gives no edge"
    return None


def _code_block_warnings(
    tok: Token, types: set[str], env: dict, file_path: str
) -> list[LintWarning]:
    """W_INDENTED_CODE_HEADER for each line of an indented code block with a shape.

    The one read of code for its content (FR6 [code-fence-isolation] rule 1): each
    line of the block's content, at its own line, once.
    """
    first = tok.map[0] if tok.map else 0
    warnings: list[LintWarning] = []
    for k, text in enumerate(tok.content.split("\n")):
        shape = _code_line_shape(text, types, env)
        if shape is not None:
            quote, lost = shape
            warnings.append(
                LintWarning(
                    code="W_INDENTED_CODE_HEADER",
                    message=(
                        f"'{quote}' is in an indented code block, so it {lost}. {_CODE_ADVICE}"
                    ),
                    line=first + k + 1,
                    file=file_path,
                )
            )
    return warnings


def _top_level_line_starts(tok: Token, env: dict) -> set[int]:
    """The lines (from 0) of an inline that start outside any inline construct.

    A line starts so when the break before it is a softbreak or a hardbreak outside a
    link's text. A break in a code span, an image, a link's title or destination or
    inline HTML is in that token, so it is no break token at all.
    """
    starts: set[int] = set()
    depth = 0
    for c in inline_tokens(tok, env):
        if c.type == "link_open":
            depth += 1
        elif c.type == "link_close":
            depth -= 1
        elif c.type in ("softbreak", "hardbreak") and depth == 0:
            starts.add(c.meta["line"] + 1)
    return starts


def _continuation_warnings(
    tok: Token, first: int, quote_depth: int, types: set[str], env: dict, file_path: str
) -> list[LintWarning]:
    """W_CONTINUATION_HEADER for each declaration- or heading-shaped line of a paragraph
    or a setext heading's text but its first (S20 [indentation-guards] item 1).

    first is the paragraph's first line (from 0); quote_depth the number of
    blockquotes that hold it. The line's text is the inline's line, without what
    its containers take.
    """
    advice = (
        "Start a new block for it: a blank line before it, at the indentation of the "
        "block it belongs to"
    )
    if quote_depth:
        advice += f", or a line '{' '.join('>' * quote_depth)}' before it to keep it in the blockquote"
    warnings: list[LintWarning] = []
    top: set[int] | None = None
    for k, text in enumerate(tok.content.split("\n")):
        if k == 0:
            continue
        rest = _guard_rest(text)
        span = _declaration_span(rest, types, env)
        if span is None and not _ATX_OPENER_RE.match(rest):
            continue
        if top is None:
            top = _top_level_line_starts(tok, env)
        if k not in top:
            continue  # it starts inside a code span, a link's text or inline HTML
        quote, lost = (span, "declares no node") if span else (rest.rstrip(), "is no heading")
        warnings.append(
            LintWarning(
                code="W_CONTINUATION_HEADER",
                message=(
                    f"'{quote}' continues the paragraph that starts on line {first + 1}, "
                    f"so it {lost}. {advice}."
                ),
                line=first + k + 1,
                file=file_path,
            )
        )
    return warnings


def _columns(n: int) -> str:
    return f"{n} column" if n == 1 else f"{n} columns"


def _misaligned_warnings(
    items: list[_ListItem],
    starts: dict[int, tuple[int, ...]],
    src_lines: list[str],
    file_path: str,
) -> list[LintWarning]:
    """W_MISALIGNED_INDENT at each line that starts a block (S20 [indentation-guards] item 2).

    starts maps each such line (from 0) to the blockquotes that hold it. The items
    that hold the last non-blank line before it are the innermost one's chain of
    parents; those that do not hold the line come first in it. At most one warning a
    line: the innermost item that meets the rule.
    """
    inner = [-1] * len(src_lines)
    for i, item in enumerate(items):  # an item comes before the items in it
        for row in range(item.first, min(item.end, len(src_lines))):
            inner[row] = i
    warnings: list[LintWarning] = []
    for row in sorted(starts):
        if _GUARD_BLANK_RE.fullmatch(src_lines[row]) is not None:
            continue  # a blank line starts no block, also one that opens a blockquote
        prev = row - 1
        while prev >= 0 and _GUARD_BLANK_RE.fullmatch(src_lines[prev]) is not None:
            prev -= 1
        i = inner[prev] if prev >= 0 else -1
        while i >= 0:
            item = items[i]
            if item.first <= row < item.end:
                break  # it holds the line, and so does every item around it
            i = item.parent
            if starts[row][: len(item.quotes)] != item.quotes:
                continue  # a blockquote that holds the item does not hold the line
            x = _frame_indent(src_lines[row], len(item.quotes))
            if x is None or not (item.marker < x and (item.empty or x < item.content)):
                continue
            warnings.append(
                LintWarning(
                    code="W_MISALIGNED_INDENT",
                    message=_misaligned_message(x, item),
                    line=row + 1,
                    file=file_path,
                )
            )
            break
    return warnings


def _misaligned_message(x: int, item: _ListItem) -> str:
    if item.empty:
        return (
            f"indented {_columns(x)}, past the marker ({item.marker}) of the list item "
            f"on line {item.first + 1}, which holds only its marker and ends at the blank "
            "line after it, so this block is not in that item. Remove the blank lines "
            f"between them to put it in the item, or indent it {item.marker} to end the item."
        )
    return (
        f"indented {_columns(x)}, between the marker ({item.marker}) and the content "
        f"({item.content}) of the list item on line {item.first + 1}, so this block is "
        f"not in that item. Indent it {_columns(item.content)} to put it in the item, "
        f"or {item.marker} to end the item."
    )


def _indentation_guard_warnings(
    tokens: list[Token],
    src_lines: list[str],
    env: dict,
    types: set[str],
    file_path: str,
) -> list[LintWarning]:
    """The S20 [indentation-guards] warnings of a document, in line order.

    One pass over the tokens: paragraphs and setext headings for item 1, indented
    code blocks for item 3, and the list items, blockquotes and block starts that
    item 2 reads. On one line, W_MISALIGNED_INDENT comes first.
    """
    found: list[tuple[int, int, LintWarning]] = []
    quotes: list[int] = []
    open_items: list[int] = []
    items: list[_ListItem] = []
    items_on_line: dict[int, int] = {}
    starts: dict[int, tuple[int, ...]] = {}
    for idx, tok in enumerate(tokens):
        if tok.map and tok.type in _BLOCK_START_TOKENS:
            starts.setdefault(tok.map[0], tuple(quotes))
        if tok.type == "blockquote_open":
            quotes.append(idx)
        elif tok.type == "blockquote_close":
            quotes.pop()
        elif tok.type == "list_item_open" and tok.map:
            nth = items_on_line.get(tok.map[0], 0)
            items_on_line[tok.map[0]] = nth + 1
            parent = open_items[-1] if open_items else -1
            open_items.append(len(items))
            items.append(_list_item(tok, nth, src_lines, tuple(quotes), parent))
        elif tok.type == "list_item_close" and open_items:
            open_items.pop()
        elif tok.type == "code_block":
            found.extend((w.line, 1, w) for w in _code_block_warnings(tok, types, env, file_path))
        elif tok.type == "inline" and idx and tokens[idx - 1].map:
            opener = tokens[idx - 1]
            # A paragraph, or a setext heading's text; an ATX heading is one line.
            if opener.type == "paragraph_open" or (
                opener.type == "heading_open" and not opener.markup.startswith("#")
            ):
                found.extend(
                    (w.line, 1, w)
                    for w in _continuation_warnings(
                        tok, (opener.map or [0])[0], len(quotes), types, env, file_path
                    )
                )
    found.extend((w.line, 0, w) for w in _misaligned_warnings(items, starts, src_lines, file_path))
    found.sort(key=lambda entry: (entry[0], entry[1]))
    return [w for _, _, w in found]


def _merged_by_line(warnings: list[LintWarning], guards: list[LintWarning]) -> list[LintWarning]:
    """warnings with guards, which are in line order, merged in: each guard before the
    first warning of a later line. The order within each list stays."""
    merged: list[LintWarning] = []
    g = 0
    for w in warnings:
        while g < len(guards) and guards[g].line < w.line:
            merged.append(guards[g])
            g += 1
        merged.append(w)
    merged.extend(guards[g:])
    return merged
