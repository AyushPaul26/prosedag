# ProseDAG Specification — Embedded DAGs in CommonMark

**Status:** Normative. **Version:** 1.0. **Date:** 2026-10-19.

Normative language and AST specification for toolchain implementers. For the end-user authoring guide, see `syntax_reference.md`.

**Conformance.** The keywords MUST, MUST NOT, SHOULD and MAY are to be interpreted as described in RFC 2119. Rule units carry an ID of the form `ordinal [slug]` (for example `S9 [supersession]`); the slug is the identity and never changes, and the ordinal is a short hint. Examples, walkthroughs and graph outputs illustrate the rules and are not normative on their own, with one exception: an example whose input is followed by a `json expected` block is a conformance example. A conforming implementation produces the output of every `json expected` block. If a block and the rule text disagree, the rule text wins, and the disagreement is a defect in this specification. A conformance example with no `json config` block uses the packaged config, `prosedag/parsers/graph_config.json`. The conformance file `tests/conformance/spec_examples.json` holds every conformance example with its defaults filled in, and the packaged config under `packaged_config`, so that an implementation in any language can run them.

**Reading an expected block.** `nodes` maps each canonical ID to its `type`, `topic`, `qualifier`, `aliases`, `parent` (the `parent_id`), `metadata` (key → value, S18 [metadata-grammar]) and `line`; `edges` lists `[source, target, relation]`; `refs` maps each cited target to its sites `[line, source]`; `check` and `lint` list the code of each `prosedag check` finding and each `prosedag lint` warning, once per finding or warning, so a code reported twice is listed twice; `lint` also lists each hint (an `H_` code, S5 [compiler-linter-split]), so an arrow citation that has a target in a clause with no relation, and no dropped list item and no relation-only clause adds `H_UNTYPED_ARROW` to it (S6 [citation-grammar], *Hint*); `fatal` names a fatal error. A key left out is empty (`qualifier` and `parent`: `null`). A source with no node, an orphan edge or a root-level citation (EC1 [root-level-citation]), is `null`. Edges, codes and sites compare as sorted lists; `lint` is an optional part of conformance.

---

## 1. Syntax Table

All forms render in standard Markdown viewers (GitHub, VS Code, Obsidian) as standard typography, run-in headers, lists, or blockquotes. Citations (Forms F4 [untyped-citation], F5 [typed-citation]) and cross-boundary edges (F6 [cross-boundary-edge]) accept either ASCII `->` or Unicode `→`. Metadata lines (F7 [metadata-line]) and reference citations (F8 [ref-citation]) have no arrow: a keyword stands in its place. An arrow citation states an edge; a reference that adds no edge is written `[ref: @target]` (F8 [ref-citation]), the recommended form. The untyped arrow citation (F4 [untyped-citation]) is the older form of the same reference: it stays valid and means exactly what F8 means, and `prosedag lint` hints toward F8 (S6 [citation-grammar], *Hint*).

| Form | Semantic Operation | Markdown Surface Syntax Pattern | CommonMark AST Matching Criteria | Graph Parse Outcome |
| :--- | :--- | :--- | :--- | :--- |
| **F1 [`node-declaration`]** | **Node Declaration** (with optional Alias) | `**Type (Topic):** Body...`<br>`**Type (Topic) [@Alias]:** Body...`<br><br>*Examples:*<br>`**Claim (Latency SLA):** Peak p99...`<br>`**Decision (Store Engine) [@DEC-01]:** ...` | First child of `Paragraph`, `ListItem`, or `Heading` is `Strong`. Text satisfies Grammar S4 [header-grammar] with no qualifier. `Type` exists in configured vocabulary. | Emits **Node**:<br>• `id`: `@type:topic-slug`<br>• `aliases`: zero or more `[@Alias]` tags<br>• `body`: Sibling AST inlines/blocks |
| **F2 [`qualified-declaration`]** | **Qualified Node Declaration** (with optional Alias) | `**Type [Qualifier] (Topic):** Body...`<br>`**Type [Qualifier] (Topic) [@Alias]:** ...`<br><br>*Example:*<br>`**Sub-question [Empirical] (Hit Rate) [@OQ-01]:** ...` | First child of `Paragraph`, `ListItem`, or `Heading` is `Strong`. Text satisfies Grammar S4 [header-grammar] with qualifier. `Type` validates against config. | Emits **Node**:<br>• `id`: `@type:topic-slug`<br>• `qualifier`: `Qualifier`<br>• `aliases`: zero or more `[@Alias]` tags<br>• `body`: Sibling AST inlines/blocks |
| **F3 [`containment-edge`]** | **Containment Edge** (Structural Hierarchy) | Nested lists or section hierarchies:<br>`## **Goal (Ingest):** ...`<br>`**Decision (Engine):** ...`<br>`* **Risk (Memory):** ...` | Inferred via the AST Lexical Scope Stack (§4). Candidates buffered on entry; evaluated at document end, once every citation is known, via the Explicit Supersession Rule (S9 [supersession]). | Emits directed **Edge**:<br>• `source`: Active parent node ID<br>• `target`: Current node ID<br>• `relation`: Mapped default (S13 [containment-precedence])<br>*(Also populates `parent_id` attribute)* |
| **F4 [`untyped-citation`]** | **Untyped Citation** (Soft Reference; the older form of F8 [ref-citation]) | `[-> @target]` or `[→ @target]`<br>`[-> @target1, @target2]`<br><br>*Example:*<br>`See telemetry in [-> @telemetry-run].` | Inline prose stream (S6 [citation-grammar], *Inline prose stream*) matching Grammar S6 [citation-grammar] without relation clauses. A line break inside the citation, soft or hard, reads as whitespace between its parts, so a citation may wrap across lines. | Emits **Ref Entry** (Citation Index):<br>• Target checked by `check` in workspace mode only (§7)<br>• Creates **no** graph edge |
| **F5 [`typed-citation`]** | **Typed Citation** (Explicit Dependency) | `[-> @target (rel)]` or `[→ @target (rel)]`<br>`[-> @t1, @t2 (rel1); @t3 (rel2)]`<br><br>*Example:*<br>`Adopted LMDB [-> @req:zero-copy (satisfies)].` | Inline prose stream (S6 [citation-grammar], *Inline prose stream*) matching Grammar S6 [citation-grammar] with relation clauses. A line break inside the citation, soft or hard, reads as whitespace between its parts, so a citation may wrap across lines. | Emits directed **Edge(s)**:<br>• `source`: Immediate enclosing node ID<br>• `target`: Normalized canonical target ID<br>• `relation`: `rel` |
| **F6 [`cross-boundary-edge`]** | **Cross-Boundary Edge** (Anchor Block) | `> [edge: rel] -> target`<br><br>*Example:*<br>`> [edge: implements] -> specs/core.md#@req:zero-copy` | Any line of any paragraph whose nearest enclosing container is a `BlockQuote`, matching Grammar S7 [edge-block-grammar]; a lazy continuation line, with fewer `>` than its blockquote depth, is not F6. Mandatory arrow token, `->` or `→`. Source is active node in scope. | Emits directed **Edge**:<br>• `source`: Active source node in scope<br>• `target`: Resolved canonical target ID<br>• `relation`: `rel` |
| **F7 [`metadata-line`]** | **Metadata Line** (Node Key/Value) | `> [meta: key] value`<br><br>*Example:*<br>`> [meta: status] accepted` | Any line of any paragraph whose nearest enclosing container is a `BlockQuote`, matching Grammar S18 [metadata-grammar]; the same lines as F6 [cross-boundary-edge] (S7 [edge-block-grammar]), lazy continuation lines excluded. Node is the active node in scope, as for an F6 source. | Sets **Node Metadata**:<br>• `metadata[key] = value` on the active node<br>• No edge, no ref<br>• No active node: nothing is set |
| **F8 [`ref-citation`]** | **Reference Citation** (Soft Reference, keyword form; recommended over F4 [untyped-citation]) | `[ref: @target]`<br>`[ref: @target1, @target2]`<br><br>*Example:*<br>`See telemetry in [ref: @telemetry-run].` | Inline prose stream (S6 [citation-grammar], *Inline prose stream*) matching Grammar S6 [citation-grammar] `RefBlock`: the lowercase keyword `ref`, a colon, a target list; no relation, no `;` clause. The same places as F4 [untyped-citation]. A line break inside the citation, soft or hard, reads as whitespace between its parts. | Emits **Ref Entry** (Citation Index), exactly as F4 [untyped-citation]:<br>• Target checked by `check` in workspace mode only (§7)<br>• Creates **no** graph edge |

### 1.1 Examples of the forms

One example per form; `docs/conformance/<slug>.md` holds the others.

#### F1 [`node-declaration`] example

A declaration in a paragraph, with the type in the vocabulary: one node with its line (F1 [node-declaration]).

```markdown
Intro.

**Claim (Latency SLA):** Peak p99 under 2 ms.
```

```json expected
{
  "nodes": {
    "@claim:latency-sla": {"type": "Claim", "topic": "Latency SLA", "line": 3}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

#### F2 [`qualified-declaration`] example

The qualifier sits between the type and the topic; it is stored on the node and the alias follows the topic (F2 [qualified-declaration]).

```markdown
**Sub-question [Empirical] (Hit Rate) [@OQ-01]:** What is the hit rate?
```

```json expected
{
  "nodes": {
    "@sub-question:hit-rate": {"type": "Sub-question", "topic": "Hit Rate", "qualifier": "Empirical", "aliases": ["@OQ-01"], "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

#### F3 [`containment-edge`] example

The relation comes from the S13 [containment-precedence] order: specific match (Goal -> Decision `realized_by`), parent wildcard with the child type (`*` -> Sub-question `probed_by`), and global fallback (`contains`). The edge direction is parent -> child, and `parent` is populated (F3 [containment-edge]).

```markdown
# **Goal (G):** g.

- **Decision (D):** d.
- **Sub-question (Q):** q.
- **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@sub-question:q": {"type": "Sub-question", "topic": "Q", "parent": "@goal:g", "line": 4},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@goal:g", "line": 5}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@goal:g", "@sub-question:q", "probed_by"],
    ["@goal:g", "@risk:r", "contains"]
  ]
}
```

#### F4 [`untyped-citation`] example

Tests that an untyped citation records a ref and creates no edge: only the containment edge remains (F4 [untyped-citation]: "Creates **no** graph edge"; S9 [supersession] counts explicit edges only, so the containment edge is kept). The older form is valid; lint hints toward `[ref: @claim:a]` (S6 [citation-grammar], *Hint*).

```markdown
**Claim (A):** a.

* **Evidence (B):** see [-> @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "parent": "@claim:a", "line": 3}
  },
  "edges": [["@claim:a", "@evidence:b", "supported_by"]],
  "refs": {"@claim:a": [[3, "@evidence:b"]]},
  "lint": ["H_UNTYPED_ARROW"]
}
```

#### F5 [`typed-citation`] example

Tests the plain typed citation: an edge from the enclosing node to the target, plus a ref (F5 [typed-citation]: "Emits directed Edge(s)"; S15 [data-model], *Refs are not a set*).

```markdown
**Claim (A):** a.

**Claim (B):** b [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]}
}
```

#### F6 [`cross-boundary-edge`] example

Tests the plain anchor block: the source is the active node in scope, here the section lead (F6 [cross-boundary-edge]).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> [edge: implements] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "implements"]]
}
```

#### F7 [`metadata-line`] example

Tests the plain metadata block: each line sets one key on the active node, here the section lead, and gives no edge (F7 [metadata-line]).

```markdown
**Decision (Storage Engine):** Use LMDB.

