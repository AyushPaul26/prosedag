---
name: prosedag
version: 0.1.0
description: Annotate, audit, lint, and query structured Markdown dependency graphs with proseDAG. Use when converting plain prose (ADRs, specs, postmortems, safety cases, plans) into proseDAG Markdown, validating documents or multi-file workspaces for causal cycles, orphans, or dangling references, or querying ancestors, descendants, reasoning chains, and citation indexes.
---

# proseDAG

proseDAG is a deterministic Markdown-to-DAG compiler and graph runtime. **You are the tagger; `prosedag` is the compiler.** Never rely on prose rules or text `grep` to verify graph structure—always run the CLI.

## CLI Invocation

Use whichever runner is available in the environment:

```bash
prosedag <doc-or-dir> [--config PATH] <command>
# or without package install:
python3 -m prosedag <doc-or-dir> [--config PATH] <command>
python3 standalone/prosedag_cli.py <doc-or-dir> [--config PATH] <command>
```

Discover the exact CLI contract at runtime with `prosedag --schema`.

## Core Commands

| Task | Command |
|---|---|
| Audit structure (cycles, orphans, dangling edges/refs) | `prosedag <target> check --json` |
| Lint near-miss syntax & untyped-arrow hints | `prosedag <target> lint --strict-lint` |
| Inspect citation resolution (never use `grep` for IDs) | `prosedag <target> refs --json` |
| Trace upstream dependencies | `prosedag <target> ancestors <node-id>` |
| Trace downstream blast radius | `prosedag <target> descendants <node-id>` |
| Find longest causal reasoning chain | `prosedag <target> chain` |
| List all directed edges / node IDs | `prosedag <target> edges` |
| Export graph (`mermaid` or `json`) | `prosedag <target> export --format json` |

`--config` auto-discovers `graph_config.json` in the current directory and falls back to the packaged default ontology if omitted.

## Workflow: Annotating Prose into proseDAG Markdown

1. **Bind the ontology first.** Inspect the active `graph_config.json` (or `--config` file) before writing. Emit only configured `types`, `qualifiers`, and `relations`.
2. **Apply the sparsity threshold.** Annotate a sentence only if removing it would disconnect or invalidate a downstream node. Leave background, framing, and narrative prose as plain Markdown.
3. **Keep topics short and deterministic.** Use 2–4 words (<30 characters) in `**Type (Topic):**` so canonical IDs (`@type:slug`) never hit word-boundary truncation. Assign short aliases (`[@DEC-01]`) to hub nodes.
4. **Separate edges from references.**
   - Causal/dependency edge: `[-> @target (relation)]` (or `> [edge: relation] -> [file#]@target` across sections/files).
   - Non-edge reference ("see also"): `[ref: @target]` (never write an untyped arrow `[-> @target]`).
   - Node metadata: `> [meta: key] value` (adds no edge or ref).
5. **Run the deterministic validation loop.** Execute `check --json` and `lint --strict-lint` after every edit:
   - Exit `0`: graph is structurally sound and acyclic.
   - Exit `1`: read `findings` (`E_CYCLE`, `E_ORPHAN_NODE`, `E_ORPHAN_EDGE`, `E_TARGET_NOT_FOUND`, etc.) and `lint` warnings (`W_*`) or hints (`H_UNTYPED_ARROW`), fix the Markdown, and re-run until exit `0`.

## Workflow: Querying an Existing Workspace

Instead of reading every document to answer dependency questions:
1. Run `prosedag <dir> edges` or `prosedag <dir> refs --json` to locate exact canonical IDs.
2. Run `ancestors <id>`, `descendants <id>`, or `chain` to retrieve the exact reachable subgraph.
3. Trust `check` and `refs --json` over text search—derived canonical IDs (`@type:slug`) do not appear verbatim on declaration lines.

## Trust Boundaries

- proseDAG validates **structural graph invariants** (syntax, ID resolution, causal acyclicity, orphans, metadata schema). It does **not** verify factual truth, semantic soundness of prose, or execute external code.
- Untyped headings (`# Section`) delimit lexical scope only and never become graph nodes.

## References

- For all 8 syntactic forms (F1–F8), ScopeStack rules, ID slugification, and `graph_config.json` schema, read `references/syntax_cheatsheet.md`.
- For the 4-pass prose-to-proseDAG transduction protocol and common diagnostic fixes, read `references/annotation_protocol.md`.
