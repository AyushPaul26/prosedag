# FR4 [`invisible-breakage`] - Invisible breakage

Conformance examples for FR4 [`invisible-breakage`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `invisible-breakage-1`; this file holds the others, from `invisible-breakage-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Negative: an alias keeps the citation alive across a topic edit; no finding (FR4 [invisible-breakage]; S3 [alias-resolution]; S2 [id-invariance]).

```markdown
**Claim (Latency SLO) [@CLM-1]:** Peak p99 is low.

**Decision (Store):** Pick LMDB [-> @CLM-1 (supports)].
```

```json expected
{
  "nodes": {
    "@claim:latency-slo": {"type": "Claim", "topic": "Latency SLO", "aliases": ["@CLM-1"], "line": 1},
    "@decision:store": {"type": "Decision", "topic": "Store", "line": 3}
  },
  "edges": [
    ["@decision:store", "@claim:latency-slo", "supports"]
  ],
  "refs": {
    "@claim:latency-slo": [[3, "@decision:store"]]
  }
}
```

An unknown alias in a typed citation is also `E_TARGET_NOT_FOUND`, without any suggestion code (FR4 [invisible-breakage], the note on suggestions).

```markdown
**Decision (Store):** Pick LMDB [-> @NOPE-1 (supports)].
```

```json expected
{
  "nodes": {
    "@decision:store": {"type": "Decision", "topic": "Store", "line": 1}
  },
  "edges": [
    ["@decision:store", "@NOPE-1", "supports"]
  ],
  "refs": {
    "@NOPE-1": [[1, "@decision:store"]]
  },
  "check": ["E_TARGET_NOT_FOUND"]
}
```

Negative: an untyped citation of a missing node gives a ref and no graph edge; in a single file `check` reports no finding for it, and `E_UNRESOLVED_TARGET` is never emitted (FR4 [invisible-breakage]; F4 [untyped-citation]: "Creates **no** graph edge"; *Diagnostic reporting*, diagnostic reporting).

```markdown
**Decision (Store):** Pick LMDB, see [-> @telemetry].
```

```json expected
{
  "nodes": {
    "@decision:store": {"type": "Decision", "topic": "Store", "line": 1}
  },
  "refs": {
    "@telemetry": [[1, "@decision:store"]]
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```
