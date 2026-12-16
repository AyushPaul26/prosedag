---
expected:
  nodes: 4
  has_cycle: false
  orphans: 0
---
## Section

**Claim (Apex):** Top of the diamond.

* **Argument (Branch Left):** Left branch. [→ @claim:apex (supports)]

* **Argument (Branch Right):** Right branch. [→ @claim:apex (supports)]

**Closure (Base):** Bottom of the diamond connecting both branches. [→ @argument:branch-left, @argument:branch-right (depends_on)]
