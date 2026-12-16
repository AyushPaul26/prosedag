"""Formatter registry (prosedag/formatters/__init__.py)."""

from __future__ import annotations

import importlib.metadata
from types import SimpleNamespace
from typing import Any

import pytest

from prosedag.formatters import FormatterError, get_formatter
from prosedag.ir import GraphIR


class _BrokenEntryPoint:
    name = "broken"

    def load(self) -> Any:
        raise ImportError("plugin dependency missing")


def test_broken_plugin_error_surfaces(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ruff S110, P2-37: a plugin that fails to load is a FormatterError with its
    error text, not an unknown format."""
    monkeypatch.setattr(
        importlib.metadata, "entry_points", lambda group: [_BrokenEntryPoint()]
    )
    with pytest.raises(FormatterError) as exc:
        get_formatter("broken")
    assert str(exc.value) == (
        "cannot load formatter plugin 'broken': ImportError: plugin dependency missing"
    )
    assert isinstance(exc.value.__cause__, ImportError)


def test_broken_entry_point_metadata_is_a_formatter_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P2-37: a failing entry_points() lookup is a FormatterError (a ValueError)."""

    def broken(group: str) -> Any:
        raise RuntimeError("bad metadata")

    monkeypatch.setattr(importlib.metadata, "entry_points", broken)
    with pytest.raises(FormatterError, match="RuntimeError: bad metadata"):
        get_formatter("anything")
    assert issubclass(FormatterError, ValueError)


@pytest.mark.parametrize(
    ("name", "cause", "text"),
    [
        ("no_such_module_p3_1:fmt", ModuleNotFoundError, "no_such_module_p3_1"),
        ("json:no_such_fn_p3_1", AttributeError, "no_such_fn_p3_1"),
    ],
)
def test_module_path_failure_is_a_formatter_error(
    name: str, cause: type[Exception], text: str
) -> None:
    """P3-1: a 'pkg.module:fn' whose module does not import, or that names no such
    attribute, is a FormatterError with the error text, not a raw exception."""
    with pytest.raises(FormatterError) as exc:
        get_formatter(name)
    assert str(exc.value).startswith(f"cannot load formatter '{name}': {cause.__name__}: ")
    assert text in str(exc.value)
    assert isinstance(exc.value.__cause__, cause)


class _NonCallableEntryPoint:
    name = "constant"

    def load(self) -> Any:
        return 5


def test_non_callable_formatter_is_a_formatter_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P4-4: a module path or entry point naming a non-callable is a FormatterError
    from get_formatter, not a TypeError when the CLI calls it."""
    with pytest.raises(FormatterError, match="formatter 'json:__name__' is not callable: str"):
        get_formatter("json:__name__")
    monkeypatch.setattr(
        importlib.metadata, "entry_points", lambda group: [_NonCallableEntryPoint()]
    )
    with pytest.raises(FormatterError, match="formatter 'constant' is not callable: int"):
        get_formatter("constant")


def test_module_path_still_resolves() -> None:
    """P3-1 must-hold: a valid 'pkg.module:fn' still returns that function."""
    from prosedag.formatters.mermaid import format_mermaid

    assert get_formatter("prosedag.formatters.mermaid:format_mermaid") is format_mermaid


_NODES = {"@claim:a", "@claim:b"}
_EDGES = [("@claim:a", "@claim:b", "supports")]


def _partial_irs() -> list[Any]:
    """IR objects with only nodes and edges, or with the optional fields None."""
    bare = SimpleNamespace(nodes=_NODES, edges=_EDGES)
    nones = SimpleNamespace(nodes=_NODES, edges=_EDGES, attrs=None, refs=None, cross_edges=None)
    return [bare, nones]


def test_json_formatter_reads_missing_fields_as_empty() -> None:
    """P4-12 (formatter-optional-fields): the json built-in reads a missing attrs,
    refs or cross_edges as empty, with the output of GraphIR(nodes, edges)."""
    expected = GraphIR(_NODES, _EDGES).to_json()
    for ir in _partial_irs():
        assert get_formatter("json")(ir) == expected


def test_mermaid_formatter_reads_missing_fields_as_empty() -> None:
    """P4-12 (formatter-optional-fields): the mermaid built-in reads a missing attrs
    as empty, with the output of GraphIR(nodes, edges)."""
    expected = get_formatter("mermaid")(GraphIR(_NODES, _EDGES))
    for ir in _partial_irs():
        assert get_formatter("mermaid")(ir) == expected


_MERMAID_NO_ATTRS = (
    "from prosedag.formatters import get_formatter\n"
    "from prosedag.ir import GraphIR\n"
    "print(get_formatter('mermaid')(GraphIR(nodes={'@claim:a', '@claim:b', '@risk:c'}, edges=[])))\n"
)


def test_mermaid_gives_every_node_a_line() -> None:
    """P5-36 (formatter-optional-fields): a node without attrs gets a node line,
    labelled with its ID, once; the other lines stay; no dependence on set order."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    from prosedag.ir import NodeAttr

    mermaid = get_formatter("mermaid")
    out = mermaid(GraphIR(nodes={"@claim:a", "@claim:b"}, edges=[])).splitlines()
    assert out[2:4] == ['    claim_a["@claim:a"]', '    claim_b["@claim:b"]']
    attr = NodeAttr(type="Claim", topic="A", lead_sentence="a.")
    with_attrs = GraphIR({"@claim:a"}, [("@claim:a", "@claim:b", "supports")], {"@claim:a": attr})
    before = mermaid(with_attrs).splitlines()
    with_attrs.nodes.add("@claim:z")
    after = mermaid(with_attrs).splitlines()
    assert [line for line in after if "claim_z" not in line] == before
    assert sum("claim_z[" in line for line in after) == 1
    duck = SimpleNamespace(nodes={"@claim:a", "@claim:b"}, edges=[])
    assert mermaid(duck) == mermaid(GraphIR({"@claim:a", "@claim:b"}, []))
    root = Path(__file__).resolve().parents[1]
    outputs = {
        subprocess.run(
            [sys.executable, "-c", _MERMAID_NO_ATTRS],
            env={**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONPATH": str(root)},
            capture_output=True, text=True, check=True,
        ).stdout
        for seed in (0, 1, 42)
    }
    assert len(outputs) == 1, outputs


def test_mermaid_labels_an_edge_with_str_of_its_relation() -> None:
    """Regression (P7-8, mermaid-relation-str): the edge label is str(relation), before
    the escape; a string relation's line is unchanged."""
    from prosedag.formatters.mermaid import format_mermaid

    def edge_line(rel: Any) -> str:
        return format_mermaid(GraphIR(_NODES, [("@claim:a", "@claim:b", rel)])).splitlines()[4]

    assert edge_line(7) == '    claim_a -- "7" --> claim_b'
    assert edge_line(('q"',)) == """    claim_a -- "('q'',)" --> claim_b"""
    assert edge_line('sup"ports') == """    claim_a -- "sup'ports" --> claim_b"""


class _Raising:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def __str__(self) -> str:
        raise self.exc


def test_mermaid_raises_a_value_error_for_a_label_with_no_str() -> None:
    """Regression (P7-20, mermaid-unwritable-label): format_mermaid raises a ValueError
    naming the first value, in output order, whose str() raises an Exception; a
    BaseException that is not one propagates unchanged."""
    from prosedag.formatters.mermaid import format_mermaid
    from prosedag.ir import NodeAttr

    def ir(topics: dict[str, Any], rel: Any = "supports") -> GraphIR:
        attrs = {n: NodeAttr(type="Claim", topic=t, lead_sentence="s.") for n, t in topics.items()}
        return GraphIR(set(attrs), [("@claim:a", "@claim:b", rel)], attrs)

    def message(graph: GraphIR) -> str:
        with pytest.raises(ValueError) as info:
            format_mermaid(graph)
        return str(info.value)

    boom: Any = _Raising(RuntimeError("boom"))
    assert message(ir({"@claim:a": boom, "@claim:b": "B"})) == (
        "cannot write the label of '@claim:a': RuntimeError: boom"
    )
    assert message(ir({"@claim:a": "A", "@claim:b": "B"}, boom)) == (
        "cannot write the relation of '@claim:a' -> '@claim:b': RuntimeError: boom"
    )
    assert message(ir({"@claim:a": "A", "@claim:b": boom, "@claim:c": boom}, boom)) == (
        "cannot write the label of '@claim:b': RuntimeError: boom"
    )
    digits = message(ir({"@claim:a": 10**5000, "@claim:b": "B"}))
    assert digits.startswith("cannot write the label of '@claim:a': ValueError: "), digits
    lead = GraphIR(
        {"@claim:a"}, [], {"@claim:a": NodeAttr(type="Claim", topic="", lead_sentence=boom)}
    )
    assert message(lead) == "cannot write the label of '@claim:a': RuntimeError: boom"
    exit_exc = SystemExit(3)
    with pytest.raises(SystemExit) as raised:
        format_mermaid(ir({"@claim:a": _Raising(exit_exc), "@claim:b": "B"}))
    assert raised.value is exit_exc


def test_unknown_format_still_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unknown format 'nosuch'"):
        get_formatter("nosuch")


def test_is_builtin_formatter_reads_a_name_as_get_formatter_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P6-16): a name counts as what get_formatter resolves it to; a name
    it rejects is False with no exception; the CLI's callable still works."""
    from prosedag.formatters import is_builtin_formatter

    for name in ("json", "mermaid", "prosedag.formatters.mermaid:format_mermaid"):
        assert is_builtin_formatter(name) is True, name
        assert is_builtin_formatter(get_formatter(name)) is True, name
    assert is_builtin_formatter(lambda ir: "") is False
    monkeypatch.setattr(
        importlib.metadata, "entry_points", lambda group: [_BrokenEntryPoint()]
    )
    # A plain ValueError, then a FormatterError each: a failed plugin load, a failed
    # import, a missing attribute, a non-callable; then a formatter that is no built-in.
    for name in ("nosuch", "broken", "no_such_mod:fn", "json:nosuch", "sys:path", "json:dumps"):
        assert is_builtin_formatter(name) is False, name


def test_mermaid_sanitizes_digit_prefixed_and_colliding_node_ids() -> None:
    """Digit-prefixed sanitized IDs gain an 'n' prefix; colliding IDs gain a numeric suffix."""
    from prosedag.formatters.mermaid import format_mermaid
    from prosedag.ir import NodeAttr

    ir = GraphIR(
        nodes={"@123:a", "@claim:a-b", "@claim:a_b"},
        edges=[
            ("@123:a", "@claim:a-b", "supports"),
            ("@claim:a-b", "@claim:a_b", "supports"),
        ],
        attrs={
            "@123:a": NodeAttr(type="123", topic="digit"),
            "@claim:a-b": NodeAttr(type="Claim", topic="dash"),
            "@claim:a_b": NodeAttr(type="Claim", topic="under"),
        },
    )
    out = format_mermaid(ir)
    assert 'n123_a["digit"]' in out, out
    assert 'claim_a_b["dash"]' in out, out
    assert 'claim_a_b_1["under"]' in out, out
    assert 'n123_a -- "supports" --> claim_a_b' in out, out
    assert 'claim_a_b -- "supports" --> claim_a_b_1' in out, out
