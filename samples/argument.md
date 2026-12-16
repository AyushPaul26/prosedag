---
title: DAG Syntax Sample
purpose: structural test and parser reference — semantics are placeholder
---

# Sample Argument

Minimal document exercising every parser syntax pattern. Four sections; §1 and
§2 are the reasoning base, §3 synthesises, §4 holds the open questions.

## §1 — Foundation

Root premises. Two argument nodes and one scope create the starting edges.

- **Argument (primary driver):** The core premise the structure depends on.
  All downstream nodes either qualify, challenge, or close this claim. [→ @OQ-S.2 (challenged-by)]

- **Argument (secondary driver):** A jointly-sufficient supporting premise.
  Not independently necessary; only required in combination with the primary. [→ @OQ-S.3 (challenged-by)]

- **Scope (boundary condition):** The two arguments apply within a defined operating range.
  Claims do not extend outside it. [→ @OQ-S.1 (challenged-by)]

## §2 — Constraints

Qualification layer. Sub-questions probe the §1 premises; a requirement formalises
the joint condition.

**Scope (Out-of-scope case):** Resource states above the upper resource limit are outside the model.
This callout marks a boundary, not a claim.

- **Scope (resource limit):** The boundary condition additionally assumes bounded
  resource availability. Removing this assumption weakens the primary driver. [ref: @OQ-S.1]

- **Sub-question [Empirical] (Measurement gap):** Is the operating range in
  §1 Scope (boundary condition) empirically measurable, or only theoretically
  defined? Resolution path: observational study of threshold cases.

- **Sub-question [Derivable] (Sufficiency check):** Does the secondary driver in §1
  add independent logical force, or is it fully subsumed by the primary driver?
  Resolution path: formal derivation from first principles.

- **Requirement [Derivable] (Joint closure condition):** Both §1 arguments must hold
  simultaneously for §3 Closure (joint sufficiency) to follow. [ref: @OQ-S.3]

## §3 — Synthesis

Closure and central claim. Draws conclusions from §1–§2.

- **Closure (joint sufficiency):** Given both §1 arguments holding, and the §2
  resource limit not violated, the conclusion follows as a structural consequence.
  Neither argument is sufficient alone; the requirement in §2 makes this explicit. [→ @OQ-S.3 (challenged-by)]

- **Claim (central thesis):** Within the §1 boundary condition and under §2 resource
  constraint, the two drivers jointly determine the outcome. This is the claim the §4
  open questions are pre-audit conditions for. [→ @OQ-S.1, @OQ-S.2 (challenged-by)]

## §4 — Open Questions

Pre-audit challenge conditions. A rebuttal of any §1–§3 claim must satisfy the
relevant OQ before the rebuttal is structurally valid.

**Sub-question [Empirical] (Boundary measurability) [@OQ-S.1]:** Is the operating range in
§1 Scope (boundary condition) stable across contexts, or does it shift with the
resource level defined in §2 Scope (resource limit)? If coupled, the two scopes
are not independent constraints and the §3 Claim requires revision.

> *Can the boundary be measured independently of the resource limit?*

**Sub-question [Derivable] (Driver independence) [@OQ-S.2]:** Is the secondary driver in §1
logically independent of the primary driver, or does it follow from it? If the
secondary driver is redundant, §2 Requirement (joint closure condition) reduces to
a single-driver condition and §3 Closure simplifies accordingly.

> *Are the two drivers independent, or is one derivable from the other?*

**Sub-question [Formal] (Closure strictness) [@OQ-S.3]:** Is §3 Closure (joint sufficiency)
a strict logical consequence of the §1 arguments and §2 constraints, or does it
depend on an unstated premise? Resolution: formal proof or counter-example.

> *Does the closure follow from the stated premises alone?*

- **Sub-question [Derivable] (Coverage completeness):** Do OQ-S.1–S.3 cover all
  major rebuttal classes, or is there a challenge path not addressed here?

- **Requirement [Derivable] (Resolution order):** OQ-S.1 must be resolved before
  OQ-S.3 can be evaluated, because the closure depends on scope independence.
