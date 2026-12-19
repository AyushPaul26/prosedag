"""Markdown parser — implements parse(doc_path, config=None) -> GraphIR.

Implements the ProseDAG embedded DAG CommonMark specification:
- F1 [node-declaration] & F2 [qualified-declaration]: Node declarations (**Type (Topic):** and **Type [Qual] (Topic):**)
- F3 [containment-edge]: Lexical containment inferred via ScopeStack with candidate buffering
- F4 [untyped-citation]: Soft untyped citations ([-> @target])
- F5 [typed-citation]: Typed citations ([-> @target (rel)])
- F6 [cross-boundary-edge]: Cross-boundary edge blockquotes (> [edge: rel] -> target)
- F8 [ref-citation]: Reference citations, a ref and no edge ([ref: @target])

Depends on: markdown-it-py (pip install markdown-it-py)
Contract  : expose a single top-level parse() function; no other public API.
"""

from __future__ import annotations

import copy
import errno
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

try:
    from markdown_it import MarkdownIt
    from markdown_it.parser_inline import ParserInline
    from markdown_it.rules_inline import StateInline, image
    from markdown_it.token import Token
except ImportError:
    print("Error: pip install markdown-it-py", file=sys.stderr)
    sys.exit(1)

from prosedag.ir import (
    DuplicateNodeError,
    GraphIR,
    NodeAttr,
    _split_target,
    check_alias_collisions,
)

# ---------------------------------------------------------------------------
# Specification-Compliant Configuration Defaults (S11 [config-contract])
# ---------------------------------------------------------------------------

# The same data as the packaged graph_config.json (a test
# compares them). A config file or dict is overlaid on it, so a key it omits takes
# the packaged value; it is also the last resort when no config file loads.
_BUNDLED_DEFAULTS: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "types": [
        "Goal",
        "Claim",
        "Decision",
        "Risk",
        "Constraint",
        "Evidence",
        "Requirement",
        "Sub-question",
        "Argument",
        "Scope",
        "Closure",
        "Mitigation",
        "Invariant",
    ],
    "qualifiers": {
        "Sub-question": ["Empirical", "Formal", "Conceptual", "Derivable", "Design"],
        "Requirement": ["Derivable", "Functional", "Non-Functional"],
    },
    "relations": [
        "supports",
        "refutes",
        "depends_on",
        "implements",
        "mitigates",
        "threatens",
        "satisfies",
        "resolves",
        "qualifies",
        "contains",
        "constrains",
        "defended_by",
        "supported_by",
        "realized_by",
        "threatened_by",
        "constrained_by",
        "mitigated_by",
        "probed_by",
        "implemented_by",
        "qualified_by",
    ],
    "containment_defaults": [
        {"parent": "Goal", "child": "Decision", "relation": "realized_by"},
        {"parent": "Goal", "child": "Claim", "relation": "supported_by"},
        {"parent": "Decision", "child": "Risk", "relation": "threatened_by"},
        {"parent": "Decision", "child": "Evidence", "relation": "supported_by"},
        {"parent": "Decision", "child": "Constraint", "relation": "constrained_by"},
        {"parent": "Decision", "child": "Mitigation", "relation": "mitigated_by"},
        {"parent": "Claim", "child": "Evidence", "relation": "supported_by"},
        {"parent": "Claim", "child": "Argument", "relation": "supported_by"},
        {"parent": "Risk", "child": "Mitigation", "relation": "mitigated_by"},
        {"parent": "*", "child": "Sub-question", "relation": "probed_by"},
        {"parent": "*", "child": "Scope", "relation": "qualified_by"},
        {"parent": "*", "child": "Closure", "relation": "defended_by"},
        {"parent": "*", "child": "*", "relation": "contains"},
    ],
}


class ConfigError(ValueError):
    """A config is invalid, or an explicitly named config file is missing."""


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def _is_qualifier_map(value: Any) -> bool:
    return isinstance(value, dict) and all(_is_str_list(q) for q in value.values())


def _is_containment_list(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(rule, dict)
        and all(isinstance(rule.get(k), str) for k in ("parent", "child", "relation"))
        for rule in value
    )


def _is_class_map(value: Any) -> bool:
    return isinstance(value, dict) and all(v in ("causal", "flow") for v in value.values())


# The `kind` names of a metadata value spec (S11 [config-contract], S19 [metadata-policy]).
_METADATA_KINDS = ("string", "integer", "number", "boolean", "date")


def _is_metadata_spec(spec: Any) -> bool:
    """A value spec: {}, {"values": [strings]} or {"kind": k} with k a metadata kind."""
    if not isinstance(spec, dict):
        return False
    if not spec:
        return True
    if set(spec) == {"values"}:
        return _is_str_list(spec["values"])
    return set(spec) == {"kind"} and spec["kind"] in _METADATA_KINDS


def _is_metadata_map(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(entry, dict) and all(_is_metadata_spec(spec) for spec in entry.values())
        for entry in value.values()
    )


# S11 [config-contract] keys: (expected shape, check). Unknown keys are ignored.
_CONFIG_KEY_SHAPES: dict[str, tuple[str, Callable[[Any], bool]]] = {
    "$schema": ("a string", lambda v: isinstance(v, str)),
    "types": ("a list of strings", _is_str_list),
    "qualifiers": ("an object mapping a type to a list of strings", _is_qualifier_map),
    "relations": ("a list of strings", _is_str_list),
    "containment_defaults": (
        "a list of objects with string 'parent', 'child' and 'relation'",
        _is_containment_list,
    ),
    "relation_classes": (
        "an object mapping a relation to 'causal' or 'flow'",
        _is_class_map,
    ),
    "metadata": (
        "an object mapping a type (or '*') to an object mapping a key to a value spec: "
        "{}, {\"values\": [strings]} or {\"kind\": one of "
        + ", ".join(_METADATA_KINDS)
        + "}",
        _is_metadata_map,
    ),
}


# The deepest nesting of objects and arrays a config may hold (the top-level object
# is level 1). A fixed limit, so up to about 780 caller frames whether a config loads
# does not depend on the caller's stack depth; on Python 3.10, for a value
# nested through a tuple (library only: JSON has no tuples), up to about
# 680 caller frames, as copying a tuple there takes an extra frame per level. Past
# those bounds, reading or copying a value this deep reaches the recursion limit, and
# the config is rejected with a ConfigError whose text depends on the Python version:
# 'a value is nested too deeply (maximum recursion depth exceeded...)', and on 3.10,
# from about 890 frames,
# 'maximum recursion depth exceeded while decoding a JSON object' (or array) instead.
# From about 990 frames a raw RecursionError escapes for any config, a flat {} too.
_CONFIG_MAX_DEPTH = 100


def _nested_too_deeply(value: Any) -> bool:
    """True when *value* nests objects and arrays more than _CONFIG_MAX_DEPTH levels.

    A walk by levels: level 1 is *value*, each next level the distinct dicts, lists
    and tuples the current level holds; a tuple is entered as a list is.
    The walk enters dicts, lists and tuples only: a cycle through
    any other container (a collections.deque, a custom class) is not walked and loads as
    it is. A shared value counts at its deepest path whatever the key
    order, and costs one pass per level; a cycle never empties a level, so it is too
    deep.
    """
    level = [value]
    for _ in range(_CONFIG_MAX_DEPTH):
        below: dict[int, Any] = {}
        for item in level:
            children = item.values() if isinstance(item, dict) else item
            below.update((id(c), c) for c in children if isinstance(c, (dict, list, tuple)))
        level = list(below.values())
    return bool(level)


def _validate_config(raw: Any, origin: str) -> dict[str, Any]:
    """*raw* if it is a S11 [config-contract] object, else ConfigError naming *origin*."""
    if not isinstance(raw, dict):
        raise ConfigError(
            f"invalid {origin}: top level must be an object, not {type(raw).__name__}"
        )
    for key, (shape, check) in _CONFIG_KEY_SHAPES.items():
        if key in raw and not check(raw[key]):
            raise ConfigError(f"invalid {origin}: '{key}' must be {shape}")
    if _nested_too_deeply(raw):
        raise ConfigError(
            f"invalid {origin}: a value is nested too deeply "
            f"(more than {_CONFIG_MAX_DEPTH} levels of objects and arrays)"
        )
    return raw


