# S8 [`scope-stack`] - Architecture

Conformance examples for S8 [`scope-stack`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `scope-stack-1`; this file holds the others, from `scope-stack-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

An untyped heading closes the SECTION_LEAD frame but not a heading of a lower level (a heading with more `#` marks does not close a shallower one), so the next item is a child of the Goal heading (S8 [scope-stack]; *Architecture*, *State Machine Implementation* `on_heading`).

```markdown
# **Goal (G):** g.

**Claim (A):** a.

## Notes

* **Evidence (E):** e.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 3},
    "@evidence:e": {"type": "Evidence", "topic": "E", "parent": "@goal:g", "line": 7}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:g", "@evidence:e", "contains"]
  ]
}
```

A heading scope runs until a later heading of its level or above: a level-2 heading closes the previous level-2 and level-3 headings, so the second Goal has no parent and owns the next paragraph (S8 [scope-stack]; *Architecture* "until a later heading of its level or above").

```markdown
## **Goal (G):** g.

### **Claim (A):** a.

## **Goal (H):** h.

**Claim (B):** b.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 3},
    "@goal:h": {"type": "Goal", "topic": "H", "line": 5},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@goal:h", "line": 7}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@goal:h", "@claim:b", "supported_by"]
  ]
}
```

Nested list items: a nested item is a child of its enclosing item, and a later item at the outer depth pops the inner frames and returns to the lead's scope (S8 [scope-stack]; *State Machine Implementation* `on_enter_list_item`, list-item rule 1).

```markdown
**Goal (G):** g.

- **Decision (D):** d.
  - **Risk (R):** r.
- **Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 4},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:g", "line": 5}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@decision:d", "@risk:r", "threatened_by"],
    ["@goal:g", "@claim:c", "supported_by"]
  ]
}
```

Negative: a declaration paragraph after a list closes the list's frames and the previous lead, so it is not a child of anything; no containment edge is created (S8 [scope-stack]; *State Machine Implementation* `on_paragraph_node`, SECTION_LEAD Lifecycle item 1). The node with no edge is reported as `E_ORPHAN_NODE` (*Diagnostic reporting*).

```markdown
**Decision (D):** d.

- **Risk (R):** r.

**Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "edges": [
    ["@decision:d", "@risk:r", "threatened_by"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

Sibling paragraphs under a heading share the heading as parent, and a list after a declaration attaches to the declaration just before it (S8 [scope-stack], section lead; S13 [containment-precedence]).

````markdown
## **Goal (Latency):** System SLA.

**Decision (Cache):** Cache in memory.

**Claim (Eviction):** Negligible overhead.

* **Risk (Memory):** Exhaustion risk.
````

```json expected
{
  "nodes": {
    "@goal:latency": {"type": "Goal", "topic": "Latency", "line": 1},
    "@decision:cache": {"type": "Decision", "topic": "Cache", "parent": "@goal:latency", "line": 3},
    "@claim:eviction": {"type": "Claim", "topic": "Eviction", "parent": "@goal:latency", "line": 5},
    "@risk:memory": {"type": "Risk", "topic": "Memory", "parent": "@claim:eviction", "line": 7}
  },
  "edges": [
    ["@claim:eviction", "@risk:memory", "contains"],
    ["@goal:latency", "@claim:eviction", "supported_by"],
    ["@goal:latency", "@decision:cache", "realized_by"]
  ]
}
```

A list item whose first block is a heading, as in `- ## **Claim (X):** body`, declares the node: X has no parent, and a later paragraph outside the list cites it and makes the edge (S8 [scope-stack], list-item rule 2).

````markdown
# Doc

- ## **Claim (X):** body

**Claim (Y):** cites. [-> @claim:x (supports)]
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 5}
  },
  "edges": [
    ["@claim:y", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[5, "@claim:y"]]
  }
}
```

A nested item whose first block is a declaration on the same line, as in `- - **Claim (X):** body`, declares one node, with no parent (S8 [scope-stack], list-item rule 2).

````markdown
# Doc

- - **Claim (X):** body

**Claim (Y):** cites. [-> @claim:x (supports)]
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 5}
  },
  "edges": [
    ["@claim:y", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[5, "@claim:y"]]
  }
}
```

A nested item whose declaration is on the line after its bare outer marker declares one node, and its line is the line of the declaration (S8 [scope-stack], list-item rule 2; S15 [data-model], `line`).

````markdown
# Doc

-
  - **Claim (X):** body

**Claim (Y):** cites. [-> @claim:x (supports)]
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 4},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 6}
  },
  "edges": [
    ["@claim:y", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[6, "@claim:y"]]
  }
}
```

An ordered list nested in a bullet item, as in `- 1. **Claim (X):** body`, declares one node (S8 [scope-stack], list-item rule 2).

````markdown
# Doc

- 1. **Claim (X):** body

**Claim (Y):** cites. [-> @claim:x (supports)]
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 5}
  },
  "edges": [
    ["@claim:y", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[5, "@claim:y"]]
  }
}
```

A blockquote inside a declared list item holds a declaration whose parent is that item's node (S8 [scope-stack]: a header in a blockquote paragraph takes the item's node as parent).

````markdown
# Doc

- **Claim (Parent):** p.
  - > **Claim (Quoted):** q.
````

```json expected
{
  "nodes": {
    "@claim:parent": {"type": "Claim", "topic": "Parent", "line": 3},
    "@claim:quoted": {"type": "Claim", "topic": "Quoted", "parent": "@claim:parent", "line": 4}
  },
  "edges": [
    ["@claim:parent", "@claim:quoted", "contains"]
  ]
}
```

