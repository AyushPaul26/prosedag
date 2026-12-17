# EC2 [`nested-typed-citation`] - Nested Typed Citations

Conformance examples for EC2 [`nested-typed-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `nested-typed-citation-1`; this file holds the others, from `nested-typed-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

The source of a typed citation is the immediate enclosing node, not an ancestor (EC2 [nested-typed-citation]): the Evidence (deepest node) is the source. Its citation of the Decision closes a three-node cycle (one `E_CYCLE`; S9 [supersession], *Scope boundary*).

```markdown
**Decision (D):** d.

- **Risk (R):** r.
  - **Evidence (E):** e [-> @decision:d (supports)].
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3},
    "@evidence:e": {"type": "Evidence", "topic": "E", "parent": "@risk:r", "line": 4}
  },
  "edges": [
    ["@decision:d", "@risk:r", "threatened_by"],
    ["@risk:r", "@evidence:e", "contains"],
    ["@evidence:e", "@decision:d", "supports"]
  ],
  "refs": {
    "@decision:d": [[4, "@evidence:e"]]
  },
  "check": ["E_CYCLE"]
}
```

Negative: a citation in an undeclared item never takes the closed sibling item (Decision D) as its source; the enclosing node is the Goal lead (EC2 [nested-typed-citation]). The Goal -> D candidate is superseded by the explicit edge.

```markdown
**Goal (G):** g.

- **Decision (D):** d.
- Plain item [-> @decision:d (supports)].
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@decision:d", "supports"]
  ],
  "refs": {
    "@decision:d": [[4, "@goal:g"]]
  }
}
```

An untyped heading inside a list item severs scope: the typed citation after it has no source and is `E_ORPHAN_EDGE` (EC2 [nested-typed-citation]; the open Goal lead and the item's node are hidden).

```markdown
**Goal (G):** g.

- **Decision (D):** d.

  ## Notes

  See [-> @goal:g (supports)].
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    [null, "@goal:g", "supports"]
  ],
  "refs": {
    "@goal:g": [[7, null]]
  },
  "check": ["E_ORPHAN_EDGE"]
}
```

The cut lasts only until the item closes: the next sibling item is again a child of the Goal lead (EC2 [nested-typed-citation], third paragraph).

```markdown
**Goal (G):** g.

- **Decision (D):** d.

  ## Notes

  See [-> @goal:g (supports)].

- **Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:g", "line": 9}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@goal:g", "@claim:c", "supported_by"],
    [null, "@goal:g", "supports"]
  ],
  "refs": {
    "@goal:g": [[7, null]]
  },
  "check": ["E_ORPHAN_EDGE"]
}
```

A citation takes its source only from a node that still encloses it. Inside a list, an untyped heading cuts the scope until its item closes, so a cross-boundary edge in the item after the heading has no source (EC2 [nested-typed-citation]; S8 [scope-stack]).

````markdown
# Doc

**Claim (Z):** z.

# Notes

- **Claim (A):** a.
- ## Appendix

  > [edge: supports] -> @claim:z
````

```json expected
{
  "nodes": {
    "@claim:z": {"type": "Claim", "topic": "Z", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "line": 7}
  },
  "edges": [
    [null, "@claim:z", "supports"]
  ],
  "check": ["E_ORPHAN_EDGE", "E_ORPHAN_NODE"]
}
```

A cross-boundary block after an item closes has no source: the closed item is not a source, and the block gives an orphan edge (EC2 [nested-typed-citation]; EC1 [root-level-citation]).

````markdown
# Doc

- **Claim (A):** a.

> [edge: supports] -> @claim:x

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "check": ["E_ORPHAN_EDGE", "E_ORPHAN_NODE"]
}
```

A typed citation at root level, after a closed item, has no source (EC2 [nested-typed-citation]; EC1 [root-level-citation]). It gives its ref site no source either.

````markdown
# Doc

- **Claim (A):** a.

Root prose [-> @claim:x (supports)]

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[5, null]]
  },
  "check": ["E_ORPHAN_EDGE", "E_ORPHAN_NODE"]
}
```

A citation in a later undeclared sibling item has no source: the earlier item closed, and the node it declared does not enclose the sibling (EC2 [nested-typed-citation]).

````markdown
# Doc

- **Claim (A):** a.
- plain [-> @claim:x (supports)]

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 6}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[4, null]]
  },
  "check": ["E_ORPHAN_EDGE", "E_ORPHAN_NODE"]
}
```

A cross-boundary block under an untyped heading in a nested item has no source, and the item's lead is not its source either (EC2 [nested-typed-citation]; S8 [scope-stack], list-item rule 2).

````markdown
# Doc

- **Goal (P):** p.
  - **Claim (A):** a.
    ## Notes
    > [edge: supports] -> @claim:x

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 4},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 8}
  },
  "edges": [
    [null, "@claim:x", "supports"],
    ["@goal:p", "@claim:a", "supported_by"]
  ],
  "check": ["E_ORPHAN_EDGE"]
}
```

