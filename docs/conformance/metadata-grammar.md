# S18 [`metadata-grammar`] - Node Metadata Grammar (F7 [metadata-line])

Conformance examples for S18 [`metadata-grammar`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `metadata-grammar-1`; this file holds the others, from `metadata-grammar-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Negative: a key with an uppercase letter breaks `MetaKey`; the line sets nothing and is `W_MALFORMED_METADATA` (S18 [metadata-grammar] item 2).

```markdown
**Claim (A):** a.

> [meta: Status] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

Negative: a line with a key and no value is not an F7 [metadata-line] line (S18 [metadata-grammar] item 3: "`> [meta: status]` alone is not an F7 line").

```markdown
**Claim (A):** a.

> [meta: status]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

Negative: whitespace between the key and `]` breaks `MetaLine` (S18 [metadata-grammar] item 2: "There is no whitespace between the key and `]`").

```markdown
**Claim (A):** a.

> [meta: status ] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

`EdgeWs` may be empty after `[meta:` and after `]`; a key may hold digits, `_` and `-` after its first letter (S18 [metadata-grammar], the EBNF and item 2).

```markdown
**Claim (A):** a.

> [meta:review_by-2]2026-12-01
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"review_by-2": "2026-12-01"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

The value is the text as written: a code span keeps its backticks, a character reference is not decoded, and inner whitespace is kept (S18 [metadata-grammar] item 3).

```markdown
**Claim (A):** a.

> [meta: cmd] `make test`
> [meta: note] a &amp; b
> [meta: gap] two  spaces
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"cmd": "`make test`", "note": "a &amp; b", "gap": "two  spaces"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A citation inside a value is part of the value: it gives no edge and no ref (S18 [metadata-grammar] item 3).

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [meta: basis] see [-> @claim:a (supports)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "metadata": {"basis": "see [-> @claim:a (supports)]"}, "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Negative: a lazy continuation line, with no `>` of its own, is not F7 [metadata-line]; the line before it still is. The lazy line is one `W_MALFORMED_METADATA` (S18 [metadata-grammar] item 1 and *Advisory*: "A line gets at most one `W_MALFORMED_METADATA`").

```markdown
**Claim (A):** a.

> [meta: status] open
[meta: owner] team
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"status": "open"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

A value wrapped onto the next line keeps only its first line; the continuation, beside a valid F7 line and no F6 line, is `W_MALFORMED_METADATA` (S18 [metadata-grammar] *Advisory*).

```markdown
**Claim (A):** a.

> [meta: note] a long
> value
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"note": "a long"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

Tests five spaces after `>`: they open an indented code block inside the blockquote, so the line sets no metadata, and lint reports it as `W_INDENTED_CODE_HEADER`, not as `W_MALFORMED_METADATA` (S18 [metadata-grammar] item 1; S7 [edge-block-grammar], the indentation limit; S20 [indentation-guards] item 3).

```markdown
**Claim (A):** a.

>     [meta: status] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Negative: an `[meta:` line in a plain paragraph is not F7 [metadata-line]; it sets nothing and is `W_MALFORMED_METADATA` (S18 [metadata-grammar] *Advisory*: "Elsewhere it is any line that starts with `[meta:`").

```markdown
**Claim (A):** a.

[meta: status] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

Negative: an `[meta:` line in a list item inside a blockquote is not F7 [metadata-line] (S18 [metadata-grammar] item 1 and *Advisory*).

```markdown
**Claim (A):** a.

> - [meta: status] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

Negative: an `[meta:` line in a heading inside a blockquote is not F7 [metadata-line] (S18 [metadata-grammar] *Advisory*).

```markdown
**Claim (A):** a.

> ## [meta: status] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA"]
}
```

A key repeated in a later blockquote on the same node keeps its first value; the repeat is `W_DUPLICATE_METADATA_KEY`. A prose paragraph between them closes no scope (S18 [metadata-grammar] item 5; S8 [scope-stack]).

```markdown
**Claim (A):** a.

> [meta: status] open

More prose.

> [meta: status] closed
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"status": "open"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_DUPLICATE_METADATA_KEY"]
}
```

The same key on two nodes is no repeat: each node has its own metadata (S18 [metadata-grammar] item 5).

```markdown
**Claim (A):** a.

> [meta: status] open

**Claim (B):** b.

> [meta: status] closed
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"status": "open"}, "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "metadata": {"status": "closed"}, "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An `[meta:` line that breaks the grammar beside a valid F6 [cross-boundary-edge] line is `W_MALFORMED_METADATA`, not `W_MALFORMED_EDGE`; the edge stands (S7 [edge-block-grammar]: "A line that starts with `[meta:` is the exception"; S18 [metadata-grammar] *Advisory*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [edge: supports] -> @claim:a
> [meta: Bad] x
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_METADATA"]
}
```

A prose line in a paragraph that holds a valid F6 [cross-boundary-edge] line and a valid F7 line is `W_MALFORMED_EDGE` only (S18 [metadata-grammar] *Advisory*: "beside a valid F6 line, S7 [edge-block-grammar] reports such a line as `W_MALFORMED_EDGE`").

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [meta: status] open
> [edge: supports] -> @claim:a
> stray prose
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "metadata": {"status": "open"}, "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A malformed citation inside a value is value text: no edge, no ref and no citation warning, here neither `W_UNSPACED_ARROW` nor `W_UNKNOWN_RELATION` (S18 [metadata-grammar] item 3).

```markdown
**Claim (A):** a.

> [meta: basis] see [->@claim:a (nope)] and [-> @claim:b
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"basis": "see [->@claim:a (nope)] and [-> @claim:b"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: an empty key, a key that starts with a digit and `[meta` with no colon are not `MetaLine`, so none sets metadata. The first two start with `[meta:`, so each is `W_MALFORMED_METADATA`; `[meta s] x` does not, so it is prose with no warning (S18 [metadata-grammar] item 2 and *Advisory*).

```markdown
**Claim (A):** a.

> [meta: ] x

> [meta: 1s] x

> [meta s] x
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_METADATA", "W_MALFORMED_METADATA"]
}
```

A citation in a value gives no edge and no ref, but a citation on another line of the same paragraph still gives its edge and its ref, at its own line. That line is prose beside a valid F7 line, so it is also `W_MALFORMED_METADATA` (S18 [metadata-grammar] item 3 and *Advisory*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [meta: basis] see [-> @claim:a (supports)]
> also [-> @claim:a (refutes)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "metadata": {"basis": "see [-> @claim:a (supports)]"}, "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[6, "@claim:b"]]},
  "lint": ["W_MALFORMED_METADATA"]
}
```

An `[edge:` line with no arrow beside a valid F7 line and no valid F6 [cross-boundary-edge] line is `W_MALFORMED_EDGE` only: the wrapped-value rule skips `[edge:` lines (S18 [metadata-grammar] *Advisory*; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [meta: status] open
> [edge: supports] @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "metadata": {"status": "open"}, "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```