class _LoadedConfig(dict):
    """A config load_config returned: already validated and merged, so while its
    mark is set parse, lint and lint_text use it as it is, with no second validation
    or copy.

    Only load_config sets the mark, through _marked_config:
    __init__ leaves it unset, and clears it when it runs again, so type(c)(c), a copy
    or a pickle at any protocol is unmarked, and the next parse, lint or lint_text
    validates it; a copy or a pickle keeps every other attribute in the instance's
    __dict__, and loses a subclass's __slots__ attributes. Every top-level mutator clears it before it calls dict's method,
    which may apply part of a change and then raise.
    dict(c), c.copy() and c | x are plain dicts, and c.fromkeys(...) raises
    TypeError, as cls() takes the merged mapping.
    """

    _validated = False  # the mark; only _marked_config sets it

    def __init__(self, merged: dict[str, Any]) -> None:
        self._validated = False  # also when it runs again on an existing object
        super().__init__(merged)

    def __getstate__(self) -> dict[str, Any]:
        # The instance attributes less the mark. A copy applies the state before the
        # items and a pickle after them, and protocols 0 and 1 rebuild the items with
        # dict.__init__, not __setitem__: the state never carries the mark, so a copy or
        # a pickle is unmarked at every protocol.
        return {k: v for k, v in vars(self).items() if k != "_validated"}

    # Each mutator takes self positional-only and passes every other argument on
    # unchanged, so it takes what dict's method takes and raises what it raises, the
    # text naming _LoadedConfig.

    def __setitem__(self, /, *args: Any, **kwargs: Any) -> None:
        self._validated = False
        super().__setitem__(*args, **kwargs)

    def __delitem__(self, /, *args: Any, **kwargs: Any) -> None:
        self._validated = False
        super().__delitem__(*args, **kwargs)

    def pop(self, /, *args: Any, **kwargs: Any) -> Any:
        self._validated = False
        return super().pop(*args, **kwargs)

    def popitem(self, /, *args: Any, **kwargs: Any) -> Any:
        self._validated = False
        return super().popitem(*args, **kwargs)

    def clear(self, /, *args: Any, **kwargs: Any) -> None:
        self._validated = False
        super().clear(*args, **kwargs)

    def update(self, /, *args: Any, **kwargs: Any) -> None:
        self._validated = False
        super().update(*args, **kwargs)

    def setdefault(self, /, *args: Any, **kwargs: Any) -> Any:
        self._validated = False
        return super().setdefault(*args, **kwargs)

    def __ior__(self, /, *args: Any, **kwargs: Any) -> Any:  # type: ignore[misc]  # also takes pairs, as dict's
        self._validated = False
        return super().__ior__(*args, **kwargs)


def _marked_config(merged: dict[str, Any]) -> _LoadedConfig:
    """_LoadedConfig(*merged*) with the mark set: how load_config makes each result,
    and the only code that sets the mark."""
    config = _LoadedConfig(merged)
    config._validated = True
    return config


def _config_in_use(config: str | dict | None) -> dict[str, Any]:
    """*config* while load_config's mark on it is set, else load_config(config): a new
    result, so a changed config is merged and validated again at every call."""
    if isinstance(config, _LoadedConfig) and config._validated:
        return config
    return load_config(config)


# Every failure to decode or parse a config file that was read: an invalid
# config file. ValueError covers UnicodeDecodeError, JSONDecodeError and the int-digits
# limit of json.loads; RecursionError is a deeply nested document. An OSError is a
# file that cannot be read.
_CONFIG_READ_ERRORS = (ValueError, RecursionError)


def load_config(source: str | dict | None = None) -> dict[str, Any]:
    """Load config with cwd-first discovery.

    An explicit *source* path must exist and parse, and a config file or dict
    must have the S11 [config-contract] shape, else ConfigError. Only discovery
    (no path given) warns and falls back to the next candidate, and only on a
    ConfigError: any other error is a bug and propagates.

    The result is a mutable dict. parse, lint and lint_text use it as it is while
    unchanged; a top-level change (c["types"] = [...], del, pop, update and the like)
    is validated again at the next use. A nested change such as c["types"].append(1)
    is not checked, so do not make one.
    """
    if isinstance(source, dict):
        return _merge_file_config(source, "config")  # same merge as a file, qualifiers deep

    if source is not None:
        path = _explicit_config_path(source)
        return _merge_file_config(_read_config_file(path), f"config file '{path}'")

    candidates = [
        Path("graph_config.json"),
        Path(__file__).parent / "graph_config.json",
    ]
    for p in candidates:
        # A candidate the OS cannot inspect warns as one that cannot be read, on every
        # Python; a missing one or a directory is skipped.
        try:
            found = _config_stat(p)
        except ConfigError as e:
            print(f"Warning: {p}: {e}", file=sys.stderr)
            continue
        if found is not None and stat.S_ISREG(found.st_mode):
            try:
                return _merge_file_config(_read_config_file(p), f"config file '{p}'")
            except ConfigError as e:
                print(f"Warning: {p}: {e}", file=sys.stderr)
    return _marked_config(copy.deepcopy(_BUNDLED_DEFAULTS))


