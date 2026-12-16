# The ProseDAG reference parser

A second, independent reading of `docs/specification.md`, used in tests only. It was written from the spec alone, in a sandboxed session with no access to the product's code (spec-conformance plan, step 7).

| File | What it is |
|---|---|
| `refparser.py` | The reference parser: `parse(files, packaged_config, config)`, returning the normal form of the conformance format (`local_docs/conformance/format.md`, section 2). |
| `refparser_harness.py` | Normal form and diff. It runs the reference over the conformance file on its own: `python tests/reference/refparser_harness.py [--rule SLUG] [--id ID -v]`. Stdlib only; the blind session used it as `run_examples.py`. |
| `test_reference_parser.py` | Runs in every suite run (about 10 s). (1) The reference reproduces the expected block of every example in `tests/conformance/spec_examples.json`. (2) The reference and the product agree on those examples, on `samples/` and on `corpus_slice.jsonl`. |
| `corpus_slice.jsonl` | Every 12th row of `local_docs/code_review/parser_corpus.jsonl` (generated inputs), plus all its hand-written `fixed-*` rows: 1,014 documents. `local_docs/conformance/compare_reference.py` runs the full corpus (about 12,000) and groups the disagreements. |

**When the test fails.** Triage the case as a product bug, a spec gap or a reference error. Change the reference's reading of the spec only together with a recorded spec decision, and add that decision to the list at the end of this file. Never change the reference only to make it match the product: then it stops being an independent check. A change that keeps the reading (types, style) needs no decision (decision `conformance-reference-home`).

## Findings

Where the spec is silent, unclear or self-contradictory. No example contradicts the rule text: every example passes (442/442), and none needed a bend the text does not support.

1. **S6 / FR3 [cross-file-resolution]: findings of an untyped citation in a single document.**
   Text: "Missing files → `E_FILE_NOT_FOUND`"; "for an untyped citation only in workspace mode (more than one file)" (said of `E_TARGET_NOT_FOUND`).
   Question: do the file checks (`E_FILE_NOT_FOUND`, `E_TARGET_NOT_FOUND_IN_FILE`) of an untyped file-qualified citation also wait for workspace mode?
   Readings: (a) only the target check is gated; (b) every check of an untyped citation is gated. `citation-grammar-49` (`[-> @claim:a, file.md#@x, @claim:b]` in one document) expects no `E_FILE_NOT_FOUND`, so (b). The text only gates `E_TARGET_NOT_FOUND`, so the example goes beyond it. Chosen: (b). Typed citations and F6 edges are always checked (FR3 example, one file). `E_AMBIGUOUS_TARGET` is never gated (FR2 says "in one file or across files").

2. **EC1 / section 7: an orphan edge whose target is also unbound.**
   Text: the orphan edge "is reported under `E_ORPHAN_EDGE`, not as a dangling edge". Question: does it also give `E_TARGET_NOT_FOUND`? Chosen: no (`citation-grammar-67`, `-83` agree). Silent: whether `E_FILE_NOT_FOUND` / `E_PROVENANCE_MISMATCH` still apply to an orphan file-qualified edge. Chosen: yes, they stay; only the two "target not found" codes are dropped.

3. **Section 7: how many findings per citation.**
   Text: "A code appears once per finding", "one `E_ORPHAN_EDGE`..." but not what a finding is for a typed citation written twice, or as both `[-> @x (r)]` and `> [edge: r] -> @x`. `data-model-14` / `-15` (typed citation plus F6 edge, same triple, one `E_ORPHAN_EDGE`) show a finding is per distinct edge, since "edges are a set" (S15). Chosen: typed and F6 findings (orphan, not-found, file, provenance) are deduplicated per (code, edge triple, file part); untyped findings are one per citation target occurrence (refs "are not a set"); `E_AMBIGUOUS_TARGET` of an untyped citation likewise. Other multiplicities are a guess; no example separates them (`file-qualified-citation-7` has five distinct triples).

4. **S6: the EBNF does not admit what the prose says is dropped.**
   `CitationBlock`/`TargetList` have no production for a junk item (`junk` in `[-> @a, junk, @b (supports)]`), yet the prose says it is dropped and the rest parses. Chosen: the prose. The parser splits the bracket on `;`, each clause on `,`, keeps items that are a `Target`, and drops the rest; a bracket with no valid target is prose. A clause with only junk (`[-> @a; junk]`) is dropped the same way (spec silent).

5. **S6: a relation after the list.** `TargetClause` allows `CitationWs` (possibly empty) before `(`, so `@a(supports)` is target `@a` with relation `supports`; the prose lists `[-> @claim:a(supports)` only as an unclosed one. Chosen: the grammar (relation = the last parenthesised `[a-z][a-z0-9_-]*` of the clause).

