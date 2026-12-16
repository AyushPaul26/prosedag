# EC4 [`same-slug-different-type`] - Same Slug, Different Types

Conformance examples for EC4 [`same-slug-different-type`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `same-slug-different-type-1`; this file holds the others, from `same-slug-different-type-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

The same holds across the files of a workspace: FR2 [id-collision] makes only identical canonical IDs collide (EC4 [same-slug-different-type]).

```markdown file=a.md
**Claim (Cache Policy):** Evict LRU.
```

```markdown file=b.md
**Decision (Cache Policy):** Adopt [-> @claim:cache-policy (supports)].
```

```json expected
{
  "nodes": {
    "@claim:cache-policy": {"type": "Claim", "topic": "Cache Policy", "line": 1},
    "@decision:cache-policy": {"type": "Decision", "topic": "Cache Policy", "line": 1}
  },
  "edges": [
    ["@decision:cache-policy", "@claim:cache-policy", "supports"]
  ],
  "refs": {
    "@claim:cache-policy": [[1, "@decision:cache-policy"]]
  }
}
```

Negative: the same type with topics that slugify equally is a collision, fatal (EC4 [same-slug-different-type], only the type prefix isolates; FR2 [id-collision]; S1 [canonical-id]).

```markdown
**Claim (Auth Performance):** One.

**Claim (auth-performance):** Two.
```

```json expected
{
  "fatal": "E_DUPLICATE_NODE_ID"
}
```
