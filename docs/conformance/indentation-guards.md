# S20 [`indentation-guards`] - Indentation Guards (lint)

Conformance examples for S20 [`indentation-guards`] in the [ProseDAG specification](../specification.md). The spec shows one case of each warning, `indentation-guards-1` to `indentation-guards-3`; this file holds the others, from `indentation-guards-4`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

The examples cover the perturbations of the containment evaluation that each warning is for: a list item indented four columns right after a paragraph line (`W_CONTINUATION_HEADER`), a tab after a list marker, a wider ordered marker and a sibling indented two columns (`W_MISALIGNED_INDENT`), and an item indented four columns after a blank line (`W_INDENTED_CODE_HEADER`). The last three sections, from `indentation-guards-28`, cover headings on continuation lines, the column frame in blockquotes, nested and empty items, and headings, typed citations, F6 and F7 lines in indented code. The negatives show what draws none of them. Where an input holds a tab, the line above the example says so.

## `W_CONTINUATION_HEADER`

Tests a declaration soft-wrapped onto the line after another: with no blank line between them the two lines are one paragraph, so the second label is part of the first node's body and declares no node (S20 [indentation-guards] item 1).

```markdown
**Claim (A):** a.
**Claim (B):** b.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests a nested item indented four columns past its item's content, right after the item's first line: four columns cannot start a code block inside a paragraph, so the line continues the decision's paragraph. The decision keeps its parent; the risk is not declared (S20 [indentation-guards] item 1; S8 [scope-stack]).

```markdown
**Goal (G):** g.

- **Decision (D):** d.
      - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3}
  },
  "edges": [["@goal:g", "@decision:d", "realized_by"]],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests an ordered list that does not start at 1: it cannot interrupt a paragraph, so `2.` and its label continue the paragraph above (S20 [indentation-guards] item 1, the list marker dropped before the header is read).

```markdown
**Decision (D):** d.
2. **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests a lazy continuation line of a blockquote paragraph: with no `>`, the second line still continues the paragraph in the blockquote, so it declares no node. The paragraph's first line declares its node as usual (S20 [indentation-guards] item 1; S8 [scope-stack], a header in a blockquote paragraph).

```markdown
> **Claim (E):** e.
**Claim (F):** f.
```

```json expected
{
  "nodes": {
    "@claim:e": {"type": "Claim", "topic": "E", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests a lazy continuation line of a list item's paragraph: a declaration written under an item with no indentation and no marker continues the item's paragraph (S20 [indentation-guards] item 1).

```markdown
- **Decision (D):** d.
**Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Tests the heading opener: an indented `## **Claim (C):** c.` right after a paragraph line continues the paragraph, and it is declaration-shaped once the `##` is dropped (S20 [indentation-guards], *Shapes* step 1, item 1).

```markdown
**Goal (G):** g.
    ## **Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Negative: continuation lines that are not declaration-shaped draw no warning: prose, a label whose type the config does not list, and a label with no colon (S20 [indentation-guards], *Shapes* step 2). The last two are not the first child of a block either, so no header check reads them (S5 [compiler-linter-split]).

```markdown
**Decision (D):** d,
    continued on an indented line,
**Note (N):** a type the config does not list,
**Claim (C)** with no colon.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: a label inside a code span is not declaration-shaped, on a continuation line or in an indented code block, since a code span is the first inline child (S20 [indentation-guards], *Shapes* step 2; FR6 [code-fence-isolation] rule 2).

```markdown
**Claim (A):** the header is written
`**Claim (B):** b.` in prose.

    `**Claim (C):** c.` in a code block.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: a section lead with an unindented list, directly after its paragraph line or after a blank line. A bullet list interrupts a paragraph, so its item is a block of its own, not a continuation line, and the lead contains it (S20 [indentation-guards] items 1 and 2; S8 [scope-stack]).

```markdown
**Decision (D):** d.
- **Risk (R):** r.

**Claim (C):** c.

- **Evidence (E):** e.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 2},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 4},
    "@evidence:e": {"type": "Evidence", "topic": "E", "parent": "@claim:c", "line": 6}
  },
  "edges": [
    ["@decision:d", "@risk:r", "threatened_by"],
    ["@claim:c", "@evidence:e", "supported_by"]
  ]
}
```

## `W_MISALIGNED_INDENT`

Tests a tab after the list marker. The input's line 3 is `-`, a tab, then the label. The tab runs to column 4, so the item's content indentation is 4, and a bullet indented 2 columns is not in the item: it is the item's sibling, a child of the section lead (S20 [indentation-guards], *Columns and indentation*, item 2; S8 [scope-stack]).

```markdown
**Goal (G):** g.

