# S14 [`immutable-syntax`] - Immutable Syntax Invariants (Non-Configurable)

Conformance examples for S14 [`immutable-syntax`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `immutable-syntax-1`; this file holds the others, from `immutable-syntax-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A fenced code block is excluded from graph extraction: the declaration and the citation inside it give no node, edge or ref (S14 [immutable-syntax], bullet 3; FR6 [code-fence-isolation], rule 1). The input fence is four backticks because the input holds a three-backtick fence.

````markdown
**Claim (A):** a.

```
**Claim (Hidden):** h [-> @claim:a (supports)]
```
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

YAML frontmatter is excluded from graph extraction and is not parsed; its lines still count for `line` (S14 [immutable-syntax]; S15 [data-model]).

```markdown
---
title: Notes
**Claim (Hidden):** hidden.
---

**Claim (Real):** real.
```

```json expected
{
  "nodes": {
    "@claim:real": {"type": "Claim", "topic": "Real", "line": 6}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Soft citations stay soft: an untyped citation records a ref and creates no edge, so both nodes stay isolated (S14 [immutable-syntax], bullet 4; F4 [untyped-citation], "Creates **no** graph edge").

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "refs": {
    "@claim:a": [[3, "@claim:b"]]
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

Frontmatter closes at the next line that holds `---` alone, at any indentation (S14 [immutable-syntax]).

```markdown
---
title: x
   ---
**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {
      "type": "Claim",
      "topic": "A",
      "line": 4
    }
  },
  "check": [
    "E_ORPHAN_NODE"
  ]
}
```

`...` does not close frontmatter; with no closing line there is none, and the document is read from line 1 as Markdown, so the header on line 2 declares a node (S14 [immutable-syntax]).

```markdown
---
**Claim (Inside):** i.
...

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:inside": {
      "type": "Claim",
      "topic": "Inside",
      "line": 2
    },
    "@claim:a": {
      "type": "Claim",
      "topic": "A",
      "line": 5
    }
  },
  "check": [
    "E_ORPHAN_NODE",
    "E_ORPHAN_NODE"
  ]
}
```
