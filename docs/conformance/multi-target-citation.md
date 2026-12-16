# EC3 [`multi-target-citation`] - Multi-Target and Mixed-Relation Citations

Conformance examples for EC3 [`multi-target-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `multi-target-citation-1`; this file holds the others, from `multi-target-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests mixed relations: `;` separates clauses with their own relations (S6 [citation-grammar], "Mixed Relations ... expands to three edges").

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Claim (C):** c.

**Decision (D):** d [-> @claim:a (supports); @claim:b, @claim:c (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 7}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"],
    ["@decision:d", "@claim:b", "refutes"],
    ["@decision:d", "@claim:c", "refutes"]
  ],
  "refs": {
    "@claim:a": [[7, "@decision:d"]],
    "@claim:b": [[7, "@decision:d"]],
    "@claim:c": [[7, "@decision:d"]]
  }
}
```

Tests an untyped multi-target citation: two ref sites, no edges (S6 [citation-grammar], "Soft Reference (Untyped)").

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a, @claim:b].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

Tests that empty clauses are ignored, and a target clause without a relation inside a mixed bracket is untyped (S6 [citation-grammar]: "`[-> @a;; @b (refines);]` ... are citations").

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a;; @claim:b (refutes);].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [["@decision:d", "@claim:b", "refutes"]],
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

Negative: a list item that is not a target is dropped with `W_MALFORMED_CITATION`; the other targets keep the relation (S6 [citation-grammar]: `[-> @a, junk, @b (supports)]`).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a, junk, @claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"],
    ["@decision:d", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  },
  "lint": ["W_MALFORMED_CITATION"]
}
```

Comma-separated targets share the relation of their clause, and a later clause keeps its own relation. This is the mirror of the spec's mixed example, with the multi-target clause first (EC3 [multi-target-citation]; S6 [citation-grammar], *Expansion Rules*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Claim (C):** c.

**Decision (D):** d [-> @claim:a, @claim:b (supports); @claim:c (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 7}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"],
    ["@decision:d", "@claim:b", "supports"],
    ["@decision:d", "@claim:c", "refutes"]
  ],
  "refs": {
    "@claim:a": [[7, "@decision:d"]],
    "@claim:b": [[7, "@decision:d"]],
    "@claim:c": [[7, "@decision:d"]]
  }
}
```
