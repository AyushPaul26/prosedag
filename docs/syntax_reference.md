# Syntax Reference — ProseDAG: Embedded DAGs in CommonMark

For authoring ProseDAG Markdown documents. For the formal parser specification, EBNF grammars, and AST state machine, see `docs/specification.md`

ProseDAG enables directed acyclic graphs (DAGs) to be embedded directly into standard CommonMark documents without breaking native typography. All constructs render seamlessly in standard Markdown viewers (GitHub, Obsidian, VS Code) as run-in headers, lists, and blockquotes.

The parser recognizes **eight syntactic forms**:

| Form | Name | Syntax Pattern | Graph Outcome |
| :--- | :--- | :--- | :--- |
| **F1 [`node-declaration`]** | **Node Declaration** | `**Type (Topic):** Body...`<br>`**Type (Topic) [@Alias]:** Body...` | Emits **Node** (`@type:topic-slug`) with optional alias tags. |
| **F2 [`qualified-declaration`]** | **Qualified Node Declaration** | `**Type [Qualifier] (Topic):** Body...`<br>`**Type [Qualifier] (Topic) [@Alias]:** ...` | Emits **Node** (`@type:topic-slug`) and stores `Qualifier` in `Node.qualifier`. |
| **F3 [`containment-edge`]** | **Containment Edge** | Lexical nesting (sub-bullets, section scope) | Emits directed **Edge** (`Parent -> Child`) with configured default relation; populates `parent_id` and `children_ids`. |
| **F4 [`untyped-citation`]** | **Untyped Citation** (older form of F8 [ref-citation]) | `[-> @target]` or `[→ @target]` | Emits **Ref Entry** in citation index; creates **no** graph edge. Still valid; `lint` hints toward F8 [ref-citation]. |
| **F5 [`typed-citation`]** | **Typed Citation** | `[-> @target (rel)]` or `[→ @target (rel)]` | Emits directed dependency **Edge** (`Enclosing Node -> Target`). |
| **F6 [`cross-boundary-edge`]** | **Cross-Boundary Edge** | `> [edge: rel] -> target` | Emits directed **Edge** from active node in scope to `target`. |
| **F7 [`metadata-line`]** | **Metadata Line** | `> [meta: key] value` | Stores `value` under `key` in `Node.metadata` of the active node in scope; emits no edge and no ref. |
| **F8 [`ref-citation`]** | **Reference Citation** (recommended) | `[ref: @target]` or `[ref: @target1, @target2]` | Emits **Ref Entry** in citation index, as F4 [untyped-citation]; creates **no** graph edge. |

---

## 1. Node Declarations (Forms F1 [node-declaration] & F2 [qualified-declaration])

Node declarations must appear inside a **`Strong` (bold)** inline AST span as the first non-whitespace element of a paragraph, list item, or heading.

### F1 [node-declaration] — Standard Node Declaration
```markdown
**Decision (Storage Engine Choice):** We select LMDB as the primary storage engine.
```
* **Node ID:** `@decision:storage-engine-choice`
* **Aliases:** Optional public shortcodes can be declared after the topic:
  ```markdown
  **Decision (Storage Engine Choice) [@DEC-01]:** We select LMDB...
  ```
  Both `@decision:storage-engine-choice` and `@DEC-01` resolve to the same node in the workspace symbol table.

### F2 [qualified-declaration] — Qualified Node Declaration
Types can be further classified with a bracketed qualifier preceding the topic:
```markdown
**Sub-question [Empirical] (Cache Hit Rate) [@OQ-01]:** What is the p99 hit rate under burst writes?
```
* **Node ID:** `@sub-question:cache-hit-rate` (qualifiers do not affect ID generation).
* **Qualifier:** Stored directly in `Node.qualifier = "Empirical"`.
* **Disambiguation Rules:**
  1. `[...]` before parentheses is strictly the **Qualifier** (cannot begin with `@`).
  2. `(...)` is strictly the **Topic**.
  3. `[...]` after parentheses is strictly an **Alias** and must begin with `@` (e.g., `[@OQ-01]`).

