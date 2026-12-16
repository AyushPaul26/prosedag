# S15 [`data-model`] - Data Types

Conformance examples for S15 [`data-model`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `data-model-1`; this file holds the others, from `data-model-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

`parent_id` is the lexical container and is populated even when the containment edge is superseded by an explicit citation (S15 [data-model], the `children_ids` paragraph; S10 [hierarchy-dag-separation], Structural Index; S9 [supersession]).

```markdown
**Decision (Engine):** Use LMDB.

- **Risk (Growth):** Big [-> @decision:engine (threatens)].
```

```json expected
{
  "nodes": {
    "@decision:engine": {"type": "Decision", "topic": "Engine", "line": 1},
    "@risk:growth": {"type": "Risk", "topic": "Growth", "parent": "@decision:engine", "line": 3}
  },
  "edges": [
    ["@risk:growth", "@decision:engine", "threatens"]
  ],
  "refs": {
    "@decision:engine": [[3, "@risk:growth"]]
  }
}
```

"Edges are a set": an alias citation and a canonical citation of the same target give one edge, with canonical IDs only (S15 [data-model]; S3 [alias-resolution]). Both citations still record a ref site, bound to the canonical ID.

```markdown
**Decision (Engine) [@DEC-01]:** Use LMDB.

**Evidence (Bench):** Flat latency [-> @decision:engine (supports)].
Also [-> @DEC-01 (supports)].
```

```json expected
{
  "nodes": {
    "@decision:engine": {"type": "Decision", "topic": "Engine", "aliases": ["@DEC-01"], "line": 1},
    "@evidence:bench": {"type": "Evidence", "topic": "Bench", "line": 3}
  },
  "edges": [
    ["@evidence:bench", "@decision:engine", "supports"]
  ],
  "refs": {
    "@decision:engine": [[3, "@evidence:bench"], [4, "@evidence:bench"]]
  }
}
```

Negative: a bold header whose type is not in the configured vocabulary is not a node (S5 [compiler-linter-split]; FR1 [false-positive-parse]); nothing is emitted and `check` finds nothing.

```markdown
**Widget (Thing):** Not a configured type.
```

```json expected
{
  "nodes": {}
}
```

A header in a blockquote that opens a list item declares a node on its own line, and a nested item is its child (S15 [data-model], `line`).

````markdown
# Doc

- > **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 4},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 6}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A fenced block before the header in a list item does not stop the declaration: the node's `line` is the line of its own header, and a nested item is its child (S15 [data-model], `line`).

````markdown
# Doc

- ```
  code
  ```
  **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 6},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 7},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 9}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

An HTML block before the header in a list item does not move the node's `line`, which is the line of its own header (S15 [data-model], `line`).

````markdown
# Doc

- <div>
  html
  </div>

  **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 8},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 10}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A thematic break before the header in a list item does not move the node's `line`, which is the line of its own header (S15 [data-model], `line`).

````markdown
# Doc

- ***
  **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A header on the line after a bare list marker declares the item's node, and its `line` is the line of the header (S15 [data-model], `line`).

````markdown
# Doc

-
  **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A header on the line after a bare ordered-list marker declares the item's node, and its `line` is the line of the header (S15 [data-model], `line`).

````markdown
# Doc

1.
   **Claim (X):** body
   - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A heading on the line after a bare list marker declares the item's node, and its `line` is the line of the heading (S15 [data-model], `line`).

````markdown
# Doc

-
  ## **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A heading on the line after a bare ordered-list marker declares the item's node, and its `line` is the line of the heading (S15 [data-model], `line`).

````markdown
# Doc

1.
   ## **Claim (X):** body
   - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A header in a blockquote on the line after a bare list marker declares the item's node, and its `line` is the line of the header (S15 [data-model], `line`).

````markdown
# Doc

-
  > **Claim (X):** body
  - **Claim (Child):** c.

**Claim (Y):** y.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:child": {"type": "Claim", "topic": "Child", "parent": "@claim:x", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:x", "@claim:child", "contains"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A typed citation with no enclosing node and a cross-boundary block of the same target, both before the declaration they name, give one orphan edge: the citation's ref has no source, and the edge set holds the pair once (S15 [data-model], "Edges are a set"; EC1 [root-level-citation]). The citation comes first.

````markdown
# Doc

Root cites. [-> @claim:x (supports)]

> [edge: supports] -> @claim:x

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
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

A cross-boundary block followed by a typed citation of the same target, both with no enclosing node, give the same one edge; the ref's line is the citation's line (S15 [data-model], "Edges are a set" and `refs`; EC1 [root-level-citation]).

````markdown
# Doc

> [edge: supports] -> @claim:x

Root cites. [-> @claim:x (supports)]

**Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
  },
  "edges": [
    [null, "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[5, null]]
  },
  "check": ["E_ORPHAN_EDGE"]
}
```

Two identical cross-boundary blocks under one node give one edge, and it is one cross-boundary edge of the set (S15 [data-model], "Edges are a set").

````markdown
# Doc

**Claim (A):** a.

> [edge: supports] -> @claim:b

> [edge: supports] -> @claim:b

**Claim (B):** b.
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 9}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"]
  ]
}
```

A ref site's line is the line of its arrow, also after a code span that breaks over lines, and a relation outside the config's list is `W_UNKNOWN_RELATION` at its own line (S15 [data-model], `refs`; S11 [config-contract]). The citation to an undeclared target is `E_TARGET_NOT_FOUND`, and its ref site stays under the target as written.

```markdown
# Doc

**Claim (A):** a.
Then `code
span` [-> @claim:gone (supports)] here.

> [edge: supports] -> @claim:b
> [edge: refutes] -> @claim:b

**Claim (B):** b.
Late [->@claim:a] and [-> @claim:a (bogus)].
```

```json config
{"relations": ["supports"]}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 10}
  },
  "edges": [
    ["@claim:a", "@claim:b", "refutes"],
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:a", "@claim:gone", "supports"],
    ["@claim:b", "@claim:a", "bogus"]
  ],
  "refs": {
    "@claim:a": [[11, "@claim:b"], [11, "@claim:b"]],
    "@claim:gone": [[5, "@claim:a"]]
  },
  "check": ["E_CYCLE", "E_TARGET_NOT_FOUND"],
  "lint": ["H_UNTYPED_ARROW", "W_UNKNOWN_RELATION", "W_UNKNOWN_RELATION", "W_UNSPACED_ARROW"]
}
```

A backslash line break in a header topic reads as one space (S4 [header-grammar], *Softbreak normalization*), after the space written before it, so the topic has two spaces there, while the ID slug collapses them to one hyphen (S15 [data-model], `topic`: the topic as written, inner spaces kept; S1 [canonical-id], steps 2 and 3).

```markdown
**Claim (One \
Two):**
```

```json expected
{
  "nodes": {
    "@claim:one-two": {"type": "Claim", "topic": "One  Two", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