A list nested in an item closes without closing the item: a later sibling of the nested item keeps the outer item as its parent, and its typed citation has that sibling as its source (S8 [scope-stack], list-item rule 1; S9 [supersession]).

````markdown
# Doc

- **Goal (P):** p.
  - **Claim (A):** a.
    - **Claim (B):** b.
  - **Claim (W):** w. [-> @claim:b (supports)]
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 4},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@claim:a", "line": 5},
    "@claim:w": {"type": "Claim", "topic": "W", "parent": "@goal:p", "line": 6}
  },
  "edges": [
    ["@claim:a", "@claim:b", "contains"],
    ["@claim:w", "@claim:b", "supports"],
    ["@goal:p", "@claim:a", "supported_by"],
    ["@goal:p", "@claim:w", "supported_by"]
  ],
  "refs": {
    "@claim:b": [[6, "@claim:w"]]
  }
}
```

An item that holds only a nested list does not end its outer item: the declaration in the nested list and the later sibling both take the outer item as parent (S8 [scope-stack], list-item rule 1).

````markdown
# Doc

- **Goal (P):** p.
  - - **Claim (X):** x.
  - **Claim (W):** w.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@goal:p", "line": 4},
    "@claim:w": {"type": "Claim", "topic": "W", "parent": "@goal:p", "line": 5}
  },
  "edges": [
    ["@goal:p", "@claim:w", "supported_by"],
    ["@goal:p", "@claim:x", "supported_by"]
  ]
}
```

A heading that opens a list item is that item's declaration: the items after it are its siblings, and a later paragraph cites the outer item (S8 [scope-stack], list-item rule 2).

````markdown
# Doc

- **Goal (P):** p.
  - ## **Claim (X):** x.
  - **Claim (W):** w.

**Claim (Y):** y. [-> @goal:p (supports)]
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@goal:p", "line": 4},
    "@claim:w": {"type": "Claim", "topic": "W", "parent": "@goal:p", "line": 5},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 7}
  },
  "edges": [
    ["@claim:y", "@goal:p", "supports"],
    ["@goal:p", "@claim:w", "supported_by"],
    ["@goal:p", "@claim:x", "supported_by"]
  ],
  "refs": {
    "@goal:p": [[7, "@claim:y"]]
  }
}
```

A declaration in an item that holds no declaration of its own takes the nearest declared ancestor as parent (S8 [scope-stack], list-item rule 3).

````markdown
# Doc

- **Goal (P):** p.
  - plain text

    **Claim (X):** x.

**Claim (Y):** y. [-> @claim:x (supports)]
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@goal:p", "line": 6},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 8}
  },
  "edges": [
    ["@claim:y", "@claim:x", "supports"],
    ["@goal:p", "@claim:x", "supported_by"]
  ],
  "refs": {
    "@claim:x": [[8, "@claim:y"]]
  }
}
```

Declaration paragraphs in one item are siblings under the item, and a nested list attaches to the paragraph before it (S8 [scope-stack], list-item rule 3; S13 [containment-precedence]).

````markdown
# Doc

- **Goal (P):** p.

  **Claim (A):** a.

  **Claim (B):** b.

  - **Claim (C):** c.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 5},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@goal:p", "line": 7},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@claim:b", "line": 9}
  },
  "edges": [
    ["@claim:b", "@claim:c", "contains"],
    ["@goal:p", "@claim:a", "supported_by"],
    ["@goal:p", "@claim:b", "supported_by"]
  ]
}
```

A typed heading in a list item, after a declaration paragraph of that item, is declared, and the paragraph's item is its parent (S8 [scope-stack], list-item rule 3).

````markdown
# Doc

- **Goal (P):** p.

  ## **Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@goal:p", "line": 5}
  },
  "edges": [
    ["@goal:p", "@claim:x", "supported_by"]
  ]
}
```

A declaration in a later item is not a child of the lead of the item before it, which has closed (S8 [scope-stack], list-item rule 1: closing an item closes its frames).

````markdown
# Doc

- **Goal (P):** p.

  **Claim (A):** a.
- **Claim (B):** b.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 5},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 6}
  },
  "edges": [
    ["@goal:p", "@claim:a", "supported_by"]
  ],
  "check": ["E_ORPHAN_NODE"]
}
```

A declaration inside a nested list item that has no declaration of its own takes the lead before the list, A, as its parent, not the outer item (S8 [scope-stack], list-item rules 1 and 3).

````markdown
# Doc

- **Goal (P):** p.

  **Claim (A):** a.

  - plain

    **Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 5},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@claim:a", "line": 9}
  },
  "edges": [
    ["@claim:a", "@claim:x", "contains"],
    ["@goal:p", "@claim:a", "supported_by"]
  ]
}
```

A fenced code block before the declaration in a list item does not stop the declaration, which is the item's own (S8 [scope-stack], list-item rule 2): one node, and it is isolated.

````markdown
# Doc

- ```
  code
  ```

  **Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 7}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An HTML block before the declaration in a list item does not stop the declaration: one node, and it is isolated (S8 [scope-stack], list-item rule 2).

````markdown
# Doc

- <div>x</div>

  **Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A thematic break before the declaration in a list item does not stop the declaration: one node, and it is isolated (S8 [scope-stack], list-item rule 2).

````markdown
# Doc

-
  ***

  **Claim (X):** x.
````

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 6}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