6. **S4: what text a `Strong` span yields.** "the normalized text payload extracted from the `Strong` span" is defined for text, code spans (FR6 rule 3) and breaks only. Chosen: text and escape/entity text as rendered, code spans raw, breaks as one space, inline HTML raw; emphasis markers dropped, images and link destinations ignored.

7. **S8: a heading inside a blockquote.** The spec says a header in a blockquote *paragraph* declares a node, and F6 needs a paragraph; it says nothing about a typed heading in a top-level blockquote. Chosen: a heading in a blockquote scopes like any heading of its level (outside lists); inside a list it is handled as in a list item. (Untested by any example; `edge-block-grammar-10` and `-31` have only an untyped one.)

8. **EC1: typed citation in an untyped heading that is not top level.** Text: "includes a typed citation written in an untyped top-level heading". For `## Notes [-> @x (r)]` under `# **Goal (G):**` the heading pops nothing of the goal, so the source is the goal. Chosen: source = nearest enclosing node after the heading has closed the scopes it ends (same rule as any block). Only the top-level case is exemplified.

9. **S3 / EC5: alias lookup details.** Silent on case (`@aud-01` vs `@AUD-01`) and on an alias equal to its own node's canonical ID. Chosen: exact, case-sensitive match; an alias equal to its own node's ID is harmless; an alias equal to a *different* node's ID is fatal. Citation targets are not case-normalised (`@Claim:A` does not bind `@claim:a`), although F5's row says "Normalized canonical target ID" without defining it.

10. **EC6: path comparison.** Silent on `./a.md`, `a/../a.md`, backslashes, case. Chosen: `posixpath.normpath` of the cited path against the normalised workspace file keys; otherwise exact. With a missing file and an ambiguous alias both `E_FILE_NOT_FOUND` and `E_AMBIGUOUS_TARGET` are reported (the text only says a file qualifier never disambiguates).

11. **S15 `line` for a citation that wraps over an inert span.** "the line that holds the citation's arrow". markdown-it turns the newline of a multi-line code span into a space, so the parser recovers the lost newlines from the raw inline content (`data-model-17`: arrow after a two-line code span is on line 5). Images count the newlines of their alt text; a newline inside a link destination or title is not counted (spec silent, not recovered).

12. **S1: `slugify(Type)`.** The formula uses `slugify` for the type and `slugify-capped(.., 64)` for the topic; only the second is defined. Chosen: the same algorithm without the cap (types come from config and are short).

13. **S8 sketch vs rules.** The section 4.2 code does not model the EC2 cut (it says so) and its list-depth handling differs in detail from list-item rules 1–3; the parser follows the prose: a `CUT` frame pushed by an untyped heading in an item hides every frame below it except top-level typed headings, until the item's list depth closes. Also, the sketch's `on_heading` pops `SECTION_LEAD`/`LIST_ITEM` frames of any depth, which only matters outside lists (inside lists headings never reach it).

14. **S14: frontmatter.** "YAML frontmatter is skipped": opening `---` on line 1 and the next line that is `---` or `...`. Silent on an unclosed frontmatter (chosen: not frontmatter, the document is read as is) and on trailing spaces after the fence (chosen: allowed).

15. **S7: F6 prefix counting.** "as many `>` on its source line as its blockquote depth": the parser counts the `>` characters in the part of the raw source line before the paragraph's text for that line (list markers and indentation included in the prefix). Blockquote depth counts every blockquote ancestor, also across list items.

## Progress

- Round 1: first full implementation. `--graph-only` 439/442, with `check` 434/442. Failing: data-model-17 (line after multi-line code span), edge-block-grammar-10/-31 (F6 accepted in a heading), citation-grammar-49/-67/-83 and data-model-14/-15 (check multiplicity and gating).
- Round 2: F6 only in paragraphs, code-span newline recovery, per-edge dedupe of edge findings, untyped gating, no `E_TARGET_NOT_FOUND` for orphan edges. 442/442 with and without `--graph-only`. Fuzz (1500 random line mixes) found no crash; 5000-node document parses in 0.4 s.

## Changes after the blind session (orchestrator, steps 7 and 8)

The file above this section, and `refparser.py` as first copied, are the blind session's work (Sonnet, headless, $1.27, 19 turns, 2026-11-21; the blindness audit passed after review: every tool call stayed in its folder or in its own sandbox scratchpad). Changed since, by the orchestrator:

