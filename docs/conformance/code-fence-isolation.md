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
