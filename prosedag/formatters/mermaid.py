"""Mermaid graph TD formatter for prosedag."""

from __future__ import annotations

import re

from prosedag.ir import GraphIR, _attrs, _relation_classes, is_flow


def _sanitize_id(nid: str, cache: dict[str, str]) -> str:
    if nid in cache:
        return cache[nid]
    clean = re.sub(r"[^A-Za-z0-9_]", "_", nid).lstrip("_") or "node"
    if clean[0].isdigit():
        clean = "n" + clean
    base, count = clean, 0
    while clean in cache.values():
        count += 1
        clean = f"{base}_{count}"
    cache[nid] = clean
    return clean


class MermaidLabelError(ValueError):
    """A node's label value or an edge's relation has no str()."""


def _exception_text(e: Exception) -> str:
    """'<Type>: <str(e)>' for an export error; '<Type>' alone when str(e) raises.
    str(e) and the type name are made plain strs
    (str.__str__, as the output path does), so a str subclass's own methods do not
    change or break the line. The name
    is read through type's own __name__ descriptor, the name the class stores, not
    through type(e).__name__, so a metaclass whose __name__ is no str or raises does
    not change or break it either.

    Defined here, not in prosedag.formatters, which imports this module at its top."""
    name = str.__str__(type.__dict__["__name__"].__get__(type(e)))
    try:
        text = str.__str__(str(e))
    except Exception:
        return name
    return name + ": " + text


def _text(value: object, what: str) -> str:
    """str(value), or MermaidLabelError naming *what* if str() raises an Exception,
    the exception written through _exception_text; a BaseException that is not one
    propagates."""
    try:
        return str(value)
    except Exception as e:
        raise MermaidLabelError(f"cannot write {what}: " + _exception_text(e)) from e


def format_mermaid(ir: GraphIR, **kwargs) -> str:
    lines: list[str] = ["```mermaid", "graph TD"]
    cache: dict[str, str] = {}

    # A missing attrs reads as empty. A node without
    # attrs still gets its line, labelled with its ID, after the others and in
    # sorted order, so the output does not depend on set order.
    attrs = _attrs(ir)
    labels = {nid: attr.topic or attr.lead_sentence or nid for nid, attr in attrs.items()}
    labels.update((nid, nid) for nid in sorted(set(ir.nodes) - attrs.keys()))
    for nid, raw in labels.items():
        mid = _sanitize_id(nid, cache)
        # str(): a --parser module's topic need not be a string.
        text = _text(raw, f"the label of '{nid}'")
        label = text[:50].replace('"', "'").replace("[", "(").replace("]", ")")
        lines.append(f'    {mid}["{label}"]')

    classes = _relation_classes(ir)
    for u, v, rel in ir.edges:
        mu = _sanitize_id(u, cache)
        mv = _sanitize_id(v, cache)
        # str(): a --parser module's relation need not be a string.
        text = _text(rel, f"the relation of '{u}' -> '{v}'")
        text = text.replace(chr(34), chr(39))
        # A flow edge is dashed (S17 [causal-acyclicity]); an unnamed relation is causal.
        if is_flow(classes, rel):
            lines.append(f'    {mu} -. "{text}" .-> {mv}')
        else:
            lines.append(f'    {mu} -- "{text}" --> {mv}')

    lines.append("```")
    return "\n".join(lines)