def _read_config_file(path: Path) -> Any:
    """The JSON value in *path*, else ConfigError: 'cannot be read' for an OSError, the
    text _explicit_config_path gives, and 'invalid config file' for
    a file read but not decoded or parsed."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise ConfigError(f"config file cannot be read: '{path}': {e.strerror or e}") from e
    except _CONFIG_READ_ERRORS as e:
        raise ConfigError(f"invalid config file '{path}': {e}") from e


# The POSIX errnos Path.exists() reads as missing on Python 3.12. 3.12 also ignores the
# Windows error codes 21, 123 and 1921, which are not checked here, so on Windows such a
# path (an invalid name, winerror 123) is one that cannot be read, not a missing one.
# From 3.14 it reads every OSError so, hence _stat_found.
_MISSING_PATH_ERRNOS = frozenset({errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP})


def _stat_found(path: Path) -> os.stat_result | None:
    """path.stat(), following links; None on an errno Python 3.12's Path.exists() reads
    as missing, its POSIX errnos only, the Windows error codes it also ignores not
    checked, and None on a path holding an embedded NUL or a name the filesystem
    encoding cannot encode (the ValueError), for which Path.exists() is False too.
    Any other OSError propagates: the path may exist but cannot be inspected."""
    try:
        return path.stat()
    except OSError as e:
        if e.errno in _MISSING_PATH_ERRNOS:
            return None
        raise
    except ValueError:  # an embedded NUL, or a name the filesystem encoding rejects
        return None


def _config_stat(path: Path) -> os.stat_result | None:
    """_stat_found(*path*) for a config path; a path the OS cannot inspect is a
    ConfigError with the text of a file that cannot be read."""
    try:
        return _stat_found(path)
    except OSError as e:  # e.g. a name too long, a cwd that cannot be searched
        raise ConfigError(f"config file cannot be read: '{path}': {e.strerror or e}") from e


def _explicit_config_path(source: str) -> Path:
    """The explicit config path *source* as a file Path, else ConfigError."""
    if not source:
        raise ConfigError("config file path is empty: ''")
    path = Path(source)
    found = _config_stat(path)
    if found is not None and stat.S_ISDIR(found.st_mode):
        raise ConfigError(f"config path is a directory, not a file: '{path}'")
    if found is None or not stat.S_ISREG(found.st_mode):
        raise ConfigError(f"config file not found: '{path}'")
    return path


def _merge_file_config(raw: Any, origin: str) -> dict[str, Any]:
    """Overlay a validated config (from *origin*) on _BUNDLED_DEFAULTS, the
    packaged config's data.

    The result shares no list or dict with the defaults or with *raw*.
    A value nested too deeply to copy is a ConfigError, as _validate_config
    already reports one nested beyond _CONFIG_MAX_DEPTH.
    """
    user = _validate_config(raw, origin)
    merged = {**_BUNDLED_DEFAULTS, **user}
    if "relations" not in user:
        # A config that omits 'relations' has an open
        # vocabulary; the bundled list is never merged into a user config.
        del merged["relations"]
    if "qualifiers" in user:
        merged["qualifiers"] = {
            **_BUNDLED_DEFAULTS.get("qualifiers", {}),
            **user["qualifiers"],
        }
    if "metadata" in user:
        merged["metadata"] = {
            **_BUNDLED_DEFAULTS.get("metadata", {}),
            **user["metadata"],
        }
    try:
        return _marked_config(copy.deepcopy(merged))
    except RecursionError as e:
        raise ConfigError(f"invalid {origin}: a value is nested too deeply ({e})") from e


# ---------------------------------------------------------------------------
# Canonical ID Construction & Slugification (S1 [canonical-id])
# ---------------------------------------------------------------------------


def _slugify(text: str) -> str:
    """NFKC → lowercase ASCII → non-alnum to hyphen."""
    raw = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[^a-z0-9]+", "-", raw).strip("-")


def slugify_capped(text: str, max_len: int = 64) -> str:
    """Strict implementation of ProseDAG S1 [canonical-id] slugify-capped."""
    raw_normalized = unicodedata.normalize("NFKC", text)
    s = raw_normalized.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")

    if not s:
        digest = hashlib.sha256(raw_normalized.encode("utf-8")).hexdigest()[:8]
        return f"u-{digest}"

    if len(s) <= max_len:
        return s

    prefix = s[:max_len]
    last_hyphen = prefix.rfind("-")
    if last_hyphen >= max_len // 2:
        return prefix[:last_hyphen].rstrip("-")
    return prefix.rstrip("-")


def make_canonical_id(type_name: str, topic: str) -> str:
    return f"@{_slugify(type_name)}:{slugify_capped(topic, 64)}"


# ---------------------------------------------------------------------------
# Containment Precedence Resolver (S13 [containment-precedence])
# ---------------------------------------------------------------------------


def resolve_containment_relation(
    parent_type: str | None,
    child_type: str,
    containment_rules: list[dict[str, str]],
) -> str:
    """4-tier precedence: specific → child-wildcard → parent-wildcard → global."""
    if parent_type:
        for rule in containment_rules:
            if rule.get("parent") == parent_type and rule.get("child") == child_type:
                return rule["relation"]
        for rule in containment_rules:
            if rule.get("parent") == parent_type and rule.get("child") == "*":
                return rule["relation"]
    for rule in containment_rules:
        if rule.get("parent") == "*" and rule.get("child") == child_type:
            return rule["relation"]
    for rule in containment_rules:
        if rule.get("parent") == "*" and rule.get("child") == "*":
            return rule["relation"]
    return "contains"


# ---------------------------------------------------------------------------
# ScopeStack State Machine & Supersession Buffering (S8 [scope-stack], S9 [supersession])
# ---------------------------------------------------------------------------


@dataclass
class _StackFrame:
    node_id: str
    scope_type: str  # 'HEADING', 'SECTION_LEAD', 'LIST_ITEM', or 'CUT'
    node_type: str = ""
    heading_level: int | None = None
    list_depth: int | None = None


@dataclass
class _Candidate:
    parent_id: str
    child_id: str
    relation: str
    line: int


class _ScopeStack:
    def __init__(self, containment_rules: list[dict[str, str]]) -> None:
        self.containment_rules = containment_rules
        self.stack: list[_StackFrame] = []
        self.pending: list[_Candidate] = []
        self.explicit_pairs: set[tuple[str, str]] = set()
        self.node_parents: dict[str, str] = {}

    def current_parent(self) -> _StackFrame | None:
        """The innermost open frame. Below a CUT frame only heading frames count:
        the list-item and lead frames under it stay hidden
        until the CUT's item closes.
        """
        if not self.stack or self.stack[-1].scope_type != "CUT":
            return self.stack[-1] if self.stack else None
        for frame in reversed(self.stack):
            if frame.scope_type == "HEADING":
                return frame
        return None

    def current_source_node(self) -> str | None:
        """The enclosing node, if any (EC2 [nested-typed-citation]).

        No fallback to the last declared node: a closed list item never encloses
        a later citation, so with an empty stack the source is the root.
        """
        parent = self.current_parent()
        return parent.node_id if parent else None

    def record_explicit_edge(self, source: str, target: str) -> None:
        self.explicit_pairs.add((source, target))
        self.explicit_pairs.add((target, source))

    def _attach(self, node_id: str, node_type: str, line: int) -> None:
        """Buffer the containment candidate from the current parent.

        Called after the caller has popped its frames, so the relation uses the
        parent the node really gets, not the previous sibling's type.
        """
        parent = self.current_parent()
        if parent is None:
            return
        self.node_parents[node_id] = parent.node_id
        rel = resolve_containment_relation(
            parent.node_type, node_type, self.containment_rules
        )
        self.pending.append(_Candidate(parent.node_id, node_id, rel, line))

    def on_heading(
        self,
        level: int,
        node_id: str | None,
        node_type: str | None,
        line: int,
    ) -> None:
        while self.stack:
            top = self.stack[-1]
            if (
                top.scope_type == "HEADING"
                and top.heading_level is not None
                and top.heading_level >= level
            ):
                self.stack.pop()
            elif top.scope_type in ("SECTION_LEAD", "LIST_ITEM"):
                self.stack.pop()
            else:
                break
        if node_id:
            self._attach(node_id, node_type or "", line)
            self.stack.append(
                _StackFrame(
                    node_id, "HEADING", node_type=node_type or "", heading_level=level
                )
            )

    def on_untyped_heading_in_list(self, depth: int) -> None:
        """An untyped heading in a list item severs scope as at top level.

        It hides the open list-item and lead frames behind a CUT frame at the
        item's depth. Heading levels carry no scope inside a list (S8
        [scope-stack] rule 2), so an enclosing heading frame stays visible. The
        item's close pops the CUT, so the enclosing items and leads are open
        again for their later siblings and content.
        """
        self.stack.append(_StackFrame("", "CUT", list_depth=depth))

    def on_paragraph_node(
        self,
        node_id: str,
        node_type: str,
        line: int,
        list_depth: int | None = None,
    ) -> None:
        # list_depth: depth of the enclosing list item, None outside lists.
        if list_depth is None:
            while self.stack and self.stack[-1].scope_type in ("SECTION_LEAD", "LIST_ITEM"):
                self.stack.pop()
        else:
            # S8 [scope-stack] rule 3: inside an item, close only the earlier lead paragraphs
            # of that item. The item's own frame stays open.
            while (
                self.stack
                and self.stack[-1].scope_type == "SECTION_LEAD"
                and self.stack[-1].list_depth is not None
                and self.stack[-1].list_depth >= list_depth
            ):
                self.stack.pop()
        self._attach(node_id, node_type, line)
        self.stack.append(
            _StackFrame(node_id, "SECTION_LEAD", node_type=node_type, list_depth=list_depth)
        )

    def on_enter_list_item(
        self,
        depth: int,
        node_id: str | None,
        node_type: str | None,
        line: int,
    ) -> None:
        while (
            self.stack
            and self.stack[-1].scope_type == "LIST_ITEM"
            and self.stack[-1].list_depth is not None
            and self.stack[-1].list_depth >= depth
        ):
            self.stack.pop()
        if node_id:
            self._attach(node_id, node_type or "", line)
            self.stack.append(
                _StackFrame(
                    node_id, "LIST_ITEM", node_type=node_type or "", list_depth=depth
                )
            )

    def on_exit_list(self, depth: int) -> None:
        # S8 [scope-stack] rule 1: close only the frames opened at or below this depth. The
        # frames of an enclosing item stay open for its later siblings.
        while (
            self.stack
            and self.stack[-1].list_depth is not None
            and self.stack[-1].list_depth >= depth
        ):
            self.stack.pop()

    def on_document_end(self, ir: GraphIR) -> None:
        """Commit the containment candidates (S9 [supersession]).

        Nothing is committed earlier: a citation later in the document can still
        supersede a candidate, so the check runs once every citation is known.
        """
        for c in self.pending:
            edge = c.parent_id, c.child_id, c.relation
            if (c.parent_id, c.child_id) in self.explicit_pairs:
                ir._superseded_containment.append(edge)
            else:
                ir.edges.append(edge)
        self.pending = []


# ---------------------------------------------------------------------------
# AST Extraction Grammars (S4 [header-grammar], S6 [citation-grammar], S7 [edge-block-grammar])
# ---------------------------------------------------------------------------

_NODE_HEADER_PREFIX_RE = re.compile(
    r"^([A-Z][a-zA-Z0-9_-]*)"  # TypeName (S4 [header-grammar]): one letter is enough
    r"(?:[ \t]+\[([A-Za-z0-9_-]+(?:[ \t]+[A-Za-z0-9_-]+)*)\])?"
    r"[ \t]+\("
)
_ALIAS_RE = re.compile(r"@[A-Za-z0-9_.:-]+")
# A citation's opener: an arrow, '[->' or '[→', or the keyword '[ref:' (S6 [citation-grammar]).
_CITATION_OPEN_RE = re.compile(r"\[(?:->|→|ref:)")
# The path excludes NUL, which the inline prose stream writes for each inert part
# and escaped bracket, so such a path is no Target.
_TARGET_RE = re.compile(r"^(?:[^#\s\x00]+#)?@[A-Za-z0-9_.:-]+$")
# F6 [cross-boundary-edge] (S7 [edge-block-grammar]). CROSS_EDGE_RE is the one strict pattern for the form; the
# linter reaches it through CROSS_EDGE_RE. CROSS_EDGE_LINE_RE has the same
# arrow and relation, with the target left open, so the linter can still flag a
# path that has spaces (the strict pattern rejects it).
_EDGE_ARROW = r"(?:->|→)"
_EDGE_REL = r"\[edge:\s*([a-z][a-z0-9_-]*)\]"
CROSS_EDGE_RE = re.compile(
    rf"^{_EDGE_REL}\s*{_EDGE_ARROW}\s*"
    r"((?:[^#\s]+#)?@[A-Za-z0-9_.:-]+)\s*$"
)
CROSS_EDGE_LINE_RE = re.compile(rf"^{_EDGE_REL}\s*{_EDGE_ARROW}\s*(.+)$")
# F7 [metadata-line] (S18 [metadata-grammar]): the one strict pattern for the form, shared
# with the linter. Group 1 is the key, group 2 the value as written.
META_LINE_RE = re.compile(r"^\[meta:\s*([a-z][a-z0-9_-]*)\]\s*(\S(?:.*\S)?)\s*$")


_CLAUSE_REL_RE = re.compile(r"\(\s*([a-z][a-z0-9_-]*)\s*\)\s*$")
# A parenthesised RelationName anywhere in a list item of a '[ref:' bracket, and a
# list item that is a Target followed by one (S6 [citation-grammar], *No relation,
# no clause in `[ref:`*).
_REF_RELATION_RE = re.compile(r"\(\s*[a-z][a-z0-9_-]*\s*\)")
_TARGET_THEN_RELATION_RE = re.compile(
    r"^(?:[^#\s\x00]+#)?@[A-Za-z0-9_.:-]+\s*\(\s*[a-z][a-z0-9_-]*\s*\)$"
)
_ITEM_SEP_RE = re.compile(r"[,;]")


def _citation_openers(prose: str) -> Iterator[tuple[re.Match[str], int, int]]:
    """(opener, close, end) per citation opener ('[->', '[→' or '[ref:') in prose, in order.

    close is the ']' of the bracket the opener starts, or -1 when it starts none: a
    bracket runs from the last opener before its ']', so an opener with no ']' after
    it, or with a later opener first, starts none. end is
    where its text stops: the next opener, or the end of prose. One pass:
    each search starts where the last one stopped.
    """
    close = -1
    opener = _CITATION_OPEN_RE.search(prose)
    while opener is not None:
        if close < opener.end():
            close = prose.find("]", opener.end())
            if close < 0:
                close = len(prose)
        later = _CITATION_OPEN_RE.search(prose, opener.end(), close)
        if later is None and close < len(prose):
            yield opener, close, close
            later = _CITATION_OPEN_RE.search(prose, close + 1)
        else:
            yield opener, -1, later.start() if later else len(prose)
        opener = later


def _split_spans(
    prose: str, lo: int, hi: int, sep: re.Pattern[str] | None
) -> Iterator[tuple[int, int]]:
    """(start, end) of each non-empty, whitespace-stripped piece of prose[lo:hi] split on sep.

    sep None means one piece. str.isspace() is the set of characters '\\s' matches.
    """
    pos = lo
    while True:
        m = sep.search(prose, pos, hi) if sep is not None else None
        stop = m.start() if m is not None else hi
        a, b = pos, stop
        while a < b and prose[a].isspace():
            a += 1
        while b > a and prose[b - 1].isspace():
            b -= 1
        if b > a:
            yield a, b
        if m is None:
            return
        pos = m.end()


class _Bracket(NamedTuple):
    """One closed citation bracket of the prose stream: '[' at start, ']' at close."""

    start: int
    body: int
    close: int
    ref: bool


def _brackets(prose: str) -> Iterator[_Bracket]:
    """Each closed citation bracket: the last opener before a ']' up to it (S6 [citation-grammar]).

    A later opener inside an open bracket starts it over.
    """
    for opener, close, _ in _citation_openers(prose):
        if close >= 0:
            yield _Bracket(
                opener.start(), opener.end(), close, opener.group().endswith(":")
            )


def _is_target(text: str) -> bool:
    return _TARGET_RE.match(text) is not None


def _ref_read(prose: str, body: int, close: int) -> tuple[str, list[tuple[int, int]]]:
    """(kind, list item spans) of the '[ref:' bracket body prose[body:close] (S6 [citation-grammar], *No relation, no clause in `[ref:`*).

    kind is 'prose' (no valid target), 'malformed' (a valid target, and a relation or
    a ';' somewhere) or 'citation'. A valid target is a list item that is a Target,
    or a Target and a relation.
    """
    spans = list(_split_spans(prose, body, close, _ITEM_SEP_RE))
    items = [prose[a:b] for a, b in spans]
    if not any(_is_target(t) or _TARGET_THEN_RELATION_RE.match(t) for t in items):
        return "prose", spans
    if ";" in prose[body:close] or any(
        not _is_target(t) and _REF_RELATION_RE.search(t) for t in items
    ):
        return "malformed", spans
    return "citation", spans


def malformed_references(prose: str) -> list[tuple[int, int]]:
    """(start, end) per malformed reference citation: a '[ref:' bracket with a valid target and a relation or ';'.

    end is just past its ']'. The parser gives it no ref and no edge; the linter
    reports it (S6 [citation-grammar]).
    """
    return [
        (b.start, b.close + 1)
        for b in _brackets(prose)
        if b.ref and _ref_read(prose, b.body, b.close)[0] == "malformed"
    ]


# After an unclosed opener: CitationWs, then the text up to the first whitespace,
# ',', ';' or '('.
_UNCLOSED_TARGET_RE = re.compile(r"\s*([^\s,;(]*)")


def unclosed_citations(prose: str) -> list[tuple[int, int]]:
    """(start, end) per opener that starts no bracket but has a target after it.

    After the opener and CitationWs, the text up to the first whitespace, ',', ';',
    '(', the next opener or the end of prose must be a Target;
    end is where that target ends. The parser gives
    such an opener no edge and no ref; the linter reports it.
    """
    found: list[tuple[int, int]] = []
    for opener, close, end in _citation_openers(prose):
        if close >= 0:
            continue
        m = _UNCLOSED_TARGET_RE.match(prose, opener.end(), end)
        if m is not None and _is_target(m.group(1)):
            found.append((opener.start(), m.end()))
    return found


def citation_clauses(prose: str) -> list[tuple[str | None, list[str], int]]:
    """(relation or None, valid targets, citation start in prose) per clause of each citation.

    S6 [citation-grammar], EC3 [multi-target-citation]: ';' separates clauses,
    ',' separates the targets that share a clause's relation. A reference
    citation ('[ref:') is one clause with no relation; a malformed one or one with
    no valid target gives none. The linter reads
    relations through this too. The start indexes the
    lines of inline_prose_lines.
    """
    return [
        (rel, [t for t in items if _is_target(t)], start)
        for rel, items, start in _citation_list_items(prose)
    ]


def _arrow_clauses(
    prose: str, bracket: _Bracket
) -> Iterator[tuple[str | None, list[tuple[int, int]]]]:
    """(relation or None, list item spans) per clause of an arrow bracket.

    An empty clause is skipped and an empty list item is dropped;
    the other items are kept, targets or not. A clause that holds only a relation,
    after commas or not, keeps the relation's text as its one item, so the linter can
    quote it.
    """
    for a, b in _split_spans(prose, bracket.body, bracket.close, re.compile(";")):
        rm = _CLAUSE_REL_RE.search(prose, a, b)
        end = rm.start() if rm else b
        items = list(_split_spans(prose, a, end, re.compile(",")))
        if not items and rm:
            items = [(rm.start(), b)]
        yield (rm.group(1) if rm else None), items


def _citation_list_items(prose: str) -> Iterator[tuple[str | None, list[str], int]]:
    """(relation or None, list items, citation start) per clause of each citation.

    An arrow bracket gives one entry per clause; a reference citation one entry
    with no relation (its list items, targets or not). A reference bracket that is
    malformed or has no valid target gives none.
    """
    for bracket in _brackets(prose):
        if bracket.ref:
            kind, spans = _ref_read(prose, bracket.body, bracket.close)
            if kind == "citation":
                yield None, [prose[a:b] for a, b in spans], bracket.start
            continue
        for rel, spans in _arrow_clauses(prose, bracket):
            yield rel, [prose[a:b] for a, b in spans], bracket.start


def citation_non_targets(prose: str) -> list[tuple[str, int]]:
    """(item, citation start) per list item of a citation that is not a target.

    The parser drops such an item; the linter reports it. Only
    a bracket that holds at least one valid target is a citation: one with none is
    prose, and its items are not listed. A malformed reference citation is reported
    whole (malformed_references), not by item.
    """
    blocks: dict[int, list[str]] = {}
    for _, items, start in _citation_list_items(prose):
        blocks.setdefault(start, []).extend(items)
    return [
        (item, start)
        for start, items in blocks.items()
        if any(_is_target(t) for t in items)
        for item in items
        if not _is_target(item)
    ]


class UntypedArrow(NamedTuple):
    """An arrow citation that draws the H_UNTYPED_ARROW hint (S6 [citation-grammar], *Hint*).

    start and end are the '[' and just past the ']' in the prose stream; arrow is the
    arrow as rendered. typed holds each typed clause's relation and target spans,
    untyped the spans of the targets of the clauses with no relation, in order.
    """

    start: int
    end: int
    arrow: str
    typed: list[tuple[str, list[tuple[int, int]]]]
    untyped: list[tuple[int, int]]


def untyped_arrow_citations(prose: str) -> list[UntypedArrow]:
    """Each arrow citation with a target in a clause with no relation, and no dropped item.

    An arrow citation that has a dropped list item or a relation-only clause is not
    listed: it draws W_MALFORMED_CITATION and no hint (S6 [citation-grammar]).
    """
    found: list[UntypedArrow] = []
    for bracket in _brackets(prose):
        if bracket.ref:
            continue
        typed: list[tuple[str, list[tuple[int, int]]]] = []
        untyped: list[tuple[int, int]] = []
        clean = True
        for rel, spans in _arrow_clauses(prose, bracket):
            if not all(_is_target(prose[a:b]) for a, b in spans):
                clean = False
                break
            if rel is None:
                untyped.extend(spans)
            elif spans:
                typed.append((rel, spans))
        if clean and untyped:
            arrow = prose[bracket.start + 1 : bracket.body]
            found.append(
                UntypedArrow(bracket.start, bracket.close + 1, arrow, typed, untyped)
            )
    return found


def cross_edge_matches(
    content: str, lazy: Collection[int] = (), inert: Collection[int] = ()
) -> list[tuple[int, re.Match[str]]]:
    """(line in content, match) per F6 [cross-boundary-edge] line of a paragraph (S7 [edge-block-grammar]).

    Each line matches on its own, so a valid edge line beside prose still counts.
    The prose lines are ignored here; the linter flags them. The line is
    counted from 0, like inline_tokens'. The lines in lazy (lazy_lines)
    have fewer '>' than their blockquote depth and are not F6, nor are the lines
    in inert (edge_meta_inert_lines), which start inside an inline construct.
    """
    found: list[tuple[int, re.Match[str]]] = []
    for n, line in enumerate(content.split("\n")):
        m = CROSS_EDGE_RE.match(line.strip())
        if m is not None and n not in lazy and n not in inert:
            found.append((n, m))
    return found


def meta_line_matches(
    content: str, lazy: Collection[int] = (), inert: Collection[int] = ()
) -> list[tuple[int, re.Match[str]]]:
    """(line in content, match) per F7 [metadata-line] line of a paragraph (S18 [metadata-grammar]).

    The lines are the F6 [cross-boundary-edge] candidates: each stripped line matches
    on its own, counted from 0, and the lines in lazy (lazy_lines) and in inert
    (edge_meta_inert_lines) are not F7.
    """
    found: list[tuple[int, re.Match[str]]] = []
    for n, line in enumerate(content.split("\n")):
        m = META_LINE_RE.match(line.strip())
        if m is not None and n not in lazy and n not in inert:
            found.append((n, m))
    return found


_NEWLINE_RE = re.compile(r"\r\n?|\n")


def source_lines(text: str) -> list[str]:
    """The lines of text as markdown-it numbers them (token .map).

    '\\r\\n', '\\r' and '\\n' each end a line, and NUL reads as U+FFFD, as
    markdown-it normalizes its input.
    """
    return _NEWLINE_RE.split(text.replace("\0", "�"))


def quote_markers(tok: Token, src_lines: list[str]) -> list[int | None]:
    """Per line of a paragraph (from 0), the '>' in its own markers, or None when blank or unread.

    A line's own markers are the source text before its content; a list item's
    indent holds no '>'.
    """
    if not tok.map:
        return []
    markers: list[int | None] = []
    for n, line in enumerate(tok.content.split("\n")):
        s = line.strip()
        row = tok.map[0] + n
        src = src_lines[row].rstrip() if row < len(src_lines) else ""
        read = bool(s) and src.endswith(s)
        markers.append(src[: len(src) - len(s)].count(">") if read else None)
    return markers


def lazy_lines(tok: Token, src_lines: list[str]) -> set[int]:
    """Lines (from 0, as cross_edge_matches counts) of a paragraph with fewer '>' than its depth.

    In a blockquote such a line is a lazy continuation line: CommonMark continues
    the paragraph there, but it is not F6 [cross-boundary-edge] (S7
    [edge-block-grammar]). The paragraph's
    first line is never lazy, so its '>' are the blockquote depth (one when unread).
    """
    markers = quote_markers(tok, src_lines)
    depth = (markers[0] if markers else None) or 1
    return {n for n, m in enumerate(markers) if m is not None and m < depth}


def edge_block_inlines(tokens: list[Token]) -> set[int]:
    """Indexes of the inlines whose lines can be F6 [cross-boundary-edge] (S7 [edge-block-grammar]).

    Only a paragraph whose nearest enclosing container is a blockquote holds F6
    lines: not a heading in a blockquote, not a list item in one,
    and nothing outside one. A
    blockquote inside a list item counts. The parser and the linter both read this.
    """
    found: set[int] = set()
    containers: list[str] = []
    for i, tok in enumerate(tokens):
        if tok.type in ("blockquote_open", "list_item_open"):
            containers.append(tok.type)
        elif tok.type in ("blockquote_close", "list_item_close"):
            containers.pop()
        elif (
            tok.type == "inline"
            and containers
            and containers[-1] == "blockquote_open"
            and tokens[i - 1].type == "paragraph_open"
        ):
            found.add(i)
    return found


# The run of alias tags ' [@A]' at the end of a header, matched on the reversed
# text from its end: one pass, where a search for the tags before '$' restarts
# at every position and is quadratic in a long run of tags.
_REVERSED_ALIAS_SUFFIX_RE = re.compile(r"(?:\][A-Za-z0-9_.:-]+@\[[ \t]+)*")
# Any bracket after the topic is an alias tag (S4 [header-grammar] rule 3), well
# formed or not.
_REVERSED_ANY_ALIAS_SUFFIX_RE = re.compile(r"(?:\][^\[\]]*\[[ \t]+)*")
_ALIAS_TAG_RE = re.compile(r"\[([^\[\]]*)\]")


def header_shape(
    text: str, any_alias: bool = False
) -> tuple[str, str | None, str, list[str]] | None:
    """(type, qualifier, raw topic, aliases) of a header shaped 'Type [Q] (...) [@A]', any topic.

    The topic runs from the '(' after the type and qualifier to the last ')'
    before the alias tags, unstripped and unchecked: topic_is_well_formed()
    decides whether it is a TopicName (S4 [header-grammar]). The
    linter reads this shape, so a malformed topic does not hide its warnings.
    With any_alias, the tags after the topic need not be Aliases ('[@REQ#3]',
    '[REQ]'): the linter reads them so to report a broken one;
    alias_is_well_formed() decides. The aliases are the tags' contents.
    """
    pm = _NODE_HEADER_PREFIX_RE.match(text)
    if not pm:
        return None
    rest = text[pm.end() :]
    # The tags end where '$' matches: before one final newline, else at the end.
    end = len(rest) - 1 if rest.endswith("\n") else len(rest)
    suffix_re = _REVERSED_ANY_ALIAS_SUFFIX_RE if any_alias else _REVERSED_ALIAS_SUFFIX_RE
    tags = suffix_re.match(rest[:end][::-1])  # always matches: the run may be empty
    start = end - (tags.end() if tags else 0)
    body = rest[:start]
    if not body.endswith(")"):
        return None
    aliases = _ALIAS_TAG_RE.findall(rest[start:end])
    return pm.group(1), pm.group(2) or None, body[:-1], aliases


def alias_is_well_formed(alias: str) -> bool:
    """Alias (S4 [header-grammar]): '@' and one or more of [A-Za-z0-9_.:-]."""
    return _ALIAS_RE.fullmatch(alias) is not None


def topic_is_well_formed(topic: str) -> bool:
    """TopicName (S4 [header-grammar]): balanced parentheses, a non-blank character.

    A balanced scan: no prefix holds more ')' than '(', and the counts end equal.
    """
    depth = 0
    for ch in topic:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0 and bool(topic.strip())


def _parse_header_payload(
    text: str,
) -> tuple[str, str | None, str, list[str]] | None:
    """A node declaration header (S4 [header-grammar]): its shape with a well-formed topic."""
    shape = header_shape(text)
    if shape is None or not topic_is_well_formed(shape[2]):
        return None
    type_name, qualifier, topic, aliases = shape
    return type_name, qualifier, topic.strip(), aliases


def _body_text(tok: Token) -> str:
    """What one inline token adds to a declaration's body: a line break is one space,
    as in the header."""
    return " " if tok.type in ("softbreak", "hardbreak") else tok.content


def span_close_index(children: list[Token], open_idx: int) -> int:
    """Index of the token that closes the span opened at children[open_idx], else len(children).

    The closer at the opener's level, not the first of its kind, which may close a
    nested span: '**a __b__ c**' holds a Strong span, '_*a*_' an emphasis one.
    markdown-it's fragments_join gives each inline token its level.
    """
    level = children[open_idx].level
    for idx in range(open_idx + 1, len(children)):
        if children[idx].nesting == -1 and children[idx].level == level:
            return idx
    return len(children)


def extract_node_declaration(
    children: list[Token] | None,
    known_types: set[str],
) -> tuple[str, str | None, str, list[str], str] | None:
    """3-step check sequence per S4 [header-grammar]: pre-filter → delimiter → payload match."""
    if not children:
        return None

    # Step 1: Strong must be the first non-whitespace inline
    first_idx = 0
    while (
        first_idx < len(children)
        and children[first_idx].type == "text"
        and not children[first_idx].content.strip()
    ):
        first_idx += 1
    if first_idx >= len(children) or children[first_idx].type != "strong_open":
        return None

    # Collect Strong span with softbreak/hardbreak/code_inline normalization
    parts: list[str] = []
    close_idx = span_close_index(children, first_idx)
    for tok in children[first_idx + 1 : close_idx]:
        if tok.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif tok.type in ("text", "code_inline"):
            parts.append(tok.content)
    if close_idx >= len(children):
        return None
    idx = close_idx

    raw_span = "".join(parts).strip()
    idx += 1  # first token after strong_close

    # Step 2: Delimiter check — colon must terminate the declaration
    body_parts: list[str] = []
    has_colon = False
    if raw_span.endswith(":"):
        has_colon = True
        raw_span = raw_span[:-1].strip()
        while idx < len(children):
            body_parts.append(_body_text(children[idx]))
            idx += 1
    elif (
        idx < len(children)
        and children[idx].type == "text"
        and children[idx].content.startswith(":")
    ):
        has_colon = True
        body_parts.append(children[idx].content[1:])
        idx += 1
        while idx < len(children):
            body_parts.append(_body_text(children[idx]))
            idx += 1
    if not has_colon:
        return None

    # Step 3: Payload match
    parsed = _parse_header_payload(raw_span)
    if not parsed:
        return None
    type_name, qualifier, topic, aliases = parsed

    if type_name not in known_types:
        return None  # ordinary prose emphasis — emit nothing

    return type_name, qualifier, topic, aliases, "".join(body_parts).strip()


_ITEM_SCAN_STOP = frozenset(
    {"list_item_close", "heading_open", "bullet_list_open", "ordered_list_open"}
)


class _LinedStateInline(StateInline):
    """Inline state that tags each token with meta["line"]: the line, counted from 0
    in the inline's content, of the source position where it was pushed.

    Every rule pushes at its own start, and pending text never holds a newline (the
    newline rule takes each one), so the position is on the token's own line, also
    when a code span, an image, a link title or inline HTML before it spans lines.
    The newlines are counted from the last tagged position, not from the start, so
    tagging is linear in the inline's size.
    """

    def __init__(self, src: str, md: Any, env: Any, tokens: list[Token]) -> None:
        super().__init__(src, md, env, tokens)
        self._line = 0  # newlines in src before _line_pos
        self._line_pos = 0

    def _current_line(self) -> int:
        """src.count("\\n", 0, self.pos), counted from the last call's position."""
        if self.pos >= self._line_pos:
            self._line += self.src.count("\n", self._line_pos, self.pos)
        else:
            self._line -= self.src.count("\n", self.pos, self._line_pos)
        self._line_pos = self.pos
        return self._line

    def push(self, ttype: str, tag: str, nesting: Any) -> Token:
        token = super().push(ttype, tag, nesting)
        token.meta["line"] = self._current_line()
        return token

    def pushPending(self) -> Token:  # noqa: N802 - markdown-it's name
        token = super().pushPending()
        token.meta["line"] = self._current_line()
        return token


