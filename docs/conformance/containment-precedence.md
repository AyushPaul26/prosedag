# S13 [`containment-precedence`] - Precedence Rules for Containment Defaults

Conformance examples for S13 [`containment-precedence`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `containment-precedence-1`; this file holds the others, from `containment-precedence-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

Priority, not config order, decides: the rules are listed from lowest to highest priority. Goal -> Decision matches the specific rule (1) and beats the child wildcard and global rules. Goal -> Risk matches child wildcard `Goal`->`*` (2) over parent wildcard `*`->Risk (3) and global (4) (S13 [containment-precedence], priorities 1 to 4).

```markdown
## **Goal (G):** g.

**Decision (D):** d.

**Risk (R):** r.
```

```json config
{
  "containment_defaults": [
    {"parent": "*", "child": "*", "relation": "g_rel"},
    {"parent": "*", "child": "Risk", "relation": "pw_rel"},
    {"parent": "Goal", "child": "*", "relation": "cw_rel"},
    {"parent": "Goal", "child": "Decision", "relation": "spec_rel"}
  ]
}
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@goal:g", "line": 5}
  },
  "edges": [
    ["@goal:g", "@decision:d", "spec_rel"],
    ["@goal:g", "@risk:r", "cw_rel"]
  ]
}
```

Parent wildcard (priority 3) beats global fallback (priority 4), whatever the order: Claim -> Decision uses `*`->Decision; Claim -> Risk has only the global rule (S13 [containment-precedence], items 3 and 4).

```markdown
## **Claim (C):** c.

**Decision (D):** d.

**Risk (R):** r.
```

```json config
{
  "containment_defaults": [
    {"parent": "*", "child": "*", "relation": "contains"},
    {"parent": "*", "child": "Decision", "relation": "decided_in"}
  ]
}
```

```json expected
{
  "nodes": {
    "@claim:c": {"type": "Claim", "topic": "C", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@claim:c", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@claim:c", "line": 5}
  },
  "edges": [
    ["@claim:c", "@decision:d", "decided_in"],
    ["@claim:c", "@risk:r", "contains"]
  ]
}
```

A nesting that no rule matches gets `contains` (S13 [containment-precedence], last sentence). The config has only Goal -> Decision, and the nesting is Claim -> Risk.

```markdown
## **Claim (C):** c.

**Risk (R):** r.
```

```json config
{
  "containment_defaults": [
    {"parent": "Goal", "child": "Decision", "relation": "realized_by"}
  ]
}
```

```json expected
{
  "nodes": {
    "@claim:c": {"type": "Claim", "topic": "C", "line": 1},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@claim:c", "line": 3}
  },
  "edges": [
    ["@claim:c", "@risk:r", "contains"]
  ]
}
```

In the packaged config the parent-wildcard rule `*`->Sub-question gives `probed_by` for any parent type, ahead of the global `contains` (S13 [containment-precedence], priority 3 over 4). A specific rule (Decision -> Risk, `threatened_by`) still beats the parent wildcards.

```markdown
## **Decision (D):** d.

**Sub-question [Formal] (Q):** q?

**Risk (R):** r.
```

```json expected
{
  "nodes": {
    "@decision:d": {"type": "Decision", "topic": "D", "line": 1},
    "@sub-question:q": {"type": "Sub-question", "topic": "Q", "qualifier": "Formal", "parent": "@decision:d", "line": 3},
    "@risk:r": {"type": "Risk", "topic": "R", "parent": "@decision:d", "line": 5}
  },
  "edges": [
    ["@decision:d", "@sub-question:q", "probed_by"],
    ["@decision:d", "@risk:r", "threatened_by"]
  ]
}
```

Two declaration paragraphs in one item take the item as their parent, each with the packaged relation of the item's type, and neither takes the other as parent (S13 [containment-precedence]; S8 [scope-stack], list-item rule 3).

````markdown
# Doc

- **Goal (P):** p.

  **Claim (A):** a.

  **Claim (B):** b.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 3},
    "@claim:a": {"type": "Claim", "topic": "A", "parent": "@goal:p", "line": 5},
    "@claim:b": {"type": "Claim", "topic": "B", "parent": "@goal:p", "line": 7}
  },
  "edges": [
    ["@goal:p", "@claim:a", "supported_by"],
    ["@goal:p", "@claim:b", "supported_by"]
  ]
}
```

After a heading, the paragraph children take the heading as parent, and each gets the relation of its own type: Goal to Decision is `realized_by`, Goal to Claim is `supported_by` (S13 [containment-precedence], priority 1).

````markdown
## **Goal (P):** p.

**Decision (D):** d.

**Claim (C):** c.
````

```json expected
{
  "nodes": {
    "@goal:p": {"type": "Goal", "topic": "P", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:p", "line": 3},
    "@claim:c": {"type": "Claim", "topic": "C", "parent": "@goal:p", "line": 5}
  },
  "edges": [
    ["@goal:p", "@claim:c", "supported_by"],
    ["@goal:p", "@decision:d", "realized_by"]
  ]
}
```
