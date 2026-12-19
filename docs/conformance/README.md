# Conformance examples

Executable examples of the [ProseDAG specification](../specification.md), one file per rule, named by the rule's slug. The spec shows one example per rule, the plain case; these files hold the rest. `tests/meta/test_spec_conformance.py` runs every example against the package and the amalgam, and `scripts/build_conformance.py` writes them all, with the packaged config, to `tests/conformance/spec_examples.json` for other implementations.

## Format

An example is a group of fenced blocks with only blank lines between them:

1. One or more input fences, info string `markdown`. With `file=<path>` on each, the example is a workspace of those files; otherwise a single document.
2. Optionally, one `json config` fence: a config as S11 [`config-contract`] describes, merged with the packaged config `prosedag/parsers/graph_config.json`, which applies alone when there is no config fence.
3. One `json expected` fence: what a conforming implementation produces, read as the spec's *Conformance* paragraph explains.

The line above each group says what it tests. An example's ID is `<slug>-<n>`: the spec's example of the rule is 1, this folder's follow in order.

## Files, in spec order

Each entry counts the examples in the file, besides the one in the spec.

- [F1 [`node-declaration`] - Node Declaration](node-declaration.md) (5 more examples)
- [F2 [`qualified-declaration`] - Qualified Node Declaration](qualified-declaration.md) (4 more examples)
- [F3 [`containment-edge`] - Containment Edge](containment-edge.md) (3 more examples)
- [F4 [`untyped-citation`] - Untyped Citation](untyped-citation.md) (4 more examples)
- [F5 [`typed-citation`] - Typed Citation](typed-citation.md) (5 more examples)
- [F6 [`cross-boundary-edge`] - Cross-Boundary Edge](cross-boundary-edge.md) (3 more examples)
- [F7 [`metadata-line`] - Metadata Line](metadata-line.md) (3 more examples)
- [F8 [`ref-citation`] - Reference Citation](ref-citation.md) (16 more examples)
- [S1 [`canonical-id`] - Canonical ID Construction](canonical-id.md) (10 more examples)
- [S2 [`id-invariance`] - Invariance Guarantees](id-invariance.md) (3 more examples)
- [S3 [`alias-resolution`] - Aliases](alias-resolution.md) (8 more examples)
- [S4 [`header-grammar`] - Node Declaration Header Grammar (Forms F1 [node-declaration] & F2 [qualified-declaration])](header-grammar.md) (54 more examples)
- [S5 [`compiler-linter-split`] - Compiler vs. Linter Decoupling](compiler-linter-split.md) (56 more examples)
- [S6 [`citation-grammar`] - Compound Citation Grammar (Forms F4 [untyped-citation], F5 [typed-citation] & F8 [ref-citation])](citation-grammar.md) (108 more examples)
- [S7 [`edge-block-grammar`] - Cross-Boundary Edge Grammar (F6 [cross-boundary-edge])](edge-block-grammar.md) (38 more examples)
- [S18 [`metadata-grammar`] - Node Metadata Grammar (F7 [metadata-line])](metadata-grammar.md) (20 more examples)
- [S8 [`scope-stack`] - Architecture](scope-stack.md) (21 more examples)
- [S9 [`supersession`] - The Explicit Supersession Rule](supersession.md) (7 more examples)
- [S10 [`hierarchy-dag-separation`] - Structural Hierarchy vs. Causal DAG Separation](hierarchy-dag-separation.md) (4 more examples)
- [S20 [`indentation-guards`] - Indentation Guards (lint)](indentation-guards.md) (47 more examples)
- [S11 [`config-contract`] - Configuration Contract](config-contract.md) (9 more examples)
- [S12 [`qualifier-policy`] - Qualifier Validation Policy](qualifier-policy.md) (4 more examples)
- [S13 [`containment-precedence`] - Precedence Rules for Containment Defaults](containment-precedence.md) (6 more examples)
- [S14 [`immutable-syntax`] - Immutable Syntax Invariants (Non-Configurable)](immutable-syntax.md) (5 more examples)
- [S19 [`metadata-policy`] - Metadata Validation Policy](metadata-policy.md) (11 more examples)
- [S15 [`data-model`] - Data Types](data-model.md) (17 more examples)
- [S16 [`path-provenance`] - File Paths as Provenance, Not Identity](path-provenance.md) (2 more examples)
- [S17 [`causal-acyclicity`] - Causal Acyclicity](causal-acyclicity.md) (10 more examples)
- [FR1 [`false-positive-parse`] - False positive parse](false-positive-parse.md) (4 more examples)
- [FR2 [`id-collision`] - ID collision](id-collision.md) (6 more examples)
- [FR3 [`cross-file-resolution`] - Cross-file resolution failure](cross-file-resolution.md) (6 more examples)
- [FR4 [`invisible-breakage`] - Invisible breakage](invisible-breakage.md) (3 more examples)
- [FR5 [`markdown-pattern-collision`] - Markdown pattern collision](markdown-pattern-collision.md) (2 more examples)
- [FR6 [`code-fence-isolation`] - Code fence contamination](code-fence-isolation.md) (24 more examples)
- [EC1 [`root-level-citation`] - Root-Level Citations](root-level-citation.md) (9 more examples)
- [EC2 [`nested-typed-citation`] - Nested Typed Citations](nested-typed-citation.md) (17 more examples)
- [EC3 [`multi-target-citation`] - Multi-Target and Mixed-Relation Citations](multi-target-citation.md) (5 more examples)
- [EC4 [`same-slug-different-type`] - Same Slug, Different Types](same-slug-different-type.md) (2 more examples)
- [EC5 [`alias-citation`] - Citation to an Alias Code](alias-citation.md) (4 more examples)
- [EC6 [`file-qualified-citation`] - File-Qualified Citation](file-qualified-citation.md) (11 more examples)
- [EC7 [`alert-in-blockquote`] - GFM Alert Inside Blockquote](alert-in-blockquote.md) (4 more examples)
- [X1 [`single-document-example`] - Single-Document Technical Argument (`storage.md`)](single-document-example.md) (1 more example)
- [X2 [`workspace-example`] - Multi-File Cross-Reference Workspace](workspace-example.md) (2 more examples)