class _LinedParserInline(ParserInline):
    """ParserInline whose tokens carry meta["line"] (_LinedStateInline)."""

    def parse(self, src: str, md: Any, env: Any, tokens: list[Token]) -> list[Token]:
        state = _LinedStateInline(src, md, env, tokens)
        self.tokenize(state)
        for rule in self.ruler2.getRules(""):
            rule(state)
        return state.tokens


def _image_with_source(state: StateInline, silent: bool) -> bool:
    """markdown-it's image rule, which also keeps the image's source text in meta["source"].

    The rule pushes its one token at its own start, so the text from there to the
    position it leaves is the image as the source writes it.
    """
    start = state.pos
    if not image(state, silent):
        return False
    if not silent:
        state.tokens[-1].meta["source"] = state.src[start : state.pos]
    return True


def _prose_md() -> MarkdownIt:
    md = MarkdownIt("commonmark").disable("text_join")
    md.inline.ruler.at("image", _image_with_source)
    lined = _LinedParserInline()
    lined.ruler, lined.ruler2 = md.inline.ruler, md.inline.ruler2  # the preset's rules
    md.inline = lined
    return md


# Second tokeniser for the inline prose stream: without text_join, escapes and
# entities stay separate text_special tokens. The main instance keeps text_join,
# because the header code reads children[...].type == "text". Its tokens carry
# their source line (inline_tokens).
_PROSE_MD = _prose_md()


