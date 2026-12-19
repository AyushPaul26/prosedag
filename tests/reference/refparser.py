"""Clean-room reference parser for the ProseDAG language (specification.md).

    parse(files, packaged_config, config) -> {"fatal": code} | {nodes, edges, refs, check}

Organised by spec section:
  S11  config merge                    S1   slugify / canonical IDs
  S4   node declaration headers        S6   citation grammar (inline prose stream)
  S7   cross-boundary (F6) edges       S8   scope stack and containment
  S9   supersession                    S3/EC5/EC6/FR2  binding of targets
  S7 (section 7 of the spec) check codes
"""

from __future__ import annotations

import bisect
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

from markdown_it import MarkdownIt

# ---------------------------------------------------------------------------
# S11 [config-contract]
# ---------------------------------------------------------------------------


def merge_config(packaged: dict, config: dict | None) -> dict:
    """A set key replaces the packaged value, except `qualifiers`, merged per type."""
    merged = dict(packaged)
    if config:
        for key, value in config.items():
            if key == "qualifiers":
                quals = dict(packaged.get("qualifiers", {}))
                quals.update(value or {})
                merged["qualifiers"] = quals
            else:
                merged[key] = value
    return merged


# ---------------------------------------------------------------------------
# S1 [canonical-id]
# ---------------------------------------------------------------------------


def slugify_capped(text: str, max_len: int = 64) -> str:
    text = unicodedata.normalize("NFKC", text)
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if not slug:
        digest = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()
        return "u-" + digest[:8]
    if len(slug) <= max_len:
        return slug
    cut = slug[:max_len]
    idx = cut.rfind("-")
    if idx >= 32:
        cut = cut[:idx]
    return cut.rstrip("-")


def canonical_id(type_name: str, topic: str) -> str:
    return "@" + slugify_capped(type_name, 10**9) + ":" + slugify_capped(topic, 64)


# ---------------------------------------------------------------------------
# Markdown front end
# ---------------------------------------------------------------------------

LIT = ""    # a backslash-escaped or entity-encoded bracket (S6, Literal)
SPLIT = "\ue002"  # emphasis/Strong marker: splits an opener, transparent in a body [ref opener]
INERT = ""  # code span, image, autolink, inline HTML (S6, Inert)


def make_markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark")
    # keep escapes and entities as `text_special` tokens, so literal brackets are visible
    md.disable("text_join")
    return md


def blank_frontmatter(text: str) -> str:
    """S14 [immutable-syntax]: frontmatter opens when line 1 holds `---` alone and closes
    at the next line that holds `---` alone, at any indent; `...` does not close it, and
    unclosed there is none. Its lines stay, blank, so they count for `line`.
    [conformance-triage-5, D-4]"""
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                return "\n".join([""] * (j + 1) + lines[j + 1:])
    return text


# ---------------------------------------------------------------------------
# S4 [header-grammar]
# ---------------------------------------------------------------------------

HEADER_RE = re.compile(
    r"^([A-Z][a-zA-Z0-9_-]*)(?:[ \t]+\[([A-Za-z0-9_-]+(?:[ \t]+[A-Za-z0-9_-]+)*)\])?"
    r"[ \t]+\((.+)\)((?:[ \t]+\[@[A-Za-z0-9_.:-]+\])*)$"
)
ALIAS_RE = re.compile(r"\[(@[A-Za-z0-9_.:-]+)\]")


def balanced_topic(topic: str) -> bool:
    """TopicName: no prefix has more ')' than '(', counts equal, a non-blank char."""
    depth = 0
    for ch in topic:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0 and topic.strip() != ""


@dataclass
class Header:
    type: str
    topic: str
    qualifier: str | None
    aliases: list


