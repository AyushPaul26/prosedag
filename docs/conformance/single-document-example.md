# X1 [`single-document-example`] - Single-Document Technical Argument (`storage.md`)

Conformance examples for X1 [`single-document-example`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `single-document-example-1`; this file holds the others, from `single-document-example-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A small variant of the X1 [single-document-example] shape with the Unicode arrow in a list item's continuation line (F5 [typed-citation] accepts `→`; S9 [supersession] suppresses the containment edge).

```markdown
**Decision (Engine) [@DEC-01]:** Use LMDB.

* **Constraint (Zero Copy):** No copies.
  [→ @DEC-01 (satisfies)]
```

```json expected
{
  "nodes": {
    "@decision:engine": {"type": "Decision", "topic": "Engine", "aliases": ["@DEC-01"], "line": 1},
    "@constraint:zero-copy": {"type": "Constraint", "topic": "Zero Copy", "parent": "@decision:engine", "line": 3}
  },
  "edges": [
    ["@constraint:zero-copy", "@decision:engine", "satisfies"]
  ],
  "refs": {
    "@decision:engine": [[4, "@constraint:zero-copy"]]
  }
}
```