def inline_tokens(tok: Token, env: dict) -> list[Token]:
    """The inline children of tok as the prose stream reads them (`env` as for inline_prose).

    Each carries meta["line"], its line counted from 0 in tok.content, which is the
    block's first line plus that number. Inline children of the main parse
    carry no line.
    """
    return _PROSE_MD.parseInline(tok.content, dict(env))[0].children or []


def edge_meta_inert_lines(tok: Token, env: dict) -> set[int]:
    """The inert lines (S7 [edge-block-grammar]) of an inline, for the readers of its F6
    [cross-boundary-edge] and F7 [metadata-line] lines; from 0, as cross_edge_matches counts.

    An inert line starts inside a part S6 [citation-grammar] *Inert* lists (a code span,
    inline HTML, an image, a link's parenthesised part or reference label): it is
    literal text (FR6 [code-fence-isolation] rules 2 and 4), no F6 or F7 line. A break in
    such a construct is in its token, so no softbreak or hardbreak begins the line. Link text
    and emphasis are prose: a break in them is a break token, so their lines stay live.

    The set is empty when no line starts with `[edge:` or `[meta:`, even if the inline
    has inert lines: then no line is F6 or F7, and the linter's checks of the other
    lines (a prose line beside a valid F6 or F7 line) have nothing to skip. Only those
    readers may use it (`env` as for inline_tokens).
    """
    lines = tok.content.split("\n")
    if not any(line.lstrip().startswith(("[edge:", "[meta:")) for line in lines):
        return set()
    starts = {0}
    for c in inline_tokens(tok, env):
        if c.type in ("softbreak", "hardbreak"):
            starts.add(c.meta["line"] + 1)
    return set(range(len(lines))) - starts


