# Testing

Run the suite from the project root:

```bash
python3 -m pytest tests/ -q
```

To run in parallel across CPU cores (requires the `dev` extra's `pytest-xdist`):

```bash
python3 -m pytest tests/ -n auto -q
```

List the tests (every module in `tests/`, its test functions, and the first docstring line of each):

```bash
python3 scripts/list_tests.py
```

Known bugs are `xfail(strict=True)` tests in `tests/test_known_bugs.py`; a fix makes its test XPASS, and the test is then deleted.

## Conformance

- **Spec examples.** Every rule of the [specification](specification.md) has an example under it: an input followed by the output a conforming implementation produces. The other examples of each rule are in [`conformance/`](conformance/README.md), one file per rule. `tests/meta/test_spec_conformance.py` runs every example on both runners, the package and `standalone/prosedag_cli.py`. An example's expected `lint` lists the hints (`H_` codes) as well as the warnings, so an input with an untyped arrow citation (the older form of `[ref: @target]`) lists `H_UNTYPED_ARROW`. A `[ref:]` citation never draws a hint itself (`citation-grammar-93` lists one, for its arrow).
- **Conformance file.** `tests/conformance/spec_examples.json` holds the same examples in a language-neutral form, with the packaged config, for another implementation to run. `scripts/build_conformance.py` writes it; `--verify` checks it is up to date.
- **Reference parser.** `tests/reference/refparser.py` is a second reading of the spec, written from the spec alone and used in tests only. `tests/reference/test_reference_parser.py` checks it against every example's expected output, and against the product on the examples, `samples/` and a slice of generated inputs. A disagreement is a product bug, a spec gap or a reference error; [`tests/reference/README.md`](../tests/reference/README.md) says how to treat one.

## Fixture frontmatter schema

`tests/graph/*.md` (run by `test_graph_properties` in `tests/test_engine_graph.py`) may state their expectations in frontmatter:

```yaml
---
expected:
  nodes: 3           # len(dag._declared)
  has_cycle: false   # find_cycle() is None
  orphans: 0         # len(dag.orphans())
  longest_path: 4    # len(dag.longest_path())
  dangling_edges: 0  # default 0
---
```

All keys are optional. The runner skips any key not present but `dangling_edges`, which defaults to 0: a fixture without it must have no dangling edge. `tests/test_engine_graph.py` passes that count to the harness check `Compiled.assert_valid` (`tests/harness.py`), so every graph fixture must also compile with no orphan edge, no ambiguous target and no provenance mismatch, whatever its keys say.

`tests/adversarial/*.md` fixtures use the same frontmatter, but `tests/test_parser_adversarial.py` reads only `nodes` (as `len(ir.nodes)`) and `has_cycle`; it ignores the other keys. It also runs the harness check `Compiled.assert_valid` (`tests/harness.py`), so every adversarial fixture must compile with no orphan edge, no dangling edge, no ambiguous target and no provenance mismatch, whatever its frontmatter says.

## Fixtures

`tests/graph/*.md`:

| Fixture | Property tested |
|---|---|
| `01_single_node` | Minimal graph: 1 content node, 0 orphans |
| `02_linear_chain` | 3-node chain via typed `[→ @target (supports)]` citations in nested items; no cycle, 0 orphans, longest_path=3 |
| `03_diamond_dag` | Convergence: @closure:base reaches @claim:apex via two branches |
| `04_cycle_self` | Self-referential edge detected as cycle |
| `05_cycle_3_node` | 3-node cycle (one→three→two→one) |
| `06_orphan_before_heading` | Content before first heading has in-degree 0 → orphan |
| `07_multi_root_forest` | Two declarations under separate untyped headings, with no edges: 2 nodes, no cycle, both isolated (orphans=2) |
| `08_deep_blast_radius` | 5-node fan-in; `ancestors("@claim:hub")` returns ≥ 5 |

`tests/adversarial/*.md` (each must parse without raising):

| Fixture | Edge case |
|---|---|
| `01_empty_with_frontmatter` | Frontmatter only, no content |
| `02_tags_in_code_fences` | A declaration with a typed citation inside a ` ``` ` fence produces no node (nodes=0) |
| `03_unicode_dashes` | Two qualified `Sub-question [Formal]` headers with dotted aliases (`[@OQ-S.1]`, `[@OQ-S.2]`) both parse: 2 nodes (the fixture has no dashes despite its name) |
| `04_missing_colons` | Label without trailing `:` is not parsed; with `:` is |
| `05_mixed_indentation` | Tab-indented continuation without a type label is ignored |
| `06_unknown_callout_type` | `[!Widget]` not in config produces no node |
| `07_special_chars_citation` | `[→ @sec-5.1-beta]` (an untyped arrow, the older form of `[ref: @sec-5.1-beta]`; the fixture keeps it) goes to `ir.refs`, not `ir.nodes` |

Two items with the same slug are an error, not a resilience case: `tests/fixtures/duplicate_slug_ids.md` is used by `test_in_file_duplicate_id_raises` (`tests/test_parser_contract.py`) and `test_duplicate_node_id_exits_1` (`tests/test_cli_contract.py`), which expect `E_DUPLICATE_NODE_ID`.
