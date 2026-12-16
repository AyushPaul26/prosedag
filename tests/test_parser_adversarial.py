"""Parser resilience tests — parametrized over tests/adversarial/*.md fixtures.

Each fixture verifies that the ProseDAG parser and graph engine:
1. Do not raise on edge-case, adversarial, or malformed markdown input.
2. Produce the exact expected node count specified in frontmatter.
3. Correctly detect cycles or preserve acyclicity per the 'has_cycle' contract.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from harness import compile_docs

FIXTURES_DIR = Path(__file__).parent / "adversarial"
FIXTURES = sorted(FIXTURES_DIR.glob("*.md"))


def _read_expected(path: Path) -> dict[str, Any]:
    """Parse YAML frontmatter expected section without external dependencies."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    try:
        end = next(i for i, l in enumerate(lines[1:], 1) if l.strip() == "---")
    except StopIteration:
        return {}

    result: dict[str, Any] = {}
    in_expected = False
    for line in lines[1:end]:
        stripped = line.strip()
        if stripped == "expected:":
            in_expected = True
            continue
        if in_expected:
            if line and not line.startswith(" ") and not line.startswith("\t"):
                break
            if ": " in stripped:
                k, _, v = stripped.partition(": ")
                k = k.strip()
                v = v.strip().strip("'\"")
                if v.lower() == "true":
                    result[k] = True
                elif v.lower() == "false":
                    result[k] = False
                elif v.lstrip("-").isdigit():
                    result[k] = int(v)
                else:
                    result[k] = v
    return result


@pytest.mark.parametrize("filepath", FIXTURES, ids=lambda p: p.stem)
def test_parser_resilience_and_contracts(filepath: Path) -> None:
    """Verify parser does not crash and satisfies fixture contracts."""
    c = compile_docs(filepath)
    c.assert_valid()
    ir, dag = c.ir, c.dag
    cycle = dag.find_cycle()
    assert isinstance(cycle, (list, tuple, type(None))), (
        f"[{filepath.stem}] find_cycle() returned unexpected type: {type(cycle)}"
    )

    exp = _read_expected(filepath)

    if "nodes" in exp:
        assert len(ir.nodes) == exp["nodes"], (
            f"[{filepath.stem}] node count mismatch: expected {exp['nodes']}, "
            f"got {len(ir.nodes)} — nodes: {sorted(ir.nodes)}"
        )

    if "has_cycle" in exp:
        expected_has_cycle = exp["has_cycle"]
        has_detected_cycle = cycle is not None and len(cycle) > 0
        assert has_detected_cycle == expected_has_cycle, (
            f"[{filepath.stem}] cycle expectation failed: "
            f"expected has_cycle={expected_has_cycle}, got cycle={cycle}"
        )
