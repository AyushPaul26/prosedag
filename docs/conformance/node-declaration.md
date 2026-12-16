# F1 [`node-declaration`] - Node Declaration

Conformance examples for F1 [`node-declaration`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `node-declaration-1`; this file holds the others, from `node-declaration-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A declaration as a list item is a child of the preceding lead; the Decision/Risk default gives `threatened_by` (F1 [node-declaration], F3 [containment-edge], S13 [containment-precedence]).

```markdown
**Decision (Engine):** Use LMDB.

* **Risk (Map Size):** Growth needs space.
```

```json expected
{
  "nodes": {
    "@decision:engine": {"type": "Decision", "topic": "Engine", "line": 1},
    "@risk:map-size": {"type": "Risk", "topic": "Map Size", "parent": "@decision:engine", "line": 3}
  },
  "edges": [
    ["@decision:engine", "@risk:map-size", "threatened_by"]
  ]
}
```

A declaration as the first child of a heading is a node; a later paragraph is its child (F1 [node-declaration], *Sibling Paragraph Scoping Walkthrough*).

```markdown
## **Goal (Ingest):** Fast ingest.

**Claim (Rate):** 100k per second.
```

```json expected
{
  "nodes": {
    "@goal:ingest": {"type": "Goal", "topic": "Ingest", "line": 1},
    "@claim:rate": {"type": "Claim", "topic": "Rate", "parent": "@goal:ingest", "line": 3}
  },
  "edges": [
    ["@goal:ingest", "@claim:rate", "supported_by"]
  ]
}
```

Code spans inside the header contribute their raw inner text to topic and slug (FR6 [code-fence-isolation], rule 3).

```markdown
**Decision (`LMDB` Engine):** Use it.
```

```json expected
{
  "nodes": {
    "@decision:lmdb-engine": {"type": "Decision", "topic": "LMDB Engine", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: a bold type with no `(Topic)` does not match the header grammar, so no node (S4 [header-grammar]: `'(' TopicName ')'` is mandatory).

```markdown
**Claim:** No topic here.
```

```json expected
{
  "nodes": {}
}
```

Untyped headings and the ordinary text under them declare no node, no edge and no finding (F1 [node-declaration]; S8 [scope-stack]).

```markdown
# Top Heading
## Sub Heading
Some ordinary text.
```

```json expected
{
  "nodes": {}
}
```