def inline_plain_text(tokens) -> str:
    """Text payload of a Strong span (S4, *Payload text*): text decoded, code spans their
    inner text, breaks a space; emphasis and link markers, link destinations, images and
    inline HTML tags drop out. [conformance-triage-5, D-7]"""
    out = []
    for t in tokens:
        if t.type in ("text", "text_special", "code_inline"):
            out.append(t.content)
        elif t.type in ("softbreak", "hardbreak"):
            out.append(" ")
    return "".join(out)


def parse_header(children, types) -> Header | None:
    """F1/F2: the first non-whitespace inline child is Strong, a colon terminates it."""
    i = 0
    # whitespace is judged decoded: `&nbsp;` before the span is whitespace [D-2]
    while (i < len(children) and children[i].type in ("text", "text_special")
           and children[i].content.strip() == ""):
        i += 1
    if i >= len(children) or children[i].type != "strong_open":
        return None
    depth, j = 0, i
    while j < len(children):
        if children[j].type == "strong_open":
            depth += 1
        elif children[j].type == "strong_close":
            depth -= 1
            if depth == 0:
                break
        j += 1
    if j >= len(children):
        return None
    payload = inline_plain_text(children[i + 1:j])
    if payload.endswith(":"):
        payload = payload[:-1]
    else:
        # the colon is judged decoded (`\:`, `&#58;`), after any empty text token [D-3]
        k = j + 1
        while k < len(children) and children[k].type == "text" and children[k].content == "":
            k += 1
        nxt = children[k] if k < len(children) else None
        if not (nxt is not None and nxt.type in ("text", "text_special") and nxt.content.startswith(":")):
            return None
    payload = payload.rstrip()  # ColonWs? before the colon: any whitespace, decoded [D-1, S-1]
    m = HEADER_RE.match(payload)
    if not m:
        return None
    type_name, qualifier, topic, alias_part = m.groups()
    if type_name not in types or not balanced_topic(topic):
        return None
    return Header(type_name, topic.strip(), qualifier, ALIAS_RE.findall(alias_part))


# ---------------------------------------------------------------------------
# S6 [citation-grammar]
# ---------------------------------------------------------------------------

# S6 [citation-grammar]: an opener is an arrow or the keyword `[ref:`; it lies in one text run [ref opener]
ARROW_RE = re.compile(r"\[(?:->|→|ref:)")
TARGET_RE = re.compile(r"(?:([^#\s,;\]" + LIT + INERT + r"]+)#)?@([A-Za-z0-9_.:-]+)")
RELATION_RE = re.compile(r"(.*?)\(\s*([a-z][a-z0-9_-]*)\s*\)\s*$", re.S)


@dataclass
class Citation:
    line: int
    path: str | None
    target: str            # "@id"
    relation: str | None


def code_span_newlines(raw: str, markup: str, pos: int):
    """Newlines inside the source of the next code span of the raw inline content (markdown-it
    turns them into spaces); returns (count, position after the span)."""
    start = raw.find(markup, pos)
    if start < 0:
        return 0, pos
    close = re.compile(r"(?<!`)" + re.escape(markup) + r"(?!`)").search(raw, start + len(markup))
    if not close:
        return 0, pos
    return raw.count("\n", start, close.end()), close.end()


def build_stream(children, first_line: int, raw: str = ""):
    """The inline prose stream of a block: a string plus the source line of each character."""
    chars, lines = [], []
    line = first_line
    rawpos = 0

    def emit(s: str):
        nonlocal line
        for ch in s:
            chars.append(ch)
            lines.append(line)
            if ch == "\n":
                line += 1

    skip_link = 0
    for t in children:
        ty = t.type
        if skip_link:
            if ty == "link_close":
                skip_link = 0
            continue
        if ty == "text":
            emit(t.content)
        elif ty == "text_special":
            emit(LIT if t.content in "[]" else t.content)
        elif ty in ("softbreak", "hardbreak"):
            emit("\n")
        elif ty == "code_inline":
            emit(INERT)
            extra, rawpos = code_span_newlines(raw, t.markup, rawpos)
            line += extra
        elif ty == "image":
            emit(INERT)
            line += t.content.count("\n")
        elif ty == "html_inline":
            emit(INERT)
            line += t.content.count("\n")
        elif ty == "link_open":
            if t.markup == "autolink":
                emit(INERT)
                skip_link = 1
            else:
                emit("[")
        elif ty == "link_close":
            emit("]")
        elif ty in ("em_open", "em_close", "strong_open", "strong_close"):
            emit(SPLIT)  # [ref opener] a marker between an opener's characters splits it
    return "".join(chars), lines


