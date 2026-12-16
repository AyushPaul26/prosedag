"""Output adapter registry.

A formatter is any callable: (ir: GraphIR, **kwargs) -> str.

Resolution order:
  1. Built-in names ("json", "mermaid")
  2. Installed entry-points in the "prosedag.formatters" group
  3. Explicit module path ("pkg.module:function")
"""

from __future__ import annotations

import importlib
import importlib.metadata
from collections.abc import Callable
from typing import Any, Protocol

from prosedag.formatters.mermaid import _exception_text, format_mermaid
from prosedag.ir import GraphIR, _attrs, _cross_edges, _refs, _relation_classes


class GraphFormatter(Protocol):
    def __call__(self, ir: GraphIR, **kwargs: Any) -> str: ...


def _format_json(ir: GraphIR, **kwargs: Any) -> str:
    """GraphIR.to_json(), with a missing attrs, refs, cross_edges or relation_classes
    read as empty."""
    return GraphIR(
        ir.nodes, ir.edges, _attrs(ir), _refs(ir), _cross_edges(ir), _relation_classes(ir)
    ).to_json()


_BUILTINS: dict[str, Callable[..., str]] = {
    "json": _format_json,
    "mermaid": format_mermaid,
}


class FormatterError(ValueError):
    """Formatter entry points could not be read, or a plugin or module path failed
    to load."""


def is_builtin_formatter(formatter: str | Callable[..., str]) -> bool:
    """True for a built-in formatter, however get_formatter reached it: by name or
    by a module path such as 'prosedag.formatters.mermaid:format_mermaid'.

    formatter is the callable, or a name, which counts as what get_formatter resolves
    it to; a name get_formatter rejects is False, not an exception.

    A name is resolved through get_formatter, which may import the named module or
    load the entry point, so that module's import-time code runs. A SystemExit (or
    other BaseException that is not an Exception) raised there propagates, as
    get_formatter catches only Exception."""
    if isinstance(formatter, str):
        try:
            formatter = get_formatter(formatter)
        except ValueError:  # includes FormatterError
            return False
    return any(formatter is builtin for builtin in _BUILTINS.values())


def _callable(name: str, formatter: Any) -> Callable[..., str]:
    """*formatter* if it can be called, else FormatterError."""
    if not callable(formatter):
        raise FormatterError(
            f"formatter '{name}' is not callable: {type(formatter).__name__}"
        )
    return formatter


def get_formatter(name: str) -> Callable[..., str]:
    if name in _BUILTINS:
        return _BUILTINS[name]

    # The entry-point lookup and the plugin load are wrapped. Their failure
    # surfaces with its error text, never as an unknown format (Ruff S110) or a
    # raw traceback. Each line writes the exception through _exception_text.
    try:
        entry_points = importlib.metadata.entry_points(group="prosedag.formatters")
    except Exception as e:
        raise FormatterError(
            "cannot read formatter entry points: " + _exception_text(e)
        ) from e
    for ep in entry_points:
        if ep.name == name:
            try:
                loaded: Callable[..., str] = ep.load()
            except Exception as e:
                raise FormatterError(
                    f"cannot load formatter plugin '{name}': " + _exception_text(e)
                ) from e
            return _callable(name, loaded)

    # A module path that does not import, or names no such attribute, is a
    # FormatterError with its error text, not a raw traceback.
    if ":" in name:
        mod_name, func_name = name.split(":", 1)
        try:
            mod = importlib.import_module(mod_name)
            func: Callable[..., str] = getattr(mod, func_name)
        except Exception as e:
            raise FormatterError(
                f"cannot load formatter '{name}': " + _exception_text(e)
            ) from e
        return _callable(name, func)

    raise ValueError(
        f"Unknown format '{name}'. "
        f"Built-ins: {', '.join(_BUILTINS)}. "
        "Or pass a module path: 'pkg.module:function'."
    )
