# proseDAG — Roadmap

## Vision

**Prose for Humans. Geometry for Logic.**

The `jq` of structured reasoning. You don't ask `jq` to be a database or a chart generator; you use it because it does one job on JSON with mathematical perfection in 2 milliseconds. proseDAG does one job on Markdown: turn prose into a directed acyclic graph, verify its integrity, and get out of the way.

The core graph algorithms — Kahn topological sort, Tarjan cycle detection, BFS reachability — were solved in the 1960s and 70s. Once the core is written and tested it should work identically in 2026, 2036, and 2056 without a breaking change. That is the standard to hold it to.

## Intellectual lineage

The structural patterns proseDAG recognises — Claim, Scope, Argument, Closure, Requirement, Risk — derive from two frameworks:

- **Toulmin argument model** (formal rhetoric): grounds the Claim / Warrant / Backing / Qualifier / Rebuttal structure
- **Minto Pyramid Principle** (McKinsey consulting): governs top-down hierarchical reasoning where conclusions precede supporting arguments

Software documentation adopted this first because engineers already use Markdown and compilers. The underlying need is domain-agnostic: any document where flawed reasoning is expensive — board memos, policy briefs, legal arguments, research theses — has the same problem.

## Positioning

Argdown is a philosophical debate mapper with a proprietary DSL that breaks standard renderers. proseDAG is different in four ways that matter:

| | Argdown | proseDAG |
|---|---|---|
| Source format | Custom DSL, broken on GitHub | 100% CommonMark, renders anywhere |
| Edge semantics | Hardcoded: support / attack | Configurable ontology per project |
| Primary consumer | Human eyes, static SVGs | CI pipelines + AI coding agents |
| Footprint | Node.js toolchain | Pure Python: stdlib + one pure-Python dependency (`markdown-it-py`, which only pulls in `mdurl`); single-file runner (`standalone/prosedag_cli.py`) |

---

## Architecture: small core, open edges

The core never grows. Everything complex is pushed to the edges via clean interfaces:

```
              [ External AI Agents ]
             (Cursor, Claude, Copilot)
                         │ (MCP / JSON-RPC)
                         ▼
┌────────────────────────────────────────────────────┐
│           THE TINY CORE ENGINE (proseDAG)            │
│                                                    │
│  • markdown-it-py + stdlib only                    │
│  • CommonMark AST parser                           │
│  • DAG algorithms: Tarjan, Kahn, BFS               │
│  • CLI: stdin/stdout, exit code 0 or 1             │
└────────────────────┬───────────────────────────────┘
                     │
       ┌─────────────┼──────────────┐
       ▼             ▼              ▼
  [ CI Linters ]  [ Renderers ]  [ Prose ]
  (GH Actions,   (Mermaid, DOT,  (clean export
   pre-commit)    JSON viewers)   for clients)
```

---

## Non-goals — the three traps

These will be requested. The answer is no, with the reason preserved here so future contributors have a "no" to point at.

| Trap | Why people ask | Why the answer is no | The correct path |
|---|---|---|---|
| **Custom GUI / visual canvas** | "I want to drag nodes around" | Cross-platform UI consumes 90% of maintenance time | Emit Mermaid or DOT. Let Obsidian, VS Code, or browser tools render the pixels. |
| **Baking in AI API calls** | "Auto-generate missing arguments with GPT" | Model APIs change constantly, break in air-gapped systems, introduce non-determinism | The AI runs externally and calls the core CLI as a deterministic calculator. |
| **Cloud sync / database layer** | "Store the graph in Postgres for team collab" | Requires auth, billing, websockets, conflict resolution | Git is already the database. Markdown in Git provides diffs, PR reviews, and blame for free. |

---

## Done — language extensions

The MCP adapter and the CI linter report on the graph's semantics, so the extensions that change those semantics landed first. Each extension changes the spec first (rules, slug IDs, conformance examples), then the code, and must keep documents readable in any CommonMark viewer.

