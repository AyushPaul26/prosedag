# F8 [`ref-citation`] - Reference Citation

Conformance examples for F8 [`ref-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `ref-citation-1`; this file holds the others, from `ref-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests a line break after the colon, read as whitespace: the ref site is the line that holds the `[ref:` (F8 [ref-citation]: "a line break inside the citation ... reads as whitespace"; S15 [data-model], *Refs are not a set*). The counterpart of the F4 [untyped-citation] example with a wrapped arrow, without its hint.

```markdown
**Claim (A):** a.

* **Evidence (B):** see [ref:
  @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "parent": "@claim:a", "line": 3}
  },
  "edges": [["@claim:a", "@evidence:b", "supported_by"]],
  "refs": {"@claim:a": [[3, "@evidence:b"]]}
}
```

Tests that a reference to targets nobody declares is kept in `refs`, a file-qualified one under the target as written, and that in a single document it is no `check` finding: `check` tests these targets in workspace mode only (F8 [ref-citation]; FR3 [cross-file-resolution]; S6 [citation-grammar], *Unbound targets*).

```markdown
**Claim (A):** see [ref: @telemetry, file.md#@x].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {
    "@telemetry": [[1, "@claim:a"]],
    "file.md#@x": [[1, "@claim:a"]]
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Tests that a reference citation is no explicit edge, so a child that cites its parent with one supersedes nothing: the containment edge is committed (S9 [supersession]; F8 [ref-citation]: "Creates **no** graph edge").

```markdown
**Decision (D):** d.

- **Risk (R):** r [ref: @decision:d].
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]],
  "refs": {"@decision:d": [[3, "@risk:r"]]}
}
```

Tests several targets in one reference citation: one ref site each, no edge, so every node stays isolated (EC3 [multi-target-citation]; S6 [citation-grammar], *Expansion Rules*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [ref: @claim:a, @claim:b].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Tests that a reference to an alias records its ref under the canonical ID, as a reference to the canonical ID does (EC5 [alias-citation]; S15 [data-model], *Refs are not a set*).

```markdown
**Requirement (Audit Trail) [@AUD-01]:** Log it.

**Decision (Raft):** See [ref: @AUD-01] and [ref: @requirement:audit-trail].
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail": {"type": "Requirement", "topic": "Audit Trail", "aliases": ["@AUD-01"], "line": 1},
    "@decision:raft": {"type": "Decision", "topic": "Raft", "line": 3}
  },
  "refs": {
    "@requirement:audit-trail": [[3, "@decision:raft"], [3, "@decision:raft"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Tests the source of a reference citation at root level, in an untyped top-level heading and in a typed heading: none (`null`) for the first two, the heading's node for the third (EC1 [root-level-citation], first bullet; S8 [scope-stack]: the untyped heading closes the lead).

```markdown
See [ref: @claim:a].

**Claim (A):** a.

# Notes [ref: @claim:a]

## **Goal (G):** g [ref: @claim:a]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@goal:g": {"type": "Goal", "topic": "G", "line": 7}
  },
  "refs": {
    "@claim:a": [[1, null], [5, null], [7, "@goal:g"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Tests a reference citation in a list item's lead paragraph, before its nested list: the source is the item, not the nested child, and both containment edges are kept (EC2 [nested-typed-citation]; S9 [supersession]).

```markdown
**Goal (G):** g.

- **Decision (D):** d [ref: @goal:g].
  - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 4}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@decision:d", "@risk:r", "threatened_by"]
  ],
  "refs": {"@goal:g": [[3, "@decision:d"]]}
}
```

Tests a reference citation on a blockquote line beside an F6 line: the line is no F6 line, so lint reports it as `W_MALFORMED_EDGE`, and the citation on it still counts, with the active node as its source (S7 [edge-block-grammar]; S5 [compiler-linter-split], `W_MALFORMED_EDGE`: "a citation on it is still read: it gives its edges and its ref sites"; F8 [ref-citation]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> [edge: supports] -> @claim:a
> see [ref: @claim:a]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[6, "@decision:d"]]},
  "lint": ["W_MALFORMED_EDGE"]
}
```

Negative: a reference citation in a code span, a fenced code block or an indented code block is inert: no ref and no warning (FR6 [code-fence-isolation], rules 1 and 2). The input holds a fence of its own, so it is wrapped in four backticks.

````markdown
**Claim (A):** a `[ref: @claim:a]`.