-	**Decision (D):** d.
  - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@goal:g", "line": 4}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@goal:g", "@risk:r", "contains"]
  ],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests an ordered item indented 2 columns under `1.`, whose content indentation is 3: it is the next item of the same list, a sibling, whatever its indentation suggests. The graph is a sibling's; the warning is about the indentation (S20 [indentation-guards] item 2).

```markdown
**Goal (G):** g.

1. **Decision (D):** d.
  2. **Decision (E):** e.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@decision:e": {"type": "Decision", "topic": "E", "parent": "@goal:g", "line": 4}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@goal:g", "@decision:e", "realized_by"]
  ],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests a block that is not a list item, with no blank line before it: an F6 line indented 1 column right under an item's first line starts a blockquote. A blockquote is no list item, so it ends the item's list and follows it at the top level, where the section lead is the active node: the edge's source is the lead, not the decision (S20 [indentation-guards] item 2; S7 [edge-block-grammar]; S8 [scope-stack]).

```markdown
**Goal (G):** g.

- **Decision (D):** d.
 > [edge: implements] -> @claim:a

**Claim (A):** a.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "line": 6}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@goal:g", "@claim:a", "implements"]
  ],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests a paragraph after a blank line, indented 1 column under an item whose content indentation is 2: it follows the list as a top-level declaration. Outside a list a lead lasts until a later declaration closes it, so this declaration closes the section lead, and it has no parent and no edge (S20 [indentation-guards] item 2; S8 [scope-stack], *SECTION_LEAD Lifecycle*).

```markdown
**Goal (G):** g.

- **Decision (D):** d.

 **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 5}
  },
  "edges": [["@goal:g", "@decision:d", "realized_by"]],
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests nested items: the line indented 3 columns is in the outer item (content indentation 2) but not in the inner one (marker 2, content 4), so it is the inner item's sibling, a child of the decision. Both items hold the line before; only the inner one does not hold this line, so it draws one warning (S20 [indentation-guards] item 2).

```markdown
- **Decision (D):** d.
  - **Risk (R):** r.
   - **Risk (S):** s.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 2},
    "@risk:s": {"type": "Risk", "topic": "S", "parent": "@decision:d", "line": 3}
  },
  "edges": [
    ["@decision:d", "@risk:r", "threatened_by"],
    ["@decision:d", "@risk:s", "threatened_by"]
  ],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests a wider marker: under `10.` the content indentation is 4, so a bullet indented 3 columns is not in the item and starts a list of its own (S20 [indentation-guards], *Columns and indentation*, item 2).

```markdown
10. **Decision (D):** d.
   - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 2}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests both warnings on one line: four spaces after `-` give the content indentation 5, so a line indented 4 columns after a blank line is not in the item; at the top level it is an indented code block, and its line is declaration-shaped. It is the code block's first line, the line that starts the block, so it draws both warnings (S20 [indentation-guards] items 2 and 3, *Nothing else*).

```markdown
-    **Decision (D):** d.

    **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT", "W_INDENTED_CODE_HEADER"]
}
```

Negative: children at their item's content indentation (2 under `-`, 3 under `1.`) and a new list at indentation 0 draw no warning (S20 [indentation-guards] item 2: neither strictly between).

```markdown
**Goal (G):** g.

- **Decision (D):** d.
  - **Risk (R):** r.
1. **Decision (E):** e.
   - **Risk (S):** s.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 4},
    "@decision:e": {"type": "Decision", "topic": "E", "parent": "@goal:g", "line": 5},
    "@risk:s": {"type": "Risk", "topic": "S", "parent": "@decision:e", "line": 6}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@decision:d", "@risk:r", "threatened_by"],
    ["@goal:g", "@decision:e", "realized_by"],
    ["@decision:e", "@risk:s", "threatened_by"]
  ]
}
```

Negative: children at the content indentation 4, under a tab after `-` and under `10.`. The input's line 1 is `-`, a tab, then the label (S20 [indentation-guards], *Columns and indentation*, item 2).

```markdown
-	**Decision (D):** d.
    - **Risk (R):** r.

