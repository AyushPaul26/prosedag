"""Reference sample validations and README quoted check output guards."""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from _cli_helpers import (
    ADR,
    DEMO,
    INVALID_GRAPH,
    ROOT,
    SAMPLES_DIR,
    WORKSPACE_DIR,
    _run_amalgam_inproc,
    _run_package_inproc,
)
from harness import compile_docs

from prosedag.cli.query import main
from prosedag.parsers.markdown_parser import parse

POLICY_MEMO = SAMPLES_DIR / "policy_memo.md"


RECIPE = SAMPLES_DIR / "recipe.md"


RECIPE_CONFIG = SAMPLES_DIR / "recipe_config.json"


DB_MIGRATION = SAMPLES_DIR / "db_migration.md"


POSTMORTEM = SAMPLES_DIR / "postmortem.md"


SAFETY_CASE = SAMPLES_DIR / "safety_case.md"


SAFETY_CONFIG = SAMPLES_DIR / "safety_case_config.json"


def test_demo_parses_without_crash() -> None:
    assert DEMO.exists(), f"argument.md not found at {DEMO}"
    c = compile_docs(DEMO)
    c.assert_valid()
    assert set(c.dag.nodes) == c.ir.nodes  # no phantom alias nodes (H12b)


def test_demo_is_acyclic() -> None:
    cycle = compile_docs(DEMO).dag.find_cycle()
    assert cycle is None, f"Unexpected cycle in argument.md: {cycle}"


def test_demo_node_count() -> None:
    ir = parse(str(DEMO))
    assert len(ir.nodes) == 15, (
        f"argument.md content node count changed: expected 15, got {len(ir.nodes)}"
    )


def test_demo_no_orphans() -> None:
    orphans = compile_docs(DEMO).dag.orphans()
    assert orphans == [], f"Unexpected orphans in argument.md: {orphans}"


def test_demo_has_longest_path() -> None:
    path = compile_docs(DEMO).dag.longest_path()
    assert len(path) >= 3, f"Longest path suspiciously short: {path}"


@pytest.mark.parametrize("runner", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    "target", [DEMO, DB_MIGRATION, POSTMORTEM, WORKSPACE_DIR], ids=lambda p: p.name
)
def test_library_longest_path_matches_cli_chain(
    runner: Callable[..., subprocess.CompletedProcess[str]], target: Path
) -> None:
    """Regression (P2-35): the library Graph.longest_path() and the CLI 'chain' agree."""
    files = sorted(target.rglob("*.md")) if target.is_dir() else [target]
    library = compile_docs(*files).dag.longest_path()
    proc = runner(str(target), "chain")
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == f"Longest path ({len(library)} nodes):"
    assert [ln.split()[1] for ln in lines[1:]] == library
    assert len(library) > 1


def test_adr_parses_cleanly() -> None:
    assert ADR.exists(), f"adr.md not found at {ADR}"
    c = compile_docs(ADR)
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert set(c.dag.nodes) == c.ir.nodes  # no phantom alias nodes (H12b)
    assert len(c.dag.longest_path()) == 4


def test_policy_memo_parses_cleanly() -> None:
    assert POLICY_MEMO.exists(), f"policy_memo.md not found at {POLICY_MEMO}"
    c = compile_docs(POLICY_MEMO)
    c.assert_valid()
    ir, dag = c.ir, c.dag
    assert dag.find_cycle() is None
    assert dag.orphans() == []
    assert len(ir.nodes) == 9
    assert "@sub-question:grid-interconnection-delays" in ir.nodes
    assert "@sub-question:resale-value-volatility" in ir.nodes


def test_invalid_graph_exits_1() -> None:
    sys.argv = ["prosedag", str(INVALID_GRAPH), "check"]
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1


