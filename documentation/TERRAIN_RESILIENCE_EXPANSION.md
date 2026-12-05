# Terrain, Sensor-Resilience and Flight-Safety Research Expansion

Release 1.1.0 extends PRISM-LAB 1.0.0 in place, following the brief
`PRISM-LAB_SAFE_TERRAIN_AND_RESILIENCE_SIMULATOR_BRIEF.md`. Everything in this expansion is
**fictional, procedurally generated and non-operational**. No real geography, real assets, real
equipment performance or operational data is used.

## Safety boundary (preserved, and tested)

The expansion adds:

- fictional terrain;
- weather hazards;
- neutral civilian traffic;
- abstract equipment faults;
- data degradation;
- route-safety constraints;
- human-factors evidence displays.

It does **not** add, and the code and documentation are scanned to ensure it never adds:

- adversaries or hostile actors;
- attacks or targeting;
- weapons or weapon effects;
- interception or fire control;
- swarms;
- combat manoeuvres;
- tactical route advice;
- real-world locations.

The automated scan is `backend/tests/test_tr_scope_guardrails.py` (TR-24). Where the brief's wording could be read
operationally, the safe reading was implemented:

| Brief wording | What was implemented |
|---|---|
| "abstract range-bearing sensor" | Observes *neutral civil traffic only*. It has no identification, classification or track-quality semantics beyond uncertainty. |
| "abstract electro-optical observation" | A *visual-contact yes/no* report with weather-dependent availability. No identification and no imagery of objects. |
| "route options" | *Safety study options* for the fictional aircraft (terrain-aware diversion, hold, segment avoidance, return to the fictional base). They are advisory. They never command the aircraft and never concern other aircraft. |
| "scenario controller" | **Scenario Safety Controller**. Only catalogued, bounded, finite-duration laboratory conditions can be applied. |

## Phase 1 baseline (executed before any change)

| Item | Result |
|---|---|
| Commit | `2e9179d` |
| Backend suite (`scripts/run_tests.sh backend`) | **73 passed**, 0 failed, 47 s, PostgreSQL 16, Python 3.13 |
| E2E suite (last executed run, 1.0.0) | 24/24 passed (see `TEST_REPORT.md`) |

Components extended rather than duplicated:

| Existing component | How it is extended |
|---|---|
| `simulation/terrain.py` | Wrapped by `world/terrain.py`. The legacy terrains keep identical heightmaps, so existing recordings still match. |
| `simulation/runtime.py` | New sources, an availability hook, timing stamps, and the live fusion block. |
| `routers/_common.filter_frame` | The single role filter is extended for the new frame keys. |
| `synthetic/fixtures.py` and `services/datasets.py` | New families plug into the existing generate / validate / approve / export contract. |
| `simulation/advisories.py` | New safety-review rules plus a safety category on every advisory. |
| `research/fusion.py` | Covariance intersection, Kalman filter, time alignment and conservative fallback. |
| `components/Shell.DetachBtn` and `App.WINDOW_VIEWS` | 12 pilot research windows. |

## Requirements (brief section → TR id)

Each requirement's implementation, API, test, evidence and completion status are in
`REQUIREMENTS_TRACEABILITY.md`, section "Release 1.1 — terrain and resilience expansion".