10. **Decision (E):** e.
    - **Risk (S):** s.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 2},
    "@decision:e": {"type": "Decision", "topic": "E", "line": 4},
    "@risk:s": {"type": "Risk", "topic": "S", "parent": "@decision:e", "line": 5}
  },
  "edges": [
    ["@decision:d", "@risk:r", "threatened_by"],
    ["@decision:e", "@risk:s", "threatened_by"]
  ]
}
```

## `W_INDENTED_CODE_HEADER`

Tests every line of an indented code block: a heading line and a list item line are declaration-shaped once their `##` and `-` are dropped, one warning each (the heading line is heading-shaped too, and still draws one), and a line of code draws none. `# Doc` is a heading, not code, so it draws nothing (S20 [indentation-guards] item 3, *Shapes* steps 1 to 3).

```markdown
# Doc

    ## **Goal (G):** g.
    - **Decision (D):** d.
    make test
```

```json expected
{
  "nodes": {},
  "lint": ["W_INDENTED_CODE_HEADER", "W_INDENTED_CODE_HEADER"]
}
```

Tests an indented code block inside a list item: a nested item indented four columns past the item's content after a blank line is code (S20 [indentation-guards] item 3; FR6 [code-fence-isolation] rule 1). The block is in the item, so it draws no `W_MISALIGNED_INDENT`.

```markdown
- **Decision (D):** d.

      - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Tests an indented code block inside a blockquote: five spaces after `>` open one, as for an F6 line (S7 [edge-block-grammar]). The declaration and its citation are invisible; the label draws the warning (S20 [indentation-guards] item 3; FR6 [code-fence-isolation] rule 1).

```markdown
**Claim (A):** a.

>     **Claim (B):** b [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Tests that the type must be in the config in use: under a config whose only type is `Hypothesis`, its label in code is declaration-shaped and `**Claim (C):**` is not (S20 [indentation-guards], *Shapes* step 2; S11 [config-contract]).

```markdown
**Hypothesis (H):** h.

    **Hypothesis (I):** i.
    **Claim (C):** c.
```

```json config
{"types": ["Hypothesis"]}
```

```json expected
{
  "nodes": {
    "@hypothesis:h": {"type": "Hypothesis", "topic": "H", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Tests an F6 line and a line with a typed citation in an indented code block: each draws the warning, one per line, and neither gives an edge. The prose line draws nothing, and the untyped citation beside the typed one draws no hint, as no hint reads code (S20 [indentation-guards], *Shapes* steps 4 and 5, item 3; FR6 [code-fence-isolation] rule 1; S6 [citation-grammar], *Hint*).

```markdown
**Claim (A):** a.

    make test
    > [edge: supports] -> @claim:a
    see [-> @claim:a (supports)] and [-> @claim:a]
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER", "W_INDENTED_CODE_HEADER"]
}
```

Negative: fenced code is exempt, also a line indented four columns inside the fence (S20 [indentation-guards] item 3; FR6 [code-fence-isolation] rule 1). The input holds a fence of its own, so it is wrapped in four backticks.

````markdown
**Claim (A):** a.

```
    **Claim (B):** b.
- **Risk (R):** r.
```
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

## `W_CONTINUATION_HEADER`: headings, first lines and inline constructs

Tests an untyped heading on a continuation line: indented four columns right after a paragraph line, `## Background` continues the paragraph and is no heading, so it closes no scope. The decision's lead stays open and the list after it attaches to it (S20 [indentation-guards], *Shapes* step 3, item 1; S8 [scope-stack]).

```markdown
**Decision (D):** d.
    ## Background

- **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 4}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

Negative: `#hashtag` (no space after the `#`) and seven `#` are no heading opener, so those continuation lines are not heading-shaped. `## Background` on line 4 is at column 0, so it interrupts the paragraph and is a heading: it closes the decision's lead, and the risk after it has no parent (S20 [indentation-guards], *Shapes* step 3; S8 [scope-stack]).

```markdown
**Decision (D):** d,
    #hashtag is no heading opener,
    ####### and seven marks are none.
## Background

- **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 6}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Negative: lazy continuation lines of prose, in a list item and in a blockquote, are not declaration-shaped and draw no warning. Each paragraph's first line declares its node as usual (S20 [indentation-guards] item 1; S8 [scope-stack], a header in a blockquote paragraph).

```markdown
- **Decision (D):** d,
continued lazily.

