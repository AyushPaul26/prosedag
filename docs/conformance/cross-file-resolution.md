# FR3 [`cross-file-resolution`] - Cross-file resolution failure

Conformance examples for FR3 [`cross-file-resolution`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `cross-file-resolution-1`; this file holds the others, from `cross-file-resolution-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A typed citation of a node that no file declares is `E_TARGET_NOT_FOUND` (FR3 [cross-file-resolution], "Missing nodes"); the edge and the ref keep the target as written.

```markdown
**Decision (D):** Pick [-> @claim:ghost (supports)].
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [
    ["@decision:d", "@claim:ghost", "supports"]
  ],
  "refs": {
    "@claim:ghost": [[1, "@decision:d"]]
  },
  "check": ["E_TARGET_NOT_FOUND"]
}
```

A file qualifier naming an existing file that does not hold the node, while another file does, is `E_PROVENANCE_MISMATCH`, never silent rerouting: the edge and the ref bind to the node's canonical ID (FR3 [cross-file-resolution], "Provenance mismatches"; EC6 [file-qualified-citation], item 3).

```markdown file=a.md
**Claim (A):** Alone.
```

```markdown file=b.md
**Claim (B):** Here.

**Decision (D):** Pick [-> a.md#@claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [
    ["@decision:d", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:b": [[3, "@decision:d"]]
  },
  "check": ["E_PROVENANCE_MISMATCH", "E_ORPHAN_NODE"]
}
```

Negative: when the qualifier names the file that does declare the node, resolution succeeds and `check` is clean (FR3 [cross-file-resolution], two-phase compilation).

```markdown file=a.md
**Claim (A):** Here.
```

```markdown file=b.md
**Decision (D):** Pick [-> a.md#@claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"]
  ],
  "refs": {
    "@claim:a": [[1, "@decision:d"]]
  }
}
```

In a workspace, an untyped citation of an undeclared target is one finding per target as written, whatever the number of its sites (the spec's *What one finding is* paragraph).

```markdown file=a.md
**Claim (A):** a [-> @gone] [-> @gone].
```

```markdown file=b.md
**Claim (B):** b [-> @gone].
```

```json expected
{
  "nodes": {
    "@claim:a": {
      "type": "Claim",
      "topic": "A",
      "line": 1
    },
    "@claim:b": {
      "type": "Claim",
      "topic": "B",
      "line": 1
    }
  },
  "refs": {
    "@gone": [
      [
        1,
        "@claim:a"
      ],
      [
        1,
        "@claim:a"
      ],
      [
        1,
        "@claim:b"
      ]
    ]
  },
  "check": [
    "E_ORPHAN_NODE",
    "E_ORPHAN_NODE",
    "E_TARGET_NOT_FOUND"
  ],
  "lint": ["H_UNTYPED_ARROW", "H_UNTYPED_ARROW", "H_UNTYPED_ARROW"]
}
```

In a workspace, a typed citation of a node that no file declares is one finding, as in a single document: `E_TARGET_NOT_FOUND` under the dangling edge, not a second one for the citation (section 7, *Diagnostic reporting*).

```markdown file=a.md
**Claim (A):** a [-> @claim:b (supports)].
```

```markdown file=b.md
**Claim (B):** b [-> @claim:ghost (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:ghost", "supports"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:ghost": [[1, "@claim:b"]]
  },
  "check": ["E_TARGET_NOT_FOUND"]
}
```

In a workspace, an untyped clause beside a typed one for the same undeclared target is a second finding: the typed clause is the dangling edge, the untyped one the citation of an undeclared target (section 7, *What one finding is*). Both clauses are refs sites.

```markdown file=a.md
**Claim (A):** a [-> @claim:b (supports)].
```

```markdown file=b.md
**Claim (B):** b [-> @claim:ghost; @claim:ghost (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:ghost", "supports"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:ghost": [[1, "@claim:b"], [1, "@claim:b"]]
  },
  "check": ["E_TARGET_NOT_FOUND", "E_TARGET_NOT_FOUND"],
  "lint": ["H_UNTYPED_ARROW"]
}
```
