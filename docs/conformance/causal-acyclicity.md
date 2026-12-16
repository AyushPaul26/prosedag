# S17 [`causal-acyclicity`] - Causal Acyclicity

Conformance examples for S17 [`causal-acyclicity`] in the [ProseDAG specification](../specification.md). The spec shows the plain case, `causal-acyclicity-1`; this file holds the others, from `causal-acyclicity-2`. Each example is an input, an optional config and the output a conforming implementation produces; [README.md](README.md) explains the format.

A node that cites itself with a relation the config classes `flow` is a flow self-loop, which is not a finding (S17 [causal-acyclicity], item 3).

```markdown
**Decision (Retry):** r [-> @decision:retry (next_state)].
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@decision:retry": {"type": "Decision", "topic": "Retry", "line": 1}
  },
  "edges": [
    ["@decision:retry", "@decision:retry", "next_state"]
  ],
  "refs": {
    "@decision:retry": [[1, "@decision:retry"]]
  }
}
```

With no config, no relation is `flow`: the packaged config has no `relation_classes`, so the same two-way loop as the spec's example is one `E_CYCLE` (S17 [causal-acyclicity], item 2; S11 [config-contract]). The packaged `relations` list applies too, and does not hold `next_state`, so each citation is `W_UNKNOWN_RELATION`.

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r [-> @decision:draft (next_state)].
```

```json expected
{
  "nodes": {
    "@decision:draft": {"type": "Decision", "topic": "Draft", "line": 1},
    "@decision:review": {"type": "Decision", "topic": "Review", "line": 3}
  },
  "edges": [
    ["@decision:draft", "@decision:review", "next_state"],
    ["@decision:review", "@decision:draft", "next_state"]
  ],
  "refs": {
    "@decision:review": [[1, "@decision:draft"]],
    "@decision:draft": [[3, "@decision:review"]]
  },
  "check": ["E_CYCLE"],
  "lint": ["W_UNKNOWN_RELATION", "W_UNKNOWN_RELATION"]
}
```

A cycle of one causal edge and one flow edge is allowed: its causal edge forms no cycle on its own (S17 [causal-acyclicity], item 3).

```markdown
**Claim (A):** a [-> @claim:b (supports)].

**Claim (B):** b [-> @claim:a (next_state)].
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:a", "next_state"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:a": [[3, "@claim:b"]]
  }
}
```

A causal cycle beside a flow cycle: only the causal one is `E_CYCLE` (S17 [causal-acyclicity], items 2 and 3).

```markdown
**Claim (A):** a [-> @claim:b (supports)].

**Claim (B):** b [-> @claim:a (supports)].

**Decision (C):** c [-> @decision:d (next_state)].

**Decision (D):** d [-> @decision:c (next_state)].
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3},
    "@decision:c": {"type": "Decision", "topic": "C", "line": 5},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 7}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:a", "supports"],
    ["@decision:c", "@decision:d", "next_state"],
    ["@decision:d", "@decision:c", "next_state"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:a": [[3, "@claim:b"]],
    "@decision:d": [[5, "@decision:c"]],
    "@decision:c": [[7, "@decision:d"]]
  },
  "check": ["E_CYCLE"]
}
```

In a workspace, a causal cycle that crosses two files is one `E_CYCLE`, and a flow cycle in one of the files is not a finding (S17 [causal-acyclicity], items 2 and 3).

```markdown file=a.md
**Claim (A):** a [-> @claim:b (supports)].
```

```markdown file=b.md
**Claim (B):** b [-> @claim:a (supports)].

**Decision (C):** c [-> @decision:d (next_state)].

**Decision (D):** d [-> @decision:c (next_state)].
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 1},
    "@decision:c": {"type": "Decision", "topic": "C", "line": 3},
    "@decision:d": {"type": "Decision", "topic": "D", "line": 5}
  },
  "edges": [
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:a", "supports"],
    ["@decision:c", "@decision:d", "next_state"],
    ["@decision:d", "@decision:c", "next_state"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"]],
    "@claim:a": [[1, "@claim:b"]],
    "@decision:d": [[3, "@decision:c"]],
    "@decision:c": [[5, "@decision:d"]]
  },
  "check": ["E_CYCLE"]
}
```

Two edges between the same pair that differ only in their relation are two edges, each with its own class: the `supports` edge from A to B is causal although a `next_state` edge joins the same pair, so the loop with B's `supports` edge is `E_CYCLE` (S17 [causal-acyclicity], item 1).

```markdown
**Claim (A):** a [-> @claim:b (next_state)] [-> @claim:b (supports)].

