# F2 [`qualified-declaration`] - Qualified Node Declaration

Conformance examples for F2 [`qualified-declaration`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `qualified-declaration-1`; this file holds the others, from `qualified-declaration-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A qualifier may hold several space-separated words (S4 [header-grammar], `Qualifier`). The config lists it, so there is no warning.

```markdown
**Sub-question [Empirical Study] (Cold Start):** How slow?
```

```json config
{
  "qualifiers": {
    "Sub-question": ["Empirical Study"]
  }
}
```

```json expected
{
  "nodes": {
    "@sub-question:cold-start": {"type": "Sub-question", "topic": "Cold Start", "qualifier": "Empirical Study", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An unlisted qualifier still gives a node, stored verbatim, plus an advisory `lint` warning; nothing halts (S12 [qualifier-policy], items 1 and 2).

```markdown
**Sub-question [Speculative] (Wild Guess):** Hmm.
```

```json expected
{
  "nodes": {
    "@sub-question:wild-guess": {"type": "Sub-question", "topic": "Wild Guess", "qualifier": "Speculative", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_UNKNOWN_QUALIFIER"]
}
```

A hyphenated qualifier packaged for `Requirement` (`Non-Functional`) is stored on the node, and the qualifier is not in the ID (F2 [qualified-declaration], S2 [id-invariance]).

```markdown
**Requirement [Non-Functional] (Uptime):** Four nines.
```

```json expected
{
  "nodes": {
    "@requirement:uptime": {"type": "Requirement", "topic": "Uptime", "qualifier": "Non-Functional", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: a pre-topic bracket that starts with `@` is not a `Qualifier` (S4 [header-grammar], rule 1; `Qualifier` excludes `@`), so no node and no warning.

```markdown
**Claim [@x] (A):** Not a qualifier.
```

```json expected
{
  "nodes": {}
}
```
