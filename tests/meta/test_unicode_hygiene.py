"""Meta-test: Unicode hygiene for Python source files.

Two checks:
1. No non-ASCII characters in function names (AST-based, identifiers only).
   String literals and comments are intentionally excluded — this project uses
   Unicode in documentation strings and citation-syntax examples.
2. No invisible or bidi control characters on any line (CVE-2021-42574).
   These are never intentional; the check uses chr() so this file stays pure ASCII.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_code_invariants import _PYTHON_ROOTS  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[2]

_BANNED_ALWAYS = {
    chr(0x00A0): " ",   # NBSP NON-BREAKING SPACE
    chr(0x200B): "",    # ZERO WIDTH SPACE
    chr(0xFEFF): "",    # BOM
    chr(0x200E): "",    # LRM (bidi)
    chr(0x200F): "",    # RLM (bidi)
    chr(0x202A): "",    # LRE (bidi)
    chr(0x202B): "",    # RLE (bidi)
    chr(0x202C): "",    # PDF (bidi)
    chr(0x202D): "",    # LRO (bidi)
    chr(0x202E): "",    # RLO (bidi)
    chr(0x2066): "",    # LRI (bidi)
    chr(0x2067): "",    # RLI (bidi)
    chr(0x2068): "",    # FSI (bidi)
    chr(0x2069): "",    # PDI (bidi)
}
_BANNED_ALWAYS_SET = frozenset(_BANNED_ALWAYS)

_EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "build",
        "dist",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
    }
)


def _python_files() -> list[Path]:
    """Python files under the project directories listed in test_code_invariants'
    _PYTHON_ROOTS, minus _EXCLUDED_DIRS; files elsewhere in the checkout are not scanned."""
    files = []
    for root in _PYTHON_ROOTS:
        for p in (_REPO_ROOT / root).rglob("*.py"):
            if any(part in _EXCLUDED_DIRS for part in p.parts):
                continue
            files.append(p)
    return sorted(files)


def test_discovery_non_empty() -> None:
    """Guard against path misconfiguration silently making the scan a no-op."""
    assert _python_files(), f"No Python files found under {_REPO_ROOT}"


def test_no_non_ascii_in_function_names() -> None:
    violations: list[str] = []

    for path in _python_files():
        rel = path.relative_to(_REPO_ROOT)
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            violations.append(f"{rel}: read error ({err})")
            continue
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue  # broken file — not this test's concern

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.isascii():
                    bad = [
                        f"U+{ord(c):04X}({c!r})" for c in node.name if not c.isascii()
                    ]
                    violations.append(
                        f"{rel}:{node.lineno}: def {node.name!r} — "
                        f"non-ASCII chars: {', '.join(bad)}"
                    )

    assert violations == [], (
        f"{len(violations)} non-ASCII function name(s):\n"
        + "\n".join(f"  {v}" for v in violations)
    )


def test_no_invisible_unicode() -> None:
    violations: list[str] = []

    for path in _python_files():
        rel = path.relative_to(_REPO_ROOT)
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            violations.append(f"{rel}: read error ({err})")
            continue

        for lineno, line in enumerate(content.splitlines(), start=1):
            found = set(line) & _BANNED_ALWAYS_SET
            for char in found:
                replacement = _BANNED_ALWAYS[char]
                repl = repr(replacement) if replacement else "(delete)"
                violations.append(f"{rel}:{lineno}: U+{ord(char):04X} -> {repl}")

    assert violations == [], (
        f"{len(violations)} invisible/bidi Unicode violation(s):\n"
        + "\n".join(f"  {v}" for v in violations)
    )
