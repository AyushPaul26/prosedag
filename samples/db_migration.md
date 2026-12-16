---
title: Postgres 14 to 16 Zero-Downtime Migration
---

# Database Engine Migration Plan

Sequential operational pipeline transitioning primary cluster from Postgres 14 to 16.

## Phase 1 — Proxy Deployment & Dual-Write

**Requirement (Zero-Downtime):** Migration must not interrupt active read/write traffic or drop sessions.

> [edge: constrains] -> @decision:dual-write-proxy

**Decision (Dual-Write Proxy):** Deploy ProxySQL layer dual-writing writes to both v14 and v16 clusters.
Prerequisite verified against [ref: @requirement:zero-downtime].

> [edge: gates] -> @decision:cdc-backfill

## Phase 2 — CDC Data Backfill

**Decision (CDC Backfill):** Stream historical tables via logical replication chunking.
Builds upon [ref: @decision:dual-write-proxy].

> [edge: enables] -> @invariant:checksum-parity

**Invariant (Checksum Parity):** Row checksum verification must achieve 100% parity across all primary tables.
Verifies replicated state from [ref: @decision:cdc-backfill].

> [edge: gates] -> @decision:read-cutover

## Phase 3 — Read Cutover & Decommission

**Decision (Read Cutover):** Reroute client read replicas to Postgres 16 instances.
Prerequisite verified in [ref: @invariant:checksum-parity].

> [edge: gates] -> @decision:retire-v14

**Decision (Retire v14):** Terminate legacy Postgres 14 nodes and archive transaction logs.
Execution follows [ref: @decision:read-cutover].

## Operational Risks

* **Risk (Replication Lag):** Peak write traffic can introduce replication lag during CDC backfill.

* **Mitigation (Throttled Batching):** Throttle CDC chunking to 500 rows/sec when master CPU exceeds 65%.
  [-> @risk:replication-lag (mitigates)]

---

## Graph queries

```bash
# Structural audit of operational pipeline
prosedag samples/db_migration.md check
# === Audit (8 nodes, 6 edges) ===
# Cycles:        [PASS] 0
# Orphans:       [PASS] 0
# Citations:     [INFO] 6 sites, 6 resolved (refs --json lists each)

# Critical Path Method: longest topological dependency sequence across phases
prosedag samples/db_migration.md chain
# Longest path (6 nodes):
#   1. @requirement:zero-downtime [Requirement] — Zero-Downtime
#   2. @decision:dual-write-proxy [Decision] — Dual-Write Proxy
#   3. @decision:cdc-backfill [Decision] — CDC Backfill
#   4. @invariant:checksum-parity [Invariant] — Checksum Parity
#   5. @decision:read-cutover [Decision] — Read Cutover
#   6. @decision:retire-v14 [Decision] — Retire v14
```
