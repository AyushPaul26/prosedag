"""Machine-readable CLI contract for prosedag.

prosedag --schema                 full manifest as JSON
prosedag --schema <command>       single command contract
python3 -m prosedag.cli.query --schema <command>   same via module path

Command names, flags and defaults must match cli.query._build_parser()
(tests/meta/test_manifest_drift.py).
"""

from typing import Any

_FINDING = (
    "Each finding: {code, category, message, ...detail}. category names the "
    "key that also lists it."
)

COMMANDS: list[dict[str, Any]] = [
    {
        "name": "check",
        "description": (
            "Audit: node and edge counts, cycles, isolated nodes, orphan edges, "
            "ambiguous alias citations, dangling edges, provenance mismatches; "
            "in a workspace (more than one file) also dangling citations; with "
            "--strict-qualifiers also unknown qualifiers; with "
            "--strict-metadata also unknown metadata keys and invalid metadata values. Exit 0 when every "
            "category passes, 1 when any fails. When no node is declared, a "
            "warning goes to stderr and the exit code is unchanged. "
            "Use --json for machine-readable output."
        ),
        "positional_args": [],
        "flags": {
            "--json": {
                "type": "boolean",
                "default": False,
                "description": "Output as JSON instead of human-readable text.",
            },
            "--strict-qualifiers": {
                "type": "boolean",
                "default": False,
                "description": (
                    "Fail (E_UNKNOWN_QUALIFIER, exit 1) when a node uses a qualifier "
                    "not configured for its type (S12 [qualifier-policy])."
                ),
            },
            "--strict-metadata": {
                "type": "boolean",
                "default": False,
                "description": (
                    "Fail (E_UNKNOWN_METADATA_KEY or E_INVALID_METADATA_VALUE, exit 1) "
                    "when a node's metadata breaks the config's 'metadata' schema "
                    "(S19 [metadata-policy]). Without it check does not test metadata."
                ),
            },
        },
        "output": {
            "default": (
                "=== Audit (N nodes, N edges) ===  (or 'Workspace Audit (N files, ...)')\\n"
                "Cycles: [PASS/FAIL]\\nOrphans: [PASS/FAIL] + IDs\\n"
                "Citations: [INFO] N sites, M resolved (information, never a failure)\\n"
                "then, when present: Orphan edges, Ambiguous, Dangling edges, "
                "Dangling refs, Provenance, Qualifiers, Metadata"
            ),
            "json": {
                "type": "object",
                "properties": {
                    "files": {"type": "integer", "description": "Files parsed."},
                    "nodes": {"type": "integer", "description": "Declared node count."},
                    "edges": {
                        "type": "integer",
                        "description": "Edge count: typed citations, cross-boundary and containment edges.",
                    },
                    "citations": {
                        "type": "object",
                        "description": (
                            "{sites, resolved}: citation sites (typed and untyped, as "
                            "refs lists them) and how many resolve to a declared node. "
                            "Information only: never a finding, never an exit-code "
                            "effect. 'refs --json' lists each site and its node."
                        ),
                    },
                    "cycles": {
                        "type": ["array", "null"],
                        "description": "null if acyclic; list of [u, v] edge pairs forming a cycle otherwise (the first E_CYCLE finding's cycle).",
                    },
                    "flow_cycles": {
                        "type": "array",
                        "description": (
                            "One witness per cyclic strongly connected component of the "
                            "flow subgraph (relations the config classes 'flow'), each a "
                            "list of [u, v] edge pairs; [] when none. Information only: "
                            "never a finding, never an exit-code effect."
                        ),
                    },
                    "orphans": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Isolated declared nodes: in-degree 0 and out-degree 0.",
                    },
                    "dangling_refs": {
                        "type": "object",
                        "description": (
                            "Citation target -> [[line, source], ...] for targets that "
                            "name no declared node. A failure only in a workspace."
                        ),
                    },
                    "dangling_edges": {
                        "type": "array",
                        "description": "[source, target, relation] with a declared source and an unresolved target.",
                    },
                    "provenance_mismatches": {
                        "type": "array",
                        "description": "[node_id, cited_file, actual_file, location] for file-qualified targets in the wrong file, or in a file that is not compiled.",
                    },
                    "orphan_edges": {
                        "type": "array",
                        "description": "[source, target, relation] for edges with no declared source node (EC1 [root-level-citation]).",
                    },
                    "ambiguous_targets": {
                        "type": "object",
                        "description": "Cited alias -> sorted IDs of the nodes that all declare it. Bound to none of them.",
                    },
                    "unknown_qualifiers": {
                        "type": "array",
                        "description": "[file, line, message]; empty unless --strict-qualifiers.",
                    },
                    "unknown_metadata_keys": {
                        "type": "array",
                        "description": "[file, line, message]; empty unless --strict-metadata.",
                    },
                    "invalid_metadata_values": {
                        "type": "array",
                        "description": "[file, line, message]; empty unless --strict-metadata.",
                    },
                    "findings": {
                        "type": "array",
                        "description": (
                            "One entry per failure, with one stable code: "
                            "E_CYCLE (cycles; one per strongly connected component "
                            "with a cycle, self-loops included; detail 'cycle': the "
                            "[u, v] edge pairs), "
                            "E_ORPHAN_NODE (orphans; one per isolated node, detail "
                            "'node'), E_ORPHAN_EDGE (orphan_edges), E_AMBIGUOUS_TARGET "
                            "(ambiguous_targets), E_TARGET_NOT_FOUND / "
                            "E_TARGET_NOT_FOUND_IN_FILE / E_FILE_NOT_FOUND "
                            "(dangling_edges, dangling_refs; for a file-qualified "
                            "target, E_FILE_NOT_FOUND when no compiled file matches "
                            "the qualifier, else _IN_FILE), E_PROVENANCE_MISMATCH "
                            "(provenance_mismatches; E_FILE_NOT_FOUND when no "
                            "compiled file matches the qualifier), E_UNKNOWN_QUALIFIER "
                            "(unknown_qualifiers), E_UNKNOWN_METADATA_KEY "
                            "(unknown_metadata_keys), E_INVALID_METADATA_VALUE "
                            "(invalid_metadata_values). Order: the cycle, isolated nodes "
                            "sorted by ID, then orphan_edges, dangling_edges, "
                            "dangling_refs, ambiguous_targets, provenance_mismatches, "
                            "unknown_qualifiers, unknown_metadata_keys, "
                            "invalid_metadata_values. " + _FINDING
                        ),
                    },
                },
            },
        },
        "examples": [
            "prosedag doc.md check",
            "prosedag doc.md check --json",
            "prosedag docs/ check --strict-qualifiers",
            "prosedag docs/ check --strict-metadata",
        ],
    },
    {
        "name": "cycles",
        "description": (
            "Acyclicity test of the causal subgraph only. Verdict line. Exit 0 if "
            "acyclic, 1 if a causal cycle exists. Flow cycles (relations the config "
            "classes 'flow') are listed after the verdict and never fail."
        ),
        "positional_args": [],
        "flags": {},
        "output": {
            "default": (
                "'DAG: yes (0 cycles)' or 'DAG: NO — <cycle edges>' (the cycle "
                "check shows: the first E_CYCLE finding's); then, when there are flow "
                "cycles, 'Flow cycles (allowed): <n>' and one 'a -> b -> a' line each"
            ),
        },
        "examples": ["prosedag doc.md cycles"],
    },
    {
        "name": "chain",
        "description": (
            "Longest path through the causal subgraph (flow edges ignored) in "
            "topological order. Empty when it is cyclic."
        ),
        "positional_args": [],
        "flags": {},
        "output": {
            "default": "Numbered list of nodes in path order with type and topic.",
        },
        "examples": ["prosedag doc.md chain"],
    },
    {
        "name": "edges",
        "description": (
            "All directed edges in the graph, targets canonicalised. "
            "Fastest diagnostic for missing or misattached nodes."
        ),
        "positional_args": [],
        "flags": {},
        "output": {
            "default": "Table: source --(<relation>)--> target",
        },
        "examples": ["prosedag doc.md edges"],
    },
    {
        "name": "refs",
        "description": (
            "Citation index: every [-> target] reference, typed or untyped, with "
            "its source node and line, and the declared node its target resolves "
            "to, through the resolver check uses: a canonical ID (@type:slug, "
            "derived from the label, so no declaration line shows it), an "
            "alias, a file.md#@id target, or a bare ID declared in another file "
            "of the workspace. Use it to confirm that a citation resolves; check "
            "is authoritative on resolution. Cross-boundary blocks "
            "('> [edge: rel] -> target') are not citations: see edges."
        ),
        "positional_args": [],
        "flags": {
            "--json": {
                "type": "boolean",
                "default": False,
                "description": "One entry per citation site, with the node its target resolves to.",
            },
        },
        "output": {
            "default": (
                "target  (N citations)\\n    line L  <- source_node_id; targets "
                "keyed by the node they resolve to, at most three sites each; a "
                "target that resolves to no declared node keeps its written form "
                "and ends in '[unresolved]'; a row of a declared node ends in "
                "'[N unresolved]' when N of its sites name the wrong file or a "
                "file not compiled (refs --json gives those sites resolved null)"
            ),
            "json": {
                "type": "object",
                "properties": {
                    "sites": {"type": "integer", "description": "Citation sites."},
                    "resolved": {
                        "type": "integer",
                        "description": "Sites whose target resolves to a declared node.",
                    },
                    "citations": {
                        "type": "array",
                        "description": (
                            "One entry per site, ordered by file, line, source and "
                            "target: {file, line, source, target, resolved, declared}. "
                            "file: the file the citation is written in (null when the "
                            "parser records none); source: the citing node, or "
                            "'<file>:root' before the first declaration; target: as "
                            "written; resolved: the declared node's canonical ID, or "
                            "null when the target is unknown, an alias that more than "
                            "one node declares, or file-qualified with the wrong file "
                            "(check gives the reason); a non-null resolved means the "
                            "target exists, not that check accepts the citation (a "
                            "typed citation before the first declaration still has no "
                            "source node); declared: {file, line, type, "
                            "topic} of that node's declaration, or null."
                        ),
                    },
                },
            },
        },
        "examples": ["prosedag doc.md refs", "prosedag docs/ refs --json"],
    },
    {
        "name": "ancestors",
        "description": (
            "All nodes that reach <node_id> upstream (BFS on incoming edges). "
            "Exit 1 if <node_id> does not resolve to a declared node."
        ),
        "positional_args": [
            {
                "name": "node_id",
                "type": "string",
                "required": True,
                "description": (
                    "Canonical ID, alias or file-qualified target "
                    "(file.md#@id), resolved like a citation target."
                ),
            },
        ],
        "flags": {},
        "output": {
            "default": "Sorted list of ancestor node IDs, or 'none'.",
        },
        "examples": ["prosedag doc.md ancestors @argument:source-orthogonality"],
    },
    {
        "name": "descendants",
        "description": (
            "All nodes reachable downstream from <node_id> (BFS on outgoing edges). "
            "Exit 1 if <node_id> does not resolve to a declared node."
        ),
        "positional_args": [
            {
                "name": "node_id",
                "type": "string",
                "required": True,
                "description": (
                    "Canonical ID, alias or file-qualified target "
                    "(file.md#@id), resolved like a citation target."
                ),
            },
        ],
        "flags": {},
        "output": {
            "default": "Sorted list of descendant node IDs, or 'none'.",
        },
        "examples": ["prosedag doc.md descendants @claim:central-thesis"],
    },
    {
        "name": "export",
        "description": (
            "Serialise the graph in a named format. "
            "Built-ins: json, mermaid. "
            "Third-party: entry-point name or 'pkg.module:fn'. Exit 1 on an unknown format, "
            "a formatter that cannot be loaded, a third-party formatter that raises an "
            "exception, or a mermaid label or relation whose str() raises."
        ),
        "positional_args": [],
        "flags": {
            "--format": {
                "type": "string",
                "default": "mermaid",
                "description": "Output format. Built-ins: json, mermaid. Or 'pkg.module:fn'.",
            },
        },
        "output": {
            "json": (
                "GraphIR serialised as JSON (nodes, edges, attrs: each node's type, "
                "topic, ... and metadata, the F7 key -> value strings with sorted keys, refs, "
                "cross_edges: the edges written as cross-boundary blocks, "
                "relation_classes: relation -> 'causal' or 'flow', keys sorted)."
            ),
            "mermaid": (
                "Mermaid graph TD block (fenced code block). A flow edge is drawn "
                "dashed (A -. \"rel\" .-> B)."
            ),
            "custom": "Return value of the named formatter function.",
        },
        "examples": [
            "prosedag doc.md export --format json",
            "prosedag doc.md export --format mermaid",
            "prosedag doc.md export --format 'my_pkg.d2:format_d2'",
        ],
    },
    {
        "name": "lint",
        "description": (
            "Advisory near-miss scanner for the default grammar. A --parser other "
            "than the default is an error (exit 1). "
            "Codes: W_SUSPECTED_TYPO (type within edit distance 2 of a configured "
            "type), W_MISSING_COLON (declaration without terminal colon), "
            "W_MALFORMED_HEADER (configured type and terminal colon, but the topic "
            "has unbalanced parentheses, is blank or is more than one parenthesised "
            "group, '(a) (b)', or an alias tag breaks the alias grammar, '[@REQ#3]', "
            "or what follows the topic is no run of alias tags ('[@a[b]]', '(A)[@a]', "
            "'[@a] x'), so no node is declared; without the colon, a topic of several "
            "groups is prose), "
            "W_UNSPACED_ARROW ('[->@x]' in a closed bracket that holds a valid target), "
            "W_MALFORMED_CITATION (a list item of a "
            "citation that is not a target, 'junk' in '[-> @a, junk]', which the "
            "parser drops, or a clause that holds only a relation, '(refutes)' in "
            "'[-> @a (supports); (refutes)]'; only in a bracket that holds a valid target; "
            "or an unclosed citation, an arrow that no ']' closes with a valid target "
            "after it, '[-> @a' in '[-> @a and [-> @b (supports)]', which gives no edge; "
            "the same for '[ref:' ('[ref: @a'), which gives no ref; or a malformed "
            "reference citation, a '[ref:' bracket with a valid target and a relation or "
            "a ';' anywhere in it, '[ref: @a (supports)]', which gives no ref and no edge), "
            "W_UNQUOTED_PATH_WITH_SPACES (F6 [cross-boundary-edge] "
            "path with spaces), W_MALFORMED_EDGE (a line that gives no F6 "
            "[cross-boundary-edge] edge, a citation on it still gives its edge: in a "
            "paragraph whose nearest enclosing container is a blockquote, an '[edge:' "
            "line that is not a valid F6 [cross-boundary-edge] edge, an '[edge:' lazy "
            "continuation line, with fewer '>' than its blockquote depth, and every "
            "other non-blank line "
            "beside a valid edge line that does not start with '[meta:'; elsewhere any '[edge:' line, including one in a "
            "heading or a list item inside a blockquote), "
            "W_MALFORMED_METADATA (a line that starts with '[meta:' and gives no "
            "metadata: in a blockquote paragraph a line that is not a valid F7 "
            "[metadata-line] line, a lazy one, a valid one with no node, and, beside a valid F7 "
            "line and no valid edge line, every other line that is not an '[edge:' line; "
            "elsewhere any '[meta:' line), W_DUPLICATE_METADATA_KEY (a valid F7 line "
            "whose node already has its key), W_UNKNOWN_METADATA_KEY and "
            "W_INVALID_METADATA_VALUE (a key or value the config's 'metadata' schema "
            "rejects), "
            "W_UNKNOWN_QUALIFIER "
            "(qualifier not configured for its type), W_UNKNOWN_RELATION (typed "
            "citation or F6 [cross-boundary-edge] relation that is neither in the "
            "config 'relations' nor a containment_defaults relation; not checked when "
            "a config omits 'relations'), W_EMPHASIS_HEADER (a declaration header "
            "in emphasis instead of Strong, with a configured type and a terminal "
            "colon: single asterisks, single underscores or emphasis around Strong; "
            "it declares no node), "
            "W_CONTINUATION_HEADER (a declaration-shaped or heading-shaped line that "
            "continues a paragraph: indented, soft-wrapped or lazy, or after an alert "
            "marker in the same blockquote paragraph; it declares no node and opens no "
            "heading), W_MISALIGNED_INDENT (a line that starts a block indented between "
            "the marker and the content of the list item above it, or past the marker "
            "of an empty item, so the block is not in that item; columns from the line "
            "start, tab stops every 4, counted in the item's innermost blockquote), "
            "W_INDENTED_CODE_HEADER (a declaration, a heading, a typed citation, or an "
            "F6 [cross-boundary-edge] or F7 [metadata-line] line in an indented code "
            "block, which gives nothing; the one check that reads code, and fenced "
            "code is never read; like the two before it, an indentation guard that "
            "changes no graph), "
            "H_UNTYPED_ARROW (a hint, not a warning: an arrow "
            "citation with a target in a clause with no relation, '[-> @a, @b]' or "
            "'[-> @a (supports); @b]', with no dropped list item and no relation-only "
            "clause; its message gives the replacement, '[ref: @a, @b]' or "
            "'[-> @a (supports)] [ref: @b]'; printed on every run, never counted by "
            "--strict-lint), E_FILE_NOT_FOUND (input file "
            "missing; always exit 1). Exit 1 on an error: E_FILE_NOT_FOUND, or an "
            "'Error:' line (among others a path or directory that cannot be read, a "
            "found path that is not a regular file, a file that is not UTF-8 text, a "
            "missing or invalid --config, a --parser other than the default); with no "
            "error, exit 0, or 1 with --strict-lint when any warning is reported."
        ),
        "positional_args": [],
        "flags": {
            "--strict-lint": {
                "type": "boolean",
                "default": False,
                "description": (
                    "Exit 1 if any warning is reported (S4 [header-grammar]). A hint "
                    "(H_ code) is not a warning: a run with only hints exits 0."
                ),
            },
        },
        "output": {
            "default": (
                "One finding per line: 'file:line [CODE] message' for a warning, "
                "'file:line [CODE] hint: message' for a hint (an H_ code). "
                "Final summary: 'N warning(s).' or '0 warnings.' with no finding; "
                "'N warning(s), M hint(s).' when there are hints."
            ),
        },
        "examples": [
            "prosedag doc.md lint",
            "prosedag docs/ lint --strict-lint",
            "prosedag doc.md --config custom.json lint",
        ],
    },
]

