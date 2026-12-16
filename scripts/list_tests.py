#!/usr/bin/env python3
"""Print the test inventory from tests/: each module, then its test functions.

Run from the project root:
    .venv/bin/python scripts/list_tests.py

Reads the files (no import, no pytest). A function is listed with the first
line of its docstring where it has one; parametrized tests are listed once.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).parent.parent
TESTS = ROOT / "tests"


def _first_line(node: ast.Module | ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    doc = (ast.get_docstring(node) or "").strip()
    return doc.splitlines()[0] if doc else ""


def _test_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Module-level test functions and test methods of top-level classes, in file order."""
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in tree.body:
        body = node.body if isinstance(node, ast.ClassDef) else [node]
        found.extend(
            d for d in body
            if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)) and d.name.startswith("test_")
        )
    return found


def main() -> int:
    for path in sorted(TESTS.rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        summary = _first_line(tree)
        print(f"{path.relative_to(TESTS).as_posix()}" + (f" - {summary}" if summary else ""))
        functions = _test_functions(tree)
        for func in functions:
            doc = _first_line(func)
            print(f"  {func.name}" + (f" - {doc}" if doc else ""))
        if not functions:
            print("  (no tests)")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
