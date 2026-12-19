"""Parser contract tests for ProseDAG (specification.md).

Pins all formal behavioral contracts:
- F1 [node-declaration] to F6 [cross-boundary-edge] & AST Matching
- S1 [canonical-id] to S3 [alias-resolution]: ID Construction, slugify-capped(64), and Alias indexing
- S4 [header-grammar], S6 [citation-grammar], S7 [edge-block-grammar]: grammars, delimiters, softbreaks, and inline code handling
- S8 [scope-stack] & S9 [supersession]: ScopeStack, SECTION_LEAD lifecycle, and the Explicit Supersession Rule
- S11 [config-contract] Configuration Contract & S13 [containment-precedence] Precedence Rules
- S10 [hierarchy-dag-separation]: Structural Index (parent_id, children_ids) vs Causal Edges
- X1 [single-document-example]: Worked Examples (storage.md end-to-end)
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import pickle  # noqa: S403
import textwrap
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from prosedag.ir import (
    DuplicateNodeError,
    GraphIR,
    bind_targets,
    build_resolver,
    merge,
    validate_workspace,
)
from prosedag.parsers import markdown_parser
from prosedag.parsers.markdown_parser import (
    _BUNDLED_DEFAULTS,
    ConfigError,
    load_config,
    parse,
    slugify_capped,
)

# ---------------------------------------------------------------------------
# Standard Test Configuration conforming strictly to S11 [config-contract] schema
# ---------------------------------------------------------------------------

_TEST_CONFIG: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "types": [
        "Goal",
        "Claim",
        "Decision",
        "Risk",
        "Constraint",
        "Evidence",
        "Requirement",
        "Question",
        "Sub-question",
    ],
    "qualifiers": {"Sub-question": ["Empirical", "Formal", "Conceptual"]},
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
    ],
    "containment_defaults": [
        {"parent": "Goal", "child": "Decision", "relation": "realized_by"},
        {"parent": "Goal", "child": "Claim", "relation": "supported_by"},
        {"parent": "Decision", "child": "Risk", "relation": "threatened_by"},
        {"parent": "Decision", "child": "Evidence", "relation": "supported_by"},
        {"parent": "Decision", "child": "Constraint", "relation": "constrained_by"},
        {"parent": "Claim", "child": "Evidence", "relation": "supported_by"},
        {"parent": "*", "child": "*", "relation": "contains"},
    ],
}


def _parse_doc(
    text: str, tmp_path: Path, config: dict[str, Any] = _TEST_CONFIG
) -> GraphIR:
    doc = tmp_path / "test_doc.md"
    doc.write_text(textwrap.dedent(text), encoding="utf-8")
    return parse(str(doc), config=config)


# ===========================================================================
# 1. Heading Scoping & Section Boundaries (F1 [node-declaration] to F6 [cross-boundary-edge], S8 [scope-stack] walkthrough)
# ===========================================================================








# ===========================================================================
# 2. Node Declarations, Qualifiers, Aliases & Delimiters (Forms F1 [node-declaration] & F2 [qualified-declaration], S4 [header-grammar])
# ===========================================================================








def _cpu_time_per_call(run: Callable[[], object]) -> float:
    """CPU seconds per call of run: the fastest of up to three readings, each of as many
    calls as take 0.05 s or more, so a fast call does not read 0.0 (P5-70).

    CPU time, not wall clock, so time the process is preempted does not count (P5-66).
    A reading of half a second or more is not repeated.
    """
    best = float("inf")
    for _ in range(3):
        calls, start = 0, time.process_time()
        while (elapsed := time.process_time() - start) < 0.05 or not calls:
            run()
            calls += 1
        best = min(best, elapsed / calls)
        if elapsed >= 0.5:
            break
    return best


def test_cpu_time_per_call_reads_a_fast_call_on_a_coarse_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (P5-70): on a clock that ticks every 1/64 s, as a Windows CPU clock does,
    one 2 ms call can read 0.0, and a ratio of two such readings divides by zero."""
    spent = 0.0

    def call() -> None:
        nonlocal spent
        spent += 0.002

    monkeypatch.setattr(time, "process_time", lambda: int(spent * 64) / 64)
    assert 0.0015 < _cpu_time_per_call(call) < 0.003


def test_header_with_long_alias_tag_run_parses_in_linear_time(tmp_path: Path) -> None:
    """P4-25: a run of alias tags not at the header's end is scanned once, not from every start.

    Sixteen times the tags take 14-19 times the CPU time with the fix and 118-151
    times before it (P5-67, measured idle and under load); the bound sits between.
    """
    small, big = tmp_path / "small.md", tmp_path / "big.md"
    for path, n in ((small, 150), (big, 2400)):
        path.write_text("**Decision (" + " [@a]" * n + " x:** y.\n", encoding="utf-8")
    assert parse(str(small), _TEST_CONFIG).nodes == set()
    ratio = _cpu_time_per_call(lambda: parse(str(big), _TEST_CONFIG)) / _cpu_time_per_call(
        lambda: parse(str(small), _TEST_CONFIG)
    )
    assert ratio < 40














@pytest.mark.parametrize(
    "body",
    ["one\ntwo.", "one  \ntwo.", "one\\\ntwo."],
    ids=["softbreak", "hardbreak-spaces", "hardbreak-backslash"],
)
@pytest.mark.parametrize("item", [False, True], ids=["paragraph", "list-item"])
def test_line_break_in_body_reads_as_one_space(tmp_path: Path, body: str, item: bool) -> None:
    """Regression (P4-13): a line break in a declaration's body is one space, as in the header."""
    text = f"**Claim (A):** {body}"
    doc = tmp_path / "t.md"
    doc.write_text(("- " + text.replace("\n", "\n  ") if item else text) + "\n", encoding="utf-8")
    assert parse(str(doc), _TEST_CONFIG).attrs["@claim:a"].lead_sentence == "one two."


def test_lead_sentence_spans_a_line_break(tmp_path: Path) -> None:
    """Regression (P4-13): a lead sentence, and a citation in it, may wrap across lines."""

    def leads(text: str) -> dict[str, str]:
        doc = tmp_path / "t.md"
        doc.write_text(text, encoding="utf-8")
        return {nid: a.lead_sentence for nid, a in parse(str(doc), _TEST_CONFIG).attrs.items()}

    assert leads(
        "**Claim (A):** first line\nends here. Second sentence.\n\n**Claim (B):**\n\n"
        "**Claim (C):** one line. Second.\n"
    ) == {"@claim:a": "first line ends here.", "@claim:b": "B", "@claim:c": "one line."}
    wrapped = leads("**Claim (A):** a\n[-> @claim:b\n(supports)] rest. More.\n\n**Claim (B):** b.\n")
    one_line = leads("**Claim (A):** a [-> @claim:b (supports)] rest. More.\n\n**Claim (B):** b.\n")
    assert wrapped == one_line
    assert "->" not in wrapped["@claim:a"]
    adr = parse(str(Path(__file__).parent.parent / "samples" / "adr.md"))
    lead = " ".join(a.lead_sentence for a in adr.attrs.values())
    assert "latency must remain" in lead and "Redis for" in lead


def test_lead_sentence_reads_a_run_of_spaces_as_one(tmp_path: Path) -> None:
    """Regression (P5-38): a hard break's space and a removed citation leave no run of
    spaces in the lead sentence; the topic keeps its run (P3-29)."""

    def attr(text: str, nid: str = "@claim:a") -> tuple[str, str]:
        doc = tmp_path / "t.md"
        doc.write_text(text, encoding="utf-8")
        a = parse(str(doc), _TEST_CONFIG).attrs[nid]
        return a.lead_sentence, a.topic

    assert attr("**Claim (A):** one \\\ntwo.\n") == ("one two.", "A")
    assert attr("- **Claim (A):** one \\\n  two.\n") == ("one two.", "A")
    assert attr("**Claim (A):** x [-> @claim:a (supports)] y.\n") == ("x y.", "A")
    assert attr("**Claim (A):** a  b.\n") == ("a b.", "A")
    assert attr("**Claim (A):** a [-> @claim:a]  [→ @claim:a] b.\n") == ("a b.", "A")
    assert attr("**Claim (One \\\nTwo):**\n", "@claim:one-two")[1] == "One  Two"






# ===========================================================================
# 3. Compound Citations (Forms F4 [untyped-citation] & F5 [typed-citation], S6 [citation-grammar])
# ===========================================================================












# ===========================================================================
# 4. Cross-Boundary Edge Blocks (F6 [cross-boundary-edge], S7 [edge-block-grammar])
# ===========================================================================






# ===========================================================================
# 5. AST ScopeStack, Containment & Supersession (S8 [scope-stack], S9 [supersession])
# ===========================================================================


def test_nested_list_item_containment_and_structural_index(tmp_path: Path) -> None:
    """F3 [containment-edge] & S15 [data-model]: Nested list item infers containment edge and populates parent_id."""
    ir = _parse_doc(
        """\
        * **Decision (Primary Storage):** Storage choice.
          * **Risk (Memory Preallocation):** May exhaust virtual address space.
    """,
        tmp_path,
    )
    p_nid = "@decision:primary-storage"
    c_nid = "@risk:memory-preallocation"

    assert p_nid in ir.nodes
    assert c_nid in ir.nodes

    # Containment edge emitted according to containment_defaults (Decision -> Risk: threatened_by)
    assert (p_nid, c_nid, "threatened_by") in ir.edges

    # Structural index populated (S15 [data-model])
    assert ir.attrs[c_nid].parent_id == p_nid
    assert ir.attrs[p_nid].children_ids == [c_nid]


def test_children_ids_is_exact_inverse_of_parent_id(tmp_path: Path) -> None:
    """S15 [data-model]: `children_ids` lists every node whose `parent_id` is this node, and no other (no order promised)."""
    ir = _parse_doc(
        """\
        * **Decision (Primary Storage):** Storage choice.
          * **Risk (Memory Preallocation):** May exhaust virtual address space.
          * **Risk (Disk Exhaustion):** May fill the volume.
            * **Evidence (Volume Benchmark):** Measured fill rate.
          * **Risk (Leader Latency):** May slow re-election.
    """,
        tmp_path,
    )
    p_nid = "@decision:primary-storage"
    children = {"@risk:memory-preallocation", "@risk:disk-exhaustion", "@risk:leader-latency"}

    assert set(ir.attrs[p_nid].children_ids) == children
    assert ir.attrs["@risk:disk-exhaustion"].children_ids == ["@evidence:volume-benchmark"]

    for nid, attr in ir.attrs.items():
        expected = sorted(c for c, a in ir.attrs.items() if a.parent_id == nid)
        assert sorted(attr.children_ids) == expected, nid




