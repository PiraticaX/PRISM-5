# Known Limitations Register

Every item below is a known, accepted limitation of release 1.0.0. Items are referenced from the
Requirements Traceability Matrix. None is hidden in the UI: where relevant the UI shows the
corresponding status (UNSUPPORTED, NOT_RUN, EPHEMERAL, infeasible, …).

## Scope and claims

| ID | Limitation |
|---|---|
| KL-01 | All data is synthetic. GRAM-1 is a fictional generic model; no result is evidence about any real aircraft, and nothing is a real aircraft recording. |
| KL-02 | Not certified, not accredited, not approved by DRDO or any defence or aviation authority; no claim of operational readiness or tactical effectiveness. |
| KL-03 | No quantum hardware is used; quantum-inspired methods run on CPU; **no quantum advantage is claimed** or demonstrated. |
| KL-04 | Cryptographic test results show laboratory behaviour only and do not establish accreditation of any module. |
| KL-05 | The AWS profile is a demonstration configuration, **not an approved defence deployment**. |

## Functional limitations

| ID | Limitation | Effect / mitigation |
|---|---|---|
| KL-10 | **ML-KEM-512 is unsupported**: pyca/cryptography 50.0.1 does not expose it. | Listed as unsupported; requests rejected `UNSUPPORTED_ALGORITHM` (PQC-T10). ML-KEM-768/1024 are supported. |
| KL-11 | **The 35 Sensor Catalogue category names are reconstructed** from the group counts in the FDD; the original §4 inventory was not supplied. | Catalogue note states "provisional"; replace when the authoritative inventory is available. |
| KL-12 | **Sub-tolerance faults are undetectable by design**, e.g. FT-CONS-01 at 30 % intensity biases HYD-A.P2 by 1.05 MPa, below the 1.5 MPa conflict tolerance. | Fault results report affected vs detected records; this is the intended behaviour of a tolerance-based check. The offline *sensor-data validation* (redundant-pair test over the whole run) does detect it (z ≈ −31 in the release test). |
| KL-13 | **QUBO navigation** is frequently infeasible on larger graphs and is NOT_RUN above 160 QUBO variables. | Reported per run with explanation; classical methods give the optimum. |
| KL-14 | GRAM-1 simplifications: **throttle saturation** in strong climbs and a small **airspeed overshoot** after leg changes. | Documented model behaviour; does not affect validation research. |
| KL-15 | **Displayed vertical speed lags truth** briefly because instruments use validated, filtered observations. Visible in the observed-vs-truth table. | Intended (pilot sees observations, not truth); quantified in the controller view. |
| KL-16 | **Keystore is EPHEMERAL when `PRISM_KEYSTORE_KEY` is unset**: keys cannot be opened after restart and are retired. | PF-06 WARN, UI banner; set the key for persistent operation. |
| KL-17 | **Typography:** DIN 1451 is not freely licensed; **Barlow Semi Condensed** (OFL) is used as the DIN substitute. | Visual difference only. |
| KL-18 | E-COP is a deterministic intent/keyword engine; questions outside the approved intents receive an UNAVAILABLE / clarification answer rather than free-form text. | By design (no external AI, no hallucination). |
| KL-19 | Single-node runtime: experiment runtimes live in one process; a clean shutdown (SIGTERM) stops and finalises live runs (COMPLETED); after a crash or kill, the next start marks runs that were live FAILED with the reason shown. No horizontal scaling. | Run one instance; sticky sessions on the ALB. |
| KL-20 | Recordings are JSON Lines + binary blobs (Parquet is used for datasets, not for recordings). | Adequate at laboratory rates; convert for large-scale analysis. |
| KL-21 | No MFA or external identity provider; no password-history check. | Use on controlled networks. |
| KL-22 | No GPU acceleration; compute check reports GPU unavailable. | All workloads sized for CPU. |
| KL-23 | Health-anomaly models are simple (logistic regression, naive Bayes) trained on synthetic labels from simulator truth. | Governance demonstration, not a validated diagnostic. |
| KL-24 | **Sensor-data validation tests the synthetic generator against its own declared model** (Gaussian, independent, constant σ) and three physical relations (redundancy, altitude–vertical speed, fuel mass balance). Real sensor effects (scale-factor error, lag, quantisation, correlated noise) are not modelled, so passing says nothing about real sensors. ENV.PRECIP is NOT_APPLICABLE (truncated at 0). Physical checks need ≥ ~20–30 s of recorded data, else NOT_RUN. | Report states method, α and data type DERIVED; KL-01 applies. |
| KL-25 | **Flight commands drive a simple autopilot** (first-order loops, 25° bank, 12 m/s vertical-speed limit) of a point-mass model; there is no manual stick/throttle flying, no stall or overspeed modelling and no flight-envelope protection beyond the 1000–39000 ft / 150–420 kt command limits. | Laboratory exercise of the display and data pipeline, not a flight simulator. |
| KL-26 | **Release 1.1 terrain worlds are procedural and fictional.** Terrain contact is simplified: clearance is computed against a conservative envelope (maximum terrain within a position-uncertainty radius) of a gridded heightmap; there is no ground-collision dynamics, no obstacle-strike modelling and no real elevation data. | Every terrain product carries the FICTIONAL PROCEDURAL TERRAIN label; route-safety results list their limitations. |
| KL-27 | **Icing is a proxy**: ICING_PROXY_POSSIBLE fires on outside-air temperature −15…+2 °C with precipitation or low visibility. It is not an icing model and makes no accretion prediction. | Advisory explanation states the rule; evidence class DERIVED_FROM_OBSERVATIONS. |
| KL-28 | **Scalar covariance intersection is degenerate**: for two scalar estimates CI reduces to choosing the better estimate (ω ∈ {0, 1}); it only differs from that in the multi-dimensional case. Time alignment uses cross-correlation of detrended levels and returns UNKNOWN when the signal is too weak to estimate a lag (threshold 0.5). | Result records `branch_used` and `branch_reason`; misaligned inputs return NO_RESULT rather than a fused number. |
| KL-29 | **Scenarios created before release 1.1** (SCN-DEMO-01/02, SCN-TEST-01) have no GNSS/INS, radio-altimeter or RF-link sources, so their navigation, link and some terrain windows show UNAVAILABLE / NOT_APPLICABLE. The Scenario Safety Controller conditions for those sources then have nothing to act on and report NOT_OBSERVED after 30 s. | Use SCN-TERRAIN-01/02/03 for release-1.1 features. |
| KL-37 | **Health-trend projections** are 60 s linear fits labelled PREDICTION with a time-to-bound estimate; they do not model non-linear wear or sudden failures and are void once the trend changes. | Shown with assumptions and invalidation rule; never presented as measured. |
| KL-38 | **Safety options are fixed text per advisory rule**, reviewed by the pilot as CONSIDERED / NOT_APPLICABLE / DEFERRED. There is no execute action, no ranking and no optimisation; options never command the aircraft. | By design (human-in-the-loop, safety boundary). |