A citation after an untyped heading in a list item still takes a typed heading outside any list as its source: the heading encloses what follows (EC2 [nested-typed-citation]; S8 [scope-stack]).

```markdown
# **Goal (G):** g.

- **Claim (A):** a.
- ## Notes

  > [edge: supports] -> @claim:x

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@goal:g", "line": 8}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@claim:x", "supports"]
  ]
}
```

A citation after a closed item uses the lead before the item as its source, when the lead still encloses it (EC2 [nested-typed-citation]).

```markdown
**Goal (G):** g.

- **Claim (A):** a.

G prose [-> @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[5, "@goal:g"]]
  }
}
```

A citation in a lead paragraph of an item, after its nested item closes, has the item as its source (EC2 [nested-typed-citation]).

```markdown
- **Goal (G):** g.
  - **Claim (A):** a.

  G prose [-> @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 2},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 6}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[4, "@goal:g"]]
  }
}
```

A heading in a nested item cuts only that item: a later sibling of the item that holds the heading is still the child of the outer item (EC2 [nested-typed-citation]; S8 [scope-stack], list-item rule 1).

````markdown
# Doc

- **Goal (G):** g.
  - **Claim (A):** a.
    ## Notes
  - **Claim (B):** b.
````

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 4},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@goal:g", "line": 6}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@claim:b", "supported_by"]
  ]
}
```

A citation in the outer item, after a nested item that holds an untyped heading, has the outer item's node as its source: the heading cut only the nested item (EC2 [nested-typed-citation]).

````markdown
# Doc

- **Goal (G):** g.
  - **Claim (A):** a.
    ## Notes

  G prose [-> @claim:b (supports)]

**Claim (B):** b.
````

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 4},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 9}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:b": [[7, "@goal:g"]]
  }
}
```

After an untyped heading inside a list item, the lead declared before the list no longer encloses what follows: a declaration after the heading has no parent, and is isolated (EC2 [nested-typed-citation]; S8 [scope-stack]).

````markdown
# Doc

**Goal (L):** l.

- **Claim (A):** a.
  ## Notes
  **Claim (C):** c.
````

```json expected
{
  "nodes": {
    "@goal:l": {"type": "Goal", "topic": "L", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:l", "line": 5},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 7}
  },
  "edges": [
    ["@goal:l", "@claim:a", "supported_by"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A cross-boundary block under an untyped heading in a later item has no source, and the item it sits in is no source either (EC2 [nested-typed-citation]).

````markdown
# Doc

- **Claim (A):** a.
- ## Appendix

  > [edge: supports] -> @claim:x

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 8}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "check": ["E_ORPHAN_EDGE", "E_ORPHAN_NODE"]
}
```

An untyped heading inside a list item hides the lead only until that item closes: a later sibling item is the child of the lead again (EC2 [nested-typed-citation]; S8 [scope-stack]).

````markdown
# Doc

**Goal (G):** g.

- **Claim (A):** a.
  ## Notes
- **Claim (B):** b.
````

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 5},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@goal:g", "line": 7}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@claim:b", "supported_by"]
  ]
}
```
