"""Shared test harness: graphs are built through the CLI's validated path (H12b).

Tests that assert graph properties of parsed documents call compile_docs(),
never engine.build() on parse() output (tests/meta/test_code_invariants.py
enforces this), so the graph and findings are the ones `check` sees.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from prosedag.cli.query import compile_ir, root_relative_names
from prosedag.engine import Graph
from prosedag.ir import GraphIR, ValidationResult, merge
from prosedag.parsers.markdown_parser import parse


@dataclass
class Compiled:
    ir: GraphIR  # bound: aliases and file qualifiers resolved
    result: ValidationResult
    dag: Graph

    def assert_valid(self, dangling_edges: int = 0) -> None:
        """No finding that fails `check`, beyond the expected dangling edges."""
        r = self.result
        assert r.orphan_edges == [], r.orphan_edges
        assert len(r.dangling_edges) == dangling_edges, r.dangling_edges
        assert r.ambiguous_targets == {}, r.ambiguous_targets
        assert r.provenance_mismatches == [], r.provenance_mismatches


def compile_docs(*paths: str | Path, config: str | dict | None = None) -> Compiled:
    """Parse each path (merged when more than one), then validate, bind, build.

    File parts are matched as `check` matches them (root_relative_names): one path
    is a single document; several are a workspace rooted at their common directory.
    """
    files = [Path(p) for p in paths]
    irs = [parse(str(f), config) for f in files]
    if len(files) == 1:
        ir, root = irs[0], str(files[0])
    else:
        ir, root = merge(irs), os.path.commonpath([f.parent for f in files])
    return Compiled(*compile_ir(ir, root_paths=root_relative_names(root, files)))
