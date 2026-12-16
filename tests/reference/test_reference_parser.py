"""The clean-room reference parser against the spec and against the product.

Decision `conformance-reference-home` (local_docs/conformance/decisions.md).
`refparser.py` was written from the spec alone (plan step 7); see README.md here.

1. The reference reproduces the expected block of every example in the
   conformance file (tests/conformance/spec_examples.json): it still reads the
   spec as the examples do.
2. The reference and the product agree on the conformance examples, on every
   input in samples/ and on corpus_slice.jsonl (every 12th row of the generated
   parser corpus, plus its hand-written `fixed-*` rows). The full corpus run is
   local_docs/conformance/compare_reference.py, which imports the input
   builders below.

A failure is triaged as in plan step 4: a product bug, a spec gap or a
reference error. Change the reference's reading only together with a recorded
spec decision, and name that decision in README.md; never change it only to
match the product.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SPEC_FILE = REPO / "tests" / "conformance" / "spec_examples.json"
SAMPLES = REPO / "samples"
CORPUS_SLICE = HERE / "corpus_slice.jsonl"
KEYS = ("nodes", "edges", "refs", "check")

sys.path[:0] = [str(HERE), str(REPO / "scripts"), str(REPO / "tests" / "meta")]

import refparser
import refparser_harness as harness
import test_spec_conformance as product_runner
from conformance_reader import Example

# (id, files, config or None)
Input = tuple[str, dict[str, str], Any]


def _conformance() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    return data


def _sample_config(stem: str) -> Any:
    for name in (f"{stem}_config.json", f"{stem.split('_')[0]}_config.json"):
        path = SAMPLES / name
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return None


def sample_inputs() -> list[Input]:
    """Each samples/*.md as one document; each subfolder as a document set.

    Each runs with the packaged config and, where one exists, with its own
    (samples/<stem>_config.json, or <first word of stem>_config.json).
    """
    out: list[Input] = []
    for md in sorted(SAMPLES.glob("*.md")):
        files = {"example.md": md.read_text(encoding="utf-8")}
        out.append((f"samples:{md.name}", files, None))
        cfg = _sample_config(md.stem)
        if cfg is not None:
            out.append((f"samples:{md.name}+config", files, cfg))
    for folder in sorted(p for p in SAMPLES.iterdir() if p.is_dir()):
        mds = sorted(folder.rglob("*.md"))
        if len(mds) == 1:
            files = {"example.md": mds[0].read_text(encoding="utf-8")}
        else:
            files = {str(p.relative_to(folder)): p.read_text(encoding="utf-8") for p in mds}
        out.append((f"samples:{folder.name}/", files, None))
        cfg = _sample_config(folder.name)
        if cfg is not None:
            out.append((f"samples:{folder.name}/+config", files, cfg))
    return out


def corpus_inputs(path: Path = CORPUS_SLICE) -> list[Input]:
    """Rows of a parser corpus file ({"id", "text"} per line), each one document."""
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return [(f"corpus:{r['id']}", {"example.md": r["text"]}, None) for r in rows]


def product(files: dict[str, str], config: Any) -> dict[str, Any]:
    """The product's normal form (package runner; lint left out)."""
    ex = Example(id="x", rule="r", source="s", line=1, files=files,
                 workspace=len(files) > 1 or "example.md" not in files,
                 config=config, expected={})
    with tempfile.TemporaryDirectory() as tmp:
        got = product_runner.run_example(ex, "package", Path(tmp), include_lint=False)
    return harness.normalise(got)


def reference(files: dict[str, str], config: Any, packaged: dict[str, Any]) -> dict[str, Any]:
    """The reference's normal form. Inputs are deep-copied: the parser may not change them."""
    return harness.normalise(refparser.parse(dict(files), json.loads(json.dumps(packaged)),
                                             json.loads(json.dumps(config))))


def _input_text(files: dict[str, str]) -> str:
    if len(files) == 1 and "example.md" in files:
        text = files["example.md"]
    else:
        text = "\n".join(f"--- {k}\n{v}" for k, v in files.items())
    return text if len(text) <= 1500 else text[:1500] + "\n[... cut]"


# ---------------------------------------------------------------------------
# 1. The reference against the expected blocks
# ---------------------------------------------------------------------------

_DATA = _conformance()
_PACKAGED: dict[str, Any] = _DATA["packaged_config"]


# Examples the spec states ahead of the reference: each fails on it until the
# reference update lands (red first). When it lands the example XPASSes and strict
# mode fails the run: delete its entry. Tracker: local_docs/ref_keyword/plan.md
# (step 2): the reference reads F8 [ref-citation].
PENDING: dict[str, str] = {}


def _examples() -> list[Any]:
    return [
        pytest.param(e, id=e["id"], marks=[pytest.mark.xfail(strict=True, reason=PENDING[e["id"]])])
        if e["id"] in PENDING
        else pytest.param(e, id=e["id"])
        for e in _DATA["examples"]
    ]


def test_pending_examples_exist() -> None:
    """A PENDING entry names an example that exists, so none outlives its example."""
    assert set(PENDING) <= {e["id"] for e in _DATA["examples"]}


@pytest.mark.parametrize("example", _examples())
def test_reference_reproduces_the_expected_block(example: dict[str, Any]) -> None:
    want = harness.expected_form(example["expected"])
    got = reference(example["files"], example["config"], _PACKAGED)
    lines = harness.diff(want, got, KEYS)
    if lines:
        pytest.fail(f"{example['source']}:{example['line']} ({example['id']}); "
                    "expected = the example's block, got = the reference\n" + "\n".join(lines))


# ---------------------------------------------------------------------------
# 2. The reference against the product
# ---------------------------------------------------------------------------

# Spec examples are already proven equal by transitivity: test_spec_conformance.py
# asserts product == expected and test_reference_reproduces_the_expected_block asserts
# reference == expected. Differential checks here cover samples and the corpus slice.
_INPUTS = sample_inputs() + corpus_inputs()


def test_inputs_are_present_and_unique() -> None:
    ids = [i[0] for i in _INPUTS]
    assert len(ids) == len(set(ids)), "duplicate input IDs"
    for prefix in ("samples:", "corpus:"):
        assert any(i.startswith(prefix) for i in ids), f"no {prefix} inputs"


# Inputs on which the reference already reads a spec change that the product does
# not implement yet: each disagrees until the product change lands, then XPASSes
# and strict mode fails the run: delete its entry. Tracker:
# local_docs/node_metadata/plan.md (step 3).
PRODUCT_PENDING: dict[str, str] = {}


def _product_cases() -> list[Any]:
    return [
        pytest.param(i, id=i[0], marks=[pytest.mark.xfail(strict=True, reason=PRODUCT_PENDING[i[0]])])
        if i[0] in PRODUCT_PENDING
        else pytest.param(i, id=i[0])
        for i in _INPUTS
    ]


def test_product_pending_inputs_exist() -> None:
    """A PRODUCT_PENDING entry names an input that exists."""
    assert set(PRODUCT_PENDING) <= {i[0] for i in _INPUTS}


@pytest.mark.parametrize("item", _product_cases())
def test_reference_agrees_with_the_product(item: Input) -> None:
    iid, files, config = item
    lines = harness.diff(product(files, config), reference(files, config, _PACKAGED), KEYS)
    if lines:
        pytest.fail(f"{iid}{' (own config)' if config else ''}; "
                    "expected = the product, got = the reference\n"
                    + _input_text(files) + "\n" + "\n".join(lines))
