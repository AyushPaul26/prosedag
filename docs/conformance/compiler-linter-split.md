# S5 [`compiler-linter-split`] - Compiler vs. Linter Decoupling

Conformance examples for S5 [`compiler-linter-split`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `compiler-linter-split-1`; this file holds the others, from `compiler-linter-split-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

An unknown type far from every configured type produces neither a node nor a warning (S5 [compiler-linter-split]).

```markdown
**Banana (auth):** Not a type at all.
```

```json expected
{
  "nodes": {}
}
```

A `Strong` span of shape `Type (Topic)` with a configured type but no terminal colon is prose, with `W_MISSING_COLON` (S5 [compiler-linter-split]).

```markdown
**Claim (thesis)** is bold but has no colon.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MISSING_COLON"]
}
```

A header in emphasis (single underscores here) with a configured type and a colon declares no node and lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
_Decision (auth):_ Emphasis, not strong.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A blank topic with a configured type and terminal colon declares no node and lints `W_MALFORMED_HEADER` (S4 [header-grammar], the balanced scan; S5 [compiler-linter-split]).

```markdown
**Decision ( ):** Blank topic.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MALFORMED_HEADER"]
}
```

A list item that holds a typo of a configured type, with a qualifier, lints `W_SUSPECTED_TYPO` and declares no node (S5 [compiler-linter-split]).

```markdown
- **Sub-questoin [Empirical] (Threshold):** Does it scale?
```

```json expected
{
  "nodes": {},
  "lint": ["W_SUSPECTED_TYPO"]
}
```

A broken alias tag does not hide the other header warnings. An unlisted qualifier on a configured type also lints `W_UNKNOWN_QUALIFIER`, beside `W_MALFORMED_HEADER`, and the node is not declared (S5 [compiler-linter-split]; S12 [qualifier-policy]).

```markdown
**Requirement [Zzz] (E) [@a#]:** e.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MALFORMED_HEADER", "W_UNKNOWN_QUALIFIER"]
}
```

A broken alias tag that is a bare tag, not an `@` tag, keeps the other warnings: the header is malformed and its unlisted qualifier is reported, and no node is declared (S5 [compiler-linter-split]; S12 [qualifier-policy]).

```markdown
**Requirement [Zzz] (E) [REQ]:** e.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MALFORMED_HEADER", "W_UNKNOWN_QUALIFIER"]
}
```

A typo of a configured type with a broken alias tag and a colon lints `W_SUSPECTED_TYPO` alone (S5 [compiler-linter-split]).

```markdown
**Claimm (A) [@REQ#3]:** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_SUSPECTED_TYPO"]
}
```

A configured type with a broken alias tag and no colon lints `W_MISSING_COLON` (S5 [compiler-linter-split]).

```markdown
**Claim (A) [@REQ#3]** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MISSING_COLON"]
}
```

A typo of a configured type with a broken alias tag and no colon lints `W_MISSING_COLON` (S5 [compiler-linter-split]; S4 [header-grammar]).

```markdown
**Claimm (A) [@REQ#3]** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MISSING_COLON"]
}
```

A typo of a configured type with brackets after the topic that are no alias run lints `W_SUSPECTED_TYPO` (S5 [compiler-linter-split]).

```markdown
**Claimm (A) [@a[b]]:** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_SUSPECTED_TYPO"]
}
```

A configured type with brackets after the topic that are no alias run, and no colon, lints `W_MISSING_COLON` (S5 [compiler-linter-split]).

```markdown
**Claim (A) [@a[b]]** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_MISSING_COLON"]
}
```

An unconfigured type with a broken alias tag is prose, and lints nothing (S5 [compiler-linter-split]).

```markdown
**Note (D) [@REQ#9]:** x.
```

```json expected
{
  "nodes": {}
}
```

A header in emphasis that holds emphasis ends at its own closer, so one `W_EMPHASIS_HEADER` covers it, whichever delimiter is outer, and it declares no node (S5 [compiler-linter-split]).

```markdown
_*Decision (nest):*_ x.

_*Decision (a)*_: x.

*_Decision (a)_*: x.

*Decision (a *b* c):* x.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER"]
}
```

Emphasis headers whose topic holds escapes, entities or a code span lint one `W_EMPHASIS_HEADER` each and declare no node: the escapes are part of the header as written (S5 [compiler-linter-split]).

```markdown
*Decision (a\*b\*c):* x.

***Decision (a\*b\*c):*** x.

_Decision (a\*b\*c):_ x.