def inline_prose(tok: Token, env: dict) -> str:
    """The inline prose stream that citations are scanned in (S6 [citation-grammar], FR6 [code-fence-isolation]).

    Built from tokens, so parser and linter read the same stream. Text, emphasis
    markers and link text are in it (a link contributes `[` / `]`); code spans,
    images, autolinks and inline HTML tags become NUL, as do backslash-escaped and
    entity-encoded brackets. Link destinations, titles and reference labels
    live in attrs and never enter it. `env` is the block parse's env, so reference
    links resolve as in the main parse; it is required, so no caller can get a
    stream that differs from parse() and lint(). Softbreaks and
    hardbreaks are newlines.
    """
    return inline_prose_lines(tok, env)[0]


def _prose_part(c: Token) -> str:
    """What one inline token adds to the prose stream (inline_prose); autolinks aside."""
    if c.type == "text":
        return c.content
    if c.type == "text_special":
        return "\x00" if c.content in ("[", "]") else c.content
    if c.type == "link_open":
        return "["
    if c.type == "link_close":
        return "]"
    if c.type in ("em_open", "em_close", "strong_open", "strong_close"):
        return c.markup
    if c.type in ("softbreak", "hardbreak"):
        return "\n"
    return "\x00"  # code_inline, image, html_inline


def inline_prose_lines(tok: Token, env: dict) -> tuple[str, list[int]]:
    """The inline prose stream (inline_prose) and, per character, its line in tok.content.

    The line is counted from 0, as in inline_tokens, so a citation is placed on its
    own line, not the block's first.
    """
    parts: list[str] = []
    lines: list[int] = []
    for c, part in _prose_token_parts(tok, env):
        parts.append(part)
        lines.extend([c.meta["line"]] * len(part))
    return "".join(parts), lines


def _prose_token_parts(tok: Token, env: dict) -> Iterator[tuple[Token, str]]:
    """(token, what it adds to the prose stream) per inline token of tok (inline_prose).

    An autolink's link_open and link_close add a NUL each, and the text between them
    adds nothing.
    """
    in_autolink = False
    for c in inline_tokens(tok, env):
        if c.type in ("link_open", "link_close") and c.markup == "autolink":
            in_autolink = c.type == "link_open"
            yield c, "\x00"
        else:
            yield c, "" if in_autolink else _prose_part(c)


def scan_citations(tok: Token, env: dict) -> list[tuple[str, str | None, int]]:
    """(target, relation or None, line) per cited target of an inline, in order (S6 [citation-grammar]).

    Reads the inline prose stream, so escapes, code spans and link attributes
    are treated as parse() treats them; `env` is the block parse's env.
    The line is the citation's, counted from 0 in tok.content.
    """
    prose, lines = inline_prose_lines(tok, env)
    return [
        (tgt, rel, lines[start])
        for rel, targets, start in citation_clauses(prose)
        for tgt in targets
    ]


# A run of spaces, which a lead sentence reads as one space: a hard break's space
# before its line break, or the spaces around a removed citation. The topic keeps
# its runs.
_SPACE_RUN_RE = re.compile(r" {2,}")


_LEAD_CITATION_STOP_RE = re.compile(r"[\]\n]")


def _lead_ref_citations(tok: Token, env: dict, body: str) -> dict[int, int]:
    """The '[ref:' citations in a declaration's body, as the parser reads them (S6 [citation-grammar]).

    body is the declaration's body that extract_node_declaration gives for tok: the
    text of its inline tokens after the header, a line break as one space,
    stripped. The map holds, per '[ref:' bracket that the inline prose stream reads as a
    reference citation or a malformed one (_brackets, _ref_read), the position of
    its opener in body and the position just past its ']'. An opener whose
    characters do not all come from text as written (a link's own '[') is not in
    body, so it is left out. `env` is the block parse's env.
    """
    if "[ref:" not in body:
        return {}
    rendered: list[str] = []
    prose_parts: list[str] = []
    r = 0
    starts: list[int] = []  # per prose character: where its token starts in rendered
    ends: list[int] = []  # per prose character: just past it in rendered
    exact: list[bool] = []  # per prose character: rendered as written, one to one
    for c, part in _prose_token_parts(tok, env):
        shown = _body_text(c)
        if shown == part:
            starts.extend(range(r, r + len(part)))
            ends.extend(range(r + 1, r + len(part) + 1))
        else:
            starts.extend([r] * len(part))
            ends.extend([r + len(shown)] * len(part))
        exact.extend([shown == part] * len(part))
        rendered.append(shown)
        prose_parts.append(part)
        r += len(shown)
    prose = "".join(prose_parts)
    # The main parse joins these tokens' text (text_join) but adds no character, so
    # body, stripped, ends text; a body that does not is read with no '[ref:' citation.
    text = "".join(rendered).rstrip()
    if not text.endswith(body):
        return {}
    offset = len(text) - len(body)
    return {
        starts[b.start] - offset: ends[b.close] - offset
        for b in _brackets(prose)
        if b.ref
        and all(exact[b.start : b.body])
        and starts[b.start] >= offset
        and _ref_read(prose, b.body, b.close)[0] != "prose"
    }