> [meta: status] accepted
> [meta: owner] storage-team
```

```json expected
{
  "nodes": {
    "@decision:storage-engine": {"type": "Decision", "topic": "Storage Engine", "metadata": {"status": "accepted", "owner": "storage-team"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

#### F8 [`ref-citation`] example

Tests the plain reference citation: it records a ref at its line, with the citing node as the source, and creates no edge, so the containment edge is kept; it is the recommended form and draws no hint (F8 [ref-citation]; the same output as the F4 [untyped-citation] example, without its hint).

```markdown
**Claim (A):** a.

* **Evidence (B):** see [ref: @claim:a].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:b": {"type": "Evidence", "topic": "B", "parent": "@claim:a", "line": 3}
  },
  "edges": [["@claim:a", "@evidence:b", "supported_by"]],
  "refs": {"@claim:a": [[3, "@evidence:b"]]}
}
```

---

## 2. ID Scheme

### 2.1 **S1 [`canonical-id`]** Canonical ID Construction

$$\text{Canonical ID} = \texttt{@} + \text{slugify}(\text{Type}) + \texttt{:} + \text{slugify-capped}(\text{Topic}, 64)$$

`slugify` is the algorithm below without the length cap (steps 1 to 4): the type `My_Type` gives `my-type`.

#### Algorithm `slugify-capped(text, max_len=64)`:
1. Apply Unicode Normalization Form KC (NFKC).
2. Lowercase; replace each run of characters outside `a-z0-9` with one `-`. There is no transliteration: `Café Crème` gives `caf-cr-me`.
3. Collapse consecutive hyphens (`--` → `-`); strip leading/trailing hyphens.
4. If the resulting string is empty (the topic has no character in `a-z0-9` after step 2, such as a CJK or pure-symbol topic), compute SHA-256 over the UTF-8 bytes of the topic text, trimmed and NFKC-normalized but not lowercased, and return `u-` followed by the first 8 characters of its lowercase hex digest (`日本語` gives `u-77710aed`). This guarantees distinct, deterministic IDs for CJK topics and pure-symbol topics.
5. If length ≤ 64, return string.
6. If length > 64:
   - Slice to first 64 characters.
   - Find last hyphen `-` in slice. If index ≥ 32, truncate before that hyphen (preserving word boundary).
   - If no hyphen found at index ≥ 32, truncate strictly at 64 characters.
   - Strip any resulting trailing hyphen.

Plain case: type and topic slugified, lowercased, joined as `@type:topic-slug` (S1 [canonical-id], the formula). One node with no edge, so `check` reports `E_ORPHAN_NODE` (§7, diagnostic reporting).

```markdown
**Claim (Latency SLA):** Peak p99 stays low.
```

```json expected
{
  "nodes": {
    "@claim:latency-sla": {"type": "Claim", "topic": "Latency SLA", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

### 2.2 **S2 [`id-invariance`]** Invariance Guarantees

- **File path immunity:** IDs contain no file paths. Moving or renaming a file does not change any node's canonical ID.
- **Surrounding text immunity:** Reordering paragraphs, inserting lines, or modifying body prose leaves the ID unchanged.
- **Qualifier independence:** Qualifiers (e.g., `[Empirical]`) are not part of the ID string. Switching a qualifier preserves all incoming citations.
- **Type namespace isolation:** `**Claim (auth performance):**` and `**Decision (auth performance):**` produce `@claim:auth-performance` and `@decision:auth-performance` — distinct IDs.
- **Metadata independence:** Metadata (F7 [metadata-line]) is not part of the ID. Adding, changing or removing a metadata line preserves all incoming citations.

Qualifier independence (S2 [id-invariance]): the qualifier is not part of the ID, so a citation of `@sub-question:hit-rate` binds whatever the qualifier is.

```markdown
**Sub-question [Formal] (Hit Rate):** What is it?

**Claim (Cache Works):** Yes [-> @sub-question:hit-rate (supports)].
```

```json expected
{
  "nodes": {
    "@sub-question:hit-rate": {"type": "Sub-question", "topic": "Hit Rate", "qualifier": "Formal", "line": 1},
    "@claim:cache-works": {"type": "Claim", "topic": "Cache Works", "line": 3}
  },
  "edges": [
    ["@claim:cache-works", "@sub-question:hit-rate", "supports"]
  ],
  "refs": {
    "@sub-question:hit-rate": [[3, "@claim:cache-works"]]
  }
}
```

### 2.3 **S3 [`alias-resolution`]** Aliases

Nodes may declare zero or more public identifiers using alias tags:

```markdown
**Requirement (Audit Trail Immutability) [@AUD-01]:**
```

- **Canonical ID:** `@requirement:audit-trail-immutability`
- **Alias keys:** `@AUD-01`

All alias keys MUST be indexed in the document symbol table alongside the canonical ID. Citations targeting any alias resolve to the same node entity. A target matches an alias or a canonical ID exactly, case included: `[-> @aud-01]` does not bind `[@AUD-01]`, and `[-> @Claim:B]` does not bind `@claim:b`. An alias equal to its own node's canonical ID is allowed and changes nothing.

An alias that equals the canonical ID of a *different* node in the same file or workspace is an identity collision. It MUST be fatal `E_DUPLICATE_NODE_ID` (exit code 1), naming both nodes, the same as a duplicate canonical ID (FR2 [id-collision]). An alias in canonical form (for example, `@oq:legacy-truncated-slug`, kept after a rename) is valid as long as no node has that canonical ID.

A citation of an alias binds to the canonical node; edges and refs carry the canonical ID (S3 [alias-resolution], EC5 [alias-citation]).

```markdown
**Requirement (Audit Trail Immutability) [@AUD-01]:** Log it.

**Decision (Raft):** Do it [-> @AUD-01 (implements)].
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail-immutability": {"type": "Requirement", "topic": "Audit Trail Immutability", "aliases": ["@AUD-01"], "line": 1},
    "@decision:raft": {"type": "Decision", "topic": "Raft", "line": 3}
  },
  "edges": [
    ["@decision:raft", "@requirement:audit-trail-immutability", "implements"]
  ],
  "refs": {
    "@requirement:audit-trail-immutability": [[3, "@decision:raft"]]
  }
}
```

---

## 3. Formal Grammars and AST Matching

### 3.1 **S4 [`header-grammar`]** Node Declaration Header Grammar (Forms F1 [node-declaration] & F2 [qualified-declaration])

Inside a `Strong` AST element appearing as the first inline child of a block:

```ebnf
NodeHeader     ::= TypeName (HeaderWs '[' Qualifier ']')? HeaderWs '(' TopicName ')' (HeaderWs '[' Alias ']')* ColonWs? ':'
TypeName       ::= [A-Z] [a-zA-Z0-9_-]*
Qualifier      ::= [A-Za-z0-9_-]+ (HeaderWs [A-Za-z0-9_-]+)*
TopicName      ::= TopicPart+        (* balanced parentheses, at least one non-blank character *)
TopicPart      ::= [^()] | '(' TopicPart* ')'
Alias          ::= '@' [A-Za-z0-9_.:-]+
HeaderWs       ::= [ \t]+
ColonWs        ::= [\s]+         (* any whitespace, decoded: also a no-break space *)
```

`HeaderWs` is one or more spaces or tabs. A header that wraps across lines still matches: its line breaks are normalized to a space before the grammar is applied (*Softbreak normalization* below). Any whitespace may stand before the terminal colon (`ColonWs`), judged on the decoded text as in the pre-filter (step 1 below): spaces, tabs, a line break, or a character reference such as `&nbsp;`. `**Claim (x) :**`, `**Claim (x) [@A] :**`, `**Claim (x)&nbsp;:**` and `**Decision (a)` / `:** z.` each declare a node.

#### Deterministic Disambiguation Rules:
1. **Pre-Topic Bracket `[...]`:** MUST be interpreted as `Qualifier`. Cannot start with `@`.
2. **Parentheses `(...)`:** MUST be interpreted as `Topic`.
3. **Post-Topic Bracket `[...]`:** MUST be interpreted as `Alias`. Must start with `@` (e.g., `[@OQ-EC.4]`). A header whose alias tag breaks the `Alias` grammar (`**Claim (A) [@REQ#3]:**`, `[@]`, `[REQ]`) declares no node.
4. **Terminal Delimiter:** The colon `:` must be the terminal character within the `Strong` token or immediately follow it as an adjacent `Text` token.

#### Concrete Regular Expression:
```regex
^([A-Z][a-zA-Z0-9_-]*)(?:[ \t]+\[([A-Za-z0-9_-]+(?:[ \t]+[A-Za-z0-9_-]+)*)\])?[ \t]+\((.+)\)((?:[ \t]+\[@[A-Za-z0-9_.:-]+\])*)$
```

A regular expression cannot express balanced parentheses, so the topic group `(.+)` only bounds the topic: it runs from the `(` after the type (and qualifier) to the last `)` before the alias tags. The topic is then found to be a `TopicName` by a balanced scan: no prefix of it holds more `)` than `(`, the counts are equal at its end, and it has at least one non-blank character. `**Decision (c (d)):**` declares `@decision:c-d`. A header whose topic fails the scan (unbalanced, such as `**Decision (a(b):**`, or blank, such as `**Decision ( ):**`) declares no node. So does a topic of several parenthesised groups, whose parentheses balance only with the outer pair: `**Decision (a) (b):**` has the topic `a) (b`.

#### AST Evaluation Sequence:

Before the regex is applied, the walker runs three ordered checks:

1. **Pre-filter:** The `Strong` inline node must be the first non-whitespace child of its parent block (`Paragraph`, `ListItem`, or `Heading`). Any block where a non-whitespace `Text` node precedes `strong_open` is treated as ordinary prose — the grammar is not evaluated. Whitespace is judged on the decoded text: a character reference that decodes to whitespace (`&nbsp;`, `&#32;`, `&#x2003;`) is whitespace, so `&nbsp;**Claim (x):** b` declares `@claim:x`.

2. **Delimiter Check (Hard Precondition):** Verify that a colon terminates the declaration:
   - Either the last character inside the `Strong` span is `:`, **or**
   - The immediately adjacent AST sibling `Text` node begins with `:`. The colon is judged decoded, and an empty `Text` node between the span and it is skipped: an escaped or entity colon counts (`**Requirement (A)**\: a`, `**Requirement (A)**&#58; a`, `**Requirement (A)**&colon; a`), and so does one inside the span (`**Requirement (A)\:** a`).
   If this check fails, **halt immediately** — the block is ordinary bold text. Do not execute step 3.
   When the colon is the adjacent sibling rather than inside the `Strong` span, the walker consumes the leading `:` from that sibling's content so it is not emitted into the node's body prose.

3. **Payload Match:** Apply the grammar regex to the normalized text payload extracted from the `Strong` span. Normalization strips the terminal colon before this step runs: if the colon was inside the `Strong` span (case 1), it is stripped from the span text; if the colon was in the adjacent sibling (case 2), the sibling's leading `:` is consumed and not appended. Any whitespace before the colon is stripped with it. Either way, the regex receives the payload without a terminal colon, and the `$` anchor requires no trailing characters after the final alias tag.

   **Payload text.** The payload is the decoded text of the span's inline content: text, with character references and backslash escapes decoded (`**Claim (a &amp; b):**` declares `@claim:a-b`); a code span's inner text (FR6 [code-fence-isolation] rule 3); a soft or hard break as one space (below); the text of an emphasis span or a link, its markers and destination dropped (`**Claim (a *e* b):**` declares `@claim:a-e-b`, `**Claim (a [l](u) b):**` `@claim:a-l-b`). An inline HTML tag drops out and the text between tags stays (`**Claim (a <span>h</span> b):**` declares `@claim:a-h-b`); an image drops out (`**Claim (a ![i](p.png) b):**` declares `@claim:a-b`).

   **Softbreak normalization:** Multi-line node headers are permitted. When a `Strong` span wraps across two source lines, the markdown-it-py AST emits `softbreak` or `hardbreak` tokens (a hard break is a backslash or two spaces at the end of the line) with `content=""`. These tokens are normalized to a single space character before the payload is assembled. This preserves word boundaries in multi-word topic names (e.g., `**Decision (Primary Storage\n  Architecture):**` → topic `"Primary Storage Architecture"`). Citations (Forms F4 [untyped-citation], F5 [typed-citation], F8 [ref-citation]) are not normalized this way: the inline prose stream (S6 [citation-grammar]) keeps a soft or hard break as a line break, and a line break inside a citation reads as whitespace between its parts, so a citation that wraps across lines still parses. The S6 [citation-grammar] grammar allows zero whitespace after the arrow and after the `ref:` keyword.

Balanced nested parentheses are one topic: `**Decision (c (d)):**` declares `@decision:c-d` (S4 [header-grammar], the balanced scan).

```markdown
**Decision (c (d)):** Nested.
```

```json expected
{
  "nodes": {
    "@decision:c-d": {"type": "Decision", "topic": "c (d)", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

#### **S5 [`compiler-linter-split`]** Compiler vs. Linter Decoupling:

**Core Compiler Pass:**
- If `TypeName` is in `config.types`, parse as a graph node.
- If `TypeName` is **not** in `config.types`, the parser treats the block as ordinary prose emphasis. No graph node is emitted; compilation proceeds with exit code 0.

**Advisory Linter Pass (`prosedag lint`):**
- Offline tool checks all `Strong` headers where `TypeName` is not in `config.types`.
- If Levenshtein(`TypeName`, T) ≤ 2 for any T in `config.types`, it outputs:
  `W_SUSPECTED_TYPO: '**Decisoin (auth):**' is not a configured type. Did you mean 'Decision'?`
- If a `Strong` span has the shape `Type (Topic)` with a configured type (or one within Levenshtein 2 of a configured type) but lacks the terminal colon, it outputs `W_MISSING_COLON: Missing terminal colon after '**Claim (thesis)**'. Node declarations must terminate with a colon.`
- If a `Strong` span has the shape `Type (…)` with a configured type and a terminal colon, but its topic is not a `TopicName` (unbalanced parentheses, as in `**Decision (a(b):**`, blank, as in `**Decision ( ):**`, or a topic of several parenthesised groups, as in `**Decision (a) (b):**`, where the message says the topic must be one parenthesised group) or an alias tag after the topic breaks the `Alias` grammar (`**Claim (A) [@REQ#3]:**`, also brackets after the topic that are no run of alias tags, each whitespace (spaces or tabs) and `[@Alias]`: `**Claim (A) [@a[b]]:**`, `**Claim (A)[@a]:**`, `**Claim (A) [@a] x:**`), it outputs `W_MALFORMED_HEADER`: the header declares no node. A malformed topic or alias tag does not hide the other header warnings: `**Decisoin (a(b)**` and `**Decision ( )**` get `W_MISSING_COLON`, as does `**Claim (A) [@REQ#3]**`, `**Claimm (A) [@REQ#3]:**` gets `W_SUSPECTED_TYPO`, `**Requirement [Zzz] (E) [@a#]:**` also gets `W_UNKNOWN_QUALIFIER`, and a header in emphasis (the shapes the next bullet names) with such a topic or alias tag gets `W_EMPHASIS_HEADER` (`*Claim (a(b):*`, `_Claim (A) [@a[b]]:_`, `***Claim (B) [@a[b]]:***`, `*Claim (C) [@REQ#3]:*`). The terminal colon decides for a topic of several groups: without the colon such a span (`**Claim (1) and Claim (2)** prose.`) is prose and gets no header warning.
- If a declaration header is written in emphasis instead of `Strong` (in single asterisks, `*Decision (auth):*`, in single underscores, `_Decision (auth):_`, or as emphasis around a `Strong` span, `***Decision (auth):***`) with a configured type and a terminal colon, it outputs `W_EMPHASIS_HEADER`: the header declares no node. The message quotes the header as written, names its shape and suggests the `Strong` header when that would declare a node.
- The header checks (`W_SUSPECTED_TYPO`, `W_MISSING_COLON`, `W_MALFORMED_HEADER`) look only at a `Strong` span that is the first child of its block, as a declaration is (F1 [node-declaration]), and whose type is followed by a parenthesised group, directly or after a qualifier tag (`Type (…)`, `Type [Qualifier] (…)`). So `Note that **Decisoin (A):** x`, `**Claim:**` and `**Claim [@x] (A):**`, whose bracket is no qualifier, get none of them. `W_EMPHASIS_HEADER` likewise looks only at an emphasis span that is the first child of its block: `Prose with *Decision (auth):* mid-paragraph.` gets no warning.
- Further codes: `W_UNSPACED_ARROW` (S6 [citation-grammar]), `W_MALFORMED_CITATION` (S6 [citation-grammar]: a list item of a citation that is not a target, which the parser drops; only in a bracket that holds at least one valid target, since a bracket with none is prose; an unclosed citation, an opener (an arrow, or `[ref:`) that no `]` closes with a valid target after it, which gives no edge and no ref; and a malformed reference citation, a `[ref:` bracket with a valid target and, anywhere in it, a relation or a `;`, which gives no ref and no edge), `W_UNQUOTED_PATH_WITH_SPACES` (S7 [edge-block-grammar]; on an `[edge:` line in a blockquote, where F6 [cross-boundary-edge] applies, it replaces `W_MALFORMED_EDGE`; outside a blockquote that line is `W_MALFORMED_EDGE` only), `W_MALFORMED_EDGE` (S7 [edge-block-grammar]: a line that gives no F6 [cross-boundary-edge] edge (a citation on it is still read: it gives its edges and its ref sites, a reference citation (F8 [ref-citation]) included). In a paragraph whose nearest enclosing container is a blockquote, that is an `[edge:` line that is not a valid F6 [cross-boundary-edge] edge, an `[edge:` line on a lazy continuation line, with fewer `>` than its blockquote depth, and, in a paragraph that holds a valid edge line, every non-blank line that is not itself a valid edge line and does not start with `[meta:`, since each line holds at most one edge. Elsewhere it is any `[edge:` line, including one in a heading inside a blockquote or in a list item inside a blockquote. An inert line (S7 [edge-block-grammar]: one that starts inside a code span, inline HTML or another inert construct opened on an earlier line), lazy or not, is never `W_MALFORMED_EDGE`), `W_MALFORMED_METADATA` and `W_DUPLICATE_METADATA_KEY` (S18 [metadata-grammar]), `W_UNKNOWN_METADATA_KEY` and `W_INVALID_METADATA_VALUE` (S19 [metadata-policy]), `W_UNKNOWN_QUALIFIER` (S12 [qualifier-policy]), `W_UNKNOWN_RELATION` (S11 [config-contract]: a typed citation or F6 [cross-boundary-edge] edge whose relation is neither in the config `relations` nor a `containment_defaults` relation). A lint input file that does not exist, or a path workspace discovery finds that is a dangling or looping link, yields `E_FILE_NOT_FOUND`.
- Indentation guards (S20 [indentation-guards]): `W_CONTINUATION_HEADER` (a declaration-shaped or heading-shaped line that continues a paragraph, so it declares no node and opens no heading), `W_MISALIGNED_INDENT` (a block indented between the marker and the content of the list item above it, or past the marker of an empty item, so it is not in that item) and `W_INDENTED_CODE_HEADER` (a declaration, a heading, a typed citation, or an F6 [cross-boundary-edge] or F7 [metadata-line] line in an indented code block, which gives nothing). They report indentation that changes what CommonMark makes of a line; they change no graph.
- Hints: `H_UNTYPED_ARROW` (S6 [citation-grammar], *Hint*: an arrow citation that has a target in a clause with no relation, and no dropped list item and no relation-only clause, such as an F4 [untyped-citation] citation or a compound block that mixes typed and untyped clauses; the message gives the replacement with an F8 [ref-citation] citation).
- Lint's `W_` codes are warnings and MUST be non-blocking (exit code 0) unless the author supplies `--strict-lint`. An `E_` code lint reports (such as `E_FILE_NOT_FOUND`) is an error and exits 1 without it. An `H_` code is a hint, an advisory level below a warning: lint prints it on every run, as `file:line [H_CODE] hint: message`, counts hints apart from warnings in its summary, and MUST NOT count a hint against `--strict-lint`: a run whose only findings are hints exits 0, with or without the flag. A hint is never a `check` finding.

An unknown type is ordinary prose for the compiler (no node, no failure); lint suggests a typo within Levenshtein 2 (S5 [compiler-linter-split]). The valid node still compiles.

```markdown
**Claim (A):** Valid.

**Decisoin (B):** Typo of Decision.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_SUSPECTED_TYPO"]
}
```

---

### 3.2 **S6 [`citation-grammar`]** Compound Citation Grammar (Forms F4 [untyped-citation], F5 [typed-citation] & F8 [ref-citation])

```ebnf
Citation       ::= CitationBlock | RefBlock
CitationBlock  ::= '[' Arrow CitationWs (OtherClause CitationWs ';' CitationWs)* TargetClause (CitationWs ';' (CitationWs (TargetClause | OtherClause))?)* CitationWs ']'    (* an arrow citation: F4 [untyped-citation], F5 [typed-citation] *)
RefBlock       ::= '[' 'ref:' CitationWs TargetList CitationWs ']'    (* a reference citation: F8 [ref-citation] *)
Arrow          ::= '->' | '→'
TargetClause   ::= TargetList (CitationWs '(' CitationWs RelationName CitationWs ')')?
OtherClause    ::= (',' CitationWs)* ('(' CitationWs RelationName CitationWs ')')?
TargetList     ::= (',' CitationWs)* Target (CitationWs ',' (CitationWs Target)?)*
Target         ::= (FilePath '#')? ('@' TargetID)
RelationName   ::= [a-z][a-z0-9_-]*
FilePath       ::= [^#\s,;\]]+
TargetID       ::= [A-Za-z0-9_.:-]+
CitationWs     ::= [\s]*
```

A bracket class reads as a regular-expression class: `\s` is any Unicode whitespace character (a space, a tab, a line feed, a form feed, a vertical tab, a no-break space, an ideographic space, …) or information separator (U+001C to U+001F, which `\s` matches though they are not Unicode whitespace), and `[^#\s,;\]]` is any other character but `#`, `,`, `;` and `]`. A zero-width space (U+200B) is not `\s`: `[-> @claim:a` U+200B `(supports)]` gives no edge. `CitationWs` may be empty and may stand after the arrow or the `ref:` keyword, around `,` and `;`, before `]`, before the relation's `(` and inside its parentheses (`[-> @a , @b ( supports ) ]`). It admits a line break: in the inline prose stream a soft or hard break is a line feed, so a citation that wraps across lines parses (`[-> @claim:a,` / `@claim:b` / `(supports)]` gives both `supports` edges). An empty clause or an empty list item is ignored: `[-> @a;; @b (refines);]`, `[-> @a, , @b]` and `[-> ,; @a]` are citations. In a reference citation an empty list item is ignored the same way (`[ref: , @a, , @b,]` is a citation), but there are no clauses: a `;` makes it malformed (*No relation, no clause in `[ref:`*, below).

A citation's path holds no `,`, `;` or `]`, as it holds no whitespace: the parser splits a bracket into clauses on `;` and into list items on `,` before it reads a target, and the first `]` closes the bracket. So `[-> a;b.md#@claim:a]` reads `a` as a list item that is not a target (`W_MALFORMED_CITATION`) and cites `b.md#@claim:a`, and `[-> f[1].md#@claim:a (supports)]` ends at the first `]`, which leaves no valid target: it stays prose and gives no edge. A lone `[` is part of a path: `[-> f[a.md#@claim:a (supports)]` gives an edge with no warning.

A citation's path holds no inert part of the inline prose stream (a code span, an image, an autolink, an inline HTML tag) and no backslash-escaped or entity-encoded bracket, as its ID holds none (`` [-> @claim:`a` (supports)] `` stays prose): a list item whose path holds one is not a `Target`. So `` [-> f`x`.md#@claim:a (supports)] `` and `[-> f\[a.md#@claim:a (supports)]` stay prose, with no edge and no warning. Beside a valid target such an item is dropped, and `prosedag lint` reports it as `W_MALFORMED_CITATION`, quoted from its source: `` [-> f`x`.md#@claim:a, @claim:b (supports)] `` cites `@claim:b` and quotes `` f`x`.md#@claim:a ``. The same holds for any list item that holds an inert part, wherever it stands in the item, or that is one: in a citation an inert part never drops out, as it drops out of a header's payload (S4 [header-grammar], *Payload text*), so `[-> @claim:a, ![i](y)]`, `` [-> @claim:a, `c`] `` and `[-> @claim:a, <b>x</b>]` each cite `@claim:a` and lint the other item. An opener (an arrow, or `[ref:`) that no `]` closes, followed by such a text (`` [-> f`x`.md#@claim:a ``, `` [ref: f`x`.md#@claim:a ``), is no unclosed citation and gets no warning.

A list item that is not a `Target` (`junk` in `[-> @a, junk, @b (supports)]`, or `@REQ#3` in `[-> @a, @REQ#3]`) is dropped from its citation; the other targets still count, and `prosedag lint` reports each such item as `W_MALFORMED_CITATION` at the citation's line, one warning per dropped item. A bracket with no valid target at all (`[-> @REQ#3 (supports)]`, `[-> not a target (bogus)]`, `[-> @a (Supports)]`) is not a citation: it stays prose and gets no warning. A clause that holds only a relation (`(refutes)` in `[-> @a (supports); (refutes)]`) keeps the parse: the other clauses stand, the relation is dropped (it gives no edge and no `W_UNKNOWN_RELATION`), and `prosedag lint` reports the clause as `W_MALFORMED_CITATION`, quoting `(refutes)`. A bracket with no valid target (`[-> (refutes)]`) stays prose with no warning. Commas before a relation-only clause are empty items: `[-> @claim:a (supports); , (refutes)]` keeps the `supports` edge, and lint quotes `(refutes)`, not `, (refutes)`. A relation-only clause is one written with no list item but empty ones; a clause whose list items are all dropped is not one: its relation goes with its items (no edge, no `W_UNKNOWN_RELATION`), and lint reports only the dropped items, so `[-> junk (supports); @claim:a]` gets one `W_MALFORMED_CITATION`, for `junk`. The grammar above describes a citation after these drops: the bracket is split into clauses and list items, the items that are not a `Target` are dropped, and what remains must match `CitationBlock` (a bracket opened by an arrow) or `RefBlock` (a bracket opened by `[ref:`). A `CitationBlock` holds at least one `TargetClause`, so `[-> (refutes)]`, `[-> ; (refutes);]` and `[-> , (refutes)]` do not match it; an `OtherClause` (empty, commas, or a relation after them) may stand before or after one (`[-> (refutes); @a]`).

**Reference citation.** A bracket opened by `[ref:` is a reference citation (F8 [ref-citation]). Its opener is exactly `[ref:`: the keyword `ref` in lowercase ASCII letters, right after the `[` and right before the colon. `[Ref: @a]`, `[REF: @a]`, `[ ref: @a]`, `[ref : @a]`, `[ref @a]` and `[refs: @a]` open no citation: they are prose, with no ref and no warning. The keyword is read on the rendered text, as an arrow is (*Inline prose stream*, *Literal*), and the opener lies in one run of text, as an arrow's does (*Inline prose stream*, *Opener*): `[ref\: @x]` opens a reference citation, `[*ref*: @a]` and `[**ref:** @a]` are prose. After the colon, whitespace is optional and is `CitationWs`, as after an arrow: it may be empty, may be any run of whitespace and may hold a line break, so `[ref:@a]`, `[ref:   @a]` and `[ref:` / `@a]` across two lines are the same citation. This differs from `[meta:` in F7 [metadata-line], whose line is read on its own and admits no line break (S18 [metadata-grammar]). None of them draws a spacing warning (`W_UNSPACED_ARROW` is about an arrow; a reference citation has none). A bracket opened by `[ref:` is split into list items and read as the next paragraph says; what remains of a reference citation after its drops matches `RefBlock`: one target list, with no relation and no clause. A reference citation means exactly what an untyped arrow citation (F4 [untyped-citation]) means: each of its targets adds one ref site at the line of its `[ref:` (S15 [data-model]), with the citing node as the source, or none (EC1 [root-level-citation]); it gives no edge, so it supersedes nothing (S9 [supersession]); its targets bind and are checked as an untyped citation's are (EC5 [alias-citation], EC6 [file-qualified-citation], FR2 [id-collision], FR3 [cross-file-resolution], §7). Where this specification says what an *untyped citation* records or how its targets are checked, it says it of a reference citation too; only the grammar and the hint (*Hint*, below) tell them apart.

**No relation, no clause in `[ref:`.** A reference citation never gives an edge. A bracket opened by `[ref:` is read in this order:

1. **Items.** It is split into list items on `,` and on `;`. An empty list item is ignored.
2. **Relation.** A relation is a parenthesised `RelationName` (`(`, `CitationWs`, a `RelationName`, `CitationWs`, `)`) anywhere in a list item that is not a `Target`: at the item's end (`@a (supports)`, `junk (bogus)`), as the whole item (`(supports)`) or before other text in it (`(supports) x`). A `Target` holds none: the one item of `[ref: f(x).md#@a]` is a `Target`.
3. **Valid target.** A valid target is a list item that is a `Target`, or a `Target`, `CitationWs` and a relation (`@a (supports)`).
4. **Prose.** A bracket with no valid target is prose, with no warning, whatever else it holds: `[ref: junk]`, `[ref: @REQ#3]`, `[ref: ]`, `[ref: (supports)]`, `[ref: junk (bogus)]`, and `[ref: @a (Supports)]`, since `(Supports)` is no `RelationName`, so its item is neither a `Target` nor a `Target` and a relation.
5. **Malformed.** A bracket with a valid target and also a relation or a `;`, wherever they stand in it, is a malformed reference citation: `[ref: @a (supports)]`, `[ref: @a (supports), @b]`, `[ref: @a, @b (supports)]`, `[ref: @a, (supports)]`, `[ref: @a, junk (bogus)]`, `[ref: @a, x (supports) y]`, `[ref: @a; @b]`, `[ref: @a;]`, `[ref: ; @a]` and `[ref: @a; (supports)]`. It is treated as an unclosed citation is: it gives no ref and no edge, and `prosedag lint` reports it once, as `W_MALFORMED_CITATION`, at the line of its `[ref:`; it draws no other citation warning (its list items that are not a `Target` are not reported apart, and its relation draws no `W_UNKNOWN_RELATION`). Its valid targets are never kept with the rest dropped: `[ref: @a, junk (bogus)]` cites nothing.
6. **Reference citation.** Any other bracket is a reference citation. Each of its valid targets, here each a `Target`, adds a ref site, and each other list item is dropped and reported as `W_MALFORMED_CITATION` at the citation's line, one warning per item: `[ref: @a, junk]` cites `@a` and lints `junk`, and `[ref: @a, junk (Supports)]` cites `@a` and lints `junk (Supports)`, whose `(Supports)` is no relation.

An edge is written as a typed citation (F5 [typed-citation]): `[-> @a (supports)]`.

A citation bracket runs from the last opener (an arrow, `[->` or `[→`, or the keyword opener `[ref:`) before its `]`: a later opener inside an open bracket starts the bracket over, and the text before it is prose. So `x [-> @claim:a and then [-> @claim:b (supports)].` gives `supports` to `@claim:b` alone, and the inner bracket is read like any other (`[-> @claim:a [->@claim:b]` lints `W_UNSPACED_ARROW` for the second arrow). The two kinds of opener interleave the same way: `x [ref: @claim:a and then [-> @claim:b (supports)].` gives the `supports` edge alone, with no ref for `@claim:a`, and `x [-> @claim:a and then [ref: @claim:b].` gives one ref, to `@claim:b`, and no edge; in each the outer opener is an unclosed citation (below). A lead sentence drops a bracket the same way, from the last opener before a `]` on its line. A bracket opened by an arrow is dropped whatever it holds: `**Claim (X):** x [-> @claim:a and then [-> @claim:b (supports)]. More.` has the lead sentence `x [-> @claim:a and then .`. A bracket opened by `[ref:` is dropped only when it is a citation, one that holds a valid target (a reference citation or a malformed one, *No relation, no clause in `[ref:`*): `**Claim (X):** x [ref: @claim:a]. More.` has `x .`, while `**Claim (X):** see [ref: Smith 2020]. More.` keeps its bracket, `see [ref: Smith 2020].`, and so does `**Claim (X):** x [-> @claim:a and [ref: Smith 2020]. More.`, whose last opener before the `]` is that `[ref:`: its lead sentence is `x [-> @claim:a and [ref: Smith 2020].`.

An opener that starts no bracket, because no `]` follows it in its inline prose stream or a later opener comes first, is an unclosed citation and gives no edge and no ref. `prosedag lint` reports it as `W_MALFORMED_CITATION` (not `W_UNSPACED_ARROW`) at the opener's line when a valid target follows the opener: after the opener and `CitationWs`, the text up to the first whitespace, `,`, `;`, `(`, the next opener or the end of the stream is a `Target`. So `[->@claim:a`, `[-> @claim:a and then`, `[-> @claim:a, junk`, `[-> @claim:a(supports)`, `[-> @claim:a.` (the `.` is part of the ID), `[-> t.md#@claim:a`, the first arrow of `x [->@claim:a[->@claim:b]`, `[ref: @claim:a`, `[ref:@claim:a and then` and the `[ref:` of `x [ref: @claim:a [-> @claim:b]` each lint once, while `[-> @REQ#3`, `[-> @claim:a)`, `[-> @claim:a!`, `[-> junk @claim:a`, `[-> , @claim:a` and `[ref: , @claim:a` (a comma is not `CitationWs`), `[ref: junk` and the outer `[ref:` of `[ref: [ref: @claim:a]` (the next opener comes before any text) stay prose with no warning.

#### Expansion Rules:
- **Shared Relation:** `[-> @targetA, @targetB (supports)]` expands to:
  `source --(supports)--> @targetA` and `source --(supports)--> @targetB`
- **Mixed Relations:** `[-> @targetA (supports); @targetB, @targetC (refutes)]` expands to three edges.
- **Soft Reference (Untyped):** `[-> @targetA, @targetB]` expands to two citation index entries with no graph edges.
- **Reference (keyword form):** `[ref: @targetA, @targetB]` expands to the same two citation index entries with no graph edges. It is the recommended form of the soft reference above.

**Unbound targets.** A citation whose target binds to no node (no node declares it, or more than one node declares the alias, FR2 [id-collision]) keeps its edges (a typed citation's) and its ref sites under the target as written, and `prosedag check` reports it (§7). A file-qualified target differs for the edge only: the edge target drops the file (S16 [path-provenance]), while the ref keeps it (EC6 [file-qualified-citation]).

**Advisory:** `prosedag lint` emits `W_UNSPACED_ARROW` when the arrow is followed directly by anything `CitationWs` does not match, in a bracket that holds at least one valid target: `[->@target]`, and also `[->,;@target (supports)]`, where the arrow stands directly before `,`. A character `CitationWs` matches, such as U+001C in `[->` U+001C `@claim:a (supports)]`, draws no warning. The citation still parses; the warning is non-blocking. It is a **style warning**: `[->@target]` is valid syntax (`CitationWs ::= [\s]*`), and the linter recommends the spaced form for readability. A reference citation has no arrow and never draws it: `[ref:@target]` gets no warning.

**Hint:** `prosedag lint` emits the hint `H_UNTYPED_ARROW` (S5 [compiler-linter-split]) once for each arrow citation that has a target in a clause with no relation, and no dropped list item and no relation-only clause. A dropped list item is one that is not a `Target` (above); an empty list item or an empty clause is ignored, not dropped. So the hint is for an untyped arrow citation (F4 [untyped-citation]: `[-> @a, @b]`, also `[-> ,; @a]`) and for a compound block with untyped clauses beside typed ones (`[-> @a (supports); @b]`), and not for `[-> @a (supports);]`, whose one clause with no relation is empty and holds no target. An arrow citation that also has a dropped list item or a relation-only clause (`[-> @a, junk]`, `[-> @a; (refutes)]`, `[-> @a (supports); @b, junk]`) draws `W_MALFORMED_CITATION` for it and no hint; the hint comes once the warning is fixed. The hint is reported at the line of the citation's arrow, whatever the number of untyped targets or clauses. The citation still parses exactly as before; the hint is advisory and never counts against `--strict-lint`.

Its message quotes the citation and gives its replacement, which records the same refs and the same edges. The quote is the citation from its `[` to its `]` as written in the source, escapes and character references as written, and each line break in it reads as one space, together with what the source writes around the break: the spaces and tabs before it, a hard break's backslash, and the indentation and blockquote markers (`>`) that start the next line: `[-> @a,` / `@b]` across two lines is quoted `[-> @a, @b]`. The replacement is one line, each target in it as written in the source:

- With no typed clause: `[ref:`, one space, the targets, in order, joined by `, `, then `]`. `[-> @a, @b]` and `[->@a,` / `@b]` across two lines both become `[ref: @a, @b]`.
- With a typed clause beside the untyped ones, the block is split: `[`, the citation's arrow as rendered (`->` or `→`: `[\-> …]` gives `->`, `[&rarr; …]` gives `→`), one space, the typed clauses, in order, joined by `; `, each written as its targets joined by `, `, one space and the relation in parentheses; then `]`, one space and the `[ref: …]` of the untyped targets, as above. Empty list items and empty clauses are left out. `[-> @a (supports); @b]` becomes `[-> @a (supports)] [ref: @b]`, `[→ @a; @b, @c (refutes)]` becomes `[→ @b, @c (refutes)] [ref: @a]`, and `[->@a( supports );; @b,]` becomes `[-> @a (supports)] [ref: @b]`.

For example: `doc.md:3 [H_UNTYPED_ARROW] hint: '[-> @a (supports); @b]' cites @b with no relation, which adds no edge; write '[-> @a (supports)] [ref: @b]'`. No other bracket draws the hint: not a reference citation (F8 [ref-citation]), a citation whose every target is in a typed clause, an arrow citation with a dropped list item or a relation-only clause, a bracket with no valid target, an unclosed citation, a malformed reference citation, nor an arrow bracket that is no citation at all: in code (FR6 [code-fence-isolation]), in an F7 [metadata-line] value (S18 [metadata-grammar] item 3) or in an HTML comment.

#### Inline prose stream:
Citations (F4 [untyped-citation], F5 [typed-citation], F8 [ref-citation]) are matched only in the *inline prose stream* of a block, i.e. its rendered inline prose. The parser and the linter use one definition:
- **Counts:** text, including the contents of emphasis and `Strong`; link text, where the link's own brackets act as the citation's brackets, so a citation used as link text (`[-> @req:x (satisfies)](specs/core.md#req-x)`, `[ref: @req:x](specs/core.md#req-x)`), as a reference link or as a shortcut reference is a citation; text between inline HTML tags.
- **Inert:** the parenthesised part of an inline link or image, from its `(` to its `)` (destination, title and the whitespace around them), and reference labels; autolinks (`<https://…>`); images (alt text and source); inline HTML: a tag, whole (its attribute names and values and the whitespace between them), and an HTML comment; code spans (FR6 [code-fence-isolation]).
- **Opener:** an opener, an arrow's `[->` or `[→` or the keyword opener `[ref:`, lies in one run of text: nothing but text stands between its characters, and its `[` is text or a link's own bracket (*Counts*). An escape or a character reference is text (*Literal*), while an emphasis or `Strong` marker or an inert part between its characters splits it: `[*->* @a]`, `[*ref*: @a]` and `[**ref:** @a]` open nothing and are prose.
- **Literal:** a backslash-escaped (`\[`) or entity-encoded (`&#91;`) bracket is text. It cannot open or close a citation. Other escapes and entities read as rendered text: `[\-> @x (rel)]` and `[&rarr; @x (rel)]` are citations, and so is `[ref\: @x]`, a reference citation.
- **Invariant:** adding or removing a link reference definition never changes a citation in text or in link text. It can only decide what bracket text in two positions is: the label of a full reference link (`[text][-> @x (rel)]`) or the alt text of a shortcut image (`![-> @x (rel)]`). With a matching definition that text is a label or an image and is inert; without one it is prose and counts.

Tests that `CitationWs` may be empty or padded anywhere (before the relation's `(`, inside its parentheses, before `]`, after the arrow) and that `→` is an arrow (S6 [citation-grammar], the EBNF and `[-> @a , @b ( supports ) ]`).

```markdown
**Claim (A):** a.

**Claim (B):** b [→   @claim:a ( supports ) ].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]],
  "refs": {"@claim:a": [[3, "@claim:b"]]}
}
```

---

### 3.3 **S7 [`edge-block-grammar`]** Cross-Boundary Edge Grammar (F6 [cross-boundary-edge])

```ebnf
CrossEdgeBlock ::= '>' EdgeWs '[edge:' EdgeWs RelationName ']' EdgeWs Arrow EdgeWs EdgeTarget EdgeWs    (* Arrow, RelationName and TargetID as in S6 [citation-grammar] *)
EdgeTarget     ::= (EdgePath '#')? ('@' TargetID)
EdgePath       ::= [^#\s]+
EdgeWs         ::= [^\S\n]*
```

`EdgeWs` is any Unicode whitespace character but the line feed, as `CitationWs` is without it (`[^\S\n]` reads as a regular-expression class: a space, a tab, a form feed, a vertical tab, a no-break space, …, and the information separators U+001C to U+001F). It may be empty and admits no line break: each line of the blockquote paragraph is matched on its own, so `> [edge:supports]->@claim:a` is an edge, and an edge split across two lines (`> [edge: supports]` / `> -> @claim:a`) is none. On the first line of a blockquote paragraph the run after the `>` must stay short of indented code: the `>` takes one optional space, and four more columns (a tab counts to the next tab stop) open an indented code block inside the blockquote, so `>     [edge: supports] -> @claim:a` (five spaces) gives no edge, and lint reports the line as `W_INDENTED_CODE_HEADER` (S20 [indentation-guards]), while four spaces still give the edge. On a continuation line of the blockquote paragraph the indentation does not matter.

#### Concrete Regular Expression:
```regex
^\[edge:\s*([a-z][a-z0-9_-]*)\]\s*(?:->|→)\s*([^#\s]+#)?(@[A-Za-z0-9_.:-]+)\s*$
```

F6 [cross-boundary-edge] accepts `->` or `→`, like F4 [untyped-citation] and F5 [typed-citation]. The parser and the linter use one shared pattern for this form.

F6 [cross-boundary-edge] exists only inside a blockquote: the leading `>` of `CrossEdgeBlock` is part of the form, and the line must be in a paragraph whose nearest enclosing container is that blockquote. An `[edge: rel] -> target` line in a plain paragraph or list item, in a heading inside a blockquote (`> # [edge: …]`) or in a list item inside a blockquote (`> - [edge: …]`) is not F6; a blockquote inside a list item still holds F6 lines. Such a line gives no edge, and the linter reports it as `W_MALFORMED_EDGE`, so the drop is never silent, unless it is an inert line (below). Each F6 line needs as many `>` on its source line as its blockquote depth: a lazy continuation line, which CommonMark adds to the blockquote paragraph above it with fewer `>` than its depth (`> **Claim (E):** e.` / `[edge: supports] -> @claim:a`, or `> > Context.` / `> [edge: supports] -> @claim:a`), is not F6. It gives no edge, and the linter reports a lazy `[edge:` line as `W_MALFORMED_EDGE` at that line, with a hint to add the `>`; a lazy line of prose is reported only beside a valid F6 line. An *inert line* is one that starts inside an inert part of the inline prose stream opened on an earlier line, any part S6 [citation-grammar] *Inert* lists (such as a code span, an HTML comment or tag, an image, or the parenthesised part of an inline link, `> See [a](` / `> [meta:k]v)`, where `[meta:k]v` is the link's destination): it is literal text of that construct, not a line of its own (FR6 [code-fence-isolation] rules 2 and 4). An inert line, lazy or not, is never F6 and gives no edge, and the linter reports nothing about it, in a blockquote or not (`` > Syntax: ` `` / `> [edge: supports] -> @claim:a` / `` > ` ``). Link text and emphasis are prose, so a line inside them is no inert line and can be F6. Where such a construct opens and closes is CommonMark's reading, also on an F6 line: a backtick or `<` in an `EdgePath` can open a code span or inline HTML that makes the lines up to its close inert, as a reader of the rendered document sees them. Any other line of such a paragraph can be F6, also in the second paragraph of a blockquote, and each line holds at most one edge: in a paragraph that holds a valid F6 line, the linter reports every non-blank line that is neither a valid F6 line nor an inert line as `W_MALFORMED_EDGE`, which catches an edge line wrapped onto the next line. A line that starts with `[meta:` is the exception: it is an F7 [metadata-line] line, valid or not, and S18 [metadata-grammar] decides what the linter says about it. F6 and F7 lines may share a paragraph.

Target specifiers in F6 [cross-boundary-edge] (e.g., `specs/governance.md#@AUD-01`) resolve through the workspace Symbol Table, matching against canonical IDs (`@type:slug`) or declared aliases (`@alias`) — the same two-phase resolution used for F5 [typed-citation].

> **Normative path constraint:** no file path holds whitespace: `EdgePath` in the grammar above matches `[^#\s]+`, and `FilePath` in S6 [citation-grammar] excludes `\s` too. An F6 [cross-boundary-edge] edge whose file path contains spaces will not be parsed: the line gives no edge, and the `prosedag lint` tool emits `W_UNQUOTED_PATH_WITH_SPACES` to surface this error class during authoring, in place of `W_MALFORMED_EDGE` on that line. File paths **must** use hyphens or underscores instead of spaces. A citation's path (F4 [untyped-citation], F5 [typed-citation], F8 [ref-citation]) also holds no `,`, `;`, `[` or `]`: `FilePath` excludes `,`, `;` and `]`, and while it admits a `[`, a path that holds its `]` too (`f[1].md`) cannot be cited, since that `]` closes the bracket. Nor can a path that holds `[->`, `[→` or `[ref:`, since that text is an opener and starts the bracket over (S6 [citation-grammar], the last opener before its `]`): in `[-> a[ref:b.md#@claim:a (supports)]` the bracket is `[ref:b.md#@claim:a (supports)]`, a malformed reference citation, and the arrow before it is an unclosed citation with no valid target after it. An F6 edge keeps its own path, so `> [edge: supports] -> a;b.md#@claim:a` is an edge. Where the target file's path breaks this constraint, rename the file, or declare an alias on the target node and cite the alias instead.

Tests that `EdgeWs` may be empty: `> [edge:supports]->@claim:a` is an edge from the active node (S7 [edge-block-grammar]: "`> [edge:supports]->@claim:a` is an edge").

```markdown
**Claim (A):** a.

**Claim (B):** b.

> [edge:supports]->@claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [["@claim:b", "@claim:a", "supports"]]
}
```

### 3.4 **S18 [`metadata-grammar`]** Node Metadata Grammar (F7 [metadata-line])

```ebnf
MetaLine   ::= '>' EdgeWs '[meta:' EdgeWs MetaKey ']' EdgeWs MetaValue EdgeWs    (* EdgeWs as in S7 [edge-block-grammar] *)
MetaKey    ::= [a-z][a-z0-9_-]*
MetaValue  ::= [^\s] ([^\n]* [^\s])?
```

#### Concrete Regular Expression:
```regex
^\[meta:\s*([a-z][a-z0-9_-]*)\]\s*(\S(?:.*\S)?)\s*$
```

The expression is applied to one line of the paragraph, without its blockquote markers, as F6 [cross-boundary-edge] is. The parser and the linter use one shared pattern for this form.

1. **Where.** An F7 [metadata-line] line stands where an F6 [cross-boundary-edge] line can: any line of a paragraph whose nearest enclosing container is a blockquote, with as many `>` on its source line as its blockquote depth, and on the paragraph's first line short of indented code (S7 [edge-block-grammar]). A lazy continuation line is not F7, nor is an inert line (S7 [edge-block-grammar]), one that starts inside a code span, inline HTML or another inert construct opened on an earlier line. F6 and F7 lines may share a paragraph; each line is one or the other or neither.
2. **Key.** `MetaKey` has the relation-name grammar of S6 [citation-grammar]: a lowercase ASCII letter, then lowercase ASCII letters, digits, `_` and `-`. `[meta: Status]` and `[meta: ]` are not F7 lines. There is no whitespace between the key and `]`.
3. **Value.** The value is the text after the `]` and any whitespace, to the end of the line, without trailing whitespace, exactly as written in the source: no character reference or backslash escape is decoded and no inline markup is read or dropped. `` > [meta: cmd] `make test` `` gives `` `make test` ``, and `> [meta: note] a &amp; b` gives `a &amp; b`. The value is not empty: `> [meta: status]` alone is not an F7 line. The line is still Markdown, and where an inline construct opens is CommonMark's reading, as a reader of the rendered document sees it: a backtick or `<` in a value can open a code span or inline HTML that runs onto later lines and makes them inert lines (S7 [edge-block-grammar]), so `` > [meta: cmd] `make `` / `` > [meta: owner] bob` `` sets `cmd` to `` `make `` and does not set `owner`. A value is text only. A citation in it (`> [meta: basis] see [-> @claim:a (supports)]`, or `> [meta: basis] see [ref: @claim:a]`) is part of the value: it gives no edge and no ref, and the linter reports no citation code for it (no `W_UNSPACED_ARROW`, `W_MALFORMED_CITATION`, `W_UNKNOWN_RELATION` or `H_UNTYPED_ARROW`).
4. **Node.** A metadata line sets `metadata[key] = value` (S15 [data-model]) on the active node in scope: the node that an F6 [cross-boundary-edge] edge on that line would have as its source (S7 [edge-block-grammar], S8 [scope-stack]). Where such an edge would have no source node (EC1 [root-level-citation]), the line sets nothing.
5. **Repeated key.** When a node already has the key from an earlier line of the document, the line sets nothing: the first value is kept.
6. **Nothing else.** A metadata line gives no edge and no ref, opens and closes no scope, and does not change any ID (S2 [id-invariance]). Without a `metadata` key in the config, every key and value is accepted; S19 [metadata-policy] states the checks a config adds.

**Advisory (lint).**

- `W_MALFORMED_METADATA`: a line that starts with `[meta:` and gives no metadata. In a paragraph whose nearest enclosing container is a blockquote, that is an `[meta:` line that does not match `MetaLine`, an `[meta:` line on a lazy continuation line, and a valid F7 line that has no node to set (item 4). Elsewhere it is any line that starts with `[meta:`, including one in a heading or list item inside a blockquote. In a paragraph that holds a valid F7 line and no valid F6 [cross-boundary-edge] line, every other non-blank line that is neither an `[edge:` line nor an inert line is also `W_MALFORMED_METADATA`, which catches a value wrapped onto the next line (beside a valid F6 line, S7 [edge-block-grammar] reports such a line as `W_MALFORMED_EDGE`). An inert line (item 1), lazy or not, in a blockquote or elsewhere, is never `W_MALFORMED_METADATA`. A line gets at most one `W_MALFORMED_METADATA`.
- `W_DUPLICATE_METADATA_KEY`: a valid F7 line that sets nothing because its node already has its key (item 5), at that line.

Both are warnings (S5 [compiler-linter-split]); neither is ever a `check` finding.

Tests a metadata block that shares a paragraph with an F6 edge line and repeats a key: the edge stands, the first value is kept, and the repeat is `W_DUPLICATE_METADATA_KEY` (S18 [metadata-grammar] items 1 and 5).

```markdown
**Claim (A):** a.

**Decision (D):** d.

> [meta: status] proposed
> [edge: supports] -> @claim:a
> [meta: status] accepted
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "proposed"}, "line": 3}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "lint": ["W_DUPLICATE_METADATA_KEY"]
}
```

---

## 4. AST Containment, Buffering, and ScopeStack Algorithm

### 4.1 **S8 [`scope-stack`]** Architecture

To infer structural hierarchy between non-nested CommonMark AST siblings, the walker uses a `ScopeStack`. To ensure the Explicit Supersession Rule (S9 [supersession]) works correctly, containment edges are not emitted eagerly on block entry. Instead, candidate edges are buffered and evaluated at document end, once every citation in the document is known. Leaving a paragraph or a heading closes no scope. Outside a list, a `SECTION_LEAD` frame outlives its paragraph until a later declaration or heading closes it, and a heading's scope runs until a later heading of its level or above (no more `#` marks) outside a list closes it (§4.2, *SECTION_LEAD Lifecycle*). Inside a list, a declaration in an item (the item's own, or a later paragraph or typed heading in it) closes no lead or heading opened outside the list, and a heading in a list item closes no heading's scope: heading levels carry no scope in a list (§4.2 list-item rule 2). An untyped heading in a list item hides every open lead and list item, and every typed heading declared in a list item, until that item closes (EC2 [nested-typed-citation]): of the frames open before the heading, only a typed heading outside any list still encloses what follows, and a declaration after the heading in that item encloses what follows it as usual. A lead declared in a list item closes at the next declaration in that item itself (a later paragraph or typed heading in it, not a declaration in a list nested in the item) or when the item closes. Closing a list or a list item closes every frame opened inside it (§4.2 list-item rules 1 and 3). A header in a blockquote paragraph declares a node (F1 [node-declaration]) with the parent a plain paragraph would have at that place: at top level the node of the enclosing typed heading, or none; in a list item the item's node. Nothing is committed before document end.

```mermaid
flowchart TD
    A["AST Traversal Events"] --> B["on_enter_*"]
    A --> C["on_citation"]
    B --> D["Push Scope to ScopeStack"]
    B --> E["Register Candidate Containment"]
    C --> F["Record Explicit Edge\n(F5 [typed-citation] / F6 [cross-boundary-edge])"]
    E --> G["on_document_end →\nSupersession Check\n(Discard if explicit\npair exists either dir)"]
    F --> G
    G --> H["Emit Edge to Graph Model"]
```

An untyped paragraph between a declaration and its list does not close the SECTION_LEAD frame (S8 [scope-stack]; §4.1 "Leaving a paragraph ... closes no scope"; §4.2 SECTION_LEAD Lifecycle).

```markdown
**Claim (A):** a.

Some explanation.

- **Evidence (E):** e.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@evidence:e": {"type": "Evidence", "topic": "E", "parent": "@claim:a", "line": 5}
  },
  "edges": [
    ["@claim:a", "@evidence:e", "supported_by"]
  ]
}
```

### 4.2 State Machine Implementation (illustrative)

*The code below is illustrative. Names differ in the implementation (`_ScopeStack`, `_StackFrame`, `_Candidate`; `_ScopeStack.on_document_end` commits the candidates itself). The normative rules are S8 [scope-stack], the list-item rules after the block, and S9 [supersession].*

```python
from dataclasses import dataclass, field
from typing import Optional, List, Set, Tuple, Dict, Any

@dataclass
class StackFrame:
    node_id: str
    scope_type: str       # 'HEADING', 'SECTION_LEAD', or 'LIST_ITEM'
    heading_level: Optional[int] = None
    list_depth: Optional[int] = None

@dataclass
class CandidateContainment:
    parent_id: str
    child_id: str
    relation: str
    provenance: Dict[str, Any]

class ScopeStack:
    def __init__(self):
        self.stack: List[StackFrame] = []

        # Candidate buffering and explicit pair tracking
        self.pending_candidates: List[CandidateContainment] = []
        self.explicit_pairs: Set[Tuple[str, str]] = set()
        self.node_parents: Dict[str, str] = {}  # child_id -> parent_id

    def current_parent(self) -> Optional[str]:
        return self.stack[-1].node_id if self.stack else None

    def current_source_node(self) -> Optional[str]:
        """Resolves source for typed citations and F6 [cross-boundary-edge] blocks.

        The source is the nearest enclosing node (EC2 [nested-typed-citation]).
        There is no fallback to the last declared node: with no open frame the
        source is None and the citation is E_ORPHAN_EDGE (EC1 [root-level-citation]).
        """
        return self.current_parent()

    def record_explicit_edge(self, source: str, target: str):
        """Records an explicit typed citation to suppress reciprocal containment."""
        self.explicit_pairs.add((source, target))
        self.explicit_pairs.add((target, source))

    def on_heading(self, level: int, node_id: Optional[str],
                   default_rel: str, prov: Dict[str, Any]) -> None:
        # Close the scopes this heading ends. No candidate is committed here:
        # S9 [supersession] checks supersession once every citation is known.
        while self.stack:
            top = self.stack[-1]
            if top.scope_type == 'HEADING' and top.heading_level >= level:
                self.stack.pop()
            elif top.scope_type in ('SECTION_LEAD', 'LIST_ITEM'):
                self.stack.pop()
            else:
                break

        parent = self.current_parent()
        if node_id:
            self.stack.append(StackFrame(node_id, 'HEADING', heading_level=level))
            if parent:
                self.node_parents[node_id] = parent
                self.pending_candidates.append(
                    CandidateContainment(parent, node_id, default_rel, prov))
        # An untyped heading declares no node. Closing the scopes it ends is
        # all it does: a later citation takes its source only from a node that
        # still encloses it (EC2 [nested-typed-citation]). An untyped heading
        # inside a list item cuts scope until that item closes (EC2): of the
        # frames open before it, only a typed heading outside any list still
        # encloses what follows.
        # This sketch does not model it.

    def on_paragraph_node(self, node_id: str, default_rel: str,
                          prov: Dict[str, Any],
                          list_depth: Optional[int] = None) -> None:
        # list_depth: depth of the enclosing list item, None outside lists.
        if list_depth is None:
            # Close preceding paragraph/list scopes under this heading
            while self.stack and self.stack[-1].scope_type in ('SECTION_LEAD', 'LIST_ITEM'):
                self.stack.pop()
        else:
            # Inside a list item: close only the item's previous lead paragraph.
            # The item's own frame and its ancestors stay open. Candidates are
            # committed at document end, like every other candidate.
            while (self.stack and self.stack[-1].scope_type == 'SECTION_LEAD'
                   and self.stack[-1].list_depth == list_depth):
                self.stack.pop()

        parent = self.current_parent()
        self.stack.append(StackFrame(node_id, 'SECTION_LEAD', list_depth=list_depth))
        if parent:
            self.node_parents[node_id] = parent
            self.pending_candidates.append(
                CandidateContainment(parent, node_id, default_rel, prov))

    # -----------------------------------------------------------------------
    # SECTION_LEAD Lifecycle:
    # A SECTION_LEAD frame persists across all untyped sibling paragraphs.
    # It is closed only by:
    #   1. A subsequent declaration paragraph (on_paragraph_node); inside a
    #      list item, only a declaration paragraph or typed heading in the
    #      item that declared the lead itself, not one in a list nested in
    #      that item (list-item rules 2 and 3)
    #   2. Outside a list, any heading, typed or untyped, of any level
    #      (on_heading). Inside a list item a heading does not reach
    #      on_heading and closes no lead opened outside the list (list-item
    #      rule 2); an untyped heading there hides it until the item closes
    #      (EC2)
    #   3. End of document (on_document_end)
    #   4. If declared inside a list item: the end of that item or list
    # Untyped explanatory paragraphs between a node declaration and its
    # supporting list do NOT break the parent-child relationship.
    # -----------------------------------------------------------------------

    def on_enter_list_item(self, depth: int, node_id: Optional[str],
                           default_rel: str, prov: Dict[str, Any]):
        # Pop frames opened at or deeper than this depth (items and the
        # lead paragraphs declared inside them)
        while (self.stack and self.stack[-1].list_depth is not None
               and self.stack[-1].list_depth >= depth):
            self.stack.pop()

        parent = self.current_parent()
        if node_id:
            self.stack.append(StackFrame(node_id, 'LIST_ITEM', list_depth=depth))
            if parent:
                self.node_parents[node_id] = parent
                # Buffer candidate; do NOT emit immediately
                self.pending_candidates.append(
                    CandidateContainment(parent, node_id, default_rel, prov))

    def on_exit_list_item(self, depth: int) -> None:
        """Closes the item's frames. Its candidates wait for document end."""
        self.on_exit_list(depth)

    def on_exit_list(self, depth: int):
        # Close only the frames opened inside the list being exited. The
        # enclosing item's frame stays open for its later siblings.
        while (self.stack and self.stack[-1].list_depth is not None
               and self.stack[-1].list_depth >= depth):
            self.stack.pop()

    def on_cross_edge_block(self) -> Optional[str]:
        """Resolves source for F6 [cross-boundary-edge]. Does not modify stack state."""
        return self.current_source_node()

    def on_document_end(self) -> List[Dict[str, Any]]:
        """Called after the final AST token. Flushes all remaining candidates."""
        return self._flush_all_candidates()

    def _flush_all_candidates(self) -> List[Dict[str, Any]]:
        emitted = []
        for cand in self.pending_candidates:
            if (cand.parent_id, cand.child_id) not in self.explicit_pairs:
                emitted.append({
                    "source": cand.parent_id,
                    "target": cand.child_id,
                    "relation": cand.relation,
                    "provenance": cand.provenance,
                })
        self.pending_candidates = []
        return emitted
```

The walker calls `on_document_end()` once, after processing the final AST token. It is the only point where buffered candidates are committed: a citation later in the document can still supersede an earlier candidate (S9 [supersession]).

**List-item scope.** These rules are normative and take precedence over the code wherever the two differ:

1. **Closing a list** closes only the frames opened inside it. The enclosing item's node stays the parent of the item's later siblings and content.
2. **A heading that is a list item's first block** is that item's declaration. The walker calls `on_enter_list_item(depth, node_id, ...)` instead of `on_heading`, so `- ## **Claim (X):** x.` is scoped exactly like `- **Claim (X):** x.`. Heading levels carry no scope inside a list: any other typed heading inside a list item is handled like a declaration paragraph in that item (rule 3). An untyped heading inside a list item declares nothing: until that item closes, it cuts every frame open before it but a typed heading outside any list (EC2).
3. **A declaration paragraph inside a list item** is a child of the nearest enclosing declared node: the item's node, or for an undeclared item the nearest declared ancestor; after an untyped heading in the item, see EC2. Consecutive declaration paragraphs in the same item are siblings (the walkthrough in section 4.3, applied within the item), and a nested list after such a paragraph attaches to it. Frames opened inside an item close with the item.

---

### 4.3 Sibling Paragraph Scoping Walkthrough

```markdown
## **Goal (Latency):** System response must remain under 200ms.

**Decision (A):** Cache query responses in memory.

**Claim (B):** Cache eviction overhead is negligible.

* **Risk (C):** Memory exhaustion under burst traffic.
```

1. **`## **Goal (Latency):**`**
   - Stack: `[ Frame(Goal, HEADING, level=2) ]`

2. **`**Decision (A):**`**
   - Parent from stack: `@goal:latency`. `node_parents["@decision:a"] = "@goal:latency"`.
   - Candidate buffered: `@goal:latency --(realized_by)--> @decision:a` (the relation comes from the S13 [containment-precedence] rules for Goal → Decision).
   - Stack: `[ Frame(Goal, HEADING), Frame(Decision A, SECTION_LEAD) ]`

3. **`**Claim (B):**`**
   - Pops `Frame(Decision A)`. The candidate for Decision A stays buffered until document end.
   - Parent from stack: `@goal:latency`. `node_parents["@claim:b"] = "@goal:latency"`.
   - Candidate buffered: `@goal:latency --(supported_by)--> @claim:b`. The relation is resolved after the pop, from the parent the node really gets.
   - Stack: `[ Frame(Goal, HEADING), Frame(Claim B, SECTION_LEAD) ]`

4. **`* **Risk (C):**`**
   - Parent from stack: `Claim B` (`SECTION_LEAD`).
   - `node_parents["@risk:c"] = "@claim:b"`.
   - Candidate buffered: `@claim:b --(contains)--> @risk:c`.
   - Stack: `[ Frame(Goal), Frame(Claim B), Frame(Risk C, LIST_ITEM) ]`

**Takeaway:** Sibling paragraphs under a heading share that heading as their structural parent. Each declared paragraph updates `SECTION_LEAD`, so subsequent lists attach structurally to the immediately preceding paragraph node. A `SECTION_LEAD` frame persists until explicitly replaced — untyped explanatory paragraphs between a node declaration and its supporting list do not break the parent-child relationship. A F6 [cross-boundary-edge] cross-boundary edge placed after an *untyped* heading (`# Appendix`) has no source node and is reported as `E_ORPHAN_EDGE` (EC1 [root-level-citation]): the untyped heading closes the `Goal` frame and every lead and item under it, and a citation's source is only ever the nearest enclosing node (EC2 [nested-typed-citation]), never the last node declared before it.

---

### 4.4 **S9 [`supersession`]** The Explicit Supersession Rule

> **Rule:** An implicit containment edge candidate between parent P and child C MUST be committed if and only if **no explicit edge** (in either direction: P → C or C → P) exists between P and C across all parsed citations (F5 [typed-citation] and F6 [cross-boundary-edge]).

- If child C cites parent P with `[-> @P (threatens)]`, the candidate P → C is discarded when candidates are committed at document end (`on_document_end()`).
- If child C contains no explicit citation to parent P, the candidate P → C is committed.
- **Guarantee:** 2-cycles (P ↔ C) are impossible by construction.

> **Scope boundary:** The Explicit Supersession Rule is a local, single-hop check only — it prevents a direct 2-cycle between an adjacent parent and child pair. Multi-hop cycles (e.g., P → A → B → P across three or more nodes) are not prevented here; they are detected by `prosedag check` (Tarjan SCC on causal edges).

A child that cites its parent with a typed citation discards the containment candidate parent -> child; only the explicit edge remains (S9 [supersession], first bullet).

```markdown
**Decision (Engine) [@DEC-01]:** Use LMDB.

- **Risk (Map):** Growth [-> @DEC-01 (threatens)].
```

```json expected
{
  "nodes": {
    "@decision:engine": {"type": "Decision", "topic": "Engine", "aliases": ["@DEC-01"], "line": 1},
    "@risk:map": {"type": "Risk", "topic": "Map", "parent": "@decision:engine", "line": 3}
  },
  "edges": [
    ["@risk:map", "@decision:engine", "threatens"]
  ],
  "refs": {
    "@decision:engine": [[3, "@risk:map"]]
  }
}
```

---

### 4.5 **S10 [`hierarchy-dag-separation`]** Structural Hierarchy vs. Causal DAG Separation

Two separate outputs are maintained:

1. **Semantic DAG (`graph.edges`):** Contains causal and dependency edges (`threatens`, `supports`, `satisfies`, `depends_on`), and the flow edges of any relation the config classes `flow`. Edge directions represent dependency orientation. The causal edges form a DAG; flow edges may form cycles (S17 [causal-acyclicity]). Containment edges suppressed by the supersession rule do not appear here.

2. **Structural Index (`Node.parent_id` & `Node.children_ids`):** Every node records its lexical container in `ScopeStack.node_parents`, populated automatically on node entry regardless of whether the containment edge was later superseded.

*Query examples:*
- Structural tree: `node.parent_id == "@decision:storage-engine-choice"` returns all 4 list items (including the 3 that cited back and had their containment edges suppressed).
- Causal dependencies: traverse incoming/outgoing edges in `graph.edges`.

`parent` (the structural index) is recorded for a child whose containment edge was suppressed, as well as for one whose edge was kept (S10 [hierarchy-dag-separation], item 2).

```markdown
**Decision (D) [@DEC-01]:** d.

- **Risk (R1):** a [-> @DEC-01 (threatens)].
- **Risk (R2):** b.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "aliases": ["@DEC-01"], "line": 1},
    "@risk:r1": {"type": "Risk", "topic": "R1", "parent": "@decision:d", "line": 3},
    "@risk:r2": {"type": "Risk", "topic": "R2", "parent": "@decision:d", "line": 4}
  },
  "edges": [
    ["@risk:r1", "@decision:d", "threatens"],
    ["@decision:d", "@risk:r2", "threatened_by"]
  ],
  "refs": {
    "@decision:d": [[3, "@risk:r1"]]
  }
}
```

### 4.6 **S20 [`indentation-guards`]** Indentation Guards (lint)

Whether a line declares a node, opens a heading or gives an edge, and which node contains it, follow CommonMark's block structure (F1 [node-declaration], S8 [scope-stack]), and that structure rests on indentation. A slip of a few columns can put a declaration or a heading inside a paragraph, where it declares nothing and closes no scope, put a declaration, a heading, a typed citation or an F6 or F7 line inside a code block, where it gives nothing, or move a block out of the list item it was written under. The parse does not change: such text means what CommonMark makes of it. `prosedag lint` reports the three slips below as warnings, so that none of them is silent.

**Shapes.** The guards look for text that would be structure at the start of a block. A line is read in this order:

1. **Markers.** Its leading spaces and tabs are dropped. Then any run of blockquote markers (`>`, with the one space or tab that may follow it) and list markers (`-`, `+`, `*`, or one to nine digits and `.` or `)`, each followed by at least one space or tab) is dropped, with the spaces and tabs after them. What is left is the line's *rest*.
2. **Declaration-shaped.** The line is *declaration-shaped* when its rest, without an ATX heading opener (one to six `#` and a space or tab) if it starts with one, read on its own as the text of a paragraph, declares a node under F1 [node-declaration] or F2 [qualified-declaration]: its first inline child is a `Strong` span that passes the S4 [header-grammar] pre-filter, delimiter check and payload match, and its type is in `config.types`. A qualifier the config does not list still counts, as it still declares a node (S12 [qualifier-policy]).
3. **Heading-shaped.** The line is *heading-shaped* when its rest starts with an ATX heading opener: one to six `#`, then a space, a tab or the end of the line. A typed heading's line (`## **Goal (G):** g.`) is declaration-shaped and heading-shaped; an untyped heading's line (`## Background`) is heading-shaped only.
4. **Citation-shaped.** The line is *citation-shaped* when its rest, read on its own as the text of a paragraph, holds a bracket that S6 [citation-grammar] reads as an arrow citation that gives at least one edge: a typed citation (F5 [typed-citation]), alone or in a compound bracket with untyped clauses, whether or not the config lists its relation. A bracket that would give no edge does not count: an untyped citation (F4 [untyped-citation]), a reference citation (F8 [ref-citation]), a malformed reference citation, an unclosed citation and a bracket that stays prose.
5. **Edge-shaped and metadata-shaped.** The line is *edge-shaped* when, without its leading spaces and tabs and without any run of `>` markers (each with the spaces and tabs after it), it matches the concrete regular expression of S7 [edge-block-grammar]: it is an F6 [cross-boundary-edge] line, with or without its `>`. It is *metadata-shaped* when, read the same way, it matches the concrete regular expression of S18 [metadata-grammar]: an F7 [metadata-line] line, with or without its `>`. A list marker is not dropped for these two shapes, as a line in a list item is no F6 or F7 line (S7 [edge-block-grammar]).

So, with the packaged config, `**Claim (B):** b.`, `- **Risk (R):** r.`, `> 2. **Claim (B):** b.` and `## **Goal (G):** g.` are declaration-shaped, and `**Note (B):** b.` (the type is not configured), `**Claim (B)** b.` (no colon), `` `**Claim (B):**` is literal `` (a code span comes first, FR6 [code-fence-isolation] rule 2) and `See **Claim (B):** b.` (text comes first) are not. `## Background` and `#` are heading-shaped, and `#hashtag` (no space after the `#`) and `####### x` (seven `#`) are not. `See [-> @claim:a (supports)].` and `See [-> @claim:a; @claim:b (refutes)].` are citation-shaped, and `See [-> @claim:a].`, `See [ref: @claim:a].` and `` `[-> @claim:a (supports)]` `` are not. `> [edge: supports] -> @claim:a` and `[edge: supports] -> @claim:a` are edge-shaped, `[meta: status] open` is metadata-shaped, and `- [edge: supports] -> @claim:a` (a list marker), `[edge: Supports] -> @claim:a` (no `RelationName`) and `[meta: status]` (no value) are neither. The line is read alone: a header or a citation that wraps onto the next line is not declaration- or citation-shaped. The type must be configured because each warning reports structure that its place lost: text whose type is not configured is prose wherever it stands (S5 [compiler-linter-split], compiler pass), so its place loses nothing, and the same line at the start of a block declares exactly the node this reading finds. Each warning names the shapes it looks for: item 1 looks for declaration-shaped and heading-shaped lines, item 3 for all five shapes.

**Columns and indentation.** Columns are counted from the start of the source line, from 0. A character takes one column, and a tab advances to the next multiple of 4 (CommonMark's tab stop of 4), wherever it stands on the line. A blockquote's `>` takes its own column and, when a space or a tab follows it, one column of that space or tab; of a tab it takes only the first column, and the tab's other columns stay whitespace. The column after them is the blockquote's *content column* on that line. A line is *blank* here when it holds nothing but spaces, tabs and `>` markers (a blank line of a blockquote is one). Indentation is counted in a *frame*: the top level, or a blockquote. A line's *indentation* in a frame is the column of its first character that is not a space, a tab or a `>` of the frame's blockquote or of a blockquote around it, less the frame's content column on that line (less 0 at the top level). A list item's frame is the innermost blockquote that holds the item, or the top level when none does. Its *marker indentation* M is the column of its list marker, less its frame's content column on the item's first line; this holds for a marker that is not the first on its line too, so in `- - a` the outer item has M 0 and the inner one M 2. Its *content indentation* C is M, plus the width of the marker, plus the columns of whitespace after the marker; when the item's first line holds only the marker, or five or more columns of whitespace follow it, C is M plus the width plus one (CommonMark's list item rule). `- a` has M 0 and C 2, `1. a` M 0 and C 3, `10. a` M 0 and C 4, and `-` followed by a tab and `a` M 0 and C 4 (the tab runs from column 1 to column 4). In a blockquote the columns are the same, counted from the line start: `> -` followed by a tab and `a` has M 0 and C 2 (the `-` stands at the content column 2, and the tab runs from column 3 to column 4), and `>` followed by a tab and `- a` has M 2 and C 4 (the `>` takes column 1 of the tab, and columns 2 and 3 are whitespace before the `-`). A block whose indentation in the item's frame is C or more continues the item; a block indented less than C is not in it. The one exception is an *empty item*, one whose first line holds only its marker and whose next line is blank: CommonMark lets a list item begin with at most one blank line, so an empty item ends at that blank line, and no later block is in it, at any indentation.

1. **`W_CONTINUATION_HEADER`.** A declaration-shaped or heading-shaped line that is a line of a paragraph other than its first. A paragraph's first line is the first line of CommonMark's `Paragraph` node: a link reference definition on the lines before it is no part of the paragraph, so the line right after one is a first line. A continuation line is paragraph continuation text in CommonMark: a soft-wrapped line, an indented one (four or more columns of indentation cannot start a code block inside a paragraph, nor can an ordered list that does not start at 1 interrupt one), or a lazy continuation line of a paragraph in a list item or a blockquote. A line's text here is the source line without what its containers take (the list items' indentation and the blockquote markers that CommonMark removes before it reads the paragraph). A line that starts inside an inline construct opened on an earlier line (a code span, a link's or an image's text or title, or an inline HTML tag or comment) is neither declaration-shaped nor heading-shaped: its text is part of that construct. The `Strong` span on a declaration-shaped line is not the first child of a block, so it declares no node (S4 [header-grammar], pre-filter), and a heading-shaped line opens no heading, so it closes no scope (S8 [scope-stack]): the line is part of the paragraph's body. The paragraph's first line is read as usual: in a blockquote or a list item, as anywhere, a header on it declares its node, and only the later lines draw the warning. The lines of a setext heading's text are read as a paragraph's lines. Lint reports the warning at the line, once per line. The message names the paragraph's first line and what the line lost. For a declaration-shaped line it quotes the `Strong` span and its terminal colon as written: `W_CONTINUATION_HEADER: '**Risk (R):**' continues the paragraph that starts on line 1, so it declares no node. Start a new block for it: a blank line before it, at the indentation of the block it belongs to.` For a line that is heading-shaped only, it quotes the rest from its first `#`, without trailing whitespace, and says that it is no heading: `W_CONTINUATION_HEADER: '## Background' continues the paragraph that starts on line 1, so it is no heading. Start a new block for it: a blank line before it, at the indentation of the block it belongs to.` When the paragraph is in a blockquote, the advice adds the blank line of a blockquote, with one `>` for each blockquote that holds the paragraph: `Start a new block for it: a blank line before it, at the indentation of the block it belongs to, or a line '>' before it to keep it in the blockquote.` (`'> >'` two blockquotes deep).
2. **`W_MISALIGNED_INDENT`.** A line L that starts a block: a list item, a blockquote, a paragraph's first line, a heading, a code block, an HTML block, a thematic break or any other block CommonMark starts on it. A paragraph's other lines (soft-wrapped, indented or lazy), a blank line, a line inside a code block or an HTML block and a frontmatter line (S14 [immutable-syntax]) start no block. Lint reports `W_MISALIGNED_INDENT` at L when a list item, any one, an enclosing item included, meets all of these, with X the indentation of L in the item's frame:
   - the item holds the last non-blank line before L but does not hold L;
   - every blockquote that holds the item also holds L;
   - M < X < C, or, for an empty item, M < X.

   CommonMark puts such a block outside the item, though it is indented past the item's marker: a list item becomes a sibling of the item, or starts a list of its own after the item's list, and any other block ends the item's list and follows it. So the block's nodes are not children of the item's node, and an F6 [cross-boundary-edge] or F7 [metadata-line] line in it does not take the item's node (S8 [scope-stack]). An item in a blockquote that does not hold L is not counted: L is outside that blockquote, so the item's columns say nothing about L. Of the items that hold the line before L, the ranges M to C of nested items do not overlap, and an empty item holds no other, so a line draws at most one such warning. The message gives the indentations, counted in the item's frame, the item's line and the indentation the line should start at, C to put it in the item and M (or less) to end the item: `W_MISALIGNED_INDENT: indented 2 columns, between the marker (0) and the content (3) of the list item on line 1, so this block is not in that item. Indent it 3 columns to put it in the item, or 0 to end the item.` For an empty item it says that the item ends at the blank line after its marker: `W_MISALIGNED_INDENT: indented 2 columns, past the marker (0) of the list item on line 3, which holds only its marker and ends at the blank line after it, so this block is not in that item. Remove the blank lines between them to put it in the item, or indent it 0 to end the item.`
3. **`W_INDENTED_CODE_HEADER`.** A line of an indented code block (CommonMark's `IndentedCodeBlock`: lines indented four or more columns past their container's content, not inside a paragraph) that is declaration-shaped, heading-shaped, citation-shaped, edge-shaped or metadata-shaped. The line's text is the line of the code block's content (without the four columns that open the code block). The code block is never parsed (FR6 [code-fence-isolation] rule 1): the line declares nothing, opens no heading, and gives no edge, ref or metadata, with the warning or without it. Lint reads the block's content for this warning only, and reports it at each such line, once per line, whatever shapes the line has. Prose, an untyped citation and a reference citation in code draw nothing: no warning and no hint. A line of code that starts with `#` and a space, such as a shell or Python comment, is heading-shaped: put such code in a fenced block. A fenced code block's content is never read: fenced code is exempt, as fencing is always deliberate. The message quotes what the line holds and says what it lost. On a line with several shapes it names the first of these: a declaration (the `Strong` span and its terminal colon, as written; `so it declares no node`), a heading (the rest from its first `#`, without trailing whitespace; `so it is no heading`), an F6 line (the line without its leading and trailing whitespace; `so it gives no edge`), an F7 line (the same; `so it sets no metadata`), a typed citation (the first such bracket on the line, as written; `so it gives no edge`). `W_INDENTED_CODE_HEADER: '**Risk (R):**' is in an indented code block, so it declares no node. Remove the indentation that makes it code, or put the code in a fenced block.` and `W_INDENTED_CODE_HEADER: '[-> @claim:a (supports)]' is in an indented code block, so it gives no edge. Remove the indentation that makes it code, or put the code in a fenced block.`

**Nothing else.** The three codes are lint warnings (S5 [compiler-linter-split]). They change no node, edge, ref or metadata, give no `check` finding, and are reported beside any other warning or hint on the same line. The first line of an indented code block starts a block, so it can draw both `W_MISALIGNED_INDENT` and `W_INDENTED_CODE_HEADER`; its other lines start no block and can draw only the second. Like every `W_` code they are non-blocking (exit code 0) and count against nothing but `--strict-lint`.

Tests `W_CONTINUATION_HEADER`: a list item indented four columns right after a paragraph line does not interrupt the paragraph, so its label continues the lead's body and declares no node (S20 [indentation-guards] item 1).

```markdown
**Decision (D):** d.
    - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests `W_MISALIGNED_INDENT`: under `1.` the content starts at column 3, so a bullet indented 2 columns is not in the item. It starts a list of its own after the ordered list, and its node is a child of the section lead, not of the decision (S20 [indentation-guards] item 2; S8 [scope-stack]).

```markdown
**Goal (G):** g.

1. **Decision (D):** d.
  - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@goal:g", "line": 4}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@goal:g", "@risk:r", "contains"]
  ],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests `W_INDENTED_CODE_HEADER`: a list item indented four columns after a blank line is an indented code block, so it declares nothing, and lint reports its label (S20 [indentation-guards] item 3; FR6 [code-fence-isolation] rule 1).

```markdown
**Decision (D):** d.

    - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

---

## 5. **S11 [`config-contract`]** Configuration Contract

An example config (`graph_config.json`). It is not the packaged default config, which is `prosedag/parsers/graph_config.json`:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "types": [
    "Goal",
    "Claim",
    "Decision",
    "Risk",
    "Constraint",
    "Evidence",
    "Requirement",
    "Question",
    "Sub-question"
  ],
  "qualifiers": {
    "Sub-question": ["Empirical", "Formal", "Conceptual"]
  },
  "relations": [
    "supports",
    "refutes",
    "depends_on",
    "implements",
    "mitigates",
    "threatens",
    "satisfies",
    "resolves",
    "qualifies",
    "contains",
    "next_state"
  ],
  "relation_classes": {
    "next_state": "flow"
  },
  "metadata": {
    "*": {"owner": {}},
    "Decision": {"status": {"values": ["proposed", "accepted", "superseded"]}},
    "Risk": {"review_by": {"kind": "date"}}
  },
  "containment_defaults": [
    { "parent": "Goal",     "child": "Decision",   "relation": "realized_by" },
    { "parent": "Goal",     "child": "Claim",      "relation": "supported_by" },
    { "parent": "Decision", "child": "Risk",       "relation": "threatened_by" },
    { "parent": "Decision", "child": "Evidence",   "relation": "supported_by" },
    { "parent": "Decision", "child": "Constraint", "relation": "constrained_by" },
    { "parent": "Claim",    "child": "Evidence",   "relation": "supported_by" },
    { "parent": "*",        "child": "*",          "relation": "contains" }
  ]
}
```

A key that a config file or dict omits takes its value from the packaged config, `prosedag/parsers/graph_config.json`, except `relations`, which stays open when omitted (below). Under `qualifiers`, each type the config lists replaces that type's list in the packaged config, and the packaged lists of the other types are kept. `metadata` merges the same way, per type. Any other key the config sets replaces the packaged value as a whole: a config that sets `types`, `relations` or `containment_defaults` keeps none of the packaged entries of that key. With no config file, the packaged config applies as it is. Type, qualifier and relation names are compared exactly, case included: `[empirical]` is not `Empirical`, and a `containment_defaults` rule for `goal` does not match `Goal`.

For `prosedag lint`, `relations` is the relation vocabulary: a typed citation (F5 [typed-citation]) or F6 [cross-boundary-edge] edge whose relation is neither in `relations` nor a relation of the `containment_defaults` in effect (the config's own, or the packaged list when the config omits the key) is reported as `W_UNKNOWN_RELATION` (advisory, S5 [compiler-linter-split]). A config that omits `relations` has an open vocabulary, and no relation is checked; with no config, the packaged default list applies (§7.1).

`relation_classes` maps a relation name to its class, `causal` or `flow` (S17 [causal-acyclicity]); its values MUST be one of these two strings, case included. A relation it does not name is `causal`, whether or not `relations` lists it, and a containment relation is classed like any other. The packaged config has no `relation_classes`, so with no config, or with a config that omits the key, every relation is `causal`. A config that sets the key replaces the packaged value as a whole, like any other key. Its names are not checked against `relations`: a name that matches no relation classes nothing, so a misspelt name leaves its relation `causal`. `relation_classes` is not part of the relation vocabulary: when the vocabulary is checked, a typed citation or F6 [cross-boundary-edge] edge whose relation `relation_classes` names but `relations` does not list is still `W_UNKNOWN_RELATION`.

`metadata` is the metadata schema (S19 [metadata-policy]). It maps a type name, or `"*"` for every type, to an object that maps a metadata key (S18 [metadata-grammar]) to a value spec. A value spec is an object of one of three shapes: `{}`, any value; `{"values": [...]}`, a list of strings, one of which the value must equal exactly, case included; or `{"kind": k}`, with `k` one of `"string"`, `"integer"`, `"number"`, `"boolean"` and `"date"`. A `metadata` value MUST be an object of objects of such specs: a spec with any other member, or with both `values` and `kind`, is malformed, as is a `kind` outside the five. The packaged config has no `metadata`, so with no config, or with a config that omits the key, no metadata is checked. Under `metadata`, each type the config lists, `"*"` included, replaces that type's map in the packaged config. Type names and keys are not checked against `types` or against the `MetaKey` grammar: an entry for a type that is not configured, or a key no metadata line can write, is never used. `metadata` changes no graph: it only decides what `lint` and `check --strict-metadata` report.

A config `types` list replaces the packaged type list, so `Claim` is no longer a type and stays prose (S11 [config-contract]: a key the config sets replaces the packaged value as a whole; S5 [compiler-linter-split], compiler pass).

```markdown
**Hypothesis (Cache Helps):** Caching reduces load.

**Claim (Ignored):** Not a configured type.
```

```json config
{"types": ["Hypothesis"]}
```

```json expected
{
  "nodes": {
    "@hypothesis:cache-helps": {"type": "Hypothesis", "topic": "Cache Helps", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

### 5.1 **S12 [`qualifier-policy`]** Qualifier Validation Policy

If an author uses an unlisted qualifier (e.g., `**Sub-question [Speculative] (Topic):**`):

1. `prosedag lint` emits an advisory warning (S5 [compiler-linter-split]): `W_UNKNOWN_QUALIFIER: Qualifier 'Speculative' is not configured for type 'Sub-question'`.
2. The node is added to the graph; the qualifier is stored verbatim in `Node.qualifier`.
3. `prosedag check --strict-qualifiers` reports each unlisted qualifier as an `E_UNKNOWN_QUALIFIER` finding (exit code 1); nothing halts, and the graph is the same as without the flag. Without the flag `check` does not test qualifiers, preserving incremental adoption.

A qualifier is checked only for a type that has a `qualifiers` entry in the config in use: a type with none accepts any qualifier, with no warning.

An unlisted qualifier warns but the node is added and the qualifier is stored verbatim; it is not part of the ID (S12 [qualifier-policy], items 1 and 2; S2 [id-invariance]).

```markdown
**Sub-question [Zzz] (Hit Rate):** What is it?
```

```json expected
{
  "nodes": {
    "@sub-question:hit-rate": {"type": "Sub-question", "topic": "Hit Rate", "qualifier": "Zzz", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_UNKNOWN_QUALIFIER"]
}
```

### 5.2 **S13 [`containment-precedence`]** Precedence Rules for Containment Defaults

1. **Specific Match:** `parent == parent.type` AND `child == child.type` (Priority 1).
2. **Child Wildcard:** `parent == parent.type` AND `child == "*"` (Priority 2).
3. **Parent Wildcard:** `parent == "*"` AND `child == child.type` (Priority 3).
4. **Global Fallback:** `parent == "*"` AND `child == "*"` (Priority 4).

When several rules of the same priority match, the first in the list wins. A nesting that no rule matches gets the relation `contains`.

Plain case: the packaged specific rule Goal -> Decision gives `realized_by` (S13 [containment-precedence], priority 1; F3 [containment-edge]).

```markdown
## **Goal (G):** g.

**Decision (D):** d.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"]
  ]
}
```

### 5.3 **S14 [`immutable-syntax`]** Immutable Syntax Invariants (Non-Configurable)

Configuration cannot alter:
- The token trigger delimiters (`**Type (Topic):**`, `[-> ...]`, `[ref: ...]`, `> [edge: rel] -> target`, `> [meta: key] value`).
- The slugification and ID normalisation algorithm.
- Exclusion of fenced code blocks and YAML frontmatter from graph extraction.
- The distinction between soft citations (untyped reference index) and hard graph edges (typed dependencies).

A config key the tool does not read is ignored, with no diagnostic. YAML frontmatter is skipped without being parsed, so invalid YAML is no error; its lines still count for `line` (S15 [data-model]). Frontmatter opens when line 1 holds `---` alone (whitespace around it allowed), and closes at the next line that holds `---` alone, at any indentation; `...` does not close it. With no closing line there is no frontmatter, and the document is read from line 1 as Markdown. These are the document's lines as `line` counts them (S15 [data-model]): a line ends at a line feed, a carriage return or both, never at a form feed or another separator. One U+FEFF that starts the file is an encoding signature (a UTF-8 byte-order mark): it is removed before the document is parsed or linted, so line 1, frontmatter and line numbers read as in the file without it; U+FEFF anywhere else, a second leading one included, is content.

Config keys cannot alter the delimiters or the slug algorithm, and a config key the tool does not read is ignored: the fictional keys below change nothing, the `**Type (Topic):**` header still declares a node with the standard ID, and the `[[Claim (Other)]]` form is plain prose (S14 [immutable-syntax], bullets 1 and 2 and the paragraph after the list).

```markdown
**Claim (Latency & Throughput Targets):** a.

[[Claim (Other)]]: b.
```

```json config
{
  "types": ["Claim"],
  "trigger_delimiters": {"open": "[[", "close": "]]"},
  "slug_max_length": 8,
  "slug_separator": "_"
}
```

```json expected
{
  "nodes": {
    "@claim:latency-throughput-targets": {"type": "Claim", "topic": "Latency & Throughput Targets", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

### 5.4 **S19 [`metadata-policy`]** Metadata Validation Policy

The config's `metadata` (S11 [config-contract]) is a schema for the metadata that F7 [metadata-line] lines set (S18 [metadata-grammar]).

1. **A node's schema.** A node's allowed keys are the keys of the `metadata` entry for its type and of the entry for `"*"`. A key that both name takes its value spec from its type's entry. A node whose type has no entry, when there is no `"*"` entry either, has no schema: any key and any value is accepted, with no warning. An entry that is an empty object allows no key.
2. **Unknown key.** A key of a node with a schema that is not an allowed key: `prosedag lint` reports `W_UNKNOWN_METADATA_KEY` at the line that set it.
3. **Invalid value.** A value of an allowed key that its value spec rejects: `prosedag lint` reports `W_INVALID_METADATA_VALUE` at the line that set it. A spec of `{}` or `{"kind": "string"}` accepts any value. `values` accepts a value equal to one of its strings. Each other `kind` accepts a value that matches the whole pattern below, ASCII only:
   - `integer`: `-?(0|[1-9][0-9]*)`, as a JSON integer: `7`, `-12`; not `007`, `+7` or `7.0`.
   - `number`: `-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?`, as a JSON number: `0.5`, `-3`, `1e6`; not `.5` or `1.`.
   - `boolean`: `true` or `false`, lowercase.
   - `date`: `[0-9]{4}-[0-9]{2}-[0-9]{2}` naming a day of the Gregorian calendar, with a year from `0001` to `9999`: `2026-02-28`; not `2026-02-30`, `2026-2-28` or `0000-01-01`.
4. **What is checked.** The checks read the node's metadata as set: the first value of each key. A line that set nothing (S18 [metadata-grammar] item 5) is only `W_DUPLICATE_METADATA_KEY`.
5. **Nothing is dropped.** A node with an unknown key or an invalid value is in the graph like any other, and its metadata holds the key and the value as written.
6. **Strict check.** `prosedag check --strict-metadata` reports each unknown key as an `E_UNKNOWN_METADATA_KEY` finding and each invalid value as an `E_INVALID_METADATA_VALUE` finding, one per node and key (exit code 1); the graph is the same as without the flag. Without the flag `check` does not test metadata, preserving incremental adoption.

Tests a schema for one type and for `"*"`: the allowed value and the `"*"` key pass, a value outside `values` and a key outside the schema are warned, a node whose type has no entry is still checked against `"*"`, and the graph keeps every key and value (S19 [metadata-policy] items 1, 2, 3 and 5).

```markdown
**Decision (D):** d.

> [meta: status] accepted
> [meta: owner] storage-team

**Decision (E):** e.

> [meta: status] maybe
> [meta: priority] high

**Claim (C):** c.

> [meta: team] core
```

```json config
{
  "metadata": {
    "*": {"owner": {}},
    "Decision": {"status": {"values": ["proposed", "accepted"]}}
  }
}
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "accepted", "owner": "storage-team"}, "line": 1},
    "@decision:e": {"type": "Decision", "topic": "E", "metadata": {"status": "maybe", "priority": "high"}, "line": 6},
    "@claim:c": {"type": "Claim", "topic": "C", "metadata": {"team": "core"}, "line": 11}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_INVALID_METADATA_VALUE", "W_UNKNOWN_METADATA_KEY", "W_UNKNOWN_METADATA_KEY"]
}
```

---

## 6. Graph Data Model

### 6.1 **S15 [`data-model`]** Data Types

*This section describes the implemented model. Fields marked **planned** are not emitted yet (roadmap Phase 4, SARIF output needs edge line numbers). The provenance objects in the X2 [workspace-example] graph output illustrate the planned shape.*

```typescript
interface Node {            // GraphIR: id in `nodes`, the rest in `attrs[id]` (NodeAttr)
  id: string;               // "@decision:raft-consensus" — Pure Semantic ID
  type: string;             // "Decision"
  topic: string;            // "Raft Consensus Layer": the topic text as written, trimmed
  lead_sentence: string;    // declaration body text
  qualifier?: string;       // "Formal"
  aliases: string[];        // ["@DEC-01", "@oq:legacy-truncated-slug"]
  parent_id?: string;       // Lexical container ID (Structural Index; null if root)
  children_ids: string[];   // Lexical children IDs (Structural Index)
  metadata: Record<string, string>;  // {"status": "accepted"}: F7 lines, first value per key (S18)
  line: number;             // line on which the header text starts (1-based)
  source_file: string;      // "services/ingest.md" (workspace mode)
  // planned: provenance { file, line_start, line_end } replacing line / source_file
}

type Edge = [
  source: string,           // "@decision:raft-consensus"
  target: string,           // "@requirement:audit-trail"
  relation: string,         // "implements"
];
// planned: Edge gains provenance { file, line }

cross_edges?: Edge[];       // GraphIR: the subset of `edges` written as F6 blocks, as written

refs: Record<string, [line: number, source: string][]>;  // citation index: target -> sites
```

`cross_edges` is optional. It is used only to word the EC1 [`root-level-citation`] message: an orphan edge listed there is reported as `Cross-boundary edge`, any other as `Typed edge`. A parser that leaves it empty gets `Typed edge` for every orphan edge.

**Edges are a set.** After alias and file-qualifier binding, `edges` holds each `(source, target, relation)` triple once, in single-file and in workspace mode, so an alias citation and a canonical citation of the same target give one edge. An orphan edge (EC1 [root-level-citation]) has no source node; it is in `edges` and counts as an edge of its target.

**Metadata.** `metadata` maps each key that an F7 [metadata-line] line set on the node to its value, as written (S18 [metadata-grammar]); a node with no metadata line has `{}`. Values are strings: a config `kind` (S19 [metadata-policy]) checks a value and never converts it. Keys have no order.

**Topic.** `topic` is the header's topic text as written, trimmed at both ends: inner spaces are kept, and NFKC applies only to the slug (S1 [canonical-id]).

**Refs are not a set.** `refs` is the citation index. It maps each cited target, as bound (a canonical ID, EC5 [alias-citation]; a target that binds to no node as written, S6 [citation-grammar]), to its sites `[line, source]`. Each target of an F4 [untyped-citation], F5 [typed-citation] or F8 [ref-citation] citation adds one site, duplicates included: two `[-> @claim:a]` on one line give two sites, and so do `[ref: @claim:a, @claim:a]`. An F6 [cross-boundary-edge] edge adds none. A site's line is the source line that holds the citation's opener (its arrow, `[->` or `[→`, or its `[ref:`), also when the citation wraps, and also when a code span or another inert part before it on that line starts on an earlier line; its source is the citing node, or none for a citation outside every node (EC1 [root-level-citation]).

`children_ids` is computed at parse completion by inverting `ScopeStack.node_parents`: for each node N, `children_ids` is the list of all nodes C where `node_parents[C] == N.id`. This index is always populated from structural scope regardless of whether the containment edge was suppressed.

A node carries type, topic, qualifier, aliases, parent and 1-based declaration line (S15 [data-model], the `Node` interface); the root-level node has no parent. A node with no edge is an `E_ORPHAN_NODE` (§7, diagnostic reporting).

```markdown
Some prose.

**Sub-question [Formal] (Log Model) [@OQ-1]:** Body.
```

```json expected
{
  "nodes": {
    "@sub-question:log-model": {"type": "Sub-question", "topic": "Log Model", "qualifier": "Formal", "aliases": ["@OQ-1"], "line": 3}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

### 6.2 **S16 [`path-provenance`]** File Paths as Provenance, Not Identity

File paths MUST appear only in provenance fields (currently `Node.source_file`, S15 [data-model]), never in node IDs or edge sources/targets. Moving or renaming a file in a workspace does not change any ID or invalidate any citation. Provenance is used only for error reporting and workspace validation. Two places show a path that names no node: where a source node is missing (EC1 [root-level-citation]), the CLI writes the label `<file>:root`, which is not an ID; and the ref of a file-qualified citation that binds to no node keeps the target as written, file included (EC6 [file-qualified-citation]).

File paths appear only in provenance; an F6 [cross-boundary-edge] edge whose target is file-qualified yields an edge with canonical IDs only (S16 [path-provenance]; S7 [edge-block-grammar], target resolution).

```markdown file=specs/governance.md
**Requirement (Audit Trail) [@AUD-01]:** Append-only log.
```

```markdown file=services/ingest.md
**Decision (Raft):** Embed a log.

> [edge: implements] -> specs/governance.md#@AUD-01
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail": {"type": "Requirement", "topic": "Audit Trail", "aliases": ["@AUD-01"], "line": 1},
    "@decision:raft": {"type": "Decision", "topic": "Raft", "line": 1}
  },
  "edges": [
    ["@decision:raft", "@requirement:audit-trail", "implements"]
  ]
}
```

### 6.3 **S17 [`causal-acyclicity`]** Causal Acyclicity

Every relation has a class, `causal` or `flow`. The config's `relation_classes` sets it, and a relation that `relation_classes` does not name is `causal` (S11 [config-contract]). An edge has the class of its relation. Informally, a causal edge states a justification or a dependency (`supports`, `depends_on`, `threatens`, the containment relations). A flow edge states a step in a sequence that may loop, such as a state transition, or a review that returns a draft to its author.

1. **The causal subgraph** is the graph of the causal edges of `edges` (S15 [data-model]) and their ends. No flow edge is in it. Two edges that differ only in their relation are two edges, each with its own class, so the pair holds a causal edge when either relation is `causal`.
2. **The causal subgraph MUST be acyclic.** `prosedag check` reports one `E_CYCLE` per strongly connected component of the causal subgraph that contains a cycle, a self-loop included (§7, *Diagnostic reporting*).
3. **No other cycle is a finding.** A cycle of flow edges only is allowed, and so is a cycle of causal and flow edges together whose causal edges form no cycle on their own. Neither gives `E_CYCLE` or any other `check` finding.
4. **The class changes nothing else.** A flow edge is in `edges` like a causal edge, and it counts for its ends against `E_ORPHAN_NODE` (§7, *Diagnostic reporting*).

Two nodes linked both ways by a relation the config classes `flow` form a cycle of flow edges only, which is not a finding (S17 [causal-acyclicity], item 3).

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r [-> @decision:draft (next_state)].
```

```json config
{"relation_classes": {"next_state": "flow"}}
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
  }
}
```

---

## 7. Risk Assessment

| Code | Risk | Exposure | Mitigation |
| :--- | :--- | :--- | :--- |
| **FR1 [`false-positive-parse`]** | **False positive parse:** Prose identified as a node. | Low | (1) AST node must be `Strong`. (2) Must be first child of block. (3) Matches exact regex with terminal `:`. (4) `TypeName` must be in vocabulary. Non-matching types are treated as ordinary prose. |
| **FR2 [`id-collision`]** | **ID collision:** Distinct nodes produce identical IDs. | Zero | Canonical ID uses `@type:slug`. Collisions within the same file, and across files of a workspace, MUST raise fatal `E_DUPLICATE_NODE_ID` (exit code 1) with an enhanced diagnostic:<br>`E_DUPLICATE_NODE_ID: Colliding ID '@claim:sustained-throughput-evaluation'`<br>`Generated by:`<br>`  - 'Sustained Throughput Evaluation … (Variant A)'`<br>`  - 'Sustained Throughput Evaluation … (Variant B)'`<br>`Hint: Topics longer than 64 chars must differ within the first 64 characters, or assign explicit aliases [@VAR-A] / [@VAR-B].`<br>Ambiguous citations raise `E_AMBIGUOUS_TARGET`: a citation to an alias that more than one node declares, in one file or across files, is a `check` failure (exit code 1) that lists the declaring nodes and binds to neither of them: its ref, and for a typed citation its edge, stay under the alias as written (S6 [citation-grammar], *Unbound targets*). An alias that is declared twice but never cited is not an error. |
| **FR3 [`cross-file-resolution`]** | **Cross-file resolution failure:** Citation silently points to wrong node. | Zero | Two-phase compilation. Missing files → `E_FILE_NOT_FOUND`. Missing nodes → `E_TARGET_NOT_FOUND`: for a typed citation or an F6 [cross-boundary-edge] edge in every mode; for an untyped citation (F4 [untyped-citation]) or a reference citation (F8 [ref-citation]) only in workspace mode (more than one file), since a single document cannot hold every target. Provenance mismatches → `E_PROVENANCE_MISMATCH`. |
| **FR4 [`invisible-breakage`]** | **Invisible breakage:** Topic edit breaks downstream citations. | Low | `check` reports an unresolved target as `E_TARGET_NOT_FOUND` (FR3 [cross-file-resolution]). *(Reserved, not emitted yet: `E_UNRESOLVED_TARGET`, with Levenshtein suggestions such as `Did you mean '@claim:latency-sla'?`.)* |
| **FR5 [`markdown-pattern-collision`]** | **Markdown pattern collision:** Alerts (`[!NOTE]`) or prose blockquotes trigger parsing. | Zero | Alerts lack `Strong` delimiters and `(Topic)`. Prose blockquotes cannot trigger F6 [cross-boundary-edge] because `[edge: <rel>] ->` is a reserved syntactic prefix, nor F7 [metadata-line] because `[meta: <key>]` is one. |
| **FR6 [`code-fence-isolation`]** | **Code fence contamination:** Syntax inside code fences or inline code spans enters graph. | Zero | Four isolation rules: (1) *Block code isolation* — `FencedCodeBlock` and `IndentedCodeBlock` AST nodes are never traversed; their contents are entirely invisible to the graph walker: code declares no node and gives no edge, ref or metadata. `prosedag lint` reads no code for its content either, with one exception: it reads the lines of an `IndentedCodeBlock` for the shapes S20 [indentation-guards] item 3 names (a declaration, a heading, a typed citation, an F6 [cross-boundary-edge] or F7 [metadata-line] line) and reports each such line as `W_INDENTED_CODE_HEADER`, which changes no graph. No other warning or hint reads code: an untyped citation or a reference citation in code draws nothing. The content of a `FencedCodeBlock` is never read. A code block's first line still starts a block, so `W_MISALIGNED_INDENT` (S20 [indentation-guards] item 2) may report its indentation, not its content. (2) *Inline trigger immunity* — ProseDAG syntax appearing entirely inside a top-level backtick span (e.g., `` `**Decision (Topic):**` ``, `` `[-> @target]` `` or `` `[ref: @target]` ``) is inert literal text; it cannot initiate a node declaration, a citation edge or a ref. (3) *Header code payload extraction* — When a `Strong` span is evaluated as a candidate header, nested `CodeSpan` tokens are permitted; the parser extracts their raw inner text (backticks stripped) so technical identifiers in topic names (e.g., `` **Decision (`LMDB` Engine):** `` → topic `"LMDB Engine"`) are preserved in the topic string and canonical slug. (4) *Non-prose inline content* — Link destinations and titles, autolinks, images, and inline HTML tags and attributes are inert in the same way; see S6 [citation-grammar], *Inline prose stream*. |

**Diagnostic reporting.** `prosedag check` reports findings by category in text mode (dangling edges, provenance, cycles, …). In `check --json`, every finding carries exactly one stable `code` from the codes named in this specification. A code that the tool does not emit yet is reserved. Fatal errors (`E_DUPLICATE_NODE_ID`) are printed with the code as the message prefix. Cycles and isolated nodes are findings like any other, coded `E_CYCLE` and `E_ORPHAN_NODE`; the `cycles` and `orphans` keys of `check --json` stay. There is one `E_CYCLE` per strongly connected component of the causal subgraph that contains a cycle (a self-loop included; S17 [causal-acyclicity]), and one `E_ORPHAN_NODE` per isolated node, in a deterministic order. An edge counts for its ends whether or not the other end is a declared node: a node whose only edge is dangling, or the target of an orphan edge, is not isolated. A typed citation whose target no node declares is one finding, under `dangling_edges`, in single-file and in workspace mode, not a second one under `dangling_refs` (several citations of one edge are counted as *What one finding is* says, below) (the `dangling_refs` key of `check --json` may still list its site); an untyped citation of the same target, from the same source or another, is still a finding of its own in workspace mode (*What one finding is*). An untyped citation of an undeclared target is a finding (`E_TARGET_NOT_FOUND`) only in workspace mode (more than one file); in a single document it stays in `refs` and `check --json` lists it under `dangling_refs`. A reference citation (F8 [ref-citation]) is an untyped citation here and in *What one finding is* below (S6 [citation-grammar], *Reference citation*). A lint hint (`H_UNTYPED_ARROW`, S5 [compiler-linter-split]) is never a `check` finding.

**What one finding is.** Each finding stands for one distinct problem:

- `E_ORPHAN_EDGE`: one per distinct orphan edge (EC1 [root-level-citation]). An orphan edge is not a dangling edge: a target of it that binds to no node gives no `E_TARGET_NOT_FOUND`, `E_TARGET_NOT_FOUND_IN_FILE` or `E_FILE_NOT_FOUND`.
- A typed citation or F6 [cross-boundary-edge] edge with a source node whose target no node declares (`E_TARGET_NOT_FOUND`, `E_TARGET_NOT_FOUND_IN_FILE`, `E_FILE_NOT_FOUND`, EC6 [file-qualified-citation]): one finding per distinct edge and code. `[-> @x (supports)]` written twice under one source is one finding; `[-> other.md#@x (supports)]` beside `[-> @x (supports)]`, with no file `other.md`, is one edge and two findings, `E_FILE_NOT_FOUND` and `E_TARGET_NOT_FOUND`, in either order.
- An untyped citation whose target no node declares (workspace mode only; `E_TARGET_NOT_FOUND`, or for a file-qualified target `E_FILE_NOT_FOUND` or `E_TARGET_NOT_FOUND_IN_FILE`, EC6 [file-qualified-citation] items 1 and 2): one finding per distinct target as written, whatever the number of its sites. It stands apart from a typed citation's finding: a target that a typed citation and an untyped one both cite, from one source or two, gives both findings (in a workspace, one `[-> @ghost (supports)]` and one `[-> @ghost]` give `E_TARGET_NOT_FOUND` twice). In a single document such a target gives no finding at all, whatever its file part: `[-> file.md#@x]`, where no node declares `@x`, gives neither `E_TARGET_NOT_FOUND` nor `E_FILE_NOT_FOUND` (the file check in the last bullet is for a target that binds; the `E_FILE_NOT_FOUND` of the FR3 [cross-file-resolution] example is a typed citation's, the second bullet).
- `E_AMBIGUOUS_TARGET`: one per alias that more than one node declares and that a citation (typed or untyped, with or without a source node) or an F6 [cross-boundary-edge] edge with a source node names. An F6 orphan edge's target is not checked for it. A file part on an ambiguous target is not checked (EC6 [file-qualified-citation]).
- The file check of a target that binds (`E_FILE_NOT_FOUND` under EC6 [file-qualified-citation] item 1, `E_PROVENANCE_MISMATCH` under item 3), in single-file and in workspace mode: for a citation, typed or untyped, one per citation site (the node, the file part, the citing source and the line); for an F6 [cross-boundary-edge] edge, one per node, file part and source, whatever the relation (an orphan edge's source being its file), so two copies of an edge, or two edges that differ only in their relation, are one finding.

A target that more than one node declares as an alias also binds to no node (S6 [citation-grammar], *Unbound targets*), but it gives `E_AMBIGUOUS_TARGET` only, never one of the not-found codes.

#### Examples of the risk mitigations

One example per risk; `docs/conformance/<slug>.md` holds the others.

#### FR1 [`false-positive-parse`] example

Mitigation 2: the `Strong` must be the first child of its block, so a bold header after prose text is ordinary prose (FR1 [false-positive-parse]; S4 [header-grammar], pre-filter).

```markdown
Note that **Claim (A):** is only bold prose here.
```

```json expected
{
  "nodes": {}
}
```

#### FR2 [`id-collision`] example

Two nodes whose topics slugify to the same string collide: fatal `E_DUPLICATE_NODE_ID` (FR2 [id-collision]; S1 [canonical-id]).

```markdown
**Claim (Latency SLA):** One.

**Claim (latency-sla!):** Two.
```

```json expected
{
  "fatal": "E_DUPLICATE_NODE_ID"
}
```

#### FR3 [`cross-file-resolution`] example

A file-qualified citation naming a file not in the workspace is `E_FILE_NOT_FOUND` (FR3 [cross-file-resolution]; EC6 [file-qualified-citation], item 1). No node declares `@claim:a` either, so the citation binds to no node: the edge keeps the bare ID and the ref keeps the target as written.

```markdown file=b.md
**Decision (D):** Pick [-> missing.md#@claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [["@decision:d", "@claim:a", "supports"]],
  "refs": {
    "missing.md#@claim:a": [[1, "@decision:d"]]
  },
  "check": ["E_FILE_NOT_FOUND"]
}
```

#### FR4 [`invisible-breakage`] example

After a topic edit the old slug no longer resolves. `E_UNRESOLVED_TARGET` is reserved and not emitted; the finding is `E_TARGET_NOT_FOUND` (FR4 [invisible-breakage]; §7.1).

```markdown
**Claim (Latency SLO):** Peak p99 is low.

**Decision (Store):** Pick LMDB [-> @claim:latency-sla (supports)].
```

```json expected
{
  "nodes": {
    "@claim:latency-slo": {"type": "Claim", "topic": "Latency SLO", "line": 1},
    "@decision:store": {"type": "Decision", "topic": "Store", "line": 3}
  },
  "edges": [
    ["@decision:store", "@claim:latency-sla", "supports"]
  ],
  "refs": {
    "@claim:latency-sla": [[3, "@decision:store"]]
  },
  "check": ["E_TARGET_NOT_FOUND", "E_ORPHAN_NODE"]
}
```

#### FR5 [`markdown-pattern-collision`] example

Negative: a prose blockquote with an arrow and a target is not F6, because `[edge:` is the reserved prefix; no edge, no warning (FR5 [markdown-pattern-collision]).

```markdown
**Claim (A):** a.

> See [edge] -> @claim:a for details.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

#### FR6 [`code-fence-isolation`] example

Tests block code isolation for a fenced block: a declaration and a citation inside it are invisible (FR6 [code-fence-isolation], rule 1).

````markdown
**Claim (A):** a.

```
**Claim (B):** b [-> @claim:a (supports)].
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

### 7.1 Diagnostic Codes

Every code the tool can emit, and every code it reserves. An `E_` code is an error (a `check` finding, a fatal error, or a lint error), a `W_` code a lint warning, an `H_` code a lint hint (S5 [compiler-linter-split]). `tests/meta/test_diagnostic_code_parity.py` checks this table against the emitting code and the `--schema` manifest.

| Code | Status | Enforced by |
| :--- | :--- | :--- |
| `E_DUPLICATE_NODE_ID` | emitted | FR2 [`id-collision`], S3 [`alias-resolution`] |
| `E_AMBIGUOUS_TARGET` | emitted | FR2 [`id-collision`] |
| `E_FILE_NOT_FOUND` | emitted | FR3 [`cross-file-resolution`] |
| `E_TARGET_NOT_FOUND` | emitted | FR3 [`cross-file-resolution`] |
| `E_TARGET_NOT_FOUND_IN_FILE` | emitted | EC6 [`file-qualified-citation`] |
| `E_PROVENANCE_MISMATCH` | emitted | EC6 [`file-qualified-citation`] |
| `E_UNRESOLVED_TARGET` | reserved (FR4) | FR4 [`invisible-breakage`] |
| `E_ORPHAN_EDGE` | emitted | EC1 [`root-level-citation`] |
| `E_CYCLE` | emitted | S17 [`causal-acyclicity`] |
| `E_ORPHAN_NODE` | emitted | §7 diagnostic reporting |
| `E_UNKNOWN_QUALIFIER` | emitted | S12 [`qualifier-policy`] |
| `E_UNKNOWN_METADATA_KEY` | emitted | S19 [`metadata-policy`] (only under `check --strict-metadata`) |
| `E_INVALID_METADATA_VALUE` | emitted | S19 [`metadata-policy`] (only under `check --strict-metadata`) |
| `W_SUSPECTED_TYPO` | emitted | S5 [`compiler-linter-split`] |
| `W_MISSING_COLON` | emitted | S4 [`header-grammar`] |
| `W_MALFORMED_HEADER` | emitted | S4 [`header-grammar`] |
| `W_UNSPACED_ARROW` | emitted | S6 [`citation-grammar`] |
| `W_MALFORMED_CITATION` | emitted | S6 [`citation-grammar`] (a list item that is not a target, a relation-only clause, an unclosed citation, or a malformed reference citation) |
| `W_UNQUOTED_PATH_WITH_SPACES` | emitted | S7 [`edge-block-grammar`] |
| `W_MALFORMED_EDGE` | emitted | S7 [`edge-block-grammar`] |
| `W_UNKNOWN_QUALIFIER` | emitted | S12 [`qualifier-policy`] |
| `W_MALFORMED_METADATA` | emitted | S18 [`metadata-grammar`] |
| `W_DUPLICATE_METADATA_KEY` | emitted | S18 [`metadata-grammar`] |
| `W_UNKNOWN_METADATA_KEY` | emitted | S19 [`metadata-policy`] |
| `W_INVALID_METADATA_VALUE` | emitted | S19 [`metadata-policy`] |
| `W_EMPHASIS_HEADER` | emitted | S5 [`compiler-linter-split`] |
| `W_UNKNOWN_RELATION` | emitted | S11 [`config-contract`]: a relation not in config `relations` and not a containment relation (lint, advisory). Only when the config in use sets `relations`: a config file or dict that omits the key has an open vocabulary and no check; with no config, the packaged default list applies |
| `W_CONTINUATION_HEADER` | emitted | S20 [`indentation-guards`] item 1: a declaration-shaped or heading-shaped line that continues a paragraph |
| `W_MISALIGNED_INDENT` | emitted | S20 [`indentation-guards`] item 2: a block indented between the marker and the content of the list item above it, or past the marker of an empty item |
| `W_INDENTED_CODE_HEADER` | emitted | S20 [`indentation-guards`] item 3: a declaration, a heading, a typed citation, or an F6 or F7 line in an indented code block; FR6 [`code-fence-isolation`] rule 1 |
| `H_UNTYPED_ARROW` | emitted | S6 [`citation-grammar`], *Hint*: an arrow citation that has a target in a clause with no relation, and no dropped list item and no relation-only clause (lint hint; never counts against `--strict-lint`) |

---

## 8. Edge Case Resolutions

### **EC1 [`root-level-citation`]** — Root-Level Citations

- An **untyped citation** `[-> @target]` at root level is added to the document citation index without error, with no source node. So is a **reference citation** `[ref: @target]` (F8 [ref-citation]), also one written in an untyped top-level heading.
- A **typed citation** `[-> @target (rel)]` without an enclosing typed node is reported by `check` as `E_ORPHAN_EDGE: Typed edge 'rel' has no source node` (exit code 1). This includes a typed citation written in an untyped top-level heading.
- A **F6 [cross-boundary-edge] cross-boundary block** `> [edge: rel] -> target` appearing before any node declaration, or immediately following an untyped heading where scope was severed (see S8 [scope-stack]), (where `ScopeStack.current_source_node()` returns `None`) is reported by `check` as `E_ORPHAN_EDGE: Cross-boundary edge 'rel' has no source node` (exit code 1).
- An orphan edge is a `check` failure, not a compilation halt: other commands still run, and the edge is reported under `E_ORPHAN_EDGE`, not as a dangling edge. It stays in the edge set with no source node and counts as an edge of its target (S15 [data-model]); a typed orphan citation also records a ref site with no source. Where a source must be printed, the CLI writes `<file>:root` (S16 [path-provenance]).

An untyped citation at root level is added to the citation index without error, with no source node (`null` in `refs`), and gives no edge (EC1 [root-level-citation], first bullet). Lint hints toward `[ref: @claim:a]` (S6 [citation-grammar], *Hint*).

```markdown
See [-> @claim:a].

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 3}
  },
  "refs": {
    "@claim:a": [[1, null]]
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

### **EC2 [`nested-typed-citation`]** — Nested Typed Citations

When `[-> @target (rel)]` occurs inside a node nested under another node, the source is strictly the immediate enclosing node (`ScopeStack.current_source_node()`).

The source must enclose the citation. A typed citation or an F6 [cross-boundary-edge] block with no enclosing node never takes a closed sibling list item as its source, and an untyped heading inside a list item severs scope as it does at top level (EC1 [`root-level-citation`]). Such a citation is `E_ORPHAN_EDGE`.

The cut lasts until the heading's own item closes. The enclosing items and section leads it cut are open again after that item, so they keep their later siblings and content (§4.2 list-item rule 3). Inside the item, after the heading, the cut applies to containment as it does to citation sources, as at top level: a declaration there is not a child of a frame open before the heading (the item's node, an enclosing item or lead), but it can be the child of a typed heading outside any list or of a declaration after the heading in that item, such as a lead paragraph whose nested list holds it.

A citation in an item's lead paragraph, before its nested list, has the item as its source, not the nested child declared after it (EC2 [nested-typed-citation]).

```markdown
**Goal (G):** g.

- **Decision (D):** d [-> @goal:g (satisfies)].
  - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 4}
  },
  "edges": [
    ["@decision:d", "@goal:g", "satisfies"],
    ["@decision:d", "@risk:r", "threatened_by"]
  ],
  "refs": {
    "@goal:g": [[3, "@decision:d"]]
  }
}
```

### **EC3 [`multi-target-citation`]** — Multi-Target and Mixed-Relation Citations

Handled via Grammar S6 [citation-grammar]. Comma-separated targets share a relation (`[-> @a, @b (rel)]`). Semicolon-separated clauses define distinct relations (`[-> @a (rel1); @b (rel2)]`). A reference citation lists several targets the same way, comma-separated (`[ref: @a, @b]`, F8 [ref-citation]): each is a ref site and none an edge. It has no clauses: a `;` in it makes it malformed (S6 [citation-grammar], *No relation, no clause in `[ref:`*).

Tests a shared relation over comma-separated targets (EC3 [multi-target-citation]; S6 [citation-grammar], *Expansion Rules*).

```markdown
**Claim (A):** a.

**Claim (B):** b.

**Decision (D):** d [-> @claim:a, @claim:b (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [
    ["@decision:d", "@claim:a", "supports"],
    ["@decision:d", "@claim:b", "supports"]
  ],
  "refs": {
    "@claim:a": [[5, "@decision:d"]],
    "@claim:b": [[5, "@decision:d"]]
  }
}
```

### **EC4 [`same-slug-different-type`]** — Same Slug, Different Types

`**Claim (auth performance):**` and `**Decision (auth performance):**` produce `@claim:auth-performance` and `@decision:auth-performance`. The type prefix provides namespace isolation.

Same topic under two types gives two distinct IDs, no collision (EC4 [same-slug-different-type]; S2 [id-invariance], type namespace isolation). The decision cites the claim by its own type-prefixed ID.

```markdown
**Claim (auth performance):** It is fast.

**Decision (auth performance):** Keep it [-> @claim:auth-performance (supports)].
```

```json expected
{
  "nodes": {
    "@claim:auth-performance": {"type": "Claim", "topic": "auth performance", "line": 1},
    "@decision:auth-performance": {"type": "Decision", "topic": "auth performance", "line": 3}
  },
  "edges": [
    ["@decision:auth-performance", "@claim:auth-performance", "supports"]
  ],
  "refs": {
    "@claim:auth-performance": [[3, "@decision:auth-performance"]]
  }
}
```

### **EC5 [`alias-citation`]** — Citation to an Alias Code

When a node declares `**Sub-question [Empirical] (Failover) [@OQ-EC.4]:**`, both `@sub-question:failover` and `@OQ-EC.4` are indexed in the symbol table. Citations targeting `[-> @OQ-EC.4 (resolves)]` bind to the canonical node via the alias lookup. This applies equally to inline citations (F5 [typed-citation]), cross-boundary edges (F6 [cross-boundary-edge]) and the refs of untyped and reference citations (F4 [untyped-citation], F8 [ref-citation]: `[ref: @OQ-EC.4]` records its ref under `@sub-question:failover`).

Alias lookup is workspace-wide: an alias declared in another file of the workspace binds the same way, and a file-qualified target (`file.md#@ALIAS`) resolves the alias to its canonical ID before the EC6 [file-qualified-citation] provenance check. Edges and citation indexes carry canonical IDs only.

Tests that a typed citation to an alias binds to the canonical node; edge and ref carry the canonical ID (EC5 [alias-citation]).

```markdown
**Sub-question [Empirical] (Failover) [@OQ-EC.4]:** q.

**Decision (D):** d [-> @OQ-EC.4 (resolves)].
```

```json expected
{
  "nodes": {
    "@sub-question:failover": {"type": "Sub-question", "topic": "Failover", "qualifier": "Empirical", "aliases": ["@OQ-EC.4"], "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 3}
  },
  "edges": [["@decision:d", "@sub-question:failover", "resolves"]],
  "refs": {"@sub-question:failover": [[3, "@decision:d"]]}
}
```

### **EC6 [`file-qualified-citation`]** — File-Qualified Citation

For `[-> architecture.md#@req:core (implements)]`:
1. Missing file → `E_FILE_NOT_FOUND`. If a node declares the bare target (in any file), the edge and the ref bind to that node's canonical ID, as in item 3, and `check` reports the missing file.
2. Node missing from target file → `E_TARGET_NOT_FOUND_IN_FILE`.
3. Node exists in a different file → `E_PROVENANCE_MISMATCH`. The edge and the ref bind to the node's canonical ID, and `check` reports the mismatch: rerouting is never silent.

A file-qualified target of an untyped or reference citation (`[-> architecture.md#@req:core]`, `[ref: architecture.md#@req:core]`, F8 [ref-citation]) has a ref and no edge; its ref binds and its file is checked under the same items, with the findings §7 gives an untyped citation (*Diagnostic reporting*, *What one finding is*): in a single document a target that binds to no node gives no finding, whatever its file part.

Item 1 comes first: a target whose file is not in the workspace is `E_FILE_NOT_FOUND`, also when the node is declared in another file. Items 2 and 3 apply to a file that exists but does not declare the node: item 3 when the node is declared in another file, else item 2. The file is checked, never used to find the node (S16 [path-provenance]): a citation binds to the node its bare target names, if one declares it, whatever the file part says, and every mismatch is reported. So under item 3, and under item 1 when a node declares the bare target, the citation binds to that node. Under item 2, and under item 1 when no node declares the bare target, it binds to no node (S6 [citation-grammar], *Unbound targets*): its edge keeps the bare ID (`@req:core`) and its ref keeps the target as written (`architecture.md#@req:core`).

A file qualifier never disambiguates an alias. If more than one node declares `@DUP`, then `file.md#@DUP` is `E_AMBIGUOUS_TARGET` even when one of them is in `file.md`: EC5 [`alias-citation`] resolves the alias before this provenance check, and paths are provenance only (S16 [`path-provenance`]). The file part of an ambiguous target is not checked: `missing.md#@DUP` is `E_AMBIGUOUS_TARGET` alone.

**Which file a file part names.** A file part names each workspace file whose path from the workspace root (for a single document, its file name) equals it, or ends with `/` followed by it: `governance.md#@AUD-01` names `specs/governance.md`. `.` segments and empty segments are dropped (`./b.md` names `b.md`, `specs//b.md` names `specs/b.md`); `..` is not resolved, so `../specs/governance.md` and `sub/../b.md` name no file; a part that is only the tail of a file name names none (`ance.md` does not name `governance.md`); the match is exact, case included (`B.md` does not name `b.md`). Item 1 applies when the part names no file; item 3 when the node is declared in a file the part does not name.

Tests a valid file-qualified citation: the node is in the named file (EC6 [file-qualified-citation]).

```markdown file=a.md
**Claim (Q):** q.
```

```markdown file=b.md
**Decision (D):** d [-> a.md#@claim:q (supports)].
```

```json expected
{
  "nodes": {
    "@claim:q": {"type": "Claim", "topic": "Q", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "edges": [["@decision:d", "@claim:q", "supports"]],
  "refs": {"@claim:q": [[1, "@decision:d"]]}
}
```

### **EC7 [`alert-in-blockquote`]** — GFM Alert Inside Blockquote

A GitHub alert `> [!Note]` produces a `BlockQuote` containing raw text `"[!Note]"`. It lacks `Strong` delimiters, `(Topic)`, and the `[edge: rel] ->` prefix. It is ignored by the graph walker. In a blockquote paragraph that holds a valid F6 [cross-boundary-edge] line, the alert line is a line beside it, and the linter reports it as `W_MALFORMED_EDGE` (S7 [edge-block-grammar]); in a paragraph of its own it draws no warning. A declaration written on the line after the alert marker, in the same paragraph (`> [!TIP]` / `> **Claim (Z):** z.`), is not the first child of its block and declares no node (S4 [header-grammar], pre-filter). It is a declaration-shaped line that continues a paragraph, so the linter reports it as `W_CONTINUATION_HEADER` (S20 [indentation-guards]); an alert is no exception. A blank `>` line between the marker and the declaration puts the declaration in a paragraph of its own, where it declares a node (S8 [scope-stack], a header in a blockquote paragraph).

Tests that a GFM alert is ignored by the walker (EC7 [alert-in-blockquote]).

```markdown
**Claim (A):** a.

> [!Note]
> Remember to read this.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

---

## 9. Worked Examples

### 9.1 **X1 [`single-document-example`]** Single-Document Technical Argument (`storage.md`)

The document, then the output a conforming implementation produces (S15 [data-model]). The untyped citation of `@benchmark-telemetry` records a ref; in a single document it is no `check` finding (§7), and lint hints toward `[ref: @benchmark-telemetry]` (S6 [citation-grammar], *Hint*).
```markdown
# Storage Engine Evaluation

We are evaluating local embedded storage engines for the high-throughput ingest pipeline.

**Decision (Storage Engine Choice) [@DEC-01]:** We select LMDB as the primary storage engine for local partition caching.
The ingest subsystem must handle sustained write traffic while supporting non-blocking concurrent reads.

* **Risk (Virtual Memory Exhaustion):** LMDB requires a large virtual address allocation upfront, which may exhaust 32-bit address spaces or trigger strict OS memory overcommit alarms.
  The host environment must run a 64-bit kernel with overcommit enabled.
  [-> @DEC-01 (threatens)]

* **Evidence (Sustained Ingest Benchmarks):** Benchmark runs over 48 hours demonstrated flat tail latency curves and zero page-fault cascades under 120,000 writes/sec.
  Raw telemetry data can be inspected in [-> @benchmark-telemetry].
  [-> @DEC-01 (supports)]

* **Constraint (Zero Copy Requirement):** Storage engine reads must not copy buffer memory across the runtime FFI boundary.
  LMDB directly maps disk pages to read-only pointers, fulfilling our data transfer budget.
  [-> @DEC-01 (satisfies)]

* **Risk (Disk Space Preallocation):** LMDB map size growth requires disk volume pre-allocation, which may fail on storage-constrained edge nodes.

**Claim (Read Latency SLA):** Read latency under peak ingest will remain below 1.5 milliseconds at p99.
This claim builds upon our zero-copy guarantees and ingest benchmarks.
[-> @constraint:zero-copy-requirement, @evidence:sustained-ingest-benchmarks (depends_on)]
```

```json expected
{
  "nodes": {
    "@decision:storage-engine-choice": {"type": "Decision", "topic": "Storage Engine Choice", "aliases": ["@DEC-01"], "line": 5},
    "@risk:virtual-memory-exhaustion": {"type": "Risk", "topic": "Virtual Memory Exhaustion", "parent": "@decision:storage-engine-choice", "line": 8},
    "@evidence:sustained-ingest-benchmarks": {"type": "Evidence", "topic": "Sustained Ingest Benchmarks", "parent": "@decision:storage-engine-choice", "line": 12},
    "@constraint:zero-copy-requirement": {"type": "Constraint", "topic": "Zero Copy Requirement", "parent": "@decision:storage-engine-choice", "line": 16},
    "@risk:disk-space-preallocation": {"type": "Risk", "topic": "Disk Space Preallocation", "parent": "@decision:storage-engine-choice", "line": 20},
    "@claim:read-latency-sla": {"type": "Claim", "topic": "Read Latency SLA", "line": 22}
  },
  "edges": [
    ["@risk:virtual-memory-exhaustion", "@decision:storage-engine-choice", "threatens"],
    ["@evidence:sustained-ingest-benchmarks", "@decision:storage-engine-choice", "supports"],
    ["@constraint:zero-copy-requirement", "@decision:storage-engine-choice", "satisfies"],
    ["@decision:storage-engine-choice", "@risk:disk-space-preallocation", "threatened_by"],
    ["@claim:read-latency-sla", "@constraint:zero-copy-requirement", "depends_on"],
    ["@claim:read-latency-sla", "@evidence:sustained-ingest-benchmarks", "depends_on"]
  ],
  "refs": {
    "@decision:storage-engine-choice": [[10, "@risk:virtual-memory-exhaustion"], [14, "@evidence:sustained-ingest-benchmarks"], [18, "@constraint:zero-copy-requirement"]],
    "@benchmark-telemetry": [[13, "@evidence:sustained-ingest-benchmarks"]],
    "@constraint:zero-copy-requirement": [[24, "@claim:read-latency-sla"]],
    "@evidence:sustained-ingest-benchmarks": [[24, "@claim:read-latency-sla"]]
  },
  "lint": ["H_UNTYPED_ARROW"]
}
```

**Acyclicity note:** The first three list items contain explicit typed citations targeting `@DEC-01`. Under the Explicit Supersession Rule (S9 [supersession]), the implicit containment edges from `@decision:storage-engine-choice` to those nodes are suppressed, preventing 2-cycles. The fourth item (`Disk Space Preallocation`) contains no explicit citation; it receives the implicit containment edge `threatened_by`. In this example, the graph is strictly acyclic. All four children remain visible in the structural index (`children_ids`) regardless of supersession.

---

### 9.2 **X2 [`workspace-example`]** Multi-File Cross-Reference Workspace

#### File A: `specs/governance.md`

```markdown
# Architectural Governance

**Requirement (Audit Trail Immutability) [@AUD-01]:** All state transitions must be committed to an append-only verifiable log prior to publishing acknowledgment packets.

**Sub-question [Formal] (Log Consistency Model) [@OQ-GOV.1]:** Can we guarantee linearizable read-after-write semantics across distributed replicas during partition recovery?
Formal mathematical proof verification is required before finalizing consensus topology.
```

#### File B: `services/ingest-pipeline.md`

<!-- example: nodes=2 edges=3 -->
```markdown
# Ingest Pipeline Design

**Decision (Raft Consensus Layer):** The ingest coordinator embeds a Raft consensus log to serialize partition events before disk writes.

> [edge: implements] -> specs/governance.md#@AUD-01
> [edge: resolves] -> specs/governance.md#@OQ-GOV.1

* **Risk (Leader Re-election Latency):** During an abrupt leader node failure, the consensus election cycle may stall pipeline writes for up to 500ms.
  This edge case is analyzed in the failover runbook [-> @runbook:failover].
  [-> @decision:raft-consensus-layer (threatens)]
```

#### Planned graph output (illustrative)

This block is not a conformance example. It shows the planned shape, with provenance objects (S15 [data-model]); the current output follows.

```json
{
  "nodes": [
    {
      "id": "@requirement:audit-trail-immutability",
      "aliases": ["@AUD-01"],
      "type": "Requirement",
      "topic": "Audit Trail Immutability",
      "parent_id": null,
      "children_ids": [],
      "provenance": { "file": "specs/governance.md", "line_start": 3 }
    },
    {
      "id": "@sub-question:log-consistency-model",
      "aliases": ["@OQ-GOV.1"],
      "qualifier": "Formal",
      "type": "Sub-question",
      "topic": "Log Consistency Model",
      "parent_id": null,
      "children_ids": [],
      "provenance": { "file": "specs/governance.md", "line_start": 5 }
    },
    {
      "id": "@decision:raft-consensus-layer",
      "type": "Decision",
      "topic": "Raft Consensus Layer",
      "parent_id": null,
      "children_ids": ["@risk:leader-re-election-latency"],
      "provenance": { "file": "services/ingest-pipeline.md", "line_start": 3 }
    },
    {
      "id": "@risk:leader-re-election-latency",
      "type": "Risk",
      "topic": "Leader Re-election Latency",
      "parent_id": "@decision:raft-consensus-layer",
      "children_ids": [],
      "provenance": { "file": "services/ingest-pipeline.md", "line_start": 8 }
    }
  ],
  "edges": [
    {
      "source": "@decision:raft-consensus-layer",
      "target": "@requirement:audit-trail-immutability",
      "relation": "implements",
      "provenance": { "file": "services/ingest-pipeline.md", "line": 5 }
    },
    {
      "source": "@decision:raft-consensus-layer",
      "target": "@sub-question:log-consistency-model",
      "relation": "resolves",
      "provenance": { "file": "services/ingest-pipeline.md", "line": 6 }
    },
    {
      "source": "@risk:leader-re-election-latency",
      "target": "@decision:raft-consensus-layer",
      "relation": "threatens",
      "provenance": { "file": "services/ingest-pipeline.md", "line": 10 }
    }
  ],
  "citations": [
    {
      "source": "@risk:leader-re-election-latency",
      "target": "@runbook:failover",
      "provenance": { "file": "services/ingest-pipeline.md", "line": 9 }
    }
  ]
}
```

#### Current output

The same two files as one workspace, and the output a conforming implementation produces. The untyped citation of the undeclared runbook is `E_TARGET_NOT_FOUND`, since the workspace holds more than one file (§7), and lint hints toward `[ref: @runbook:failover]` (S6 [citation-grammar], *Hint*).

```markdown file=specs/governance.md
# Architectural Governance

**Requirement (Audit Trail Immutability) [@AUD-01]:** All state transitions must be committed to an append-only verifiable log prior to publishing acknowledgment packets.

**Sub-question [Formal] (Log Consistency Model) [@OQ-GOV.1]:** Can we guarantee linearizable read-after-write semantics across distributed replicas during partition recovery?
Formal mathematical proof verification is required before finalizing consensus topology.
```

```markdown file=services/ingest-pipeline.md
# Ingest Pipeline Design

**Decision (Raft Consensus Layer):** The ingest coordinator embeds a Raft consensus log to serialize partition events before disk writes.

> [edge: implements] -> specs/governance.md#@AUD-01
> [edge: resolves] -> specs/governance.md#@OQ-GOV.1

* **Risk (Leader Re-election Latency):** During an abrupt leader node failure, the consensus election cycle may stall pipeline writes for up to 500ms.
  This edge case is analyzed in the failover runbook [-> @runbook:failover].
  [-> @decision:raft-consensus-layer (threatens)]
```

```json expected
{
  "nodes": {
    "@requirement:audit-trail-immutability": {"type": "Requirement", "topic": "Audit Trail Immutability", "aliases": ["@AUD-01"], "line": 3},
    "@sub-question:log-consistency-model": {"type": "Sub-question", "topic": "Log Consistency Model", "qualifier": "Formal", "aliases": ["@OQ-GOV.1"], "line": 5},
    "@decision:raft-consensus-layer": {"type": "Decision", "topic": "Raft Consensus Layer", "line": 3},
    "@risk:leader-re-election-latency": {"type": "Risk", "topic": "Leader Re-election Latency", "parent": "@decision:raft-consensus-layer", "line": 8}
  },
  "edges": [
    ["@decision:raft-consensus-layer", "@requirement:audit-trail-immutability", "implements"],
    ["@decision:raft-consensus-layer", "@sub-question:log-consistency-model", "resolves"],
    ["@risk:leader-re-election-latency", "@decision:raft-consensus-layer", "threatens"]
  ],
  "refs": {
    "@runbook:failover": [[9, "@risk:leader-re-election-latency"]],
    "@decision:raft-consensus-layer": [[10, "@risk:leader-re-election-latency"]]
  },
  "check": ["E_TARGET_NOT_FOUND"],
  "lint": ["H_UNTYPED_ARROW"]
}
```

---

## Appendix: Decision history

This appendix is not normative. It maps each decision that changed the text above to the sections it changed; a decision that kept the text as it was, or changed only the code, the tools or the trackers, has no row. The Decisions log (`local_docs/code_review/decisions.md`) is the record of what each decision says; the decisions of the spec-conformance work, whose keys start with `conformance-`, are in `local_docs/conformance/decisions.md`; those of the relation-classes work, whose keys start with `rc-`, are in `local_docs/relation_classes/decisions.md`; those of the node-metadata work, whose keys start with `nm-`, are in `local_docs/node_metadata/decisions.md`; those of the reference-keyword work, whose keys start with `rk-`, are in `local_docs/ref_keyword/decisions.md`; those of the visible-containment work, whose keys start with `cn-`, are in `local_docs/containment/decisions.md`.

| Decision | Date | Sections changed |
| :--- | :--- | :--- |
| `D1` | 2026-10-18 | FR2 [id-collision] (a duplicate canonical ID is fatal in a file and across a workspace) |
| `D2` | 2026-10-18 | §7 *Diagnostic reporting*, §7.1 (reserved codes); FR4 [invisible-breakage] (`E_UNRESOLVED_TARGET` reserved) |
| `D3` | 2026-10-18 | EC5 [alias-citation] (workspace-wide alias lookup) |
| `D4` | 2026-10-18 | S15 [data-model] (implemented model; planned fields) |
| `D5` | 2026-10-18 | EC1 [root-level-citation] (orphan edge is a `check` failure) |
| `D6` | 2026-10-18 | S5 [compiler-linter-split] (`W_MISSING_COLON`, lint `E_FILE_NOT_FOUND`); S6 [citation-grammar] advisory (`W_UNSPACED_ARROW`) |
| `spec-path` | 2026-10-18 | The whole text (the spec's path, `docs/specification.md`) |
| `slug-registry` | 2026-10-18 | The whole text (every rule label carries its slug, as in S8 [scope-stack], and cites other rules by label and slug) |
| `config-file-name` | 2026-10-18 | §5 S11 [config-contract] (the config file is `graph_config.json`) |
| `arrow-whitespace` | 2026-10-18 | S4 [header-grammar] softbreak normalization; S6 [citation-grammar] advisory |
| `inline-prose-stream` | 2026-10-18 | §1 (the F4 [untyped-citation] and F5 [typed-citation] rows); S6 [citation-grammar] *Inline prose stream*; FR6 [code-fence-isolation] rule 4 |
| `edge-block-arrow` | 2026-10-18 | §1 (F6 [cross-boundary-edge] arrow); S7 [edge-block-grammar] |
| `list-item-scope` | 2026-10-18 | §4.2 *SECTION_LEAD Lifecycle* item 4 and the list-item scope rules 1-3 |
| `escape-decoding` | 2026-10-19 | S6 [citation-grammar] *Inline prose stream*, *Literal* |
| `prose-stream-invariant` | 2026-10-19 | S6 [citation-grammar] *Inline prose stream*, *Invariant* |
| `legacy-comment-shape` | 2026-10-19 | S5 [compiler-linter-split] (`W_LEGACY_SYNTAX` comment shapes) |
| `legacy-comment-arrow` | 2026-10-19 | S5 [compiler-linter-split] (`W_LEGACY_SYNTAX`: any comment holding a citation arrow) |
| `edge-block-quote` | 2026-10-19 | S7 [edge-block-grammar] (F6 only inside a blockquote) |
| `blockquote-list-edge` | 2026-10-19 | S5 [compiler-linter-split] (`W_MALFORMED_EDGE`); S7 [edge-block-grammar] (an `[edge:` line in a heading or list item inside a blockquote is not F6) |
| `cross-edges-ir` | 2026-10-19 | S15 [data-model] (`cross_edges` optional) |
| `edge-set` | 2026-10-19 | S15 [data-model] (edges are a set) |
| `d2-structural-codes` | 2026-10-19 | §7 *Diagnostic reporting*, §7.1 (`E_CYCLE`, `E_ORPHAN_NODE`) |
| `cycle-findings` | 2026-10-19 | §7 *Diagnostic reporting* (one `E_CYCLE` per cyclic component) |
| `relation-vocabulary` | 2026-10-19 | §7.1 (`W_UNKNOWN_RELATION` row); S5 [compiler-linter-split] and S11 [config-contract] (`W_UNKNOWN_RELATION`, what `relations` means for lint) |
| `relation-vocabulary-scope` | 2026-10-19 | §7.1 (`W_UNKNOWN_RELATION` row); S11 [config-contract] (no check when a config omits `relations`) |
| `heading-typed-citation` | 2026-10-19 | EC1 [root-level-citation] (typed citation in an untyped top-level heading) |
| `fallback-scope` | 2026-10-19 | EC2 [nested-typed-citation] (the source must enclose the citation) |
| `item-heading-cut` | 2026-10-19 | EC2 [nested-typed-citation]; §4.2 `on_heading` comment and list-item rule 3 |
| `item-heading-containment` | 2026-10-19 | EC2 [nested-typed-citation] (the cut applies to containment); §4.2 list-item rule 3 |
| `qualified-ambiguous-alias` | 2026-10-19 | EC6 [file-qualified-citation] (a file qualifier never disambiguates an alias) |
| `qualified-missing-file` | 2026-10-19 | EC6 [file-qualified-citation] (item 1, missing file, comes first) |
| `topic-grammar` | 2026-10-19 | S4 [header-grammar] (`TopicName` has balanced parentheses and a non-blank character; the concrete regex bounds the topic, a balanced scan checks it); S5 [compiler-linter-split] (`W_MALFORMED_HEADER`); §7.1 (`W_MALFORMED_HEADER`) |
| `docs-one-home` | 2026-10-22 | §5 S11 [config-contract] (the JSON is an example config, not the packaged default); S13 [containment-precedence] (a nesting no rule matches gets `contains`) |
| `config-defaults-source` | 2026-10-22 | §5 S11 [config-contract] (a key a config omits takes the packaged config's value; `qualifiers` merge per type) |
| `header-alias-scope` | 2026-10-22 | S4 [header-grammar] rule 3 (a header whose alias tag breaks the `Alias` grammar declares no node); S5 [compiler-linter-split] (`W_MALFORMED_HEADER`) |
| `header-topic-groups` | 2026-10-21 | S4 [header-grammar] (a topic of several parenthesised groups declares no node); S5 [compiler-linter-split] (`W_MALFORMED_HEADER` with the colon, prose without it) |
| `edge-block-lazy-line` | 2026-10-21 | S7 [edge-block-grammar] (an F6 line needs its own `>`; a lazy continuation line is not F6 and is `W_MALFORMED_EDGE`) |
| `f6-boundary` | 2026-10-22 | §1 (the F6 [cross-boundary-edge] row: any line of a blockquote paragraph, with its own `>`); S5 [compiler-linter-split] (`W_MALFORMED_EDGE`: the lazy line, and every other non-blank line beside a valid edge line); S7 [edge-block-grammar] (the same) |
| `citation-whitespace` | 2026-10-23 | S6 [citation-grammar] EBNF (`CitationWs` is any whitespace character and may stand around `,` and `;`, before `]` and inside the relation's parentheses); S7 [edge-block-grammar] EBNF (`EdgeWs` is the same class without the line feed, also after the target) |
| `emphasis-header` | 2026-10-23 | S5 [compiler-linter-split] (`W_EMPHASIS_HEADER`: a declaration header in emphasis instead of `Strong`; HTML comments are not linted); §7.1 (the `W_EMPHASIS_HEADER` row) |
| `citation-list-items` | 2026-10-24 | S6 [citation-grammar] EBNF (`CitationBlock` and `TargetList` admit an empty clause and an empty list item); S6 [citation-grammar] and S5 [compiler-linter-split] (`W_MALFORMED_CITATION`: a list item that is not a target); §7.1 (the `W_MALFORMED_CITATION` row) |
| `citation-list-items-scope` | 2026-10-29 | S6 [citation-grammar] and S5 [compiler-linter-split] (`W_MALFORMED_CITATION` only in a bracket that holds a valid target; a bracket with none is prose, with no warning) |
| `lazy-line-depth` | 2026-10-24 | §1 (the F6 [cross-boundary-edge] row: a lazy continuation line has fewer `>` than its blockquote depth); S5 [compiler-linter-split] (`W_MALFORMED_EDGE`, the same); S7 [edge-block-grammar] (the same; only a lazy `[edge:` line is reported) |
| `alias-warnings-shown` | 2026-10-24 | S5 [compiler-linter-split] (a malformed alias tag hides no other header warning, as a malformed topic does not) |
| `workspace-root-unused` | 2026-10-24 | §5 S11 [config-contract] (the example config no longer sets `workspace_root`, a key no code reads; a config that sets it loads, the key ignored) |
| `relation-only-clause` | 2026-11-02 | S6 [citation-grammar] EBNF (`Clause` admits a clause that holds only a relation) and S6 [citation-grammar] (in a bracket with a valid target, the clause keeps the parse, its relation is dropped, and lint reports `W_MALFORMED_CITATION` quoting it; a bracket with no valid target is prose) |
| `citation-filepath` | 2026-11-02 | S6 [citation-grammar] EBNF (`FilePath` holds no `,` or `;`) |
| `citation-filepath-bracket` | 2026-11-02 | S6 [citation-grammar] EBNF and text (`FilePath` holds no `]`, a lone `[` is admitted; a citation's path holds no `,`, `;` or `]`) |
| `citation-filepath-edge` | 2026-11-02 | S7 [edge-block-grammar] EBNF (F6 [cross-boundary-edge] keeps its own path, `EdgeTarget` and `EdgePath`); S7 [edge-block-grammar] normative path constraint (no whitespace in any path; no `,`, `;`, `[` or `]` in a citation's path) |
| `citation-bracket-start` | 2026-11-02 | S6 [citation-grammar] (a bracket runs from the last arrow before its `]`; a later arrow starts it over; the lead sentence drops a bracket the same way, `citation-lead-start`, 2026-11-04) |
| `citation-unclosed` | 2026-11-02 | S6 [citation-grammar] and S5 [compiler-linter-split] (`W_MALFORMED_CITATION`: an unclosed citation with a valid target after the arrow; no edge, not `W_UNSPACED_ARROW`); §7.1 (the `W_MALFORMED_CITATION` row) |
| `citation-unclosed-target` | 2026-11-04 | S6 [citation-grammar] (an unclosed citation's target: after the arrow and `CitationWs`, the text up to the first whitespace, `,`, `;`, `(`, the next arrow or the end of the stream) |
| `comma-relation-clause` | 2026-11-02 | S6 [citation-grammar] EBNF (`OtherClause` admits commas before a relation-only clause) and S6 [citation-grammar] (lint quotes the relation, not the commas) |
| `citation-block-needs-target` | 2026-11-04 | S6 [citation-grammar] EBNF (`TargetClause` and `OtherClause` replace `Clause` and `EmptyClause`; `CitationBlock` holds at least one `TargetClause`, so `[-> (refutes)]` does not match it) |
| `unspaced-arrow-whitespace` | 2026-11-04 | S6 [citation-grammar] advisory (the character after the arrow: anything `CitationWs` does not match) |
| `lint-error-codes` | 2026-11-04 | S5 [compiler-linter-split] (`W_` warnings vs lint's `E_` errors and their exit codes) |
| `lint-discovered-missing-spec` | 2026-11-05 | S5 [compiler-linter-split] (lint's `E_FILE_NOT_FOUND` also for a path workspace discovery finds that is a dangling or looping link) |
| `citation-inert-path` | 2026-11-06 | S6 [citation-grammar] (a list item whose path holds an inert part of the inline prose stream or an escaped or entity-encoded bracket is not a `Target`) |
| `conformance-format` | 2026-11-20 | *Conformance* (a `json expected` block is a conformance example; the rule text wins over a block; reading an expected block) |
| `conformance-example-files` | 2026-11-20 | §1.1 (one example per form); one example per rule in each rule section; §7 (one example per risk); X1 [single-document-example] (the graph output is an expected block); X2 [workspace-example] (the planned output marked illustrative; the current output) |
| `conformance-triage-1` | 2026-11-20 | S1 [canonical-id] steps 2, 4 and 6 (no transliteration; the digest's input; truncate before the hyphen); S5 [compiler-linter-split] (which `Strong` spans the header checks read); S6 [citation-grammar] and FR2 [id-collision] (a citation that binds to no node keeps its edge and ref); S12 [qualifier-policy] (a `lint` warning; a type with no list accepts any qualifier); S15 [data-model] (`topic`, `line`, `refs`); EC1 [root-level-citation] (no source node) |
| `conformance-triage-2` | 2026-11-20 | *Conformance* (the packaged config, the conformance file); §1 F4 row and FR3 [cross-file-resolution] (an untyped citation's target is checked in workspace mode only); S5 [compiler-linter-split] and S7 [edge-block-grammar] (`W_UNQUOTED_PATH_WITH_SPACES` replaces `W_MALFORMED_EDGE`; the lines beside a valid edge line); S8 [scope-stack] (a header in a blockquote); S11 [config-contract] (a set key replaces the packaged value; exact names; the effective `containment_defaults`); S12 [qualifier-policy] (`[Speculative]`; `check --strict-qualifiers`); S13 [containment-precedence] (the first of tied rules wins); S14 [immutable-syntax] (unread keys; frontmatter); S15 [data-model] (orphan edges; refs); S16 [path-provenance] (the `<file>:root` label; unbound ref keys); FR4 [invisible-breakage]; §7 *Diagnostic reporting* (what counts against `E_ORPHAN_NODE`; one finding per citation; untyped targets in workspace mode); EC1 [root-level-citation] (orphan edges); EC6 [file-qualified-citation] (unbound and rerouted citations); EC7 [alert-in-blockquote] |
| `conformance-triage-3` | 2026-11-21 | EC6 [file-qualified-citation] item 1 and the paragraph after the list (a file-qualified citation of a missing file binds to the node its bare target names, if one declares it; the file is checked, never used to find the node); FR3 [cross-file-resolution] example (why that citation binds to no node) |
| `conformance-triage-4` | 2026-11-21 | S5 [compiler-linter-split] (`W_EMPHASIS_HEADER` looks only at an emphasis span that is the first child of its block; `W_UNQUOTED_PATH_WITH_SPACES` replaces `W_MALFORMED_EDGE` only on an `[edge:` line in a blockquote) |
| `conformance-triage-5` | 2026-11-21 | S1 [canonical-id] (`slugify` of the type); S3 [alias-resolution] (exact matching; an alias equal to its own ID); S4 [header-grammar] (whitespace before the colon; decoded whitespace before the span; a decoded colon; the payload text); S6 [citation-grammar] (the grammar after dropped items); S14 [immutable-syntax] (frontmatter); §7 *Diagnostic reporting* (what one finding is); EC6 [file-qualified-citation] (an ambiguous target's file part; which file a file part names) |
| `conformance-triage-6` | 2026-11-21 | S4 [header-grammar] (`ColonWs`: any whitespace before the colon); S14 [immutable-syntax] (frontmatter on the document's lines) |
| `rc-config-schema` | 2026-11-21 | §5 S11 [config-contract] (the `relation_classes` key; the example config) |
| `rc-default-causal` | 2026-11-21 | §5 S11 [config-contract] (a relation `relation_classes` does not name is `causal`; the packaged config sets no classes); S17 [causal-acyclicity] |
| `rc-config-validation` | 2026-11-21 | §5 S11 [config-contract] (the two class values; names not checked against `relations`; not part of the relation vocabulary) |
| `rc-mixed-cycle` | 2026-11-21 | S17 [causal-acyclicity] (acyclicity holds on the causal subgraph; a cycle closed by a flow edge is not a finding) |
| `rc-command-scope` | 2026-11-21 | S17 [causal-acyclicity] item 4 (a flow edge counts against `E_ORPHAN_NODE`) |
| `rc-flow-cycle-report` | 2026-11-21 | S17 [causal-acyclicity] (a flow cycle is not a `check` finding) |
| `rc-spec-placement` | 2026-11-21 | S17 [causal-acyclicity] (new rule); S10 [hierarchy-dag-separation] item 1 (flow edges); §7 *Diagnostic reporting* and §7.1 (`E_CYCLE` on the causal subgraph, enforced by S17 [causal-acyclicity]) |
| `nm-syntax` | 2026-11-21 | §1 (the F7 [metadata-line] row and example); S18 [metadata-grammar] (new rule); S7 [edge-block-grammar] and S5 [compiler-linter-split] (an `[meta:` line beside an F6 line is not `W_MALFORMED_EDGE`); S14 [immutable-syntax] (the F7 delimiter); FR5 [markdown-pattern-collision] (the `[meta:` prefix) |
| `nm-attach` | 2026-11-21 | S18 [metadata-grammar] item 4 (the active node; none at root level) |
| `nm-duplicate-key` | 2026-11-21 | S18 [metadata-grammar] item 5 (first value kept; `W_DUPLICATE_METADATA_KEY`) |
| `nm-value-raw` | 2026-11-21 | S18 [metadata-grammar] item 3 (the value as written in the source) |
| `nm-config-schema` | 2026-11-21 | §5 S11 [config-contract] (the `metadata` key, its shape and per-type merge) |
| `nm-codes` | 2026-11-21 | S19 [metadata-policy] (new rule); S5 [compiler-linter-split] (the metadata codes); §7.1 (six rows) |
| `nm-ir-field` | 2026-11-21 | S15 [data-model] (`Node.metadata`, values as strings) |
| `nm-conformance-field` | 2026-11-21 | The conformance paragraph *Reading an expected block* (the `metadata` node field) |
| `nm-step1-detail` | 2026-11-21 | S18 [metadata-grammar] (`W_MALFORMED_METADATA` on any `[meta:` line outside an F6-eligible paragraph; no citation lint on a valid F7 line); S19 [metadata-policy] items 3 and 6 (the `kind` patterns; one finding per node and key); §5 S11 [config-contract] (`values` holds strings; names not checked) |
| `nm-spec-placement` | 2026-11-21 | S2 [id-invariance] (metadata independence); §5.4 S19 [metadata-policy] placed after S14 [immutable-syntax], so no section is renumbered |
| `rk-keyword` | 2026-12-03 | §1 (the F8 [ref-citation] row and example: `[ref: @a, @b]`, a reference that adds no edge); S6 [citation-grammar] *Expansion Rules* (the keyword form); S14 [immutable-syntax] (the `[ref: ...]` delimiter) |
| `rk-grammar` | 2026-12-03 | S6 [citation-grammar] EBNF (`Citation`, `RefBlock`, reusing `TargetList` and `Target`) and text (the `[ref:` opener, lowercase only; whitespace after the colon optional; dropped and empty list items; a relation or a `;` makes a malformed reference citation, no ref and no edge, one `W_MALFORMED_CITATION`; the last opener before `]`, arrow or `[ref:`; an unclosed `[ref:`; the lead sentence; the same meaning as F4 [untyped-citation]; *Inline prose stream* and *Literal*); S4 [header-grammar] (softbreak normalization: F8 not normalized); S5 [compiler-linter-split] and §7.1 (`W_MALFORMED_CITATION`: an unclosed `[ref:`, a malformed reference citation); S7 [edge-block-grammar] (path constraint); S15 [data-model] (F8 ref sites; a site's line is its opener's); S18 [metadata-grammar] item 3 (a reference citation in a value); FR3 [cross-file-resolution], FR6 [code-fence-isolation] rule 2 and §7 *Diagnostic reporting* (a reference citation is an untyped citation for findings) |
| `rk-old-form` | 2026-12-03 | §1 (the intro and the F4 [untyped-citation] row: the older form, still valid, same meaning); S6 [citation-grammar] *Hint* (the untyped arrow citation parses as before; lint hints toward `[ref:]`) |
| `rk-hint-level` | 2026-12-03 | S5 [compiler-linter-split] (hints: the `H_` level, `H_UNTYPED_ARROW`, never counted by `--strict-lint`); S6 [citation-grammar] *Hint* (when it fires, its line, the replacement, a mixed block split); §7 *Diagnostic reporting* (a hint is no `check` finding); §7.1 (code classes; the `H_UNTYPED_ARROW` row); *Conformance*, *Reading an expected block* (`lint` lists hints); the examples whose input holds an untyped arrow citation (their `lint` gains `H_UNTYPED_ARROW`) |
| `rk-docs` | 2026-12-03 | §1 (F8 [ref-citation] recommended, F4 [untyped-citation] the older form); the F4 [untyped-citation], EC1 [root-level-citation], X1 [single-document-example] and X2 [workspace-example] examples (inputs kept, the hint named) |
| `rk-names` | 2026-12-03 | §1 (the slug `ref-citation`); S6 [citation-grammar] heading (F8 [ref-citation] is part of S6); EC1 [root-level-citation], EC3 [multi-target-citation], EC5 [alias-citation] and EC6 [file-qualified-citation] (each states that it applies to a reference citation) |
| `rk-spec-choices` | 2026-12-03 | *Conformance*, *Reading an expected block* (`lint` lists hints) and the examples whose input holds an untyped arrow citation (their `lint` gains `H_UNTYPED_ARROW`); S6 [citation-grammar] *No relation, no clause in `[ref:`* (a relation or any `;` makes the whole bracket malformed: no ref, no edge, one `W_MALFORMED_CITATION` at its `[ref:` line, only when it holds a valid target, else prose), *Reference citation* (the opener exactly `[ref:`; `[Ref:`, `[REF:`, `[ ref:`, `[ref :`, `[refs:` prose with no warning) and *Hint* (one `H_UNTYPED_ARROW` per arrow citation, at the arrow's line, with the exact rewrite; none in code, metadata values, HTML comments, malformed or unclosed citations) |
| `rk-review-rulings` | 2026-12-03 | S6 [citation-grammar] *Hint* (no hint for an arrow citation with a dropped list item or a relation-only clause; one wording of its condition, also in S5 [compiler-linter-split], §7.1 and *Reading an expected block*; the quote and the rewrite format), *No relation, no clause in `[ref:`* (a relation anywhere in the bracket; the order in which a `[ref:` bracket is read), *Reference citation* (whitespace after the colon is `CitationWs`, as after an arrow, unlike `[meta:`; the opener in one run of text), *Inline prose stream* (*Opener*) and the lead sentence (a `[ref:` bracket dropped only when it holds a valid target; arrow brackets as before); S7 [edge-block-grammar] normative path constraint (no `[->`, `[→` or `[ref:` in a citation's path); the five examples that gave both `W_MALFORMED_CITATION` and `H_UNTYPED_ARROW` (the hint removed) |
| `cn-direction` | 2026-12-04 | §4.6 S20 [indentation-guards] (new rule: declaration-shaped text, indentation and a list item's content indentation; `W_CONTINUATION_HEADER`, `W_MISALIGNED_INDENT` and `W_INDENTED_CODE_HEADER` as lint warnings that change no graph), placed after S10 [hierarchy-dag-separation] so no section is renumbered; S5 [compiler-linter-split] (the guards in the warning list); EC7 [alert-in-blockquote] (a declaration on the line after an alert marker draws `W_CONTINUATION_HEADER`; the example `alert-in-blockquote-3` gains it); §7.1 (the `planned` status; three `planned` rows) |
| `cn-fr6` | 2026-12-04 | FR6 [code-fence-isolation] rule 1 (code stays invisible to the graph walker; `lint` reads indented code for `W_INDENTED_CODE_HEADER` only, fenced code never); S20 [indentation-guards] item 3; the example `code-fence-isolation-2` (its `lint` gains `W_INDENTED_CODE_HEADER`) |
| `cn-guard-choices` | 2026-12-04 | §4.6 S20 [indentation-guards] (*Columns and indentation*: columns counted from the line start, tab stops every 4, a `>` that takes one column of a following tab, indentation counted in the frame of the item's innermost blockquote, M the marker's column, a blank line of a blockquote, the empty item; item 1: the `Paragraph` node's first line, no shape on a line that starts inside a code span, link, image or inline HTML, the paragraph's first line read as usual, a line `>` in the message's advice; item 2: any list item, an enclosing one included, only an item whose every blockquote holds the line, the empty item and its message, the message's indentations in the item's frame); FR6 [code-fence-isolation] rule 1 (code is not read for its content); §7 *Diagnostic reporting* and FR4 [invisible-breakage] (a code not emitted is reserved or planned); the examples `indentation-guards-7`, `-15`, `-16`, `-17`, `-19` and `-22` (prose made explicit) and `indentation-guards-30` to `-44` (new) |
| `cn-coverage` | 2026-12-04 | §4.6 S20 [indentation-guards] (*Shapes*: heading-shaped, citation-shaped, edge-shaped and metadata-shaped lines; item 1 also reports a heading-shaped continuation line; item 3 reports all five shapes in indented code, one warning per line, with a message for each shape; a `#` comment in indented code is heading-shaped); S5 [compiler-linter-split] and §7.1 (the guards' descriptions); FR6 [code-fence-isolation] rule 1 (`lint` reads indented code for these shapes only, fenced code never; no other warning or hint reads code); S7 [edge-block-grammar] (`>` and five spaces: no edge, and `W_INDENTED_CODE_HEADER`); the examples `indentation-guards-26`, `edge-block-grammar-4` and `metadata-grammar-10` (their `lint` gains `W_INDENTED_CODE_HEADER`) and `indentation-guards-28`, `-29` and `-45` to `-50` (new) |
| `alias-canonical-collision` | 2026-10-18 | S3 [alias-resolution], §7.1 (an alias equal to another node's canonical ID is fatal `E_DUPLICATE_NODE_ID`; an unowned canonical-form alias is valid) |
| `ambiguous-alias-citation` | 2026-10-18 | FR2 [id-collision] (a citation to an alias declared by more than one node is `E_AMBIGUOUS_TARGET`) |
| `utf8-bom` | 2026-12-19 | S14 [immutable-syntax] (one leading U+FEFF is an encoding signature, removed before parsing and linting; line numbers unchanged; U+FEFF elsewhere is content) |
| `inert-inline-lines` | 2026-12-19 | S7 [edge-block-grammar] (the inert line: a line that starts inside an inert part of S6 [citation-grammar] *Inert* opened on an earlier line is never F6, lazy or not, and never `W_MALFORMED_EDGE`; link text and emphasis stay prose; CommonMark decides where a construct opens, also in an `EdgePath`); S6 [citation-grammar] *Inert* (the whole parenthesised part of an inline link or image, from `(` to `)`, and the whole of an inline HTML tag, whitespace included, and an HTML comment); S5 [compiler-linter-split] (`W_MALFORMED_EDGE`: never on an inert line); S18 [metadata-grammar] item 1 (an inert line is not F7), item 3 (a backtick or `<` in a value can make later lines inert) and *Advisory* (`W_MALFORMED_METADATA`: never on an inert line); the examples `code-fence-isolation-13` to `-25` (new) |

The pass-1 fixes H14e (§4.3 step 3, the relation is resolved after the pop) and H14f (§4.2, candidates are committed only at document end) changed the illustrative code and walkthrough.
