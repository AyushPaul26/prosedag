# FR2 [`id-collision`] - ID collision

Conformance examples for FR2 [`id-collision`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `id-collision-1`; this file holds the others, from `id-collision-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Topics that differ only after the 64-character cap collide as well (FR2 [id-collision], the hint; S1 [canonical-id], step 6).

```markdown
**Claim (alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima one):** A.

**Claim (alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima two):** B.
```

```json expected
{
  "fatal": "E_DUPLICATE_NODE_ID"
}
```

Collisions are also fatal across the files of a workspace (FR2 [id-collision]).

```markdown file=a.md
**Claim (Shared):** In file a.
```

```markdown file=b.md
**Claim (Shared):** In file b.
```

```json expected
{
  "fatal": "E_DUPLICATE_NODE_ID"
}
```

An alias declared twice but never cited is not an error (FR2 [id-collision], last sentence).

```markdown
**Claim (A) [@DUP]:** First.

**Claim (B) [@DUP]:** Second.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "aliases": ["@DUP"], "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "aliases": ["@DUP"], "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A citation of an alias declared by two nodes is `E_AMBIGUOUS_TARGET` and binds to neither (FR2 [id-collision]): the edge and the ref stay under the alias as written (S6 [citation-grammar], *Unbound targets*), so the citing node is not an orphan.

```markdown
**Claim (A) [@DUP]:** First.

**Claim (B) [@DUP]:** Second.

**Decision (D):** Cites it [-> @DUP (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "aliases": ["@DUP"], "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "aliases": ["@DUP"], "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [["@decision:d", "@DUP", "supports"]],
  "refs": {
    "@DUP": [[5, "@decision:d"]]
  },
  "check": ["E_AMBIGUOUS_TARGET", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A typed citation of an alias that two nodes in different files declare is `E_AMBIGUOUS_TARGET` and binds to neither (FR2 [id-collision]; S6 [citation-grammar], *Unbound targets*): the edge and the ref stay under the alias as written. The other citation, of a canonical ID, binds as usual.

```markdown file=a.md
**Claim (One) [@DUP]:** one.

**Claim (Three):** three. [-> @DUP (supports)]
```

```markdown file=b.md
**Claim (Two) [@DUP]:** two. [-> @claim:one (supports)]
```

```json expected
{
  "nodes": {
    "@claim:one": {"type": "Claim", "topic": "One", "aliases": ["@DUP"], "line": 1},
    "@claim:three": {"type": "Claim", "topic": "Three", "line": 3},
    "@claim:two": {"type": "Claim", "topic": "Two", "aliases": ["@DUP"], "line": 1}
  },
  "edges": [
    ["@claim:three", "@DUP", "supports"],
    ["@claim:two", "@claim:one", "supports"]
  ],
  "refs": {
    "@DUP": [[3, "@claim:three"]],
    "@claim:one": [[1, "@claim:two"]]
  },
  "check": ["E_AMBIGUOUS_TARGET"]
}
```

An ambiguous alias is one `E_AMBIGUOUS_TARGET` however often it is cited, and a file part on it is not checked (the spec's *What one finding is* paragraph; EC6 [file-qualified-citation]).

```markdown
**Claim (A) [@DUP]:** a.

**Claim (B) [@DUP]:** b [-> @DUP] [-> @DUP (supports)] [-> missing.md#@DUP].
```

```json expected
{
  "nodes": {
    "@claim:a": {
      "type": "Claim",
      "topic": "A",
      "line": 1,
      "aliases": [
        "@DUP"
      ]
    },
    "@claim:b": {
      "type": "Claim",
      "topic": "B",
      "line": 3,
      "aliases": [
        "@DUP"
      ]
    }
  },
  "edges": [
    [
      "@claim:b",
      "@DUP",
      "supports"
    ]
  ],
  "refs": {
    "@DUP": [
      [
        3,
        "@claim:b"
      ],
      [
        3,
        "@claim:b"
      ]
    ],
    "missing.md#@DUP": [
      [
        3,
        "@claim:b"
      ]
    ]
  },
  "check": [
    "E_AMBIGUOUS_TARGET",
    "E_ORPHAN_NODE"
  ],
  "lint": ["H_UNTYPED_ARROW", "H_UNTYPED_ARROW"]
}
```