**Claim (B):** b [-> @claim:a (supports)].
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@claim:a": {"type": "Claim", "topic": "A", "line": 1},
    "@claim:b": {"type": "Claim", "topic": "B", "line": 3}
  },
  "edges": [
    ["@claim:a", "@claim:b", "next_state"],
    ["@claim:a", "@claim:b", "supports"],
    ["@claim:b", "@claim:a", "supports"]
  ],
  "refs": {
    "@claim:b": [[1, "@claim:a"], [1, "@claim:a"]],
    "@claim:a": [[3, "@claim:b"]]
  },
  "check": ["E_CYCLE"]
}
```

A misspelt name in `relation_classes` classes nothing, so `next_state` stays `causal` and its loop is `E_CYCLE` (S11 [config-contract]: names are not checked against `relations`; S17 [causal-acyclicity], item 2).

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r [-> @decision:draft (next_state)].
```

```json config
{"relation_classes": {"nxt_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@decision:draft": {"type": "Decision", "topic": "Draft", "line": 1},
    "@decision:review": {"type": "Decision", "topic": "Review", "line": 3}
  },
  "edges": [
    ["@decision:draft", "@decision:review", "next_state"],
    ["@decision:review", "@decision:draft", "next_state"]
  ],
  "refs": {
    "@decision:review": [[1, "@decision:draft"]],
    "@decision:draft": [[3, "@decision:review"]]
  },
  "check": ["E_CYCLE"]
}
```

A containment relation classed `flow` leaves the causal subgraph: the cycle Goal -> Decision -> Claim -> Goal holds the containment edge `realized_by`, so with that relation `flow` its causal edges form no cycle (S11 [config-contract]: a containment relation is classed like any other; S17 [causal-acyclicity], item 3).

```markdown
**Goal (G):** g.

- **Decision (D):** d [-> @claim:x (supports)].

**Claim (X):** x [-> @goal:g (supports)].
```

```json config
{"relation_classes": {"realized_by": "flow"}}
```

```json expected
{
  "nodes": {
    "@goal:g": {"type": "Goal", "topic": "G", "line": 1},
    "@decision:d": {"type": "Decision", "topic": "D", "parent": "@goal:g", "line": 3},
    "@claim:x": {"type": "Claim", "topic": "X", "line": 5}
  },
  "edges": [
    ["@goal:g", "@decision:d", "realized_by"],
    ["@decision:d", "@claim:x", "supports"],
    ["@claim:x", "@goal:g", "supports"]
  ],
  "refs": {
    "@claim:x": [[3, "@decision:d"]],
    "@goal:g": [[5, "@claim:x"]]
  }
}
```

A node whose only edge is a flow edge is not isolated: the edge counts for its ends against `E_ORPHAN_NODE` (S17 [causal-acyclicity], item 4).

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r.
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@decision:draft": {"type": "Decision", "topic": "Draft", "line": 1},
    "@decision:review": {"type": "Decision", "topic": "Review", "line": 3}
  },
  "edges": [
    ["@decision:draft", "@decision:review", "next_state"]
  ],
  "refs": {
    "@decision:review": [[1, "@decision:draft"]]
  }
}
```

The class belongs to the relation, whatever form wrote the edge: an F6 [cross-boundary-edge] edge with a `flow` relation closes a flow cycle, which is not a finding (S17 [causal-acyclicity], item 3).

```markdown
**Decision (Draft):** d [-> @decision:review (next_state)].

**Decision (Review):** r.

> [edge: next_state] -> @decision:draft
```

```json config
{"relation_classes": {"next_state": "flow"}}
```

```json expected
{
  "nodes": {
    "@decision:draft": {"type": "Decision", "topic": "Draft", "line": 1},
    "@decision:review": {"type": "Decision", "topic": "Review", "line": 3}
  },
  "edges": [
    ["@decision:draft", "@decision:review", "next_state"],
    ["@decision:review", "@decision:draft", "next_state"]
  ],
  "refs": {
    "@decision:review": [[1, "@decision:draft"]]
  }
}
```
