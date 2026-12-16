---
title: ADR 0042 — Distributed Session Store Migration
status: Accepted
date: 2026-03-15
---

# ADR 0042: Session Storage Migration

Migrating user session state from single-node in-memory storage to a distributed
cluster to support horizontal scaling across multi-region deployments.

## 1. Context and Requirements

Current single-instance memory store restricts backend services to sticky sessions
and causes session drops during rolling deployments.

- **Requirement [Formal] (Global availability):** Session retrieval P99 latency must
  remain below 15ms globally across US-East and EU-West regions.

- **Requirement [Formal] (Zero-downtime rollover):** Migration must not invalidate
  active user sessions or require scheduled platform maintenance windows.

- **Scope (authentication boundary):** This decision strictly governs web session tokens;
  OAuth2 machine-to-machine service tokens are handled out-of-band by the API gateway.
  [→ @decision:distributed-redis-cluster-with (constrains)]

## 2. Architectural Decisions

**Decision (Distributed Redis Cluster with Read-Replicas) [@decision:distributed-redis-cluster-with]:** Deploy a managed Redis 7.2 cluster with cross-region read replicas and local
write routing to meet latency SLA.
[→ @requirement:global-availability (constrains)]

- **Decision (dual-write phase):** Run dual-writing to both legacy memory and Redis
  for 14 days prior to read cutover. [→ @requirement:zero-downtime-rollover (implements)]

- **Invariant (token structure):** Session payload schema remains strictly backward-compatible
  with existing JWT claims to prevent client library updates.

## 3. Risks & Mitigations

Distributed state introduces replication lag and cold-start connection limits.

- **Risk (replication lag):** Cross-region writes experience 80–120ms replication windows,
  risking stale session reads immediately after login.

- **Mitigation (read-your-writes routing):** Route session reads to primary cluster
  for 5 seconds post-login before falling back to local replicas. [→ @risk:replication-lag (mitigates)]

- **Risk (connection saturation):** Node restart storms can overwhelm connection limits
  on Redis primary shards.

- **Mitigation (connection pooling):** Enforce local client-side connection pooling
  capped at 50 connections per container instance.
  > [edge: mitigates] -> @risk:connection-saturation


## 4. Open Operational Questions

**OQ-OPS.1 — Failover latency threshold:** *(OQ — Empirical)* Does automatic primary
shard failover complete within the 3-second circuit-breaker timeout without cascading drops?

**OQ-OPS.2 — Memory eviction policy:** *(OQ — Design)* Should TTL expiration use
volatile-lru or allkeys-lru when Redis memory pressure exceeds 85% capacity?