1. **Relation classes** — done (2026-11-21). The `relation_classes` config key gives a relation the class `causal` (the default) or `flow`; S17 [causal-acyclicity] runs cycle checks, `chain` and topological order on the causal subgraph only, so `flow` cycles (state machines, review workflows) are allowed and reported for information. Polarity was deferred until an analysis needs it (decision `rc-polarity-later`).
2. **Gate nodes** — done as a modelling pattern (2026-11-21): `AND` / `OR` gates as ordinary nodes, the gate logic in the qualifier slot (`**Gate [AND] (Dual Cache):**`), with no new syntax; see the [Authoring Guide](syntax_guide.md#5-pattern-and--or-gates), section 5. Gates become a spec rule, with checks, when an analysis that reads them (fault-tree cut sets) is scheduled.
3. **Node metadata** — done (2026-11-21). Shipped: the F7 [metadata-line] form (`> [meta: key] value`), S18 [metadata-grammar], the optional `metadata` config schema key (per type or `"*"`: any string, an enumeration or a `kind`), S19 [metadata-policy] (`lint` warnings; `check --strict-metadata` for `E_UNKNOWN_METADATA_KEY` / `E_INVALID_METADATA_VALUE`), `NodeAttr.metadata` and the node `metadata` object of the JSON export. There is no query language (decision `nm-cli-scope`).

---

## Next — evidence, then publishing

proseDAG is pre-release (v0.1) with no outside users yet. Before it reaches for more agents (Phase 3) or more repositories (Phase 4), it has to show that it helps at all.

1. **Seeded-defect benchmark.** Inject known defects into annotated documents (hidden cycles, deleted premises, inflated confidences, dangling cross-file references), then compare an LLM alone against the same LLM with proseDAG, through the CLI (`--json`, `--schema`). The tool earns its place only if it catches measurably more defects, each with a witness a human can follow (the cycle path, the missing premise). The result also shows whether agents need more than the CLI, which decides how urgent Phase 3 is.
2. **Publish.** A PyPI release, with a README led by the benchmark result.

---

## Phase 3 — MCP adapter

**When:** once there are users, or the benchmark shows that agents struggle with the CLI. Agents with a shell already use the CLI; MCP adds reach to agents without one (chat apps, tool-only IDE assistants), tool discovery and passive resources.

**Goal:** AI coding agents query the core engine via JSON-RPC. The MCP server is a thin adapter, shipped as a separate optional package so the core never depends on the MCP SDK — it calls the core CLI and translates output. No graph logic lives here.

```bash
prosedag mcp ./docs
```

**Tools** (active, one round-trip per call):

| Tool | Description |
|---|---|
| `prosedag.search(query, type=None)` | Fuzzy match over node topic strings — resolves natural language to exact node IDs |
| `prosedag.descendants(node_id)` | Downstream blast radius |
| `prosedag.ancestors(node_id)` | Upstream dependency chain |
| `prosedag.check()` | Cycle and orphan report |
| `prosedag.refs(target)` | Which nodes cite a given target |

**Resources** (passive context, no round-trip required):

| Resource | Description |
|---|---|
| `prosedag://workspace/summary` | Node and edge counts, top-level structure |
| `prosedag://node/{id}` | Full NodeAttr for a specific node |

Because the adapter exposes an explicit causal graph rather than a prose wall, an AI can be prompted: *"You are an adversarial reviewer — find the weakest structural dependency and draft the hardest question it will face."* The critique targets real structural vulnerabilities. This is the core demo for non-engineering audiences.

---

## Phase 4 — CI architecture linter

**When:** once there are repositories to gate.

**Goal:** PRs that introduce cycles, orphans, or dangling references fail before merge. Exit code 0 or 1 — no new dependencies.

```bash
prosedag check ./docs --strict        # zero-tolerance gate
prosedag impact --base origin/main    # PR blast-radius report
prosedag check --format sarif         # native GitHub PR inline annotations
```

`impact` outputs a Markdown summary suitable for posting as a PR comment:
> *"This PR modifies `@constraint:memory-limit`. Downstream blast radius: 3 nodes (`@service:auth`, `@worker:indexer`, `@queue:events`)."*

SARIF output makes broken links, cycles, and orphans appear as native red squiggles in the GitHub Files Changed tab without a custom Action.

Also in this phase:

- **`dag_diff`** — a non-core tool: structural diff of two exported `GraphIR` files (base vs PR), the basis of `impact` and SARIF.
- **Edge provenance and numeric edge parameters** — edge attributes in `GraphIR`; values with units on `> [edge: …]` blocks only. Spec first, like the extensions above.

---

## Extensions (not scheduled)

- **`deannotate`** — a non-core tool that reads the source Markdown and strips annotations for clean prose, reusing the parser's grammar.

---

## Ecosystem (not core — third-party or optional add-ons)

These are useful but outside the core roadmap. The correct answer if asked to build them into the tool is: "emit the right output format and let the ecosystem handle it."

- **LSP server** — hover cards, go-to-definition, slug autocomplete. High value for non-technical adoption; ships as a separate package that calls the core CLI.
- **Visual graph rendering** — Mermaid export already ships. D2, Graphviz DOT: emit the format, done.
- **Clean Markdown export** — stripping callouts for client-facing docs is a text transformation on the source file, not a graph operation. Correct path: a standalone adapter script or a `sed` filter. The core CLI has no business touching the source document.
- **IDE extensions** — third-party wrappers around the LSP server or CLI.