# ===========================================================================
# 6. ID Construction & Slugify Invariants (S1 [canonical-id])
# ===========================================================================








# ===========================================================================
# 7. End-to-End Specification Worked Example (X1 [single-document-example] storage.md)
# ===========================================================================




# ===========================================================================
# 8. Config loading (H8)
# ===========================================================================


def test_explicit_missing_config_raises(tmp_path: Path) -> None:
    """Regression (H8): an explicit path never falls back to the defaults."""
    missing = tmp_path / "missing.json"
    with pytest.raises(ConfigError, match="config file not found") as exc:
        load_config(str(missing))
    assert str(missing) in str(exc.value)
    doc = tmp_path / "doc.md"
    doc.write_text("# Doc\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        parse(str(doc), str(missing))


def test_explicit_config_directory_or_empty_path_raises(tmp_path: Path) -> None:
    """R: Config errors: a directory says so; an empty path is named, not '.'."""
    with pytest.raises(ConfigError) as exc:
        load_config(str(tmp_path))
    assert str(exc.value) == f"config path is a directory, not a file: '{tmp_path}'"
    with pytest.raises(ConfigError) as exc:
        load_config("")
    assert str(exc.value) == "config file path is empty: ''"


def test_config_internal_error_is_not_reported_as_invalid_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R: Config errors: only read / JSON / shape errors become ConfigError."""
    config = tmp_path / "c.json"
    config.write_text("{}", encoding="utf-8")

    def broken(raw: Any, origin: str) -> dict[str, Any]:
        raise KeyError("internal bug")

    monkeypatch.setattr(markdown_parser, "_merge_file_config", broken)
    with pytest.raises(KeyError, match="internal bug"):
        load_config(str(config))


def test_explicit_config_not_utf8_raises(tmp_path: Path) -> None:
    config = tmp_path / "c.json"
    config.write_bytes(b'{"types": ["\xff"]}')
    with pytest.raises(ConfigError, match=f"^invalid config file '{config}': "):
        load_config(str(config))


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file"
)
def test_unreadable_config_file_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (P8-11, config-read-error): an OSError reading a config file says
    'cannot be read' with its strerror, as _explicit_config_path does, not 'invalid'."""
    monkeypatch.chdir(tmp_path)
    unread = tmp_path / "unread.json"
    unread.write_text("{}", encoding="utf-8")
    unread.chmod(0)
    try:
        with pytest.raises(ConfigError) as exc:
            load_config("unread.json")
    finally:
        unread.chmod(0o644)
    assert str(exc.value) == "config file cannot be read: 'unread.json': Permission denied"


def test_config_read_error_without_strerror_writes_its_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression (P9-7, config-read-error): an OSError with no strerror writes its
    text in 'cannot be read', not 'None', explicit or discovered, read or stat."""
    monkeypatch.chdir(tmp_path)
    for name in ("ok.json", "graph_config.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    real_read_text, real_stat = Path.read_text, Path.stat

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        if str(self) in ("ok.json", "graph_config.json"):
            raise OSError("boom")
        return real_read_text(self, *args, **kwargs)

    def stat(self: Path, *args: Any, **kwargs: Any) -> os.stat_result:
        if str(self) in ("ok.json", "graph_config.json"):
            raise OSError("weird")
        return real_stat(self, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", read_text)
        with pytest.raises(ConfigError) as exc:
            load_config("ok.json")
        assert str(exc.value) == "config file cannot be read: 'ok.json': boom"
        capsys.readouterr()
        load_config()
        assert capsys.readouterr().err == (
            "Warning: graph_config.json: config file cannot be read: "
            "'graph_config.json': boom\n"
        )
    with monkeypatch.context() as m:
        m.setattr(Path, "stat", stat)
        with pytest.raises(ConfigError) as exc:
            load_config("ok.json")
        assert str(exc.value) == "config file cannot be read: 'ok.json': weird"
        load_config()
        assert capsys.readouterr().err == (
            "Warning: graph_config.json: config file cannot be read: "
            "'graph_config.json': weird\n"
        )


def test_dict_config_merges_qualifiers_like_a_file(tmp_path: Path) -> None:
    """Medium / low: load_config(dict) deep-merges qualifiers, as a file config does."""
    user = {"qualifiers": {"Requirement": ["X"]}}
    path = tmp_path / "c.json"
    path.write_text(json.dumps(user), encoding="utf-8")
    from_dict = load_config(user)["qualifiers"]
    assert from_dict == load_config(str(path))["qualifiers"]
    assert from_dict["Requirement"] == ["X"]
    for type_name in _BUNDLED_DEFAULTS["qualifiers"]:
        assert type_name in from_dict


@pytest.mark.parametrize("text", ['{"qualifiers": ', '{"types": 5}'])
def test_explicit_invalid_config_raises(tmp_path: Path, text: str) -> None:
    """Regression (H8): bad JSON or bad shape is an error, not a warning."""
    config = tmp_path / "bad.json"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid config file") as exc:
        load_config(str(config))
    assert str(config) in str(exc.value)
    assert isinstance(exc.value, ValueError)


_BAD_SHAPES = {
    "not-object": ("[]", "top level must be an object, not list"),
    "string": ('"Claim"', "top level must be an object, not str"),
    "types": ('{"types": "Claim"}', "'types' must be a list of strings"),
    "relations": ('{"relations": [1]}', "'relations' must be a list of strings"),
    "qualifiers": ('{"qualifiers": {"Claim": "X"}}', "'qualifiers' must be an object"),
    "containment": (
        '{"containment_defaults": [{"parent": "*", "child": "*"}]}',
        "'containment_defaults' must be a list of objects",
    ),
    "schema": ('{"$schema": 1}', "'$schema' must be a string"),
}


def test_workspace_root_is_an_unknown_key(tmp_path: Path) -> None:
    """P5-18 (workspace-root-unused): no code reads 'workspace_root', so it is not a
    default and any value loads, ignored, from a dict or a file, like any unknown key."""
    assert "workspace_root" not in load_config({})
    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n")
    expected = parse(str(doc), {}).to_json()
    for value in (".", "/no/such/dir", ["."], 5):
        config = tmp_path / "w.json"
        config.write_text(json.dumps({"workspace_root": value}), encoding="utf-8")
        for source in ({"workspace_root": value}, str(config)):
            assert load_config(source) == {**load_config({}), "workspace_root": value}
            assert parse(str(doc), source).to_json() == expected


@pytest.mark.parametrize("name", list(_BAD_SHAPES))
def test_config_with_wrong_shape_raises(tmp_path: Path, name: str) -> None:
    """config-json-shape: a non-object or a known key of the wrong type is a ConfigError."""
    text, message = _BAD_SHAPES[name]
    config = tmp_path / "bad.json"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(str(config))
    assert str(exc.value).startswith(f"invalid config file '{config}': {message}")
    raw = json.loads(text)
    if isinstance(raw, dict):  # the same check for a dict passed in
        with pytest.raises(ConfigError) as exc:
            load_config(raw)
        assert str(exc.value).startswith(f"invalid config: {message}")


def test_unknown_config_keys_are_ignored() -> None:
    """S14 [immutable-syntax]: only the S11 keys are checked; other keys pass through."""
    assert load_config({"x-note": 1})["x-note"] == 1


def test_discovered_config_with_bad_shape_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """config-json-shape: discovery validates too, and keeps warning and falling back."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text('{"types": 5}', encoding="utf-8")
    cfg = load_config()
    err = capsys.readouterr().err
    assert err.startswith("Warning: graph_config.json: ")
    assert "'types' must be a list of strings" in err
    packaged = Path(markdown_parser.__file__).parent / "graph_config.json"
    assert cfg == load_config(str(packaged))


def test_discovered_invalid_config_still_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Discovery mode (no path given) keeps the warn-and-continue behaviour."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text('{"types": ', encoding="utf-8")
    cfg = load_config()
    assert "Warning: graph_config.json:" in capsys.readouterr().err
    # Next candidate: the packaged config, not an error.
    packaged = Path(markdown_parser.__file__).parent / "graph_config.json"
    assert cfg == load_config(str(packaged))
    # config-defaults-source: the packaged config and the defaults hold the same data.
    assert cfg == _BUNDLED_DEFAULTS


_PACKAGED_CONFIG = Path(markdown_parser.__file__).parent / "graph_config.json"


def test_bundled_defaults_are_the_packaged_config() -> None:
    """P4-54 (config-defaults-source): _BUNDLED_DEFAULTS holds the packaged config's data."""
    assert _BUNDLED_DEFAULTS == json.loads(_PACKAGED_CONFIG.read_text(encoding="utf-8"))


def test_config_omitting_a_key_takes_the_packaged_value(tmp_path: Path) -> None:
    """P4-54 (config-defaults-source): a dict or file is overlaid on the packaged
    config; 'relations' stays open when omitted, 'qualifiers' merge per type."""
    packaged = json.loads(_PACKAGED_CONFIG.read_text(encoding="utf-8"))
    open_vocabulary = {k: v for k, v in packaged.items() if k != "relations"}
    cases: list[tuple[dict[str, Any], dict[str, Any]]] = [
        ({}, open_vocabulary),
        ({"relations": ["supports"]}, {**packaged, "relations": ["supports"]}),
        ({"types": ["Claim"]}, {**open_vocabulary, "types": ["Claim"]}),
        (
            {"qualifiers": {"Requirement": ["X"]}},
            {
                **open_vocabulary,
                "qualifiers": {**packaged["qualifiers"], "Requirement": ["X"]},
            },
        ),
    ]
    for user, expected in cases:
        assert load_config(user) == expected, user
        path = tmp_path / "c.json"
        path.write_text(json.dumps(user), encoding="utf-8")
        assert load_config(str(path)) == expected, user


def _nested_dict(depth: int) -> dict[str, Any]:
    root: dict[str, Any] = {}
    node = root
    for _ in range(depth):
        node["k"] = {}
        node = node["k"]
    return root


_DEEP_LIST = "[" * 600 + "]" * 600
_UNCOPYABLE_CONFIGS = {
    "unknown-key": '{"x": ' + _DEEP_LIST + "}",
    "containment-rule-key": (
        '{"containment_defaults": [{"parent": "*", "child": "*", '
        '"relation": "contains", "x": ' + _DEEP_LIST + "}]}"
    ),
}


def test_config_too_deep_to_copy_is_a_config_error(tmp_path: Path) -> None:
    """P4-2: a config json.loads accepts but deepcopy cannot copy is a ConfigError
    from load_config, parse, lint and lint_text, never a RecursionError."""
    from prosedag.linter import lint, lint_text

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    sources: list[Any] = [_nested_dict(5000)]
    for name, text in _UNCOPYABLE_CONFIGS.items():
        path = tmp_path / f"{name}.json"
        path.write_text(text, encoding="utf-8")
        sources += [json.loads(text), str(path)]
    calls: list[Callable[[Any], object]] = [
        load_config,
        lambda c: parse(str(doc), c),
        lambda c: lint(str(doc), c),
        lambda c: lint_text("**Claim (A):** a.\n", c),
    ]
    for source in sources:
        for call in calls:
            with pytest.raises(ConfigError, match="nested too deeply"):
                call(source)


def _at_depth(frames: int, call: Callable[[], object]) -> object:
    """*call*() run *frames* stack frames deeper than the caller."""
    return call() if frames == 0 else _at_depth(frames - 1, call)


def _loads(source: Any) -> bool:
    try:
        load_config(source)
    except ConfigError:
        return False
    return True


def test_config_nesting_limit_does_not_depend_on_stack_depth(tmp_path: Path) -> None:
    """P5-30: whether a config loads does not depend on the caller's stack depth, so
    the CLI's commands, which load it at different depths, agree."""
    config = tmp_path / "c.json"
    for n in range(10, 800, 10):
        config.write_text('{"x": ' + "[" * n + "]" * n + "}", encoding="utf-8")
        assert _loads(str(config)) == _at_depth(400, lambda: _loads(str(config))), n


def test_shared_value_counts_at_its_deepest_path_and_a_cycle_is_too_deep() -> None:
    """P6-12, config-cycle: the depth of a shared value does not depend on the key
    order, and a config that holds a cycle has no finite depth."""
    shallow: list[Any] = []
    for _ in range(59):
        shallow = [shallow]
    deep = shallow
    for _ in range(48):
        deep = [deep]
    for config in ({"a": shallow, "b": deep}, {"b": deep, "a": shallow}):
        with pytest.raises(ConfigError, match="nested too deeply"):
            load_config(config)
    assert load_config({"a": shallow, "b": shallow, "c": [shallow]})["a"] == shallow
    cycle: dict[str, Any] = {}
    cycle["self"] = cycle
    with pytest.raises(ConfigError, match="nested too deeply"):
        load_config(cycle)


def test_loaded_config_is_not_validated_or_copied_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P5-30, P5-34: parse, lint and lint_text use a config load_config returned as it
    is: no second validation (a ConfigError naming no file) and no per-file copy."""
    from prosedag.linter import lint, lint_text

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n")
    config = tmp_path / "c.json"
    config.write_text('{"x": [[1]], "relations": ["supports"]}', encoding="utf-8")
    cfg = load_config(str(config))
    expected = (parse(str(doc), {"x": [[1]], "relations": ["supports"]}).to_json(),)

    def no_second_validation(raw: Any, origin: str) -> dict[str, Any]:
        raise AssertionError(f"validated again: {origin}")

    monkeypatch.setattr(markdown_parser, "_validate_config", no_second_validation)
    assert (parse(str(doc), cfg).to_json(),) == expected
    assert lint(str(doc), cfg) == []
    assert lint_text(doc.read_text(), cfg) == []


def test_changed_loaded_config_is_validated_again(tmp_path: Path) -> None:
    """P6-10, loaded-config-mutation: a top-level change of a load_config result clears
    its mark before dict's method runs, so parse, lint and lint_text validate it again
    at every call, and it reads like the same content in a plain dict."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")

    def outcome(config: dict[str, Any]) -> object:
        try:
            return (
                parse(str(doc), config).to_json(),
                lint(str(doc), config),
                lint_text(text, config),
            )
        except ConfigError as e:
            return str(e)

    def assign(c: dict[str, Any]) -> None:
        c["relations"] = ["supports"]

    def delete(c: dict[str, Any]) -> None:
        del c["types"]

    def merge(c: dict[str, Any]) -> None:
        before = c
        c |= {"x": 5}
        assert c is before

    changes: dict[str, Callable[[dict[str, Any]], object]] = {
        "__setitem__": assign,
        "__delitem__": delete,
        "pop": lambda c: c.pop("types"),
        "popitem": lambda c: c.popitem(),
        "clear": lambda c: c.clear(),
        "update": lambda c: c.update({"x": 5}),
        "setdefault": lambda c: c.setdefault("x", 5),
        "__ior__": merge,
    }
    for name, change in changes.items():
        cfg = load_config()
        change(cfg)
        for _ in range(2):  # the mark stays off: every call merges the defaults again
            assert markdown_parser._config_in_use(cfg) is not cfg, name
            assert outcome(cfg) == outcome(dict(cfg)), name

    def merge_halfway(c: dict[str, Any]) -> None:
        c |= [("types", 5), 1]  # type: ignore[list-item]

    halfway: dict[str, Callable[[dict[str, Any]], object]] = {
        "update": lambda c: c.update([("types", 5), 1]),  # type: ignore[list-item]
        "__ior__": merge_halfway,
    }
    for name, change in halfway.items():
        cfg = load_config()
        with pytest.raises(TypeError):
            change(cfg)
        assert cfg["types"] == 5, name
        with pytest.raises(ConfigError, match="'types' must be"):
            parse(str(doc), cfg)

    changed = load_config()
    changed["types"] = 5
    calls: list[Callable[[Any], object]] = [
        lambda c: parse(str(doc), c),
        lambda c: lint(str(doc), c),
        lambda c: lint_text(text, c),
    ]
    for made in (
        changed,
        copy.copy(changed),
        copy.deepcopy(changed),
        pickle.loads(pickle.dumps(changed)),  # noqa: S301
    ):
        for call in calls:
            with pytest.raises(ConfigError, match="'types' must be"):
                call(made)
    plain = load_config()
    for made in (dict(plain), plain.copy(), plain | {"x": 1}):
        assert type(made) is dict
    with pytest.raises(TypeError):
        plain.fromkeys(["types"], 5)


