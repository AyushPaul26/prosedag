# S9 [`supersession`] - The Explicit Supersession Rule

Conformance examples for S9 [`supersession`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `supersession-1`; this file holds the others, from `supersession-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

The check is in either direction: a parent that cites its child (forward reference) also discards the candidate parent -> child (S9 [supersession]: "P → C or C → P").

```markdown
**Decision (D):** Use X [-> @risk:r (mitigates)].

- **Risk (R):** Y.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3}
  },
  "edges": [
    ["@decision:d", "@risk:r", "mitigates"]
  ],
  "refs": {
    "@risk:r": [[1, "@decision:d"]]
  }
}
```

Negative: an untyped citation is no explicit edge, so it does not supersede; the containment edge is committed (S9 [supersession]: "across all parsed citations (F5 [typed-citation] and F6 [cross-boundary-edge])"; F4 [untyped-citation] creates no edge).

```markdown
**Decision (D):** d.

- **Risk (R):** r [-> @decision:d].
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3}
  },
  "edges": [
    ["@decision:d", "@risk:r", "threatened_by"]
  ],
  "refs": {
    "@decision:d": [[3, "@risk:r"]]
  },
  "lint": ["H_UNTYPED_ARROW"]
}
```

Single-hop only: the grandchild cites the grandparent, which supersedes nothing; both adjacent parent-child candidates are kept (S9 [supersession], *Scope boundary*), and the three edges form a cycle that `check` reports as one `E_CYCLE`.

```markdown
**Goal (G):** g.

- **Claim (A):** a.
  - **Evidence (E):** e [-> @goal:g (supports)].
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:g", "line": 3},
    "@evidence:e": {"type": "Evidence", "topic": "E", "parent": "@claim:a", "line": 4}
  },
  "edges": [
    ["@goal:g", "@claim:a", "supported_by"],
    ["@claim:a", "@evidence:e", "supported_by"],
    ["@evidence:e", "@goal:g", "supports"]
  ],
  "refs": {
    "@goal:g": [[4, "@evidence:e"]]
  },
  "check": ["E_CYCLE"]
}
```

An F6 [cross-boundary-edge] edge from child to parent also supersedes the containment candidate (S9 [supersession]). An F6 edge adds no ref (S15 [data-model], *Refs are not a set*).

```markdown
## **Decision (D):** d.

**Risk (R):** r.

> [edge: threatens] -> @decision:d
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3}
  },
  "edges": [
    ["@risk:r", "@decision:d", "threatens"]
  ]
}
```

A typed citation in the outer item, after its nested item closes, has the outer item as its source and cites the nested item's node: it supersedes the containment edge, so the only edge into the child is the explicit one (S9 [supersession]).

````markdown
# Doc

- **Goal (P):** p.
  - **Claim (A):** a.

  P relies on A [-> @claim:a (depends_on)]
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 4}
  },
  "edges": [
    ["@goal:p", "@claim:a", "depends_on"]
  ],
  "refs": {
    "@claim:a": [[6, "@goal:p"]]
  }
}
```

A file-qualified citation of the parent by its alias supersedes the containment edge (S9 [supersession]; EC6 [file-qualified-citation]: the ref binds to the canonical ID). The workspace holds one file.

````markdown file=storage.md
# Storage

**Decision (Storage Engine Choice) [@DEC-01]:** We select LMDB.

* **Risk (Virtual Memory Exhaustion):** big alloc.
  [-> storage.md#@DEC-01 (threatens)]
````

```json expected
{
  "nodes": {
    "@decision:storage-engine-choice": {"type": "Decision", "topic": "Storage Engine Choice", "aliases": ["@DEC-01"], "line": 3},
    "@risk:virtual-memory-exhaustion": {"type": "Risk", "topic": "Virtual Memory Exhaustion", "parent": "@decision:storage-engine-choice", "line": 5}
  },
  "edges": [
    ["@risk:virtual-memory-exhaustion", "@decision:storage-engine-choice", "threatens"]
  ],
  "refs": {
    "@decision:storage-engine-choice": [[6, "@risk:virtual-memory-exhaustion"]]
  }
}
```

A file-qualified citation of the parent by its canonical ID supersedes the containment edge too (S9 [supersession]; EC6 [file-qualified-citation]). The workspace holds one file.

````markdown file=storage.md
# Storage

**Decision (Storage Engine Choice) [@DEC-01]:** We select LMDB.

* **Risk (Virtual Memory Exhaustion):** big alloc.
  [-> storage.md#@decision:storage-engine-choice (threatens)]
````

```json expected
{
  "nodes": {
    "@decision:storage-engine-choice": {"type": "Decision", "topic": "Storage Engine Choice", "aliases": ["@DEC-01"], "line": 3},
    "@risk:virtual-memory-exhaustion": {"type": "Risk", "topic": "Virtual Memory Exhaustion", "parent": "@decision:storage-engine-choice", "line": 5}
  },
  "edges": [
    ["@risk:virtual-memory-exhaustion", "@decision:storage-engine-choice", "threatens"]
  ],
  "refs": {
    "@decision:storage-engine-choice": [[6, "@risk:virtual-memory-exhaustion"]]
  }
}
```
