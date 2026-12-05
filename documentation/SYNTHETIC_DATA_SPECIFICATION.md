# Synthetic Data Specification

**Every value in PRISM-LAB is synthetic.** Nothing is a real aircraft recording, and nothing is
derived from classified, restricted or operational data. Synthetic values are labelled
`SIMULATED_OBSERVATION`, values computed from several sources `DERIVED`, model outputs
`ESTIMATED` or `PREDICTED`; these labels travel with the value in the API, the UI, recordings,
datasets and evidence packages.

## Runtime sources

The live simulation exposes **56 registered synthetic sources** (`backend/app/simulation/sources.py`):

| Family | Count | Examples |
|---|---|---|
| air-data | 7 | ADC-1/2 indicated airspeed (kt), pressure altitude (ft), vertical speed, Mach |
| attitude | 6 | AHRS-1/2 pitch, roll, heading (°) |
| engine | 10 | ENG-1/2 N1 (%), EGT (°C), oil pressure (kPa), vibration (mm/s), fuel flow |
| fuel | 5 | tank L/C/R quantity (kg), flow |
| hydraulic | 6 | HYD-A/B pressure P1/P2 (MPa), quantity |
| electrical | 5 | generator 1/2, DC bus voltage (V) |
| structural | 2 | strain gauges |
| environment | 4 | outside air temperature, static pressure, visibility, precipitation |
| computing | 3 | laboratory node load, memory, latency |
| lab-fixture | 8 | laboratory temperature, pressure, health, vibration, scalar, event channels |

Each source declares: id, display name, node, rate (Hz), unit, noise σ, plausible range,
redundancy group and conflict tolerance, calibration reference, payload size, coordinate frame and
a description of how it is derived from GRAM-1 truth. Records carry `observation_id`,
`sequence_number`, `measurement_time`, `received_at`, `unit`, `calibration_reference` and an
HMAC-SHA384 node tag.

### Validation (FDD §23)

Checks in order — the first failing check decides rejection; later checks add flags:

| # | Check | Outcome |
|---|---|---|
| 1 | schema (required fields, finite numeric value, known source) | INVALID (`SCHEMA_*`) |
| 2 | node authentication tag | INVALID (`SIGNATURE_INVALID`) |
| 3 | duplicate sequence | rejected (`DUPLICATE_SEQUENCE`) |
| 4 | plausible range | INVALID (`RANGE`) |
| 5 | ordering | DEGRADED + `OUT_OF_ORDER` (not used as latest) |
| 6 | calibration reference | UNCALIBRATED |
| 7 | freshness | STALE |
| — | cross-source consistency within the redundancy group | CONFLICTING |
| — | no record within the expected interval | MISSING (never zero-filled) |

### Laboratory fault tests (14)

| ID | Name | Target |
|---|---|---|
| FT-AVAIL-01 | Missing synthetic observations | source |
| FT-INTEG-01 | Invalid / corrupted test records | source |
| FT-TEMP-01 | Stale timestamps | source |
| FT-TEMP-02 | Delayed observations | source |
| FT-CONS-01 | Conflicting synthetic measurements | source |
| FT-ORDER-01 | Duplicate records | source |
| FT-ORDER-02 | Reordered records | source |
| FT-SEC-01 | Invalid laboratory signature | source |
| FT-CAL-01 | Invalid calibration metadata | source |
| FT-CONN-01 | Unavailable laboratory node | node |
| FT-SVC-01 | Laboratory service interruption | service (ecop / research / crypto) |
| FT-COMP-01 | Compute-resource pressure | compute |
| FT-MEM-01 | Memory pressure | compute |
| FT-STOR-01 | Recording destination unavailable | recording |

Intensity is set in 5 % steps, duration 1–60 s. Fault labels and planned faults are visible only to
roles with `truth.view`.

Controller-applied **subsystem conditions** change GRAM-1 truth (not the data path):
ENG2_OIL_PRESSURE_DECLINE, ENG1_EGT_RISE, ENG_VIBRATION_INCREASE, HYD_B_PRESSURE_LOSS,
ELEC_GEN2_OFFLINE, FUEL_LEAK_L, STRUCT_GAUGE_DRIFT.

