# S16 [`path-provenance`] - File Paths as Provenance, Not Identity

Conformance examples for S16 [`path-provenance`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `path-provenance-1`; this file holds the others, from `path-provenance-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Moving the files to other directories and renaming them changes no ID and no edge; the same node and edge output as the previous example (S16 [path-provenance]: "Moving or renaming a file ... does not change any ID"; S2 [id-invariance], file path immunity).

```markdown file=archive/old/rules.md
**Requirement (Audit Trail) [@AUD-01]:** Append-only log.
```

```markdown file=impl/raft-notes.md
**Decision (Raft):** Embed a log.

> [edge: implements] -> archive/old/rules.md#@AUD-01
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail": {"type": "Requirement", "topic": "Audit Trail", "aliases": ["@AUD-01"], "line": 1},
    "@decision:raft": {"type": "Decision", "topic": "Raft", "line": 1}
  },
  "edges": [
    ["@decision:raft", "@requirement:audit-trail", "implements"]
  ]
}
```

Negative: a file-qualified citation of an alias binds to the canonical ID; neither the edge nor the ref key carries the path (S16 [path-provenance]: "never in node IDs or edge sources/targets"; EC5 [alias-citation], file-qualified alias).

```markdown file=a.md
**Requirement (Audit Trail) [@AUD-01]:** Append-only log.
```

```markdown file=b.md
**Decision (Raft):** Embed a log [-> a.md#@AUD-01 (satisfies)].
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
