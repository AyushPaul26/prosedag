# EC6 [`file-qualified-citation`] - File-Qualified Citation

Conformance examples for EC6 [`file-qualified-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `file-qualified-citation-1`; this file holds the others, from `file-qualified-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Negative: a missing file is `E_FILE_NOT_FOUND` (EC6 [file-qualified-citation], item 1). The citation binds to no node, so the edge keeps the bare ID as its target (S16 [path-provenance]) and the ref keeps the target as written, file included.

```markdown
**Goal (G):** g.

* **Claim (C):** c [-> nofile.md#@claim:z (supports)].
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@claim:c", "supported_by"],
    ["@claim:c", "@claim:z", "supports"]
  ],
  "refs": {
    "nofile.md#@claim:z": [[3, "@claim:c"]]
  },
  "check": ["E_FILE_NOT_FOUND"]
}
```

Negative: the file exists but the node is declared in another file: `E_PROVENANCE_MISMATCH` (EC6 [file-qualified-citation], item 3). The edge and the ref bind to the node's canonical ID and `check` reports the mismatch, so the rerouting is never silent; `@claim:x` is not an orphan.

```markdown file=a.md
# Notes
```

```markdown file=c.md
**Claim (X):** x.
```

```markdown file=b.md
**Goal (G):** g.

* **Claim (C):** c [-> a.md#@claim:x (supports)].
```

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 1},
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@claim:c", "supported_by"],
    ["@claim:c", "@claim:x", "supports"]
  ],
  "refs": {
    "@claim:x": [[3, "@claim:c"]]
  },
  "check": ["E_PROVENANCE_MISMATCH"]
}
```

Tests that a file-qualified alias resolves to the canonical ID before the provenance check (EC5 [alias-citation], second paragraph; EC6 [file-qualified-citation]).

```markdown file=a.md
**Claim (Q) [@Q-1]:** q.
```

```markdown file=b.md
**Decision (D):** d [-> a.md#@Q-1 (supports)].
```

```json expected
{
  "nodes": {
    "@claim:q": {"type": "Claim", "topic": "Q", "aliases": ["@Q-1"], "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [["@decision:d", "@claim:q", "supports"]],
  "refs": {"@claim:q": [[1, "@decision:d"]]}
}
```

EC6 item 1 comes before the provenance check: a file that is not in the workspace is `E_FILE_NOT_FOUND`, also when the node is declared in another file (EC6 [file-qualified-citation], second paragraph). Here the file `x.md` is missing and `@claim:b` is declared in the same document: the file is checked, never used to find the node, so the edge and the ref bind to `@claim:b` and `check` reports the missing file (EC6 [file-qualified-citation], item 1).

```markdown
**Claim (B):** b.

**Claim (F):** f. [-> x.md#@claim:b (supports)]
```

```json expected
{
  "nodes": {
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1},
    "@claim:f": {"type": "Claim", "topic": "F", "line": 3}
  },
  "edges": [
    ["@claim:f", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:b": [[3, "@claim:f"]]
  },
  "check": ["E_FILE_NOT_FOUND"]
}
```

The three outcomes side by side in one workspace, through F6 edges and one typed citation (EC6 [file-qualified-citation], items 1 to 3): `gone.md` is missing (`E_FILE_NOT_FOUND`; the edge still binds to `@claim:b`, declared in `b.md`); `d.md` exists and does not declare `@claim:b`, which is declared in `b.md` (`E_PROVENANCE_MISMATCH`, the typed citation binds to the canonical ID); `d.md` exists and no file declares `@claim:none` (`E_TARGET_NOT_FOUND_IN_FILE`, the edge keeps the bare ID). `@claim:d` has no edge.

```markdown file=a.md
**Claim (A):** a.

> [edge: supports] -> gone.md#@claim:b

**Claim (C):** c. [-> d.md#@claim:b (supports)]

**Claim (E):** e.

> [edge: supports] -> d.md#@claim:none
```

```markdown file=b.md
**Claim (B):** b.
```

```markdown file=d.md
**Claim (D):** d.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:e": {"type": "Claim", "topic": "E", "line": 7},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 1}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:c", "@claim:b", "supports"],
    ["@claim:e", "@claim:none", "supports"]
  ],
  "refs": {
    "@claim:b": [[5, "@claim:c"]]
  },
  "check": ["E_FILE_NOT_FOUND", "E_PROVENANCE_MISMATCH", "E_TARGET_NOT_FOUND_IN_FILE", "E_ORPHAN_NODE"]
}
```

One finding per written target: each typed citation of a node through a file that exists and does not declare it is one `E_PROVENANCE_MISMATCH`, and each F6 block is a target of its own (EC6 [file-qualified-citation], item 3; S7 [edge-block-grammar]). Three typed citations and two F6 blocks give five findings; the edges bind to the canonical ID, and only the typed citations record refs. `@claim:c` has no edge.

```markdown file=a.md
**Claim (A):** a. [-> c.md#@claim:b (supports)]

> [edge: depends_on] -> c.md#@claim:b

**Claim (D):** d. [-> c.md#@claim:b (supports)]

> [edge: depends_on] -> c.md#@claim:b

**Claim (F):** f. [-> c.md#@claim:b (supports)]
```

```markdown file=b.md
**Claim (B):** b.
```

```markdown file=c.md
**Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 5},
    "@claim:f": {"type": "Claim", "topic": "F", "line": 9},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 1}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:a", "@claim:b", "depends_on"],
    ["@claim:d", "@claim:b", "supports"],
    ["@claim:d", "@claim:b", "depends_on"],
    ["@claim:f", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"], [5, "@claim:d"], [9, "@claim:f"]]
  },
  "check": ["E_PROVENANCE_MISMATCH", "E_PROVENANCE_MISMATCH", "E_PROVENANCE_MISMATCH", "E_PROVENANCE_MISMATCH", "E_PROVENANCE_MISMATCH", "E_ORPHAN_NODE"]
}
```

One dangling edge written with and without a missing file part is one edge and one finding per code (the spec's *What one finding is* paragraph; EC6 [file-qualified-citation] item 1).

```markdown
**Claim (A):** a [-> other.md#@x (supports)] [-> @x (supports)] [-> @x (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {
      "type": "Claim",
      "topic": "A",
      "line": 1
    }
  },
  "edges": [
    [
      "@claim:a",
      "@x",
      "supports"
    ]
  ],
  "refs": {
    "other.md#@x": [
      [
        1,
        "@claim:a"
      ]
    ],
    "@x": [
      [
        1,
        "@claim:a"
      ],
      [
        1,
        "@claim:a"
      ]
    ]
  },
  "check": [
    "E_FILE_NOT_FOUND",
    "E_TARGET_NOT_FOUND"
  ]
}
```

The file check of a bound target counts citation sites: typed and untyped citations on one line from one source are one finding, and a second line is another, in a single document too (the spec's *What one finding is* paragraph; EC6 [file-qualified-citation] item 1).

```markdown
**Claim (X):** x.

