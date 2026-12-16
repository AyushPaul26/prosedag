# S12 [`qualifier-policy`] - Qualifier Validation Policy

Conformance examples for S12 [`qualifier-policy`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `qualifier-policy-1`; this file holds the others, from `qualifier-policy-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A qualifier listed in the packaged config gives no warning. `Design` is in the packaged list for Sub-question, so it is not an unlisted qualifier (S12 [qualifier-policy], whose unlisted example is `Speculative`).

```markdown
**Sub-question [Design] (Hit Rate):** What is it?
```

```json expected
{
  "nodes": {
    "@sub-question:hit-rate": {"type": "Sub-question", "topic": "Hit Rate", "qualifier": "Design", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A type with no entry under `qualifiers` accepts any qualifier: no warning (S12 [qualifier-policy], last paragraph).

```markdown
**Claim [Draft] (Latency):** Fast enough.
```

```json expected
{
  "nodes": {
    "@claim:latency": {"type": "Claim", "topic": "Latency", "qualifier": "Draft", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Qualifier matching is exact and the stored value is verbatim: lowercase `empirical` is not the configured `Empirical` (S11 [config-contract], names compared exactly, case included; S12 [qualifier-policy], item 2).

```markdown
**Sub-question [empirical] (Hit Rate):** What is it?
```

```json expected
{
  "nodes": {
    "@sub-question:hit-rate": {"type": "Sub-question", "topic": "Hit Rate", "qualifier": "empirical", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_UNKNOWN_QUALIFIER"]
}
```

The node with an unlisted qualifier takes part in the graph like any node, here in a containment edge (S12 [qualifier-policy], item 2; S13 [containment-precedence], the parent wildcard for Sub-question in the packaged config).

```markdown
## **Goal (G):** g.

**Sub-question [Zzz] (Q):** q?
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@sub-question:q": {"type": "Sub-question", "topic": "Q", "qualifier": "Zzz", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@sub-question:q", "probed_by"]
  ],
  "lint": ["W_UNKNOWN_QUALIFIER"]
}
```
