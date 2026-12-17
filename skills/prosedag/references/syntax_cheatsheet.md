# proseDAG Syntax Cheatsheet

Compact reference for authoring valid proseDAG Markdown (CommonMark AST-based).

## The 8 Syntactic Forms

| Form | Name | Pattern | Effect |
|---|---|---|---|
| **F1** | Node declaration | `**Type (Topic):** Body...`<br>`**Type (Topic) [@Alias]:** Body...` | Declares `@type:topic-slug` (+ optional alias). |
| **F2** | Qualified declaration | `**Type [Qualifier] (Topic):** Body...` | Declares `@type:topic-slug` with `qualifier`. |
| **F3** | Containment edge | Nested list / section lead scope | Emits `parent -> child (default_rel)`. |
| **F4** | Untyped citation *(older form)* | `[-> @target]` | Ref entry only, no edge. Prefer F8 (`lint` hints `H_UNTYPED_ARROW`). |
| **F5** | Typed citation | `[-> @target (rel)]` | Emits `enclosing_node -> @target (rel)`. |
| **F6** | Cross-boundary edge | `> [edge: rel] -> [file#]@target` | Emits `active_node -> target (rel)`. |
| **F7** | Metadata line | `> [meta: key] value` | Attaches `key: value` to active node; no edge/ref. |
| **F8** | Reference citation *(preferred)* | `[ref: @target]` or `[ref: @a, @b]` | Ref entry only, no edge. No relation or `;` allowed. |

Both ASCII `->` and Unicode `→` work in F4–F6.

## Header Invariants

- The opening `**` must be the **first non-whitespace token** of the paragraph, list item, or heading.
- A colon `:` must end the bold span (`**Type (Topic):**`) or immediately follow it (`**Type (Topic)**:`).
- Bracket disambiguation: `[Qualifier]` precedes `(Topic)` and never starts with `@`; `[@Alias]` follows `(Topic)` and always starts with `@`.
- Balanced nested parentheses and inline code spans are allowed inside topics: `**Decision (`mmap` Cache (LRU)):**`.

## Citations & Cross-Boundary Edges

- **Shared relation:** `[-> @a, @b (supports)]` emits two edges with `supports`.
- **Mixed relations:** `[-> @a (supports); @b (threatens)]` separates clauses with `;`.
- **Cross-file targets:** `specs/auth.md#@requirement:mfa` (target filenames cannot contain whitespace).
- **Explicit supersession:** If a child node explicitly cites its structural parent (e.g., `[-> @parent (threatens)]`), the implicit containment edge `parent -> child` is automatically suppressed—no 2-cycle is created.

## ScopeStack Rules

1. **Untyped headings sever scope:** `# Heading` closes prior paragraph and list-item scopes (and same/deeper typed headings at top level). Never place a `> [edge: ...]` block after an untyped heading unless a new node is declared under it (otherwise `E_ORPHAN_EDGE`).
2. **Paragraph lead persistence:** A paragraph node sets the active section lead; subsequent lists attach to it until a new top-level heading or paragraph node replaces it.
3. **Loose list items:** A node declared in a second paragraph of a list item attaches to that list item's node, not the section heading.
4. **Containment direction:** Structural containment edges are always stored `parent -> child (relation)` using the child type's entry in `containment_defaults`.

## Canonical IDs

- Format: `@<slugify(Type)>:<slugify-capped(Topic, 64)>` (NFKC, lowercased, non-`[a-z0-9]` runs collapsed to `-`).
- Topics >64 chars truncate at a hyphen boundary >=32 if present, else at 64. Keep topics **2–4 words (<30 chars)** to avoid truncation ambiguity.
- Moving or renaming a file never changes canonical IDs.

## Configuration (`graph_config.json`)

Allowed top-level keys:
- `types`: recognized node types.
- `qualifiers`: allowed qualifiers per type (F2).
- `relations`: allowed edge relations checked by `lint`.
- `relation_classes`: `"causal"` (default) or `"flow"`; `cycles`/`chain` check causal edges only.
- `containment_defaults`: default relation for F3 containment edges.
- `metadata`: optional per-type (or `"*"`) schema for F7 keys (`{}`, `{"values": [...]}`, or `{"kind": "string|integer|number|boolean|date"}`).

## Isolation Guarantees

- Code fences, indented code blocks, inline backticks, HTML comments, YAML frontmatter, and alert callouts (`> [!NOTE]`) are inert—they emit no nodes, edges, or refs, while line numbers stay 1:1 with the file on disk.
