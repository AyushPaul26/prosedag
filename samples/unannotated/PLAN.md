# samples/unannotated — Plain Prose (No ProseDAG Syntax)

**Status:** Pending. Files created after `samples/annotated/` is populated.

Each file here is the unannotated counterpart of a file in `samples/annotated/`:
same document, same prose, but with all ProseDAG syntax removed — no `**Type (Topic):**`
headers, no `[-> @target (rel)]` citations, no Form 2.6 blockquotes.

**Purpose:** Paired learning corpus. An AI given `unannotated/<doc>.md` alongside the
ProseDAG spec and config should be able to reconstruct `annotated/<doc>.md`.

**Generation:** First pass via `scripts/strip_prosedag.py` (regex), then manual prose
cleanup to remove residual structure leakage (e.g. `**Topic:**` remnants rephrased as
natural sentences).

---

## Pending Restructure

Current layout (before refactor):
```
samples/*.md          ← annotated files at root
```

Target layout (after refactor):
```
samples/
├── annotated/*.md    ← move existing files here
└── unannotated/*.md  ← stripped counterparts (this folder)
```

The move happens when samples are finalised. Do not populate `unannotated/` until
`annotated/` is stable — stripping a draft wastes cleanup effort.