### Header Parsing Invariants
* **Terminal Delimiter:** The colon `:` must terminate the `Strong` span (`**Type (Topic):**`) or appear as the immediately adjacent sibling token (`**Type (Topic)**:`). Bold spans lacking a colon are treated as ordinary prose emphasis.
* **Nested Parentheses:** Topics may contain balanced nested parentheses:
  ```markdown
  **Decision (Eviction Policy (LRU)):** Use least-recently-used eviction.
  ```
* **Code Spans:** Inline code spans inside topics are preserved in the slug and topic string:
  ```markdown
  **Decision (`LMDB` Engine):** Directly maps memory pages.
  ```
  *(Topic: `"LMDB Engine"`, ID: `@decision:lmdb-engine`)*

---

## 2. Structural Containment (F3 [containment-edge])

Hierarchical parent-child relationships are inferred directly from CommonMark indentation and AST lexical scope:

```markdown
**Decision (Storage Architecture):** Primary design selection.

* **Risk (Memory Preallocation):** May exhaust virtual address spaces.
* **Constraint (Zero Copy Requirement):** Must not copy buffer memory across FFI.
```

* **Containment Edge:** The parser automatically connects the active parent to the child (`@decision:storage-architecture` $\to$ `@risk:memory-preallocation`) using the relation defined in `containment_defaults`.
* **Structural Index:** Every node records its lexical parent in `Node.parent_id` and all contained items in `Node.children_ids`.
* **Explicit Supersession Rule (S9 [supersession]):** If a child contains an explicit typed citation back to its parent (e.g., `[-> @decision:storage-architecture (threatens)]`), the implicit containment edge is suppressed. This prevents 2-cycles ($P \leftrightarrow C$) by construction while preserving the structural index hierarchy.
* **ScopeStack Lifecycle:** Paragraph declarations set the active `SECTION_LEAD`. Subsequent list items attach to the immediately preceding lead. Untyped explanatory prose paragraphs do not sever containment.

---

## 3. Citations & Explicit Edges (Forms F8 [ref-citation], F4 [untyped-citation], F5 [typed-citation] & F6 [cross-boundary-edge])

Citations accept both ASCII `->` and Unicode `→` arrows interchangeably. An arrow means an edge: a reference that adds no edge is written `[ref: @target]` (F8 [ref-citation]). The arrow with no relation (F4 [untyped-citation], `[→ @target]`) is the older form of the same reference: it is still valid and means exactly what `[ref: ...]` means, and `prosedag lint` hints toward `[ref: ...]` (`H_UNTYPED_ARROW`, below).

### F8 [ref-citation] — Reference Citation (Soft Reference, keyword form)
<!-- example: fragment -->
```markdown
Telemetry data can be inspected in [ref: @benchmark-telemetry].
See also [ref: @claim:latency-sla, @claim:throughput-sla].
```
* **Grammar (S6 [citation-grammar], `RefBlock`):** `'[' 'ref:' CitationWs TargetList CitationWs ']'`. The target list is the one of an arrow citation: comma-separated `Target`s, each `@id`, an alias, or `file.md#@id`. There is no relation and no `;` clause.
* **Opener:** exactly `[ref:`: lowercase `ref`, the colon right after it. Whitespace after the colon is optional and may hold a line break, so `[ref:@a]`, `[ref:   @a]` and a citation wrapped across two lines are the same. `[Ref: @a]`, `[REF: @a]`, `[ ref: @a]`, `[ref : @a]`, `[refs: @a]` and `[*ref*: @a]` are prose, with no ref and no warning.
* **Effect:** each target adds one ref site at the line of the `[ref:`, with the enclosing node as its source (none at root level). It creates **zero graph edges** and supersedes nothing. Targets bind to canonical IDs, aliases and files, and are checked, as an untyped citation's are (`prosedag refs` shows them; in a workspace an undeclared target is `E_TARGET_NOT_FOUND`).
* **Where:** inline in prose, list items and headings. Code spans and fences are inert (FR6 [code-fence-isolation]); so is a `[ref: ...]` in a `> [meta: ...]` value.
* **No spacing warning:** `W_UNSPACED_ARROW` is about arrows; `[ref:@a]` draws none.

