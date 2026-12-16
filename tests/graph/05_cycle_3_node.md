---
expected:
  nodes: 3
  has_cycle: true
---
## Section

**Claim (Node One):** First cyclic node. [→ @closure:node-three (depends_on)]

**Argument (Node Two):** Second cyclic node. [→ @claim:node-one (depends_on)]

**Closure (Node Three):** Third cyclic node. [→ @argument:node-two (depends_on)]