def test_unchanged_loaded_config_is_the_object_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P6-14, P5-34: parse, lint and lint_text make no copy of an unchanged load_config
    result, whole or per file: it is the object they use."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")
    cfg = load_config()

    def no_copy(value: Any, memo: Any = None) -> Any:
        raise AssertionError("copied")

    with monkeypatch.context() as patched:
        patched.setattr(copy, "deepcopy", no_copy)
        assert parse(str(doc), cfg).nodes == {"@claim:a", "@claim:b"}
        assert lint(str(doc), cfg) == []
        assert lint_text(text, cfg) == []
    assert markdown_parser._config_in_use(cfg) is cfg


def test_loaded_config_update_takes_a_self_keyword() -> None:
    """P7-24: update takes self positional-only, so a keyword named self is a key, as on
    a dict."""
    for expected, args, kwargs in (
        (1, (), {"self": 1}),
        (2, ({"self": 1},), {"self": 2}),
    ):
        cfg = load_config()
        plain = dict(cfg)
        assert cfg.update(*args, **kwargs) is None
        plain.update(*args, **kwargs)
        assert cfg["self"] == expected
        assert cfg == plain
        assert not cfg._validated  # type: ignore[attr-defined]


# Calls of _LoadedConfig's eight mutators, as (name, args, kwargs): normal ones and
# ones that fail on their arguments or halfway (loaded-config-dict-errors).
_MUTATOR_CALLS: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = [
    ("__setitem__", ("x", 1), {}),
    ("__setitem__", (), {"key": "x", "value": 1}),
    ("__setitem__", ("x",), {}),
    ("__setitem__", ("x", 1, 2), {}),
    ("__setitem__", ([], 1), {}),
    ("__delitem__", ("types",), {}),
    ("__delitem__", ("missing",), {}),
    ("__delitem__", (), {"key": "types"}),
    ("__delitem__", (), {}),
    ("pop", ("types",), {}),
    ("pop", ("missing",), {}),
    ("pop", ("missing", 1), {}),
    ("pop", ("types", 1), {}),
    ("pop", ("t",), {"default": 1}),
    ("pop", (), {"key": "types"}),
    ("pop", (), {}),
    ("pop", ("a", "b", "c"), {}),
    ("popitem", (), {}),
    ("popitem", (1,), {}),
    ("popitem", (), {"x": 1}),
    ("clear", (), {}),
    ("clear", (1,), {}),
    ("clear", (), {"x": 1}),
    ("update", ({"x": 5},), {}),
    ("update", ([("x", 5)],), {}),
    ("update", (), {"types": 5}),
    ("update", (), {"self": 1}),
    ("update", ({"self": 1},), {"self": 2}),
    ("update", ([("types", 5), 1],), {}),
    ("update", (5,), {}),
    ("update", ({}, {}), {}),
    ("setdefault", ("x", 5), {}),
    ("setdefault", ("x",), {}),
    ("setdefault", ("types", 5), {}),
    ("setdefault", ("x",), {"default": 5}),
    ("setdefault", (), {}),
    ("setdefault", ([], 5), {}),
    ("__ior__", ({"x": 5},), {}),
    ("__ior__", ([("x", 5)],), {}),
    ("__ior__", ([("types", 5), 1],), {}),
    ("__ior__", (), {"other": {}}),
    ("__ior__", (), {}),
    ("__ior__", ({}, {}), {}),
    ("__ior__", (5,), {}),
]


