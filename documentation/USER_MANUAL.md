# User Manual

## Signing in

1. Open the PRISM-LAB address (for a local install `http://localhost:8000`).
2. The **startup screen** runs the system preflight. Wait until every check shows a status; select
   **Continue to sign-in** (disabled while checks run or if any check FAILs — tell your administrator).
3. Enter your username and password. A failed sign-in shows one generic message; after 5 failures
   the account locks for 5 minutes. *Forgot password* sends a request to an administrator, who gives
   you a one-time reset code to redeem on the same screen.
4. If asked, set a new password (≥ 12 characters, at least three of: lower case, upper case, digit, symbol).

The session locks after inactivity; unlock with your password. **Sign out** ends the session.

## The screen

* **Top bar:** QIRIS mark (home) · `LAB-SYNTHETIC` (all data is synthetic) · workspace · console
  shortcut · connection (LIVE / STALE / idle) · SIM and WALL (UTC) clocks · RUN and REC state ·
  notifications · system health · fullscreen · help · lock · sign out.
* **Navigation rail:** the modules your role may use (Alt+N collapses it).
* **Status tags** always combine colour, a shape glyph and text: ✓ valid, ◐ degraded, ◷ stale,
  ≠ conflicting, ∅ missing/unavailable, ✕ invalid. Dashed tags mark ESTIMATED (≈), PREDICTED (→)
  and THEORETICAL values. A missing value is shown as `UNAVAILABLE`, never as 0.
* A disabled button tells you why when you hover or focus it.

## Running an experiment

Roles: controller, engineer or administrator.

1. **Command Centre** or **Experiment Registry → New experiment**: choose an approved scenario
   revision (e.g. `SCN-DEMO-01-R1` *Generic training sortie (GRAM-1)*), give a title, create.
   The new run is **attached** — every module and window now follows it.
2. In **PRISM-CONTROL**: *Validate* → *Initialise* → optionally switch **Recording** on → *Start*.
3. Use *Pause* / *Resume*; while paused, *Step* advances 1–600 ticks exactly. *Bookmark* marks a moment.
4. *Stop* ends the run (STOPPING → COMPLETED). Completed runs can be replayed, packaged as
   evidence and archived (immutable).

To follow an existing run, select **Attach** next to it in Command Centre or the Experiment Registry.

## Consoles

### PRISM-COCKPIT (pilot)

* **PFD:** attitude, airspeed and altitude tapes, vertical speed, heading. Badges show degraded or
  stale sources; a red cross with `UNAVAILABLE` replaces an instrument without valid data.
* **MFD pages:** FLIGHT, ENVIRONMENT (3-D view), SENSE, HEALTH, FUEL, E-COP, CONFIDENCE, DATA,
  SECURITY, SYSTEM, LOGS. Fuel endurance is ESTIMATED; fuel at scenario end is PREDICTED.
* **Advisories:** acknowledge with the button; open the receipt to see evidence, missing
  information and the independent validation result.
* **Detach ⧉** opens a view (PFD, environment, MFD) in its own window, e.g. on a second monitor.
* The status strip shows the measured display frame rate; *BELOW EXPECTED RATE* warns of a slow link.
* **Autopilot (FLIGHT page):** fly the aircraft by selecting targets: altitude (1000–39000 ft),
  airspeed (150–420 kt IAS) and heading, then *Set targets*; or use *Climb +1000 ft*, *Descend −1000 ft*,
  *Turn left / right 30°*, *±10 kt*. The tag shows **COMMANDED TARGETS** while your targets override the
  scenario plan; *Resume flight plan* hands control back. The GRAM-1 model follows with a 25° bank and
  12 m/s vertical-speed limit. Every command is audited and appears in the event log.

### PRISM-CONTROL (controller)

* **Observed vs reference truth (RESTRICTED):** what the pilot sees against the hidden reference.
* **Autopilot:** the same flight-command panel as the cockpit, in the *Run lifecycle* panel. The truth
  panel shows whether the current target comes from the flight plan or a command.
* **Laboratory fault tests:** choose a test case, target, intensity (5 % steps) and duration
  (1–60 s), then *Inject fault test*. *Clear all* ends active tests (confirmation required).
* **Synthetic subsystem conditions:** change the reference model (e.g. ENG2 oil-pressure decline).
* **Environment:** wind, turbulence, visibility, precipitation, time of day, traffic; terrain is
  fixed for the duration of a run.
* **Event log (live).**

## Other modules

| Module | What you do there |
|---|---|
| PRISM-SENSE | inspect every source: status, age, last valid value; data-quality counters; redundancy groups |
| PRISM-VITAL | subsystem health and trends; runtime performance |
| PRISM-TRUST | advisories, decision receipts (integrity check, reviewer decision), E-COP questions and history |
| PRISM-SHIELD | PQC keys, sign/verify, KEM and hybrid envelope, laboratory test suite |
| Synthetic Data Lab | generate, validate, review and export datasets; storage calculator |
| Sensor Catalogue | the 91-item catalogue with support status |
| Data Inspector | search observations by source, time and validity (10 filters); see rejection reasons. **Run sensor data:** download a run's recorded sensor data (CSV or Parquet, all or selected sources; reference truth, error and fault labels with `truth.view`), and *Validate synthetic sensor data* — noise-model tests per source, physical-consistency checks and anomaly signatures (see SYNTHETIC_DATA_SPECIFICATION) |
| Fusion Workbench | compare fusion methods on two-sensor datasets; textbook check |
| Civilian Navigation | fictional town graphs; close roads; compare classical and QUBO route methods |
| QIO Benchmarking | define QUBO instances, run several methods with repetitions, compare |
| AI/ML Registry | training datasets, candidate models, evaluations, approvals, activation |
| Experiment Registry | runs and their reproducibility identity; compare two runs; scenarios |
| Recording & Replay | replay a recorded run; play / pause / step 0.1 s; jump to events and bookmarks |
| Audit & Evidence Vault | audit trail (your own events, or all for reviewers), verify hash chain, export |
| Validation Centre | VV-001 … VV-025 status from actual test outputs |
| Reports | generate, download and verify signed evidence packages |
| Settings | change password; density; high contrast |
| Documentation | these documents |

## Asking E-COP

PRISM-TRUST → E-COP (or the cockpit MFD E-COP page): choose a suggested question or type one, e.g.
*"What changed?"*, *"How reliable is this information?"*, *"Why was this advisory issued?"*.
Answers are built only from data visible to you; each statement is labelled FACT, ESTIMATE,
PREDICTION, UNCERTAINTY or UNAVAILABLE and lists its evidence. E-COP does not issue commands.

## Verifying evidence

Reports → *Verify a package*: choose a package ZIP and select **Verify**. `PACKAGE VALID` means every
file matches the signed manifest and the ML-DSA signature verifies; `PACKAGE INVALID` lists files
that are MODIFIED, MISSING or UNLISTED.