*Decision (a\`b\`c):* x.

*Decision (a\<b\>c):* x.

*Decision (a &amp;amp; b):* x.

*Decision (a \*\*b\*\* c):* x.

*Decision (a \_\_b\_\_ c):* x.

_Decision (a\_b\_c):_ x.

*Decision (\*auth\*):* x.

*Decision (a\\b):* x.

*Decision (a \[x\] b):* x.

*Decision (a\_b):* x.

*Decision (R&D):* x.
```

```json expected
{
  "nodes": {},
  "lint": [
    "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER",
    "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER",
    "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER",
    "W_EMPHASIS_HEADER", "W_EMPHASIS_HEADER"
  ]
}
```

An entity-encoded line break in a header keeps the header's own shape: each of these declares no node and lints the code of its shape, as the source text (S5 [compiler-linter-split]; S4 [header-grammar]).

```markdown
# D

*Decision (a&#10;b):* x.

**Decisoin (a&#10;b):** x.

**Claim (a&#10;b)** x.

*Decision (a&#13;b):* x.

**Decisoin (a&#13;b):** x.

**Claim (a&#13;b)** x.

*Decision (a&#12;b):* x.

**Decisoin (a&#12;b):** x.

**Claim (a&#12;b)** x.

*Decision (a&#x2028;b):* x.

**Decisoin (a&#x2028;b):** x.

**Claim (a&#x2028;b)** x.
```

```json expected
{
  "nodes": {},
  "lint": [
    "W_EMPHASIS_HEADER", "W_SUSPECTED_TYPO", "W_MISSING_COLON",
    "W_EMPHASIS_HEADER", "W_SUSPECTED_TYPO", "W_MISSING_COLON",
    "W_EMPHASIS_HEADER", "W_SUSPECTED_TYPO", "W_MISSING_COLON",
    "W_EMPHASIS_HEADER", "W_SUSPECTED_TYPO", "W_MISSING_COLON"
  ]
}
```

An emphasis header with brackets after the topic that are no alias run lints `W_EMPHASIS_HEADER` and declares no node (S5 [compiler-linter-split]).

```markdown
*Claim (A) [@a[b]]:* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

Brackets with no space before them, in underscore emphasis, get the same warning (S5 [compiler-linter-split]).

```markdown
_Claim (A)[@x]:_ a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

Text after an alias tag, in emphasis, gets `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*Claim (A) [@a] x:* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An unconfigured type in emphasis lints nothing, even with broken brackets after its topic (S5 [compiler-linter-split]).

```markdown
*Foo (A) [@a[b]]:* a.
```

```json expected
{
  "nodes": {}
}
```

A header that is prose skips only its own line. The other headers of the document still lint their own codes, and the declared node carries its unlisted qualifier (S5 [compiler-linter-split]; S12 [qualifier-policy]).

```markdown
# Doc

**Note (aside):** just prose, not a node.

**Claim (thesis)**
Missing colon.

**Claimm (typo):** typo here.

**Claim (second)**
Missing colon.

**Sub-question [Typo] (later):** Unknown qualifier after a typo line.
```

```json expected
{
  "nodes": {
    "@sub-question:later": {"type": "Sub-question", "topic": "later", "qualifier": "Typo", "line": 13}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MISSING_COLON", "W_SUSPECTED_TYPO", "W_MISSING_COLON", "W_UNKNOWN_QUALIFIER"]
}
```

A one-letter configured type in emphasis lints `W_EMPHASIS_HEADER` on its own line, and the Strong header beside it declares its node (S5 [compiler-linter-split]; S4 [header-grammar], TypeName).

```markdown
**A (x):** a.

*A (z):* z.
```

```json config
{"types": ["A"]}
```

```json expected
{
  "nodes": {
    "@a:x": {"type": "A", "topic": "x", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A typo of a configured type whose Strong span holds a nested Strong span lints `W_SUSPECTED_TYPO` and declares no node (S5 [compiler-linter-split]).

```markdown
**Claimm (a __b__ c):** x.
```

```json expected
{
  "nodes": {},
  "lint": ["W_SUSPECTED_TYPO"]
}
```

A declaration header in single asterisks declares no node and lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*Decision (auth6):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in emphasis around a Strong span, with three asterisks, lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
***Decision (auth6):*** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in underscores around a Strong span lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
_**Decision (auth6):**_ a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in triple underscores lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
___Decision (auth6):___ a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in single asterisks around a Strong span with underscores lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*__Decision (auth6):__* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in emphasis with the colon outside the emphasis lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*Decision (auth6)*: a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in underscore emphasis with the colon outside the emphasis lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
_Decision (auth6)_: a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in three asterisks with the colon outside lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
***Decision (auth6)***: a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A header in underscores around a Strong span with the colon outside lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
_**Decision (auth6)**_: a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A colon between the closing delimiters of nested emphasis still makes an emphasis header (S5 [compiler-linter-split]).

```markdown
***Decision (auth6)**:* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A soft break inside an emphasis header is one space, and the header lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]; S4 [header-grammar], softbreak normalization).

```markdown
*Decision
(auth6):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A code span in the topic of an emphasis header lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*Decision (`a`):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

A balanced nested topic in an emphasis header lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]; S4 [header-grammar], the balanced scan).

```markdown
*Decision (a (b)):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header that opens a list item lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
- *Claim (thesis):* In a list item.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a valid alias tag lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*Claim (A) [@ok]:* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header that opens the second list item lints `W_EMPHASIS_HEADER` on its own line (S5 [compiler-linter-split]).

```markdown
- One.
- *Claim (second):* b.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with an unbalanced topic lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]; S4 [header-grammar], the balanced scan).

```markdown
*Decision (a(b):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a blank topic lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]; S4 [header-grammar], the balanced scan).

```markdown
*Decision ( ):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a topic of several parenthesised groups lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]; S4 [header-grammar], the balanced scan).