def scan_citations(children, first_line: int, raw: str = "") -> list:
    stream, lines = build_stream(children, first_line, raw)
    arrows = [m for m in ARROW_RE.finditer(stream)]
    if not arrows:
        return []
    closers = [i for i, ch in enumerate(stream) if ch == "]"]
    found = []
    for k, m in enumerate(arrows):
        start = m.end()
        nxt_arrow = arrows[k + 1].start() if k + 1 < len(arrows) else len(stream) + 1
        ci = bisect.bisect_left(closers, start)
        if ci == len(closers) or closers[ci] > nxt_arrow:
            continue  # unclosed: gives no edge (lint only)
        body = stream[start:closers[ci]].replace(SPLIT, "")
        if m.group().endswith(":"):  # [ref keyword] F8: `[ref:` never gives an edge
            found.extend(parse_ref_body(body, lines[m.start()]))
            continue
        for cit in parse_citation_body(body, lines[m.start()]):
            found.append(cit)
    return found


REL_ANY_RE = re.compile(r"\(\s*[a-z][a-z0-9_-]*\s*\)")
TARGET_REL_RE = re.compile(r"(.*?)\s*\(\s*[a-z][a-z0-9_-]*\s*\)", re.S)


def parse_ref_body(body: str, line: int) -> list:
    """S6 [citation-grammar] *No relation, no clause in `[ref:`* (F8 [ref-citation]) [ref keyword]."""
    items = [it.strip() for it in re.split(r"[,;]", body)]
    items = [it for it in items if it]                       # 1. empty items ignored
    targets, valid, relation = [], 0, False
    for it in items:
        tm = TARGET_RE.fullmatch(it)
        if tm:                                               # a Target holds no relation
            targets.append((tm.group(1), "@" + tm.group(2)))
            valid += 1
            continue
        if REL_ANY_RE.search(it):                            # 2. relation in a non-Target item
            relation = True
            rm = RELATION_RE.match(it)
            if rm and TARGET_RE.fullmatch(rm.group(1).strip()):
                valid += 1                                   # 3. Target, CitationWs, relation
    if not valid:
        return []                                            # 4. prose
    if relation or ";" in body:
        return []                                            # 5. malformed: no ref, no edge
    return [Citation(line, p, t, None) for p, t in targets]  # 6. reference citation


def parse_citation_body(body: str, line: int) -> list:
    """Clauses split on ';', list items on ','; a bracket with no valid target is prose."""
    out = []
    for clause in body.split(";"):
        relation = None
        rm = RELATION_RE.match(clause)
        items_text = clause
        if rm:
            items_text, relation = rm.group(1), rm.group(2)
        targets = []
        for item in items_text.split(","):
            item = item.strip()
            if not item:
                continue
            tm = TARGET_RE.fullmatch(item)
            if tm:
                targets.append((tm.group(1), "@" + tm.group(2)))
        for path, tid in targets:
            out.append(Citation(line, path, tid, relation))
    return out


# ---------------------------------------------------------------------------
# S7 [edge-block-grammar]
# ---------------------------------------------------------------------------

EDGE_RE = re.compile(
    r"\[edge:\s*([a-z][a-z0-9_-]*)\]\s*(?:->|→)\s*(?:([^#\s]+)#)?(@[A-Za-z0-9_.:-]+)\s*"
)


# S18 [metadata-grammar]  [node metadata]
META_RE = re.compile(r"\[meta:\s*([a-z][a-z0-9_-]*)\]\s*(\S(?:.*\S)?)\s*")


