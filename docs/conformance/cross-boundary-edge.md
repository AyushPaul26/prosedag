# F6 [`cross-boundary-edge`] - Cross-Boundary Edge

Conformance examples for F6 [`cross-boundary-edge`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `cross-boundary-edge-1`; this file holds the others, from `cross-boundary-edge-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests `→` and a file-qualified target across the files of a workspace (F6 [cross-boundary-edge], "accepts `->` or `→`"; S7 [edge-block-grammar], target resolution).

```markdown file=a.md
**Claim (A):** a.
```

```markdown file=b.md
**Decision (D):** d.

> [edge: implements] → a.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [["@decision:d", "@claim:a", "implements"]]
}
```

Negative: an `[edge: …] -> …` line in a plain paragraph is not F6 [cross-boundary-edge]: no edge, `W_MALFORMED_EDGE` (S7 [edge-block-grammar]: "in a plain paragraph ... is not F6").

```markdown
**Claim (A):** a.

[edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

Negative: a lazy continuation line (fewer `>` than its blockquote depth) is not F6 [cross-boundary-edge]: no edge, `W_MALFORMED_EDGE` (the F6 row and the lazy-line text of S7 [edge-block-grammar]).

```markdown
> **Claim (E):** e.
[edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:e": {"type": "Claim", "topic": "E", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```