def _mutator_outcome(
    mapping: dict[str, Any], name: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> tuple[object, ...]:
    """What getattr(*mapping*, *name*)(*args, **kwargs) returns or raises, and the
    content after it; a dict's error text names the class as _LoadedConfig's does."""
    try:
        result = getattr(mapping, name)(*args, **kwargs)
    except Exception as e:  # noqa: BLE001  # compared with dict's own
        text = str(e) if type(mapping) is not dict else str(e).replace("dict.", "_LoadedConfig.")
        return ("raised", type(e), text, copy.deepcopy(dict(mapping)))
    returned = "itself" if result is mapping else result
    return ("returned", returned, copy.deepcopy(dict(mapping)))


def test_loaded_config_mutators_take_and_raise_what_dict_does() -> None:
    """P7-25, loaded-config-dict-errors: each mutator of a load_config result returns,
    raises (type and text, the class named _LoadedConfig) and leaves what dict's method
    does on a plain dict with the same content, and clears the mark, also when the call
    fails on its arguments."""
    for name, args, kwargs in _MUTATOR_CALLS:
        cfg = load_config()
        plain = copy.deepcopy(dict(cfg))
        case = (name, args, kwargs)
        assert _mutator_outcome(cfg, *case) == _mutator_outcome(plain, *case), case
        assert not cfg._validated, case  # type: ignore[attr-defined]


@dataclasses.dataclass
class _ConfigHolder:
    cfg: dict[str, Any]


def _reinit(c: Any, merged: Any) -> Any:
    c.__init__(merged)
    return c


def _pickled(protocol: int) -> Callable[[Any], Any]:
    """A pickle round trip at *protocol*."""
    return lambda c: pickle.loads(pickle.dumps(c, protocol))  # noqa: S301


def _config_rebuilds() -> dict[str, Callable[[Any], Any]]:
    """The routes that rebuild a config with the same content, by name; the last two
    run __init__ again on the config itself (loaded-config-mark)."""
    routes: dict[str, Callable[[Any], Any]] = {
        "type(c)(c)": lambda c: type(c)(c),
        "_LoadedConfig(dict(c))": lambda c: markdown_parser._LoadedConfig(dict(c)),
        "copy.copy": copy.copy,
        "copy.deepcopy": copy.deepcopy,
        "dataclasses.asdict": lambda c: dataclasses.asdict(_ConfigHolder(c))["cfg"],
    }
    for p in range(pickle.HIGHEST_PROTOCOL + 1):
        routes[f"pickle {p}"] = _pickled(p)
    routes["c.__init__({})"] = lambda c: _reinit(c, {})
    routes["c.__init__(c)"] = lambda c: _reinit(c, c)
    return routes


def test_every_load_config_result_is_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P7-26, loaded-config-mark: load_config marks every result, from the bundled
    defaults, the packaged (or the amalgam's embedded) config, a dict, an explicit file
    and a discovered one, so parse, lint and lint_text use it as it is."""
    config = tmp_path / "c.json"
    config.write_text('{"relations": ["supports"]}', encoding="utf-8")
    results = [load_config(), load_config({}), load_config(str(config))]
    monkeypatch.chdir(tmp_path)
    results.append(load_config())  # no cwd config: the packaged or embedded one
    (tmp_path / "graph_config.json").write_text("{}", encoding="utf-8")
    results.append(load_config())
    (tmp_path / "graph_config.json").unlink()
    monkeypatch.setattr(markdown_parser, "__file__", str(tmp_path / "markdown_parser.py"))
    results.append(load_config())  # no packaged config either: the bundled defaults
    for cfg in results:
        assert type(cfg) is markdown_parser._LoadedConfig
        assert markdown_parser._config_in_use(cfg) is cfg


def test_rebuilt_loaded_config_is_unmarked_and_validated_again(tmp_path: Path) -> None:
    """P7-26, loaded-config-mark: only load_config sets the mark, so a config rebuilt
    with the same content (its type called, a copy, a pickle at any protocol, asdict,
    __init__ run again) is unmarked, and reads in parse, lint and lint_text as the
    same content in a plain dict."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")

    def outcome(config: dict[str, Any]) -> object:
        try:
            return (
                parse(str(doc), config).to_json(),
                lint(str(doc), config),
                lint_text(text, config),
            )
        except ConfigError as e:
            return str(e)

    def delete(c: dict[str, Any]) -> None:
        del c["types"]

    def assign(c: dict[str, Any]) -> None:
        c["types"] = 5

    for name, rebuild in _config_rebuilds().items():
        cfg = load_config()
        content = copy.deepcopy(dict(cfg))
        made = rebuild(cfg)
        assert type(made) is markdown_parser._LoadedConfig, name
        assert made == content, name
        assert not made._validated, name
        assert markdown_parser._config_in_use(made) is not made, name
        for change in (delete, assign):
            changed = load_config()
            change(changed)
            made = rebuild(changed)
            assert not made._validated, name
            assert outcome(made) == outcome(dict(made)), name
    changed = load_config()
    delete(changed)
    assert {"@claim:a", "@claim:b"} <= parse(str(doc), type(changed)(changed)).nodes
    assign(changed)
    with pytest.raises(ConfigError, match="'types' must be"):
        parse(str(doc), dataclasses.asdict(_ConfigHolder(changed))["cfg"])


def test_config_in_use_leaves_the_callers_dict_unchanged(tmp_path: Path) -> None:
    """P7-32, R11: parse, lint and lint_text merge a plain dict config into a new
    result and leave the caller's dict as it was."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")
    calls: dict[str, Callable[[Any], object]] = {
        "parse": lambda c: parse(str(doc), c),
        "lint": lambda c: lint(str(doc), c),
        "lint_text": lambda c: lint_text(text, c),
    }
    for name, call in calls.items():
        user: dict[str, Any] = {"relations": ["supports"], "x": [1]}
        call(user)
        assert user == {"relations": ["supports"], "x": [1]}, name
        assert type(user) is dict, name


def test_changed_loaded_config_reads_as_dict_after_each_mutator(tmp_path: Path) -> None:
    """P7-32, loaded-config-mutation: after a keyword-only update, a pop, popitem or
    setdefault, the config is validated again and reads as a plain dict; the mutators
    return dict's values, and a pickle at protocols 0 and 1 is unmarked too."""
    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    cfg = load_config()
    cfg.update(types=5)
    with pytest.raises(ConfigError, match="'types' must be"):
        parse(str(doc), cfg)
    cfg = load_config()
    assert cfg.setdefault("types", 5) == load_config()["types"]
    assert cfg.setdefault("x", 5) == 5
    assert cfg.pop("x") == 5
    assert cfg.pop("x", 6) == 6
    with pytest.raises(KeyError):
        cfg.pop("missing")
    last = list(load_config().items())[-1]
    assert cfg.popitem() == last
    assert markdown_parser._config_in_use(cfg) is not cfg
    assert parse(str(doc), cfg).to_json() == parse(str(doc), dict(cfg)).to_json()
    for protocol in (0, 1):
        made = pickle.loads(pickle.dumps(load_config(), protocol))  # noqa: S301
        assert made == load_config(), protocol
        assert markdown_parser._config_in_use(made) is not made, protocol


class _SubConfig(markdown_parser._LoadedConfig):
    """A _LoadedConfig subclass, at module level so pickle finds it."""


def test_copy_and_pickle_keep_instance_attributes_but_not_the_mark() -> None:
    """Regression (P8-24, loaded-config-mark): a copy, a deepcopy and a pickle at every
    protocol keep the instance attributes, a subclass's too, and stay unmarked."""
    routes: dict[str, Callable[[Any], Any]] = {
        "copy.copy": copy.copy,
        "copy.deepcopy": copy.deepcopy,
    }
    for p in range(pickle.HIGHEST_PROTOCOL + 1):
        routes[f"pickle {p}"] = _pickled(p)
    for name, route in routes.items():
        cfg = load_config()
        cfg.note = "x"  # type: ignore[attr-defined]
        made = route(cfg)
        assert type(made) is markdown_parser._LoadedConfig, name
        assert vars(made).get("note") == "x", name
        assert made == cfg, name
        assert markdown_parser._config_in_use(made) is not made, name
        assert markdown_parser._config_in_use(cfg) is cfg, name

        sub = _SubConfig(dict(load_config()))
        sub._validated = True
        sub.extra = [1]  # type: ignore[attr-defined]
        made = route(sub)
        assert type(made) is _SubConfig, name
        assert vars(made).get("extra") == [1], name
        assert made == sub, name
        assert markdown_parser._config_in_use(made) is not made, name


def _recording_read(name: str, readers: list[object]) -> Callable[..., Any]:
    """dict's method *name*, appending the mapping it reads to *readers*."""
    original = getattr(dict, name)

    def read(self: Any, *args: Any) -> Any:
        readers.append(self)
        return original(self, *args)

    return read


def test_parse_and_lint_read_the_unchanged_loaded_config_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P7-33, P5-34: parse, lint and lint_text read an unchanged load_config result
    itself, never a copy of it (dict(), a JSON or a pickle round trip)."""
    from prosedag.linter import lint, lint_text

    text = "**Claim (A):** a. [-> @claim:b (supports)]\n\n**Claim (B):** b.\n"
    doc = tmp_path / "a.md"
    doc.write_text(text, encoding="utf-8")
    cfg = load_config()
    readers: list[object] = []
    for name in ("get", "__getitem__", "__contains__"):
        monkeypatch.setattr(markdown_parser._LoadedConfig, name, _recording_read(name, readers))
    calls: dict[str, Callable[[], object]] = {
        "parse": lambda: parse(str(doc), cfg).nodes,
        "lint": lambda: lint(str(doc), cfg),
        "lint_text": lambda: lint_text(text, cfg),
    }
    expected = {"parse": {"@claim:a", "@claim:b"}, "lint": [], "lint_text": []}
    for name, call in calls.items():
        readers.clear()
        assert call() == expected[name], name
        assert readers, name
        assert all(reader is cfg for reader in readers), name


_TOO_DEEP = (
    "invalid config: a value is nested too deeply "
    "(more than 100 levels of objects and arrays)"
)


def _nest(levels: int, kinds: tuple[type[Any], ...]) -> Any:
    """*levels* nested containers, the outermost first of *kinds* (cycled); a dict
    kind holds the next level under the key 'k'."""
    value: Any = kinds[(levels - 1) % len(kinds)]()
    for i in range(levels - 2, -1, -1):
        kind = kinds[i % len(kinds)]
        value = kind({"k": value}) if issubclass(kind, dict) else kind([value])
    return value


def test_config_cycle_through_a_tuple_is_too_deep(tmp_path: Path) -> None:
    """P7-29, config-cycle-tuples: the depth and cycle walk enters tuples as it enters
    lists, so a cycle through a tuple is the ConfigError 'nested too deeply' from
    load_config, parse, lint and lint_text, after a shape error, and a value nested
    through tuples loads exactly when the same nesting of lists does."""
    from prosedag.linter import lint, lint_text

    doc = tmp_path / "a.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    through_tuple: dict[str, Any] = {}
    through_tuple["t"] = (through_tuple,)
    list_cycle: list[Any] = []
    list_cycle.append((list_cycle,))
    nested: dict[str, Any] = {}
    nested["x"] = [({"y": nested},)]
    calls: list[Callable[[Any], object]] = [
        load_config,
        lambda c: parse(str(doc), c),
        lambda c: lint(str(doc), c),
        lambda c: lint_text("**Claim (A):** a.\n", c),
    ]
    for config in (through_tuple, {"x": list_cycle}, nested):
        for call in calls:
            with pytest.raises(ConfigError) as exc:
                call(config)
            assert str(exc.value) == _TOO_DEEP
    through_tuple["types"] = 5
    with pytest.raises(ConfigError, match="'types' must be"):
        load_config(through_tuple)
    for levels in (98, 99, 100, 101):
        expected = _loads({"x": _nest(levels, (list,))})
        assert expected == (levels <= 99), levels
        for kinds in ((tuple,), (list, tuple), (tuple, list), (tuple, dict)):
            assert _loads({"x": _nest(levels, kinds)}) == expected, (levels, kinds)


class _SubList(list):
    pass


class _SubTuple(tuple):
    __slots__ = ()


class _CountedList(list):
    """A list that counts how often it is iterated, all instances together, and fails
    past _CountedList.limit, so a walk that enters a shared value once per path stops
    instead of running for 2**levels steps."""

    iterated = 0
    limit = 1000

    def __iter__(self) -> Iterator[Any]:
        type(self).iterated += 1
        if type(self).iterated > type(self).limit:
            raise AssertionError("a shared value was entered once per path")
        return super().__iter__()

    def __repr__(self) -> str:  # list's repr takes every path, as pytest's report would
        return f"<_CountedList of {len(self)}>"


def test_config_nesting_limit_is_100_levels_whatever_the_containers() -> None:
    """P7-31, P6-12: a config nested 100 levels deep loads and one 101 levels deep is a
    ConfigError, the top-level object being level 1, through objects, arrays and
    tuples alike."""
    for kinds in ((dict,), (dict, list), (dict, tuple), (dict, list, tuple, dict)):
        assert _loads(_nest(100, kinds)), kinds
        assert not _loads(_nest(101, kinds)), kinds
        with pytest.raises(ConfigError) as exc:
            load_config(_nest(101, kinds))
        assert str(exc.value) == _TOO_DEEP
    assert _loads({"a": _nest(99, (list,)), "b": _nest(98, (tuple,))})
    assert not _loads({"a": _nest(99, (list,)), "b": [_nest(100, (tuple,))]})


def test_config_walk_enters_each_shared_value_once() -> None:
    """P7-31, P6-12: a value shared by many paths is entered once, so x = [x, x] nested
    98 times (2**98 paths) loads at once, and is copied once."""
    shared = _CountedList()
    for _ in range(98):
        shared = _CountedList([shared, shared])
    _CountedList.iterated = 0
    loaded = load_config({"x": shared})
    assert _CountedList.iterated <= 2 * 99  # the walk and the copy, once per list
    assert loaded["x"][0] is loaded["x"][1]  # the copy shares as the original does
    _CountedList.iterated = 0
    shared = _CountedList([shared, shared])  # 101 levels: too deep, still at once
    with pytest.raises(ConfigError) as exc:
        load_config({"x": shared})
    assert str(exc.value) == _TOO_DEEP
    assert _CountedList.iterated <= 100


def test_config_walk_reads_dict_and_sequence_subclasses() -> None:
    """P7-31, P6-12: a dict subclass (such as an OrderedDict, the config itself or a
    value in it) is walked by its values, and list and tuple subclasses by their items,
    at every level."""
    for kinds in (
        (OrderedDict,),
        (dict, OrderedDict),
        (dict, _SubList),
        (dict, _SubTuple),
        (OrderedDict, _SubList, _SubTuple),
    ):
        assert _loads(_nest(100, kinds)), kinds
        assert not _loads(_nest(101, kinds)), kinds
    cycle: Any = _SubList()
    cycle.append(_SubTuple([OrderedDict(k=cycle)]))
    assert not _loads(OrderedDict(x=cycle))


def test_discovered_config_too_deep_to_copy_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """P4-2: discovery warns on such a config and falls back to the packaged one."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text(
        _UNCOPYABLE_CONFIGS["unknown-key"], encoding="utf-8"
    )
    cfg = load_config()
    err = capsys.readouterr().err
    assert err.startswith("Warning: graph_config.json: ")
    assert "nested too deeply" in err
    assert cfg == load_config(str(_PACKAGED_CONFIG))