def _strip_lead_citations(text: str, ref_citations: Mapping[int, int] | None = None) -> str:
    """text without each citation bracket: the last opener before a ']' on its line, up to it.

    An arrow bracket is dropped whatever it holds. A '[ref:' bracket is dropped
    only when the parser reads it as a citation: ref_citations maps the position
    of each such opener in text to the position just past its ']'
    (_lead_ref_citations). It is dropped up to that ']', and as its bracket holds no
    later opener in the prose stream, it ends the search for the last opener.
    Any other '[ref:' bracket stays (S6 [citation-grammar]).

    The text before a later opener stays. One pass: an
    opener with no ']' on its line fails, and so does every later opener up to the
    line feed, so the scan moves on from there. Each character is scanned a bounded
    number of times: a stop found is kept for the openers before it.
    """
    refs = ref_citations or {}
    parts: list[str] = []
    pos = i = 0
    stop: re.Match[str] | None = None
    while (opener := _CITATION_OPEN_RE.search(text, i)) is not None:
        if stop is None or stop.start() < opener.end():
            stop = _LEAD_CITATION_STOP_RE.search(text, opener.end())
        end = stop.start() if stop is not None else len(text)
        while (close := refs.get(opener.start())) is None and (
            later := _CITATION_OPEN_RE.search(text, opener.end(), end)
        ) is not None:
            opener = later
        if close is None:
            if stop is None:
                break
            i = stop.end()
            if stop.group() != "]" or opener.group().endswith(":"):
                continue
            close = i
        parts.append(text[pos : opener.start()])
        pos = i = close
    parts.append(text[pos:])
    return "".join(parts)


def _split_lead_sentence(text: str, ref_citations: Mapping[int, int] | None = None) -> str:
    if not text:
        return ""
    clean = _strip_lead_citations(text, ref_citations).strip()
    parts = re.split(r"(?<=[.!?])\s+", clean)
    return parts[0].strip() if parts else clean


# ---------------------------------------------------------------------------
# Document Walker
# ---------------------------------------------------------------------------


class MetaSetting(NamedTuple):
    """One valid F7 [metadata-line] line, as the walker read it (S18 [metadata-grammar]).

    node_id and node_type are None when the line had no node to set; kept is whether
    it set its key (the node had no value for it yet).
    """

    line: int
    node_id: str | None
    node_type: str | None
    key: str
    value: str
    kept: bool


class _DocumentWalker:
    """The token walk of parse(): one handler per token type, over an explicit
    token index (a heading consumes its inline, a list item reads ahead to its
    lead inline, and item_declared_at and edge_inlines hold token indexes).
    """

    def __init__(
        self,
        doc_path: str,
        tokens: list[Token],
        md_env: dict,
        raw_text: str,
        known_types: set[str],
        containment_rules: list[dict[str, str]],
        lenient: bool = False,
    ) -> None:
        # lenient: a repeated declaration is skipped, not an error, so the walk
        # always reaches the end (metadata_lines).
        self.lenient = lenient
        # Every valid F7 [metadata-line] line, in document order (S18 [metadata-grammar]).
        self.meta_settings: list[MetaSetting] = []
        self.doc_path = doc_path
        self.tokens = tokens
        self.md_env = md_env
        self.known_types = known_types
        self.symbol_table = self._local_symbol_table()
        self.ir = GraphIR()
        # Canonical ID → its own NodeAttr. ir.attrs also holds alias keys, which
        # must not stand in for the first site of a collision.
        self.declared: dict[str, NodeAttr | None] = {}
        self.scope = _ScopeStack(containment_rules)
        self.list_item_stack: list[tuple[int, str | None]] = []
        # Token indexes of declarations that a list item has already consumed: the
        # heading that opens an item, or the inline of its lead paragraph.
        self.item_declared_at: set[int] = set()
        # The inlines that can hold F6 [cross-boundary-edge] lines: blockquote paragraphs.
        self.edge_inlines = edge_block_inlines(tokens)
        self.src_lines = source_lines(raw_text)

    def _local_symbol_table(self) -> dict[str, str]:
        # Phase 1: local symbol table, used only by the Explicit Supersession Rule
        # (S9 [supersession]). Citation targets are emitted as written: aliases are bound by
        # the one workspace-wide resolver (ir.validate_workspace), which can
        # see an alias another file also declares (E_AMBIGUOUS_TARGET).
        symbol_table: dict[str, str] = {}
        alias_owners: dict[str, set[str]] = {}
        for tok in self.tokens:
            if tok.type == "inline":
                decl = extract_node_declaration(tok.children, self.known_types)
                if decl:
                    t_name, _, topic, aliases, _ = decl
                    nid = make_canonical_id(t_name, topic)
                    symbol_table[nid] = nid
                    for a in aliases:
                        alias_owners.setdefault(a, set()).add(nid)
        for a, owners in alias_owners.items():
            if len(owners) == 1 and a not in symbol_table:
                symbol_table[a] = next(iter(owners))
        return symbol_table

    def resolve(self, tgt: str) -> str:
        # Bound as validate_workspace binds it: file qualifier dropped, then
        # the alias resolved, so 'this.md#@ALIAS' supersedes too (S9 [supersession]).
        name = _split_target(tgt)[1]
        return self.symbol_table.get(name, name)

    def add_node(
        self,
        nid: str,
        t_name: str,
        topic: str,
        qual: str | None,
        aliases: list[str],
        body: str,
        line: int,
        inline: Token | None,
    ) -> None:
        """Declare a node; body is its declaration's body in the inline token inline."""
        refs = _lead_ref_citations(inline, self.md_env, body) if inline is not None else {}
        lead = _SPACE_RUN_RE.sub(" ", _split_lead_sentence(body, refs) or topic)
        attr = NodeAttr(
            type=t_name,
            topic=topic,
            lead_sentence=lead,
            line=line,
            source_file=self.doc_path,
            qualifier=qual,
            aliases=aliases,
        )
        if nid in self.declared:
            if self.lenient:
                return
            raise DuplicateNodeError(nid, self.declared[nid], attr)
        self.declared[nid] = attr
        self.ir.nodes.add(nid)
        self.ir.attrs[nid] = attr
        for a in aliases:
            self.ir.attrs[a] = attr

    def record_citations(self, tok: Token, line: int, skip: Collection[int] = ()) -> None:
        """Record the typed and untyped citations of an inline (S6 [citation-grammar]).

        The source is the current scope, so it must run after the scope has
        been updated for the block that holds the inline. A citation that starts on a
        line of skip (counted from 0 in the inline's content) is not recorded: those
        are the valid F7 [metadata-line] lines, whose value is text (S18 [metadata-grammar]).
        """
        src = self.scope.current_source_node() or f"{self.doc_path}:root"
        for tgt, rel, offset in scan_citations(tok, self.md_env):
            if offset in skip:
                continue
            # The citation's own line, not the block's first.
            self.ir.refs.setdefault(tgt, []).append((line + offset, src))
            if rel:
                self.ir.edges.append((src, tgt, rel))
                self.scope.record_explicit_edge(src, self.resolve(tgt))

    def walk(self) -> GraphIR:
        """Walk the tokens, then run the end-of-document steps."""
        self.walk_tokens()
        return self._finish()

    def walk_tokens(self) -> None:
        """Visit every token. Each handler takes the token index and returns the
        index of the next token to visit.
        """
        tokens = self.tokens
        i = 0
        while i < len(tokens):
            tok_type = tokens[i].type
            # FR6 [code-fence-isolation]: skip fenced and indented code blocks entirely
            if tok_type in ("fence", "code_block"):
                i += 1
            elif tok_type == "heading_open":
                i = self._on_heading(i)
            elif tok_type in ("bullet_list_close", "ordered_list_close"):
                i = self._on_list_close(i)
            elif tok_type == "list_item_open":
                i = self._on_list_item_open(i)
            elif tok_type == "list_item_close":
                i = self._on_list_item_close(i)
            elif tok_type == "paragraph_open":
                i = self._on_paragraph_open(i)
            elif tok_type == "inline":
                i = self._on_inline(i)
            else:
                i += 1

    def _line(self, i: int) -> int:
        tok = self.tokens[i]
        return tok.map[0] + 1 if tok.map else 0

    def _on_heading(self, i: int) -> int:
        # Headings: typed node or untyped section boundary
        tokens = self.tokens
        scope = self.scope
        list_item_stack = self.list_item_stack
        tok = tokens[i]
        line = self._line(i)
        level = int(tok.tag[1]) if len(tok.tag) > 1 else 1
        inline_tok = tokens[i + 1] if i + 1 < len(tokens) else None
        decl = (
            extract_node_declaration(inline_tok.children, self.known_types)
            if inline_tok
            else None
        )
        if list_item_stack:
            # S8 [scope-stack] rule 2-3: heading levels carry no scope inside a list. A
            # heading that opens its item was declared with the item.
            if not decl:
                scope.on_untyped_heading_in_list(list_item_stack[-1][0])
            elif i not in self.item_declared_at:
                t_name, qual, topic, aliases, body = decl
                nid = make_canonical_id(t_name, topic)
                depth = list_item_stack[-1][0]
                scope.on_paragraph_node(nid, t_name, line, depth)
                self.add_node(nid, t_name, topic, qual, aliases, body, line, inline_tok)
        elif decl:
            t_name, qual, topic, aliases, body = decl
            nid = make_canonical_id(t_name, topic)
            scope.on_heading(level, nid, t_name, line)
            self.add_node(nid, t_name, topic, qual, aliases, body, line, inline_tok)
        else:
            scope.on_heading(level, None, None, line)
        # A heading's citations count like a paragraph's, from its scope.
        if inline_tok is not None and inline_tok.type == "inline":
            self.record_citations(inline_tok, line)
        return i + 2

    def _on_list_close(self, i: int) -> int:
        # List close: S8 [scope-stack] rule 1 closes only this list's items and their frames
        tok = self.tokens[i]
        list_item_stack = self.list_item_stack
        while list_item_stack and list_item_stack[-1][0] > tok.level:
            depth, _ = list_item_stack.pop()
            self.scope.on_exit_list(depth)
        self.scope.on_exit_list(tok.level + 1)
        return i + 1

    def _on_list_item_open(self, i: int) -> int:
        # List item open. Its first block is a heading or the first
        # inline of a paragraph. Scan ahead to the first inline, but stop at a
        # heading or nested list: those declare their own node, and reading
        # into them would declare the same node twice.
        tokens = self.tokens
        line = self._line(i)
        depth = tokens[i].level
        inline_idx: int | None = None
        heading_first = i + 1 < len(tokens) and tokens[i + 1].type == "heading_open"
        if heading_first:
            inline_idx = i + 2
        else:
            j = i + 1
            while j < len(tokens) and tokens[j].type not in _ITEM_SCAN_STOP:
                if tokens[j].type == "inline":
                    inline_idx = j
                    break
                j += 1
        item_nid = None
        if inline_idx is not None and inline_idx < len(tokens):
            decl = extract_node_declaration(tokens[inline_idx].children, self.known_types)
            if decl:
                t_name, qual, topic, aliases, body = decl
                item_nid = make_canonical_id(t_name, topic)
                # The declaration's line is its header's (spec 6.1): past a non-stop
                # first block, or under an item marker alone on its line, that is not
                # the item's line.
                decl_map = tokens[inline_idx].map
                decl_line = decl_map[0] + 1 if decl_map else line
                self.scope.on_enter_list_item(depth, item_nid, t_name, decl_line)
                self.add_node(
                    item_nid, t_name, topic, qual, aliases, body, decl_line, tokens[inline_idx]
                )
                self.item_declared_at.add(i + 1 if heading_first else inline_idx)
        self.list_item_stack.append((depth, item_nid))
        return i + 1

    def _on_list_item_close(self, i: int) -> int:
        if self.list_item_stack:
            depth, _ = self.list_item_stack.pop()
            self.scope.on_exit_list(depth)
        return i + 1

    def _on_paragraph_open(self, i: int) -> int:
        # Paragraph declarations. Inside an item, a declaration is a child of the
        # nearest declared node, and the item's own lead is already handled (S8 [scope-stack]).
        tokens = self.tokens
        line = self._line(i)
        inline_tok = (
            tokens[i + 1]
            if i + 1 < len(tokens) and tokens[i + 1].type == "inline"
            else None
        )
        if inline_tok and (i + 1) not in self.item_declared_at:
            decl = extract_node_declaration(inline_tok.children, self.known_types)
            if decl:
                t_name, qual, topic, aliases, body = decl
                nid = make_canonical_id(t_name, topic)
                list_item_stack = self.list_item_stack
                item_depth = list_item_stack[-1][0] if list_item_stack else None
                self.scope.on_paragraph_node(nid, t_name, line, item_depth)
                self.add_node(nid, t_name, topic, qual, aliases, body, line, inline_tok)
        return i + 1

    def _on_inline(self, i: int) -> int:
        # Inline: F6 [cross-boundary-edge] cross-boundary edge + typed/untyped citation streams (S6 [citation-grammar])
        tok = self.tokens[i]
        ir = self.ir
        src = self.scope.current_source_node() or f"{self.doc_path}:root"
        # F6 [cross-boundary-edge]: edge lines count only in a blockquote paragraph (S7
        # [edge-block-grammar]), each on a line with as many '>' as its depth; elsewhere
        # the linter flags them. A line that starts inside an inline construct is
        # literal text (FR6 [code-fence-isolation], edge_meta_inert_lines).
        in_edge_block = i in self.edge_inlines
        lazy = lazy_lines(tok, self.src_lines) if in_edge_block else set()
        inert = edge_meta_inert_lines(tok, self.md_env) if in_edge_block else set()
        edge_lines = cross_edge_matches(tok.content, lazy, inert) if in_edge_block else []
        for _, m26 in edge_lines:
            rel26, raw_tgt26 = m26.group(1), m26.group(2)
            ir.edges.append((src, raw_tgt26, rel26))
            ir.cross_edges.append((src, raw_tgt26, rel26))
            self.scope.record_explicit_edge(src, self.resolve(raw_tgt26))
        # F7 [metadata-line] (S18 [metadata-grammar]): the same lines as F6, on the node an
        # F6 edge on the line would come from; the first value of a key is kept.
        meta_lines = meta_line_matches(tok.content, lazy, inert) if in_edge_block else []
        owner = self.scope.current_source_node()
        attr = self.declared.get(owner) if owner else None
        for n, mm in meta_lines:
            key, value = mm.group(1), mm.group(2)
            kept = attr is not None and key not in attr.metadata
            if attr is not None and kept:
                attr.metadata[key] = value
            self.meta_settings.append(
                MetaSetting(
                    self._line(i) + n,
                    owner if attr is not None else None,
                    attr.type if attr is not None else None,
                    key,
                    value,
                    kept,
                )
            )
        # An edge line holds no `[->` citation, so this only sees the prose; a valid F7
        # line is value text, so its citations are not recorded.
        self.record_citations(tok, self._line(i), {n for n, _ in meta_lines})
        return i + 1

    def _finish(self) -> GraphIR:
        ir = self.ir
        scope = self.scope
        # An alias may not name another node's canonical ID in this file
        # (the later-wins symbol_table would silently reroute its citations).
        check_alias_collisions(self.declared)

        # Flush remaining candidates at EOF (S8 [scope-stack])
        scope.on_document_end(ir)

        # Populate structural index on NodeAttr (S15 [data-model])
        children_map: dict[str, list[str]] = {}
        for child_id, parent_id in scope.node_parents.items():
            children_map.setdefault(parent_id, []).append(child_id)

        for nid in ir.nodes:
            attr = ir.attrs.get(nid)
            if attr:
                attr.parent_id = scope.node_parents.get(nid)
                attr.children_ids = children_map.get(nid, [])

        return ir


