# F3 [`containment-edge`] - Containment Edge

Conformance examples for F3 [`containment-edge`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `containment-edge-1`; this file holds the others, from `containment-edge-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

An undeclared list item is no scope; the nested declaration's parent is the nearest declared ancestor (S8 [scope-stack]; *State Machine Implementation* list-item rule 3).

```markdown
**Claim (A):** a.

- plain item
  - **Evidence (E):** e.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:e": {"type": "Evidence", "topic": "E", "parent": "@claim:a", "line": 4}
  },
  "edges": [
    ["@claim:a", "@evidence:e", "supported_by"]
  ]
}
```

Negative: an untyped heading is not a node and no containment edge comes from it (F3 [containment-edge], "Active parent node ID"; S8 [scope-stack]).

```markdown
# Title

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: a nested header whose type is not configured is ordinary prose (S5 [compiler-linter-split]), so no node and no containment edge.

```markdown
**Claim (A):** a.

- **Banana (B):** b.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