## Verification limitations

| ID | Limitation |
|---|---|
| KL-30 | **AWS Terraform was not executed** (`validate`/`plan`/`apply` NOT RUN): the build environment's tool policy did not allow running the downloaded Terraform binary, and no AWS account was used. HCL syntax was parsed only. |
| KL-31 | Docker image build, compose stack and offline install **were executed** in the build environment (with a proxy CA and host networking for the image build); they were not tested on a separate physical air-gapped host. |
| KL-32 | AWS KMS support for ML-DSA/ML-KEM was **not verified** and is not relied upon. |
| KL-33 | E2E tests ran in headless Chromium only (no Firefox/WebKit, no screen-reader testing). Accessibility checks are automated (names, glyph+text, contrast, keyboard) and not a full WCAG audit. |
| KL-34 | Performance figures are measured on the 4-core build container and will differ on other hosts. |
| KL-35 | **Release 1.1 latency** (`reports/latency_release11.json`) was measured with server and browser on one host, so transport excludes a real network; it is one run, not a capacity test. The 40 ms figure is a laboratory budget, not a performance claim. One snapshot API call took 297 ms (p95 30 ms). |
| KL-36 | Release 1.1 container re-verification ran the image against a fresh database on the build host (migrations to head, preflight PASS, role checks, route safety); the compose stack and offline bundle were not re-run for 1.1. AWS remains NOT RUN (KL-30). |
