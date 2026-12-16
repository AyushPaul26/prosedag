# EC7 [`alert-in-blockquote`] - GFM Alert Inside Blockquote

Conformance examples for EC7 [`alert-in-blockquote`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `alert-in-blockquote-1`; this file holds the others, from `alert-in-blockquote-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests that an alert marker in its own paragraph does not disturb a valid edge in the next paragraph of the same blockquote (S7 [edge-block-grammar]: "also in the second paragraph of a blockquote"; EC7 [alert-in-blockquote]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> [!NOTE]
>
> [edge: implements] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "implements"]]
}
```

A declaration after the alert marker in the same paragraph is not first in its block, so no node (S4 [header-grammar], pre-filter; EC7 [alert-in-blockquote], raw text `[!Note]`). The line is declaration-shaped and continues the paragraph, so lint reports `W_CONTINUATION_HEADER`; an alert is no exception (EC7 [alert-in-blockquote]; S20 [indentation-guards] item 1).

```markdown
**Claim (A):** a.

> [!TIP]
> **Claim (Z):** z.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests the interplay: an alert line directly above a valid edge line in one paragraph is another non-blank line beside a valid edge line, so lint reports `W_MALFORMED_EDGE`, while the edge is kept (EC7 [alert-in-blockquote]; S5 [compiler-linter-split]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> [!NOTE]
> [edge: implements] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "implements"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

The fix for `alert-in-blockquote-3`: a blank `>` line between the alert marker and the declaration puts the declaration in a paragraph of its own in the blockquote, where it declares a node with the parent a plain paragraph would have, here none, and draws no warning (EC7 [alert-in-blockquote]; S8 [scope-stack], a header in a blockquote paragraph).

```markdown
> [!TIP]
>
> **Claim (Z):** z.
```

```json expected
{
  "nodes": {
    "@claim:z": {"type": "Claim", "topic": "Z", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
