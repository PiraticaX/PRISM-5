# Product Overview

PRISM-LAB 1.0.0 — QIRIS Electronic Co-Pilot | Simulation, Engineering & Assurance Platform.

## Purpose

PRISM-LAB is a scientist-facing laboratory for studying **how an electronic co-pilot should
handle evidence**: when a value is valid, degraded, stale, conflicting or missing; how advisories
are justified and independently checked; how uncertainty is communicated; and how every result can
be reproduced, audited and verified afterwards. It is a research and demonstration environment
built on **synthetic data only**.

## What it does

| Capability | Implementation (this release) |
|---|---|
| Simulation | GRAM-1 fictional point-mass aircraft, ISA atmosphere, generic engine/fuel/hydraulic/electrical/structural subsystems, terrain heightmap, neutral synthetic traffic; 10 Hz runtime |
| Synthetic sensing | Registered synthetic sources (air data, attitude, heading, engine, fuel, hydraulics, electrical, laboratory channels) with per-source noise, rate, latency and signatures |
| Validation pipeline | Schema, range, rate, timestamp, signature, calibration, duplicate/ordering and cross-source consistency checks; every observation gets a validity status |
| Pilot console (PRISM-COCKPIT) | Primary flight display, MFD (11 pages), 3-D environment view, advisories, E-COP questions; truth is never sent |
| Controller console (PRISM-CONTROL) | Lifecycle commands, recording, 14 laboratory fault-test cases, environment/condition changes, observed-vs-truth table |
| Advisories and receipts | Deterministic rules issue advisories; each has a decision receipt (evidence, missing information, independent validation, SHA-384 record hash) |
| E-COP | Deterministic, evidence-grounded question answering; statements typed FACT / ESTIMATE / PREDICTION / UNCERTAINTY / UNAVAILABLE |
| Data Lab | Reproducible synthetic dataset generation, validation, statistics, review and export; storage calculator |
| Research | Measurement-fusion workbench, civilian fictional-town navigation, QIO benchmarking vs classical baselines |
| AI/ML governance | Model registry, training-dataset review, evaluation, approval gates; activation of unapproved models is blocked |
| PRISM-SHIELD | ML-DSA-44/65/87 signatures, ML-KEM-768/1024 encapsulation, hybrid envelope, 27-case laboratory test suite |
| Evidence | Recording & replay, signed evidence packages with manifest verification, append-only hash-chained audit |
| Operations | Startup preflight (11 checks), RBAC (6 roles, 41 permissions), session security, health history, backup/restore, offline and AWS-demo profiles |

## Users and roles

| Role | Typical person | Key rights |
|---|---|---|
| Pilot | human-factors participant | Cockpit, advisories, E-COP, own audit |
| Controller | simulation operator | Run lifecycle, faults, truth view |
| Engineer | research engineer | Scenarios, datasets, models, research, crypto, evidence generation |
| Reviewer | scientist / assessor | Truth, receipts review, approvals, full audit |
| Admin | platform administrator | Users, sessions, configuration |
| Visitor | demonstration observer | Read-only non-restricted dashboards |

## Modules (22)

Command Centre · PRISM-COCKPIT · PRISM-CONTROL · PRISM-SENSE · PRISM-VITAL · PRISM-TRUST ·
PRISM-SHIELD · Synthetic Data Lab · Sensor Catalogue · Data Inspector · Fusion Workbench ·
Civilian Navigation · QIO Benchmarking · AI/ML Registry · Experiment Registry · Recording & Replay ·
Audit & Evidence Vault · Validation Centre · Reports · Administration · Settings · Documentation.
Each is described in [WINDOW_AND_SCREEN_SPECIFICATION](WINDOW_AND_SCREEN_SPECIFICATION.md).

## Boundaries

PRISM-LAB does **not** model weapons, engagements, targeting, tracking, guidance, swarms or military
communications. It is not certified, not approved by DRDO or any authority, and makes no claim of
quantum advantage, operational readiness or tactical effectiveness. Synthetic values are labelled
as such throughout; estimated and predicted values are labelled ESTIMATED / PREDICTED and are never
presented as measured. See [KNOWN_LIMITATIONS](KNOWN_LIMITATIONS.md).