- **Style** (no change of reading): ruff fixes (`Optional[x]` to `x | None`, one statement per line, an unused import); `noqa: C901` on `walk_file` and `parse`.
- **Fixes where the spec text decides** (step 8, `triage.md` section "Steps 7 and 8", R1 to R4), each marked `[step 8 fix Rn]` in the code:
  - R1: an untyped citation whose target binds is checked against its file part in every mode; only an undeclared target waits for workspace mode (section 7, EC6 / T-18). Finding 1 above read the gate too widely.
  - R2: one `E_ORPHAN_EDGE` per distinct orphan edge, not per edge and file part (edges are a set; `data-model-14`, `-15`).
  - R3: an ambiguous file-qualified citation binds to no node, so its ref keeps the target as written, file included (S6 *Unbound targets*, T-12).
  - R4: an orphan edge whose target binds to no node gets none of the not-found codes, `E_FILE_NOT_FOUND` included (EC1: "not as a dangling edge").
- **Decided questions** (`conformance-triage-5`, D-1 to D-7): the `OPEN` switches that held the open questions during step 8 are gone; the code follows the decided readings, each marked `[D-n]` or `[conformance-triage-5, D-n]`: whitespace before the colon (D-1), decoded whitespace before the span (D-2), a decoded colon (D-3), frontmatter (D-4), the finding units of section 7 (`_add_findings`, D-5), file parts matched by path suffix (`named_files`, D-6), and the header payload without HTML tags (D-7). The blind readings these replace are in the findings above (6, 10, 14) and in `triage.md`.
- **S-1** (`conformance-triage-6`): any whitespace before the header colon, judged on the decoded text, marked `[D-1, S-1]`.
- **Moved to `tests/reference/`** (`conformance-reference-home`, 2026-11-21), from `local_docs/conformance/reference/`. Two `assert ... map is not None` lines in `refparser.py` and one annotation in the harness, for mypy; no change of reading.
- **Relation classes** (decisions `rc-spec-placement`, `rc-mixed-cycle`, `rc-default-causal`, `local_docs/relation_classes/decisions.md`; relation-classes plan step 2, 2026-11-21): `E_CYCLE` counts the cycles of the causal subgraph only, an edge leaving it only when `relation_classes` classes its relation `flow` (S17 [causal-acyclicity]). Written blind from the amended spec by a headless Sonnet session with a sandboxed shell ($0.23, 7 turns, audit clean; log `.git/relation-classes-logs/reference-20261121-121304.jsonl`), marked `[relation classes]`. Its two findings, a class value other than `causal` / `flow` and a `relation_classes` that is not an object, are config errors, which are tool behaviour (`rc-config-validation`) and outside the reference's scope.
- **Node metadata** (decisions `nm-syntax`, `nm-attach`, `nm-duplicate-key`, `nm-value-raw`, `nm-conformance-field`, `local_docs/node_metadata/decisions.md`; node-metadata plan step 2, 2026-11-21): each node's output carries `metadata`, set by F7 [metadata-line] lines, the lines F6 can stand on, on the node an F6 edge there would come from; the first value of a key is kept, the value as written; a citation on a valid F7 line gives no edge and no ref (S18 [metadata-grammar]). Lint (S18 *Advisory*, S19 [metadata-policy]) is outside the reference's scope, as all lint is. Written blind from the amended spec by a headless Sonnet session with a sandboxed shell ($0.27, 9 turns; log `.git/node-metadata-logs/reference-20261121-083119.jsonl`), marked `[node metadata]`. The audit flagged one call, a false positive (the `...` of a quotation in its notes); all eight commands stayed in its folder. Its two findings (only a valid F7 line hides its citations; first value in document order) are the spec's reading (`local_docs/node_metadata/triage.md`, "Step 2").
- **Reference citation** (decisions `rk-keyword`, `rk-grammar`, `rk-spec-choices`, `rk-review-rulings`, `local_docs/ref_keyword/decisions.md`; ref-keyword plan step 2, 2026-12-04): F8 [ref-citation] `[ref: @a, @b]` gives ref sites and never an edge; a relation or a `;` anywhere makes the bracket malformed (nothing recorded); one opener pattern (`[->`, `[→`, `[ref:`) so the last-opener and unclosed rules cover both kinds; emphasis and `Strong` split an opener (S6 *Opener*). Lint (the `H_UNTYPED_ARROW` hint included) is outside the reference's scope, as all lint is. Written blind from the amended spec by a headless Sonnet session with a sandboxed shell ($0.28; log `.git/ref-keyword-logs/reference-20261204-000108.jsonl`; diff `local_docs/ref_keyword/blind/reference/refparser.diff`), marked `[ref keyword]` / `[ref opener]`; audit clean. Its two findings (emphasis transparent inside a body; a trailing relation cut after the longest `Target`) are readings the spec allows (`local_docs/ref_keyword/triage.md`, RK-16, RK-17).
