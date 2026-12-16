---
title: Post-Mortem — Incident 2026-04-12 (Payment Gateway Starvation)
---

# SEV-1 Outage: Global Checkout Failure

Post-incident review of the 35-minute checkout service degradation on 2026-04-12.

## 1. Impact & Incident Symptoms

- **Claim (Checkout Outage):** Checkout API returned HTTP 503 to 42% of traffic between 14:10 and 14:45 UTC.

## 2. Contributing Causes & Timeline

- **Argument (Pool Exhaustion):** Database connection pool exhaustion caused worker starvation across checkout pods.
  [→ @claim:checkout-outage (causes)]

- **Argument (Slow Third-Party):** Upstream payment gateway P99 response times spiked to 60s without client timeouts.
  [→ @argument:pool-exhaustion (contributes)]

- **Argument (Retry Amplification):** Web frontend retried failed checkouts in a tight loop with exponential backoff disabled.
  [→ @argument:pool-exhaustion (contributes)]

## 3. Preventative Actions & Fixes

- **Requirement (Circuit-Breaker):** Enforce a 3.5s hard timeout and circuit-breaker for upstream payment requests.
  [→ @argument:slow-third-party (hardens)]

- **Requirement (Jittered Backoff):** Enforce randomized exponential backoff in client-side checkout SDK.
  [→ @argument:retry-amplification (damps)]

- **Closure (Resilience Guarantee):** Circuit breaking and client-side backoff prevent connection hoarding during third-party degradations.
  [→ @requirement:circuit-breaker, @requirement:jittered-backoff (validates)]

---

## Graph queries

```bash
# Structural audit of the post-mortem reasoning
prosedag samples/postmortem.md check
# === Audit (7 nodes, 7 edges) ===
# Cycles:        [PASS] 0
# Orphans:       [PASS] 0
# Citations:     [INFO] 7 sites, 7 resolved (refs --json lists each)

# Root Cause Analysis: trace all contributing ancestors of the visible outage
prosedag samples/postmortem.md ancestors @claim:checkout-outage
# Ancestors of @claim:checkout-outage: ['@argument:pool-exhaustion', '@argument:retry-amplification', '@argument:slow-third-party', '@closure:resilience-guarantee', '@requirement:circuit-breaker', '@requirement:jittered-backoff']

# Blast Radius: downstream impact of unhandled upstream third-party latency
prosedag samples/postmortem.md descendants @argument:slow-third-party
# Descendants of @argument:slow-third-party: ['@argument:pool-exhaustion', '@claim:checkout-outage']
```
