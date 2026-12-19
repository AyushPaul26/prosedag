# FR6 [`code-fence-isolation`] - Code fence contamination

Conformance examples for FR6 [`code-fence-isolation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `code-fence-isolation-1`; this file holds the others, from `code-fence-isolation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests block code isolation for an indented code block: the declaration and the citation inside it are invisible to the graph walker, so there is no node B and no edge (FR6 [code-fence-isolation], rule 1, `IndentedCodeBlock`). The line is declaration-shaped, and lint reads indented code for that one warning: `W_INDENTED_CODE_HEADER` (S20 [indentation-guards] item 3). The citation in the block draws nothing.

```markdown
**Claim (A):** a.

    **Claim (B):** b [-> @claim:a (supports)].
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

Tests inline trigger immunity: a citation inside a code span is literal (FR6 [code-fence-isolation], rule 2).

```markdown
**Claim (A):** a.

**Claim (B):** b `[-> @claim:a (supports)]` literal.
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

Tests inline trigger immunity for a header: a whole header inside a code span is no declaration (FR6 [code-fence-isolation], rule 2).

```markdown
`**Decision (Topic):**` is literal text.

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Tests header code payload extraction: a code span inside the header contributes its raw text to topic and slug (FR6 [code-fence-isolation], rule 3).

```markdown
**Decision (`LMDB` Engine):** Use it.

**Claim (C):** c [-> @decision:lmdb-engine (supports)].
```

```json expected
{
  "nodes": {
    "@decision:lmdb-engine": {"type": "Decision", "topic": "LMDB Engine", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 3}
  },
  "edges": [["@claim:c", "@decision:lmdb-engine", "supports"]],
  "refs": {"@decision:lmdb-engine": [[3, "@claim:c"]]}
}
```

A fenced block that holds declarations, an F6 line and an unspaced arrow is invisible to the parser and the linter: no node and no warning (FR6 [code-fence-isolation], rule 1). The input holds a fence of its own, so it is wrapped in four backticks.

````markdown
```markdown
- **Decisoin (auth):** Inside code block.
- **Decision (auth)** Missing colon inside fence.
> [edge: implements] -> path with spaces/doc.md#@node
[->@unspaced]
```
````

```json expected
{
  "nodes": {}
}
```

An untyped citation inside a code span in a plain paragraph is not a ref and draws no edge (FR6 [code-fence-isolation], rule 2; S6 [citation-grammar], inline prose stream).

```markdown
# Doc

**Claim (A):** a.

**Claim (B):** b. Example: `[-> @claim:a]`
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A typed citation inside a code span in a list item is no edge and no ref. The list item declares B under the lead A, so the containment edge stands (FR6 [code-fence-isolation], rule 2; S8 [scope-stack]).

```markdown
# Doc

**Claim (A):** a.

- **Claim (B):** b. Example: `[-> @claim:a (depends_on)]`
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@claim:a", "line": 5}
  },
  "edges": [["@claim:a", "@claim:b", "contains"]]
}
```

An unspaced arrow inside a code span is not a citation, so it draws no `W_UNSPACED_ARROW` (FR6 [code-fence-isolation], rule 2; S6 [citation-grammar]).

```markdown
# Doc

**Claim (B):** b. Example: `[->@claim:a]`
```

```json expected
{
  "nodes": {
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An HTML comment that holds a citation is inert inside a code span and inside a fence: no node and no warning (FR6 [code-fence-isolation], rules 2 and 4). The input holds a fence of its own, so it is wrapped in four backticks.

````markdown
Code `<!-- @todo [-> @claim:b] -->` span.

```
<!-- note [→ @claim:a] -->
```
````

```json expected
{
  "nodes": {}
}
```

A relation inside a code span is inert, so no relation warning is given for it (FR6 [code-fence-isolation], rule 2; S11 [config-contract]).

```markdown
**Claim (A):** a. `[-> @claim:b (bogus)]`
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A citation inside a fence is inert, so no relation warning is given for it (FR6 [code-fence-isolation], rule 1). The input holds a fence of its own, so it is wrapped in four backticks.

````markdown
```
[-> @claim:b (bogus)]
```
````

```json expected
{
  "nodes": {}
}
```

An F6 and an F7 line inside a code span that spans lines of a blockquote paragraph are literal text: no edge, no metadata, and lint reports nothing about them or about the span's lines (FR6 [code-fence-isolation], rule 2; S7 [edge-block-grammar]; S18 [metadata-grammar]). Such a line starts inside the span, so it is no line of its own.

```markdown
**Claim (A):** a.

**Decision (D):** d.

> Syntax: `
> [edge: supports] -> @claim:a
> [meta: status] leaked
> `
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An F6 and an F7 line inside an HTML comment that spans lines of a blockquote paragraph are literal text: no edge, no metadata and no warning (FR6 [code-fence-isolation], rule 4).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> Note <!--
> [edge: supports] -> @claim:a
> [meta: status] leaked
> -->
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An F6 and an F7 line inside a link title that spans lines of a blockquote paragraph are literal text: no edge, no metadata and no warning (FR6 [code-fence-isolation], rule 4).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> See [the guide](https://example.com "
> [edge: supports] -> @claim:a
> [meta: status] leaked
> ").
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

In a plain paragraph, an `[edge:` line inside a code span and a `[meta:` line inside an HTML comment are literal text, so lint does not report them as edge or metadata lines outside a blockquote (FR6 [code-fence-isolation], rules 2 and 4; S7 [edge-block-grammar]; S18 [metadata-grammar]).

```markdown
**Claim (A):** The edge syntax is `
[edge: supports] -> @claim:a
` and metadata is <!--
[meta: owner] bob
-->.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A code span that spans lines leaves the lines after its close live: the F6 and F7 lines after it give their edge and metadata. The line the span opens on is prose beside an edge line, `W_MALFORMED_EDGE`, and the line it closes on is an inert line, with no warning (FR6 [code-fence-isolation], rule 2; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> Syntax: `x
> y`
> [edge: supports] -> @claim:a
> [meta: status] open
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "open"}, "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

Link text is prose, not an inert construct, so an F6 line inside link text that spans lines of a blockquote paragraph still gives its edge, and the link's other lines are prose beside an edge line (FR6 [code-fence-isolation], rule 4; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> [the edge
> [edge: supports] -> @claim:a
> ](https://example.com)
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE", "W_MALFORMED_EDGE"]
}
```

A backslash hard break is a line break of the prose, so the F6 line after it gives its edge, and the line before it is prose beside an edge line (FR6 [code-fence-isolation]; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> Syntax\
> [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A hard break of two trailing spaces is a line break of the prose, so the F6 line after it gives its edge, and the line before it is prose beside an edge line (FR6 [code-fence-isolation]; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> Syntax  
> [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE"]
}
```

A link destination that a newline cuts off makes no link: no destination holds a line break, so the F6 line after it is a line of its own and gives its edge, and the other two lines are prose beside an edge line (FR6 [code-fence-isolation], rule 4; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> See [the guide](https://example.com
> [edge:supports]->@claim:a
> )
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "lint": ["W_MALFORMED_EDGE", "W_MALFORMED_EDGE"]
}
```

An F6 and an F7 line inside the alt text of a reference-style image that spans lines of a blockquote paragraph are literal text: the definition makes the bracket an image, so there is no edge, no metadata and no warning (FR6 [code-fence-isolation], rule 4; S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> ![the
> [edge: supports] -> @claim:a
> [meta: status] leaked
> ][fig]

[fig]: fig.png
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A backtick in an F7 value opens a code span as CommonMark reads it, and the span runs to the backtick on the next line, so that line is an inert line: `cmd` is set to the value as written, `owner` is not set, and lint reports nothing about the second line (S18 [metadata-grammar] items 1 and 3; S7 [edge-block-grammar]).

```markdown
**Decision (D):** d.

> [meta: cmd] `make
> [meta: owner] bob`
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"cmd": "`make"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An inline link's destination may start on the next line, after the `(`. That line starts inside the link's parenthesised part, so it is an inert line: `[meta:k]v` is the destination, and there is no metadata and no warning (FR6 [code-fence-isolation], rule 4; S6 [citation-grammar], *Inert*; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> See [a](
> [meta:k]v)
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An unquoted attribute value of an inline HTML tag may start on the next line, after the `=`. That line starts inside the tag, so it is an inert line: there is no metadata and no warning (FR6 [code-fence-isolation], rule 4; S6 [citation-grammar], *Inert*; S7 [edge-block-grammar]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> x <a title=
> [meta:k] v>
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```