**Claim (Y):** y [-> other.md#@claim:x] [-> other.md#@claim:x (supports)].

More [-> other.md#@claim:x (supports)].
```

```json expected
{
  "nodes": {
    "@claim:x": {
      "type": "Claim",
      "topic": "X",
      "line": 1
    },
    "@claim:y": {
      "type": "Claim",
      "topic": "Y",
      "line": 3
    }
  },
  "edges": [
    [
      "@claim:y",
      "@claim:x",
      "supports"
    ]
  ],
  "refs": {
    "@claim:x": [
      [
        3,
        "@claim:y"
      ],
      [
        3,
        "@claim:y"
      ],
      [
        5,
        "@claim:y"
      ]
    ]
  },
  "check": [
    "E_FILE_NOT_FOUND",
    "E_FILE_NOT_FOUND"
  ],
  "lint": ["H_UNTYPED_ARROW"]
}
```

The file check of an F6 edge counts node, file part and source, whatever the relation: two copies of an edge and a third edge that differs only in its relation are one finding (the spec's *What one finding is* paragraph).

```markdown
**Claim (X):** x.

**Claim (Y):** y.

> [edge: supports] -> other.md#@claim:x

> [edge: supports] -> other.md#@claim:x

> [edge: refutes] -> other.md#@claim:x
```

```json expected
{
  "nodes": {
    "@claim:x": {
      "type": "Claim",
      "topic": "X",
      "line": 1
    },
    "@claim:y": {
      "type": "Claim",
      "topic": "Y",
      "line": 3
    }
  },
  "edges": [
    [
      "@claim:y",
      "@claim:x",
      "supports"
    ],
    [
      "@claim:y",
      "@claim:x",
      "refutes"
    ]
  ],
  "check": [
    "E_FILE_NOT_FOUND"
  ]
}
```

A file part names a file whose path from the workspace root ends with `/` and the part; `..` is not resolved, and the tail of a file name names nothing (EC6 [file-qualified-citation], which file a file part names).

```markdown file=specs/governance.md
**Requirement (Audit) [@AUD-01]:** a.
```

```markdown file=services/ingest.md
**Decision (Raft):** r [-> governance.md#@AUD-01 (implements)] [-> ance.md#@AUD-01 (supports)] [-> ../specs/governance.md#@AUD-01 (depends_on)].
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
    "@decision:raft": {
      "type": "Decision",
      "topic": "Raft",
      "line": 1
    }
  },
  "edges": [
    [
      "@decision:raft",
      "@requirement:audit",
      "implements"
    ],
    [
      "@decision:raft",
      "@requirement:audit",
      "supports"
    ],
    [
      "@decision:raft",
      "@requirement:audit",
      "depends_on"
    ]
  ],
  "refs": {
    "@requirement:audit": [
      [
        1,
        "@decision:raft"
      ],
      [
        1,
        "@decision:raft"
      ],
      [
        1,
        "@decision:raft"
      ]
    ]
  },
  "check": [
    "E_FILE_NOT_FOUND",
    "E_FILE_NOT_FOUND"
  ]
}
```

Negative: the file exists and no file declares the node: `E_TARGET_NOT_FOUND_IN_FILE` (EC6 [file-qualified-citation], item 2), one finding for the one citation (section 7). The edge and the ref are kept as for a missing file.

```markdown file=a.md
# Notes
```

```markdown file=b.md
**Goal (G):** g.

* **Claim (C):** c [-> a.md#@claim:z (supports)].
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@claim:c", "supported_by"],
    ["@claim:c", "@claim:z", "supports"]
  ],
  "refs": {
    "a.md#@claim:z": [[3, "@claim:c"]]
  },
  "check": ["E_TARGET_NOT_FOUND_IN_FILE"]
}
```
