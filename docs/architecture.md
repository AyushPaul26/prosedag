# proseDAG — Architecture

## Data flow

```
┌─────────────────────────────────────────────────────────────────┐
│                         INPUT LAYER                             │
│                    any .md (or custom format)                   │
└───────────────────────────┬─────────────────────────────────────┘
                            │
                   parsers/markdown_parser.py
                   (or any --parser module)
                            │  parse(doc_path, config) -> GraphIR
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                        GraphIR (ir.py)                          │
│      nodes: Set[str]   edges: List[(u,v,rel)]                   │
│      attrs: Dict[str, NodeAttr]   refs: Dict[str, ...]          │
│      cross_edges: List[(u,v,rel)]                               │
└───────────────────────────┬─────────────────────────────────────┘
                    ┌───────┴────────┐
                    │                │
               engine.build()    formatter(ir)
                    │                │
                    ▼                ▼
                  Graph          formatted string
            (graph algorithms)  (Mermaid, JSON, ...)
                    │
               CLI queries
         check / chain / ancestors / ...
```

- **Invariant (GraphIR sole boundary):** The `GraphIR` is the only shared type. Parsers write to it; the engine and formatters read from it. Nothing else crosses the layer boundary.

---

## The four contracts

### 1. GraphIR — the shared boundary

