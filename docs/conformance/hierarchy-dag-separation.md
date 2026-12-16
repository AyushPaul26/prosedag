# S10 [`hierarchy-dag-separation`] - Structural Hierarchy vs. Causal DAG Separation

Conformance examples for S10 [`hierarchy-dag-separation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `hierarchy-dag-separation-1`; this file holds the others, from `hierarchy-dag-separation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A typed citation to a non-ancestor node adds a causal edge only; it creates no structural parent (S10 [hierarchy-dag-separation], items 1 and 2).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a (depends_on)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [
    ["@claim:b", "@claim:a", "depends_on"]
  ],
  "refs": {
    "@claim:a": [[3, "@claim:b"]]
  }
}
```

A suppressed middle node still holds its structural parent and is still the structural parent of its own child (S10 [hierarchy-dag-separation], item 2).

```markdown
**Decision (D):** d.

- **Risk (R):** r [-> @decision:d (threatens)].
  - **Mitigation (M):** m.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3},
    "@mitigation:m": {"type": "Mitigation", "topic": "M", "parent": "@risk:r", "line": 4}
  },
  "edges": [
    ["@risk:r", "@decision:d", "threatens"],
    ["@risk:r", "@mitigation:m", "mitigated_by"]
  ],
  "refs": {
    "@decision:d": [[3, "@risk:r"]]
  }
}
```

Two nodes that cite each other with typed citations form one cycle, reported once as `E_CYCLE` (S10 [hierarchy-dag-separation], the causal DAG; the spec's *Diagnostic reporting* paragraph).

```markdown
**Claim (A):** a. [-> @claim:b (supports)]

**Claim (B):** b. [-> @claim:a (supports)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:a", "supports"]
  ],
  "refs": {
    "@claim:a": [[3, "@claim:b"]],
    "@claim:b": [[1, "@claim:a"]]
  },
  "check": ["E_CYCLE"]
}
```

A node that cites itself with a typed citation is a self-loop, and its cycle is reported once as `E_CYCLE` (S10 [hierarchy-dag-separation]; the spec's *Diagnostic reporting* paragraph: "a self-loop included").

```markdown
**Claim (A):** a. [-> @claim:a (supports)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "edges": [
    ["@claim:a", "@claim:a", "supports"]
  ],
  "refs": {
    "@claim:a": [[1, "@claim:a"]]
  },
  "check": ["E_CYCLE"]
}
```