```markdown
*Decision (a) (b):* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a malformed alias tag lints `W_EMPHASIS_HEADER`, and not `W_MALFORMED_HEADER` (S5 [compiler-linter-split]).

```markdown
*Claim (A) [@REQ#3]:* a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a malformed alias tag, in underscores, lints `W_EMPHASIS_HEADER`, and not `W_MALFORMED_HEADER` (S5 [compiler-linter-split]).

```markdown
_Claim (A) [@REQ#3]:_ a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a malformed alias tag, in three asterisks around a Strong span, lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
***Claim (A) [@REQ#3]:*** a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis header with a malformed alias tag and the colon outside the emphasis lints `W_EMPHASIS_HEADER` (S5 [compiler-linter-split]).

```markdown
*Claim (A) [@REQ#3]*: a.
```

```json expected
{
  "nodes": {},
  "lint": ["W_EMPHASIS_HEADER"]
}
```

An emphasis span with a typo'd type lints nothing: the typo warning is for Strong headers (S5 [compiler-linter-split]).

```markdown
*Decisoin (auth6):* a.
```

```json expected
{
  "nodes": {}
}
```

An emphasis span with an unconfigured type lints nothing (S5 [compiler-linter-split]).

```markdown
*Note (aside):* unconfigured type is prose.
```

```json expected
{
  "nodes": {}
}
```

An emphasis span with an unconfigured type and a broken alias tag lints nothing (S5 [compiler-linter-split]).

```markdown
*Note (D) [@REQ#9]:* d.
```

```json expected
{
  "nodes": {}
}
```

An emphasis span with a bad alias and no colon is prose, and lints nothing (S5 [compiler-linter-split]).

```markdown
*Claim (A) [@REQ#3]* a.
```

```json expected
{
  "nodes": {}
}
```

An emphasis span with no colon is prose, and lints nothing (S5 [compiler-linter-split]).

```markdown
*Decision (auth6)* prose.
```

```json expected
{
  "nodes": {}
}
```

An emphasis span that is not the first child of its block is not a header, and lints nothing (S5 [compiler-linter-split]; F1 [node-declaration]).

```markdown
Prose with *Decision (auth):* mid-paragraph.
```

```json expected
{
  "nodes": {}
}
```

Emphasis with no type and no parenthesised group lints nothing (S5 [compiler-linter-split]).

```markdown
*just emphasis:* text.
```

```json expected
{
  "nodes": {}
}
```

The qualified form with the qualifier first, in parentheses, is prose and lints nothing (S5 [compiler-linter-split]; F2 [qualified-declaration]).

```markdown
*(Decision — Core) Auth:* f.
```

```json expected
{
  "nodes": {}
}
```

The same qualified form in underscores is prose and lints nothing (S5 [compiler-linter-split]; F2 [qualified-declaration]).

```markdown
_(Decision — Core) Auth:_ f.
```

```json expected
{
  "nodes": {}
}
```

The same qualified form in a list item is prose and lints nothing (S5 [compiler-linter-split]; F2 [qualified-declaration]).

```markdown
- *(Sub-question — Empirical) Hit rate:* y.
```

```json expected
{
  "nodes": {}
}
```
