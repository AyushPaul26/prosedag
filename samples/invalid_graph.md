---
title: Flawed Specification (Intentional CI Failures)
purpose: >
  Triggers cycle detection and orphan detection to demonstrate
  prosedag check exit code 1 behaviour in CI.
---

**Decision (Disconnected):** This node has no causal dependencies or containment edges,
making it an orphan in the graph.

# Deliberate Circular Dependency

These two decisions reference each other — neither can be placed first in
topological order, making a valid DAG impossible.

**Decision (Service Alpha):** Service Alpha requires Service Beta schema to initialise.

> [edge: depends_on] -> @decision:service-beta

**Decision (Service Beta):** Service Beta requires Service Alpha authentication to launch.

> [edge: depends_on] -> @decision:service-alpha