Malformed cases. A bracket with no valid target is prose, with no warning: `[ref: junk]`, `[ref: @REQ#3]`, `[ref: ]`. A bracket with a valid target and also a relation or a `;` is a malformed reference citation: it gives no ref and no edge, and `lint` reports one `W_MALFORMED_CITATION` at its line. A relation is never allowed in `[ref:`, so `ref` cannot become a second way to write an edge; write a typed citation (F5) for an edge:
<!-- example: invalid -->
```markdown
**Claim (Latency SLA):** p99 stays under 200 ms. [ref: @claim:throughput-sla (supports)]
```
* A relation or a `;` anywhere in the bracket makes the whole bracket malformed: `[ref: @a (supports)]`, `[ref: @a, @b (supports)]`, `[ref: @a; @b]`.
* A list item that is not a target, beside a valid one, is dropped: `[ref: @a, junk]` cites `@a` and `lint` reports `junk` as `W_MALFORMED_CITATION`.
* An unclosed `[ref: @a` (no `]` after it, a valid target following) gives no ref and is `W_MALFORMED_CITATION`.

### F4 [untyped-citation] — Untyped Citation (Soft Reference, older form)
The arrow with no relation records a reference exactly as `[ref: ...]` does. It stays valid, but `lint` reports each one as the hint `H_UNTYPED_ARROW` and prints the `[ref: ...]` to write instead:
<!-- example: fragment -->
```markdown
Telemetry data can be inspected in [-> @benchmark-telemetry].
See also [→ @claim:latency-sla, @claim:throughput-sla].
```
* Records the reference in the document citation index (`prosedag refs`; `refs --json` shows the declared node each target resolves to).
* **Creates zero graph edges** and does not alter DAG topology.
* **Hint `H_UNTYPED_ARROW`:** `lint` prints one hint per arrow citation that has a target in a clause with no relation, at the arrow's line, with the exact rewrite: `[-> @a, @b]` becomes `[ref: @a, @b]`; a mixed block `[-> @a (supports); @b]` is split into `[-> @a (supports)] [ref: @b]`. A hint is advisory: `lint` counts it apart from warnings (`N warning(s), M hint(s)`) and `--strict-lint` ignores it. An arrow citation that also has a dropped list item or a relation-only clause draws `W_MALFORMED_CITATION` and no hint until it is fixed. There is no hint in code, in a metadata value, in an HTML comment or for a `[ref: ...]`.

### F5 [typed-citation] — Typed Citation (Explicit Dependency)
When a relation is provided in parentheses, a directed graph edge is emitted from the immediate enclosing node to the target:
```markdown
**Claim (Read SLA):** Guarantees sub-millisecond p99 latency.
[-> @constraint:zero-copy-requirement, @evidence:benchmarks (depends_on)]
```
* **Shared Relations:** Comma-separated targets share a relation clause:
  `[-> @node-a, @node-b (supports)]` $\to$ emits two edges with relation `supports`.
* **Mixed Relations:** Semicolons separate distinct clauses:
  `[-> @node-a (supports); @node-b (refutes)]` $\to$ emits two edges with distinct relations.

### F6 [cross-boundary-edge] — Cross-Boundary Edge (Anchor Block)
Dedicated blockquote blocks specify directed edges from the active node in scope across sections or documents:
```markdown
**Decision (Raft Consensus Layer):** Embed Raft to serialize partition events.

> [edge: implements] -> specs/governance.md#@AUD-01
> [edge: resolves] -> specs/governance.md#@OQ-GOV.1
```
* **Normative Path Constraint:** Target file paths match `[^#\s]+` (whitespace is forbidden). Use hyphens or underscores in filenames (e.g. `specs/core-system.md#@node`).

### F7 [metadata-line] — Node Metadata
Blockquote lines of the form `> [meta: key] value` attach facts about the active node in scope (the node an F6 edge would start from), one per line, beside or instead of `> [edge: ...]` lines (S18 [metadata-grammar]):
```markdown
**Decision (Raft Consensus Layer):** Embed Raft to serialize partition events.

> [meta: status] accepted
> [meta: owner] storage-team
> [edge: implements] -> specs/governance.md#@AUD-01
```
* **Key:** lowercase, `[a-z][a-z0-9_-]*`. **Value:** the rest of the line, as written (no inline markup is read, and a citation inside a value is just text).
* **First value wins:** a key given twice on one node keeps its first value.
* **No graph effect:** a metadata line gives no edge and no ref, and never changes an ID. A line with no active node attaches to nothing.
* **Where it shows up:** `NodeAttr.metadata` and the `metadata` object of each node in `export --format json`.

