# Extending proseDAG

## GraphIR — the shared boundary

`GraphIR` is the only type both parsers and the engine import. It is the interchange format between all layers.

```python
@dataclass
class NodeAttr:
    type: str          # semantic type: "Decision", "Claim", "Risk", …
    topic: str
    lead_sentence: str
    qualifier: str | None
    aliases: list[str]
    parent_id: str | None
    children_ids: list[str]
    line: int
    source_file: str
    extra: dict        # parser-specific metadata
    metadata: dict[str, str]  # F7 [metadata-line] key -> value, as written (S18 [metadata-grammar])

@dataclass
class GraphIR:
    nodes: Set[str]                           # declared content node IDs — the graph contract
    edges: List[Tuple[str, str, str]]         # (source_id, target_id, relation)
    attrs: Dict[str, NodeAttr]                # optional display metadata for CLI output
    refs:  Dict[str, List[Tuple[int, str]]]   # citation_target → [(line, source_node)]
    cross_edges: List[Tuple[str, str, str]]   # the subset of edges written as F6 [cross-boundary-edge] blocks
    relation_classes: Dict[str, str]          # relation → "causal" or "flow" (S17 [causal-acyclicity]); unnamed = causal
    _superseded_containment: List[Tuple[str, str, str]]  # internal to the default parser; omitted from JSON
```

`nodes` and `edges` are the only required fields. The engine reads them and `relation_classes`, which is optional: an IR without it has only causal edges. `attrs`, `refs` and `cross_edges` may be left empty or omitted. A parser that wants flow edges fills `relation_classes` from its own config; cycle checks, `chain` and topological order then ignore the edges whose relation it classes `flow` (S17 [causal-acyclicity]). `attrs` is populated by the parser for human-readable CLI output — a minimal parser can leave it empty. `refs` is the citation index: every inline citation, `[ref: target]` (the reference form, which adds no edge), the older untyped arrow `[→ target]` (same meaning; `lint` hints toward `[ref:]`) and typed `[→ target (rel)]`, records its target there. A `[ref:]` or untyped citation creates no edge; a typed one also adds an edge to `edges`. Cross-boundary blocks are not recorded in `refs`.

Node IDs and aliases are opaque strings, and they may contain `#`. A target written `file.md#@id` is file-qualified, but a target equal to a declared node ID, or to an alias exactly one node declares (such as `spec#intro`), binds whole to that node, before any `#` file-qualifier split. The default Markdown grammar's node IDs and aliases never contain `#`. The source it writes for an edge that has no source node, `<path>:root` (EC1 [root-level-citation]), does when the document path contains `#`. Binding cuts an edge's source at a `#` file qualifier only when it names a declared node (its ID, or an alias exactly one node declares, whole or after a `file.md#` qualifier; an alias two nodes declare binds nothing); a source that names no declared node keeps its written form stripped of surrounding whitespace, so a root source is shown whole (`x#y/t.md:root` stays `x#y/t.md:root` in `edges`, `chain`, `ancestors`, the exports and `check`, its `Orphan edges:` line and `check --json` included).

An alias may not equal another node's canonical ID, and a node whose alias is the ID of another declared node stops the run with a fatal `E_DUPLICATE_NODE_ID` (exit 1). An alias in canonical form, such as `@claim:d`, is valid while no node owns that ID, and a target written with it binds to the node that declares it, when exactly one node does.

`source_file` should be the `doc_path` the parser received, unchanged: the CLI maps that path to the file's path from the workspace root (for a single document, its file name) and matches file parts against it (EC6 [file-qualified-citation]); any other value is matched as recorded, so its findings can depend on how the path was typed.

`extra` holds parser-specific data and stays free-form. `metadata` holds the F7 [metadata-line] values of the node, key to value as written (S18 [metadata-grammar]); the default Markdown parser fills it, and a third-party parser may fill it too. The engine does not read it. The JSON export writes it for every node, with sorted keys.

`cross_edges` lists the edges that were written as cross-boundary blocks (`> [edge: rel] -> target`). It is a subset of `edges`, so every such edge also appears in `edges`. A parser that leaves it empty still works, but `check` then reports every orphan edge as a typed edge rather than as a cross-boundary edge (EC1 [root-level-citation]).

JSON form (from `prosedag doc.md export --format json`, trimmed to one node):

```json
{
  "nodes": ["@invariant:idempotency", "@service:billing-worker"],
  "edges": [
    ["@service:billing-worker", "@invariant:idempotency", "constrains"]
  ],
  "attrs": {
    "@service:billing-worker": {
      "type": "Service",
      "topic": "Billing Worker",
      "lead_sentence": "Consumes order-events and charges credit cards.",
      "qualifier": null,
      "aliases": [],
      "parent_id": null,
      "children_ids": ["@invariant:idempotency"],
      "line": 13,
      "source_file": "architecture.md",
      "extra": {},
      "metadata": {}
    }
  },
  "refs": {
    "@invariant:idempotency": [[5, "@service:order-gateway"]]
  },
  "cross_edges": [],
  "relation_classes": {}
}
```

---

## Writing a custom parser

Create any module that exports a single `parse` function with this signature:

```python
# myproject/parsers/asciidoc_parser.py
from prosedag.ir import GraphIR, NodeAttr

def parse(doc_path: str, config=None) -> GraphIR:
    ir = GraphIR()

    # Minimum viable: only nodes and edges are required by the engine.
    ir.nodes.add("@argument:example")
    ir.nodes.add("@claim:central-thesis")
    ir.edges.append(("@claim:central-thesis", "@argument:example", "supports"))

    # attrs is optional — needed only for human-readable CLI output.
    ir.attrs["@argument:example"] = NodeAttr(
        type="Argument",
        topic="example",
        lead_sentence="First sentence of the argument body.",
        line=10,
    )

    return ir
```

Pass it at runtime — no registration or base class required:

```bash
prosedag doc.adoc --parser myproject.parsers.asciidoc_parser check
```

The module must be importable from the working directory. The engine and CLI are entirely unchanged; only the parser is swapped. Every graph command takes `--parser`. `lint` checks the default Markdown grammar only: it accepts `--parser` only when it names the default parser (`prosedag.parsers.markdown_parser`), and `lint` with any other `--parser` is an error (exit 1).

---

## Single-file variant

`standalone/prosedag_cli.py` is a standalone version of the full stack. Every layer — IR, config, parser, linter, engine, formatters, manifest, CLI — is concatenated into one file with no internal imports.

Use it when package structure is inconvenient: online AI code runners, quick CI scripts, or environments where only a single file can be pasted.

```bash
python standalone/prosedag_cli.py document.md check
python standalone/prosedag_cli.py document.md chain
python standalone/prosedag_cli.py document.md export --format mermaid
```

Requires only `markdown-it-py`. No `pip install -e .`, no `__init__.py`, no relative imports.

The file has eight clearly labelled sections (`# ── 1. IR` through `# ── 8. CLI`) that mirror the package layout. `GraphIR` is the seam between section 2 (parser) and section 4 (engine). The file is generated by `scripts/build_amalgam.py`; edit the package, not the file.
