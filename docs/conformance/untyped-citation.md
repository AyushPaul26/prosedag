# F4 [`untyped-citation`] - Untyped Citation

Conformance examples for F4 [`untyped-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `untyped-citation-1`; this file holds the others, from `untyped-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests the `→` arrow and a line break after the arrow, read as whitespace (F4 [untyped-citation]: "a citation may wrap across lines").

```markdown
**Claim (A):** a.

* **Evidence (B):** see [→
  @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "parent": "@claim:a", "line": 3}
  },
  "edges": [["@claim:a", "@evidence:b", "supported_by"]],
  "refs": {"@claim:a": [[3, "@evidence:b"]]},
  "lint": ["H_UNTYPED_ARROW"]
}
```

Tests that an untyped citation of a target nobody declares is kept in `refs` and, in a single file, is no `check` finding: `check` tests untyped targets in workspace mode only (F4 [untyped-citation]; FR3 [cross-file-resolution]; *Diagnostic reporting*, diagnostic reporting).

```markdown
**Claim (A):** see [-> @telemetry].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@telemetry": [[1, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

Negative: brackets without an arrow are not citations: no ref, no warning (F4 [untyped-citation]: the pattern requires `[->` or `[→`).

```markdown
**Claim (A):** see [@claim:a] and [claim:a] and [text](x.md).
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Tests that an unspaced arrow still parses (ref recorded) and lints `W_UNSPACED_ARROW` (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a.

* **Evidence (B):** see [->@claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "parent": "@claim:a", "line": 3}
  },
  "edges": [["@claim:a", "@evidence:b", "supported_by"]],
  "refs": {"@claim:a": [[3, "@evidence:b"]]},
  "lint": ["H_UNTYPED_ARROW", "W_UNSPACED_ARROW"]
}
```