The `GraphIR` and `NodeAttr` fields are listed in [extension_guide.md](extension_guide.md#graphir--the-shared-boundary) (source: `prosedag/ir.py`).

**Key invariant:** `nodes` holds the declared content nodes only. An untyped heading is scope only: it is never a node and never appears in `edges`. A heading that carries a declaration header declares a node like any other declaration (spec F1, F2, S8 [scope-stack]). `attrs` may hold display metadata for vertices that are not declared, and `build()` applies it to any such vertex it creates. So `len(ir.nodes)` is a count of declared content nodes, not of all graph vertices.

`cross_edges` records which edges were written as F6 [cross-boundary-edge] blocks. A parser that leaves it empty still works, but `check` then reports every orphan edge as a typed edge rather than a cross-boundary edge.

### 2. Parser contract

```python
def parse(doc_path: str, config: Union[str, dict, None] = None) -> GraphIR:
    ...
```

- **Requirement (parser extensibility):** Any importable module exporting this function is a valid parser.

- **Decision (parser config ownership):** Config loading is the parser's responsibility — for the default parser the CLI calls its `load_config` once per command and passes the loaded config to each parse; a `--parser` module gets the `--config` value unchanged (a path string, or `None`) and decides what to do with it. The engine has no config dependency.

**Discovery:** `--parser module.path` at the CLI. Default: `prosedag.parsers.markdown_parser`. `lint` checks the default grammar only: `lint` with any other `--parser` is an error (exit 1).

### 3. Engine — `Graph`

The engine reads `ir.nodes`, `ir.edges` and the optional `ir.relation_classes` from `GraphIR`, plus each node's `attrs` aliases to bind edge endpoints: `build()` runs `ir.bind_targets()`, so through the same workspace resolver as `validate_workspace()` an endpoint that names a declared node (its ID, or an alias exactly one node declares, whole or after a `file.md#` qualifier) binds to that node's canonical ID; an alias two nodes declare binds nothing. A source that names no declared node keeps its written form stripped of surrounding whitespace, `file.md#` qualifier included, and `edges`, `chain`, `ancestors`, the exports and `check` (its `Orphan edges:` line and `check --json`) show it so. It does not read `refs` or other attrs during algorithm execution.

`Graph._declared` mirrors `ir.nodes`. The `orphans()` method checks only `_declared`, making it a pure graph algorithm with no parser-semantic knowledge (no `NodeAttr.type` check).

```python
class Graph:
    nodes: Dict[str, NodeAttr]   # all vertices (declared + edge endpoints)
    _declared: Set[str]          # declared content nodes only (from ir.nodes)
    adj:  Dict[str, List[str]]   # adjacency list (forward)
    pred: Dict[str, List[str]]   # predecessor list (reverse)
    edges: List[Tuple[str, str, str]]

    def add_node(node_id, attr)  # add a vertex, or set its attr
    def add_edge(u, v, relation) # add both endpoints and the edge
    def in_degree(n)             # len(pred[n])
    def out_degree(n)            # len(adj[n])
    def find_cycle(...)          # iterative DFS
    def cyclic_components(...)   # one cycle per strongly connected component that has one
    def flow_cycles(...)         # one cycle per strongly connected component of the flow subgraph that has one
    def topological_order(...)   # Kahn's algorithm
    def longest_path(...)        # DP over reverse topological order; ties: smallest ID sequence
    def ancestors(node_id)       # BFS on pred
    def descendants(node_id)     # BFS on adj
    def orphans(...)             # declared nodes with no edge in either direction
```

The engine is import-free of parser modules. No Markdown, no config.

### 4. Formatter contract

```python
def format_name(ir: GraphIR, **kwargs) -> str:
    ...
```

- **Invariant (formatters receive IR):** Formatters receive `GraphIR`, not `Graph`. They are visual serializers — they need node identities, display labels, and directed labeled edges. They do not need adjacency lists or algorithm state.

**Discovery cascade** (in `formatters/__init__.py`):
1. Built-in name: `"json"` → `ir.to_json()`, `"mermaid"` → `format_mermaid`
2. Installed entry-point in the `"prosedag.formatters"` group (third-party packages)
3. Module path: `"pkg.module:function"` — resolved at runtime, no registration needed

```bash
prosedag doc.md export --format mermaid
prosedag doc.md export --format json
prosedag doc.md export --format "my_pkg.d2:format_d2"
```

---

## Untyped headings are lexical scope, not nodes

- **Invariant (untyped headings non-content):** An untyped heading (`#`, `##`, …) is **not a node**. It delimits lexical scope: a declaration is contained by the nearest declaration above it in its section. An untyped heading never appears in `ir.nodes`, `ir.edges` or `ir.refs`.
- A heading whose text starts with a declaration header (`## **Goal (Ship):** Ship it.`) declares a node, and opens a scope that the declarations in its section are contained by (spec F1, F2, S8 [scope-stack]).

A declaration with no containing node is a **root** of a dependency chain, not an orphan. Orphans are declared nodes that appear in no edge at all.

---

## File layout

```
prosedag/
  __init__.py             Package marker (empty)
  __main__.py             Enables `python -m prosedag`
  ir.py                   GraphIR, NodeAttr — shared boundary type
  engine.py               Graph — pure graph algorithms
  linter.py               lint: advisory warnings and hints (H_ codes) for the default grammar
  cli/
    __init__.py           Package marker (empty)
    query.py              CLI entry point — orchestration only
    _manifest.py          Machine-readable CLI contract
  parsers/
    __init__.py           Package marker (empty)
    graph_config.json     Packaged parser ontology (types, qualifiers, relations, containment_defaults)
    markdown_parser.py    Default parser: CommonMark AST → GraphIR
  formatters/
    __init__.py           get_formatter() resolver (three-tier discovery)
    mermaid.py            format_mermaid(ir) → Mermaid graph TD string
standalone/
  prosedag_cli.py             Single-file variant (all layers concatenated; generated)
scripts/
  build_amalgam.py        Regenerates standalone/prosedag_cli.py from the package
  list_tests.py           Prints the test inventory from tests/
samples/
  argument.md             Parser smoke-test and argument structure sample
```

**Dependency directions** (no cycles):

```
__main__.py
  └── cli/query.py

cli/query.py
  └── cli/_manifest.py
  └── engine.py
  └── parsers/markdown_parser.py
  └── linter.py
        └── parsers/markdown_parser.py
        └── markdown-it-py (external)
  └── formatters/__init__.py
        └── formatters/mermaid.py
              └── ir.py
        └── ir.py
  └── ir.py

engine.py
  └── ir.py

parsers/markdown_parser.py
  └── ir.py
  └── markdown-it-py (external)
```

`ir.py` has no internal imports. It is the dependency root.

---

## Extension points summary

| What to extend | Contract | How to wire it |
|---|---|---|
| Custom parser | `parse(path, config) -> GraphIR` | `--parser my.module` on the CLI |
| Custom formatter | a function `(ir, **kw) -> str` | `--format my.module:fn` or entry-point |
| Custom config ontology | `graph_config.json` schema (`docs/specification.md`, S11 [config-contract]) | `--config path` on the CLI |
| Custom graph algorithms | Subclass or wrap `Graph` | Import `engine.build(ir)` and extend; `build()` binds aliases itself, run `ir.validate_workspace(ir, root_paths=...)` for the findings `check` reports, with `root_paths` mapping each `source_file` to its path from the workspace root (`cli.query.root_relative_names()` builds it; without it, file parts match `source_file` as recorded) |

No changes to core files are required for any of these.

---

## Defensive design

### Parser: soft-fail extraction

- **Decision (soft-fail extraction):** The parser walks the CommonMark AST rather than applying whole-document regexes. A label that does not match the grammar (unknown type, missing colon, label not at the start of its block) is treated as plain Markdown prose: it produces no node and no exception. No unhandled exception is raised for bad syntax. `lint` reports the common cases as advisory warnings.

### Parser: frontmatter line-number preservation

When a document starts with YAML frontmatter (`--- ... ---`), the parser pads the stripped header with `"\n" * (i + 1)` blank lines. This keeps AST token line numbers (`tok.map[0]`) in sync with on-disk line numbers 1:1. Without this, all reported line numbers in lint warnings and dangling references would drift by the frontmatter length.

### Workspace: in-place target normalization

- **Decision (workspace normalization):** `bind_targets()` rewrites `file.md#@id` and alias edge targets to the canonical `@id`, and `build()` calls it, so `engine.build(parse(path))` binds them too. `validate_workspace()` resolves targets the same way to report findings and does not modify the IR. This prevents the engine from instantiating phantom duplicate nodes for cross-file references. Provenance checking uses path-suffix matching: the primitive `_provenance_matches()` accepts a file part equal to a path or to a `/`-suffix of it, so the part `"auth_service.md"` matches the path `"workspace/auth_service.md"` without requiring fully-qualified paths in edge annotations. The path it matches against is `root_paths[source_file]`, the file's path from the workspace root (for a single document, its file name; built by `cli.query.root_relative_names()` and passed to `validate_workspace()`, `target_resolver()` and `resolve_target()`), when the parser's `source_file` is the path the CLI passed it, which is always true for the default parser; otherwise it is `source_file` as recorded. So the findings do not depend on the working directory or the spelling of the path (EC6 [file-qualified-citation]); `source_file` and the messages still show the path as typed.

### Engine: cycle-safe traversal

- **Decision (iterative cycle detection):** `find_cycle()` uses iterative DFS with a 3-state dictionary (`0=unvisited`, `1=visiting`, `2=visited`) — no recursion, no Python `RecursionError` on deep graphs.

- **Decision (causal subgraph):** `find_cycle()`, `cyclic_components()`, `topological_order()` and `longest_path()` run on the causal subgraph: the edges whose relation `relation_classes` does not class `flow` (S17 [causal-acyclicity]). `flow_cycles()` runs on the flow subgraph and only reports. `ancestors`, `descendants` and orphans read every edge.

`topological_order()` calls `find_cycle()` before attempting Kahn's algorithm. If a cycle exists it returns `None` immediately rather than entering an infinite loop or producing a partial traversal. All callers that depend on topological order (`longest_path`, `chain`) check for `None` before proceeding.

- **Decision (chain tie-break):** When several paths share the maximum length, `longest_path()` (and so `chain`) returns the one whose sequence of node IDs is lexicographically smallest, compared element by element from the start node in plain `str` order (Unicode code points, the order Python sorts strings in). It computes, over the reverse topological order, the number of nodes on the longest path from each node, then starts at the smallest ID with the maximum and steps each time to the smallest-ID successor that keeps a longest path. This makes the path a pure function of the graph: it does not depend on edge or citation order, on whether an edge comes from containment or a citation, or on the order of Kahn's queue. It matches the ID-sorted conventions of `cyclic_components()` and `orphans()`.

### Known limitation: long inline paragraphs

markdown-it-py builds a paragraph's pending inline text by repeated string concatenation, so parse time is quadratic in one paragraph whose text many inline terminator characters that stay plain text (such as `[` and `]`) break up: tokenizing `x` followed by 20,000 ` [@a]` runs takes about 0.2 s, and 80,000 runs about 1.6 s. A terminator that starts a token of its own, such as the `*` of an emphasis or the backtick of a code span, flushes the pending text, so runs of those stay linear.

---

## Annotation placement

Annotation lives in the prose itself. A node is a bold label, `**Type (Topic):**`, and an explicit edge is a citation, `[→ @target (rel)]`, or a cross-boundary block; a reference that adds no edge is `[ref: @target]` (the arrow with no relation is its older form, still valid, which `lint` hints toward `[ref: ...]`: the arrow always means an edge). The parser records every citation target, typed, `[ref:]` or older untyped, in `ir.refs`, and a typed one also in `ir.edges`. Bold run-in labels render as ordinary typography in GitHub, Obsidian, VS Code and Notion, so the source reads as prose and the annotation cannot drift from the text it describes: a label moves or is deleted with its paragraph.

A label, citation or edge block inside an HTML comment is commented out: it declares nothing, gives no edge and is not linted.

### External sidecars

If raw Markdown must stay free of any markup, a sidecar file is possible. It is an extension, not core syntax: a custom `--parser` module reads the sidecar, fills the standard `GraphIR`, and passes it to `engine.build()`. The CLI then runs `validate_workspace()` on it.

Two anchoring strategies were considered:

* **Verbatim text anchors** (`"anchor": "We select LMDB..."`) are **not recommended**. Copyediting, sentence splitting or punctuation changes break the anchor and leave unresolvable nodes.
* **Heading-path anchors** (`heading_path: "## 2. Storage > ### Engine Choice"`) are **viable**. Prose inside the section can be edited freely without severing the node identity.

The core codebase stays on inline annotation and does not depend on sidecar synchronization.
