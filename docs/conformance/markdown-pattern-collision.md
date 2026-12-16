# FR5 [`markdown-pattern-collision`] - Markdown pattern collision

Conformance examples for FR5 [`markdown-pattern-collision`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `markdown-pattern-collision-1`; this file holds the others, from `markdown-pattern-collision-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Negative: bold text that is not the first child of a blockquote paragraph declares no node (FR1 [false-positive-parse]; FR5 [markdown-pattern-collision], prose blockquotes).

```markdown
**Claim (A):** a.

> As the report says: **Claim (Q):** this is quoted.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: ordinary Markdown brackets, arrows, links and a link destination containing `#@` trigger nothing (FR5 [markdown-pattern-collision]; S6 [citation-grammar], inert link destinations).

```markdown
**Claim (A):** a -> b, see [1] and [link](x.md#@claim:a) and [x]: done.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