| TR | Requirement | Brief § |
|---|---|---|
| TR-01 | Deterministic fictional terrain worlds (Highland Basin, Coastal Plateau, Riverine Plain) regenerated identically from seed and revision | 4.1, 12.1 |
| TR-02 | Terrain classes, slope and aspect, rivers, roads/bridges/tunnels, settlements, buildings, structures, forests | 4.1 |
| TR-03 | Tile manifests with SHA-384 content hashes and measured asset sizes | 4.1, 12.2 |
| TR-04 | Render quality L0/L1/L2, instancing, client FPS / render p95 / drops, persistent fictional-terrain label | 4.2 |
| TR-05 | Deterministic weather: cells with seeded motion, clouds, fog/haze, local terrain variation, icing proxy, sun angle | 4.3, 12.3 |
| TR-06 | Declared sensor impacts of weather | 4.3 |
| TR-07 | Pilot sees observed environment; controller sees configured and generated reference | 4.3 |
| TR-08 | Ten new synthetic dataset families | 5.1 |
| TR-09 | Dataset contract: manifest, hash, sizes, ordering, duplicates, reproducibility, separation of duties, export only when approved | 5.2 |
| TR-10 | Per-observation timing stamps from capture to client render | 5.3 |
| TR-11 | Latency budget view with p50/p95/p99, drops, out-of-order and clock-skew warnings; 40 ms is a budget, not a claim | 5.3, 2.10 |
| TR-12 | Generic sensors: GNSS/INS, radio altimeter, abstract range-bearing, abstract visual contact, RF link quality, ground weather relay | 6.1 |
| TR-13 | Live fusion with stated method, residual and contributions; FUSION WITHHELD when assumptions fail | 6.2 |
| TR-14 | Fusion workbench: time alignment, clock skew, correlation, covariance intersection, Kalman, conservative fallback | 6.2 |
| TR-15 | 12 detachable pilot research windows with a common status bar | 7 |
| TR-16 | Pilot and visitor never receive reference truth (live, detached, API, replay), enforced by the server | 2.7, 3 |
| TR-17 | Scenario Safety Controller: catalogue, bounds, finite duration, preview, audit, clear, post-condition validation | 8 |
| TR-18 | Nine safety advisory categories with evidence class, assumptions, projection, human-reviewed options and receipt | 9 |
| TR-19 | Extended aircraft health with trend projection, applicability and limitations | 5.1, 9 |
| TR-20 | Route-safety map and fictional navigation using terrain, weather and restricted-area constraints only | 7.3, 11 |
| TR-21 | Neutral traffic view: observed tracks with uncertainty, no adversary semantics | 7.7 |
| TR-22 | Recording and replay of the new data, role-filtered | 12.13 |
| TR-23 | Audit of every new state-changing action | 2.9 |
| TR-24 | Prohibited concepts absent from code, fixtures, labels, APIs and docs | 12.18 |
| TR-25 | Accessibility of the new windows (names, keyboard, status text plus glyph) | 12.15 |
| TR-26 | Performance and latency measured under a defined synthetic load | 12.16 |
| TR-27 | Workbench extensions: QIO measured memory, model registry rollback, evidence-only validation centre | 8 (research) |
| TR-28 | Idempotency keys on new state-changing calls | 11 |
| TR-29 | Container deployment re-verified | 13 E |

## Phase 4 report — pilot windows, Scenario Safety Controller, situation advisories

**Files changed (backend):**

- `simulation/safety_controller.py` (new);
- `simulation/situation_advisories.py` (new);
- `simulation/advisories.py`;
- `simulation/runtime.py`;
- `routers/experiments.py`;
- `routers/ecop.py` (receipt hash covers `extensions`);
- `services/experiments.py`;
- `models.py`;
- `migrations/versions/0003_advisory_extensions.py` (new);
- `audit.py`;
- `seed.py`;
- `services/startup.py`.

**Files changed (frontend):**

- `components/windows.tsx` (new);
- `pages/SafetyController.tsx` (new);
- `App.tsx`;
- `components/Shell.tsx`;
- `components/ui.tsx`;
- `pages/Cockpit.tsx`;
- `hooks/useStream.ts`;
- `instruments/Environment3D.tsx`;
- `styles/app.css`.

**Features**

*Pilot windows*

- Twelve detachable pilot windows, each with a common status bar (run, link, simulation time, frame age, state, rate, latency budget): PFD, 3-D environment, MFD, navigation, terrain awareness, neutral traffic, weather, aircraft systems, data link, notices, advisories & options, timing & latency.
- The MFD gains the NAV, TERRAIN, TRAFFIC, WEATHER, LINK, NOTICES and TIMING tabs.
- The 3-D environment loads world tiles at L0/L1/L2 and shows the measured fps/p95.

*Scenario Safety Controller (controller only, `truth.view`)*

- Ten catalogued conditions:
  - GNSS degradation;
  - GNSS outage;
  - RF link degradation;
  - weather-relay outage;
  - notice-feed outage;
  - terrain tile unavailable;
  - transponder off;
  - traffic density;
  - weather cell;
  - synthetic subsystem condition.
- Every parameter is bounded and every condition has a finite duration.
- Before anything is applied, a preview validates the input and never repairs it.
- Apply is audited and idempotent, and is allowed only while RUNNING or PAUSED.
- Clear works for one condition or all of them; conditions also clear automatically when their duration ends.
- Each condition has post-condition checks on pilot-visible products. These report OBSERVED, or NOT_OBSERVED after 30 s.
- At most 8 conditions can be active at once.
- The pilot sees only the effects, never the stimulus.

*Situation advisories*