BREAK_PROBE = "\ue003"  # marks the start of one line of a paragraph [inert-inline-lines]


def _inline_shape(src: str, md: MarkdownIt, env: dict) -> tuple[list, list]:
    """(children, types of the children that are not text) of an inline parse."""
    children = md.parseInline(src, dict(env))[0].children or []
    return children, [t.type for t in children if t.type not in ("text", "text_special")]


def starts_in_inert(content: str, n: int, md: MarkdownIt, env: dict) -> bool:
    """Whether line n (from 1) of a paragraph is an inert line (S7 [edge-block-grammar]): it
    starts inside an inert part of the inline prose stream (S6 [citation-grammar] *Inert*:
    a code span, an image, inline HTML, or a link's parenthesised part or reference
    label; FR6 [code-fence-isolation] rules 2 and 4), so the newline before it is part of
    that construct, not a line break of the prose.

    A probe goes right after that newline, after the line's leading whitespace, and the
    newline stays. Inside such a construct the probe is content, and the parse keeps its
    shape (the same tokens that are not text). After a line break the probe starts a
    line of prose and lands in text (a backslash escape's `text_special` included), or
    the shape changes. The probe holds no whitespace, so it ends no destination, title
    or attribute that the line continues. `env` is the block parse's, so reference
    links and images resolve as there. [inert-inline-lines]"""
    lines = content.split("\n")
    line = lines[n]
    indent = line[: len(line) - len(line.lstrip())]
    probed_line = indent + BREAK_PROBE + line[len(indent):]
    probe = "\n".join(lines[:n] + [probed_line] + lines[n + 1:])
    _, shape = _inline_shape(content, md, env)
    probed, probed_shape = _inline_shape(probe, md, env)
    in_text = any(t.type in ("text", "text_special") and BREAK_PROBE in t.content for t in probed)
    return not in_text and probed_shape == shape


def edge_lines(content: str, first_line: int, src_lines: list, bq_depth: int, md: MarkdownIt,
               env: dict, meta: bool = False):
    """F6 lines of a blockquote paragraph: own `>` per blockquote level, then the grammar.
    With meta=True, the F7 lines instead: (line, key, value). [node metadata]"""
    for i, text in enumerate(content.split("\n")):
        raw = src_lines[first_line - 1 + i] if first_line - 1 + i < len(src_lines) else ""
        raw = raw.rstrip()
        tail = text.rstrip()
        prefix = raw[: len(raw) - len(tail)] if raw.endswith(tail) else raw
        if prefix.count(">") < bq_depth:
            continue  # lazy continuation line
        if i and text.lstrip().startswith(("[edge:", "[meta:")) and starts_in_inert(content, i, md, env):
            continue  # literal text inside an inline construct [inert-inline-lines]
        if meta:  # S18 [metadata-grammar]: same lines as F6, value as written [node metadata]
            mm = META_RE.fullmatch(text.lstrip())
            if mm:
                yield first_line + i, mm.group(1), mm.group(2)
            continue
        m = EDGE_RE.fullmatch(text.lstrip())
        if m:
            yield first_line + i, m.group(1), m.group(2), m.group(3)


# ---------------------------------------------------------------------------
# S8 [scope-stack]
# ---------------------------------------------------------------------------


@dataclass
class Frame:
    node_id: str | None
    kind: str                       # HEADING, SECTION_LEAD, LIST_ITEM, CUT
    heading_level: int | None = None
    list_depth: int | None = None


