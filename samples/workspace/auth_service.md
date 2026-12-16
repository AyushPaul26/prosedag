---
title: Authentication Service Contracts
---

# Authentication & Identity Service

Core identity service issuing RS256 JWT tokens and publishing public JWKS keys.

## 1. Token Specifications

- **Invariant (jwt-schema):** Issues RS256 JWT tokens with tenant_id, user_id, and exp claims.

- **Requirement (key-rotation):** Signing keys must rotate every 30 days with a 48-hour overlap window. [ref: @invariant:jwt-schema]

- **Scope (token-lifetime):** Access tokens are strictly valid for 15 minutes; refresh tokens handle session renewal. [→ @invariant:jwt-schema (constrains)]