## Validation of recorded run data

Live ingest validation checks each record on its own (schema, plausibility, freshness, ordering,
duplicates, signature, redundancy conflict). The **sensor-data validation** (Data Inspector → *Run
sensor data*; `POST /api/experiments/{id}/sensor-data/validate`) checks the recorded data *as a whole*
and answers two separate questions.

**Generation model and recording.** Every getter-based source produces
`value = truth + N(0, σ)` with σ declared in `sources.py`. The recorder writes each observation to
`observations.jsonl` and, separately, its reference truth, σ, fault labels and any sensor-level condition
to the restricted `truth.jsonl` (signed in the recording manifest like every other stream; readable only
with `truth.view`). The value is never altered by this; faults act on the record after sampling, so the
truth stays the truth.

**1 — Does the generator match its declared noise model?** For each of the 45 sources with a declared σ,
the errors `value − truth` (heading wrapped to ±180°) of **VALID, accepted records without fault labels**
are tested:

| Test | Statistic | Null hypothesis |
|---|---|---|
| Bias | z = mean / (σ/√n) | mean error = 0 |
| Variance | χ² = (n−1)s²/σ² (shown as s²/σ²) | variance = σ² |
| Normality | Kolmogorov–Smirnov on error/σ | error/σ ~ N(0,1) |
| Independence | lag-1 autocorrelation r₁, z = r₁√n | r₁ = 0 |

All tests are Bonferroni-corrected (per-test α = 0.01 / (4 × 45) ≈ 5.6 × 10⁻⁵), so a correct generator
fails *any* test with probability ≤ 1 %. Sources need ≥ 30 clean samples (else NOT_RUN). A source whose
truth lies within 4σ of its plausibility bound (ENV.PRECIP near 0 mm/h) is reported **NOT_APPLICABLE**:
out-of-range draws are rejected by the ingest validator, so its error distribution is truncated by design.

**2 — Is the data physically consistent?** These checks use **observations only** (no truth, no labels),
as an analyst would, so they can find anomalies that the live pipeline let through:

| Check | Method | Pass |
|---|---|---|
| 8 redundant pairs (ADC-1/2 IAS, ALT, VS; AHRS-1/2 pitch, roll, heading; HYD-A/B P1/P2) | time-aligned differences; mean against σ_pair = √(σa²+σb²); spread ratio | p ≥ α and spread 0.8–1.25 × σ_pair |
| Kinematics | 5-s windows: least-squares slope of ADC-1.ALT vs mean ADC-1.VS/60 | ≥ 95 % of windows within 3 combined standard errors |
| Fuel mass balance | residual = Σ tank quantity + ∫(FF1+FF2)dt; regression slope = unmetered loss rate | |slope| ≤ max(3 SE, 1 % of burn) |

Each failing check lists the hidden anomaly labels found on its inputs (explained vs **unexplained**).
The report also lists **anomaly signatures** per labelled fault: records affected, % flagged by live
validation, mean and RMS error in σ.

**Executed results** (`backend/tests/test_sensor_data.py`, release run):
* Clean DEMO run with a commanded climb and turn (~150 s, ~37 600 records): 44/44 sources PASS the noise
  model (ENV.PRECIP NOT_APPLICABLE); 10/10 physical checks PASS; fuel unmetered loss +35 ± 42 kg/h
  (zero within error).
* Same run with a **sub-tolerance** conflict (FT-CONS-01 at 30 % on HYD-A.P2, live-flagged 0 %, KL-12)
  and a fuel leak (FUEL_LEAK_L, intensity 0.6): generator still 44/44 PASS; HYD-A pair FAIL (z = −31,
  attributed to FT-CONS-01); fuel mass balance FAIL with unmetered loss +1315 ± 42 kg/h, matching the
  injected 1296 kg/h within error (attributed to FUEL_LEAK_L); kinematics PASS.

This validates the **synthetic generator and pipeline** against their own declared models. It is not
evidence about any real sensor or aircraft (KL-01, KL-24).

## Dataset families

Generated by `backend/app/synthetic/fixtures.py` (generator 1.1.0, schema 1.0):