class ScopeStack:
    def __init__(self):
        self.stack: list = []
        self.candidates: list = []   # (parent, child)
        self.node_parents: dict = {}

    def current_parent(self) -> str | None:
        """Nearest enclosing node. Below a CUT only a typed heading outside any list shows (EC2)."""
        cut = False
        for fr in reversed(self.stack):
            if fr.kind == "CUT":
                cut = True
            elif not cut or fr.kind == "HEADING":
                return fr.node_id
        return None

    def _link(self, node_id: str):
        parent = self.current_parent()
        if parent:
            self.node_parents[node_id] = parent
            self.candidates.append((parent, node_id))

    def _pop_depth(self, depth: int):
        while self.stack and self.stack[-1].list_depth is not None and self.stack[-1].list_depth >= depth:
            self.stack.pop()

    def on_heading(self, level: int, node_id: str | None):
        while self.stack:
            top = self.stack[-1]
            if top.kind == "HEADING" and top.heading_level >= level:
                self.stack.pop()
            elif top.kind in ("SECTION_LEAD", "LIST_ITEM"):
                self.stack.pop()
            else:
                break
        if node_id:
            self._link(node_id)
            self.stack.append(Frame(node_id, "HEADING", heading_level=level))

    def on_paragraph_node(self, node_id: str, list_depth: int | None):
        if list_depth is None:
            while self.stack and self.stack[-1].kind in ("SECTION_LEAD", "LIST_ITEM"):
                self.stack.pop()
        else:
            while (self.stack and self.stack[-1].kind == "SECTION_LEAD"
                   and self.stack[-1].list_depth == list_depth):
                self.stack.pop()
        self._link(node_id)
        self.stack.append(Frame(node_id, "SECTION_LEAD", list_depth=list_depth))

    def on_enter_list_item(self, depth: int, node_id: str | None, cut: bool):
        self._pop_depth(depth)
        if node_id:
            self._link(node_id)
            self.stack.append(Frame(node_id, "LIST_ITEM", list_depth=depth))
        elif cut:
            self.stack.append(Frame(None, "CUT", list_depth=depth))

    def on_untyped_heading_in_item(self, depth: int):
        self.stack.append(Frame(None, "CUT", list_depth=depth))

    def on_exit_list(self, depth: int):
        self._pop_depth(depth)


# ---------------------------------------------------------------------------
# Per-file walk
# ---------------------------------------------------------------------------


@dataclass
class NodeRec:
    id: str
    type: str
    topic: str
    qualifier: str | None
    aliases: list
    line: int
    file: str
    parent: str | None = None
    metadata: dict = field(default_factory=dict)  # S18 [metadata-grammar] [node metadata]


@dataclass
class CiteRec:
    file: str
    line: int
    source: str | None
    path: str | None
    target: str
    relation: str | None
    is_f6: bool = False


@dataclass
class FileResult:
    nodes: list = field(default_factory=list)
    cites: list = field(default_factory=list)
    candidates: list = field(default_factory=list)
    node_parents: dict = field(default_factory=dict)