# ---------------------------------------------------------------------------
# Top-Level Parser API
# ---------------------------------------------------------------------------

_LINE_END_RE = re.compile(r"(\r\n?|\n)")


def _read_document(path: Path) -> str:
    """The text of the document at *path*, decoded as UTF-8 (S14 [immutable-syntax]).

    One leading U+FEFF is an encoding signature and is dropped, so a file an editor
    saved with a byte-order mark reads like its copy without one; U+FEFF anywhere
    else, a second leading one included, stays content. parse() and lint() both
    read through here so the two always see the same text.

    Not the utf-8-sig codec: it decodes the bytes after the mark on their own, so
    the byte offset of a UnicodeDecodeError would be 3 short of the file's.
    """
    return path.read_text(encoding="utf-8").removeprefix("\ufeff")


def _frontmatter_blanked(text: str) -> str:
    """text with its YAML frontmatter, if any, as blank lines, so line numbers stay
    (S14 [immutable-syntax]). The lines are the document's lines as markdown-it
    counts them: a line ends at a line feed, a carriage return or both, never at a
    form feed or another separator str.splitlines breaks at."""
    parts = _LINE_END_RE.split(text)  # line, ending, line, ending, ..., line
    lines = parts[0::2]
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return ("\n" * (i + 1)) + "".join(parts[2 * i + 2 :])
    return text


def parse(doc_path: str, config: str | dict | None = None) -> GraphIR:
    """Parse a CommonMark document and return GraphIR.

    Edge and citation targets are written as cited: aliases and file
    qualifiers stay unbound, because only the workspace can tell whether
    another file declares the same alias. engine.build() binds them, so
    ``engine.build(parse(path))`` is a valid graph; run
    ir.validate_workspace() on the IR for its findings.
    """
    cfg = _config_in_use(config)  # a config load_config returned is not reloaded while unchanged
    known_types: set[str] = set(cfg.get("types", []))
    containment_rules: list[dict[str, str]] = cfg.get("containment_defaults", [])

    raw_text = _read_document(Path(doc_path))

    raw_text = _frontmatter_blanked(raw_text)

    md = MarkdownIt("commonmark")
    md_env: dict = {}
    tokens = md.parse(raw_text, md_env)

    walker = _DocumentWalker(doc_path, tokens, md_env, raw_text, known_types, containment_rules)
    ir = walker.walk()
    ir.relation_classes = dict(cfg.get("relation_classes", {}))
    return ir


def metadata_lines(text: str, config: str | dict | None = None) -> list[MetaSetting]:
    """The valid F7 [metadata-line] lines of *text*, in document order (S18 [metadata-grammar]).

    The walker parse() uses reads them, so each line's node is the one parse()
    sets it on, and a line a node already has the key for is not kept. A repeated
    declaration is skipped here, not an error, so the linter, the one caller, reads
    every line of a document that parse() would reject.
    """
    cfg = _config_in_use(config)
    md = MarkdownIt("commonmark")
    md_env: dict = {}
    blanked = _frontmatter_blanked(text)
    tokens = md.parse(blanked, md_env)
    walker = _DocumentWalker(
        "",
        tokens,
        md_env,
        blanked,
        set(cfg.get("types", [])),
        cfg.get("containment_defaults", []),
        lenient=True,
    )
    walker.walk_tokens()
    return walker.meta_settings
