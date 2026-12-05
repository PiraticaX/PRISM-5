# AI Model Governance

PRISM-LAB contains one governed research model family, **HEALTH-ANOMALY** — a synthetic subsystem
health-anomaly indicator for GRAM-1 engine, hydraulic and electrical observations. It is
non-operational and used to demonstrate model governance. No external AI service is used anywhere;
the E-COP assistant is deterministic (not a model).

## Models

| Model | Type | Status at install |
|---|---|---|
| threshold-rule | baseline: outside the GRAM-1 laboratory reference range | reference |
| logistic-regression | L2-regularised, full-batch gradient descent (NumPy) | candidate architecture |
| gaussian-nb | Gaussian naive Bayes (NumPy) | candidate architecture |

Training is deterministic given the seed. Labels come from simulator **truth** (controller-applied
subsystem conditions) and exist only in the restricted research environment. A sample is positive
once a relevant condition has been active for the label onset time; samples inside that onset
window are excluded as ambiguous (documented label policy).

## Controlled improvement loop

```mermaid
stateDiagram-v2
  [*] --> TrainingDataset: build (generator or recorded experiments)
  TrainingDataset --> Accepted: reviewer accepts (no unresolved quality issues)
  TrainingDataset --> Rejected
  Accepted --> candidate: register candidate (architecture, seed)
  candidate --> evaluated: evaluate on an independent evaluation dataset
  evaluated --> approval_requested: request approval (findings)
  approval_requested --> approved: reviewer (not the creator)
  approval_requested --> rejected
  approved --> active: activate (integrity check; applies to experiments initialised afterwards)
  active --> approved: deactivate (rules only) or activate another approved version (rollback)
```

Controls enforced in `services/models_registry.py`:

| Control | Enforcement |
|---|---|
| Accepted data only | training requires an *accepted* training dataset (`DATASET_NOT_ACCEPTED`) |
| Dataset integrity | file SHA-384 must match its manifest (`DATASET_INTEGRITY`) |
| Independent evaluation | evaluation dataset must be registered for evaluation and differ from the training set (`NOT_INDEPENDENT`) |
| Evaluation gate | recall ≥ 0.80, false-positive rate ≤ 0.10, expected calibration error ≤ 0.15; result and reasons stored with the evaluation |
| Separation of duties | the creator of a version cannot approve it (`SEPARATION_OF_DUTIES`) |
| Evidence-linked approval | approval requires an evaluation linked to the exact version (`NO_EVALUATION`) |
| No unapproved activation | activation of a non-approved version is blocked and audited (`NOT_APPROVED`; VV-014) |
| Artifact integrity | model artifact hash verified before load and activation (`MODEL_ARTIFACT_INTEGRITY`) |
| No self-modification | there is no online learning; models never change while running; every transition is a human action recorded in `approval_records` and the audit trail |

Evaluation records metrics (accuracy, precision, recall, F1, FPR, calibration error, reliability
bins, coverage), the confusion matrix, undefined metrics (reported, never set to 0) and the
environment (Python, NumPy, machine, evaluation dataset hash). VV-013 verifies the evaluation is
linked to the exact version and dataset.

## Use in the cockpit

An active approved model may raise HEALTH_MODEL_INDICATION advisories. They are labelled as model
indications, carry the model version, and are independently checked against raw observations like
every other advisory. Without an active model, advisories are rules only (startup check PF-09
reports which).
