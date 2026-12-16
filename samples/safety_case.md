---
title: ASIL-D Safety Case — Electric Power Steering (EPS)
config: samples/safety_case_config.json
---

# EPS Uncommanded Steering Torque Safety Case

Assurance argument proving Electric Power Steering (EPS) will not generate
uncommanded torque exceeding 3.0 Nm per ISO 26262 Part 4.

## Top-Level Safety Goal

**Context (Operating Envelope):** Valid for all vehicle speed regimes between 0 and 250 km/h under ambient temperatures -40°C to 85°C.

- **Goal [ASIL-D] (Zero Uncommanded Torque):** EPS motor shall never produce uncommanded torque > 3.0 Nm lasting longer than 15ms.

## Architecture Decomposition Strategy

- **Strategy (Sensor-Actuator Decoupling):** Decompose safety goal into dual-channel sensor plausibility and an independent hardware watchdog.
  [→ @goal:zero-uncommanded-torque (decomposes)]

- **Claim (Dual-Channel Plausibility):** Dual independent Hall-effect torque sensors detect cross-channel discrepancy within 5ms.
  [→ @strategy:sensor-actuator-decoupling (substantiates)]

- **Claim (Independent Watchdog):** A separate FPGA-based supervisor shuts off bridge MOSFET power if ECU heartbeat stops.
  [→ @strategy:sensor-actuator-decoupling (substantiates)]

## Verification Evidence

- **Evidence [Empirical] (HIL Fault Injection Log):** 10,000 Hardware-In-The-Loop fault-injection cycles confirmed safe state entry within 8ms.
  [→ @claim:dual-channel-plausibility (proves)]

- **Evidence [Formal] (Dual-Die Silicon Certificate):** TÜV SÜD component certification confirming physical independence of torque sensor dies.
  [→ @claim:independent-watchdog (proves)]

---

## Graph queries

```bash
# Structural audit: ensures zero orphan claims and valid GSN topology
prosedag samples/safety_case.md --config samples/safety_case_config.json check
# === Audit (7 nodes, 6 edges) ===
# Cycles:        [PASS] 0
# Orphans:       [PASS] 0
# Citations:     [INFO] 5 sites, 5 resolved (refs --json lists each)

# Assurance trace: downstream verification path from empirical test log to top-level safety goal
prosedag samples/safety_case.md --config samples/safety_case_config.json descendants @evidence:hil-fault-injection-log
# Descendants of @evidence:hil-fault-injection-log: ['@claim:dual-channel-plausibility', '@goal:zero-uncommanded-torque', '@strategy:sensor-actuator-decoupling']
```
