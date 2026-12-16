# F5 [`typed-citation`] - Typed Citation

Conformance examples for F5 [`typed-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `typed-citation-1`; this file holds the others, from `typed-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests `→` and supersession: the child cites its parent, so the containment edge is dropped but `parent` stays (F5 [typed-citation]; S9 [supersession]).

```markdown
**Decision (D):** d.

* **Risk (R):** r [→ @decision:d (threatens)].
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3}
  },
  "edges": [["@risk:r", "@decision:d", "threatens"]],
  "refs": {"@decision:d": [[3, "@risk:r"]]}
}
```

Negative: an uppercase relation makes the bracket prose: no edge, no ref, no warning (S6 [citation-grammar], `RelationName ::= [a-z][a-z0-9_-]*`).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a (Supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Tests that an unconfigured relation still gives the edge but lints `W_UNKNOWN_RELATION` with the packaged `relations` list (S5 [compiler-linter-split]; S11 [config-contract]).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a (bogus)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "bogus"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_UNKNOWN_RELATION"]
}
```

A citation in a typed heading inside a list item is an edge from that heading's node. Two such nodes that cite each other form one cycle (F5 [typed-citation]; the spec's *Diagnostic reporting* paragraph).

```markdown
- **Claim (Y):** y. [-> @claim:x (supports)]
- ## **Claim (X):** x. [-> @claim:y (supports)]
```

```json expected
{
  "nodes": {
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 2}
  },
  "edges": [["@claim:y", "@claim:x", "supports"], ["@claim:x", "@claim:y", "supports"]],
  "refs": {
    "@claim:x": [[1, "@claim:y"]],
    "@claim:y": [[2, "@claim:x"]]
  },
  "check": ["E_CYCLE"]
}
```

A citation in a typed heading under a Goal heading gives the edge, and the containment edge it would imply is superseded, but the child keeps its `parent` (F5 [typed-citation]; S9 [supersession]).

```markdown
## **Goal (P):** p.

### **Claim (X):** x. [-> @goal:p (supports)]
```

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "parent": "@goal:p", "line": 3}
  },
  "edges": [["@claim:x", "@goal:p", "supports"]],
  "refs": {"@goal:p": [[3, "@claim:x"]]}
}
```