> **Claim (A):** a,
continued lazily.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@claim:a": {"type": "Claim", "topic": "A", "line": 4}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Negative: a line that starts inside a code span or inside a link's text, opened on the line before, is not declaration-shaped: its label is part of that span (S20 [indentation-guards] item 1, an inline construct opened on an earlier line).

```markdown
**Claim (A):** a `code
**Claim (B):** b` c.

**Claim (C):** see [the
**Claim (D):** d.](https://example.com)
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 4}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Negative: a link reference definition is no part of the paragraph after it, so the line right after it is the first line of CommonMark's `Paragraph` node and declares its node (S20 [indentation-guards] item 1, a paragraph's first line).

```markdown
[spec]: https://example.com
**Claim (B):** b, see [spec].
```

```json expected
{
  "nodes": {
    "@claim:b": {"type": "Claim", "topic": "B", "line": 2}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Tests a soft-wrapped declaration in a blockquote, with its `>`: the two lines are one blockquote paragraph, so the second label declares no node. The message advises a line `>` before it to keep it in the blockquote as a paragraph of its own (S20 [indentation-guards] item 1; EC7 [alert-in-blockquote]).

```markdown
> **Claim (A):** a.
> **Claim (B):** b.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_CONTINUATION_HEADER"]
}
```

## `W_MISALIGNED_INDENT`: blockquotes, nested items and empty items

Negative: a tab after a list marker in a blockquote. The input's line 1 is `>`, a space, `-`, a tab, then the label. The `-` stands at column 2, the blockquote's content column, and the tab runs from column 3 to column 4, so the item has M 0 and C 2 in the blockquote; line 2 is indented 2 in the blockquote, at C, so its item is nested (S20 [indentation-guards], *Columns and indentation*, item 2).

```markdown
> -	**Decision (D):** d.
>   - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 2}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]]
}
```

Tests a tab after `>`. The input's line 1 is `>`, a tab, then `- ` and the label. The tab runs from column 1 to column 4; the `>` takes column 1, so the content column is 2 and the `-` at column 4 has M 2 and C 4. Line 2 is indented 3 in the blockquote, between them: its item is the decision's sibling, not its child (S20 [indentation-guards], *Columns and indentation*, item 2).

```markdown
>	- **Decision (D):** d.
>    - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 2}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Negative: an item in a blockquote and a line outside the blockquote. The blockquote does not hold line 3, so the item's columns say nothing about it: indented 1 column, it draws no warning (S20 [indentation-guards] item 2, every blockquote that holds the item also holds L).

```markdown
> - **Decision (D):** d.

 **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"]
}
```

Tests an item in a blockquote in an item. Line 2 holds only `>`, so it is blank, and line 3 is indented 1 column in the blockquote (its content column is 4): between the inner item's marker (0) and content (2), counted in the blockquote. The outer item holds line 3, so it is not counted, and line 3 draws one warning. The risk's paragraph is in the outer item, which declares nothing, so it has no parent (S20 [indentation-guards], *Columns and indentation*, item 2; S8 [scope-stack] list-item rule 3).

```markdown
- > - **Decision (D):** d.
  >
  >  **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests two markers on one line: M is the marker's column, so in `- - ` the inner item has M 2 and C 4. Line 3 is indented 3 columns: in the outer item, but not in the inner one. The outer item declares nothing, so the risk has no parent (S20 [indentation-guards], *Columns and indentation*, item 2; S8 [scope-stack] list-item rules 1 and 3).

```markdown
- - **Decision (D):** d.

   **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Tests an enclosing item: the risk's item and the decision's item both hold line 2. Line 4, indented 1 column, is before the risk's marker (2), so that item does not count, but it is between the decision's marker (0) and content (2): any list item counts, an enclosing one included. The claim follows the list and has no parent (S20 [indentation-guards] item 2).

```markdown
- **Decision (D):** d.
  - **Risk (R):** r.

 **Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 2},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 4}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]],
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Negative: a nested item after a blank line, indented 4 columns under `- `: past the content indentation 2, it is in the item, and only 2 columns past the item's content, so it is no code block. It is a nested item (S20 [indentation-guards] items 2 and 3).

```markdown
- **Decision (D):** d.

    - **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 3}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]]
}
```

