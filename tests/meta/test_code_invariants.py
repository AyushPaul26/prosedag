"""
AST-based structural invariants for the prosedag codebase.

Both checks apply to all project Python files.

Enforces:
1. R1 [control-flow]: No dead 'else' blocks after unconditional return/raise.
2. R7 [boundary-validation]: No re-raising TypeError in exception handlers
   (catches TypeError at a boundary must translate to ValueError, not re-raise).
"""
import ast
import functools
import pathlib
import shutil
import subprocess

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

_EXCLUDED_PARTS = {
    "__pycache__", ".venv", "venv", "env", ".env", ".git",
    "site-packages", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".tox", "build", "dist",
}
# Only these project directories are scanned; Python files elsewhere in the checkout are
# not. tests/meta/test_unicode_hygiene.py imports this list.
# test_discovery_covers_every_tracked_python_file checks that no tracked file is missed.
_PYTHON_ROOTS = ("prosedag", "scripts", "standalone", "tests")
_ALL_PYTHON_MODULES = sorted(
    p
    for root in _PYTHON_ROOTS
    for p in (_REPO_ROOT / root).rglob("*.py")
    if not any(part in _EXCLUDED_PARTS or part.endswith(".egg-info") for part in p.parts)
)


@functools.cache
def _parse_file_cached(fpath: pathlib.Path) -> ast.AST:
    return ast.parse(fpath.read_text(encoding="utf-8"), filename=str(fpath))


# ---------------------------------------------------------------------------
# Discovery guard
# ---------------------------------------------------------------------------

def test_discovery_is_non_empty() -> None:
    assert len(_ALL_PYTHON_MODULES) >= 15, (
        f"Expected at least 15 project Python files, found {len(_ALL_PYTHON_MODULES)}"
    )


def test_discovery_covers_every_tracked_python_file() -> None:
    """Every tracked .py file is in _ALL_PYTHON_MODULES (one way: untracked files may be
    scanned or not, depending on where they are)."""
    git = shutil.which("git")
    if git is None or not (_REPO_ROOT / ".git").exists():
        pytest.skip(
            "no git binary, or no .git such as a source tarball: tracked files cannot be listed"
        )
    run = subprocess.run(
        [git, "-C", str(_REPO_ROOT), "ls-files", "-z", "--", "*.py"],
        capture_output=True, text=True, check=False,
    )
    if run.returncode != 0:
        pytest.fail(f"git ls-files exited {run.returncode}: {run.stderr.strip()}")
    tracked = {_REPO_ROOT / name for name in run.stdout.split("\0") if name}
    assert pathlib.Path(__file__).resolve() in tracked, (
        f"git ls-files did not list this file; got {len(tracked)} path(s)"
    )
    missed = sorted(str(p.relative_to(_REPO_ROOT)) for p in tracked - set(_ALL_PYTHON_MODULES))
    assert not missed, (
        "tracked Python file(s) not audited (outside _PYTHON_ROOTS, excluded, or missing "
        f"on disk): {missed}"
    )


# ---------------------------------------------------------------------------
# Check 1: R1 [control-flow] - Dead 'else' Blocks After Unconditional Return/Raise
# ---------------------------------------------------------------------------

def _collect_elif_nodes(tree: ast.AST) -> set[int]:
    """Return identity set of ast.If nodes that are elif branches (in another If's orelse)."""
    elif_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                elif_ids.add(id(node.orelse[0]))
    return elif_ids


def _audit_dead_else_after_terminal(tree: ast.AST) -> list[str]:
    violations: list[str] = []
    elif_nodes = _collect_elif_nodes(tree)

    def _walk_scope(scope_nodes: list[ast.stmt], scope_prefix: str) -> None:
        for stmt in scope_nodes:
            if isinstance(stmt, ast.ClassDef):
                _walk_scope(stmt.body, f"{scope_prefix}{stmt.name}.")
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _inspect_subnodes(stmt, f"{scope_prefix}{stmt.name}")
            else:
                _inspect_subnodes(stmt, scope_prefix)

    def _inspect_subnodes(node: ast.AST, scope: str) -> None:
        for sub_node in ast.walk(node):
            if isinstance(sub_node, ast.If):
                _check_if_node(sub_node, scope)

    def _check_if_node(if_node: ast.If, scope: str) -> None:
        if not if_node.orelse:
            return
        if id(if_node) in elif_nodes:
            return
        if len(if_node.orelse) == 1 and isinstance(if_node.orelse[0], ast.If):
            return
        if if_node.body and isinstance(if_node.body[-1], (ast.Return, ast.Raise)):
            loc = f"{scope}: " if scope else ""
            violations.append(
                f"line {if_node.orelse[0].lineno}: {loc}dead 'else' block after "
                f"unconditional return/raise (R1 [control-flow])"
            )

    _walk_scope(tree.body, "")  # type: ignore[attr-defined]
    return violations


def test_dead_else_after_terminal_canary() -> None:
    bad_source = """
class Validator:
    def check_val(self, x):
        if x < 0:
            raise ValueError("negative")
        else:
            return x * 2
"""
    violations_bad = _audit_dead_else_after_terminal(ast.parse(bad_source))
    assert len(violations_bad) == 1
    assert "Validator.check_val: dead 'else' block after unconditional return/raise" in violations_bad[0]

    good_source = """
class Dispatcher:
    def check_dispatch(self, x):
        if x == 0:
            raise ValueError("zero")
        elif x > 0:
            return x
        else:
            return -x
"""
    violations_good = _audit_dead_else_after_terminal(ast.parse(good_source))
    assert len(violations_good) == 0


