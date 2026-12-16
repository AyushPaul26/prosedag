# EC1 [`root-level-citation`] - Root-Level Citations

Conformance examples for EC1 [`root-level-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `root-level-citation-1`; this file holds the others, from `root-level-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A typed citation after an untyped heading has no source node: `E_ORPHAN_EDGE` (EC1 [root-level-citation], second bullet; the untyped heading closes the lead). The orphan edge stays in the edge set with a `null` source, so its target is not an orphan, and the citation records a ref with a `null` source.

```markdown
**Claim (A):** a.

# Notes

Maybe [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "edges": [[null, "@claim:a", "supports"]],
  "refs": {
    "@claim:a": [[5, null]]
  },
  "check": ["E_ORPHAN_EDGE"]
}
```

A typed citation written in an untyped top-level heading is an orphan edge (EC1 [root-level-citation], second bullet, last sentence).

```markdown
# Overview [-> @claim:a (supports)]

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "edges": [[null, "@claim:a", "supports"]],
  "refs": {
    "@claim:a": [[1, null]]
  },
  "check": ["E_ORPHAN_EDGE"]
}
```

An F6 [cross-boundary-edge] block before any node declaration has no source: `E_ORPHAN_EDGE` (EC1 [root-level-citation], third bullet).

```markdown
> [edge: implements] -> @claim:a

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "edges": [[null, "@claim:a", "implements"]],
  "check": ["E_ORPHAN_EDGE"]
}
```

An F6 [cross-boundary-edge] block right after an untyped heading, where scope was severed, is an orphan edge even though a node was declared earlier (EC1 [root-level-citation], third bullet; *Sibling Paragraph Scoping Walkthrough* Takeaway).

```markdown
## **Goal (G):** g.

# Appendix

> [edge: implements] -> @goal:g
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1}
  },
  "edges": [[null, "@goal:g", "implements"]],
  "check": ["E_ORPHAN_EDGE"]
}
```

A typed citation at root level, with no node open, is an orphan edge with no source; its ref site has no source either (EC1 [root-level-citation]; S15 [data-model], `refs`).

````markdown
# Doc

Root cites. [-> @claim:x (supports)]

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[3, null]]
  },
  "check": ["E_ORPHAN_EDGE"]
}
```

A cross-boundary edge after an untyped heading, with no node open, has no source (EC1 [root-level-citation], second bullet; S8 [scope-stack]: an untyped heading closes the scope).

````markdown
# Doc

**Claim (X):** x.

# Appendix

> [edge: supports] -> @claim:x
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "check": ["E_ORPHAN_EDGE"]
}
```

A cross-boundary edge after an untyped heading does not take the lead paragraph before the heading as its source (EC1 [root-level-citation], second bullet; S8 [scope-stack]). The lead's node has no edge, so it is isolated.

````markdown
**Decision (Core Engine):** Primary engine choice.

# Appendix

> [edge: implements] -> @claim:x

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@decision:core-engine": {"type": "Decision", "topic": "Core Engine", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
  },
  "edges": [
    [null, "@claim:x", "implements"]
  ],
  "check": ["E_ORPHAN_EDGE", "E_ORPHAN_NODE"]
}
```

An orphan edge is not a dangling edge: its unbound, file-qualified target gives no not-found code, only `E_ORPHAN_EDGE` (EC1 [root-level-citation]; the spec's *What one finding is* paragraph).

```markdown
> [edge: supports] -> other.md#@claim:x
```

```json expected
{
  "nodes": {},
  "edges": [
    [
      null,
      "@claim:x",
      "supports"
    ]
  ],
  "check": [
    "E_ORPHAN_EDGE"
  ]
}
```

Two copies of one orphan edge are one edge and one `E_ORPHAN_EDGE` (the spec's *What one finding is* paragraph).

```markdown
> [edge: supports] -> @claim:x
>
> [edge: supports] -> @claim:x
```

```json expected
{
  "nodes": {},
  "edges": [
    [
      null,
      "@claim:x",
      "supports"
    ]
  ],
  "check": [
    "E_ORPHAN_EDGE"
  ]
}
```