| Family | Format | Rate | Record | Content |
|---|---|---|---|---|
| LAB-TEMP | fixed binary `<4sIqdHBBI` | 1 Hz | 32 B | static object at 22.0 °C, σ 0.2 °C |
| LAB-PRESS | fixed binary | 5 Hz | 32 B | 101.3 + 0.8 sin(t/30) + N(0, 0.5) kPa |
| LAB-HEALTH | fixed binary `<4sIqHBB8f8xI` | 2 Hz | 64 B | status word + 8 float32 channels |
| LAB-VIB | NumPy `.npy` (N × 128 float32) | 10 Hz | 512 B | 1.2 sin(…) + N(0, 0.1) mm/s |
| LAB-IMG | PNG sequence 64 × 64 uint8 | 2 Hz | 4096 B | procedural checkerboard + gradient targets |
| LAB-EVENT | fixed binary `<4sIqHBB96s8xI` | 1 Hz | 128 B | Poisson test events, ASCII text |
| LAB-SCALAR | fixed binary | 10 Hz | 32 B | 5.0 + N(0, 0.05) |
| LAB-TEMP-PAIR | Parquet | 1 Hz | — | two benign sensors of one object (fusion workbench), optional correlation and bias |
| GRAM1-TELEMETRY | CSV + Parquet | 1 Hz | — | headless GRAM-1 run: 16 declared-unit columns |

Binary records end in a CRC-32; every file has a SHA-384 in the manifest. Optional
`missing_rate` and `invalid_rate` (0–0.5) deliberately remove or corrupt records; the indices are
declared in the manifest so validation can be checked against them.

### Manifest (`manifest.json`)

`fixture_family, name, description, category, schema_version, generator_version, seed, duration_s,
missing_rate, invalid_rate, sampling, format, record_count, record_bytes, expected_payload_bytes,
actual_file_bytes, size_difference_bytes, unit_dictionary, value_domain, noise_model,
missing_value_policy, declared_missing, declared_invalid, params, files[{name, bytes, sha384}],
reference_location, licence, allowed_use, limitations, classification: "SYNTHETIC", synthetic: true, preview`.

Missing-value policy: *missing samples are absent from the payload (gap in `sample_index`) or null in
columnar formats; never zero-filled.*

## Generating and loading datasets

**Standalone, reproducible (no database):**

```bash
python scripts/generate_datasets.py --list
python scripts/generate_datasets.py --all --seed 1 --duration 60          # -> synthetic-data/output/
python scripts/generate_datasets.py --family LAB-TEMP --seed 7 --duration 120 --missing 0.02 --invalid 0.01
python scripts/generate_datasets.py --all --verify                         # generates twice, compares every SHA-384
```

The same (family, seed, duration, rates, generator version) always yields byte-identical files.
`--verify` was run for all 9 families for this release: REPRODUCIBILITY PASS.

**Inside the platform (registered, validated, reviewable):** Synthetic Data Lab → *Generate*
(or `POST /api/data/datasets {family, seed, duration_s, missing_rate, invalid_rate}`), then
*Validate* (`/validate` — checks record count, CRC, schema, declared missing/invalid detection,
hashes), *Statistics*, *Manifest*, reviewer *Decision* (`approved` / `rejected`), and *Export*
(ZIP with manifest). Only a dataset whose validation passed can be approved, and only approved
datasets can be exported. Model training uses separately reviewed *training datasets* (see AI_MODEL_GOVERNANCE).

## Catalogue

The Sensor Catalogue lists **91 items in 35 provisional categories** with a support status:
generic synthetic representation available (10 categories), reference only (11), planned (8),
requires authorised aircraft-specific information (4), unsupported (2). The 35 category names were
**reconstructed from the group counts in the FDD** because the original §4 inventory was not
supplied (see Known Limitations). Items marked "requires authorised aircraft-specific information"
are deliberately not modelled.

## Storage estimation

The storage calculator (`POST /api/system/storage-calculator`) computes payload, overhead and
retention-adjusted totals from record size × rate × sources × duration using decimal units
(1 MB = 10⁶ bytes); reference rows come from the dataset families above.
