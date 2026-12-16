# EC5 [`alias-citation`] - Citation to an Alias Code

Conformance examples for EC5 [`alias-citation`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `alias-citation-1`; this file holds the others, from `alias-citation-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Tests that a cross-boundary edge to an alias binds the same way (EC5 [alias-citation]: "applies equally to ... cross-boundary edges").

```markdown
**Sub-question [Empirical] (Failover) [@OQ-EC.4]:** q.

**Decision (D):** d.

> [edge: resolves] -> @OQ-EC.4
```

```json expected
{
  "nodes": {
    "@sub-question:failover": {"type": "Sub-question", "topic": "Failover", "qualifier": "Empirical", "aliases": ["@OQ-EC.4"], "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@sub-question:failover", "resolves"]]
}
```

Tests that an alias citation and a canonical citation of the same target give one edge and two ref sites (S15 [data-model], "Edges are a set").

```markdown
**Claim (A) [@A-1]:** a.

**Decision (D):** d [-> @A-1 (supports)].
and again [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "aliases": ["@A-1"], "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@decision:d"], [4, "@decision:d"]]}
}
```

Tests that alias lookup is workspace-wide (EC5 [alias-citation], second paragraph).

```markdown file=a.md
**Sub-question [Formal] (Log Model) [@OQ-1]:** q.
```

```markdown file=b.md
**Decision (D):** d [-> @OQ-1 (resolves)].
```

```json expected
{
  "nodes": {
    "@sub-question:log-model": {"type": "Sub-question", "topic": "Log Model", "qualifier": "Formal", "aliases": ["@OQ-1"], "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [["@decision:d", "@sub-question:log-model", "resolves"]],
  "refs": {"@sub-question:log-model": [[1, "@decision:d"]]}
}
```

The alias resolves workspace-wide first, then the file qualifier is checked (EC5 [alias-citation], second paragraph; EC6 [file-qualified-citation], item 3). An F6 edge and a typed citation reach `@BETA` from another file (the file the edge names declares it: no finding). An F6 edge names `c.md#@ALPHA`: `c.md` is a file of the workspace that does not declare the node `@ALPHA` resolves to, so the edge binds to the canonical ID and `check` reports one `E_PROVENANCE_MISMATCH`. The two `depends_on` edges close one cycle; F6 edges record no ref.

```markdown file=a.md
**Claim (Alpha thesis) [@ALPHA]:** Alpha depends on beta.

> [edge: depends_on] -> b.md#@BETA

**Claim (Gamma) [@GAMMA]:** Gamma cites beta. [-> @BETA (supports)]
```

```markdown file=b.md
**Claim (Beta thesis) [@BETA]:** Beta depends on alpha.

> [edge: depends_on] -> c.md#@ALPHA
```

```markdown file=c.md
# Notes
```

```json expected
{
  "nodes": {
    "@claim:alpha-thesis": {"type": "Claim", "topic": "Alpha thesis", "aliases": ["@ALPHA"], "line": 1},
    "@claim:gamma": {"type": "Claim", "topic": "Gamma", "aliases": ["@GAMMA"], "line": 5},
    "@claim:beta-thesis": {"type": "Claim", "topic": "Beta thesis", "aliases": ["@BETA"], "line": 1}
  },
  "edges": [
    ["@claim:alpha-thesis", "@claim:beta-thesis", "depends_on"],
    ["@claim:gamma", "@claim:beta-thesis", "supports"],
    ["@claim:beta-thesis", "@claim:alpha-thesis", "depends_on"]
  ],
  "refs": {
    "@claim:beta-thesis": [[5, "@claim:gamma"]]
  },
  "check": ["E_PROVENANCE_MISMATCH", "E_CYCLE"]
}
```