@pytest.mark.parametrize("fpath", _ALL_PYTHON_MODULES, ids=lambda p: str(p.relative_to(_REPO_ROOT)))
def test_no_dead_else_after_terminal(fpath: pathlib.Path) -> None:
    violations = _audit_dead_else_after_terminal(_parse_file_cached(fpath))
    if violations:
        pytest.fail(f"{fpath.relative_to(_REPO_ROOT)}:\n" + "\n".join(violations))


# ---------------------------------------------------------------------------
# Check 2: R7 [boundary-validation] - No Re-raising TypeError in Exception Handlers
# ---------------------------------------------------------------------------

def _audit_no_type_error_reraise(tree: ast.AST) -> list[str]:
    violations: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue

        catches_type_error = False
        if isinstance(node.type, ast.Name) and node.type.id == "TypeError":
            catches_type_error = True
        elif isinstance(node.type, ast.Tuple):
            catches_type_error = any(
                isinstance(elt, ast.Name) and elt.id == "TypeError" for elt in node.type.elts
            )

        if not catches_type_error:
            continue

        for stmt in node.body:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Raise) and sub.exc is not None:
                    is_type_error = False
                    if isinstance(sub.exc, ast.Call) and isinstance(sub.exc.func, ast.Name):
                        is_type_error = sub.exc.func.id == "TypeError"
                    elif isinstance(sub.exc, ast.Name):
                        is_type_error = sub.exc.id == "TypeError"

                    if is_type_error:
                        violations.append(
                            f"line {sub.lineno}: except TypeError block re-raises TypeError "
                            f"instead of ValueError (R7 [boundary-validation])"
                        )

    return violations


def test_no_type_error_reraise_canary() -> None:
    bad_source = """
def validate(entities):
    try:
        s = set(entities)
    except TypeError as err:
        raise TypeError(f"unhashable: {err}") from err
"""
    violations = _audit_no_type_error_reraise(ast.parse(bad_source))
    assert len(violations) == 1
    assert "re-raises TypeError instead of ValueError" in violations[0]

    good_source = """
def validate(entities):
    try:
        s = set(entities)
    except TypeError as err:
        raise ValueError(f"unhashable: {err}") from err
"""
    assert len(_audit_no_type_error_reraise(ast.parse(good_source))) == 0


@pytest.mark.parametrize("fpath", _ALL_PYTHON_MODULES, ids=lambda p: str(p.relative_to(_REPO_ROOT)))
def test_no_type_error_reraise(fpath: pathlib.Path) -> None:
    violations = _audit_no_type_error_reraise(_parse_file_cached(fpath))
    if violations:
        pytest.fail(f"{fpath.relative_to(_REPO_ROOT)}:\n" + "\n".join(violations))


# ---------------------------------------------------------------------------
# Check 3: R4 [internal-invariants] - Test graphs come from the validated path
# ---------------------------------------------------------------------------

_TEST_DIRS = (_REPO_ROOT / "tests", _REPO_ROOT / "tests" / "meta")
_TEST_MODULES = [
    p for p in _ALL_PYTHON_MODULES if p.parent in _TEST_DIRS and p.name.startswith("test_")
]


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
    return None


def _audit_build_on_parse_output(tree: ast.AST) -> list[str]:
    """engine.build() on parse() / merge() output, outside the shared harness (H12b)."""
    violations: list[str] = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        parsed = {
            t.id
            for node in ast.walk(fn)
            if isinstance(node, ast.Assign) and _call_name(node.value) in ("parse", "merge")
            for t in node.targets
            if isinstance(t, ast.Name)
        }
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call) or _call_name(node) != "build" or not node.args:
                continue
            arg = node.args[0]
            if _call_name(arg) in ("parse", "merge") or (
                isinstance(arg, ast.Name) and arg.id in parsed
            ):
                violations.append(
                    f"line {node.lineno}: {fn.name} builds parse() output directly; "
                    "use tests/harness.py compile_docs() (R4 [internal-invariants], H12b)"
                )
    return violations


def test_build_on_parse_output_canary() -> None:
    bad_source = """
def test_a():
    ir = parse("x.md")
    dag = build(ir)

def test_b():
    dag = engine.build(merge([parse("a.md")]))
"""
    assert len(_audit_build_on_parse_output(ast.parse(bad_source))) == 2
    good_source = """
def test_c():
    dag = compile_docs("x.md").dag
    ir = GraphIR()
    dag = build(ir)
"""
    assert _audit_build_on_parse_output(ast.parse(good_source)) == []


def test_test_module_discovery_is_non_empty() -> None:
    """P2-39: an empty _TEST_MODULES would make test_no_build_on_parse_output vacuous.

    P3-42: both directories count, so dropping top-level tests/ fails too.
    P4-38: compared with a glob, not a count, so losing any one module fails.
    """
    tests_dir = _REPO_ROOT / "tests"
    expected = sorted([*tests_dir.glob("test_*.py"), *(tests_dir / "meta").glob("test_*.py")])
    assert pathlib.Path(__file__).resolve() in expected
    assert sorted(_TEST_MODULES) == expected


@pytest.mark.parametrize("fpath", _TEST_MODULES, ids=lambda p: str(p.relative_to(_REPO_ROOT)))
def test_no_build_on_parse_output(fpath: pathlib.Path) -> None:
    violations = _audit_build_on_parse_output(_parse_file_cached(fpath))
    if violations:
        pytest.fail(f"{fpath.relative_to(_REPO_ROOT)}:\n" + "\n".join(violations))