- Nine categories:
  - data quality;
  - security;
  - subsystem health;
  - terrain clearance;
  - navigation integrity;
  - traffic awareness;
  - weather;
  - communication link;
  - timing performance.
- Each advisory carries:
  - an evidence class;
  - assumptions;
  - a labelled PREDICTION projection with an invalidation rule;
  - an independent re-derivation (CONFIRMED / NOT_CONFIRMED / INSUFFICIENT_EVIDENCE).
- Each advisory also offers fixed safety options. The pilot reviews them as CONSIDERED, NOT_APPLICABLE or DEFERRED. There is no execute action, no ranking and no percentage.
- Receipt `extensions` are included in the SHA-384 integrity hash. Option reviews are stored and audited separately, so reviewing an option never breaks the receipt hash.

*Health trends*

- Health trends are a 60 s linear fit, labelled PREDICTION, with an estimated time to the nominal bound.

**Tests and outcomes (executed 2026-12-05)**

- `test_tr_safety_controller.py`: 5/5 PASS.
- `release11.spec.ts`: 4/4 PASS.
- Full backend suite: 119/119.
- Full E2E suite: 28/28.
- Headless smoke run:
  - all 8 condition kinds exercised reached OBSERVED;
  - all 6 new advisory categories fired with a CONFIRMED independent check.

**Screenshots (`documentation/screenshots/`)**

- `60-01` … `60-09`: the nine new windows;
- `61-safety-controller-preview`;
- `62-safety-controller-active`;
- `63-advisory-option-review`.

**Limitations:** KL-26, KL-27, KL-29, KL-37, KL-38.

**Remaining work**

- No screen-reader testing (KL-33).
- Safety options are rule text and are not tailored to context.

## Phase 5 report — workbenches

**Files changed**

- `research/fusion.py` (1.1.0);
- `routers/research.py`;
- `services/research_jobs.py`;
- `routers/terrain.py` (`route-safety`);
- `services/catalogue.py`;
- `pages/Research.tsx`;
- `tests/test_tr_workbench.py` (new);
- `tests/test_vv_models.py` (rollback);
- `frontend/scripts/measure_terrain_latency.mjs` (new);
- `scripts/rtm_release11.py` (new).

**Features**

*Fusion workbench*

- Two new methods:
  - covariance intersection;
  - conservative fallback, which uses the more conservative input and states why.
- A time-alignment check: cross-correlation of detrended levels, giving PASS / FAIL / UNKNOWN.
- A clock-skew input (−50…50 samples).
- Inverse-variance weighting, mean and Kalman return NO_RESULT instead of a number when the inputs are misaligned.
- Every result records `branch_used` and `branch_reason`.

*Route safety*

- Route clearance review over the fictional terrain worlds.
- Per leg it reports:
  - the lowest conservative clearance, widened by position uncertainty;
  - the fictional restricted and high-terrain areas crossed;
  - an assessment of CLEAR, REVIEW or CAUTION, with limitations.

*Other workbench extensions*

- Sensor Catalogue entries NV-01/02/05/06/07 updated to the release 1.1 synthetic sources.
- QIO runs report measured peak memory.
- Model rollback is governed and audited.

**Tests and outcomes (executed)**

- `test_tr_workbench.py`: 6/6 PASS. The fusion API test generates its own dataset, so it no longer skips.
- Model rollback test: PASS.
- E2E route clearance: PASS (CAUTION at 1500 m).
- Latency under a defined load:
  - end-to-end p95 31.5 ms, WITHIN the 40 ms laboratory budget;
  - one host, four clients (KL-35).
- Container `prism-lab:1.1.0` built and run against a fresh database:
  - migrations to `0003`;
  - preflight PASS;
  - version 1.1.0.

**Screenshots:** `64-route-safety-caution`.

**Limitations:** KL-28 (scalar CI degenerate), KL-35, KL-36.

**Remaining work**

- Compose stack and offline bundle were not re-run for 1.1.
- AWS was not run (KL-30).

## Safety confirmation (phases 4 and 5)

Phases 4 and 5 add no combat capability. Specifically, they add none of the following:

- targeting or tracking for engagement;
- weapons or interception;
- fire control;
- adversaries or swarms;
- tactical route optimisation;
- real-world locations.

The traffic shown is neutral civil traffic, used only for awareness.

Safety options are pilot-reviewed text. They never command the aircraft and never concern other aircraft.

Route review uses only:

- fictional terrain;
- fictional area notices;
- position uncertainty.

The automated prohibited-concept scan (TR-24) passed on the final code.