def walk_file(path: str, text: str, md: MarkdownIt, types) -> FileResult:  # noqa: C901
    text = blank_frontmatter(text)
    src_lines = text.split("\n")
    env: dict = {}  # the link reference definitions, for edge_lines [inert-inline-lines]
    tokens = md.parse(text, env)
    res = FileResult()
    scope = ScopeStack()
    container: list = []   # "blockquote" / "list_item" / "bullet_list" / "ordered_list"

    def list_depth_now() -> int:
        return sum(1 for c in container if c == "list_item")

    def bq_depth_now() -> int:
        return sum(1 for c in container if c == "blockquote")

    def declare(header: Header, line: int) -> str:
        nid = canonical_id(header.type, header.topic)
        res.nodes.append(NodeRec(nid, header.type, header.topic, header.qualifier,
                                 header.aliases, line, path))
        return nid

    def block_inline(i: int):
        """(inline token, header) of the paragraph/heading opened at tokens[i]."""
        inl = tokens[i + 1] if i + 1 < len(tokens) and tokens[i + 1].type == "inline" else None
        if inl is None:
            return None, None
        return inl, parse_header(inl.children or [], types)

    def process_content(inl, source_line: int, is_paragraph: bool):
        """Citations (F4/F5) and F6 lines of one block; the scope is already updated."""
        source = scope.current_parent()
        # S18 [metadata-grammar] item 3: a citation on a valid F7 line is value text: no edge,
        # no ref. [node metadata]
        meta_found = []
        if is_paragraph and container and container[-1] == "blockquote":
            meta_found = list(edge_lines(inl.content, source_line, src_lines,
                                         bq_depth_now(), md, env, meta=True))
        meta_at = {m[0] for m in meta_found}
        for cit in scan_citations(inl.children or [], source_line, inl.content):
            if cit.line in meta_at:
                continue
            res.cites.append(CiteRec(path, cit.line, source, cit.path, cit.target, cit.relation))
        if is_paragraph and container and container[-1] == "blockquote":  # S7: a paragraph in a blockquote
            for line, rel, fpath, tid in edge_lines(inl.content, source_line, src_lines, bq_depth_now(), md, env):
                res.cites.append(CiteRec(path, line, source, fpath, tid, rel, True))
            # S18 [metadata-grammar]: F7 lines set metadata on the F6-source node; first value
            # of a key is kept; no source node: nothing is set. [node metadata]
            if source is not None:
                owner = next(n for n in res.nodes if n.id == source)
                for _l, key, val in meta_found:
                    owner.metadata.setdefault(key, val)

    i = 0
    while i < len(tokens):
        t = tokens[i]
        ty = t.type
        if ty == "blockquote_open":
            container.append("blockquote")
        elif ty == "blockquote_close":
            container.pop()
        elif ty in ("bullet_list_open", "ordered_list_open"):
            container.append(ty[:-5])
        elif ty in ("bullet_list_close", "ordered_list_close"):
            container.pop()
            scope.on_exit_list(list_depth_now() + 1)
        elif ty == "list_item_open":
            container.append("list_item")
            depth = list_depth_now()
            first = tokens[i + 1] if i + 1 < len(tokens) else None
            node_id, cut = None, False
            if first is not None and first.type in ("paragraph_open", "heading_open"):
                inl, header = block_inline(i + 1)
                if header:
                    assert first.map is not None  # block tokens always carry a map
                    node_id = declare(header, first.map[0] + 1)
                elif first.type == "heading_open":
                    cut = True  # EC2: an untyped heading in an item severs scope
            scope.on_enter_list_item(depth, node_id, cut)
            if node_id:
                # S8 list-item rule 2: the item's own declaration; its block adds no scope
                tokens[i + 1].meta = {"item_decl": True}
        elif ty == "list_item_close":
            scope.on_exit_list(list_depth_now())
            container.pop()
        elif ty in ("paragraph_open", "heading_open"):
            inl, header = block_inline(i)
            if inl is not None:
                assert t.map is not None  # block tokens always carry a map
                line = t.map[0] + 1
                in_list = list_depth_now()
                already = bool(t.meta.get("item_decl"))
                if not already:
                    if ty == "heading_open" and not in_list:
                        node_id = declare(header, line) if header else None
                        scope.on_heading(int(t.tag[1]), node_id)
                    elif header:
                        scope.on_paragraph_node(declare(header, line), in_list or None)
                    elif ty == "heading_open":
                        scope.on_untyped_heading_in_item(in_list)
                process_content(inl, line, ty == "paragraph_open")
        i += 1

    res.candidates = scope.candidates
    res.node_parents = scope.node_parents
    return res


# ---------------------------------------------------------------------------
# S13 [containment-precedence]
# ---------------------------------------------------------------------------


def containment_relation(rules: list, parent_type: str, child_type: str) -> str:
    best, best_prio = "contains", 5
    for rule in rules:
        p, c = rule.get("parent"), rule.get("child")
        if p == parent_type and c == child_type:
            prio = 1
        elif p == parent_type and c == "*":
            prio = 2
        elif p == "*" and c == child_type:
            prio = 3
        elif p == "*" and c == "*":
            prio = 4
        else:
            continue
        if prio < best_prio:  # the first of equal priority wins
            best, best_prio = rule["relation"], prio
    return best


