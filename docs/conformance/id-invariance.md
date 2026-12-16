# S2 [`id-invariance`] - Invariance Guarantees

Conformance examples for S2 [`id-invariance`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `id-invariance-1`; this file holds the others, from `id-invariance-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Type namespace isolation (S2 [id-invariance]): the same topic under two types gives two distinct IDs and no collision.

```markdown
**Claim (auth performance):** A.

**Decision (auth performance):** B.
```

```json expected
{
  "nodes": {
    "@claim:auth-performance": {"type": "Claim", "topic": "auth performance", "line": 1},
    "@decision:auth-performance": {"type": "Decision", "topic": "auth performance", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Surrounding text immunity (S2 [id-invariance]): preceding prose and a different body change only the line number, never the ID.

```markdown
Some intro text.

Another paragraph.

**Claim (Latency SLA):** A completely different body, 99% of the time.
```

```json expected
{
  "nodes": {
    "@claim:latency-sla": {"type": "Claim", "topic": "Latency SLA", "line": 5}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Metadata independence: a node's metadata is not part of its ID, so a citation of the canonical ID binds whatever metadata the node carries (S2 [id-invariance]; S18 [metadata-grammar] item 6).

```markdown
**Claim (A):** a.

> [meta: status] open

**Claim (B):** b [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"status": "open"}, "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[5, "@claim:b"]]}
}
```