def test_invalid_graph_has_cycle_and_orphan() -> None:
    dag = compile_docs(INVALID_GRAPH).dag
    cycle_result = dag.find_cycle()
    assert cycle_result is not None
    assert "@decision:disconnected" in dag.orphans()
    cycle_nodes: set[str] = {n for edge in cycle_result for n in edge}
    assert {"@decision:service-alpha", "@decision:service-beta"}.issubset(cycle_nodes)


def test_recipe_parses_cleanly_and_traces_descendants() -> None:
    assert RECIPE.exists(), f"recipe.md not found at {RECIPE}"
    assert RECIPE_CONFIG.exists(), f"recipe_config.json not found at {RECIPE_CONFIG}"
    c = compile_docs(RECIPE, config=str(RECIPE_CONFIG))
    c.assert_valid()
    ir, dag = c.ir, c.dag
    assert dag.find_cycle() is None
    assert dag.orphans() == []
    assert len(ir.nodes) == 13

    # Resting window failure affects baking and shell outcome downstream
    descendants = set(dag.descendants("@constraint:resting-window"))
    assert {"@step:bake-shells", "@outcome:macaron-shells"}.issubset(descendants)


def _parse_workspace() -> tuple:
    c = compile_docs(*sorted(WORKSPACE_DIR.glob("*.md")))
    return c.ir, c.result, c.dag


def test_workspace_parses_cleanly() -> None:
    assert WORKSPACE_DIR.exists(), f"samples/workspace/ not found at {WORKSPACE_DIR}"
    ir, result, dag = _parse_workspace()
    assert dag.find_cycle() is None
    assert dag.orphans() == []
    assert result.dangling_edges == []
    assert result.dangling_cites == {}
    assert result.provenance_mismatches == []
    assert len(ir.nodes) == 7


def test_workspace_cross_file_dependency_reachable() -> None:
    ir, _, dag = _parse_workspace()
    descendants = dag.descendants("@requirement:tenant-isolation")
    assert "@invariant:jwt-schema" in descendants, (
        f"Cross-file edge not traversable; descendants: {descendants}"
    )


_SAMPLE_CONFIGS = {
    "adr.md": "adr_config.json",
    "adr_agent_transduction.md": "adr_agent_transduction_config.json",
    "argument.md": "argument_config.json",
    "db_migration.md": "db_migration_config.json",
    "invalid_graph.md": None,
    "policy_memo.md": "policy_memo_config.json",
    "postmortem.md": "postmortem_config.json",
    "recipe.md": "recipe_config.json",
    "safety_case.md": "safety_case_config.json",
    "annotated": None,
    "unannotated": None,
    "workspace": "workspace/graph_config.json",
}