```
[ref: @claim:a]
```

    [ref: @claim:a]
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: a reference citation in a metadata value is value text: no ref, and no citation code from lint, so neither it nor the untyped arrow citation beside it draws a hint (S18 [metadata-grammar] item 3; S6 [citation-grammar], *Hint*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [meta: basis] see [ref: @claim:a] and [-> @claim:a]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "metadata": {"basis": "see [ref: @claim:a] and [-> @claim:a]"}, "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Tests a reference to a node of another file of the workspace, file-qualified and bare: both bind to the node, give a ref each and no edge, and the qualified file is the node's own, so `check` finds nothing but the two isolated nodes (F8 [ref-citation]; EC6 [file-qualified-citation]).

```markdown file=a.md
**Claim (Q):** q.
```

```markdown file=b.md
**Decision (D):** d [ref: a.md#@claim:q] and [ref: @claim:q].
```

```json expected
{
  "nodes": {
    "@claim:q": {"type": "Claim", "topic": "Q", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "refs": {
    "@claim:q": [[1, "@decision:d"], [1, "@decision:d"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

In a workspace, a reference to a target no file declares is `E_TARGET_NOT_FOUND`, one finding per target as written, whatever the number of its sites (FR3 [cross-file-resolution]; the spec's *What one finding is* paragraph). The counterpart of the untyped example in `cross-file-resolution.md`, without its hints.

```markdown file=a.md
**Claim (A):** a [ref: @gone] [ref: @gone].
```

```markdown file=b.md
**Claim (B):** b [ref: @gone].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1}
  },
  "refs": {
    "@gone": [[1, "@claim:a"], [1, "@claim:a"], [1, "@claim:b"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_TARGET_NOT_FOUND"]
}
```

In a workspace, a reference citation beside a typed citation of the same undeclared target is a second finding: the typed citation is the dangling edge, the reference the citation of an undeclared target; both are ref sites (the spec's *What one finding is* paragraph, as for the untyped clause in `cross-file-resolution.md`).

```markdown file=a.md
**Claim (A):** a [-> @claim:b (supports)].
```

```markdown file=b.md
**Claim (B):** b [-> @claim:ghost (supports)] [ref: @claim:ghost].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:ghost", "supports"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:ghost": [[1, "@claim:b"], [1, "@claim:b"]]
  },
  "check": ["E_TARGET_NOT_FOUND", "E_TARGET_NOT_FOUND"]
}
```

A reference whose file part names no file, to a node that is declared, binds to the node, and `check` reports the missing file, in a single document too (EC6 [file-qualified-citation] item 1; the spec's *What one finding is* paragraph: the file check of a bound target, for a citation typed or untyped).

```markdown
**Claim (X):** x.

**Claim (Y):** y [ref: other.md#@claim:x].
```

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 1},
    "@claim:y": {"type": "Claim", "topic": "Y", "line": 3}
  },
  "refs": {"@claim:x": [[3, "@claim:y"]]},
  "check": ["E_FILE_NOT_FOUND", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A reference to an alias that two nodes declare binds to neither: its ref stays under the alias as written, and `check` reports `E_AMBIGUOUS_TARGET` once; neither node has an edge (FR2 [id-collision]; S6 [citation-grammar], *Unbound targets*; F8 [ref-citation]).

```markdown
**Claim (A) [@DUP]:** a.

**Claim (B) [@DUP]:** b [ref: @DUP].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "aliases": ["@DUP"], "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "aliases": ["@DUP"], "line": 3}
  },
  "refs": {"@DUP": [[3, "@claim:b"]]},
  "check": ["E_AMBIGUOUS_TARGET", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

In a workspace, a file-qualified reference through a file that exists but does not declare the node: `a.md#@claim:x`, declared in `c.md`, binds to `@claim:x` and is `E_PROVENANCE_MISMATCH` (EC6 [file-qualified-citation] item 3); `a.md#@claim:z`, which no file declares, keeps its ref as written and is `E_TARGET_NOT_FOUND_IN_FILE` (item 2). A reference adds no edge, so both nodes stay isolated (F8 [ref-citation]; the spec's *What one finding is* paragraph).

```markdown file=a.md
# Notes
```

```markdown file=c.md
**Claim (X):** x.
```

```markdown file=b.md
**Claim (C):** c [ref: a.md#@claim:x, a.md#@claim:z].
```

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 1}
  },
  "refs": {
    "@claim:x": [[1, "@claim:c"]],
    "a.md#@claim:z": [[1, "@claim:c"]]
  },
  "check": ["E_PROVENANCE_MISMATCH", "E_TARGET_NOT_FOUND_IN_FILE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```
