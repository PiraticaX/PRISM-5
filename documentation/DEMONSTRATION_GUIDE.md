# Demonstration Guide

A live, scientist-facing walkthrough. Nothing is pre-recorded or scripted: every number on screen
comes from the running simulation, validation pipeline and research code. Expect values to differ
between runs (seeds are recorded; host timing varies).

**Say at the start:** all data is synthetic; GRAM-1 is a fictional generic model; PRISM-LAB is a
laboratory platform, not an aircraft system, not certified, not approved by DRDO or any authority;
no quantum advantage is claimed.

## Preparation (administrator, before the session)

```bash
python -m app.cli provision-demo-users --days 2 --output var/demo-users.json   # or: docker compose run --rm app provision-demo-users --days 2
```

Give the presenter the file through a secure channel. Use two browser windows (or two monitors):
window **A** signed in as `demo.controller`, window **B** as `demo.pilot` (each browser tab keeps
its own session). Optionally a third as `demo.reviewer` for evidence steps. ~35 minutes.

## Steps

| # | Step | Where / how | What to point out |
|---|---|---|---|
| 1 | Open the application | browse to the server | startup screen runs 11 real preflight checks (PF-07 PQC self-test, PF-08 simulation self-test, PF-10 logo integrity) |
| 2 | Authenticate | A: `demo.controller` | one generic failure message; lockout; no default passwords exist |
| 3 | View the Command Centre | A: Command Centre | services, preflight, compute (GPU shown as not detected), storage; `LAB-SYNTHETIC` label |
| 4 | Launch the Pilot Console in a separate window | B: sign in `demo.pilot` → PRISM-COCKPIT | pilot navigation has no CONTROL, no truth |
| 5 | Launch the Controller in another window | A: PRISM-CONTROL (or *Detach ⧉* views onto a second monitor) | |
| 6 | Load a scenario | A: Command Centre → New experiment → `SCN-DEMO-01-R1` | scenario revision, seed, config hash recorded |
| 7 | Start the experiment | A: CONTROL → Validate → Initialise → Recording on → Start; B: attach the run (Command Centre → Attach) | both windows show the same run id and SIM clock |
| 8 | Observe live instruments | B: PFD + status strip | units, validity, measured display rate |
| 8a | Fly the aircraft | B: MFD → FLIGHT → Autopilot: altitude 12000 ft, heading 200 → *Set targets*; then *Turn right 30°* | PFD and 3-D view follow; tag COMMANDED TARGETS; A sees the commanded target in the truth panel and FLIGHT_COMMAND in the event log; *Resume flight plan* hands back |
| 9 | Inspect the environment | B: MFD → ENVIRONMENT (3-D, Chase / Top-down) | terrain, traffic, visibility fog |
| 10 | Change environmental conditions | A: CONTROL → Environment: reduce visibility, add turbulence | B: observed OAT/visibility change; configured values are not sent to the pilot |
| 11 | Inject faults | A: Laboratory fault tests → FT-AVAIL-01 on `ADC-2.IAS`, 100 %, 20 s; then FT-CONS-01 on `HYD-A.P2` 100 % | B: IAS badge DEGRADED (single source), advisory with receipt; A: truth table shows displayed vs truth |
| 12 | Inspect data-quality changes | A or B: PRISM-SENSE; Data Inspector filter MISSING / CONFLICTING / INVALID | rejected records retained with reasons; missing never zero |
| 12a | Get and validate the sensor data | A: Data Inspector → select the run → *Run sensor data*: *Download sensor data* (CSV/Parquet; tick *Include reference truth* for error columns) → *Validate synthetic sensor data* | generator vs declared noise model PASS per source; physical checks (redundant pairs, altitude vs vertical speed, fuel mass balance) catch the injected conflict — even a sub-tolerance one the live pipeline did not flag — and name the hidden label. For a fuel-leak demo apply FUEL_LEAK_L (step 13) and validate again: unmetered loss ≈ injected leak rate |
| 13 | Review subsystem health | A: CONTROL → Synthetic subsystem conditions → ENG2_OIL_PRESSURE_DECLINE; PRISM-VITAL | trend, OUTSIDE_NOMINAL_RANGE advisory, independent checker result |
| 14 | Inspect fuel information | B: MFD → FUEL | tanks, flows, balance check; endurance ESTIMATED, fuel at end PREDICTED |
| 15 | Examine E-COP explanations | B: MFD → E-COP: "Why was this advisory issued?", "How reliable is this information?" | typed statements with evidence; deterministic, no external AI |
| 16 | Inspect datasets and provenance | A (engineer or reviewer): Synthetic Data Lab → generate LAB-TEMP with 2 % missing → Validate → Manifest | seed, generator version, SHA-384 per file, declared vs detected missing |
| 17 | Run the fusion demonstration | Fusion Workbench → textbook check; New evaluation on a LAB-TEMP-PAIR dataset | inverse-variance vs mean vs single sensors against the restricted reference; assumption checks |
| 18 | Run the navigation example | Civilian Navigation → graph → close a road → Route run (Dijkstra, A*, QUBO-SA, QUBO-SQA) | classical optimum; QUBO feasibility reported honestly |
| 19 | Compare QIO vs classical | QIO Benchmarking → instance (e.g. maxcut n = 16) → all methods × 5 repetitions | exhaustive optimum, gaps, wall/CPU time; "no quantum advantage claimed" statement |
| 20 | Verify signed artifacts | PRISM-SHIELD → Sign/Verify with ML-DSA-65; run the 27-case test suite | key metadata only, never private keys; results ≠ accreditation |
| 21 | Detect a modified artifact | SHIELD → hybrid envelope with *tamper*; or verify a modified evidence package (step 26) | INVALID / DECRYPTION_FAILED, no plaintext released |
| 22 | Review live performance | PRISM-VITAL performance; Command Centre compute | tick p95, overruns, frames recorded — MEASURED on this host |
| 23 | Stop the experiment | A: CONTROL → Stop (confirm) | STOPPING → COMPLETED; recording finalised |
| 24 | Replay it | Recording & Replay → select run → Play; jump to fault events | frame-accurate; same evidence as live |
| 25 | Inspect the audit events | reviewer: Audit & Evidence Vault → filter by experiment → Verify hash chain | CHAIN INTACT; every command, fault, login and denial recorded |
| 26 | Export the evidence package | reviewer/engineer: Experiment Registry → run → Generate evidence package → Download; Reports → Verify | PACKAGE VALID; then verify a copy with one edited file → PACKAGE INVALID / MODIFIED |

## If something goes wrong

* **Startup FAIL:** read the failing check; most often the database is not reachable (PF-02) or the
  schema is not migrated (PF-03 → `python -m app.cli migrate`).
* **STALE connection:** the browser lost the WebSocket; it reconnects automatically. A failed run
  is shown as FAILED with its reason — explain it rather than hiding it.
* **Keystore EPHEMERAL warning:** acceptable for a demo; evidence signatures will not survive a restart.

## Afterwards

Archive the run, delete the credential file, and let the demo accounts expire (or disable them in
Administration).