Negative: an F7 line in a blockquote at the item's content indentation is in the item, and sets the item's node's metadata (S20 [indentation-guards] item 2; S18 [metadata-grammar] item 4).

```markdown
- **Decision (D):** d.

  > [meta: status] open
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "metadata": {"status": "open"}, "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Tests the same F7 line indented 1 column: it is not in the item, so its blockquote follows the list at the top level, where no node is active. The line sets nothing, which S18 reports too (S20 [indentation-guards] item 2; S18 [metadata-grammar] item 4, *Advisory*).

```markdown
- **Decision (D):** d.

 > [meta: status] open
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT", "W_MALFORMED_METADATA"]
}
```

Tests an empty item: line 3 holds only its marker and line 4 is blank, so the item ends there, and line 5 is not in it, though it is indented to C (2). The claim follows the list at the top level: it closes the goal's lead and has no parent (S20 [indentation-guards], *Columns and indentation*, the empty item, item 2; S8 [scope-stack]).

```markdown
**Goal (G):** g.

-

  **Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "line": 5}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_MISALIGNED_INDENT"]
}
```

Negative: with no blank line after the marker, the item is not empty, and the line at C is its paragraph: the claim is the item's declaration, under the goal's lead (S20 [indentation-guards], *Columns and indentation*; S8 [scope-stack]).

```markdown
**Goal (G):** g.

-
  **Claim (C):** c.
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:g", "line": 4}
  },
  "edges": [["@goal:g", "@claim:c", "supported_by"]]
}
```

## `W_INDENTED_CODE_HEADER`: headings, typed citations, F6 and F7 lines

Tests an untyped heading in an indented code block: it is no heading, so it closes no scope, and the list after it attaches to the decision's lead (S20 [indentation-guards], *Shapes* step 3, item 3; S8 [scope-stack]).

```markdown
**Decision (D):** d.

    ## Background

- **Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 5}
  },
  "edges": [["@decision:d", "@risk:r", "threatened_by"]],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Tests a typed citation in an indented code block: it gives no edge (S20 [indentation-guards], *Shapes* step 4, item 3; FR6 [code-fence-isolation] rule 1).

```markdown
**Claim (A):** a.

**Claim (B):** b.

    See [-> @claim:a (supports)].
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Tests F6 lines in an indented code block, with and without the `>`: each is edge-shaped and draws one warning, and neither gives an edge (S20 [indentation-guards], *Shapes* step 5, item 3; FR6 [code-fence-isolation] rule 1).

```markdown
**Claim (A):** a.

**Claim (B):** b.

    > [edge: supports] -> @claim:a
    [edge: supports] -> @claim:a
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "check": ["E_ORPHAN_NODE", "E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER", "W_INDENTED_CODE_HEADER"]
}
```

Tests an F7 line in an indented code block: it sets no metadata (S20 [indentation-guards], *Shapes* step 5, item 3; FR6 [code-fence-isolation] rule 1).

```markdown
**Decision (D):** d.

    > [meta: status] open
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"],
  "lint": ["W_INDENTED_CODE_HEADER"]
}
```

Negative: lines of indented code with none of the five shapes draw nothing: an untyped citation and a reference citation, a malformed reference citation and an unclosed citation, an `[edge:` line after a list marker, a relation that is no `RelationName`, an `[meta:` line with no value, `#!` and `#hashtag`, and a label whose type the config does not list (S20 [indentation-guards], *Shapes*, item 3; FR6 [code-fence-isolation] rule 1).

```markdown
**Claim (A):** a.

    See [-> @claim:a] and [ref: @claim:a].
    [ref: @claim:a (supports)] and [-> @claim:a
    - [edge: supports] -> @claim:a
    [edge: Supports] -> @claim:a
    > [meta: status]
    #!/bin/sh and #hashtag
    **Note (N):** n.
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```

Negative: fenced code is exempt for every shape: a heading, a typed citation, an F6 line and an F7 line in a fence draw nothing (S20 [indentation-guards] item 3; FR6 [code-fence-isolation] rule 1). The input holds a fence of its own, so it is wrapped in four backticks.

````markdown
**Claim (A):** a.

```
## Background
See [-> @claim:a (supports)].
> [edge: supports] -> @claim:a
> [meta: status] open
```
````

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1}
  },
  "check": ["E_ORPHAN_NODE"]
}
```
