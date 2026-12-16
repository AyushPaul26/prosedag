# S11 [`config-contract`] - Configuration Contract

Conformance examples for S11 [`config-contract`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `config-contract-1`; this file holds the others, from `config-contract-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A config that omits `relations` has an open vocabulary, so an unlisted relation draws no `W_UNKNOWN_RELATION` (S11 [config-contract], the paragraph on `prosedag lint`; *Diagnostic Codes*, the `W_UNKNOWN_RELATION` row). The edge is still emitted.

```markdown
**Claim (A):** a.

**Evidence (B):** b [-> @claim:a (anything_goes)].
```

```json config
{"types": ["Claim", "Evidence"]}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "line": 3}
  },
  "edges": [
    ["@evidence:b", "@claim:a", "anything_goes"]
  ],
  "refs": {
    "@claim:a": [[3, "@evidence:b"]]
  }
}
```

A config that sets `relations` replaces the packaged list: `supports` is listed, `refutes` is not, and `threatened_by` is accepted because it is a relation of the `containment_defaults` in effect (the packaged list, since the config omits that key). Only `refutes` warns (S11 [config-contract]: "neither in `relations` nor a relation of the `containment_defaults` in effect").

```markdown
**Claim (A):** a.

**Evidence (B):** b
[-> @claim:a (supports)]
[-> @claim:a (refutes)]
[-> @claim:a (threatened_by)]
```

```json config
{"relations": ["supports"]}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "line": 3}
  },
  "edges": [
    ["@evidence:b", "@claim:a", "supports"],
    ["@evidence:b", "@claim:a", "refutes"],
    ["@evidence:b", "@claim:a", "threatened_by"]
  ],
  "refs": {
    "@claim:a": [[4, "@evidence:b"], [5, "@evidence:b"], [6, "@evidence:b"]]
  },
  "lint": ["W_UNKNOWN_RELATION"]
}
```

The relation vocabulary applies to F6 [cross-boundary-edge] edges as well as typed citations (S11 [config-contract]); with the packaged `relations`, `frobnicates` is unknown. The edge is kept.

```markdown
**Claim (X):** x.

**Decision (D):** d.

> [edge: frobnicates] -> @claim:x
```

```json expected
{
  "nodes": {
    "@claim:x": {"type": "Claim", "topic": "X", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [
    ["@decision:d", "@claim:x", "frobnicates"]
  ],
  "lint": ["W_UNKNOWN_RELATION"]
}
```

Under `qualifiers`, a listed type replaces only its own list; the other types keep the packaged lists (S11 [config-contract]: "each type the config lists replaces that type's list ... the packaged lists of the other types are kept"). `Formal` was valid for Sub-question in the packaged config and now warns; `Functional` for Requirement is still valid.

```markdown
**Sub-question [Alpha] (S1):** x?

**Sub-question [Formal] (S2):** y?

**Requirement [Functional] (R1):** z.
```

```json config
{"qualifiers": {"Sub-question": ["Alpha"]}}
```

```json expected
{
  "nodes": {
    "@sub-question:s1": {"type": "Sub-question", "topic": "S1", "qualifier": "Alpha", "line": 1},
    "@sub-question:s2": {"type": "Sub-question", "topic": "S2", "qualifier": "Formal", "line": 3},
    "@requirement:r1": {"type": "Requirement", "topic": "R1", "qualifier": "Functional", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_UNKNOWN_QUALIFIER"]
}
```

A typed citation whose relation is a containment relation of the config in use is not flagged, even when the config's `relations` list lacks it (S11 [config-contract]: `relations` is checked against the relations of `containment_defaults` too).

```markdown
**Claim (A):** a. [-> @claim:b (realized_by)]

**Claim (B):** b.
```

```json config
{
  "relations": ["supports", "depends_on"],
  "containment_defaults": [{"parent": "Goal", "child": "Claim", "relation": "realized_by"}]
}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [
    ["@claim:a", "@claim:b", "realized_by"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]]
  }
}
```

With `relations` set to a list of two, each typed clause and each F6 line whose relation is in neither that list nor a containment default is `W_UNKNOWN_RELATION`, at its own line (S11 [config-contract]; S7 [edge-block-grammar]). The unknown relation keeps its edge, since lint is advisory. The config sets no `containment_defaults`, so the packaged defaults apply.

```markdown
**Claim (A):** a. [-> @claim:b (supports)] [-> @claim:c (refines); @claim:d (bogus)]

**Claim (B):** b.

> [edge: undermines] -> @claim:c
> [edge: depends_on] -> @claim:c

**Claim (C):** c.

**Claim (D):** d.
```

```json config
{"relations": ["supports", "depends_on"]}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 8},
    "@claim:d": {"type": "Claim", "topic": "D", "line": 10}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:a", "@claim:c", "refines"],
    ["@claim:a", "@claim:d", "bogus"],
    ["@claim:b", "@claim:c", "depends_on"],
    ["@claim:b", "@claim:c", "undermines"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:c": [[1, "@claim:a"]],
    "@claim:d": [[1, "@claim:a"]]
  },
  "lint": ["W_UNKNOWN_RELATION", "W_UNKNOWN_RELATION", "W_UNKNOWN_RELATION"]
}
```

`relation_classes` is not part of the relation vocabulary: with `relations` set, a relation that only `relation_classes` names is still `W_UNKNOWN_RELATION`, once per citation, and its class still applies, so the loop is not a finding (S11 [config-contract], the paragraph on `relation_classes`; S17 [causal-acyclicity], item 3).

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r [-> @decision:draft (next_state)].
```

```json config
{"relations": ["supports"], "relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@decision:draft": {"type": "Decision", "topic": "Draft", "line": 1},
    "@decision:review": {"type": "Decision", "topic": "Review", "line": 3}
  },
  "edges": [
    ["@decision:draft", "@decision:review", "next_state"],
    ["@decision:review", "@decision:draft", "next_state"]
  ],
  "refs": {
    "@decision:review": [[1, "@decision:draft"]],
    "@decision:draft": [[3, "@decision:review"]]
  },
  "lint": ["W_UNKNOWN_RELATION", "W_UNKNOWN_RELATION"]
}
```

A relation may be classed `causal` explicitly; it is then as if `relation_classes` did not name it, and its loop is `E_CYCLE` (S11 [config-contract]; S17 [causal-acyclicity], item 2).

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r [-> @decision:draft (next_state)].
```

```json config
{"relation_classes": {"next_state": "causal"}}
```

```json expected
{
  "nodes": {
    "@decision:draft": {"type": "Decision", "topic": "Draft", "line": 1},
    "@decision:review": {"type": "Decision", "topic": "Review", "line": 3}
  },
  "edges": [
    ["@decision:draft", "@decision:review", "next_state"],
    ["@decision:review", "@decision:draft", "next_state"]
  ],
  "refs": {
    "@decision:review": [[1, "@decision:draft"]],
    "@decision:draft": [[3, "@decision:review"]]
  },
  "check": ["E_CYCLE"]
}
```

A `metadata` entry for a type that is not configured is never used, and is no error; the Claim has no schema, so its key passes (S11 [config-contract]: "an entry for a type that is not configured ... is never used"; S19 [metadata-policy] item 1).

```markdown
**Claim (A):** a.

> [meta: owner] core
```

```json config
{"metadata": {"Widget": {"size": {"kind": "integer"}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"owner": "core"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
