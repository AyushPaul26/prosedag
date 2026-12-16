# Getting started

How to configure proseDAG for your own document vocabulary and start running graph analysis.

## 1. Get the tool

**Standalone** (no install):

```bash
pip install "markdown-it-py>=3.0"
python standalone/prosedag_cli.py samples/argument.md check   # confirm it works
```

**Package** (recommended for repeated use):

```bash
pip install -e .
prosedag samples/argument.md check
```

## 2. Define your vocabulary in `graph_config.json`

Copy `prosedag/parsers/graph_config.json` to your project root and edit the keys you need:

| Key | What to change |
|---|---|
| `types` | Node types your document uses. `**Type (Topic):**` creates a node only when `Type` is listed here |
| `qualifiers` | Allowed qualifiers per type, e.g. `"Sub-question": ["Empirical", "Formal"]` for `**Sub-question [Empirical] (Topic):**` |
| `metadata` | Optional. Allowed `> [meta: key] value` keys per type (or `"*"`), each `{}`, `{"values": [...]}` or `{"kind": "date"}`; `lint` warns on a key or value outside it, `check --strict-metadata` fails on it. Packaged config sets none |
| `relations` | Relation names your citations use, e.g. `supports` in `[→ @target (supports)]` |
| `relation_classes` | Optional. Maps a relation to `causal` (the default) or `flow`; a loop through flow relations is allowed (S17 [causal-acyclicity]) and `check` reports it as `Flow cycles:   [INFO] n` |
| `containment_defaults` | Relation a nested child gets from its parent. Matched by parent and child type, `"*"` matching any type; the most specific rule wins (spec S13 [containment-precedence]) |

A `graph_config.json` in the directory you run from is found automatically. To use a file elsewhere, pass it explicitly:

```bash
prosedag mydoc.md --config path/to/my_graph.json check
```

An explicit `--config` path must exist and parse, or the command fails.

## 3. Write a small test document

Use `samples/argument.md` as a template. Two rules matter most:

1. **A node is a bold label with a colon:** `**Type (Topic):** Body`. The colon must sit inside the bold span or directly after it.
2. **The type must be in `types`.** A misspelled type or a missing colon produces no node and no error, so check the output of `lint` as well.

Here is a small document with one node that has a containment edge:

```markdown
**Argument (My Claim):** Body text here.

- **Claim (Sub Point):** A nested item gets a containment edge from the argument above it.
```

Those two lines produce two nodes and one edge. The same two rules fail silently in the following blocks, so `lint` reports a warning for each:

<!-- example: invalid -->
```markdown
**Argumnet (My Claim):** Misspelled type: no node is created.
```

<!-- example: invalid -->
```markdown
**Argument (My Claim)** Missing colon: no node is created.
```

To cite another node, an arrow with a relation adds an edge (`[→ @target (supports)]`), and `[ref: @target]` records a reference and adds none. The arrow with no relation (`[→ @target]`) is the older form of `[ref: ...]`: still valid, and `lint` prints the hint `H_UNTYPED_ARROW` with the `[ref: ...]` to write instead. A hint is not a warning: the lint summary counts it apart (`N warning(s), M hint(s)`) and `--strict-lint` ignores it.

Cover each syntax form you plan to use. Start small: 5–10 nodes is enough to confirm the config works.

## 4. Run `check` and `edges` to iterate

```bash
prosedag mydoc.md check
# Cycles: [PASS] 0 / Orphans: [PASS] 0 — and the node count is plausible?

prosedag mydoc.md edges
# Shows every edge with its relation. If a node is missing, run lint:
prosedag mydoc.md lint
```

`edges` shows exactly what was found and where each node attached. `lint` explains what was skipped. When a document declares no node at all, `check` prints a warning on stderr but still exits 0.

## 5. (Optional) Write a custom parser

If your format isn't standard markdown, see [extension_guide.md](extension_guide.md) for the full custom parser guide.

---

## Sample document

`samples/argument.md` is a worked argument structure that uses the default types. It contains 15 content nodes and 12 edges, and the graph has no cycles or orphans. It also uses a relation outside the default `relations` list, which `samples/argument_config.json` declares: lint it with `prosedag samples/argument.md --config samples/argument_config.json lint`.

Use it to:
- verify a fresh install produces the expected output
- serve as a writing reference when authoring a new structured document
- provide an AI with a concrete example of the syntax forms

Expected output:

```
=== Audit (15 nodes, 12 edges) ===
Cycles:        [PASS] 0
Orphans:       [PASS] 0
Citations:     [INFO] 8 sites, 8 resolved (refs --json lists each)
```

Untyped headings are not nodes. They do not appear in `ir.nodes` or in the edge list, so the counts above are content nodes and typed or containment edges only. A heading that starts with a declaration label, such as `## **Goal (Ship):** Ship it.`, does declare a node.
