"""Run a reference parser over the conformance file and compare (plan step 7).

    python3 run_examples.py                 # every example, summary by rule
    python3 run_examples.py --rule supersession -v
    python3 run_examples.py --id supersession-3 -v
    python3 run_examples.py --graph-only    # compare nodes, edges, refs, fatal; not check

The parser is the module `refparser` next to this file. It must define

    parse(files: dict[str, str], packaged_config: dict, config: dict | None) -> dict

`files` maps relative paths to Markdown text (one file named example.md for a
single document; several files for a workspace). `packaged_config` is the
packaged config; `config` is the example's own config, or None. The result is
either {"fatal": "<code>"} or an object with the keys "nodes", "edges", "refs"
and "check", in the shapes of format.md section 2. Node fields left out take
their defaults (qualifier None, aliases [], parent None). Order does not matter
in "edges", "check" or a ref's site list. "lint" is ignored (optional, F-3).

Stdlib only. This file is the same inside the blind folder (as run_examples.py,
with spec_examples.json next to it) and in the repo (tests/reference/, where
--examples defaults to tests/conformance/spec_examples.json).
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import traceback
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
GRAPH_KEYS = ("nodes", "edges", "refs")
NODE_DEFAULTS: dict[str, Any] = {"qualifier": None, "aliases": [], "parent": None, "metadata": {}}


def _edge_key(e: list[Any]) -> tuple[str, str, str]:
    return (e[0] or "", e[1], e[2])


def _site_key(s: list[Any]) -> tuple[int, str]:
    return (s[0], s[1] or "")


def normalise(out: dict[str, Any]) -> dict[str, Any]:
    """The normal form of format.md section 2: defaults filled, lists sorted."""
    if "fatal" in out:
        return {"fatal": out["fatal"]}
    nodes = {nid: {**NODE_DEFAULTS, **{k: v for k, v in node.items() if v is not None or k in NODE_DEFAULTS}}
             for nid, node in out.get("nodes", {}).items()}
    for node in nodes.values():
        node["aliases"] = list(node["aliases"] or [])
        node["metadata"] = dict(node["metadata"] or {})
    return {
        "nodes": nodes,
        "edges": sorted((list(e) for e in out.get("edges", [])), key=_edge_key),
        "refs": {t: sorted((list(s) for s in sites), key=_site_key)
                 for t, sites in out.get("refs", {}).items()},
        "check": sorted(out.get("check", [])),
    }


def _list_diff(key: str, want: list[Any], got: list[Any]) -> list[str]:
    w = Counter(json.dumps(x) for x in want)
    g = Counter(json.dumps(x) for x in got)
    out = [f"  {key}: missing {k}" for k in sorted((w - g).elements())]
    out += [f"  {key}: unexpected {k}" for k in sorted((g - w).elements())]
    return out


def diff(want: dict[str, Any], got: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    """Key-level differences on `keys` (plus fatal); empty when equal."""
    if "fatal" in want or "fatal" in got:
        if want.get("fatal") == got.get("fatal"):
            return []
        return [f"  fatal: expected {want.get('fatal')!r}, got {got.get('fatal')!r}"]
    lines: list[str] = []
    for key in keys:
        w: Any = want.get(key)
        g: Any = got.get(key)
        if w == g:
            continue
        if key == "nodes":
            for nid in sorted(set(w) | set(g)):
                wn, gn = w.get(nid), g.get(nid)
                if wn is None or gn is None:
                    lines.append(f"  nodes[{nid}]: {'unexpected node ' + json.dumps(gn) if wn is None else 'missing node ' + json.dumps(wn)}")
                    continue
                lines += [f"  nodes[{nid}].{f}: expected {wn.get(f)!r}, got {gn.get(f)!r}"
                          for f in sorted(set(wn) | set(gn)) if wn.get(f) != gn.get(f)]
        elif key == "refs":
            for t in sorted(set(w) | set(g)):
                if w.get(t) != g.get(t):
                    lines.append(f"  refs[{t}]: expected {w.get(t)!r}, got {g.get(t)!r}")
        else:
            lines += _list_diff(key, w, g)
    return lines


def expected_form(exp: dict[str, Any]) -> dict[str, Any]:
    if "fatal" in exp:
        return {"fatal": exp["fatal"]}
    return normalise({k: exp[k] for k in (*GRAPH_KEYS, "check") if k in exp})


def run(examples_path: Path, parser_dir: Path, rule: str | None, ex_id: str | None,
        graph_only: bool, verbose: bool) -> int:
    sys.path[:0] = [str(parser_dir), str(parser_dir / "vendor")]
    refparser = importlib.import_module("refparser")
    data = json.loads(examples_path.read_text(encoding="utf-8"))
    packaged = data["packaged_config"]
    keys = GRAPH_KEYS if graph_only else (*GRAPH_KEYS, "check")
    by_rule: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    failed: list[str] = []
    shown = 0
    for ex in data["examples"]:
        slug = ex["rule"].split()[-1]
        if rule and slug != rule:
            continue
        if ex_id and ex["id"] != ex_id:
            continue
        want = expected_form(ex["expected"])
        try:
            got = normalise(refparser.parse(dict(ex["files"]), json.loads(json.dumps(packaged)),
                                            json.loads(json.dumps(ex["config"]))))
            lines = diff(want, got, keys)
        except Exception:  # noqa: BLE001 - a crash is a failure, reported with its traceback
            lines = ["  parser raised:"] + ["    " + ln for ln in traceback.format_exc().splitlines()[-6:]]
        by_rule[ex["rule"]][0] += 1
        if not lines:
            by_rule[ex["rule"]][1] += 1
            continue
        failed.append(ex["id"])
        if verbose and shown < 40:
            shown += 1
            print(f"FAIL {ex['id']} ({ex['source']} line {ex['line']})")
            for name, text in ex["files"].items():
                print(f"  --- {name}")
                print("\n".join("  | " + ln for ln in text.splitlines()))
            if ex["config"]:
                print(f"  --- config: {json.dumps(ex['config'])}")
            print("\n".join(lines))
            print()
    total = sum(v[0] for v in by_rule.values())
    passed = sum(v[1] for v in by_rule.values())
    for r, (n, p) in by_rule.items():
        print(f"{'ok  ' if n == p else 'FAIL'} {r}: {p}/{n}")
    print(f"\n{passed}/{total} pass ({'graph keys' if graph_only else 'graph keys and check'}).")
    if failed and not verbose:
        print("Failing: " + ", ".join(failed[:60]) + (" ..." if len(failed) > 60 else ""))
    return 0 if passed == total else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rule", help="only the examples of this rule slug")
    ap.add_argument("--id", dest="ex_id", help="only this example ID")
    ap.add_argument("--graph-only", action="store_true", help="leave check out of the comparison")
    ap.add_argument("-v", "--verbose", action="store_true", help="print each failure (up to 40)")
    blind_copy = HERE / "spec_examples.json"
    in_repo = HERE.parent / "conformance" / "spec_examples.json"
    ap.add_argument("--examples", type=Path, default=blind_copy if blind_copy.is_file() else in_repo)
    ap.add_argument("--parser-dir", type=Path, default=HERE)
    a = ap.parse_args()
    return run(a.examples, a.parser_dir, a.rule, a.ex_id, a.graph_only, a.verbose)


if __name__ == "__main__":
    sys.exit(main())