---

## 4. Identifier Construction Scheme (S1 [canonical-id] to S3 [alias-resolution])

$$\text{Canonical ID} = \texttt{@} + \text{slugify}(\text{Type}) + \texttt{:} + \text{slugify-capped}(\text{Topic}, 64)$$

### Algorithm `slugify-capped(Topic, 64)`
1. Unicode Normalization Form KC (NFKC) is applied.
2. Lowercased; each run of characters outside `a-z0-9` becomes one hyphen (`-`). There is no transliteration: `Café Crème` gives `caf-cr-me`.
3. Consecutive hyphens are collapsed; leading/trailing hyphens are stripped.
4. If length $\le 64$, return string.
5. If length $> 64$, slice to 64 chars. If a hyphen exists at index $\ge 32$, truncate before that hyphen (preserving word boundary). Otherwise, strictly truncate at 64 characters.
6. **Non-Latin / Symbol Topics:** If the slug is empty (e.g., pure CJK or symbols), it returns `u-` followed by the first 8 characters of the lowercase SHA-256 hex digest of the topic's UTF-8 bytes, trimmed and NFKC-normalized but not lowercased (`日本語` gives `u-77710aed`), ensuring deterministic, distinct IDs.

### Invariants
* **No File Paths in IDs:** IDs contain only semantic type and topic slugs. Moving or renaming a file does not break incoming citations.
* **No Heading Nodes:** Untyped headings (`# Title`) are lexical delimiters and are **never** emitted as nodes in `ir.nodes`.

---

## 5. Configuration Contract (`graph_config.json`)

Project rules, vocabularies, and containment mappings are defined in `graph_config.json`. The packaged default is `prosedag/parsers/graph_config.json`; the shape and an example config are in the spec, S11 [config-contract], and the order in which containment rules match is S13 [containment-precedence].

- `types`: the node types; `**Type (Topic):**` declares a node only when `Type` is listed.
- `qualifiers`: the qualifiers allowed per type (F2 [qualified-declaration]).
- `relations`: the relation vocabulary `lint` checks typed citations and edge blocks against.
- `relation_classes`: the class of a relation, `causal` (the default) or `flow`; cycle checks use causal edges only (S17 [causal-acyclicity]).
- `containment_defaults`: the relation a nested child gets from its parent (F3 [containment-edge]).
- `metadata`: an optional schema of the F7 [metadata-line] keys per type (or `"*"`): each key maps to `{}` (any string), `{"values": [...]}` or `{"kind": "string" | "integer" | "number" | "boolean" | "date"}` (S11 [config-contract], S19 [metadata-policy]). The packaged config sets none, so nothing is checked by default. `lint` warns `W_UNKNOWN_METADATA_KEY` and `W_INVALID_METADATA_VALUE`; `check --strict-metadata` reports them as `E_UNKNOWN_METADATA_KEY` and `E_INVALID_METADATA_VALUE`.

---

## 6. Syntax Isolation Guarantees (FR6 [code-fence-isolation], S14 [immutable-syntax])

* **Code Fences:** Contents of fenced code blocks (```` ``` ````) and indented code blocks are completely invisible to the graph walker.
* **Top-Level Backticks:** Syntax wrapped in backticks (e.g. `` `**Decision (Topic):**` `` or `` `[-> @node]` ``) is inert literal text.
* **Alert Callouts:** Markdown alerts like `> [!NOTE]` and `> [!WARNING]` lack `Strong` delimiters and `(Topic)`; they are treated as ordinary blockquotes and never emit nodes or edges.
* **Frontmatter Exclusion:** YAML frontmatter blocks (`--- ... ---`) are excluded from graph parsing; source line numbers in diagnostics maintain 1:1 parity with the file on disk.
