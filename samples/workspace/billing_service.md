---
title: Billing Service Integration
---

# Billing & Entitlements Engine

Processes subscription charges and validates multi-tenant account isolation.

## 1. Authentication Integration

- **Requirement (tenant-isolation):** Invoices and subscription operations must validate tenant_id against token payload.
  > [edge: relies_on] -> auth_service.md#@invariant:jwt-schema


- **Decision (local-jwks-cache):** Cache Auth Service public keys locally with a 24-hour TTL to prevent authorization latency spikes. [ref: auth_service.md#@requirement:key-rotation]
  > [edge: relies_on] -> auth_service.md#@requirement:key-rotation


- **Risk (stale-keys):** Emergency key revocations in auth_service take up to 24 hours to propagate to billing. [ref: @decision:local-jwks-cache]
  > [edge: threatens] -> @decision:local-jwks-cache


- **Mitigation (webhook-invalidation):** Subscribe to Auth Service key-revocation webhooks to invalidate local cache immediately. [ref: @risk:stale-keys]
  > [edge: mitigates] -> @risk:stale-keys


---

## Graph queries

```bash
# Multi-file workspace audit: validates cross-file references and provenance
prosedag samples/workspace/ --config samples/workspace/graph_config.json check
# === Workspace Audit (2 files, 7 nodes, 5 edges) ===
# Cycles:        [PASS] 0
# Orphans:       [PASS] 0
# Citations:     [INFO] 5 sites, 5 resolved (refs --json lists each)
# Dangling edges:[PASS] 0
# Dangling refs: [PASS] 0
```
