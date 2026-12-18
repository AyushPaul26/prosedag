"""
Meta-test: every data file under prosedag/ ships in the built wheel, and the
install lines of README.md and docs/getting_started.md pin markdown-it-py 3.

Regression (H7): setuptools packages only .py files unless package-data says
otherwise. Without parsers/graph_config.json an installed prosedag silently
falls back to _BUNDLED_DEFAULTS, while the amalgam embeds the packaged config
(P2 [verdict-integrity] / P6 [amalgam-parity]).

The venv has no pip or setuptools, so no wheel is built here: the test resolves
pyproject.toml's package-data globs the way setuptools does (relative to each
package directory) and checks they cover every prosedag/**/*.json.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

if sys.version_info >= (3, 11):
    import tomllib
else:  # tomli is a dev dependency (pyproject.toml)
    import tomli as tomllib

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE = "prosedag"
# markdown-it-py>=3.0,<5 and the like: the major version of a lower bound, in
# any order among the requirement's specifiers.
_LOWER_BOUND = re.compile(r"markdown-it-py[\s\d.,*<=!~]*?(?:>=?|==|~=)\s*(?P<major>\d+)")


def _package_data() -> dict[str, list[str]]:
    with (_REPO_ROOT / "pyproject.toml").open("rb") as f:
        pyproject = tomllib.load(f)
    data: dict[str, list[str]] = (
        pyproject.get("tool", {}).get("setuptools", {}).get("package-data", {})
    )
    return data


def _pin_problems(doc: str) -> list[str]:
    """The 'pip install' lines of *doc* that name markdown-it-py without a lower
    bound of 3 or higher; the same report for a doc with no such line."""
    lines = [
        line for line in doc.splitlines()
        if "pip install" in line and "markdown-it-py" in line
    ]
    if not lines:
        return ["no 'pip install' line names markdown-it-py"]
    return [line for line in lines if not ((pin := _LOWER_BOUND.search(line)) and int(pin["major"]) >= 3)]


def test_markdown_it_py_pinned_to_3() -> None:
    """P2-32: MarkdownIt("commonmark").disable("text_join") needs markdown-it-py 3.0+."""
    with (_REPO_ROOT / "pyproject.toml").open("rb") as f:
        deps = tomllib.load(f)["project"]["dependencies"]
    assert "markdown-it-py>=3.0" in deps
    for doc in ("README.md", "docs/getting_started.md"):
        problems = _pin_problems((_REPO_ROOT / doc).read_text(encoding="utf-8"))
        assert not problems, f"{doc}: {problems}"


def test_canary_pin_problem_fires() -> None:
    pinned = 'pip install "markdown-it-py>=3.0"\n'
    for line in ('"markdown-it-py==2.2.0"', '"markdown-it-py>=2.0"', '"markdown-it-py<3"', '"markdown-it-py>=2.0,<4"',
                 "markdown-it-py"):
        assert _pin_problems(f"pip install {line}\n"), line
    assert _pin_problems(pinned + "pip install -U markdown-it-py\n") == ["pip install -U markdown-it-py"]
    assert _pin_problems("Requires markdown-it-py.\npip install -e .\n")
    for spec in (">=3.0", ">=3.0,<5", "==3.0.0", "~=3.0", ">=3", ">=4.0", " >= 3.0", "<5,>=3.0"):
        assert _pin_problems(f'pip install "markdown-it-py{spec}"\n') == [], spec
        assert _pin_problems(f"pip install 'markdown-it-py{spec}'\n") == [], spec


def _shipped_files() -> set[Path]:
    package_dirs = {p.parent for p in (_REPO_ROOT / _PACKAGE).rglob("__init__.py")}
    shipped: set[Path] = set()
    for key, patterns in _package_data().items():
        if key in ("", "*"):
            roots = package_dirs
        else:
            roots = {_REPO_ROOT / key.replace(".", "/")} & package_dirs
        for root in roots:
            for pattern in patterns:
                shipped.update(p for p in root.glob(pattern) if p.is_file())
    return shipped


def _data_files() -> list[Path]:
    return sorted(
        p
        for p in (_REPO_ROOT / _PACKAGE).rglob("*.json")
        if "__pycache__" not in p.parts
    )


def test_packaged_config_exists() -> None:
    assert _REPO_ROOT / _PACKAGE / "parsers" / "graph_config.json" in _data_files()


@pytest.mark.parametrize(
    "data_file",
    _data_files(),
    ids=lambda p: p.relative_to(_REPO_ROOT).as_posix(),
)
def test_data_file_is_package_data(data_file: Path) -> None:
    assert data_file in _shipped_files(), (
        f"{data_file.relative_to(_REPO_ROOT)} is not matched by any "
        "[tool.setuptools.package-data] glob in pyproject.toml; it would be "
        "missing from the built wheel"
    )