GLOBAL_FLAGS: dict[str, dict[str, Any]] = {
    "--config": {
        "type": "string",
        "default": None,
        "description": (
            "Config file path passed to the parser's load_config(). "
            "Defaults to searching for graph_config.json in the working directory. "
            "A path that is not a file is an error (exit 1) for every parser and "
            "command; with the default parser a file that does not parse, whose "
            "top level is not an object, with a known key of the wrong type, or "
            "with a legacy key (node_types, qualified_node_types, edges, identity, "  # retired-term-ok: rejected legacy keys
            "default_citation_relation) is also an error. It never falls back to "
            "the defaults."
        ),
    },
    "--parser": {
        "type": "string",
        "default": "prosedag.parsers.markdown_parser",
        "description": "Importable module exporting parse(doc_path, config=None) -> GraphIR.",
    },
    "--schema": {
        "type": "boolean",
        "default": False,
        "description": (
            "Print this manifest as JSON and exit. "
            "Optionally pass a command name to get one entry: prosedag --schema check."
        ),
    },
}

NOTES = [
    "Bootstrap: 'prosedag --schema' prints this manifest. 'prosedag --schema <command>' prints one entry.",
    "Node IDs use the format @type:slug (e.g. @argument:source-orthogonality). Aliases [@ALIAS] and file.md#@id targets resolve to that ID through one workspace-wide resolver.",
    "The 'nodes' field in check --json counts declared nodes only; edge endpoints that resolve to no declared node are not counted.",
    "Exit codes: 0 = success; 1 = a check / cycles failure, lint --strict-lint warnings, or an error (missing input path, a path or directory that cannot be read, a found path that is not a regular file, a file that is not UTF-8 text, missing or invalid --config, parser import failure, lint with a --parser other than the default, unknown or unloadable export format, a third-party formatter that raises, a mermaid label or relation that cannot be written, node not found); 2 = usage error (argparse: no command, unknown argument, missing node ID).",
    "Fatal, exit 1, message prefixed with the code: E_DUPLICATE_NODE_ID (two declarations produce one canonical ID, or an alias equals another node's canonical ID).",
    "Single-file variant: standalone/prosedag_cli.py — same parser and engine, no package install required.",
]