# ---------------------------------------------------------------------------
# Cycles (section 7: Tarjan SCC)
# ---------------------------------------------------------------------------


def cyclic_components(edges) -> int:
    adj: dict = {}
    selfloops = set()
    for s, t in edges:
        adj.setdefault(s, []).append(t)
        adj.setdefault(t, [])
        if s == t:
            selfloops.add(s)
    index, low, on, stack, counter, count = {}, {}, set(), [], [0], 0
    for root in adj:
        if root in index:
            continue
        work = [(root, iter(adj[root]))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(adj[w])))
                    advanced = True
                    break
                elif w in on:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1 or comp[0] in selfloops:
                    count += 1
    return count


# ---------------------------------------------------------------------------
# Section 7: what one finding is [conformance-triage-5, D-5]
# ---------------------------------------------------------------------------


def _add_findings(out: dict, cite, found: list, bound: bool, triple: tuple, ref_key: str) -> None:
    """Key each finding by the problem it stands for; one finding per key."""
    for code in found:
        if code == "E_AMBIGUOUS_TARGET":
            if cite.is_f6 and cite.source is None:
                continue  # an F6 orphan edge's target is not checked for it
            key: tuple = ("ambiguous", cite.target)
        elif bound:  # the file check of a target that binds
            key = (("f6-file", triple[1], cite.path, cite.source, cite.file if cite.source is None else None)
                   if cite.is_f6
                   else ("file", triple[1], cite.path, cite.file, cite.source, cite.line))
        elif cite.relation is not None:
            key = ("edge", triple, code)  # one per distinct edge and code
        else:
            key = ("ref", ref_key)  # untyped, workspace mode: one per target as written
        out.setdefault(key, code)


def _norm_path(path: str) -> str:
    """`.` segments and repeated `/` dropped; `..` kept (EC6: not resolved)."""
    parts = path.split("/")
    return "/".join(seg for i, seg in enumerate(parts) if seg != "." and (seg != "" or i == 0))


# ---------------------------------------------------------------------------
# parse
# ---------------------------------------------------------------------------