def test_discovery_propagates_a_non_config_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """P4-3: discovery warns and falls back on a ConfigError only; any other error
    from validation (a bug) propagates instead of reading as a bad config."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "graph_config.json").write_text("{}", encoding="utf-8")
    cwd_config = Path("graph_config.json")
    validate = markdown_parser._validate_config

    def broken(raw: Any, origin: str) -> dict[str, Any]:
        if origin == f"config file '{cwd_config}'":
            raise ValueError("internal bug")
        return validate(raw, origin)

    monkeypatch.setattr(markdown_parser, "_validate_config", broken)
    with pytest.raises(ValueError, match="internal bug") as exc:
        load_config()
    assert not isinstance(exc.value, ConfigError)
    assert capsys.readouterr().err == ""

    def config_error(raw: Any, origin: str) -> dict[str, Any]:
        if origin == f"config file '{cwd_config}'":
            raise ConfigError("bad shape")
        return validate(raw, origin)

    monkeypatch.setattr(markdown_parser, "_validate_config", config_error)
    assert load_config() == load_config(str(_PACKAGED_CONFIG))
    assert capsys.readouterr().err == "Warning: graph_config.json: bad shape\n"


_UNDECODABLE_CONFIGS = {
    "int-digits": ('{"x": 1' + "0" * 5000 + "}", "Exceeds the limit"),  # ValueError
    "deep": ("[" * 20000 + "]" * 20000, "recursion"),  # RecursionError
}


@pytest.mark.parametrize("name", list(_UNDECODABLE_CONFIGS))
def test_explicit_undecodable_config_raises(tmp_path: Path, name: str) -> None:
    """P3-2: every json.loads failure of an explicit config is a ConfigError."""
    text, message = _UNDECODABLE_CONFIGS[name]
    config = tmp_path / "big.json"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(str(config))
    assert str(exc.value).startswith(f"invalid config file '{config}': ")
    assert message in str(exc.value)


@pytest.mark.parametrize("name", list(_UNDECODABLE_CONFIGS))
def test_discovered_undecodable_config_warns_and_falls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    """P3-2: a discovered config json.loads cannot decode warns and falls back."""
    monkeypatch.chdir(tmp_path)
    text, message = _UNDECODABLE_CONFIGS[name]
    (tmp_path / "graph_config.json").write_text(text, encoding="utf-8")
    cfg = load_config()
    err = capsys.readouterr().err
    assert err.startswith("Warning: graph_config.json: ")
    assert message in err
    packaged = Path(markdown_parser.__file__).parent / "graph_config.json"
    assert cfg == load_config(str(packaged))


_FIXTURES = Path(__file__).parent / "fixtures"


def test_in_file_duplicate_id_raises() -> None:
    """Regression (D1): a repeated canonical ID in one file is fatal."""
    doc = _FIXTURES / "duplicate_slug_ids.md"
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        parse(str(doc))
    msg = str(exc.value)
    assert "'@claim:same'" in msg
    assert f"'same' ({doc}:7)" in msg
    assert f"'same' ({doc}:8)" in msg
    assert isinstance(exc.value, ValueError)


def test_cross_file_duplicate_id_raises(tmp_path: Path) -> None:
    """D1: merge() raises the same error type as the parser."""
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# A\n\n**Claim (same):** one.\n", encoding="utf-8")
    b.write_text("# B\n\n**Claim (same):** two.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        merge([parse(str(a)), parse(str(b))])
    assert f"({a}:3)" in str(exc.value)
    assert f"({b}:3)" in str(exc.value)








def _parse_text(tmp_path: Path, text: str) -> GraphIR:
    doc = tmp_path / "t.md"
    doc.write_text(text, encoding="utf-8")
    return parse(str(doc))














@pytest.mark.parametrize("alias_first",[False, True], ids=["canonical-first", "alias-first"])
def test_in_file_alias_equal_to_canonical_id_raises(
    tmp_path: Path, alias_first: bool
) -> None:
    """Regression (alias-canonical-collision): in-file, in either order, naming both nodes."""
    a = "**Claim (A):** a."
    c = "**Claim (C) [@claim:a]:** c."
    doc = tmp_path / "t.md"
    blocks = [c, a] if alias_first else [a, c]
    doc.write_text("# Doc\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        parse(str(doc))
    msg = str(exc.value)
    a_line, c_line = (5, 3) if alias_first else (3, 5)
    assert "Colliding ID '@claim:a'" in msg
    assert f"'A' ({doc}:{a_line})" in msg
    assert f"'C' ({doc}:{c_line})" in msg


def test_cross_file_alias_equal_to_canonical_id_raises(tmp_path: Path) -> None:
    """Regression (alias-canonical-collision): merge() and the workspace resolver both reject it."""
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# A\n\n## **Claim (Old name):** old.\n", encoding="utf-8")
    b.write_text("# B\n\n**Claim (New name) [@claim:old-name]:** new.\n", encoding="utf-8")
    irs = [parse(str(b)), parse(str(a))]
    with pytest.raises(DuplicateNodeError, match="^E_DUPLICATE_NODE_ID:") as exc:
        merge(irs)
    msg = str(exc.value)
    assert f"'Old name' ({a}:3)" in msg
    assert msg.index(f"({a}:3)") < msg.index(f"({b}:3)")
    # A parser that skips merge() still hits the same check in the resolver.
    ir = GraphIR(
        nodes=irs[0].nodes | irs[1].nodes,
        attrs={n: i.attrs[n] for i in irs for n in i.nodes},
    )
    with pytest.raises(DuplicateNodeError, match="'@claim:old-name'"):
        build_resolver(ir)


def test_canonical_form_alias_resolves(tmp_path: Path) -> None:
    """alias-canonical-collision: a canonical-form alias that no node owns resolves to its declarer."""
    doc = tmp_path / "t.md"
    doc.write_text(
        "# Doc\n\n**Sub-question (Q) [@oq:legacy-truncated-slug]:** q.\n\n"
        "**Claim (A) [@claim:a]:** own ID as alias. "
        "[-> @oq:legacy-truncated-slug (supports)]\n",
        encoding="utf-8",
    )
    ir = parse(str(doc))
    assert build_resolver(ir)["@oq:legacy-truncated-slug"] == "@sub-question:q"
    assert validate_workspace(ir).dangling_edges == []
    assert ("@claim:a", "@sub-question:q", "supports") in bind_targets(ir).edges


# P2-26 (decision inline-prose-stream, S6 *Inline prose stream*): the cases of
# local_docs/archived/pass1/link_text_citations.md, as (case text, edge expected).
# `{arrow}` is `-> ` for the parser and `->` for the linter parity check.
INLINE_PROSE_CASES = {
    "link-text": ("[{arrow}@claim:x (supports)](https://e.com)", True),
    "nested-in-link-text": ("[see [{arrow}@claim:x (supports)]](u)", True),
    "reference-link": ("[{arrow}@claim:x (supports)][r]\n\n[r]: https://e.com", True),
    "shortcut-plus-definition": (
        "[{arrow}@claim:x (supports)]\n\n[{arrow}@claim:x (supports)]: https://e.com",
        True,
    ),
    "link-title": ('[docs](https://e.com "[{arrow}@claim:x (supports)]")', False),
    "image-alt": ("![{arrow}@claim:x (supports)](i.png)", False),
    "autolink": ("<https://e.com/[{arrow}@claim:x (supports)]>", False),
    "html-attribute": ('<span title="[{arrow}@claim:x (supports)]">t</span>', False),
    "between-html-tags": ("<span>[{arrow}@claim:x (supports)]</span>", True),
}


def inline_prose_doc(case: str, arrow: str = "-> ") -> str:
    text = INLINE_PROSE_CASES[case][0].format(arrow=arrow)
    return f"# Doc\n\n**Claim (A):** a. {text}\n\n**Claim (X):** x.\n"


@pytest.mark.parametrize("case", list(INLINE_PROSE_CASES))
def test_inline_prose_stream(tmp_path: Path, case: str) -> None:
    """P2-26: link text is prose; link titles, image alt, autolinks and HTML attributes are not."""
    path = tmp_path / "t.md"
    path.write_text(inline_prose_doc(case), encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    edge = ("@claim:a", "@claim:x", "supports")
    if INLINE_PROSE_CASES[case][1]:
        assert edge in ir.edges
    else:
        assert edge not in ir.edges
        assert "@claim:x" not in ir.refs


@pytest.mark.parametrize("case", list(INLINE_PROSE_CASES))
def test_unspaced_arrow_lint_agrees_with_parser(tmp_path: Path, case: str) -> None:
    """P2-26 / P4: W_UNSPACED_ARROW fires exactly where the parser sees a citation."""
    from prosedag.linter import lint

    path = tmp_path / "t.md"
    path.write_text(inline_prose_doc(case, arrow="->"), encoding="utf-8")
    edge = ("@claim:a", "@claim:x", "supports")
    has_edge = edge in parse(str(path), _TEST_CONFIG).edges
    warned = any(w.code == "W_UNSPACED_ARROW" for w in lint(str(path)))
    assert has_edge == INLINE_PROSE_CASES[case][1]
    assert warned == has_edge


def _first_inline(text: str) -> tuple[Any, dict]:
    from markdown_it import MarkdownIt

    env: dict = {}
    tokens = MarkdownIt("commonmark").parse(text, env)
    return next(t for t in tokens if t.type == "inline"), env


def test_inline_line_tagging_is_linear_in_the_inline_size() -> None:
    """P4-32: inline_tokens counts each token's line from the last token's, not from the start.

    Sixteen times the lines take 14-22 times the CPU time with the fix and 163-210
    times before it (P5-67, measured idle and under load); the bound sits between.
    The lines are unchanged.
    """
    inlines = [
        _first_inline("".join(f"line {i} of a long paragraph\n" for i in range(n)))
        for n in (350, 5600)
    ]
    (small, small_env), (big, big_env) = inlines
    lines = [c.meta["line"] for c in markdown_parser.inline_tokens(big, big_env)]
    assert lines == [i // 2 for i in range(len(lines))]
    ratio = _cpu_time_per_call(
        lambda: markdown_parser.inline_tokens(big, big_env)
    ) / _cpu_time_per_call(lambda: markdown_parser.inline_tokens(small, small_env))
    assert ratio < 50


def test_line_tagging_counts_back_when_pos_moves_back() -> None:
    """Regression (P5-68): when pos moves back, the line is the new pos's, also after a
    later move forward. No preset rule moves it back, so the state is built here."""
    src = "a\nb\nc\nd\n"
    state = markdown_parser._LinedStateInline(src, markdown_parser._prose_md(), {}, [])
    for pos in (6, 2, 1, 5, 3, 8, 0, 4):
        state.pos = pos
        assert state._current_line() == src.count("\n", 0, pos), pos


@pytest.mark.parametrize("any_alias", [False, True])
def test_header_shape_reads_past_one_final_newline(any_alias: bool) -> None:
    """Regression (P5-68): the alias tags end where '$' matches, before a final newline,
    so such a header reads as it does without one. Both callers strip the span first."""
    shape = markdown_parser.header_shape("Decision (a) [@b]", any_alias)
    assert shape == ("Decision", None, "a", ["@b"])
    assert markdown_parser.header_shape("Decision (a) [@b]\n", any_alias) == shape


def _unclosed_openers_ratio(scan: Callable[[str], object], text: str) -> float:
    """CPU time of scan on 16 times text over 16 times its time on text: about 1 when
    scan is linear in its input, about 16 when it is quadratic."""
    big = text * 16
    return _cpu_time_per_call(lambda: scan(big)) / (
        16 * _cpu_time_per_call(lambda: scan(text))
    )


def test_lead_sentence_split_is_linear_in_unclosed_citation_openers() -> None:
    """P5-39: an opener '[->' with no ']' on its line is scanned past once, not from each one.

    The lead is as before: no citation is removed, and one that closes still is.
    """
    split = markdown_parser._split_lead_sentence
    assert split("x " + "[-> " * 3) == "x [-> [-> [->"
    assert split("a [-> x\n] [-> @b (supports)] c. d.") == "a [-> x\n]  c."
    ratio = _unclosed_openers_ratio(split, "[-> " * 500)
    assert ratio < 4




def test_citation_scan_is_linear_in_unclosed_citation_openers() -> None:
    """P6-29: once no ']' follows an opener '[->', the scan stops, not restarts at each one.

    The clauses are as before: a citation that closes after the openers is still read.
    """
    clauses = markdown_parser.citation_clauses
    assert clauses("x " + "[-> " * 3) == []
    assert clauses("[-> @a (supports)] [->\n @b] [-> [-> ") == [
        ("supports", ["@a"], 0),
        (None, ["@b"], 19),
    ]
    ratio = _unclosed_openers_ratio(clauses, "[-> " * 500)
    assert ratio < 4


def test_scan_citations_lists_targets_with_their_relations() -> None:
    """P2-5: scan_citations is module level; clauses, shared relations and untyped targets, in order.

    P3-34: each with its own line in the inline, also past a break in a code span.
    """
    tok, env = _first_inline(
        "a [-> @x, @y (supports); @z (refutes)] b `code\n"
        "span` [→ @u]\n"
        "`[-> @code (supports)]` [-> @v (rel)]\n"
    )
    assert markdown_parser.scan_citations(tok, env) == [
        ("@x", "supports", 0),
        ("@y", "supports", 0),
        ("@z", "refutes", 0),
        ("@u", None, 1),
        ("@v", "rel", 2),
    ]


def test_inline_prose_env_is_required() -> None:
    """P2-31: no caller can build the stream without the block parse's env."""
    tok, _ = _first_inline("a [-> @x (supports)]\n")
    with pytest.raises(TypeError):
        markdown_parser.inline_prose(tok)  # type: ignore[call-arg]


