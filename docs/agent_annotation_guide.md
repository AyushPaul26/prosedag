# Agent Annotation Guide

> How an AI agent converts an unannotated prose document into ProseDAG-annotated Markdown.

---

# Part 1: Agent Guide

## Phase 1: Semantic Entity Extraction & Sparsity Filtering

### 1.1 Authoritative Schema Binding

The agent does not search the filesystem for configuration files. The inline schema provided in the prompt is the **authoritative compilation target**. Any node type or relation not in that inline specification is invalid and will trigger compilation failure.

### 1.2 The Sparsity Threshold Heuristic

LLMs tend to over-annotate, turning introductory paragraphs, section overviews, and transitional commentary into nodes.

**The Downstream Invalidation Heuristic:** A sentence qualifies as a graph node *if and only if* removing it would semantically invalidate or topologically disconnect a downstream requirement, decision, claim, or mitigation. If a sentence merely provides background, rhetorical framing, or narrative context, it **must remain plain Markdown prose**.

---

## Phase 2: Identifier Registry & LLM-Safe Slugification

### 2.1 The 4-Word / 30-Character Safety Rule

CommonMark slugification algorithms specify character-exact truncation rules at positions 32 and 64. Large Language Models approximate character counts and cannot reliably compute word boundaries at exact byte offsets.

**The Safety Rule:** The agent must formulate topics that are strictly **2 to 4 words** and **under 30 characters**.

*Example:* Rather than `**Decision (Implementation of Embedded Key-Value Storage Architecture):**` (which triggers character-offset truncation), use `**Decision (Storage Engine):**` → `@decision:storage-engine`. This eliminates truncation ambiguity entirely.

### 2.2 Hub Node Alias Assignment

Any node that serves as a root objective or receives more than one cross-cutting citation must be assigned an explicit, short public alias (e.g., `[@GOAL-SLA]`, `[@DEC-ROUTER]`).

---

## Phase 3: Structural Hierarchy vs. Causal Edges

### 3.1 ScopeStack Lexical Invariants

To prevent structural orphan errors (`E_ORPHAN_EDGE`) and incorrect parentage, the agent must adhere to five AST traversal invariants:

1. **Untyped Headings Sever Scope:** An untyped heading (e.g., `## Performance Benchmarks`) closes every scope it ends: the paragraph and list-item nodes before it, and, at top level, any typed heading of the same or a deeper level. At top level, only a typed heading of a higher level still encloses what follows. A F6 [cross-boundary-edge] cross-boundary block (`> [edge: rel] -> ...`) placed after an untyped heading with no node declared under it and no enclosing typed heading has no source node: `check` reports it as `E_ORPHAN_EDGE`. Inside a list item, an untyped heading severs scope until that item closes; heading levels carry no scope there, so a typed heading of any level outside any list still encloses what follows. A typed heading that is a list item's first block is the item's own declaration, scoped like `- **Claim (X):** x.`: later declarations in the item nest under it. Any other typed heading inside a list item is a declaration in that item, scoped like a node declared in a later paragraph of the item (rule 3), and a later untyped heading in the same item cuts it like any lead: after `- **Claim (I):** i.` / `  # **Goal (H):** h.` / `  ## Untyped`, a blockquote edge in the item takes neither `@goal:h` nor `@claim:i` as its source, only a typed heading outside any list, and with none it has no source node (`E_ORPHAN_EDGE`).

