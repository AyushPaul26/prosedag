"""GraphIR — the shared boundary between any parser and the graph engine.

Contract (nodes and edges are required; attrs, refs, cross_edges and
relation_classes are optional):
    nodes  — set of node identity strings
    edges  — typed directed edges (source, target, relation)
    attrs  — optional per-node data (NodeAttr), keyed by node id; a NodeAttr's
             ``metadata`` maps each key a F7 [metadata-line] line set on the node to its
             string value (S18 [metadata-grammar]), and is exported with sorted keys;
             an attr object without the attribute exports {}
    refs   — optional citation index, parser-specific
    cross_edges — optional: the edges written as F6 [cross-boundary-edge] blocks, also in
                  edges (EC1 [root-level-citation] names a sourceless one "Cross-boundary edge")
    relation_classes — optional: relation → "causal" or "flow" (S17 [causal-acyclicity]),
                  filled by the parser from its config; a relation it does not name is
                  causal, and an IR without it has only causal edges

Any module that exports:

    def parse(doc_path: str, config=None) -> GraphIR: ...

is a valid parser.  Config loading is the parser's responsibility.

Binding: a parser writes edge and citation targets as written, so
aliases ('@DEC-01') and file qualifiers ('a.md#@id') are unbound in its
output. engine.build() binds every edge endpoint through build_resolver(),
the one workspace-wide resolver, so ``engine.build(parse(path))`` never
creates phantom alias nodes. validate_workspace() reports what fails to bind
and does not modify the IR; bind_targets() returns the bound copy that the
CLI's graph commands read.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Container, Mapping
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path as _Path
from typing import Any


@dataclass
class NodeAttr:
    """ProseDAG Node entity (S15 [data-model])."""

    type: str = ""  # semantic type: "Decision", "Claim", "Risk", …
    topic: str = ""
    lead_sentence: str = ""
    qualifier: str | None = None  # e.g., "Formal", "Empirical" — None if absent
    aliases: list[str] = field(default_factory=list)
    parent_id: str | None = None
    children_ids: list[str] = field(default_factory=list)
    line: int = 0
    source_file: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    # F7 [metadata-line] key → value, as written, first value per key (S18 [metadata-grammar])
    metadata: dict[str, str] = field(default_factory=dict)


def _attr_json(attr: Any) -> dict[str, Any]:
    """One attr as to_json writes it: its fields, with metadata under sorted keys.

    An attr object that lacks the attribute (a third-party parser's, or one built
    before the field existed) exports an empty metadata and never raises.
    """
    try:
        data = asdict(attr)
    except AttributeError:  # a field of the object is unset
        data = {f.name: getattr(attr, f.name) for f in fields(attr) if hasattr(attr, f.name)}
    meta = getattr(attr, "metadata", None)
    data["metadata"] = dict(sorted(meta.items())) if isinstance(meta, dict) else {}
    return data


@dataclass
class GraphIR:
    nodes: set[str] = field(default_factory=set)  # identity
    edges: list[tuple[str, str, str]] = field(default_factory=list)  # (u, v, relation)
    attrs: dict[str, NodeAttr] = field(default_factory=dict)  # optional display data
    refs: dict[str, list[tuple[int, str]]] = field(
        default_factory=dict
    )  # target → [(line, src)]
    cross_edges: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # F6 [cross-boundary-edge] subset of edges
    relation_classes: dict[str, str] = field(default_factory=dict)  # relation → causal | flow

    # The built-in parser keeps locally superseded containment edges so a
    # subsequent workspace merge can reconsider an alias that became ambiguous.
    _superseded_containment: list[tuple[str, str, str]] = field(
        default_factory=list, repr=False, compare=False
    )

    def to_json(self) -> str:
        return json.dumps(
            {
                "nodes": sorted(self.nodes),
                "edges": self.edges,
                "attrs": {k: _attr_json(v) for k, v in self.attrs.items()},
                "refs": self.refs,
                "cross_edges": self.cross_edges,
                "relation_classes": dict(sorted(self.relation_classes.items())),
            },
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> GraphIR:
        d = json.loads(text)
        raw_nodes = d["nodes"]
        # to_json() always writes nodes as a sorted list; dict branch is defensive only
        nodes = set(raw_nodes) if isinstance(raw_nodes, list) else set(raw_nodes.keys())
        _node_fields = {f for f in NodeAttr.__dataclass_fields__}
        return cls(
            nodes=nodes,
            edges=[tuple(e) for e in d["edges"]],
            attrs={
                k: NodeAttr(**{kk: vv for kk, vv in v.items() if kk in _node_fields})
                for k, v in d.get("attrs", {}).items()
            },
            refs={k: [tuple(p) for p in v] for k, v in d.get("refs", {}).items()},
            cross_edges=[tuple(e) for e in d.get("cross_edges", [])],
            relation_classes=dict(d.get("relation_classes", {})),
        )


# A character str.splitlines() breaks a line at.
_LINE_SPLIT_RE = re.compile(r"[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")


def _one_line(message: str) -> str:
    """message with each line-splitting character as a numeric character reference, so
    the line it is written in stays one line: a suggested header that holds one still
    declares the same node, a name in a message keeps its line."""
    return _LINE_SPLIT_RE.sub(lambda m: f"&#{ord(m.group(0))};", message)


class DuplicateNodeError(ValueError):
    """Two declarations produce the same canonical node ID (FR2 [id-collision]).

    Raised for both in-file (parser) and cross-file (``merge``) collisions. Each
    site's topic and file name are written through _one_line, so the message keeps
    its lines; nid stays raw.
    """

    def __init__(
        self, nid: str, first: NodeAttr | None, second: NodeAttr | None
    ) -> None:
        def _site(attr: NodeAttr | None) -> str:
            if attr is None:
                return "  - <unknown>"
            topic = _one_line(f"{attr.topic}")
            file = _one_line(attr.source_file or "unknown")
            return f"  - '{topic}' ({file}:{attr.line})"

        super().__init__(
            f"E_DUPLICATE_NODE_ID: Colliding ID '{nid}'\n"
            f"Generated by:\n{_site(first)}\n{_site(second)}\n"
            "Hint: Topics longer than 64 chars must differ within the first "
            "64 characters, or assign explicit aliases [@VAR-A] / [@VAR-B]."
        )
        self.nid = nid


def check_alias_collisions(declared: dict[str, NodeAttr | None]) -> None:
    """Raise DuplicateNodeError when an alias equals another node's canonical ID.

    ``declared`` maps each canonical ID to its own NodeAttr (never alias keys).
    An alias in canonical form stays valid while no node owns that ID (S3 [alias-resolution]).
    """
    for nid in sorted(declared):
        attr = declared[nid]
        for alias in attr.aliases if attr else []:
            if alias != nid and alias in declared:
                raise DuplicateNodeError(alias, declared[alias], attr)


def _cross_edges(ir: GraphIR) -> list[tuple[str, str, str]]:
    """ir.cross_edges, or [] for an IR object without the optional field."""
    return getattr(ir, "cross_edges", None) or []


def _attrs(ir: GraphIR) -> dict[str, NodeAttr]:
    """ir.attrs, or {} for an IR object without the optional field."""
    return getattr(ir, "attrs", None) or {}


def _relation_classes(ir: GraphIR) -> dict[str, str]:
    """ir.relation_classes, or {} for an IR object without the optional field."""
    return getattr(ir, "relation_classes", None) or {}


def is_flow(classes: dict[str, str], relation: object) -> bool:
    """True when *relation* is a str that *classes* maps to "flow".

    Anything else is causal (fail-closed), so a parser's non-string or unhashable
    relation never raises here.
    """
    return isinstance(relation, str) and classes.get(relation) == "flow"


def _refs(ir: GraphIR) -> dict[str, list[tuple[int, str]]]:
    """ir.refs, or {} for an IR object without the optional field."""
    return getattr(ir, "refs", None) or {}


def _declared_attrs(ir: GraphIR) -> dict[str, NodeAttr | None]:
    """Each declared node ID → its own NodeAttr, the first site of a collision.

    A parser may also key ir.attrs by alias (the markdown parser does). An
    alias equal to another node's ID then puts the aliasing node's attr under
    that ID; it is not that node's own, so the ID maps to None, and a
    collision never names the aliasing node twice. Sorted, so the ID that
    merge() names in a collision does not depend on the hash seed.
    """
    attrs = {nid: _attrs(ir).get(nid) for nid in sorted(ir.nodes)}

    def borrowed(nid: str, attr: NodeAttr | None) -> bool:
        return (
            attr is not None
            and nid in attr.aliases
            and any(other != nid and a == attr for other, a in attrs.items())
        )

    return {nid: None if borrowed(nid, a) else a for nid, a in attrs.items()}


def merge(irs: list[GraphIR]) -> GraphIR:
    """Merge multiple per-file GraphIRs into one workspace IR.

    Raises DuplicateNodeError on duplicate content node IDs, and on an alias
    in one file equal to a canonical ID declared in another. Edges are
    kept as written, so cross_edges stays a sub-multiset of edges;
    bind_targets() makes them a set. relation_classes are unioned; where two
    files class one relation differently, causal wins.
    """
    merged = GraphIR()
    seen: dict[str, NodeAttr | None] = {}  # node_id → declaring attr
    for ir in irs:
        for nid, attr in _declared_attrs(ir).items():
            if nid in seen:
                raise DuplicateNodeError(nid, seen[nid], attr)
            seen[nid] = attr
    check_alias_collisions(seen)
    for ir in irs:
        merged.nodes |= ir.nodes
        merged.attrs.update(_attrs(ir))
        merged.edges.extend(ir.edges)
        for target, sites in _refs(ir).items():
            merged.refs.setdefault(target, []).extend(sites)
        merged.cross_edges.extend(_cross_edges(ir))
        for rel, cls in _relation_classes(ir).items():
            if merged.relation_classes.get(rel) != "causal":
                merged.relation_classes[rel] = cls  # causal wins a disagreement
        merged._superseded_containment.extend(getattr(ir, "_superseded_containment", ()))
    _restore_workspace_containment(merged)
    return merged


@dataclass
class ValidationResult:
    dangling_cites: dict[str, list[tuple[int, str]]]
    dangling_edges: list[tuple[str, str, str]]
    # (node_id, cited_file, actual_file, location_string)
    provenance_mismatches: list[tuple[str, str, str, str]]
    # Edges whose source is not a declared node (EC1 [root-level-citation]): E_ORPHAN_EDGE
    orphan_edges: list[tuple[str, str, str]] = field(default_factory=list)
    # Cited alias → the declared nodes that all claim it: E_AMBIGUOUS_TARGET
    ambiguous_targets: dict[str, list[str]] = field(default_factory=dict)
    # The orphan_edges written as F6 [cross-boundary-edge] blocks (EC1 [root-level-citation] "Cross-boundary edge")
    orphan_cross_edges: list[tuple[str, str, str]] = field(default_factory=list)
    # For each dangling_edges entry, in its order: the distinct written targets of
    # every copy of that edge, first written first. check gives one finding per
    # distinct code among them (section 7, what one finding is).
    dangling_edge_targets: list[list[str]] = field(default_factory=list)
    # The dangling_cites sites from the sources that cite the target untyped
    # (section 7: a typed citation is one finding, under dangling_edges, never a
    # second under dangling_refs). Targets with only typed sites are left out.
    untyped_dangling_cites: dict[str, list[tuple[int, str]]] = field(default_factory=dict)


def _untyped_sites(
    ir: GraphIR, dangling_cites: dict[str, list[tuple[int, str]]]
) -> dict[str, list[tuple[int, str]]]:
    """The dangling_cites sites of the sources that cite their target untyped.

    A typed citation records one refs site and one edge, with the same source
    and written target; an F6 [cross-boundary-edge] edge records an edge and no
    site. So a source has an untyped citation of a target when it has more sites
    for it than non-F6 edges to it. Edges hold no line, so when one source cites
    a target both typed and untyped, all of that source's sites are kept.
    """
    typed = Counter((v, u) for u, v, _ in ir.edges)
    typed.subtract((v, u) for u, v, _ in _cross_edges(ir))
    out: dict[str, list[tuple[int, str]]] = {}
    for target, sites in dangling_cites.items():
        per_source = Counter(src for _, src in sites)
        kept = [s for s in sites if per_source[s[1]] > typed[(target, s[1])]]
        if kept:
            out[target] = kept
    return out


def _split_target(target: str) -> tuple[str | None, str]:
    """Split 'docs/auth.md#@claim:x' into ('docs/auth.md', '@claim:x').

    Bare IDs (no '#') return (None, target).
    """
    if "#" in target:
        file_spec, node_id = target.split("#", 1)
        return file_spec.strip(), node_id.strip()
    return None, target.strip()


def _split_named(names: Container[str], target: str) -> tuple[str | None, str]:
    """_split_target, except that a declared name binds whole.

    A parser's node IDs and aliases may contain '#' ('spec#intro'): a target
    equal to one of names is never split into a file qualifier. The default
    grammar's IDs and aliases cannot contain '#', so its targets split as before.
    """
    whole = target.strip()
    if whole in names:
        return None, whole
    return _split_target(target)


def _provenance_matches(file_spec: str, source_file: str) -> bool:
    """True when source_file corresponds to file_spec (path-suffix match).

    'recipe.md' matches 'samples/recipe.md' but not 'samples/my-recipe.md'.
    """
    norm_spec = _Path(file_spec).as_posix()
    norm_actual = _Path(source_file).as_posix()
    return norm_actual == norm_spec or norm_actual.endswith("/" + norm_spec)


def build_resolver(ir: GraphIR) -> dict[str, str]:
    """Map each canonical ID and alias to the canonical node ID it names.

    The single workspace-wide resolver (S3 [alias-resolution], EC5 [alias-citation]): built from
    ir.nodes and each node's own NodeAttr.aliases, never from ir.attrs keys.
    An alias equal to another node's canonical ID raises DuplicateNodeError,
    as in the parser and merge(). An alias claimed by more than one
    node is ambiguous and left out, so a target that uses it binds to none
    of them (validate_workspace reports it as E_AMBIGUOUS_TARGET). A target
    equal to a key binds whole, before any '#' file-qualifier split
    (_split_named).
    """
    return _unique_owners(_name_owners(ir))


def _unique_owners(owners: dict[str, set[str]]) -> dict[str, str]:
    """The names that exactly one declared node claims → that node."""
    return {name: next(iter(ids)) for name, ids in owners.items() if len(ids) == 1}


def _name_owners(ir: GraphIR) -> dict[str, set[str]]:
    """Each canonical ID and alias → the declared nodes that claim it."""
    declared = _declared_attrs(ir)
    check_alias_collisions(declared)
    owners: dict[str, set[str]] = {nid: {nid} for nid in ir.nodes}
    for nid, attr in declared.items():
        for alias in attr.aliases if attr else []:
            owners.setdefault(alias, set()).add(nid)
    return owners


def _provenance_mismatch(
    ir: GraphIR, nid: str, file_spec: str | None, root_paths: Mapping[str, str]
) -> tuple[str, str] | None:
    """(cited_file, actual_file) when file_spec names the wrong file, else None.

    file_spec is matched against root_paths[source_file], the file's path from the
    workspace root, when root_paths has it, else against source_file itself
    (EC6 [file-qualified-citation]); actual_file is source_file as recorded.
    """
    attr = _attrs(ir).get(nid)
    actual = attr.source_file if attr else ""
    if not file_spec or not actual:
        return None
    if _provenance_matches(file_spec, root_paths.get(actual, actual)):
        return None
    return file_spec, actual


def resolve_target(
    ir: GraphIR, target: str, *, root_paths: Mapping[str, str] | None = None
) -> str | None:
    """The declared node a target ('@id', '@ALIAS' or 'file.md#@id') names, else None.

    Same resolution as validate_workspace, root_paths included: an unknown or
    ambiguous name, or a file qualifier that names the wrong file, resolves to
    nothing. Edge endpoints that engine.build() auto-creates are never declared.
    A declared name binds whole, before any '#' split.
    """
    return target_resolver(ir, root_paths=root_paths)(target)


def target_resolver(
    ir: GraphIR, *, root_paths: Mapping[str, str] | None = None
) -> Callable[[str], str | None]:
    """resolve_target for one IR, its name owners computed once: for many targets.

    root_paths is validate_workspace's (None: file parts match source_file as
    recorded)."""
    owners = _name_owners(ir)
    unique = _unique_owners(owners)
    paths = root_paths or {}

    def resolve(target: str) -> str | None:
        file_spec, name = _split_named(owners, target)
        nid = unique.get(name)
        if nid is None or _provenance_mismatch(ir, nid, file_spec, paths):
            return None
        return nid

    return resolve


def _bound_endpoint(owners: Container[str], resolver: dict[str, str], target: str) -> str:
    """target bound; an unbound target keeps its bare name.

    A bare name that is no declared name and still contains '#' would split
    again when bound again ('f.md#g.md#x' -> 'g.md#x' -> 'x'), so that target
    keeps its written form instead: binding is a fixed point.
    """
    name = _split_named(owners, target)[1]
    if name in resolver:
        return resolver[name]
    if "#" in name and name not in owners:
        return target.strip()
    return name


def _bound_edge(
    owners: Container[str], resolver: dict[str, str], edge: tuple[str, str, str]
) -> tuple[str, str, str]:
    """edge with its source bound (_bound_source) and its target (_bound_endpoint)."""
    u, v, rel = edge
    return _bound_source(owners, resolver, u), _bound_endpoint(owners, resolver, v), rel


def _restore_workspace_containment(ir: GraphIR) -> None:
    """A locally superseded edge survives if no workspace-bound edge replaces it."""
    if not ir._superseded_containment:
        return
    owners = _name_owners(ir)
    resolver = _unique_owners(owners)
    if len(resolver) == len(owners):  # no new ambiguity can undo local supersession
        return
    pairs = {
        (min(u, v), max(u, v))
        for u, v, _ in (_bound_edge(owners, resolver, edge) for edge in ir.edges)
    }
    for edge in ir._superseded_containment:
        u, v, _ = edge
        pair = min(u, v), max(u, v)
        if pair not in pairs:
            ir.edges.append(edge)
            pairs.add(pair)


def _bound_source(owners: Container[str], resolver: dict[str, str], source: str) -> str:
    """source bound when it names a declared node, else its written form, stripped.

    A source is cut at a '#' file qualifier only when what follows names a
    declared node: the '<file>:root' pseudo-node of
    'x/a#b.md' stays 'x/a#b.md:root', not 'b.md:root'. Binding is a fixed point.
    """
    return resolver.get(_split_named(owners, source)[1], source.strip())


def _ref_key(owners: Container[str], resolver: dict[str, str], target: str) -> str:
    """The refs key a written citation target binds to (bind_targets' rule)."""
    return resolver.get(_split_named(owners, target)[1], target)


def ref_binder(ir: GraphIR) -> Callable[[str], str]:
    """The refs key each written citation target of ir binds to, as bind_targets
    files it: its node's canonical ID (even for a file part that names the wrong
    file), else its written form."""
    owners = _name_owners(ir)
    resolver = _unique_owners(owners)
    return lambda target: _ref_key(owners, resolver, target)


def bind_targets(ir: GraphIR) -> GraphIR:
    """A copy of ir with edge endpoints and citation targets bound.

    Each target goes through build_resolver(): a target equal to a declared
    node ID or alias binds whole; otherwise the 'file.md#'
    qualifier is dropped and an alias becomes its canonical ID. A target that
    binds to no declared node (unknown or ambiguous) keeps its bare name on an
    edge (its written form when that name still contains '#') and its
    written form as a refs key. An edge source binds the same way when it
    names a declared node; any other source keeps its written form, never cut
    at a '#'. Bound edges are a set: each (source, target, relation) triple
    once, first occurrence first, and cross_edges likewise, so it stays a
    subset of edges. ir is not modified; the result is a fixed point (binding
    it again changes nothing). engine.build() calls this.
    """
    owners = _name_owners(ir)
    resolver = _unique_owners(owners)

    def bind(edges: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
        return list(dict.fromkeys(_bound_edge(owners, resolver, e) for e in edges))

    refs: dict[str, list[tuple[int, str]]] = {}
    for target, sites in _refs(ir).items():
        refs.setdefault(_ref_key(owners, resolver, target), []).extend(sites)
    return GraphIR(
        nodes=set(ir.nodes),
        edges=bind(ir.edges),
        attrs=dict(_attrs(ir)),
        refs=refs,
        cross_edges=bind(_cross_edges(ir)),
        relation_classes=dict(_relation_classes(ir)),
    )


def _edge_provenance_mismatches(
    ir: GraphIR,
    owners: Container[str],
    resolver: dict[str, str],
    root_paths: Mapping[str, str],
) -> list[tuple[str, str, str, str]]:
    """The provenance mismatches of the edges that no refs site reports.

    A typed citation is both a refs site and an edge, and is reported once, at
    its site. An edge is reported here, at 'edge:<source>', when it is a copy
    written as an F6 [cross-boundary-edge] block (which has no refs site), or
    when its source has no refs site for its target (a parser that writes no refs).
    """
    sited = {(target, src) for target, sites in _refs(ir).items() for _, src in sites}
    cross = Counter(tuple(e) for e in _cross_edges(ir))
    found: list[tuple[str, str, str, str]] = []
    for u, v, rel in ir.edges:
        edge = (u, v, rel)
        if cross[edge] > 0:
            cross[edge] -= 1
        elif (v, u) in sited:
            continue
        u_name = _split_named(owners, u)[1]
        file_spec, v_name = _split_named(owners, v)
        v_id = resolver.get(v_name)
        mismatch = _provenance_mismatch(ir, v_id, file_spec, root_paths) if v_id else None
        if v_id and mismatch:
            found.append((v_id, *mismatch, f"edge:{resolver.get(u_name) or u.strip()}"))
    return found


def validate_workspace(
    ir: GraphIR, *, root_paths: Mapping[str, str] | None = None
) -> ValidationResult:
    """Validate the edge and citation targets of a workspace IR.

    Checks:
      dangling_cites       — refs whose target resolves to no declared node
      orphan_edges         — edges whose source is no declared node (EC1 [root-level-citation])
      ambiguous_targets    — cited aliases that more than one node declares
                             (FR2 [id-collision] E_AMBIGUOUS_TARGET); bound to none of them
      dangling_edges       — edges with a declared source whose target resolves
                             to no declared node
      provenance_mismatches — file-qualified citation/edge targets (file.md#@id)
                              that exist but live in a different file than specified;
                              one per written target

    Every target is resolved as bind_targets() and engine.build() bind it
    (build_resolver: a declared name binds whole, otherwise 'file.md#'
    prefixes stripped, aliases to canonical IDs;
    EC5 [alias-citation], EC6 [file-qualified-citation], S16 [path-provenance]). ir is not modified, so a second call, or a call on
    bind_targets() output, reports the same findings except the provenance
    mismatches binding has dropped with the file qualifiers.

    root_paths maps a source_file to the file's path from the workspace root (for
    a single document, its file name): the name a file part is matched against
    (EC6 [file-qualified-citation]). The CLI passes it (cli.query.root_relative_names),
    so its findings do not depend on how the path was typed. A library caller
    that leaves it None, or a source_file it does not map, gets the file part
    matched against source_file as recorded, which depends on how the path was
    given to parse().
    """
    paths = root_paths or {}
    owners = _name_owners(ir)
    resolver = _unique_owners(owners)
    claimants = {name: sorted(ids) for name, ids in owners.items() if len(ids) > 1}
    ambiguous_targets: dict[str, list[str]] = {}
    dangling_cites: dict[str, list[tuple[int, str]]] = {}
    dangling_edges: list[tuple[str, str, str]] = []
    orphan_edges: list[tuple[str, str, str]] = []
    provenance_mismatches: list[tuple[str, str, str, str]] = []

    # --- citations (ir.refs) ---
    for target, sites in _refs(ir).items():
        file_spec, name = _split_named(owners, target)
        nid = resolver.get(name)
        if nid is None:
            if name in claimants:
                ambiguous_targets[name] = claimants[name]
            else:
                dangling_cites[target] = sites
            continue
        mismatch = _provenance_mismatch(ir, nid, file_spec, paths)
        if mismatch:
            for ln, src in sites:
                provenance_mismatches.append((nid, *mismatch, f"{src}:{ln}"))

    # --- edges (ir.edges) ---
    provenance_mismatches.extend(_edge_provenance_mismatches(ir, owners, resolver, paths))
    # Each bound triple is one edge, classified once, as first written.
    # The triple is bind_targets()'s (_bound_edge), so both count the same edges.
    classified: set[tuple[str, str, str]] = set()
    written: dict[tuple[str, str, str], list[str]] = {}
    for u, v, rel in ir.edges:
        # A source may hold a '#' (x/a#b.md:root, a plugin's f.md#@claim:b): the split
        # finds the name _bound_source binds, as for a target.
        _, u_name = _split_named(owners, u)
        _, v_name = _split_named(owners, v)
        u_id, v_id = resolver.get(u_name), resolver.get(v_name)

        bound = _bound_edge(owners, resolver, (u, v, rel))
        copies = written.setdefault(bound, [])
        if v not in copies:
            copies.append(v)
        if bound in classified:
            continue
        classified.add(bound)
        # Classified by "source undeclared", never by the source's shape
        if u_id is None:
            orphan_edges.append((u, v, rel))
        elif v_name in claimants:
            ambiguous_targets[v_name] = claimants[v_name]
        elif v_id is None:
            dangling_edges.append((u, v, rel))

    # EC1 [root-level-citation]: an orphan edge any copy of which was written
    # as an F6 [cross-boundary-edge] block is a cross-boundary edge.
    cross = {_bound_edge(owners, resolver, e) for e in _cross_edges(ir)}
    orphan_cross_edges = [
        e for e in orphan_edges if _bound_edge(owners, resolver, e) in cross
    ]

    return ValidationResult(
        dangling_cites=dangling_cites,
        dangling_edges=dangling_edges,
        # A qualified target written twice at one site is one mismatch.
        provenance_mismatches=list(dict.fromkeys(provenance_mismatches)),
        orphan_edges=orphan_edges,
        ambiguous_targets=dict(sorted(ambiguous_targets.items())),
        orphan_cross_edges=orphan_cross_edges,
        dangling_edge_targets=[written[_bound_edge(owners, resolver, e)] for e in dangling_edges],
        untyped_dangling_cites=_untyped_sites(ir, dangling_cites),
    )