def test_sample_config_table_covers_every_sample() -> None:
    samples = ROOT / "samples"
    shipped = {p.name for p in samples.glob("*.md")} | {p.name for p in samples.iterdir() if p.is_dir()}
    assert shipped == set(_SAMPLE_CONFIGS)


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize("sample", sorted(_SAMPLE_CONFIGS))
def test_sample_lints_clean_under_strict_lint(
    run: Callable[..., subprocess.CompletedProcess[str]], sample: str, tmp_path: Path
) -> None:
    """P3-8 (sample-relation-configs), P3-41 (samples-lint-clean): each sample, with its
    own config or the default, has no lint warning at all.
    """
    cfg = _SAMPLE_CONFIGS[sample]
    config = ["--config", str(ROOT / "samples" / cfg)] if cfg else []
    proc = run(str(ROOT / "samples" / sample), *config, "lint", "--strict-lint", cwd=tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    # No warning at all; a hint (H_UNTYPED_ARROW) is advisory and is no warning.
    assert re.search(r"^0 warnings?(\(s\))?[.,]", proc.stdout, re.M), proc.stdout


# Each doc quotes a check command and, as '# ' comment lines after it, its output.
_QUOTED_CHECK_OUTPUTS = [
    ("README.md", "prosedag samples/argument.md check", 4),
    (
        "samples/workspace/billing_service.md",
        "prosedag samples/workspace/ --config samples/workspace/graph_config.json check",
        6,
    ),
]


@pytest.mark.parametrize("run", [_run_package_inproc, _run_amalgam_inproc], ids=["package", "amalgam"])
@pytest.mark.parametrize(
    ("doc", "command", "n_lines"), _QUOTED_CHECK_OUTPUTS, ids=[d for d, _, _ in _QUOTED_CHECK_OUTPUTS]
)
def test_quoted_check_output_matches_real_output(
    doc: str, command: str, n_lines: int, run: Callable[..., subprocess.CompletedProcess[str]]
) -> None:
    """Regression (P3-51): the quoted output is the command's real output, line for line.

    P4-39: in both runners, as README.md documents the command through standalone/prosedag_cli.py too.
    """
    lines = (ROOT / doc).read_text(encoding="utf-8").splitlines()
    start = lines.index(command) + 1
    quoted = lines[start : start + n_lines]
    assert all(ln.startswith("# ") for ln in quoted), quoted
    proc = run(*command.split()[1:])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert [ln[2:] for ln in quoted] == proc.stdout.splitlines()


def test_db_migration_parses_cleanly() -> None:
    assert DB_MIGRATION.exists(), f"db_migration.md not found at {DB_MIGRATION}"
    c = compile_docs(DB_MIGRATION)
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert len(c.ir.nodes) == 8


def test_db_migration_chain_covers_all_phases() -> None:
    path = compile_docs(DB_MIGRATION).dag.longest_path()
    pipeline = [
        "@requirement:zero-downtime",
        "@decision:dual-write-proxy",
        "@decision:cdc-backfill",
        "@invariant:checksum-parity",
        "@decision:read-cutover",
        "@decision:retire-v14",
    ]
    assert path == pipeline, (
        f"Critical path mismatch:\nExpected: {pipeline}\nGot: {path}"
    )


def test_postmortem_parses_cleanly() -> None:
    assert POSTMORTEM.exists(), f"postmortem.md not found at {POSTMORTEM}"
    c = compile_docs(POSTMORTEM)
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert len(c.ir.nodes) == 7


def test_postmortem_rca_finds_contributing_factors() -> None:
    ancestors = set(compile_docs(POSTMORTEM).dag.ancestors("@claim:checkout-outage"))
    expected = {
        "@argument:pool-exhaustion",
        "@argument:slow-third-party",
        "@argument:retry-amplification",
        "@closure:resilience-guarantee",
        "@requirement:circuit-breaker",
        "@requirement:jittered-backoff",
    }
    assert expected.issubset(ancestors), (
        f"Missing RCA ancestors: {expected - ancestors}"
    )


def test_postmortem_blast_radius() -> None:
    dag = compile_docs(POSTMORTEM).dag
    descendants = set(dag.descendants("@argument:slow-third-party"))
    assert {"@argument:pool-exhaustion", "@claim:checkout-outage"}.issubset(descendants)


def test_safety_case_parses_cleanly() -> None:
    assert SAFETY_CASE.exists(), f"safety_case.md not found at {SAFETY_CASE}"
    assert SAFETY_CONFIG.exists(), f"safety_case_config.json not found at {SAFETY_CONFIG}"
    c = compile_docs(SAFETY_CASE, config=str(SAFETY_CONFIG))
    c.assert_valid()
    assert c.dag.find_cycle() is None
    assert c.dag.orphans() == []
    assert len(c.ir.nodes) == 7


def test_safety_case_evidence_traces_to_goal() -> None:
    dag = compile_docs(SAFETY_CASE, config=str(SAFETY_CONFIG)).dag
    descendants = set(dag.descendants("@evidence:hil-fault-injection-log"))
    expected_path = {
        "@claim:dual-channel-plausibility",
        "@strategy:sensor-actuator-decoupling",
        "@goal:zero-uncommanded-torque",
    }
    assert expected_path.issubset(descendants), (
        f"GSN proof chain broken: {expected_path - descendants}"
    )


