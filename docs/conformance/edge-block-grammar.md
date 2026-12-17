# S7 [`edge-block-grammar`] - Cross-Boundary Edge Grammar (F6 [cross-boundary-edge])

Conformance examples for S7 [`edge-block-grammar`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `edge-block-grammar-1`; this file holds the others, from `edge-block-grammar-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Negative: an edge split across two lines gives no edge; the `[edge:` line is `W_MALFORMED_EDGE` (S7 [edge-block-grammar]: "an edge split across two lines ... is none"; S5 [compiler-linter-split]).

```markdown
**Claim (A):** a.

> [edge: supports]
> -> @claim:z
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

Tests the indentation limit: after `>` one optional space plus three more (four spaces in all) still gives the edge, and `→` is accepted (S7 [edge-block-grammar]: "four spaces still give the edge").

```markdown
**Claim (A):** a.

**Claim (B):** b.

>    [edge: supports] → @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]]
}
```

Tests five spaces after `>`: they open an indented code block inside the blockquote, so the line gives no edge, and lint reports it as `W_INDENTED_CODE_HEADER` (S7 [edge-block-grammar]: "`>     [edge: supports] -> @claim:a` (five spaces) gives no edge"; S20 [indentation-guards] item 3).

```markdown
**Claim (A):** a.

**Claim (B):** b.

>     [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Negative: a file path with a space is not an `EdgePath`; no edge, and `W_UNQUOTED_PATH_WITH_SPACES` (S7 [edge-block-grammar], the normative path constraint). The specific code replaces `W_MALFORMED_EDGE` on that line.

```markdown
**Claim (A):** a.

> [edge: supports] -> my file.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_UNQUOTED_PATH_WITH_SPACES"]
}
```

Two F6 [cross-boundary-edge] lines in one blockquote paragraph each give an edge from the same source node, here with two packaged relations (S7 [edge-block-grammar]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> [edge: supports] -> @claim:a
> [edge: depends_on] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [
    ["@claim:b", "@claim:a", "supports"],
    ["@claim:b", "@claim:a", "depends_on"]
  ]
}
```

An `[edge:` line in a plain paragraph gives no edge and lints `W_MALFORMED_EDGE`; a prose line beside it draws no warning of its own (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

Prose line
[edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line in a list item outside a blockquote gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]: F6 exists only inside a blockquote).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

- [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line in an indented continuation of a list item, outside a blockquote, gives no edge and lints `W_MALFORMED_EDGE`, with the arrow `→` as with `->` (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

- item

  [edge: supports] → @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line in a heading inside a blockquote gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]: a heading inside a blockquote is not F6).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> ## [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line in a list item inside a blockquote gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]: a list item inside a blockquote is not F6).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> - [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line in the continuation of a list item inside a blockquote gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> - item
>
>   [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A blockquote inside an undeclared list item still holds F6 lines: the edge comes from the active node B, the last declaration before the list (S7 [edge-block-grammar]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

- > [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]]
}
```

A blockquote inside a list item inside a blockquote, three levels deep, still holds F6 lines, and the edge comes from the active node (S7 [edge-block-grammar]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> - item
>
>   > [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]]
}
```

A blockquote inside a declared list item gives an F6 edge from that item's node, and that edge supersedes the item's containment edge to its parent (S7 [edge-block-grammar]; S9 [supersession]).

```markdown
# Doc

**Claim (A):** a.

- **Claim (D):** d.

  > [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:d": {"type": "Claim", "topic": "D", "parent": "@claim:a", "line": 5}
  },
  "edges": [["@claim:d", "@claim:a", "supports"]]
}
```

A line with fewer `>` than its blockquote depth is a lazy continuation line: it gives no edge, and `W_MALFORMED_EDGE` is reported at that line (S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Claim (S):** s.

> > Context.
> [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

The lazy line at depth three: a line with two `>` under a paragraph with three gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Claim (S):** s.

> > > Context
> > [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A line with the full depth of `>` (two) is F6 and gives the edge; the prose line beside it in the same paragraph lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
**Claim (A):** a.

**Claim (S):** s.

> > Context.
> > [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "edges": [["@claim:s", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A blockquote inside a list item, with its full `>`, gives the edge from the active node S; the prose line beside it lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
**Claim (A):** a.

**Claim (S):** s.

- > Context
  > [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "edges": [["@claim:s", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line in the outer blockquote after a nested blockquote is still checked: with the arrow `=>` it gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a.

> outer text
>
> > inner text
>
> [edge: supports] => @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A spaced file path in an `[edge:` line outside a blockquote lints `W_MALFORMED_EDGE` only, since the line is not an F6 edge and the path is never parsed (S7 [edge-block-grammar], normative path constraint; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a.

[edge: implements] -> specs/core systems/storage.md#@req:audit
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

In a paragraph outside a blockquote, each `[edge:` line is flagged at its own line with `W_MALFORMED_EDGE`, and a prose line between them draws no warning of its own (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a.
[edge: supports] -> @claim:a
Prose line
[edge: depends_on] → @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE", "W_MALFORMED_EDGE"]
}
```

In a blockquote paragraph, a lazy `[edge:` line after a valid edge line gives no edge and lints `W_MALFORMED_EDGE`, while the valid line keeps its edge (S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Claim (S):** s.

> [edge: supports] -> @claim:a
[edge: supports] -> @claim:b
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 5}
  },
  "edges": [["@claim:s", "@claim:a", "supports"]],
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A lazy `[edge:` line in a blockquote inside a list item gives no edge and lints `W_MALFORMED_EDGE`, and the node declared in that blockquote has no edge, so `check` reports it as an orphan (S7 [edge-block-grammar]; S8 [scope-stack]).

```markdown
- > **Claim (G):** g.
  [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:g": {"type": "Claim", "topic": "G", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A lazy `[edge:` line with an unknown relation gives no edge and only `W_MALFORMED_EDGE`, with no relation warning; the full-depth line above it gives its edge (S7 [edge-block-grammar]; S11 [config-contract]).

```markdown
**Claim (B):** b.

**Claim (S):** s.

> [edge: supports] -> @claim:b
   [edge: zzz] -> @claim:b
```

```json expected
{
  "nodes": {
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "edges": [["@claim:s", "@claim:b", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A lazy `[edge:` line after YAML frontmatter gives no edge and lints `W_MALFORMED_EDGE`, and the frontmatter lines count in the node's `line` (S7 [edge-block-grammar]; S14 [immutable-syntax]; S15 [data-model]).

```markdown
---
title: t
---
> **Claim (E):** e.
[edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:e": {"type": "Claim", "topic": "E", "line": 4}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An F6 line with a spaced file path and the arrow `→` gives no edge and lints `W_UNQUOTED_PATH_WITH_SPACES`, which replaces `W_MALFORMED_EDGE` on that line (S7 [edge-block-grammar], normative path constraint).

```markdown
> [edge: implements] → specs/core systems/storage.md#@req:audit
```

```json expected
{
  "nodes": {},
  "lint": ["W_UNQUOTED_PATH_WITH_SPACES"]
}
```

A valid F6 edge line beside a prose line still gives its edge, here closing a cycle with the typed citation in A, and the prose line lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a. [-> @claim:b (supports)]

**Claim (B):** b.

> [edge: supports] -> @claim:a
> (see appendix)
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:a", "supports"]
  ],
  "refs": {"@claim:b": [[3, "@claim:a"]]},
  "check": ["E_CYCLE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A line break after the arrow ends the F6 edge: `EdgeWs` admits no line break, so the line gives no edge and lints `W_MALFORMED_EDGE`, and the next line draws no warning (S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Claim (S):** s.

> [edge: supports] ->
> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An `[edge:` line outside a blockquote, in a plain paragraph or in a list item, gives no edge and lints `W_MALFORMED_EDGE` once per line; the typed citation in A still gives its edge and ref (S7 [edge-block-grammar]; F6 [cross-boundary-edge]).

```markdown
# Doc

**Claim (A):** a. [-> @claim:b (supports)]

**Claim (B):** b.

[edge: supports] -> @claim:a

- [edge: depends_on] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [["@claim:a", "@claim:b", "supports"]],
  "refs": {"@claim:b": [[3, "@claim:a"]]},
  "lint": ["W_MALFORMED_EDGE", "W_MALFORMED_EDGE"]
}
```

An `[edge:` line in a heading or in a list item inside a blockquote gives no edge and lints `W_MALFORMED_EDGE` once per line, each in its own blockquote (S7 [edge-block-grammar]).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> ## [edge: supports] -> @claim:a

> - [edge: depends_on] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE", "W_MALFORMED_EDGE"]
}
```

An F6 line with trailing text after its target gives no edge, and the linter flags the drop with `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; S5 [compiler-linter-split]).

```markdown
# Doc

**Claim (A):** a.

> [edge: supports] → @claim:a (see appendix)
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

`=>` is not an F6 arrow: the line gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; F6 [cross-boundary-edge] accepts `->` or `→` only).

```markdown
# Doc

**Claim (A):** a.

> [edge: supports] => @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

`-→` is not an F6 arrow: the line gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; F6 [cross-boundary-edge] accepts `->` or `→` only).

```markdown
# Doc

**Claim (A):** a.

> [edge: supports] -→ @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

`⟶` is not an F6 arrow: the line gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]; F6 [cross-boundary-edge] accepts `->` or `→` only).

```markdown
# Doc

**Claim (A):** a.

> [edge: supports] ⟶ @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A relation name must start with a lowercase letter: `Supports` gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar], `RelationName`; S6 [citation-grammar]).

```markdown
# Doc

**Claim (A):** a.

> [edge: Supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A target without `@` is not an F6 target: the line gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar], `EdgeTarget`).

```markdown
# Doc

**Claim (A):** a.

> [edge: supports] -> claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

An arrow split by a space (`- >`) is not an arrow: the line gives no edge and lints `W_MALFORMED_EDGE` (S7 [edge-block-grammar]).

```markdown
# Doc

**Claim (A):** a.

> [edge: supports] - > @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_EDGE"]
}
```

`EdgeWs` admits a tab: a tab after `[edge:` and a tab on each side of the arrow still give the edge (S7 [edge-block-grammar], `EdgeWs`).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b.

> [edge:	supports]	->	@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]]
}
```
