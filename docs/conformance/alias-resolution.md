# S3 [`alias-resolution`] - Aliases

Conformance examples for S3 [`alias-resolution`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `alias-resolution-1`; this file holds the others, from `alias-resolution-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A node may declare several aliases, kept in declaration order (S3 [alias-resolution]; S4 [header-grammar], the grammar `(HeaderWs '[' Alias ']')*`).

```markdown
**Claim (Multi Alias) [@m2] [@m1]:** Two aliases.
```

```json expected
{
  "nodes": {
    "@claim:multi-alias": {"type": "Claim", "topic": "Multi Alias", "aliases": ["@m2", "@m1"], "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An alias equal to the canonical ID of a different node is a fatal identity collision, `E_DUPLICATE_NODE_ID` (S3 [alias-resolution]).

```markdown
**Claim (A):** First.

**Claim (B) [@claim:a]:** Second, alias collides with the first node's ID.
```

```json expected
{
  "fatal": "E_DUPLICATE_NODE_ID"
}
```

A legacy alias in canonical form is valid as long as no node has that canonical ID (S3 [alias-resolution]).

```markdown
**Sub-question [Empirical] (Failover) [@oq:legacy-truncated-slug]:** Q.
```

```json expected
{
  "nodes": {
    "@sub-question:failover": {"type": "Sub-question", "topic": "Failover", "qualifier": "Empirical", "aliases": ["@oq:legacy-truncated-slug"], "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An alias citation and a canonical citation of the same target give one edge, since edges are a set (S15 [data-model]); each citation still records a ref site.

```markdown
**Requirement (R) [@REQ-1]:** Needed.

**Claim (C):** Holds [-> @REQ-1 (supports)].
Also [-> @requirement:r (supports)].
```

```json expected
{
  "nodes": {
    "@requirement:r": {"type": "Requirement", "topic": "R", "aliases": ["@REQ-1"], "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 3}
  },
  "edges": [
    ["@claim:c", "@requirement:r", "supports"]
  ],
  "refs": {
    "@requirement:r": [[3, "@claim:c"], [4, "@claim:c"]]
  }
}
```

An alias equal to the canonical ID of a node in another file of the workspace is the same fatal identity collision as in one file (S3 [alias-resolution]; FR2 [id-collision], "across files of a workspace").

```markdown file=a.md
**Claim (Old name):** old.
```

```markdown file=b.md
**Claim (New name) [@claim:old-name]:** new.
```

```json expected
{
  "fatal": "E_DUPLICATE_NODE_ID"
}
```

A legacy alias in canonical form, declared in one file, resolves for a typed citation in another file while no node has that canonical ID (S3 [alias-resolution]; EC5 [alias-citation], "Alias lookup is workspace-wide"). Edge and ref carry the canonical ID.

```markdown file=a.md
**Sub-question (Truncation) [@oq:legacy-truncated-slug]:** q.
```

```markdown file=b.md
**Claim (Answer):** a. [-> @oq:legacy-truncated-slug (supports)]
```

```json expected
{
  "nodes": {
    "@sub-question:truncation": {"type": "Sub-question", "topic": "Truncation", "aliases": ["@oq:legacy-truncated-slug"], "line": 1},
    "@claim:answer": {"type": "Claim", "topic": "Answer", "line": 1}
  },
  "edges": [
    ["@claim:answer", "@sub-question:truncation", "supports"]
  ],
  "refs": {
    "@sub-question:truncation": [[1, "@claim:answer"]]
  }
}
```

A target matches an alias exactly, case included: `@aud-01` does not bind `[@AUD-01]`, so the typed citation binds to no node (S3 [alias-resolution]; S6 [citation-grammar], *Unbound targets*).

```markdown
**Requirement (Audit) [@AUD-01]:** a.

**Decision (D):** d [-> @aud-01 (implements)].
```

```json expected
{
  "nodes": {
    "@requirement:audit": {
      "type": "Requirement",
      "topic": "Audit",
      "line": 1,
      "aliases": [
        "@AUD-01"
      ]
    },
    "@decision:d": {
      "type": "Decision",
      "topic": "D",
      "line": 3
    }
  },
  "edges": [
    [
      "@decision:d",
      "@aud-01",
      "implements"
    ]
  ],
  "refs": {
    "@aud-01": [
      [
        3,
        "@decision:d"
      ]
    ]
  },
  "check": [
    "E_ORPHAN_NODE",
    "E_TARGET_NOT_FOUND"
  ]
}
```

An alias equal to its own node's canonical ID is allowed and changes nothing (S3 [alias-resolution]).

```markdown
**Claim (A) [@claim:a]:** a.

**Claim (B):** b [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {
      "type": "Claim",
      "topic": "A",
      "line": 1,
      "aliases": [
        "@claim:a"
      ]
    },
    "@claim:b": {
      "type": "Claim",
      "topic": "B",
      "line": 3
    }
  },
  "edges": [
    [
      "@claim:b",
      "@claim:a",
      "supports"
    ]
  ],
  "refs": {
    "@claim:a": [
      [
        3,
        "@claim:b"
      ]
    ]
  }
}
```
