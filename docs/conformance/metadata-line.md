# F7 [`metadata-line`] - Metadata Line

Conformance examples for F7 [`metadata-line`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `metadata-line-1`; this file holds the others, from `metadata-line-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A blockquote inside a declared list item sets metadata on the item's node, the active node there, as it is the source of an F6 [cross-boundary-edge] edge (F7 [metadata-line]; S18 [metadata-grammar] item 4).

```markdown
**Decision (D):** d.

- **Risk (R):** r.

  > [meta: status] open
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "metadata": {"status": "open"}, "line": 3}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]]
}
```

A metadata line before the first declaration has no active node: it sets nothing, and lint reports it (F7 [metadata-line]: "No active node: nothing is set"; S18 [metadata-grammar] item 4).

```markdown
> [meta: status] draft

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

Under a typed heading, a metadata line sets metadata on the heading's node until a later declaration takes over; a metadata line gives no edge, so the containment edge is kept (F7 [metadata-line]; S18 [metadata-grammar] items 4 and 6).

```markdown
## **Goal (Speed):** fast.

> [meta: owner] perf-team

**Decision (Cache):** c.
```

```json expected
{
  "nodes": {
    "@goal:speed": {"type": "Goal", "topic": "Speed", "metadata": {"owner": "perf-team"}, "line": 1},
    "@decision:cache": {"type": "Decision", "topic": "Cache", "parent": "@goal:speed", "line": 5}
  },
  "edges": [["@goal:speed", "@decision:cache", "realized_by"]]
}
```
