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

## Verification limitations

| ID | Limitation |
|---|---|
| KL-30 | **AWS Terraform was not executed** (`validate`/`plan`/`apply` NOT RUN): the build environment's tool policy did not allow running the downloaded Terraform binary, and no AWS account was used. HCL syntax was parsed only. |
| KL-31 | Docker image build, compose stack and offline install **were executed** in the build environment (with a proxy CA and host networking for the image build); they were not tested on a separate physical air-gapped host. |
| KL-32 | AWS KMS support for ML-DSA/ML-KEM was **not verified** and is not relied upon. |
| KL-33 | E2E tests ran in headless Chromium only (no Firefox/WebKit, no screen-reader testing). Accessibility checks are automated (names, glyph+text, contrast, keyboard) and not a full WCAG audit. |
| KL-34 | Performance figures are measured on the 4-core build container and will differ on other hosts. |
