# S1 [`canonical-id`] - Canonical ID Construction

Conformance examples for S1 [`canonical-id`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `canonical-id-1`; this file holds the others, from `canonical-id-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Non-alphanumerics become `-`, runs of hyphens collapse, leading and trailing hyphens are stripped (S1 [canonical-id], algorithm steps 2 and 3).

```markdown
**Claim (!Hello, World!):** Punctuation at both ends.
```

```json expected
{
  "nodes": {
    "@claim:hello-world": {"type": "Claim", "topic": "!Hello, World!", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

The type is slugified too, so a hyphenated type keeps its hyphen, and NFKC folds full-width letters to ASCII (S1 [canonical-id], step 1 and the formula).

```markdown
**Sub-question (Ｆｕｌｌ Ｗｉｄｔｈ):** Question.
```

```json expected
{
  "nodes": {
    "@sub-question:full-width": {"type": "Sub-question", "topic": "Ｆｕｌｌ Ｗｉｄｔｈ", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A slug longer than 64 is sliced to 64 and cut at the last hyphen when that hyphen is at index 32 or later (S1 [canonical-id], step 6). The 64-char slice ends `...juliet-k`; the last hyphen is at index 62, so the slug ends at `juliet`.

```markdown
**Claim (alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima):** Long topic.
```

```json expected
{
  "nodes": {
    "@claim:alpha-bravo-charlie-delta-echo-foxtrot-golf-hotel-india-juliet": {"type": "Claim", "topic": "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

When the only hyphen in the 64-char slice is before index 32, the slug is cut strictly at 64 characters (S1 [canonical-id], step 6). The slug is `ab-` plus a 70-letter word, so the cut keeps `ab-` and 61 letters.

```markdown
**Claim (ab abcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghij):** Early hyphen only.
```

```json expected
{
  "nodes": {
    "@claim:ab-abcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghija": {"type": "Claim", "topic": "ab abcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghij", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A slug longer than 64 characters is sliced to 64. The only hyphen is at index 31, below 32, so no word-boundary cut applies and the slug is cut strictly at 64 characters (S1 [canonical-id], step 6).

```markdown
**Claim (aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb):** body.
```

```json expected
{
  "nodes": {
    "@claim:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb": {"type": "Claim", "topic": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

A topic with no character in `a-z0-9` takes `u-` and the first 8 hex digits of the SHA-256 of its NFKC text, so each of these four topics gets its own ID (S1 [canonical-id], step 4).

```markdown
**Claim (ストレージ構成):** body.

**Claim (キャッシュ設計):** body.

**Claim (+++):** body.

**Claim (>>>):** body.
```

```json expected
{
  "nodes": {
    "@claim:u-7f464c8f": {"type": "Claim", "topic": "ストレージ構成", "line": 1},
    "@claim:u-bca4b71e": {"type": "Claim", "topic": "キャッシュ設計", "line": 3},
    "@claim:u-29f5099b": {"type": "Claim", "topic": "+++", "line": 5},
    "@claim:u-e93521b2": {"type": "Claim", "topic": ">>>", "line": 7}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

The type is slugified by the S1 algorithm without the length cap: `My_Type` gives `my-type` (S1 [canonical-id], `slugify`; WR-2).

```markdown
**My_Type (X y):** x.
```

```json config
{
  "types": [
    "My_Type"
  ]
}
```

```json expected
{
  "nodes": {
    "@my-type:x-y": {
      "type": "My_Type",
      "topic": "X y",
      "line": 1
    }
  },
  "check": [
    "E_ORPHAN_NODE"
  ]
}
```
