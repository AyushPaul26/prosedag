# FR1 [`false-positive-parse`] - False positive parse

Conformance examples for FR1 [`false-positive-parse`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `false-positive-parse-1`; this file holds the others, from `false-positive-parse-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Mitigation 4: a `TypeName` outside the vocabulary is prose; the compiler emits no node and no error (FR1 [false-positive-parse]; S5 [compiler-linter-split]).

```markdown
**Hypothesis (Cache):** Not a configured type.
```

```json expected
{
  "nodes": {}
}
```

Mitigation 3: without the terminal colon the bold text is not a declaration (FR1 [false-positive-parse]; S4 [header-grammar], delimiter check), and lint reports `W_MISSING_COLON`.

```markdown
**Claim (A)** with no colon at all.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MISSING_COLON"]
}
```

A declaration inside a backtick span is inert literal text (FR6 [code-fence-isolation], rule 2).

```markdown
Write `**Claim (A):** body` to declare a claim.
```

```json expected
{
  "nodes": {}
}
```

A declaration inside a fenced code block is invisible to the walker (FR6 [code-fence-isolation], rule 1).

````markdown
```
**Claim (A):** In a fence.
```
````

```json expected
{
  "nodes": {}
}
```