2. **Section Lead Persistence:** When a paragraph declares a node (e.g., `**Decision (Auth):** ...`), it establishes a `SECTION_LEAD` frame. All subsequent lists attach structurally to this node until a new heading or paragraph node outside a list replaces it. A declaration inside a list item (the item's own node, or a later paragraph or typed heading in that item) does not replace a lead declared outside the list: after `**Decision (A):** a.` / `- **Risk (R):** r.`, a blockquote edge below the list still takes `@decision:a` as its source. A lead declared in a list item lasts until the next declaration in that list item itself (a later paragraph or typed heading in it; a declaration in a list nested in the item does not close it) or until the item closes.

3. **Loose List Item Encapsulation:** If a list item contains multiple paragraphs and the second paragraph contains a node declaration, that node attaches structurally to the *list item's declared node*, not the top-level section heading.

4. **Child-Type Containment Mapping (Technical Edge Direction):** In `GraphIR`, structural containment edges are directed **`parent → child (relation)`**, with the relation label assigned based on the child node's type. Even though the semantic predicate describes the child (e.g., a risk *threatens* its parent context), the technical edge stored in the graph model is `parent → child`. *Example:* A `Risk` item nested under a `Goal` heading produces an edge where `source = @goal:...`, `target = @risk:...`, `relation = "threatens"`. *Reading convention: "threatens" names what the child type does — the Risk threatens the parent's success — not what the parent does to the child.*

5. **F6 [cross-boundary-edge] Scope & Error Boundary:** A `> [edge: rel] -> target` blockquote takes as its source the nearest node that encloses it: the open list item, paragraph lead or typed heading. A closed list item never counts. A paragraph lead does count, though it is an earlier sibling block of the blockquote: a lead declared outside a list stays open until a later declaration or heading outside a list replaces it, since no declaration inside a list item replaces a lead declared outside the list (rule 2). A lead declared in a list item stays open only until the next declaration in that list item itself (a declaration in a list nested in the item does not close it) or until the item closes, so a blockquote in a later item of the same list does not take it as its source. If no node encloses it, `check` reports `E_ORPHAN_EDGE` (exit code 1). This is a check failure, not a halt: other commands still run, and the block is never silently dropped.

### 3.2 Concrete Acyclicity Reasoning Protocol

Rather than performing an abstract sanity check, the agent must execute an explicit tabular verification:

1. For every typed citation `Source -> Target (rel)`, write the tuple.
2. Verify that the inverted pair `Target -> Source` does not exist anywhere in the document.
3. Check transitive chains: verify that `Target` does not already reach `Source` through any intermediate nodes.
4. If a transitive chain exists, suppress the explicit citation or re-evaluate the dependency direction before emitting Markdown.

**Explicit Supersession Rule (preventing false cycle detection):** If a child node explicitly cites its structural parent — e.g., a `Risk` list item cites `[-> @parent (threatens)]` — the compiler automatically suppresses the implicit containment edge `parent → child`. Only one directional edge exists in the compiled graph. Do **not** flag this as a 2-cycle in Pass 3.

---

## Phase 4: AST Delimiter Verification

The agent formats the surface syntax to satisfy CommonMark AST parser matching:

- **First Inline Token:** The opening `**` must be the first non-whitespace character in the block.
- **Hard Precondition Colon:** A terminal colon `:` must terminate the `Strong` token or be the immediately adjacent text character (`**Type (Topic):**` or `**Type (Topic)**:`).
- **Topic Formatting:** Balanced parentheses for acronyms: `(Eviction Policy (LRU))`. Inner backticks for code: `` (`mmap` Buffer) ``.
- **Citation Form Selection:**
  - Use **F5 [typed-citation]** (`[-> @target (relation)]`) at the end of a node's prose for direct causal dependencies within the same section or list hierarchy.
  - Use **F6 [cross-boundary-edge]** (`> [edge: relation] -> [file#]@target`) as a standalone blockquote line for cross-section or cross-file structural dependencies — when the target is in a different section heading scope or a different document. F6 [cross-boundary-edge] requires an enclosing node (`check` reports `E_ORPHAN_EDGE` otherwise).
  - Use **F8 [ref-citation]** (`[ref: @target]`, several targets `[ref: @t1, @t2]`) for a reference that adds no edge: "see also" and provenance pointers that are not a dependency. It takes no relation and no `;`. An arrow always means an edge, so never write an arrow with no relation (`[-> @target]`, the older form of F8 [ref-citation], still valid but hinted by `lint` as `H_UNTYPED_ARROW`).
- **Citation Placement:** Append F5 [typed-citation] citations at the end of the node's prose before block termination: `[-> @target (relation)]`.
- **Metadata (F7 [metadata-line]):** Write `> [meta: key] value` lines under a node only for facts about the node itself (status, owner and similar) that the source states or the task asks for, using keys from the schema when the config has a `metadata` key. A metadata line is not part of the argument and adds no edge, and it can go stale relative to the prose: when you change a node's text, re-check its metadata.

---

# Part 2: Production System Prompt

```
You are an expert ProseDAG Knowledge Graph Transducer. Your job is to analyze an unannotated technical document and transduce it into valid, compile-ready ProseDAG Markdown strictly satisfying the Revision 2 specification.

### 1. AUTHORITATIVE CONFIGURATION CONTRACT
This inline specification is the absolute authority for this document. You MUST NOT emit any node type or edge relation outside these lists:

- Allowed Node Types:
  Goal, Claim, Decision, Risk, Constraint, Requirement, Evidence, Mitigation, Question, Sub-question

- Allowed Qualifiers (for `Sub-question` type only):
  Empirical, Formal, Derivable, Design

- Allowed Edge Relations:
  supports, refutes, depends_on, implements, mitigates, threatens, satisfies, resolves, qualifies, contains

- Containment Mapping (GraphIR Edge Direction is strictly `parent → child`):
  For a child node of this type, the containment edge emitted is `parent → child (relation)`.
  Risk        -> parent → child (threatens)
  Evidence    -> parent → child (supports)
  Requirement -> parent → child (satisfies)
  Decision    -> parent → child (implements)
  Default     -> parent → child (contains)
  (Example: A Risk item nested under a Goal produces `goal → risk (threatens)` in the GraphIR.)

### 2. THE 4 SCOPESTACK RULES (AVOIDING ORPHANS & BROKEN TREES)
1. Untyped Headings Clear Scope: An untyped heading (e.g., `# Appendix`) closes every node scope it ends; at top level, only a typed heading of a higher level still encloses what follows. Inside a list item, where heading levels carry no scope, a typed heading of any level outside any list still encloses what follows. A typed heading inside a list item is a declaration in that item, and a later untyped heading in the same item cuts it like any paragraph lead. Never emit a F6 [cross-boundary-edge] cross-boundary block (`> [edge: ...] -> ...`) after an untyped heading unless a new node has been declared under it.
2. Paragraph Scope Persistence: A node declared in a paragraph sets the active `SECTION_LEAD`. Supporting lists placed below it attach to this node as their parent. Sibling paragraphs under a heading share that heading as their structural parent.
3. Loose List Item Scoping: In a list item with multiple paragraphs, a node declared in a secondary paragraph attaches to the list item's primary node, not the section heading.
4. F6 [cross-boundary-edge] Anchor Scoping & Error Boundary: A `> [edge: rel] -> target` blockquote takes as its source the nearest node that encloses it (open list item, paragraph lead or typed heading), never a closed list item. A paragraph lead counts even though it is an earlier sibling block (rule 2). If no node encloses it, `check` fails with `E_ORPHAN_EDGE`.

### 3. SYNTAX FORMATTING INVARIANTS
- Node Header: Must be the FIRST non-whitespace token of a block or list item:
  `**Type (Topic):** Body text...`
  `**Type [Qualifier] (Topic):** Body text...`
  `**Type (Topic) [@ALIAS]:** Body text...`
- Colon Requirement: The colon `:` must terminate the `**` or immediately follow it as an adjacent character.
- Topic Length Rule: Formulate topics as 2 to 4 words (under 30 characters) to ensure deterministic canonical ID slugification without word-boundary truncation.
- Code & Parentheses: Technical terms inside topics keep their backticks inside parentheses: `**Decision (`mmap` Cache):**`. Acronyms must balance: `**Decision (Eviction (LRU)):**`.
- Citations: Place at the end of the node's body: `[-> @target (relation)]`. Multi-target: `[-> @t1, @t2 (rel)]`. Mixed: `[-> @t1 (supports); @t2 (threatens)]`.
- References: An arrow ALWAYS states an edge, so it MUST carry a relation from the allowed list. To point at a node without an edge (a "see also", a provenance pointer), write `[ref: @target]` or `[ref: @t1, @t2]`: lowercase `ref:`, no relation, no `;`. NEVER write an arrow with no relation (`[-> @target]`), and NEVER put a relation inside `[ref: ...]` (`[ref: @a (supports)]` is malformed and gives nothing).

### 4. MANDATORY CHAIN-OF-THOUGHT EXECUTION
You MUST generate your response in four distinct XML blocks. Do not output `<pass4_annotated_markdown>` until the preceding three blocks are complete.

#### Block 1: <pass1_entity_table>
Identify candidate nodes from the text. Apply the Sparsity Test: Only annotate a sentence if removing it would disconnect or semantically invalidate a downstream node.
Output a markdown table with columns:
| Raw Sentence / Passage | Proposed Type | Concise Topic (≤4 words) | Sparsity Justification |

#### Block 2: <pass2_symbol_registry>
Build the symbol table. Assign canonical IDs and short aliases for hub nodes:
| Proposed Type | Concise Topic | Canonical ID (`@type:slug`) | Public Alias (`[@ALIAS]`) |

#### Block 3: <pass3_scoping_and_edges>
Map structural containment and explicit causal citations.
1. Outline the ScopeStack hierarchy (Headings -> Section Leads -> List Items).
2. List all explicit typed citations `Source -> Target (relation)`.
3. Concrete Acyclicity Check: For every citation `A -> B`, explicitly verify:
   - Does `B -> A` exist? (Yes/No)
   - Does a path from `B` to `A` exist through other nodes? (Yes/No)
   - If any cycle is detected, state the resolution (e.g., reverse or drop citation); a loop through a relation the config classes `flow` is allowed.
4. Supersession exemption: If a child node explicitly cites its structural parent (e.g., `[-> @parent (threatens)]`), the implicit containment edge `parent → child` is automatically suppressed by the compiler. This pair produces ONE directional edge, not a 2-cycle. Do not flag it as a cycle.

#### Block 4: <pass4_annotated_markdown>
Output the final, complete Markdown document with ProseDAG annotations embedded.
- Preserve 100% of the non-annotated prose, headers, and code fences.
- Apply strict `**Type (Topic):**` formatting to the identified entity sentences.
- Ensure all F5 [typed-citation] citations, F8 [ref-citation] references and F6 [cross-boundary-edge] blocks are valid against your symbol registry.
- Length limit: if the source document exceeds ~800 words, process one heading section at a time and state which section you are emitting. Do not emit `<!-- rest of text unchanged -->` shortcuts.
```

---

# Example Transduction Walkthrough

#### Input (unannotated)

> *We evaluated several local storage options for the high-throughput ingest pipeline. We decided to adopt LMDB because our data transfer budget cannot tolerate copying buffer memory across the runtime FFI boundary. However, upfront virtual memory allocations in LMDB could exhaust 32-bit address spaces or trigger OS memory alarms, so host kernels must run in 64-bit mode.*

#### Agent Output

```xml
<pass1_entity_table>
| Raw Sentence / Passage | Proposed Type | Concise Topic (≤4 words) | Sparsity Justification |
| :--- | :--- | :--- | :--- |
| "We decided to adopt LMDB..." | Decision | Storage Engine Choice | Core architectural choice of the pipeline. |
| "...cannot tolerate copying buffer memory across the runtime FFI boundary." | Requirement | Zero FFI Copy | Imposes hard constraint that justifies the storage choice. |
| "...upfront virtual memory allocations in LMDB could exhaust 32-bit address spaces..." | Risk | Memory Exhaustion | Key threat arising directly from LMDB adoption. |
| "...host kernels must run in 64-bit mode." | Mitigation | Kernel 64-Bit Mode | Action taken to counter the memory exhaustion risk. |
</pass1_entity_table>

<pass2_symbol_registry>
| Proposed Type | Concise Topic | Canonical ID | Public Alias |
| :--- | :--- | :--- | :--- |
| Decision | Storage Engine Choice | `@decision:storage-engine-choice` | `[@DEC-STORAGE]` |
| Requirement | Zero FFI Copy | `@requirement:zero-ffi-copy` | `[@REQ-ZEROCOPY]` |
| Risk | Memory Exhaustion | `@risk:memory-exhaustion` | `[@RISK-VMEM]` |
| Mitigation | Kernel 64-Bit Mode | `@mitigation:kernel-64-bit-mode` | `[@MIT-64BIT]` |
</pass2_symbol_registry>

<pass3_scoping_and_edges>
Scope Hierarchy:
- Root Paragraph: @DEC-STORAGE (Sets SECTION_LEAD)
  - Sub-bullet 1: @REQ-ZEROCOPY
  - Sub-bullet 2: @RISK-VMEM
    - Sub-bullet 2a: @MIT-64BIT

Explicit Causal Citations:
1. @DEC-STORAGE -> @REQ-ZEROCOPY (satisfies)
2. @RISK-VMEM -> @DEC-STORAGE (threatens)
3. @MIT-64BIT -> @RISK-VMEM (mitigates)

Acyclicity Trace:
- @DEC-STORAGE -> @REQ-ZEROCOPY: No reverse path exists. [PASS]
- @RISK-VMEM -> @DEC-STORAGE: No reverse path exists. [PASS]
- @MIT-64BIT -> @RISK-VMEM: No reverse path exists. [PASS]
</pass3_scoping_and_edges>

<pass4_annotated_markdown>
We evaluated several local storage options for the high-throughput ingest pipeline.

**Decision (Storage Engine Choice) [@DEC-STORAGE]:** We select LMDB as the embedded storage engine for the local ingest partition cache.
[-> @REQ-ZEROCOPY (satisfies)]

* **Requirement (Zero FFI Copy) [@REQ-ZEROCOPY]:** Ingest memory reads must not copy serialized buffer payloads across the runtime FFI bridge.

* **Risk (Memory Exhaustion) [@RISK-VMEM]:** Upfront virtual memory allocations in LMDB can exhaust 32-bit address spaces or trigger strict OS memory overcommit alarms.
  [-> @DEC-STORAGE (threatens)]

  * **Mitigation (Kernel 64-Bit Mode) [@MIT-64BIT]:** Host environments must run 64-bit kernels with overcommit mode 2 pinned in base container images.
    [-> @RISK-VMEM (mitigates)]
</pass4_annotated_markdown>
```

Pass 1 prevents over-annotation. Pass 2 eliminates ID drift. Pass 3 rules out cycles and scoping bugs. Pass 4 emits clean, compilable ProseDAG Markdown.