def test_inline_prose_reads_the_block_env(tmp_path: Path) -> None:
    """P2-30: the second tokeniser gets the block env, so a definition makes the label inert.

    With an empty env (`parseInline(tok.content, {})`) the label would be prose and
    give the edge.
    """
    doc = "# Doc\n\n**Claim (A):** a. [foo][-> @claim:x (supports)]\n\n**Claim (X):** x.\n"
    definition = "\n[-> @claim:x (supports)]: https://e.com\n"
    tok, env = _first_inline("[foo][-> @claim:x (supports)]\n" + definition)
    assert "@claim:x" not in markdown_parser.inline_prose(tok, env)
    assert "@claim:x" in markdown_parser.inline_prose(tok, {})
    path = tmp_path / "t.md"
    path.write_text(doc + definition, encoding="utf-8")
    assert ("@claim:a", "@claim:x", "supports") not in parse(str(path), _TEST_CONFIG).edges




@pytest.mark.parametrize(
    ("prose", "is_citation"),
    [
        (r"[\-> @claim:x (supports)]", True),
        ("[&rarr; @claim:x (supports)]", True),
        ("[-&gt; @claim:x (supports)]", True),
        (r"\[-> @claim:x (supports)\]", False),
        ("&#91;-> @claim:x (supports)&#93;", False),
        ("&lbrack;-> @claim:x (supports)]", False),
        (r"[->\@claim:x (supports)]", True),
    ],
    ids=["escaped-dash", "entity-arrow", "entity-gt", "escaped-brackets", "entity-brackets",
         "named-entity-bracket", "escaped-at"],
)
def test_only_escaped_or_encoded_brackets_are_literal(
    tmp_path: Path, prose: str, is_citation: bool
) -> None:
    """P2-28 (escape-decoding, S6 *Literal*): other escapes and entities read as rendered text."""
    path = tmp_path / "t.md"
    path.write_text(f"# Doc\n\n**Claim (A):** a. {prose}\n\n**Claim (X):** x.\n", encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    assert (("@claim:a", "@claim:x", "supports") in ir.edges) is is_citation
    assert ("@claim:x" in ir.refs) is is_citation


@pytest.mark.parametrize("with_definition", [False, True], ids=["no-definition", "definition"])
@pytest.mark.parametrize(
    ("text", "definition"),
    [
        ("[foo][-> @claim:x (supports)]", "[-> @claim:x (supports)]: https://e.com"),
        ("![-> @claim:x (supports)]", "[-> @claim:x (supports)]: i.png"),
    ],
    ids=["full-reference-label", "shortcut-image"],
)
def test_definition_decides_only_the_two_inert_positions(
    tmp_path: Path, text: str, definition: str, with_definition: bool
) -> None:
    """P2-27 (prose-stream-invariant, S6): a definition makes the label or alt text inert.

    Without the definition the bracket text is prose and gives the edge.
    """
    doc = f"# Doc\n\n**Claim (A):** a. {text}\n\n**Claim (X):** x.\n"
    if with_definition:
        doc += f"\n{definition}\n"
    path = tmp_path / "t.md"
    path.write_text(doc, encoding="utf-8")
    ir = parse(str(path), _TEST_CONFIG)
    assert (("@claim:a", "@claim:x", "supports") in ir.edges) is not with_definition


def test_escaped_backslash_before_citation_still_counts(tmp_path: Path) -> None:
    """P2-1 control: `\\\\` is an escaped backslash, so the bracket after it is live."""
    ir = _parse_doc(
        r"""# Doc

**Claim (A):** a.

**Claim (B):** b. \\[-> @claim:a (refines)]
""",
        tmp_path,
    )
    assert ("@claim:b", "@claim:a", "refines") in ir.edges


def test_citation_outside_code_span_still_counts(tmp_path: Path) -> None:
    """H14c control: the same citation outside a code span is an edge and a ref."""
    ir = _parse_doc(
        """\
        # Doc

        **Claim (A):** a.

        **Claim (B):** b. [-> @claim:a (refines)]
        """,
        tmp_path,
    )
    assert ("@claim:b", "@claim:a", "refines") in ir.edges
    assert "@claim:a" in ir.refs


def test_citation_bracket_starts_at_the_last_arrow(tmp_path: Path) -> None:
    """Regression (P7-39, P7-40, citation-bracket-start): a later arrow in an open bracket starts it over."""
    ir = _parse_doc(
        """\
        **Claim (S):** s.

        x [-> @claim:a and then [-> @claim:b (supports)].
        """,
        tmp_path,
    )
    assert ir.edges == [("@claim:s", "@claim:b", "supports")]
    unclosed = _parse_doc("**Claim (D):** d [->@claim:a\n", tmp_path)
    assert unclosed.edges == []


def test_lead_sentence_strips_a_bracket_from_its_last_arrow(tmp_path: Path) -> None:
    """Regression (P7-39, P7-40, citation-lead-start): the text before a later arrow stays in the lead."""

    def lead(text: str, nid: str) -> str:
        return _parse_doc(text, tmp_path).attrs[nid].lead_sentence

    assert (
        lead(
            "**Claim (X):** x [-> @claim:a and then [-> @claim:b (supports)]. More.\n",
            "@claim:x",
        )
        == "x [-> @claim:a and then ."
    )
    assert lead("**Claim (Y):** y [-> @claim:a (supports)] z. More.\n", "@claim:y") == "y z."
    assert lead("**Claim (Z):** z [-> @claim:a. More.\n", "@claim:z") == "z [-> @claim:a."


def test_relation_only_clause_after_commas_keeps_the_parse(tmp_path: Path) -> None:
    """Regression (P7-41, comma-relation-clause): the other clause's edge stands; the relation gives none."""
    ir = _parse_doc(
        """\
        **Claim (S):** s.

        x [-> @claim:a (supports); , (refutes)].
        """,
        tmp_path,
    )
    assert ir.edges == [("@claim:s", "@claim:a", "supports")]


_DUPLICATE_HINT = (
    "Hint: Topics longer than 64 chars must differ within the first "
    "64 characters, or assign explicit aliases [@VAR-A] / [@VAR-B]."
)


@pytest.mark.parametrize(
    ("brk", "ref"), [("\n", "&#10;"), ("\r", "&#13;"), ("\u2028", "&#8232;")]
)
def test_duplicate_message_writes_a_site_file_name_on_one_line(
    tmp_path: Path, brk: str, ref: str
) -> None:
    """Regression (P8-13, duplicate-site-one-line): the E_DUPLICATE_NODE_ID message
    writes each site's file name with its line break as a character reference, so the
    message keeps its lines; nid stays raw and an unknown site stays '<unknown>'."""
    from prosedag.ir import NodeAttr

    odd, b = tmp_path / f"we{brk}ird.md", tmp_path / "b.md"
    shown = f"{tmp_path}/we{ref}ird.md"

    def message(nid: str, first: str, second: str) -> str:
        return (
            f"E_DUPLICATE_NODE_ID: Colliding ID '{nid}'\n"
            f"Generated by:\n{first}\n{second}\n{_DUPLICATE_HINT}"
        )

    odd.write_text("**Claim (A):** a.\n", encoding="utf-8")
    b.write_text("**Claim (A):** b.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError) as exc:
        merge([parse(str(odd)), parse(str(b))])
    assert str(exc.value) == message(
        "@claim:a", f"  - 'A' ({shown}:1)", f"  - 'A' ({b}:1)"
    )

    odd.write_text("**Claim (A):** a.\n\n**Claim (A):** b.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError) as exc:
        parse(str(odd))
    assert str(exc.value) == message("@claim:a", f"  - 'A' ({shown}:1)", f"  - 'A' ({shown}:3)")

    odd.write_text("**Claim (Q):** q.\n", encoding="utf-8")
    b.write_text("**Claim (A) [@claim:q]:** a.\n", encoding="utf-8")
    with pytest.raises(DuplicateNodeError) as exc:
        merge([parse(str(b)), parse(str(odd))])
    assert str(exc.value) == message("@claim:q", f"  - 'Q' ({shown}:1)", f"  - 'A' ({b}:1)")

    error = DuplicateNodeError(
        f"@claim:x{brk}y", NodeAttr(topic="X", source_file=f"x{brk}.md", line=2), None
    )
    assert error.nid == f"@claim:x{brk}y"
    assert str(error) == message(f"@claim:x{brk}y", f"  - 'X' (x{ref}.md:2)", "  - <unknown>")


# ---------------------------------------------------------------------------
# Relation classes (S11 [config-contract], S17 [causal-acyclicity])
# ---------------------------------------------------------------------------


def _write_json(tmp_path: Path, data: object) -> str:
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_relation_classes_valid_map_loads_and_reaches_the_ir(tmp_path: Path) -> None:
    classes = {"next_state": "flow", "supports": "causal", "not_in_relations": "flow"}
    cfg = load_config(_write_json(tmp_path, {"relations": ["supports"], "relation_classes": classes}))
    assert cfg["relation_classes"] == classes  # a name outside 'relations' loads
    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a [-> @claim:a (next_state)].\n", encoding="utf-8")
    assert parse(str(doc), cfg).relation_classes == classes
    assert parse(str(doc), None).relation_classes == {}


def test_relation_classes_absent_loads_as_before_and_packaged_has_none() -> None:
    assert "relation_classes" not in load_config(None)
    assert "relation_classes" not in _BUNDLED_DEFAULTS


@pytest.mark.parametrize(
    "bad",
    [{"a": "Flow"}, {"a": "loop"}, {"a": 1}, {"a": None}, ["flow"], "flow", 3, {"a": ["flow"]}],
)
def test_relation_classes_bad_shape_is_a_config_error(tmp_path: Path, bad: object) -> None:
    with pytest.raises(ConfigError, match="'relation_classes' must be an object mapping"):
        load_config(_write_json(tmp_path, {"relation_classes": bad}))
    with pytest.raises(ConfigError):
        parse(str(tmp_path / "x.md"), {"relation_classes": bad})


def test_relation_classes_bad_value_exits_1_with_one_error_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys

    from prosedag.cli.query import main

    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    cfg = _write_json(tmp_path, {"relation_classes": {"next_state": "Flow"}})
    monkeypatch.setattr(sys, "argv", ["prosedag", str(doc), "--config", cfg, "check"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code not in (0, None)
    message = str(exc.value.code)
    assert "'relation_classes' must be an object mapping" in message
    assert len(message.splitlines()) == 1
    assert capsys.readouterr().out == ""


def test_relation_classes_does_not_extend_the_lint_vocabulary(tmp_path: Path) -> None:
    from prosedag.linter import lint

    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a [-> @claim:a (next_state)].\n", encoding="utf-8")
    config = {"relations": ["supports"], "relation_classes": {"next_state": "flow"}}
    assert [w.code for w in lint(str(doc), config)].count("W_UNKNOWN_RELATION") == 1


# ---------------------------------------------------------------------------
# Node metadata: F7 [metadata-line], S18 [metadata-grammar]
# ---------------------------------------------------------------------------


def _meta_ir(tmp_path: Path, text: str, config: dict[str, Any] | None = None) -> GraphIR:
    doc = tmp_path / "d.md"
    doc.write_text(textwrap.dedent(text), encoding="utf-8")
    return parse(str(doc), config)


def _metadata(ir: GraphIR) -> dict[str, dict[str, str]]:
    """Each declared node with metadata → its metadata (alias keys of ir.attrs left out)."""
    return {nid: dict(ir.attrs[nid].metadata) for nid in sorted(ir.nodes) if ir.attrs[nid].metadata}






















def test_metadata_does_not_decode_or_touch_other_attr_fields(tmp_path: Path) -> None:
    ir = _meta_ir(tmp_path, "**Claim (A):** a.\n\n> [meta: s] x\n")
    assert ir.attrs["@claim:a"].extra == {}
    assert ir.attrs["@claim:a"].lead_sentence == "a."


# --- the `metadata` config key (S11 [config-contract], S19 [metadata-policy]) ---

_GOOD_METADATA_SPECS = [
    {},
    {"values": []},
    {"values": ["a", "b"]},
    {"kind": "string"},
    {"kind": "integer"},
    {"kind": "number"},
    {"kind": "boolean"},
    {"kind": "date"},
]


@pytest.mark.parametrize("spec", _GOOD_METADATA_SPECS)
def test_metadata_config_valid_spec_shapes_load(tmp_path: Path, spec: dict[str, Any]) -> None:
    cfg = load_config(_write_json(tmp_path, {"metadata": {"Claim": {"k": spec}, "*": {}}}))
    assert cfg["metadata"] == {"Claim": {"k": spec}, "*": {}}
    assert load_config({"metadata": {"Claim": {"k": spec}}})["metadata"] == {"Claim": {"k": spec}}


@pytest.mark.parametrize(
    "bad",
    [
        [],
        "x",
        3,
        {"Claim": []},
        {"Claim": "x"},
        {"Claim": {"k": []}},
        {"Claim": {"k": "string"}},
        {"Claim": {"k": None}},
        {"Claim": {"k": {"values": "a"}}},
        {"Claim": {"k": {"values": [1]}}},
        {"Claim": {"k": {"kind": "text"}}},
        {"Claim": {"k": {"kind": "Integer"}}},
        {"Claim": {"k": {"kind": 3}}},
        {"Claim": {"k": {"kind": ["date"]}}},
        {"Claim": {"k": {"values": ["a"], "kind": "string"}}},
        {"Claim": {"k": {"other": 1}}},
        {"Claim": {"k": {"kind": "date", "other": 1}}},
        {"*": {"k": {"values": None}}},
    ],
)
def test_metadata_config_bad_shape_is_a_config_error(tmp_path: Path, bad: object) -> None:
    with pytest.raises(ConfigError, match="'metadata' must be an object mapping a type"):
        load_config(_write_json(tmp_path, {"metadata": bad}))
    with pytest.raises(ConfigError, match="'metadata' must be an object mapping a type"):
        load_config({"metadata": bad})
    with pytest.raises(ConfigError):
        parse(str(tmp_path / "x.md"), {"metadata": bad})


def test_metadata_config_merges_per_type_over_the_packaged_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(_BUNDLED_DEFAULTS, "metadata", {"Claim": {"a": {}}, "Risk": {"b": {}}})
    user = {"metadata": {"Claim": {"c": {"kind": "date"}}, "*": {"d": {}}}}
    merged = load_config(user)["metadata"]
    assert merged == {"Claim": {"c": {"kind": "date"}}, "Risk": {"b": {}}, "*": {"d": {}}}
    assert load_config({})["metadata"] == {"Claim": {"a": {}}, "Risk": {"b": {}}}


def test_metadata_config_absent_loads_as_before_and_packaged_has_none() -> None:
    assert "metadata" not in load_config(None)
    assert "metadata" not in _BUNDLED_DEFAULTS
    assert "metadata" not in load_config({"types": ["Claim"]})
    packaged = json.loads(
        (Path(markdown_parser.__file__).parent / "graph_config.json").read_text(encoding="utf-8")
    )
    assert "metadata" not in packaged


def test_metadata_config_bad_value_is_one_error_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys

    from prosedag.cli.query import main

    doc = tmp_path / "d.md"
    doc.write_text("**Claim (A):** a.\n", encoding="utf-8")
    cfg = _write_json(tmp_path, {"metadata": {"Claim": {"k": {"kind": "text"}}}})
    for command in ("check", "lint"):
        monkeypatch.setattr(sys, "argv", ["prosedag", str(doc), "--config", cfg, command])
        with pytest.raises(SystemExit) as exc:
            main()
        message = str(exc.value.code)
        assert exc.value.code not in (0, None)
        assert message.startswith(f"Error: invalid config file '{cfg}': 'metadata' must be ")
        assert len(message.splitlines()) == 1
        assert capsys.readouterr().out == ""


def test_slugify_capped_truncation_and_fallback_digest() -> None:
    """slugify_capped: word-boundary cap, hard cap, and non-Latin deterministic digest."""
    s1 = slugify_capped("One Two Three Four Five Six Seven Eight Nine Ten", max_len=20)
    assert len(s1) <= 20 and not s1.endswith("-")
    assert slugify_capped("a" * 80, max_len=20) == "a" * 20
    s2 = slugify_capped("!!! ???")
    assert s2.startswith("u-") and len(s2) == 10
    assert slugify_capped("!!! ???") == s2
    assert slugify_capped("@@@ ###") != s2


def test_lead_sentence_drops_a_ref_citation_and_keeps_a_prose_ref_bracket(tmp_path: Path) -> None:
    def lead(body: str) -> str:
        ir = _parse_doc(f"**Claim (X):** {body}\n", tmp_path)
        return ir.attrs["@claim:x"].lead_sentence

    assert lead("x [ref: @claim:a]. More.") == "x ."
    assert lead("see [ref: Smith 2020]. More.") == "see [ref: Smith 2020]."
    assert lead("x [ref: @claim:a (supports)]. More.") == "x ."
    assert lead("x [-> @claim:a and [ref: Smith 2020]. More.") == (
        "x [-> @claim:a and [ref: Smith 2020]."
    )
    assert lead("x [-> junk]. More.") == "x ."


def test_lead_sentence_drops_a_ref_bracket_as_the_prose_stream_reads_it(tmp_path: Path) -> None:
    """Regression (RK-18): whether a '[ref:' bracket is a citation, and where it ends,
    come from the inline prose stream; an arrow bracket keeps its rendered-text rule."""

    def lead(body: str) -> str:
        ir = _parse_doc(f"**Claim (X):** {body}\n", tmp_path)
        return ir.attrs["@claim:x"].lead_sentence

    for written in (
        "`[ref: @claim:a]`",
        "\\[ref: @claim:a]",
        "&#91;ref: @claim:a]",
        "[*ref*: @claim:a]",
        "[**ref:** @claim:a]",
        "[ref: `@claim:a`]",
    ):
        assert lead(f"x {written} y. More.") == "x [ref: @claim:a] y.", written
    assert lead("x [ref\\: @claim:a] y. More.") == "x y."
    assert lead("x [ref:\n@claim:a] y. More.") == "x y."
    assert lead("x [ref: @claim:a, \\]] y. More.") == "x y."
    assert lead("x [ref: @claim:a, [l](u) y [-> @claim:b] z. More.") == "x y z."
    assert lead("x [ref: @claim:a, `[-> q`] y. More.") == "x y."
    assert lead("x [-> q [ref: @claim:a, `[-> q`] y. More.") == "x [-> q y."
    assert lead("x `[-> @claim:a]` y. More.") == "x y."
    ir = _parse_doc(
        "## **Claim (H):** h `[ref: @claim:a]` [ref: @claim:a] z.\n\n"
        "- **Claim (I):** i `[ref: @claim:a]` [ref: @claim:a] z.\n\n"
        "**Claim (`C` [ref: @claim:a]):** c `[ref: @claim:a]` [ref: @claim:a] z.\n",
        tmp_path,
    )
    leads = sorted(a.lead_sentence for a in ir.attrs.values())
    assert leads == ["c [ref: @claim:a] z.", "h [ref: @claim:a] z.", "i [ref: @claim:a] z."]


# ===========================================================================
# S14 [immutable-syntax]: a leading U+FEFF is an encoding signature
# ===========================================================================

_BOM = b"\xef\xbb\xbf"

# (byte-order marks written before the text, text). In the declaration, ATX heading
# and frontmatter texts the first line changes shape when a U+FEFF starts it, and lint
# warns at a line number past it, so a mark that reaches the parser or the linter shows
# in the nodes, edges or warnings. In the two-mark text the second mark must stay, so
# stripping every leading mark shows the same way.
_BOM_CASES = [
    pytest.param(
        1,
        "**Claim (Lonely):** cited by nothing.\n"
        "> [meta: owner] ana\n"
        "> [meta: owner] bo\n\n"
        "**Claim (A):** a [-> @claim:b (supports)].\n\n"
        "**Claim (B):** b [->@claim:a].\n",
        id="declaration",
    ),
    pytest.param(
        1,
        "# **Goal (G):** g.\n"
        "> [meta: owner] ana\n"
        "> [meta: owner] bo\n\n"
        "**Claim (X):** x [-> @goal:g (supports)] [->@goal:g].\n",
        id="atx-heading",
    ),
    pytest.param(
        1,
        "---\n"
        'note: "[-> @claim:a (refutes)]"\n'
        'see: "[->@claim:a]"\n'
        "---\n\n"
        "**Claim (A):** a.\n\n"
        "**Claim (B):** b [->@claim:a].\n",
        id="frontmatter",
    ),
    # Crash check only: a file that holds only a mark parses and lints to nothing
    # whether or not the mark is removed, so this case cannot detect a bypass.
    pytest.param(1, "", id="bom-only-crash-check"),
    pytest.param(
        2,
        "**Claim (Lonely):** cited by nothing.\n"
        "> [meta: owner] ana\n"
        "> [meta: owner] bo\n\n"
        "**Claim (A):** a [-> @claim:b (supports)].\n",
        id="two-boms",
    ),
]


@pytest.mark.parametrize(("boms", "text"), _BOM_CASES)
def test_leading_bom_is_dropped_before_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boms: int, text: str
) -> None:
    """One leading U+FEFF is an encoding signature (S14 [immutable-syntax]): the file
    parses as the text after it, line numbers included. A second one is content."""
    doc = tmp_path / "doc.md"
    # No file can hand the parser a leading U+FEFF, so the expected IR is that of the
    # text itself. It is read before doc exists: a read that misses the patch raises.
    after_signature = _BOM.decode("utf-8") * (boms - 1) + text
    with monkeypatch.context() as m:
        m.setattr(markdown_parser, "_read_document", lambda _path: after_signature)
        expected = parse(str(doc), _TEST_CONFIG).to_json()
    doc.write_bytes(_BOM * boms + text.encode("utf-8"))
    assert parse(str(doc), _TEST_CONFIG).to_json() == expected