def parse(files: dict, packaged_config: dict, config: dict | None) -> dict:  # noqa: C901
    cfg = merge_config(packaged_config, config)
    types = set(cfg.get("types", []))
    md = make_markdown()

    results = {p: walk_file(p, text, md, types) for p, text in files.items()}
    workspace = len(files) > 1

    # FR2 [id-collision], S3 [alias-resolution]: collisions are fatal
    nodes: dict = {}
    for res in results.values():
        for n in res.nodes:
            if n.id in nodes:
                return {"fatal": "E_DUPLICATE_NODE_ID"}
            nodes[n.id] = n
    alias_index: dict = {}
    for n in nodes.values():
        for a in n.aliases:
            if a in nodes and nodes[a] is not n:
                return {"fatal": "E_DUPLICATE_NODE_ID"}
            alias_index.setdefault(a, []).append(n)
    for res in results.values():
        for child, parent in res.node_parents.items():
            nodes[child].parent = parent

    # EC5/EC6/FR2: bind every citation target
    refs: dict = {}
    explicit: list = []            # (source, target, relation)
    explicit_pairs = set()
    findings: list = []
    normed = {p: _norm_path(p) for p in files}

    def named_files(part: str) -> set:
        """EC6: the files a file part names: path equal to it or ending in `/` and it. [D-6]"""
        want = _norm_path(part)
        return {p for p, n in normed.items() if n == want or n.endswith("/" + want)}

    def bind(cite: CiteRec):
        """-> (edge target, ref key, findings); the findings of one citation target."""
        tid = cite.target
        node, ambiguous = None, False
        if tid in nodes:
            node = nodes[tid]
        elif tid in alias_index:
            if len(alias_index[tid]) == 1:
                node = alias_index[tid][0]
            else:
                ambiguous = True
        written = (cite.path + "#" + tid) if cite.path else tid
        # Section 7: an untyped citation of an *undeclared* target is checked in workspace
        # mode only. A target that binds is checked against its file part in every mode
        # (EC6, T-18: the file is checked, never used to find the node). [step 8 fix R1]
        checked = cite.relation is not None or workspace
        found = []
        if cite.path:
            named = named_files(cite.path)
            if node is not None:
                if not named:
                    found.append("E_FILE_NOT_FOUND")
                elif node.file not in named:
                    found.append("E_PROVENANCE_MISMATCH")
            elif not named:
                if checked and not ambiguous:  # an ambiguous target's file part is not checked
                    found.append("E_FILE_NOT_FOUND")
            elif not ambiguous and checked:
                found.append("E_TARGET_NOT_FOUND_IN_FILE")
        elif node is None and not ambiguous and checked:
            found.append("E_TARGET_NOT_FOUND")
        if ambiguous:
            found.append("E_AMBIGUOUS_TARGET")
            # binds to no node: the edge keeps the bare ID, the ref the target as
            # written, file included (S16, T-12). [step 8 fix R3]
            return tid, written, found, False
        if node is not None:
            return node.id, node.id, found, True
        return tid, written, found, False

    unit_findings: dict = {}  # section 7, what one finding is: key -> code
    for res in results.values():
        for cite in res.cites:
            edge_target, ref_key, found, bound = bind(cite)
            triple = (cite.source, edge_target, cite.relation)
            if cite.relation is not None:
                explicit.append(triple)
                if cite.source is None:
                    # EC1: an orphan edge is reported as such, not as a dangling edge: an
                    # unbound target gives none of the not-found codes, E_FILE_NOT_FOUND
                    # included (EC6 names it the not-found code of a missing file). A bound
                    # target is still checked against its file part. [step 8 fix R4]
                    if not bound:
                        found = [c for c in found if c not in
                                 ("E_TARGET_NOT_FOUND", "E_TARGET_NOT_FOUND_IN_FILE", "E_FILE_NOT_FOUND")]
                    # one E_ORPHAN_EDGE per distinct edge (edges are a set). [step 8 fix R2]
                    unit_findings.setdefault(("orphan", triple), "E_ORPHAN_EDGE")
                else:
                    explicit_pairs.add((cite.source, edge_target))
                    explicit_pairs.add((edge_target, cite.source))
            _add_findings(unit_findings, cite, found, bound, triple, ref_key)
            if not cite.is_f6:
                refs.setdefault(ref_key, []).append([cite.line, cite.source])
    findings.extend(unit_findings.values())

    # S9 [supersession], S13: containment candidates commit unless an explicit edge pairs them
    edge_set = set(explicit)
    for res in results.values():
        for parent, child in res.candidates:
            if (parent, child) in explicit_pairs:
                continue
            rel = containment_relation(cfg.get("containment_defaults", []),
                                       nodes[parent].type, nodes[child].type)
            edge_set.add((parent, child, rel))

    # section 7: structural findings
    touched = set()
    for s, t, _ in edge_set:
        touched.add(s)
        touched.add(t)
    findings += ["E_ORPHAN_NODE"] * sum(1 for nid in nodes if nid not in touched)
    # S17 [causal-acyclicity]: only causal edges form the subgraph; a relation that
    # `relation_classes` does not name is causal. [relation classes]
    classes = cfg.get("relation_classes") or {}
    findings += ["E_CYCLE"] * cyclic_components(
        {(s, t) for s, t, r in edge_set if s is not None and classes.get(r) != "flow"})

    return {
        "nodes": {nid: {"type": n.type, "topic": n.topic, "qualifier": n.qualifier,
                        "aliases": list(n.aliases), "parent": n.parent,
                        "metadata": dict(n.metadata), "line": n.line}  # [node metadata]
                  for nid, n in nodes.items()},
        "edges": [list(e) for e in edge_set],
        "refs": refs,
        "check": findings,
    }
