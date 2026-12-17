# S6 [`citation-grammar`] - Compound Citation Grammar (Forms F4 [untyped-citation], F5 [typed-citation] & F8 [ref-citation])

Conformance examples for S6 [`citation-grammar`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `citation-grammar-1`; this file holds the others, from `citation-grammar-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests that a citation may wrap across lines, each break reading as whitespace (S6 [citation-grammar]: "`[-> @claim:a,` / `@claim:b` / `(supports)]` gives both `supports` edges"). The ref site is the line that holds the arrow (S15 [data-model], *Refs are not a set*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a,
@claim:b
(supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"],
    ["@decision:d", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  }
}
```

Tests that a clause holding only a relation keeps the parse, gives no edge, and is linted `W_MALFORMED_CITATION` (S6 [citation-grammar]: "`(refutes)` in `[-> @a (supports); (refutes)]`").

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a (supports); (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

Negative: a bracket with no valid target (`@REQ#3` is not a TargetID, and the relation `Supports` is not lowercase) is prose: no edge, no ref, no warning (S6 [citation-grammar]: "A bracket with no valid target at all ... stays prose and gets no warning").

```markdown
**Claim (A):** see [-> @REQ#3 (supports)] and [-> @claim:a (Supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Tests that a later arrow restarts the bracket: only the inner citation counts, and the first arrow is an unclosed citation with a valid target after it, linted `W_MALFORMED_CITATION` once (S6 [citation-grammar], "A citation bracket runs from the last arrow", and the unclosed-citation paragraph).

```markdown
**Claim (A):** a.

**Claim (C):** c.

**Decision (D):** x [-> @claim:a and then [-> @claim:c (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [["@decision:d", "@claim:c", "supports"]],
  "refs": {"@claim:c": [[5, "@decision:d"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A backslash-escaped bracket is text, so a citation in escaped brackets gives no edge, no ref and no warning (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a.

**Claim (B):** b. \[-> @claim:a (supports)\]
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

The same literal rule holds for escaped brackets around a target that a node declares later (S6 [citation-grammar], *Literal*): no edge and no ref.

```markdown
**Claim (A):** a. \[-> @claim:x (supports)\]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An entity-encoded open bracket is text, so the arrow after it starts no citation (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a.

**Claim (B):** b. &#91;-> @claim:a (supports)]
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

A hexadecimal entity pair for both brackets is text too (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a.

**Claim (B):** b. &#x5B;-> @claim:a (supports)&#93;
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

A backslash-escaped close bracket does not close the citation, so the arrow is unclosed with a valid target after it: no edge and no ref, and one `W_MALFORMED_CITATION` (S6 [citation-grammar], *Literal* and the unclosed-citation rule).

```markdown
**Claim (A):** a.

**Claim (B):** b. [-> @claim:a (supports)\]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A citation used as the link text of an inline link is a citation (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. [-> @claim:x (supports)](https://e.com)

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

A citation nested in link text is a citation, and the outer brackets are the link's (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. [see [-> @claim:x (supports)]](u)

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

A citation in a full reference link's text is a citation; the label after it is inert (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. [-> @claim:x (supports)][r]

[r]: https://e.com

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

A shortcut reference with a matching definition is still a citation: the definition does not change a citation in text or in link text (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. [-> @claim:x (supports)]

[-> @claim:x (supports)]: https://e.com

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

A citation in the title of a link is inert (S6 [citation-grammar], *Inline prose stream*: link destinations and titles are inert).

```markdown
**Claim (A):** a. [docs](https://e.com "[-> @claim:x (supports)]")

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

The alt text of an image is inert (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. ![-> @claim:x (supports)](i.png)

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An autolink is inert, so a citation inside it gives no edge and no ref (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. <https://e.com/[-> @claim:x (supports)]>

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An attribute of an inline HTML tag is inert (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. <span title="[-> @claim:x (supports)]">t</span>

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

The text between inline HTML tags is prose, so a citation there is a citation (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. <span>[-> @claim:x (supports)]</span>

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

Unspaced arrow in link text: the citation counts and the linter reports the unspaced arrow (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a. [->@claim:x (supports)](https://e.com)

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "lint": ["W_UNSPACED_ARROW"]
}
```

Unspaced arrow in a citation nested in link text: as the spaced form, with one `W_UNSPACED_ARROW` (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a. [see [->@claim:x (supports)]](u)

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "lint": ["W_UNSPACED_ARROW"]
}
```

Unspaced arrow in a full reference link's text: the citation counts and the linter reports it once (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a. [->@claim:x (supports)][r]

[r]: https://e.com

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "lint": ["W_UNSPACED_ARROW"]
}
```

Unspaced arrow in a shortcut reference with a definition: the citation counts; the definition's label is not in the prose stream, so the linter reports one `W_UNSPACED_ARROW` (S6 [citation-grammar], *Advisory* and *Invariant*).

```markdown
**Claim (A):** a. [->@claim:x (supports)]

[->@claim:x (supports)]: https://e.com

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "lint": ["W_UNSPACED_ARROW"]
}
```

An unspaced arrow in a link title is inert: no edge, no ref, and no warning (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. [docs](https://e.com "[->@claim:x (supports)]")

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An unspaced arrow in image alt text is inert: no edge, no warning (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. ![->@claim:x (supports)](i.png)

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An unspaced arrow inside an autolink is inert: no edge, no ref and no warning (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. <https://e.com/[->@claim:x (supports)]>

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An unspaced arrow in an HTML attribute is inert: no edge, no warning (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. <span title="[->@claim:x (supports)]">t</span>

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An unspaced arrow between inline HTML tags is a citation: the edge and ref stand, and the linter reports the unspaced arrow (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a. <span>[->@claim:x (supports)]</span>

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "lint": ["W_UNSPACED_ARROW"]
}
```

A citation inside an inline HTML comment is inert: no edge and no ref (S6 [citation-grammar], *Inline prose stream*).

```markdown
**Claim (A):** a. <!-- [-> @claim:x (supports)] --> done.

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A backslash-escaped dash leaves the arrow as rendered text, `[-> @x (rel)]`, so the bracket is a citation (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a. [\-> @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

An entity-encoded arrow reads as rendered text, `→`, so the bracket is a citation (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a. [&rarr; @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

An entity-encoded `>` reads as rendered text, `->`, so the bracket is a citation (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a. [-&gt; @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

Entity-encoded brackets are text, so the citation inside them is no citation (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a. &#91;-> @claim:x (supports)&#93;

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A named entity for the open bracket is text, so the arrow after it starts no citation (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a. &lbrack;-> @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A backslash-escaped `@` reads as rendered text, so the rendered arrow is followed directly by `@`: the bracket is a citation, and the linter reports the unspaced arrow (S6 [citation-grammar], *Literal* and *Advisory*).

```markdown
**Claim (A):** a. [->\@claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "lint": ["W_UNSPACED_ARROW"]
}
```

Without a link reference definition, the label of a full reference link is prose, so the citation counts (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. [foo][-> @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

With a matching definition, the same label is inert: no edge and no ref (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. [foo][-> @claim:x (supports)]

**Claim (X):** x.

[-> @claim:x (supports)]: https://e.com
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Without a definition, the alt text of a shortcut image is prose, so the citation counts (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. ![-> @claim:x (supports)]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "edges": [["@claim:a", "@claim:x", "supports"]],
  "refs": {"@claim:x": [[1, "@claim:a"]]}
}
```

With a matching definition, the shortcut image's alt text is inert: no edge and no ref (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. ![-> @claim:x (supports)]

**Claim (X):** x.

[-> @claim:x (supports)]: i.png
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

An escaped backslash before a bracket leaves the bracket live, so the citation counts (S6 [citation-grammar], *Literal*).

```markdown
**Claim (A):** a.

**Claim (B):** b. \\[-> @claim:a (supports)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]}
}
```

An arrow that no `]` closes, with a valid target after it, gives no edge and is linted once as `W_MALFORMED_CITATION` (S6 [citation-grammar], *unclosed citation*).

```markdown
**Claim (D):** d [->@claim:a
```

```json expected
{
  "nodes": {
    "@claim:d": {"type": "Claim", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A clause with only a relation keeps the parse after commas: the other clause's edge stands, the relation-only clause gives no edge, and the linter reports it as `W_MALFORMED_CITATION` (S6 [citation-grammar], *relation-only clause*).

```markdown
**Claim (A):** a.

**Claim (S):** s.

x [-> @claim:a (supports); , (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 3}
  },
  "edges": [["@claim:s", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[5, "@claim:s"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

A list item that is not a target is dropped and linted, and the other targets keep their relation. The lead cites itself, which is an edge and a cycle, and the undeclared `@claim:b` is `E_TARGET_NOT_FOUND` (S6 [citation-grammar], *list items*; S8 [scope-stack], the lead paragraph is the source).

```markdown
**Claim (A):** a.

x [-> @claim:a, junk, , @claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "edges": [["@claim:a", "@claim:a", "supports"], ["@claim:a", "@claim:b", "supports"]],
  "refs": {
    "@claim:a": [[3, "@claim:a"]],
    "@claim:b": [[3, "@claim:a"]]
  },
  "check": ["E_CYCLE", "E_TARGET_NOT_FOUND"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

Two junk items in one shared-relation clause are two `W_MALFORMED_CITATION` warnings; the valid target keeps the relation (S6 [citation-grammar], *list items*).

```markdown
**Claim (A):** a.

x [-> @claim:a, junk1, junk2 (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "edges": [["@claim:a", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_CYCLE"],
  "lint": ["W_MALFORMED_CITATION", "W_MALFORMED_CITATION"]
}
```

A junk item in a clause with a relation is dropped and linted, and the next clause's valid target stays untyped: a ref and no edge (S6 [citation-grammar], *list items*).

```markdown
**Claim (A):** a.

x [-> junk (supports); @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A target that is not a target (`@REQ#3`) in an untyped list is dropped and linted, and the valid target keeps its ref (S6 [citation-grammar], *list items*).

```markdown
**Claim (A):** a.

x [-> @claim:a, @REQ#3].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A wrapped citation whose junk item is on the next line is linted at the citation's line, and its ref is on the arrow's line (S6 [citation-grammar], *list items*; S15 [data-model], *Refs are not a set*).

```markdown
**Claim (A):** a.

y
x [-> @claim:a,
junk].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@claim:a": [[4, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

Empty clauses are ignored. The untyped target stays a ref with no edge, and the later clause keeps its own relation, giving an edge to the undeclared `@claim:b`, which `check` reports as `E_TARGET_NOT_FOUND` (S6 [citation-grammar], *empty clauses*).

```markdown
**Claim (A):** a.

x [-> @claim:a;; @claim:b (refutes);].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "edges": [["@claim:a", "@claim:b", "refutes"]],
  "refs": {
    "@claim:a": [[3, "@claim:a"]],
    "@claim:b": [[3, "@claim:a"]]
  },
  "check": ["E_TARGET_NOT_FOUND"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

In a single document an untyped citation's target is not checked (F4 [untyped-citation]): a file-qualified target whose file is not compiled gives no finding, and its ref keeps the target as written, since nothing declares the bare target (S6 [citation-grammar], *Unbound targets*).

```markdown
**Claim (A):** a.

x [-> @claim:a, file.md#@x, @claim:b].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {
    "@claim:a": [[3, "@claim:a"]],
    "file.md#@x": [[3, "@claim:a"]],
    "@claim:b": [[3, "@claim:a"]]
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

A bracket with no valid target, a relation that is not valid, or a code span is prose: no edge, no ref, no warning (S6 [citation-grammar], *no valid target*; FR6 [code-fence-isolation]).

```markdown
**Claim (A):** a.

x [-> @REQ#3 (supports)].

x [-> not a target (bogus)].

x [-> @claim:a (Supports)].

x `[-> @claim:a, junk]`.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A clause made only of empty list items is ignored: the target stands as an untyped ref and nothing is linted (S6 [citation-grammar], *empty list items*).

```markdown
**Claim (A):** a.

x [-> ,; @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

Empty list items after the target are ignored too: the target stands as an untyped ref and nothing is linted (S6 [citation-grammar], *empty list items*).

```markdown
**Claim (A):** a.

x [-> @claim:a; ,].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

With the config's relations set to `supports`, a relation-only clause gives no edge and no unknown-relation warning, and the linter reports it as `W_MALFORMED_CITATION`; the other clause gives the lead's self-edge, so `check` reports the cycle (S6 [citation-grammar], *relation-only clause*; S11 [config-contract]).

```markdown
**Claim (A):** a.

x [-> @claim:a (supports); (refutes)].
```

```json config
{"relations": ["supports"]}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "edges": [["@claim:a", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_CYCLE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A bracket with a relation and no target is prose, with no warning (S6 [citation-grammar], *no valid target*).

```markdown
**Claim (A):** a.

x [-> (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An unspaced arrow in an untyped citation to an undeclared target gives one `W_UNSPACED_ARROW` and a ref, with no edge (S6 [citation-grammar], *Advisory*; F4 [untyped-citation]).

```markdown
**Decision (auth):** Migrate. [→@requirement:compliance]
```

```json expected
{
  "nodes": {
    "@decision:auth": {"type": "Decision", "topic": "auth", "line": 1}
  },
  "refs": {"@requirement:compliance": [[1, "@decision:auth"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW", "W_UNSPACED_ARROW"]
}
```

An unspaced arrow is linted only in a closed bracket with a valid target (S6 [citation-grammar], *Advisory*): the closed citation with a junk item gets one unspaced warning and one malformed warning.

```markdown
**Claim (A):** a.

x [->@claim:a, junk].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "refs": {"@claim:a": [[3, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION", "W_UNSPACED_ARROW"]
}
```

A bracket with no valid target is prose: no ref and no warning, even when unspaced (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a.

x [->junk (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A bracket whose target is `@REQ#3`, which is not a target, is prose: no ref and no warning, even when unspaced (S6 [citation-grammar], *no valid target*).

```markdown
**Claim (A):** a.

x [->@REQ#3].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An unclosed arrow with a valid target after it, unspaced, is linted once as `W_MALFORMED_CITATION` and not as `W_UNSPACED_ARROW` (S6 [citation-grammar], *unclosed citation*).

```markdown
**Claim (A):** a.

x [->@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

Each unspaced arrow is flagged at its own line, two on one line and in a list item too; `[->]` and spaced arrows get none (S6 [citation-grammar], *Advisory*).

```markdown
**Claim (A):** a.

**Claim (B):** b [->@claim:a]
more prose
and [->@claim:a] again [→@claim:a].

- item [->@claim:a]
  next [->@claim:a] and [-> @claim:a] and [->]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "refs": {
    "@claim:a": [
      [3, "@claim:b"], [5, "@claim:b"], [5, "@claim:b"],
      [7, "@claim:b"], [8, "@claim:b"], [8, "@claim:b"]
    ]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": [
    "H_UNTYPED_ARROW", "H_UNTYPED_ARROW", "H_UNTYPED_ARROW",
    "H_UNTYPED_ARROW", "H_UNTYPED_ARROW", "H_UNTYPED_ARROW",
    "W_UNSPACED_ARROW", "W_UNSPACED_ARROW", "W_UNSPACED_ARROW", "W_UNSPACED_ARROW", "W_UNSPACED_ARROW"
  ]
}
```

Seven one-line HTML comments hold citations and tags: none of them is a node, an edge, a ref or a warning (S6 [citation-grammar], *Inline prose stream*; HTML comments are not linted, S5 [compiler-linter-split]).

```markdown
<!-- @Claim:old -->

<!-- @Claim [→ @claim:a] -->

<!-- @Claim:base [→ @goal:x (supports)] -->

<!-- [-> @claim:a] -->

<!-- @claim:a [-> @claim:b (supports)] -->

<!-- @todo [-> @claim:b (refutes)] -->

<!-- @todo tidy -->
```

```json expected
{
  "nodes": {}
}
```

Block and multi-line comments, a comment in a `div`, two comments on a line, `<!-->` and a long comment are all inert (S6 [citation-grammar], *Inline prose stream*; S5 [compiler-linter-split]).

```markdown
<!-- note
[-> @claim:a]
-->

<!--
@Claim:old
-->

<div><!-- @claim:a [-> @claim:b] --></div>

<!-- @Claim:a --> <!-- [-> @claim:b] -->

<!--> <!-- [-> @claim:b] -->

<!-- a long note that goes on a long note that goes on a long note that goes on a long note that goes on [-> @claim:a] -->
```

```json expected
{
  "nodes": {}
}
```

Inline comments inside prose, across breaks, after a code span, and in an image or link title that wraps are inert (S6 [citation-grammar], *Inline prose stream*).

```markdown
Text <!-- note [→ @claim:a] --> more.

Inline <!-- @todo later --> and <!-- @note: x --> and <!-- [-> @claim:a] -->.

First line,
second <!-- [→ @goal:y (supports)] --> tag,
hard break\
<!-- @Claim:base
[→ @goal:x] --> then <!-- @Claim:z --> end.

Code `span
across` then <!-- @Claim:a --> tag,
![alt
text](x.png) <!-- @Claim:b --> and
[link](u "title
on two lines") <!-- @Claim:c --> end.
```

```json expected
{
  "nodes": {}
}
```

An HTML comment that is never closed runs to the end of the document as a CommonMark HTML block, so the citation in it is inert: no node, edge, ref or warning (S6 [citation-grammar], *Inline prose stream*).

```markdown
<!-- note [-> @claim:a]
```

```json expected
{
  "nodes": {}
}
```

A bracket with a relation and no valid target after a declaration is prose, with no warning (S6 [citation-grammar], *no valid target*).

```markdown
**Claim (A):** a. [-> not a target (bogus)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Several unclosed arrows, each with a valid target after it, are each linted once; the text after a later arrow is part of its own bracket (S6 [citation-grammar], *unclosed citation*; *citation bracket*).

```markdown
**Claim (D):** d [->@claim:a

x [-> @claim:a and then

x [-> @claim:a, junk

x [-> @claim:a(supports)

x [-> @claim:a.

x [-> t.md#@claim:a

see [-> @claim:a (supports) [-> junk]

# h [-> @claim:a

> q [-> @claim:a

see [-> @claim:a

next ] para

see [-> @claim:a and [-> @claim:b

text.

see [->
@claim:a
```

```json expected
{
  "nodes": {
    "@claim:d": {"type": "Claim", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": [
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION",
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION",
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION",
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION",
    "W_MALFORMED_CITATION"
  ]
}
```

An unclosed citation with a typed closed citation after it at the root: the typed citation has no source node, so it is an orphan edge (S6 [citation-grammar], *citation bracket*; EC1 [root-level-citation]).

```markdown
x [→ @claim:a and [→ @claim:b (supports)].
```

```json expected
{
  "nodes": {},
  "edges": [[null, "@claim:b", "supports"]],
  "refs": {"@claim:b": [[1, null]]},
  "check": ["E_ORPHAN_EDGE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

An unspaced arrow before a later arrow leaves the first arrow unclosed: the first is `W_MALFORMED_CITATION` and the later one is the unspaced citation (S6 [citation-grammar], *citation bracket*; *Advisory*).

```markdown
x [->@claim:a[->@claim:b]
```

```json expected
{
  "nodes": {},
  "refs": {"@claim:b": [[1, null]]},
  "lint": ["H_UNTYPED_ARROW", "W_MALFORMED_CITATION", "W_UNSPACED_ARROW"]
}
```

A spaced first arrow before an unspaced later arrow: the same two warnings (S6 [citation-grammar], *citation bracket*; *Advisory*).

```markdown
x [-> @claim:a [->@claim:b]
```

```json expected
{
  "nodes": {},
  "refs": {"@claim:b": [[1, null]]},
  "lint": ["H_UNTYPED_ARROW", "W_MALFORMED_CITATION", "W_UNSPACED_ARROW"]
}
```

A citation whose path holds an inline code span is prose in each of three forms, spaced, unspaced and unclosed: no edge, no ref and no warning (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f`x`.md#@claim:a (supports)].

**Claim (C):** c [->f`x`.md#@claim:a (supports)].

**Claim (D):** d [-> f`x`.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Beside a valid target, the item with a code span in its path is dropped and linted as `W_MALFORMED_CITATION`; the valid target keeps its relation (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f`x`.md#@claim:a, @claim:a (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

A path with an image in it is prose alone: no edge, no ref, no warning, spaced, unspaced or unclosed (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f![i](p.png).md#@claim:a (supports)].

**Claim (C):** c [->f![i](p.png).md#@claim:a (supports)].

**Claim (D):** d [-> f![i](p.png).md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Beside a valid target, a path with an image is dropped and linted as `W_MALFORMED_CITATION`, quoted from its source (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f![i](p.png).md#@claim:a, @claim:a (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

A path with an inline HTML tag in it is prose alone: no edge, no ref, no warning, in any of the three forms (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f<span>.md#@claim:a (supports)].

**Claim (C):** c [->f<span>.md#@claim:a (supports)].

**Claim (D):** d [-> f<span>.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Beside a valid target, a path with an inline HTML tag is dropped and linted as `W_MALFORMED_CITATION` (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f<span>.md#@claim:a, @claim:a (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

A path with an autolink in it is prose alone: no edge, no ref, no warning, in any of the three forms (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f<http://x.y>.md#@claim:a (supports)].

**Claim (C):** c [->f<http://x.y>.md#@claim:a (supports)].

**Claim (D):** d [-> f<http://x.y>.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Beside a valid target, a path with an autolink is dropped and linted as `W_MALFORMED_CITATION` (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f<http://x.y>.md#@claim:a, @claim:a (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

A path with a backslash-escaped bracket is prose alone: no edge, no ref, no warning, in any of the three forms (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f\[a.md#@claim:a (supports)].

**Claim (C):** c [->f\[a.md#@claim:a (supports)].

**Claim (D):** d [-> f\[a.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Beside a valid target, a path with an escaped bracket is dropped and linted as `W_MALFORMED_CITATION` (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f\[a.md#@claim:a, @claim:a (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

A path with an entity-encoded bracket is prose alone: no edge, no ref, no warning, in any of the three forms (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f&#93;a.md#@claim:a (supports)].

**Claim (C):** c [->f&#93;a.md#@claim:a (supports)].

**Claim (D):** d [-> f&#93;a.md#@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Beside a valid target, a path with an entity-encoded bracket is dropped and linted as `W_MALFORMED_CITATION` (S6 [citation-grammar], *inert part of a path*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f&#93;a.md#@claim:a, @claim:a (refutes)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "refutes"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "lint": ["W_MALFORMED_CITATION"]
}
```

Each malformed item of a citation gives one `W_MALFORMED_CITATION`: an image, an image with a title, a reference image, an emphasised image, a code span and inline HTML are each a list item that is not a target (S6 [citation-grammar], *list items*). The untyped target keeps its ref at the root.

```markdown
x [-> @claim:a, ![i](y)].

x [-> @claim:a, ![i](y "t")].

x [-> @claim:a, ![i][r]].

[r]: y

x [-> @claim:a, ![*i*](y)].

x [-> @claim:a, `c`].

x [-> @claim:a, <b>x</b>].
```

```json expected
{
  "nodes": {},
  "refs": {
    "@claim:a": [[1, null], [3, null], [5, null], [9, null], [11, null], [13, null]]
  },
  "lint": [
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION",
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION"
  ]
}
```

An unclosed arrow with a bracket after it, and inert brackets with no valid target, are prose: no edge, no ref and no warning. A closed typed citation left at the root is an orphan edge (S6 [citation-grammar], *citation bracket*; EC1 [root-level-citation]).

````markdown
x [-> @REQ#3

x [-> @claim:a)

x [-> @claim:a!

x [-> junk @claim:a

x [-> , @claim:a

see [-> junk [-> @claim:a (supports)]

x `[-> @claim:a`

```
[-> @claim:a
```

x \[-> @claim:a
````

```json expected
{
  "nodes": {},
  "edges": [[null, "@claim:a", "supports"]],
  "refs": {"@claim:a": [[11, null]]},
  "check": ["E_ORPHAN_EDGE"]
}
```

A hard break after the comma of a citation is a line feed inside the citation, so the wrapped citation keeps both targets and gives both edges (S6 [citation-grammar]; F5 [typed-citation]).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Claim (S):** s. [-> @claim:a,\
@claim:b (supports)]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:s": {"type": "Claim", "topic": "S", "line": 5}
  },
  "edges": [["@claim:s", "@claim:a", "supports"], ["@claim:s", "@claim:b", "supports"]],
  "refs": {
    "@claim:a": [[5, "@claim:s"]],
    "@claim:b": [[5, "@claim:s"]]
  }
}
```

Negative: the opener is exactly `[ref:`, lowercase, with the colon right after the keyword. `[Ref:`, `[REF:`, `[ ref:`, `[ref :`, `[ref` with no colon and `[refs:` open no citation, so each bracket is prose: no ref and no warning (S6 [citation-grammar], *Reference citation*).

```markdown
**Claim (A):** a.

**Claim (B):** b [Ref: @claim:a] [REF: @claim:a] [ ref: @claim:a] [ref : @claim:a] [ref @claim:a] [refs: @claim:a].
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

Whitespace after the colon of `[ref:` is optional: none, several spaces and a line break give the same citation, each a ref site on the line of its `[ref:`, and none draws a warning or a hint (S6 [citation-grammar], *Reference citation* and *Advisory*: a reference citation never draws `W_UNSPACED_ARROW`).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref:@claim:a] [ref:   @claim:a] [ref:
@claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "refs": {
    "@claim:a": [[3, "@claim:b"], [3, "@claim:b"], [3, "@claim:b"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A list item of a reference citation that is not a target is dropped and linted `W_MALFORMED_CITATION`, and empty list items are ignored; the valid targets keep their ref sites (S6 [citation-grammar], *Reference citation*).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref: @claim:a, junk] and [ref: , @claim:a, , @claim:a,].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "refs": {
    "@claim:a": [[3, "@claim:b"], [3, "@claim:b"], [3, "@claim:b"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

Negative: a relation in `[ref:` makes a malformed reference citation: no ref and no edge, and one `W_MALFORMED_CITATION` per bracket, with no warning apart for its dropped item and no `W_UNKNOWN_RELATION` for its relation (S6 [citation-grammar], *No relation, no clause in `[ref:`*).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref: @claim:a (supports)].

**Claim (C):** c [ref: @claim:a, junk (bogus)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION", "W_MALFORMED_CITATION"]
}
```

Negative: a `;` in `[ref:` makes a malformed reference citation, also when the clause it opens is empty or holds only a relation: no ref, no edge, one `W_MALFORMED_CITATION` per bracket (S6 [citation-grammar], *No relation, no clause in `[ref:`*).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref: @claim:a; @claim:b].

**Claim (C):** c [ref: @claim:a;] and [ref: @claim:a; (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION"]
}
```

Negative: a `[ref:` bracket with no valid target is prose with no warning, as an arrow bracket is: a junk item, an ID that is not a `TargetID`, nothing, a relation alone, and a relation that is not a `RelationName`, which leaves `@claim:a (Supports)` an item that is not a target (S6 [citation-grammar], *Reference citation*).

```markdown
**Claim (A):** a [ref: junk] [ref: @REQ#3] [ref: ] [ref: (supports)] [ref: @claim:a (Supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A later arrow inside an open `[ref:` bracket starts the bracket over: the typed citation stands alone, `@claim:a` gets no ref, and the `[ref:` is an unclosed citation with a valid target after it, linted `W_MALFORMED_CITATION` (S6 [citation-grammar], "A citation bracket runs from the last opener", and the unclosed-citation paragraph).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** x [ref: @claim:a and then [-> @claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [["@decision:d", "@claim:b", "supports"]],
  "refs": {"@claim:b": [[5, "@decision:d"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

A later `[ref:` inside an open arrow bracket starts the bracket over: the reference citation stands alone, and the arrow is an unclosed citation with a valid target after it, linted `W_MALFORMED_CITATION`; no bracket left is an arrow citation, so there is no hint (S6 [citation-grammar], "A citation bracket runs from the last opener", the unclosed-citation paragraph and *Hint*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** x [-> @claim:a and then [ref: @claim:b].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "refs": {"@claim:b": [[5, "@decision:d"]]},
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

An unclosed `[ref:` with a valid target after it is linted once as `W_MALFORMED_CITATION` and gives no ref; with no valid target after it, it is prose. In the last paragraph the arrow comes later, so it closes the bracket: its untyped citation gives a ref and a hint, and the `[ref:` before it is unclosed (S6 [citation-grammar], the unclosed-citation paragraph and *Hint*; S8 [scope-stack]: the lead outlives the untyped paragraphs).

```markdown
**Claim (D):** d [ref: @claim:a

x [ref:@claim:a and then

x [ref: junk

x [ref: @claim:a [-> @claim:b]
```

```json expected
{
  "nodes": {
    "@claim:d": {"type": "Claim", "topic": "D", "line": 1}
  },
  "refs": {"@claim:b": [[7, "@claim:d"]]},
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION"]
}
```

A reference citation used as link text is a citation, and so is one whose colon is backslash-escaped, since the keyword is read on the rendered text; an escaped `[` opens nothing, so the last bracket is prose (S6 [citation-grammar], *Inline prose stream*, *Counts* and *Literal*).

```markdown
**Claim (A):** a [ref: @claim:x](https://e.com) and [ref\: @claim:x] but not \[ref: @claim:x].

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "refs": {"@claim:x": [[1, "@claim:a"], [1, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

A compound block with an untyped clause beside a typed one parses as before, an edge for the typed clause and a ref for each target, and draws one hint, whose replacement splits it into `[-> @claim:a (supports)] [ref: @claim:b]` (S6 [citation-grammar], *Hint*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a (supports); @claim:b].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

Negative: no hint for an arrow citation whose every target is in a typed clause, after its dropped items, nor for a reference citation. The dropped `junk` is linted, and the reference adds a ref site beside the typed citations' (S6 [citation-grammar], *Hint*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a (supports); @claim:b (refutes)] [ref: @claim:a] [-> junk; @claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"],
    ["@decision:d", "@claim:b", "refutes"],
    ["@decision:d", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:a": [[5, "@decision:d"], [5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"], [5, "@decision:d"]]
  },
  "lint": ["W_MALFORMED_CITATION"]
}
```

One hint per untyped arrow citation, whatever its number of targets or its arrow: two at root level on one line, and one in link text (S6 [citation-grammar], *Hint*; EC1 [root-level-citation]; *Inline prose stream*, *Counts*).

```markdown
See [-> @claim:a] and [→ @claim:a, @claim:b].

**Claim (A):** a [see [-> @claim:b]](u).

**Claim (B):** b.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 5}
  },
  "refs": {
    "@claim:a": [[1, null], [1, null]],
    "@claim:b": [[1, null], [3, "@claim:a"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW", "H_UNTYPED_ARROW", "H_UNTYPED_ARROW"]
}
```

Negative: an arrow citation with a target in a clause with no relation draws no hint when it also has a dropped list item or a relation-only clause: each of those draws `W_MALFORMED_CITATION`, and the hint comes once it is fixed. The refs and the edge are as they would be without the dropped parts (S6 [citation-grammar], *Hint*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a, junk] and [-> @claim:a; (refutes)].

**Claim (C):** c [-> @claim:a (supports); @claim:b, junk].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "edges": [["@claim:c", "@claim:a", "supports"]],
  "refs": {
    "@claim:a": [[3, "@claim:b"], [3, "@claim:b"], [5, "@claim:c"]],
    "@claim:b": [[5, "@claim:c"]]
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION"]
}
```

Negative: a typed citation whose only clause with no relation is empty, or holds only empty list items, draws no hint: the hint needs a target in a clause with no relation (S6 [citation-grammar], *Hint*: "not for `[-> @a (supports);]`").

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a (supports);] and [-> @claim:a (refutes); ,].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [
    ["@claim:b", "@claim:a", "supports"],
    ["@claim:b", "@claim:a", "refutes"]
  ],
  "refs": {"@claim:a": [[3, "@claim:b"], [3, "@claim:b"]]}
}
```

Negative: a relation anywhere in a `[ref:` bracket with a valid target makes it a malformed reference citation, also at the end of a list item that is not the last, as a list item of its own, or before other text in an item; so does a `;` before the first item. Each gives no ref and no edge and one `W_MALFORMED_CITATION`; no valid target is kept with the rest dropped (S6 [citation-grammar], *No relation, no clause in `[ref:`*, items 2 and 5).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref: @claim:a (supports), @claim:b] and [ref: @claim:a, @claim:b (supports)].

**Claim (C):** c [ref: @claim:a, (supports)] and [ref: ; @claim:a] and [ref: @claim:a, x (supports) y].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": [
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION", "W_MALFORMED_CITATION",
    "W_MALFORMED_CITATION", "W_MALFORMED_CITATION"
  ]
}
```

A parenthesised name that is no `RelationName` is no relation: `junk (Supports)` is a list item that is not a target, dropped and linted, and the reference citation keeps its valid target (S6 [citation-grammar], *No relation, no clause in `[ref:`*, item 6).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref: @claim:a, junk (Supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

Negative: a `[ref:` that no `]` closes, followed by text that holds an inert part or by a comma, is no unclosed citation with a valid target: prose, no ref and no warning (S6 [citation-grammar], the inert-part paragraph and the unclosed-citation paragraph: a comma is not `CitationWs`).

```markdown
**Claim (A):** a [ref: f`x`.md#@claim:a

x [ref: , @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Openers interleave: in `[ref: [ref: @claim:a]` the inner bracket is the reference citation and the outer `[ref:`, with no text before the next opener, is prose with no warning; in `[-> @claim:a [ref: @claim:b (supports)]` the bracket is the malformed reference citation, and the arrow is an unclosed citation with a valid target after it. Two `W_MALFORMED_CITATION`, no edge, no hint (S6 [citation-grammar], "A citation bracket runs from the last opener", the unclosed-citation paragraph, *No relation, no clause in `[ref:`* and *Hint*).

```markdown
**Claim (A):** a.

**Claim (B):** b [ref: [ref: @claim:a] and [-> @claim:a [ref: @claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION", "W_MALFORMED_CITATION"]
}
```

A path that holds `[ref:` cannot be cited: the `[ref:` starts the bracket over, so the bracket is a malformed reference citation, and the arrow before it is an unclosed citation with no valid target after it (`a`), with no warning. No edge and no ref (S7 [edge-block-grammar], normative path constraint; S6 [citation-grammar]).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> a[ref:b.md#@claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MALFORMED_CITATION"]
}
```

Negative: an opener lies in one run of text. An emphasis or `Strong` marker between its characters splits it, so `[*ref*: @claim:a]` and `[**ref:** @claim:a]` are prose, as `[*->* @claim:a]` is: no ref and no warning (S6 [citation-grammar], *Inline prose stream*, *Opener*).

```markdown
**Claim (A):** a.

**Claim (B):** b [*ref*: @claim:a] [**ref:** @claim:a].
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

Without a definition, the alt text of a shortcut image is prose, so a reference citation in it counts (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. ![ref: @claim:x]

**Claim (X):** x.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "refs": {"@claim:x": [[1, "@claim:a"]]},
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

With a matching definition, the shortcut image's alt text is inert: a reference citation in it gives no ref (S6 [citation-grammar], *Invariant*).

```markdown
**Claim (A):** a. ![ref: @claim:x]

**Claim (X):** x.

[ref: @claim:x]: i.png
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

`CitationWs` admits a tab: a tab after the comma still separates two targets, so the citation gives both edges (S6 [citation-grammar], `CitationWs`).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Claim (C):** c [-> @claim:a,	@claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "edges": [
    ["@claim:c", "@claim:a", "supports"],
    ["@claim:c", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:a": [[5, "@claim:c"]],
    "@claim:b": [[5, "@claim:c"]]
  }
}
```

A `[` that is neither escaped nor entity-encoded is a path character, so `f[a.md` is a path: the citation gives its edge and its ref with no warning, and the missing file is `E_FILE_NOT_FOUND` (S6 [citation-grammar]; EC6 [file-qualified-citation], item 1).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> f[a.md#@claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]},
  "check": ["E_FILE_NOT_FOUND"]
}
```
