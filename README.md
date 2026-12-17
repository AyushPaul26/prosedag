# proseDAG

Turns structured markdown documents into a directed acyclic graph (DAG) and runs graph analysis against their dependency structure: cycles, orphans, longest chain, ancestor/descendant blast radius, typed edge list, and citation index.

## Syntax at a glance

Write standard markdown; proseDAG turns bold `**Type (Topic):**` labels into typed nodes, nested lists into containment edges, and `[→ @target (rel)]` into typed edges:

```markdown
# Architecture

**Decision (Auth):** Migrate to OAuth2 tokens [→ @requirement:compliance (satisfies)].

- **Requirement (Compliance):** Must enforce MFA across all active sessions.
- **Risk (Session Invalidation):** Existing v1 cookies will be revoked.
  - **Mitigation (Grace Period):** Keep v1 cookies valid for 14 days.
```

An arrow always means an edge. A reference that adds no edge, only a record in the citation index, is written `[ref: @target]`; the arrow with no relation (`[→ @target]`) is the older form of the same reference, still valid, and `lint` hints toward `[ref: ...]`.

## Install

```bash
# Option A: Package install (CLI command `prosedag`)
pip install -e .

# Option B: Single-file runner (no package install required)
pip install "markdown-it-py>=3.0"
python standalone/prosedag_cli.py samples/argument.md check
```

Python 3.10+.

> **Contributors:** run `python scripts/build_amalgam.py` after modifying package source to regenerate `standalone/prosedag_cli.py`.

## Quickstart

```bash
prosedag samples/argument.md check
# === Audit (15 nodes, 12 edges) ===
# Cycles:        [PASS] 0
# Orphans:       [PASS] 0
# Citations:     [INFO] 8 sites, 8 resolved (refs --json lists each)
# Exits 0 on a clean pass, 1 on causal cycles, isolated nodes (orphans), dangling edges,
# orphan edges (no source node), ambiguous targets, provenance mismatches,
# dangling refs (workspace mode) or, under --strict-qualifiers, unknown
# qualifiers, or, under --strict-metadata, unknown metadata keys and
# invalid metadata values — drop directly into CI

prosedag docs/ check                # workspace: audits all .md files in directory
prosedag samples/argument.md chain          # longest reasoning path
prosedag samples/argument.md edges          # all typed directed edges
prosedag samples/argument.md check --json   # machine-readable output
prosedag --schema                       # full CLI contract as JSON
```

## CLI reference

```
prosedag [--schema]
prosedag <document|directory> [--config PATH] [--parser MODULE] <command>
```

| Command | Output |
|---|---|
| `check` | Node/edge counts, cycle check (causal edges; flow cycles are listed as `[INFO]` and never fail), orphan check, dangling edge check, and an informational citation count (`Citations:` line, `citations` key in `--json`; never a failure). Pass a directory for multi-file workspace audit. `--json` for structured output. |
| `cycles` | DAG acyclicity test on causal edges — exits 1 if a cycle is found; flow cycles are listed as allowed |
| `chain` | Longest reasoning path over causal edges (nodes in topological order; ties go to the smallest node-ID sequence) |
| `edges` | All typed directed edges |
| `refs [--json]` | Citation index — every `[ref: target]` reference (and every citation, typed or older untyped) with source and line; a target that resolves to no declared node ends in `[unresolved]`, and a row with N sites naming the wrong file or a file not compiled ends in `[N unresolved]`. `--json` lists each site with the declared node its target resolves to |
| `ancestors <id>` | All nodes that reach `<id>` upstream |
| `descendants <id>` | All nodes reachable downstream from `<id>` |
| `export [--format FORMAT]` | Export graph: `mermaid` (default), `json`, or registered plugin |
| `lint [--strict-lint]` | Advisory near-miss warnings for the default grammar (e.g. a misspelled type, a missing colon), and hints (`H_` codes: `H_UNTYPED_ARROW` for an arrow reference such as `[→ @a]`, with the `[ref: @a]` to write instead); the summary counts them apart (`N warning(s), M hint(s)`); `--strict-lint` exits 1 on any warning and ignores hints |

Node IDs match the `@type:slug` syntax from the document (e.g. `@decision:auth`, `@argument:compliance`). Run `prosedag <doc> edges` to see all IDs in a graph.

`--config` auto-discovers `graph_config.json` in the current directory; falls back to the packaged config (`prosedag/parsers/graph_config.json`) if omitted. The config key `relation_classes` classes a relation `flow` (default `causal`) so that loops through it are allowed; see [the syntax guide](docs/syntax_guide.md).

`--parser` swaps the Markdown parser for any module exporting `parse(doc_path, config=None) -> GraphIR`. `lint` checks the default grammar only, so `lint` with a non-default `--parser` is an error (exit 1).

## Architecture

Three layers, one shared type:

```
parsers/markdown_parser.py   reads document → emits GraphIR
              ↓
         GraphIR (ir.py)     the shared boundary type
              ↓
           engine.py         pure graph algorithms, no markdown awareness
              ↓
        cli/query.py         wires parse → build → command, no logic
```

Any module exporting `parse(doc_path, config=None) -> GraphIR` is a valid parser. GraphIR's fields are in [docs/extension_guide.md](docs/extension_guide.md#graphir--the-shared-boundary). The package's file tree and dependency directions are in [docs/architecture.md](docs/architecture.md#file-layout).

## Docs

- **[Getting started](docs/getting_started.md)** — configure `graph_config.json` for your own vocabulary
- **[Syntax reference](docs/syntax_reference.md)** — the syntax forms the default parser understands
- **[Authoring guide](docs/syntax_guide.md)** — custom ontology design with end-to-end walkthrough
- **[Specification](docs/specification.md)** — the normative language: grammar, IDs, containment, config contract
- **[Agent annotation guide](docs/agent_annotation_guide.md)** — a prompt for converting plain prose into annotated Markdown
- **[Extension guide](docs/extension_guide.md)** — GraphIR contract, custom parsers, output formatters, single-file variant
- **[Agentic use](docs/agentic_use.md)** — tool-calling loops, graph-filtered RAG, self-correction patterns
- **[Architecture](docs/architecture.md)** — layer contracts, data-flow diagram, defensive design
- **[Testing](docs/testing.md)** — running and listing the tests, fixture frontmatter and notes
- **[Code audit criteria](docs/code_audit_criteria.md)** — adversarial review protocol (R1–R13, P1–P8) and enforcement status
- **[Roadmap](docs/roadmap.md)** — planned work, extensions, and non-goals
