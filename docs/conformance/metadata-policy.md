# S19 [`metadata-policy`] - Metadata Validation Policy

Conformance examples for S19 [`metadata-policy`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `metadata-policy-1`; this file holds the others, from `metadata-policy-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A node whose type has no entry, with no `"*"` entry, has no schema: any key and value is accepted (S19 [metadata-policy] item 1).

```markdown
**Claim (A):** a.

> [meta: anything] goes
```

```json config
{"metadata": {"Decision": {"status": {}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"anything": "goes"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

An entry that is an empty object allows no key (S19 [metadata-policy] item 1: "An entry that is an empty object allows no key").

```markdown
**Claim (A):** a.

> [meta: status] open
```

```json config
{"metadata": {"Claim": {}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"status": "open"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_UNKNOWN_METADATA_KEY"]
}
```

`kind` `integer` accepts a JSON integer only: `7` and `-12` pass; `007`, `+7` and `7.0` are `W_INVALID_METADATA_VALUE` (S19 [metadata-policy] item 3).

```markdown
**Claim (A):** a.

> [meta: a] 7
> [meta: b] -12
> [meta: c] 007
> [meta: d] +7
> [meta: e] 7.0
```

```json config
{"metadata": {"Claim": {"a": {"kind": "integer"}, "b": {"kind": "integer"}, "c": {"kind": "integer"}, "d": {"kind": "integer"}, "e": {"kind": "integer"}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"a": "7", "b": "-12", "c": "007", "d": "+7", "e": "7.0"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE", "W_INVALID_METADATA_VALUE", "W_INVALID_METADATA_VALUE"]
}
```

`kind` `number` accepts a JSON number: `0.5`, `-3` and `1e6` pass; `.5` and `1.` do not (S19 [metadata-policy] item 3).

```markdown
**Claim (A):** a.

> [meta: a] 0.5
> [meta: b] -3
> [meta: c] 1e6
> [meta: d] .5
> [meta: e] 1.
```

```json config
{"metadata": {"Claim": {"a": {"kind": "number"}, "b": {"kind": "number"}, "c": {"kind": "number"}, "d": {"kind": "number"}, "e": {"kind": "number"}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"a": "0.5", "b": "-3", "c": "1e6", "d": ".5", "e": "1."}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE", "W_INVALID_METADATA_VALUE"]
}
```

`kind` `boolean` accepts `true` and `false`, lowercase (S19 [metadata-policy] item 3).

```markdown
**Claim (A):** a.

> [meta: a] true
> [meta: b] false
> [meta: c] True
> [meta: d] yes
```

```json config
{"metadata": {"Claim": {"a": {"kind": "boolean"}, "b": {"kind": "boolean"}, "c": {"kind": "boolean"}, "d": {"kind": "boolean"}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"a": "true", "b": "false", "c": "True", "d": "yes"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE", "W_INVALID_METADATA_VALUE"]
}
```

`kind` `date` accepts `YYYY-MM-DD` naming a real day, year `0001` to `9999`: `2026-02-28` and the leap day `2024-02-29` pass; `2026-02-30`, `2026-2-28` and `0000-01-01` do not (S19 [metadata-policy] item 3).

```markdown
**Claim (A):** a.

> [meta: a] 2026-02-28
> [meta: b] 2024-02-29
> [meta: c] 2026-02-30
> [meta: d] 2026-2-28
> [meta: e] 0000-01-01
```

```json config
{"metadata": {"Claim": {"a": {"kind": "date"}, "b": {"kind": "date"}, "c": {"kind": "date"}, "d": {"kind": "date"}, "e": {"kind": "date"}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"a": "2026-02-28", "b": "2024-02-29", "c": "2026-02-30", "d": "2026-2-28", "e": "0000-01-01"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE", "W_INVALID_METADATA_VALUE", "W_INVALID_METADATA_VALUE"]
}
```

`{}` and `kind` `string` accept any value (S19 [metadata-policy] item 3).

```markdown
**Claim (A):** a.

> [meta: a] `anything`
> [meta: b] 007
```

```json config
{"metadata": {"Claim": {"a": {}, "b": {"kind": "string"}}}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "metadata": {"a": "`anything`", "b": "007"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

`values` compares exactly, case included (S11 [config-contract]; S19 [metadata-policy] item 3).

```markdown
**Decision (D):** d.

> [meta: status] Accepted
```

```json config
{"metadata": {"Decision": {"status": {"values": ["accepted"]}}}}
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "Accepted"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE"]
}
```

A key that the type's entry and the `"*"` entry both name takes its spec from the type's entry: `b` passes on the Decision and fails on the Claim (S19 [metadata-policy] item 1).

```markdown
**Decision (D):** d.

> [meta: status] b

**Claim (C):** c.

> [meta: status] b
```

```json config
{"metadata": {"*": {"status": {"values": ["a"]}}, "Decision": {"status": {"values": ["b"]}}}}
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "b"}, "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "metadata": {"status": "b"}, "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE"]
}
```

The checks read the first value of a key: a repeated line whose value the spec would reject is only `W_DUPLICATE_METADATA_KEY` (S19 [metadata-policy] item 4).

```markdown
**Decision (D):** d.

> [meta: status] accepted
> [meta: status] bogus
```

```json config
{"metadata": {"Decision": {"status": {"values": ["accepted"]}}}}
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "accepted"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_DUPLICATE_METADATA_KEY"]
}
```

An unknown key's value is not checked: the line is `W_UNKNOWN_METADATA_KEY` only (S19 [metadata-policy] items 2 and 3).

```markdown
**Decision (D):** d.

> [meta: priority] 007
```

```json config
{"metadata": {"Decision": {"status": {"kind": "integer"}}}}
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"priority": "007"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_UNKNOWN_METADATA_KEY"]
}
```
