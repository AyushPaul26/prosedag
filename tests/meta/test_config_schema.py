"""
Meta-test: packaged and sample configs use only the spec section 5 keys.

S11 [config-contract]: a config file carries the keys in
{$schema, types, qualifiers, relations, containment_defaults, relation_classes}.
R7 [boundary-validation]: a qualifier or a containment parent / child that is
not a configured type is an incoherent config, and it fails silently.

Scope: prosedag/parsers/*.json (packaged) and samples/**/*config.json.

Not asserted (needs a decision, see local_docs/archived/pass1/naming_and_spec_cleanup.md Part D T5):
whether containment relations must also appear in `relations`.

Plan: local_docs/archived/pass1/naming_and_spec_cleanup.md Part D (T5).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PARSERS = _REPO_ROOT / "prosedag" / "parsers"
_SAMPLES = _REPO_ROOT / "samples"
_ALLOWED_KEYS = frozenset({"$schema", "types", "qualifiers", "relations", "containment_defaults", "relation_classes"})


def _packaged() -> list[Path]:
    return sorted(_PARSERS.glob("*.json"))


def _sample_configs() -> list[Path]:
    return sorted(_SAMPLES.rglob("*config.json"))


def _all_configs() -> list[Path]:
    return _packaged() + _sample_configs()


def _key_violations(cfg: dict[str, Any]) -> list[str]:
    return [f"unknown key '{k}' (spec S11 [config-contract])" for k in cfg if k not in _ALLOWED_KEYS]


def _coherence_violations(cfg: dict[str, Any]) -> list[str]:
    types = set(cfg.get("types", []))
    problems = [
        f"qualifiers for '{t}', which is not in types (R7 [boundary-validation])"
        for t in cfg.get("qualifiers", {})
        if t not in types
    ]
    for rule in cfg.get("containment_defaults", []):
        for side in ("parent", "child"):
            name = rule.get(side, "*")
            if name != "*" and name not in types:
                problems.append(
                    f"containment {side} '{name}' is not in types (R7 [boundary-validation])"
                )
    return problems


def _rel(path: Path) -> str:
    return path.relative_to(_REPO_ROOT).as_posix()


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------


def test_discovery_is_non_empty() -> None:
    assert len(_packaged()) >= 1, "no packaged config found in prosedag/parsers"
    assert len(_sample_configs()) >= 3, f"expected >= 3 sample configs, found {_sample_configs()}"


def test_canary_detects_bad_config() -> None:
    legacy = {"node_types": ["Claim"], "relations": ["supports"]}  # retired-term-ok: canary input
    assert _key_violations(legacy) == [
        "unknown key 'node_types' (spec S11 [config-contract])"  # retired-term-ok: expected message
    ]
    incoherent = {
        "types": ["Claim"],
        "qualifiers": {"Sub-question": ["Empirical"]},
        "containment_defaults": [{"parent": "Claim", "child": "Risk", "relation": "x"}],
    }
    problems = _coherence_violations(incoherent)
    assert any("qualifiers for 'Sub-question'" in p for p in problems)
    assert any("containment child 'Risk'" in p for p in problems)
    assert _coherence_violations({"types": ["Claim"], "containment_defaults": [
        {"parent": "*", "child": "*", "relation": "contains"}
    ]}) == []


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def test_exactly_one_packaged_config() -> None:
    assert [_rel(p) for p in _packaged()] == ["prosedag/parsers/graph_config.json"]


@pytest.mark.parametrize("path", _all_configs(), ids=_rel)
def test_keys_are_spec_keys(path: Path) -> None:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    assert _key_violations(cfg) == []


@pytest.mark.parametrize("path", _all_configs(), ids=_rel)
def test_qualifiers_and_containment_name_configured_types(path: Path) -> None:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    assert _coherence_violations(cfg) == []
