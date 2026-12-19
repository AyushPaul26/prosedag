# Code Audit Criteria - proseDAG

## Table of contents

- [Severity scale](#severity-scale)
- [Universal Rules R1-R13](#universal-rules)
  - R1 `control-flow` - Control flow simplicity
  - R2 `bounded-loops` - Bounded loops
  - R3 `abstraction-level` - Single level of abstraction
  - R4 `internal-invariants` - Internal assertion and check density
  - R5 `variable-scope` - Minimal variable scope
  - R6 `error-handling` - Return value and exception handling
  - R7 `boundary-validation` - Parameter validation at system boundaries
  - R8 `single-responsibility` - Single responsibility
  - R9 `dependency-direction` - Dependency direction
  - R10 `multistate-propagation` - Completeness of multi-state propagation
  - R11 `mutable-input` - Mutable input integrity
  - R12 `audit-searchability` - Identifier and comment grep-safety
  - R13 `doc-guards` - Each doc has a reader, a purpose and a guard ([Docs register](#docs-register))
- [Project-specific invariants P1-P8](#project-specific-invariants)
  - P1 `ir-boundary` - GraphIR is the only parser/engine contract (extends R9)
  - P2 `verdict-integrity` - No silent pass from `check` (extends R10)
  - P3 `id-canonicalisation` - One resolver for node identity (extends R7)
  - P4 `compiler-linter-parity` - Linter and parser share one grammar (extends R4)
  - P5 `code-isolation` - Code and frontmatter are invisible to the graph (extends R7)
  - P6 `amalgam-parity` - Standalone script behaves like the package (extends R9)
  - P7 `cli-contract` - `--schema`, exit codes and JSON keys are a contract (extends R7)
  - P8 `output-determinism` - Same input, byte-identical output (extends R5)
- [Applying the criteria](#applying-the-criteria)
- [Enforcement status](#enforcement-status)
- [Relationship to the cspgen criteria](#relationship-to-the-cspgen-criteria)
- [Output format](#output-format)

---

**Audience:** You are an AI agent. This is your adversarial review protocol for the proseDAG codebase.

Apply this document when you are asked to audit a module, review a change, or verify that a parser, engine routine, formatter or CLI path meets the proseDAG quality standard. It is the adversarial complement to the spec (`docs/specification.md`) and `docs/architecture.md`: it tells you what to look for, how to classify it, and how to report it.

**Scope:** Apply R1-R12 to every Python file in the repository except `standalone/prosedag_cli.py`, which is generated - audit its sources in `prosedag/` instead, and apply only P6 to the generated file. Apply P1-P8 additionally where each rule's *Applies to* line says.

**Conflict handling:** If applying a rule would add unnecessary complexity or violate a stated non-goal in `docs/roadmap.md` (small core, stdlib + markdown-it-py only), stop. Name the conflict explicitly and ask before forcing a refactor.

**Relationship to the test suite:** `tests/meta/` enforces a subset of these rules mechanically (see [Enforcement status](#enforcement-status)). Open defects found by an audit may be recorded as `xfail(strict=True)` tests in `tests/test_known_bugs.py`; if an audit finds a new violation class, a corresponding regression or meta test should follow.

**Test string preservation:** Before changing a diagnostic message or a `W_*` / `E_*` code, check whether any test asserts its substring (`grep -rn "<token>" tests/`). Either preserve the asserted token or update the companion test in the same change.

**Output contract:** Every audit session produces output in the format at the bottom of this document. Produce all four sections (CRITICAL, SIGNIFICANT, MINOR, SUMMARY). Write `none found` for any level with no findings. Do not skip levels.

---

## Severity scale

| Level | Meaning |
|---|---|
| **CRITICAL** | Silent incorrect behaviour, undetected failure, cross-call state contamination, or a broken invariant the tool claims to guarantee. For proseDAG the canonical case is `check` exiting 0 on a document that violates a check it reports as PASS. |
| **SIGNIFICANT** | A condition that will cause a visible failure, unhandled crash, misleading diagnostic, or severe maintenance hazard under plausible inputs or extensions. |
| **MINOR** | A style, nesting, or clarity issue that does not affect correctness but degrades readability, testability, or future maintainability. |

---

## Universal Rules

R1-R12 keep the same IDs and slugs as the cspgen criteria so findings read the same across both repositories. The rule statements are unchanged; the notes are rewritten for this codebase.

**R1 [`control-flow`] - Control flow simplicity.**
No function should have more than 2 levels of nesting without a guard clause. Hidden control flow via exceptions used as signals, and non-obvious early returns, are MINOR findings. Use guard clauses to flatten: validate and return/raise at the top rather than nesting the happy path.

*Python note:* `else` after `return`/`raise` adds dead nesting with no benefit - flag it. (Enforced in CI via `tests/meta/test_code_invariants.py`.)

*Python note:* A variable reassigned to a different type within the same function body is a MINOR finding. Typical shape here: a `ValidationResult` bound early in a CLI dispatcher and later reused for a `set[str]` of ancestors. Use a distinct name for each type. Mypy catches this mechanically (`[assignment]` error).

*Early exit inside a scanning loop:* A `return` inside a per-token or per-line loop that was meant to skip one item (`continue`) silently truncates the scan. In a linter or validator this is **SIGNIFICANT** (findings after the exit point are never reported).

---

**R2 [`bounded-loops`] - Bounded loops.**
Every loop must have a demonstrably finite upper bound. The bound may be explicit (a counter against a fixed value) or implicit (a visited-set guard that prevents re-enqueuing states from a finite state space). An implicit bound must be justified by construction, not assumed.

*Python note:* `while queue:` is bounded if and only if the queue draws from a finite set and each element is enqueued at most once - a visited-set guard satisfies this. Graph traversals (`ancestors`, `descendants`, iterative DFS in `find_cycle`) must keep that guard. A `while` loop with no such guard and a mutable termination condition is a SIGNIFICANT finding. Path-reconstruction loops following parent pointers are bounded by acyclicity of the parent map; that acyclicity must follow from construction.

*Token-cursor loops:* Loops of the form `while i < len(tokens):` must advance `i` on every branch. A branch that `continue`s without advancing is an infinite loop on the triggering input (**SIGNIFICANT**). The same applies to scanners such as the balanced-parenthesis scanner over a header string.

*Known backlog:* Ruff C901 is enabled with `max-complexity = 18`. The functions listed in `local_docs/archived/pass1/ruff_issue_note.md` are the pre-acknowledged baseline. New C901 violations beyond that baseline are MINOR findings.

*Common C901 contributors (non-obvious):* Every `and`/`or` inside an `if` condition counts as a separate branch - `if a and b and c` contributes 2 branch points, not 1. Extracting compound conditions into a named predicate function removes those branches from the caller's score and makes the predicate independently testable.

---

**R3 [`abstraction-level`] - Single level of abstraction.**
A function should operate at one conceptual level throughout its body. Flag functions that mix orchestration (command dispatch, token walking) with mechanical work (string formatting, JSON shaping, regex group unpacking). Line count is secondary - a flat 70-line pipeline is cleaner than a 30-line function with four nesting levels.

*Python note:* Nested helper functions are acceptable for short closures capturing local state (e.g. a `resolve()` closure over a per-document symbol table). They become a MINOR finding when the nested function exceeds ~10 lines or contains domain logic that warrants independent unit testing.

---

**R4 [`internal-invariants`] - Internal assertion and check density.**
Functions operating downstream of validated boundaries must assert their internal invariants before computation. Assertions inside pure-computation functions aid debugging; their absence is MINOR unless a violated invariant causes silent state corruption downstream (which is SIGNIFICANT).

*Python note:* Do not use `assert` for boundary validation - assertions are compiled out under `-O`. Use `assert` strictly for internal sanity checks and impossible states. Boundary validation belongs in R7.

*Graph result soundness:* Algorithms that return structural evidence must return *valid* evidence, not merely members of the edge set:
- **Cycle reports** (`find_cycle`): non-empty, continuous (`v_i == u_(i+1 mod k)`), every pair an edge of the graph.
- **Paths** (`longest_path`, `chain`): simple (`len(P) == len(set(P))`) and step-continuous.
- **Orders** (`topological_order`): contain every node exactly once and respect every edge.

Returning a sequence that fails these checks while the caller reports it as evidence is **CRITICAL** (broken tool guarantee).

*Exhaustive dispatch:* An `if/elif` chain over a closed set (CLI subcommands, scope frame types `HEADING` / `SECTION_LEAD` / `LIST_ITEM`) should end in an explicit `else: raise ...` backstop even when argparse or construction makes it unreachable. Omitting it is MINOR, or SIGNIFICANT if the dispatch sits on an unvalidated boundary (R7).

*Dynamic parametrization non-emptiness:* Test modules that generate cases from filesystem scans or introspection must include a test asserting the discovered set is non-empty (`test_discovery_is_non_empty`). Silently evaluating a meta-test over an empty case set is **SIGNIFICANT**.

---

**R5 [`variable-scope`] - Minimal variable scope.**
Variables should be declared as close to their use as possible. Module-level mutable state is CRITICAL if it can affect results across calls.

*Python-specific findings:*
- **Mutable default arguments:** `def f(x=[])` / `def f(x={})` shares the default across calls - CRITICAL for any default that accumulates state. Dataclass fields must use `field(default_factory=...)`.
- **Module-level defaults returned by reference:** A loader that returns a module-level dict (e.g. bundled config defaults) itself, rather than a copy, lets any caller's mutation contaminate every later call in the same process. CRITICAL if any caller mutates the result; MINOR (latent) otherwise. Return `copy.deepcopy(...)` or a freshly built dict.
- **Late-binding closures in loops:** Closures capturing a loop variable by reference - CRITICAL if the callable outlives the iteration, MINOR if called and discarded immediately. Bind by default argument.
- **Loop variable leakage:** Flag any use of a loop variable after its loop where the post-loop value is ambiguous or relies on the iterable being non-empty.
- **Dead local assignments (Ruff F841):** Locals that are never read, usually left behind during helper extraction (**MINOR**).

---

**R6 [`error-handling`] - Return value and exception handling.**
Every call that can raise must be either caught with a specific exception type or allowed to propagate deliberately. A function that returns `None` on failure must have every call site checked for `None` before dereferencing.

*Python note:* `except Exception: pass` or bare `except:` that swallows errors without logging or re-raising is **CRITICAL** when the swallowed failure can change a `check` verdict or graph content, and **SIGNIFICANT** when it only produces a misleading error (e.g. a broken formatter plugin reported as "Unknown format"). Comparing singletons with `==` instead of `is` is MINOR.

*Semantic exception smuggling at boundaries:* Catching generic exceptions (`ValueError`, `TypeError`, `KeyError`) around compound orchestration masks internal bugs as user-input errors. The CLI must catch only targeted exception types, or validate before invoking deep execution. Where a domain failure is signalled with a builtin (e.g. duplicate node IDs in `merge()` raising `ValueError`), prefer a dedicated subclass (`class DuplicateNodeError(ValueError)`) and catch that. Catching a generic exception around multi-stage computation is **SIGNIFICANT**.

*Presentation crash immunity:* Printing, diagnostic and formatter routines must never index optional fields (`NodeAttr` lookups that can return `None`, empty `sites` lists) without guards. A formatting exception that turns a computed result into a crash is **SIGNIFICANT**. Joins must cast (`", ".join(str(x) for x in seq)`); sorts over mixed-type collections must pass `key=str`.

*Test-harness `xfail` / `skip` scoping:* Catching broad exceptions to trigger `pytest.xfail()` or `pytest.skip()` is prohibited - it reports broken code as "unimplemented". Known-bug tests use the `@pytest.mark.xfail(strict=True, reason=...)` marker on a test that asserts correct behaviour, never a runtime catch. A non-strict xfail is MINOR (a fixed bug goes unnoticed); a broad-catch xfail is **SIGNIFICANT**.

---

**R7 [`boundary-validation`] - Parameter validation at system boundaries.**
The first function in a call chain that receives untrusted input must validate required schema, keys, and value domains. Downstream internal functions may trust prior validation only if that validation exists and is reachable on all ingress paths.

*proseDAG boundaries:* CLI arguments; document files (raw Markdown); config JSON (`load_config`); the return value of a third-party `--parser` module; `GraphIR.from_json`; formatter entry points.

*Relational integrity:* Key presence and standalone types are insufficient. The boundary must enforce relations between fields:
- **Referential integrity:** every edge endpoint and every citation target must resolve to a declared node (`E ⊆ V × V` (edges are pairs of declared nodes)) before the engine runs. The engine's `add_edge` auto-creates unknown endpoints, so this cannot be enforced downstream - see P2.
- **Config coherence:** `qualifiers` keys and the non-wildcard `parent` / `child` names in `containment_defaults` must refer to configured types; unknown top-level keys should warn rather than be silently ignored.

Missing relational integrity at a boundary is **SIGNIFICANT**; when it produces silent wrong output instead of a crash, it is **CRITICAL** (failure-mode-gated severity).

*Explicit-path ingress:* When the user names a resource explicitly (`--config path.json`) and it does not exist or does not parse, the boundary must fail. Falling back silently to defaults is **SIGNIFICANT** (CRITICAL if the defaults change the verdict). Discovery-mode fallbacks (no path given) may warn and continue.

*Order-sensitive equality on set-semantic collections:* Comparing node sets or edge sets with sequence equality is order-dependent. Validators and tests must compare as sets (`set(a) == set(b)`, `{tuple(e) for e in edges}`) (**SIGNIFICANT** in validators, MINOR in tests).

*Fast-path / alternative-command parameter parity:* A global flag accepted on every command (`--config`, `--parser`) must be honoured or explicitly rejected by every command. A command that accepts the flag and silently ignores it (e.g. a lint path that never consults `--parser`) is **SIGNIFICANT**, or **CRITICAL** if the ignored flag changes the verdict.

*Line-ending normalization on raw text ingress:* Regexes matching across lines must not assume `\n` boundaries on disk-sourced text. Either normalize (`text.replace("\r\n", "\n")`) before matching, or use CRLF-tolerant patterns (`\r?\n`). Frontmatter stripping and any pre-parse text scan must be checked against a CRLF fixture (**SIGNIFICANT**).

---

**R8 [`single-responsibility`] - Single responsibility.**
Each function should do one thing. A function that both computes a result and has observable side effects (I/O, global mutation, printing, `sys.exit`) is SIGNIFICANT unless the side effect is its documented purpose. Library functions in `ir.py`, `engine.py`, `parsers/`, `linter.py` and `formatters/` return values and raise; only `cli/` prints or exits. A function whose name describes one operation but performs two distinct transformations is MINOR.

---

**R9 [`dependency-direction`] - Dependency direction.**
Core layers must never import from parser or plugin modules. Allowed direction:

```
cli  ->  parsers, linter, engine, formatters, ir
linter  ->  parsers, ir
parsers, engine, formatters  ->  ir
ir  ->  (stdlib only)
```

Any import against this direction is **CRITICAL** (it breaks parser substitution, the `--parser` contract). Third-party parsers and formatters are reached only through dynamic dispatch (`importlib`, entry points). Details in P1.

*Python note:* Verify that package `__init__.py` files do not re-export across layers. A wildcard import in a core module is CRITICAL even if no imported symbol is used.

---

**R10 [`multistate-propagation`] - Completeness of multi-state propagation.**
Any function returning or consuming a multi-state outcome must handle all states explicitly at every call site. Treating an "unknown" or "could not evaluate" outcome as PASS is **CRITICAL**.

*proseDAG states:* each `check` category is PASS / FAIL, and the overall exit code must be the conjunction of every category it reports (P2). A declaration candidate is one of *declaration*, *ordinary prose*, or *near-miss*; the parser may merge the last two (the spec requires prose immunity), but the linter must keep them distinct (P4).

*Tiered dispatcher fall-through & sentinel conflation:* In a tiered resolver with a fall-through default, a helper must never use one sentinel for both:
1. *Miss* - this tier has no candidate; fall through.
2. *Terminal rejection* - this tier claimed the input and failed; abort and report.

*Concrete failure scenario:* `get_formatter("myfmt")` checks built-ins, then entry points, then `pkg.module:fn`. An installed entry point named `myfmt` whose `ep.load()` raises is swallowed by a broad `except`, treated as a miss, and the user is told the format is unknown - the real import error is lost.

*Severity:* **SIGNIFICANT** in general; **CRITICAL** if the fall-through tier can produce a different result for an input already rejected upstream.

---

**R11 [`mutable-input`] - Mutable input integrity.**
A function receiving mutable containers must not mutate them in place unless that is its explicit, documented contract.

*Python note:* Undocumented in-place mutation is SIGNIFICANT. A mutation documented only in the docstring, under a name that suggests a pure check (`validate_*`, `check_*`, `get_*`), is MINOR - the name is what call sites read. Either return a new object, or name the function for what it does (`normalize_*`, `resolve_*`).

---

**R12 [`audit-searchability`] - Identifier and comment grep-safety.**
The audit protocol verifies findings by text search. Code that defeats grep corrupts the audit process itself.

*Identifiers - MINOR:*
- No Unicode characters in any Python identifier. (Enforced: Ruff PLC2401 and `tests/meta/test_unicode_hygiene.py`.)
- No ad-hoc abbreviations that collide with domain names in search or error messages (e.g. a vowel-stripped subparser abbreviation next to a function `lint`). The accepted short forms are `ir`, `dag`, `cfg`, `attr`, `nid`, `tok`; anything else is spelled out.

*Comments and docstrings - MINOR, case-by-case:*
- In prose, prefer the ASCII form a reader would type: `->`, `<=`, `!=`, `-`.
- **proseDAG carve-out:** `→` is a valid ProseDAG citation arrow. In string literals, test fixtures, sample documents and docstring *examples of syntax*, `→` is data under test and must not be "cleaned" to ASCII. Only prose commentary is subject to the ASCII preference.
- Invisible and bidi control characters are banned everywhere (enforced by `tests/meta/test_unicode_hygiene.py`).
- A permitted mathematical symbol must carry a parenthetical gloss: `⊆ (subset of)`.

*Spec citations:* Code, tests and docs cite the spec by stable rule ID plus slug (e.g. `S9 [supersession]`, `F6 [cross-boundary-edge]`), never by bare section number (such as section 4.4), which changes when the spec is reorganised. The spec registry (`local_docs/archived/pass1/naming_and_spec_cleanup.md` Part B) has landed, so a bare section-sign citation is a finding.

*Volatile line references:* Comments documenting invariants or cross-checks must reference semantic targets (function names, rule IDs), never source line numbers (**MINOR**).

---

**R13 [`doc-guards`] - Each doc has a reader, a purpose and a guard.**
*Applies to:* `README.md` and `docs/*.md`. A proseDAG addition, not in the cspgen criteria.
Each user-facing doc has a reader, a purpose and a guard: a named meta test that fails when the doc drifts from the code, or "reviewed by hand". The [Docs register](#docs-register) lists them; a new doc gets its row in the same change, and a doc with no reader or purpose is merged, generated, reduced to a pointer or deleted (`docs-upkeep-cut`). A review checks a doc's prose claims - paths, names, commands, counts, behaviour - against the code, not only its examples. A false claim that misleads silently (a reader who acts on it gets a wrong result and no error) is **SIGNIFICANT**; one that fails loudly when acted on (a stale path, name or count: file not found, unknown command) is MINOR.

### Docs register

Every row is also scanned by `tests/meta/test_doc_examples.py` (fenced `markdown` blocks parse), `tests/meta/test_spec_slug_consistency.py` (`ID [slug]` citations) and `tests/meta/test_retired_terms.py`; the Guard column names what checks the doc beyond those.

| Doc | Reader | Purpose | Guard |
|---|---|---|---|
| `README.md` | first-time user | what it is, install, quickstart, CLI table, doc index | `tests/meta/test_docs_guards.py` (backticked paths and calls exist; shell CLI lines match the manifest; the CLI table lists every manifest command; the Docs index links every doc); `tests/test_samples.py::test_quoted_check_output_matches_real_output` (the Quickstart's quoted `check` output is real); `tests/meta/test_packaging.py::test_markdown_it_py_pinned_to_3` (install line pins markdown-it-py 3); prose reviewed by hand |
| `docs/getting_started.md` | new user | own vocabulary in 5 steps | `tests/meta/test_docs_guards.py` (backticked paths and calls exist; shell CLI lines match the manifest); `tests/meta/test_packaging.py::test_markdown_it_py_pinned_to_3` (install line pins markdown-it-py 3); prose reviewed by hand |
| `docs/syntax_reference.md` | author | forms F1-F6, IDs, config keys by pointer, isolation | `tests/meta/test_docs_guards.py` (every spec form, with its slug; backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/syntax_guide.md` | author designing an ontology | walkthrough and authoring rules; forms by pointer to the reference | `tests/meta/test_docs_guards.py` (backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/specification.md` | implementer | normative language | `tests/meta/test_diagnostic_code_parity.py` (codes); `tests/meta/test_docs_guards.py` (the S11 example config loads through `load_config`; the spec's ebnf rules are defined once and quoted as defined; backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/extension_guide.md` | parser / formatter author | `GraphIR` contract, custom parser | `tests/meta/test_docs_guards.py` (the `NodeAttr` / `GraphIR` listings name exactly the `prosedag/ir.py` fields; backticked paths and calls exist; shell CLI lines match the manifest); `tests/test_cli_contract.py::test_default_grammar_hash_only_in_root_source` (the paragraph on `#` in IDs); prose reviewed by hand |
| `docs/architecture.md` | contributor | layers, contracts, defensive design | `tests/meta/test_docs_guards.py` (the file tree vs `prosedag/`; the `Graph` listing vs `engine.Graph`; backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/agentic_use.md` | agent integrator | tool-calling, retrieval patterns | `tests/meta/test_docs_guards.py` (backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/agent_annotation_guide.md` | annotating agent | prompt for converting prose | `tests/meta/test_docs_guards.py` (codes it names are in the spec; backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/roadmap.md` | user and maintainer | vision, non-goals, planned features | reviewed by hand (its commands and API are planned, so the path and CLI guards skip it) |
| `docs/testing.md` | contributor | running and listing the tests, fixture schema and notes | `tests/meta/test_docs_guards.py` (backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |
| `docs/code_audit_criteria.md` | AI agent / reviewer | adversarial review protocol (R1-R13, P1-P8) and enforcement status | `tests/meta/test_docs_guards.py` (backticked paths and calls exist; shell CLI lines match the manifest); prose reviewed by hand |

---

## Project-specific invariants

These apply in addition to R1-R12, to the paths named in each rule's *Applies to* line. P-rule IDs are per-project: proseDAG `P1` is unrelated to cspgen `P1`. Always cite with the slug.

**P1 [`ir-boundary`] - GraphIR is the only parser/engine contract (extends R9).**
*Applies to:* `prosedag/engine.py`, `prosedag/ir.py`, `prosedag/formatters/`.
`GraphIR` (`nodes`, `edges`, `attrs`, `refs`) is the entire interface between any parser and the engine. The engine and formatters must not import `markdown_it`, any parser module, or `load_config`, and must not branch on parser semantics - e.g. on `NodeAttr.type` values, heading levels, or ID string shapes such as `"<file>:root"`. Such a branch is **SIGNIFICANT** (it silently breaks third-party parsers); a direct import is **CRITICAL** per R9. Changing `GraphIR` or `NodeAttr` fields without updating `from_json` forward-compatibility and the spec data model is **SIGNIFICANT**.

**P2 [`verdict-integrity`] - No silent pass from `check` (extends R10).**
*Applies to:* `prosedag/cli/`, `prosedag/ir.py` (`validate_workspace`, `merge`), `prosedag/engine.py`.
`check` exit 0 is the CI guarantee. Any path on which a document that violates a reported check still exits 0 is **CRITICAL**. Required properties:
1. After validation, every edge endpoint the engine sees is a declared canonical node ID or is reported as dangling. Because `add_edge` auto-creates endpoints, an unreported phantom node can hide a cycle or an orphan.
2. The exit code is the conjunction of every category printed; a category printed as FAIL with exit 0 is CRITICAL, and a category that causes exit 1 but is absent from `--json` output is SIGNIFICANT.
3. Text and `--json` modes compute the verdict from the same data.
4. A run that extracts zero nodes from a non-empty document must at least warn (SIGNIFICANT if silent: unannotated or wrong-syntax documents pass CI unnoticed).

**P3 [`id-canonicalisation`] - One resolver for node identity (extends R7).**
*Applies to:* `prosedag/parsers/`, `prosedag/ir.py`, `prosedag/cli/`.
Aliases (`@ALIAS`), file-qualified targets (`path.md#@id`) and canonical IDs (`@type:slug`) must be normalised to canonical IDs by one shared resolution step, before the engine is built and before any query compares IDs. Multiple independent resolvers (in the parser, in workspace validation, in CLI argument handling) that can disagree are **SIGNIFICANT**; a target that is resolved in one file's scope but not across files is **CRITICAL** when it changes graph topology (see P2.1).

**P4 [`compiler-linter-parity`] - Linter and parser share one grammar (extends R4).**
*Applies to:* `prosedag/linter.py`, `prosedag/parsers/`.
The linter reports near-misses of the grammar the parser accepts. It must obtain header and citation structure from the parser's extraction functions, not from an independent regex. A duplicated grammar that can drift is **MINOR**; a demonstrated divergence (the linter accepts as valid something the parser drops, or flags something the parser accepts) is **SIGNIFICANT**. Exception: a **style warning** that the spec explicitly labels as such may flag valid syntax (today only `W_UNSPACED_ARROW`, spec S6 [citation-grammar]; decided 2026-10-18). It must stay non-blocking without `--strict-lint`. The linter must scan the whole document - an early exit that suppresses later findings is SIGNIFICANT (R1). Every `W_*` / `E_*` code emitted must be listed in the spec's diagnostics table and in the `--schema` manifest (P7).

**P5 [`code-isolation`] - Code and frontmatter are invisible to the graph (extends R7).**
*Applies to:* `prosedag/parsers/`, `prosedag/linter.py`.
Fenced and indented code blocks, inline code spans used as literal text, and YAML frontmatter must never produce nodes, edges, refs or lint findings (spec FR6 [code-fence-isolation]). Any new token handler must be checked against fence, code-block and frontmatter fixtures. Frontmatter removal must preserve line numbering. Leakage of code-block content into the graph is **CRITICAL** (silent wrong topology); a lint finding inside a code block is MINOR.

**P6 [`amalgam-parity`] - Standalone script behaves like the package (extends R9).**
*Applies to:* `scripts/build_amalgam.py`, `standalone/prosedag_cli.py`.
`standalone/prosedag_cli.py` is generated; it is never edited by hand and never auto-fixed by linters. Every module imported by `prosedag/cli/` - including lazy imports inside functions - must be bundled in `SECTIONS`, because the builder strips `from prosedag... import` lines. A stripped import whose module is not bundled is **SIGNIFICANT** (`NameError` at runtime). Staleness verification (`--verify`) does not prove behaviour; every CLI command needs a smoke test that runs the generated script. A source-text transform in the builder whose anchor string is missing must fail the build, not print a warning (MINOR).

**P7 [`cli-contract`] - `--schema`, exit codes and JSON keys are a contract (extends R7).**
*Applies to:* `prosedag/cli/`.
Agents bootstrap from `prosedag --schema` (`docs/agentic_use.md`). The manifest must match argparse (command names, flags, defaults), the actual exit-code behaviour, and the actual `--json` keys. A manifest that misstates exit codes or lists a command that does not exist is **SIGNIFICANT**. Removing or renaming a `--json` key is a breaking change: **SIGNIFICANT** unless the manifest and docs change in the same commit. Adding keys is allowed.

**P8 [`output-determinism`] - Same input, byte-identical output (extends R5).**
*Applies to:* `prosedag/engine.py`, `prosedag/ir.py`, `prosedag/formatters/`, `prosedag/cli/`.
For a fixed input and config, every command's stdout must be identical across processes, independent of `PYTHONHASHSEED`. Iterating a `set` to build an ordered result (node insertion order, orphan lists, cycle start points, tie-breaks in longest path) without sorting is **SIGNIFICANT** - it produces flaky CI diffs and makes agent comparisons of two runs meaningless. Serializers must sort set-derived collections before output. Verify with `for s in 1 2 3 4 5 6; do PYTHONHASHSEED=$s prosedag <doc> <cmd> | md5sum; done | sort -u`.

---

## Applying the criteria

1. **Closed-world assumption:** Flag only verifiable flaws in the provided source. Do not speculate on defects in unseen imports (stdlib, `markdown-it-py`). Assume they follow their documented contracts unless the code proves otherwise.
2. **Classify by highest severity:** If an issue matches multiple rules, file it under the single most severe rule.
3. **Strict severity threshold:** If silent wrong output or cross-call contamination cannot occur under any plausible execution, it is not CRITICAL regardless of rule match.
4. **Concrete failure scenario required:** Every CRITICAL finding must include `<input or state> -> <incorrect behaviour>`. A finding without one is downgraded to SIGNIFICANT.
5. **Reproduce when cheap:** proseDAG runs in milliseconds. For CLI-observable findings, include the minimal document and command that reproduces the defect. A reproduced finding outranks an inferred one when ordering findings at the same severity.
6. **No unsolicited refactoring:** State the defect and stop. Do not generate fix code unless explicitly asked.
7. **Buffer-anchored verification:** Never report a finding based on assumed history or prior turns. Verify that cited syntax and line numbers exist verbatim in the current code before reporting.

---

## Enforcement status

| Rule | Mechanism | Status |
|---|---|---|
| R1 dead `else` after return/raise | `tests/meta/test_code_invariants.py` | Enforced |
| R7 no bare `TypeError` re-raise | `tests/meta/test_code_invariants.py` | Enforced |
| R4 discovery non-empty | `tests/meta/test_code_invariants.py`; `pyproject.toml` `empty_parameter_set_mark = "fail_at_collect"` (a parametrize over an empty case set fails at collection instead of skipping) | Enforced |
| R12 Unicode identifiers, bidi / invisible chars | Ruff PLC2401, RUF001-003; `tests/meta/test_unicode_hygiene.py` | Enforced |
| R2 complexity | Ruff C901 (`max-complexity = 18`) | Enforced with baseline backlog |
| R6 swallowed exceptions | Ruff S110 | Enforced (no S110 finding left; history in `local_docs/archived/pass1/ruff_issue_note.md`) |
| R1 type reassignment | mypy `[assignment]` | Enforced (mypy runs clean) |
| P6 amalgam staleness | `tests/test_amalgam_build.py::test_amalgam_not_stale` | Enforced (staleness only) |
| P6 amalgam behaviour | `tests/test_amalgam_build.py::test_amalgam_matches_package` (`check` and `lint` give the same output in both runners, under every config branch); `test_output_is_seed_independent` runs `chain`, `cycles`, `edges`, `refs` and `export` in both runners (not `ancestors` or `descendants`) | Enforced for `check` and `lint`; the other commands are smoke-run only (no traceback), not compared across runners |
| P7 manifest drift | `tests/meta/test_manifest_drift.py` (manifest vs `_build_parser()`) | Enforced |
| P8 determinism | `tests/test_cli_os_boundaries.py::test_output_is_seed_independent` (`chain`, `check`, `cycles`, `edges`, `refs`, `export` and `lint` under several `PYTHONHASHSEED` values, both runners; `ancestors` and `descendants` not covered) | Enforced for the commands it runs |
| R12 rule / spec slug citations | `tests/meta/test_spec_slug_consistency.py` (T3) | Enforced |
| R12 retired identifiers and terms | `tests/meta/test_retired_terms.py` (T1) | Enforced |
| P2 exit code matches listed findings | `tests/meta/test_spec_conformance.py`: `run_example`'s exit-code check (every conformance example, both runners) and `test_check_exit_code_canary`; `tests/test_cli_contract.py::test_check_strict_metadata_exits_1_for_either_kind_alone` | Enforced (the conformance format passes no `--strict-*` flag) |
| P2 / P4 doc examples parse | `tests/meta/test_doc_examples.py` (T2) | Enforced |
| P4 / P7 diagnostic code parity | `tests/meta/test_diagnostic_code_parity.py` (T4) | Enforced |
| R7 config schema and coherence | `tests/meta/test_config_schema.py` (T5) | Enforced |
| R13 docs register | `tests/meta/test_docs_guards.py` (codes in the annotation guide, forms in the syntax reference, backticked paths and calls, shell CLI lines, the README CLI table and Docs index, the architecture tree and `Graph` listing, the extension guide's IR listing, the S11 example config, the spec's ebnf rules defined once and quoted as defined); the other tests each register row names; the register rows marked "reviewed by hand" | Enforced for the guarded claims; other prose claims by review |

---

## Relationship to the cspgen criteria

**Kept as-is:** severity scale, R1-R12 IDs, slugs and rule statements, the "Applying the criteria" protocol (items 1-4, 6-7), and the output format. Findings citing `R6 [error-handling]` mean the same thing in both repositories.

**Changed:**
- R6: swallowed-exception severity is gated on failure mode (CRITICAL only when a verdict or graph can change) instead of unconditional CRITICAL.
- R12: carve-out for `→` as ProseDAG syntax; spec citations by slug; abbreviation allowlist replaces cspgen's theory-name list.
- Notes under R1-R11 rewritten with proseDAG shapes (token cursors, graph evidence, CLI flag parity, config ingress).
- Applying the criteria: added item 5 (reproduce when cheap).

**Dropped (no counterpart in proseDAG):** Pydantic validator rules, bool/int numeric-guard traps, RNG and seeded-generator rules, environment-snapshot and instance-cache rules, certificate and solver-consensus material, and cspgen P1-P8 (theory substitution, Z3 tri-state and AST truthiness, spec layering, candidate contract, solver consensus, certificate coercion, prose certification loop).

**Added:** proseDAG R13 and P1-P8.

When cspgen revises R1-R12, re-sync the rule statements here; the notes are project-owned.

---

## Output format

```
CRITICAL
  [file:line]  Rule Rx [slug] - defect description. Failure scenario: <concrete input -> wrong outcome>.

SIGNIFICANT
  [file:line]  Rule Rx [slug] - defect description.

MINOR
  [file:line]  Rule Rx [slug] - description.

SUMMARY
  Total: N critical, M significant, P minor
  Highest-risk module: <name>  Reason: <one sentence>
```
