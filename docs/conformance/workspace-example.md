# X2 [`workspace-example`] - Multi-File Cross-Reference Workspace

Conformance examples for X2 [`workspace-example`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `workspace-example-1`; this file holds the others, from `workspace-example-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

An unqualified alias in another file binds workspace-wide to the canonical ID (X2 [workspace-example], alias use; EC5 [alias-citation], workspace-wide lookup).

```markdown file=a.md
**Requirement (Audit Trail) [@AUD-01]:** Append-only log.
```

```markdown file=b.md
**Decision (Raft):** Embed a log [-> @AUD-01 (satisfies)].
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail": {"type": "Requirement", "topic": "Audit Trail", "aliases": ["@AUD-01"], "line": 1},
    "@decision:raft": {"type": "Decision", "topic": "Raft", "line": 1}
  },
  "edges": [
    ["@decision:raft", "@requirement:audit-trail", "satisfies"]
  ],
  "refs": {
    "@requirement:audit-trail": [[1, "@decision:raft"]]
  }
}
```

Negative: an F6 [cross-boundary-edge] edge records no ref (refs come from F4 [untyped-citation], F5 [typed-citation] and F8 [ref-citation] citations only; S15 [data-model]), and the edge is listed once under `edges`.

```markdown file=specs/a.md
**Requirement (Audit Trail) [@AUD-01]:** Append-only log.
```

```markdown file=impl/b.md
**Decision (Raft):** Embed a log.

> [edge: implements] -> specs/a.md#@AUD-01
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail": {"type": "Requirement", "topic": "Audit Trail", "aliases": ["@AUD-01"], "line": 1},
    "@decision:raft": {"type": "Decision", "topic": "Raft", "line": 1}
  },
  "edges": [
    ["@decision:raft", "@requirement:audit-trail", "implements"]
  ],
  "refs": {}
}
```
