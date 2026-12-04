"""AI/ML model governance: registry, controlled improvement loop, approval and activation (FDD §26–28).

No step promotes a model automatically. Activation requires status 'approved', which only a
reviewer can set; every transition is audited and recorded in approval_records.
"""
from __future__ import annotations

import io
import json
import platform
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..errors import ApiError
from ..models import (ApprovalRecord, DataArtifact, Experiment, ModelEvaluation, ModelRegistry, ModelVersion, TrainingDataset,
                      new_id, utcnow)
from ..research import health_model as hm
from ..simulation.recorder import sha384_file
from . import crypto

MODEL_ID = "HEALTH-ANOMALY"
EVAL_GATE = {"min_recall": 0.80, "max_false_positive_rate": 0.10, "max_calibration_error": 0.15}


def bootstrap(db: Session) -> None:
    if db.get(ModelRegistry, MODEL_ID) is None:
        db.add(ModelRegistry(id=MODEL_ID, name="Synthetic subsystem health-anomaly research model",
                             purpose="Indicate anomalous patterns in synthetic GRAM-1 engine, hydraulic and electrical observations.",
                             intended_use="Non-operational laboratory research and demonstration of model governance only.",
                             limitations="Trained and evaluated exclusively on synthetic data from the fictional GRAM-1 model. "
                                         "No validity for any real aircraft. Probability outputs are research scores."))
        db.flush()
    if db.get(ModelVersion, f"{MODEL_ID}:1.0.0") is None:
        m = hm.ThresholdRuleModel()
        art = _store_model(db, m, "1.0.0")
        db.add(ModelVersion(id=f"{MODEL_ID}:1.0.0", model_id=MODEL_ID, version="1.0.0", architecture=m.architecture,
                            parameter_count=m.parameter_count, training_config={"note": "rule-based; no training"},
                            artifact_id=art.id, artifact_sha384=art.sha384, runtime_requirements="NumPy >= 2; CPU only",
                            status="candidate", created_by="system"))
    db.commit()


def _store_model(db: Session, m: hm.BaseModel, version: str) -> DataArtifact:
    d = m.to_dict()
    blob = crypto.canonical_json(d)
    p = settings.models_dir / f"{MODEL_ID}-{version}.json"
    p.write_bytes(blob)
    art = DataArtifact(id=new_id("ART"), name=f"{MODEL_ID} {version}", kind="model", file_type="json",
                       relative_path=str(p.relative_to(settings.storage_dir)), size_bytes=len(blob), sha384=crypto.sha384(blob),
                       producer="model-registry", retention_class="model-approved-and-history", meta={"architecture": d["type"]})
    db.add(art)
    db.flush()
    return art


def _load_model(db: Session, mv: ModelVersion) -> hm.BaseModel:
    art = db.get(DataArtifact, mv.artifact_id)
    p = settings.storage_dir / art.relative_path
    blob = p.read_bytes()
    if crypto.sha384(blob) != mv.artifact_sha384:
        raise ApiError(409, "MODEL_ARTIFACT_INTEGRITY", f"Artifact hash mismatch for {mv.id}; model will not be loaded.")
    m = hm.from_dict(json.loads(blob))
    m.model_id, m.version = mv.model_id, mv.version
    ev = db.query(ModelEvaluation).filter(ModelEvaluation.model_version_id == mv.id).order_by(ModelEvaluation.executed_at.desc()).first()
    m.metrics = ev.metrics if ev else {}
    return m


def load_active_health_model(db: Session):
    mv = db.query(ModelVersion).filter(ModelVersion.model_id == MODEL_ID, ModelVersion.is_active.is_(True)).one_or_none()
    if mv is None or mv.status != "approved":
        return None
    try:
        return _load_model(db, mv)
    except ApiError:
        return None


def active_model_versions(db: Session) -> dict[str, str]:
    mv = db.query(ModelVersion).filter(ModelVersion.model_id == MODEL_ID, ModelVersion.is_active.is_(True)).one_or_none()
    return {"health_model": f"{mv.id}" if mv and mv.status == "approved" else "none-active"}


def _approval(db: Session, p, subject_type: str, subject_id: str, decision: str, reason: str) -> None:
    db.add(ApprovalRecord(id=new_id("APR"), subject_type=subject_type, subject_id=subject_id, decision=decision, reason=reason,
                          actor_id=p.id, actor_role=p.role))


# ------------------------------------------------------------------ training datasets
def build_training_dataset(db: Session, p, source: str, seed: int, episodes: int = 24, experiment_ids: list[str] | None = None,
                           purpose: str = "training") -> TrainingDataset:
    """Step 1-3 of the controlled improvement loop: collect eligible observations, quality-review, version."""
    if source == "generator":
        data = hm.generate_labelled_dataset(seed, episodes=episodes)
        refs = [{"generator": "health_model.generate_labelled_dataset", "version": hm.GENERATOR_VERSION, "seed": seed, "episodes": episodes}]
    elif source == "recordings":
        data = _from_recordings(db, experiment_ids or [])
        refs = [{"experiment_id": x} for x in (experiment_ids or [])]
    else:
        raise ApiError(422, "INVALID_ARGUMENT", "source must be 'generator' or 'recordings'")
    X, y = data["X"], data["y"]
    if len(y) == 0:
        raise ApiError(422, "INSUFFICIENT_EVIDENCE", "No eligible labelled observations were found.")
    quality = {"records": int(len(y)), "positives": int(y.sum()), "negatives": int(len(y) - y.sum()),
               "non_finite_values": int((~np.isfinite(X)).sum()), "feature_ranges": {f: [float(X[:, i].min()), float(X[:, i].max())]
                                                                                    for i, f in enumerate(data["feature_names"])},
               "class_balance": float(y.mean()), "label_policy": data.get("label_policy"),
               "eligibility": data.get("eligibility", "all generated samples (synthetic generator)"),
               "conditions": {k: data["kinds"].count(k) for k in sorted(set(data["kinds"]))}}
    issues = []
    if quality["non_finite_values"]:
        issues.append("non-finite feature values present")
    if quality["positives"] < 20 or quality["negatives"] < 20:
        issues.append("fewer than 20 samples in a class")
    quality["issues"] = issues
    did = new_id("TDS")
    table = pa.table({**{f: X[:, i] for i, f in enumerate(data["feature_names"])}, "label": y, "condition": data["kinds"],
                      "episode": data.get("episodes", [0] * len(y))})
    path = settings.datasets_dir / f"{did}.parquet"
    pq.write_table(table, path)
    sha = sha384_file(path)
    art = DataArtifact(id=new_id("ART"), name=f"Training dataset {did}", kind="dataset", file_type="parquet",
                       relative_path=str(path.relative_to(settings.storage_dir)), size_bytes=path.stat().st_size, sha384=sha,
                       producer="model-registry", meta={"purpose": purpose})
    db.add(art)
    db.flush()
    td = TrainingDataset(id=did, model_id=MODEL_ID, purpose=purpose, source_description=source, source_refs=refs,
                         record_count=int(len(y)), positive_count=int(y.sum()), feature_names=data["feature_names"],
                         quality_report=quality, review_status="pending" if not issues else "rejected", artifact_id=art.id,
                         sha384=sha, seed=seed, created_by=p.id)
    db.add(td)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.dataset_created", resource_type="training_dataset", resource_id=did,
                 correlation_id=p.correlation_id, evidence_reference=sha[:48], detail={"records": len(y), "issues": issues}, commit=False)
    db.commit()
    return td


def _from_recordings(db: Session, exp_ids: list[str]) -> dict[str, Any]:
    """Eligible observations: frames whose 13 health features are all VALID; labels from recorded controller truth."""
    X, y, kinds, eps = [], [], [], []
    for i, eid in enumerate(exp_ids):
        e = db.get(Experiment, eid)
        if e is None or e.status not in ("COMPLETED", "ARCHIVED"):
            continue
        path = settings.recordings_dir / eid / "frames.jsonl"
        if not path.exists():
            continue
        last_t = -1.0
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                fr = json.loads(line)
                if fr.get("state") != "RUNNING" or fr["sim_time_s"] - last_t < 1.0:
                    continue
                subs = fr["subsystems"]
                vals = []
                for sid in hm.HEALTH_FEATURES:
                    s = subs.get(sid) or {}
                    if s.get("validity") != "VALID" or s.get("value") is None:
                        vals = None
                        break
                    vals.append(float(s["value"]))
                if vals is None:
                    continue
                last_t = fr["sim_time_s"]
                conds = [c for c in fr["controller"]["truth"]["conditions"] if c["active"] and c["kind"] in hm.HEALTH_CONDITIONS]
                if conds and fr["sim_time_s"] - conds[0]["start_s"] < hm.LABEL_ONSET_S:
                    continue
                X.append(vals)
                y.append(1 if conds else 0)
                kinds.append(conds[0]["kind"] if conds else "NONE")
                eps.append(i)
    return {"X": np.array(X).reshape(-1, len(hm.HEALTH_FEATURES)), "y": np.array(y, dtype=np.int64), "kinds": kinds, "episodes": eps,
            "feature_names": hm.HEALTH_FEATURES, "label_policy": f"positive if relevant recorded condition active >= {hm.LABEL_ONSET_S} s",
            "eligibility": "RUNNING frames at >= 1 s spacing whose 13 health features are all VALID"}


def review_dataset(db: Session, p, did: str, decision: str, reason: str) -> TrainingDataset:
    td = db.get(TrainingDataset, did)
    if td is None:
        raise ApiError(404, "NOT_FOUND", "Training dataset not found.")
    if decision not in ("accepted", "rejected"):
        raise ApiError(422, "INVALID_ARGUMENT", "decision must be accepted or rejected")
    if td.quality_report.get("issues") and decision == "accepted":
        raise ApiError(409, "QUALITY_ISSUES", "Dataset has unresolved quality issues and cannot be accepted.", td.quality_report["issues"])
    td.review_status = decision
    _approval(db, p, "training_dataset", did, decision, reason)
    audit.record(db, actor_id=p.id, actor_role=p.role, action=f"model.dataset_{decision}", resource_type="training_dataset",
                 resource_id=did, correlation_id=p.correlation_id, detail={"reason": reason}, commit=False)
    db.commit()
    return td


def _load_td(db: Session, did: str) -> tuple[TrainingDataset, np.ndarray, np.ndarray, list[str]]:
    td = db.get(TrainingDataset, did)
    if td is None:
        raise ApiError(404, "NOT_FOUND", f"Dataset {did} not found.")
    art = db.get(DataArtifact, td.artifact_id)
    path = settings.storage_dir / art.relative_path
    if sha384_file(path) != td.sha384:
        raise ApiError(409, "DATASET_INTEGRITY", "Dataset file hash does not match its manifest.")
    t = pq.read_table(path).to_pydict()
    X = np.column_stack([t[f] for f in td.feature_names])
    return td, X, np.array(t["label"]), list(t["condition"])


def register_candidate(db: Session, p, architecture: str, training_dataset_id: str, seed: int = 0) -> ModelVersion:
    td, X, y, _ = _load_td(db, training_dataset_id)
    if td.review_status != "accepted":
        raise ApiError(409, "DATASET_NOT_ACCEPTED", "Training dataset must be reviewed and accepted before training.")
    if architecture == "logistic-regression":
        m = hm.LogisticRegressionModel().fit(X, y, seed=seed)
    elif architecture == "gaussian-nb":
        m = hm.GaussianNBModel().fit(X, y, seed=seed)
    else:
        raise ApiError(422, "UNSUPPORTED_ARCHITECTURE", "architecture must be logistic-regression or gaussian-nb")
    existing = [v.version for v in db.query(ModelVersion).filter(ModelVersion.model_id == MODEL_ID).all()]
    major, minor = 1, max([int(v.split(".")[1]) for v in existing] + [0]) + 1
    version = f"{major}.{minor}.0"
    art = _store_model(db, m, version)
    active = db.query(ModelVersion).filter(ModelVersion.model_id == MODEL_ID, ModelVersion.is_active.is_(True)).one_or_none()
    mv = ModelVersion(id=f"{MODEL_ID}:{version}", model_id=MODEL_ID, version=version, architecture=m.architecture,
                      parameter_count=m.parameter_count, training_dataset_id=td.id,
                      training_config={"architecture": architecture, "seed": seed, **({k: v for k, v in getattr(m, 'cfg', {}).items() if k != 'loss_curve'}),
                                       "loss_curve": getattr(m, "cfg", {}).get("loss_curve")},
                      artifact_id=art.id, artifact_sha384=art.sha384, runtime_requirements="NumPy >= 2; CPU only",
                      status="candidate", created_by=p.id, parent_version_id=active.id if active else None)
    db.add(mv)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.candidate_registered", resource_type="model_version", resource_id=mv.id,
                 correlation_id=p.correlation_id, evidence_reference=art.sha384[:48], detail={"training_dataset": td.id}, commit=False)
    db.commit()
    return mv


def evaluate_version(db: Session, p, version_id: str, evaluation_dataset_id: str) -> ModelEvaluation:
    mv = db.get(ModelVersion, version_id)
    if mv is None:
        raise ApiError(404, "NOT_FOUND", "Model version not found.")
    td, X, y, kinds = _load_td(db, evaluation_dataset_id)
    if td.purpose != "evaluation":
        raise ApiError(409, "NOT_INDEPENDENT", "Evaluation requires a dataset registered for evaluation (independent of training).")
    if mv.training_dataset_id == td.id:
        raise ApiError(409, "NOT_INDEPENDENT", "Evaluation dataset must differ from the training dataset.")
    m = _load_model(db, mv)
    r = hm.evaluate(m, X, y, kinds)
    met = r["metrics"]
    gate_fail = []
    if met["recall"] is None or met["recall"] < EVAL_GATE["min_recall"]:
        gate_fail.append(f"recall {met['recall']} < {EVAL_GATE['min_recall']}")
    if met["false_positive_rate"] is None or met["false_positive_rate"] > EVAL_GATE["max_false_positive_rate"]:
        gate_fail.append(f"FPR {met['false_positive_rate']} > {EVAL_GATE['max_false_positive_rate']}")
    if met["calibration_error"] > EVAL_GATE["max_calibration_error"]:
        gate_fail.append(f"ECE {met['calibration_error']} > {EVAL_GATE['max_calibration_error']}")
    ev = ModelEvaluation(id=new_id("EVAL"), model_version_id=mv.id, evaluation_dataset_id=td.id, metrics=met,
                         confusion={**r["confusion"], "reliability": r["reliability"], "coverage": r["coverage"]},
                         undefined_metrics=r["undefined_metrics"],
                         environment={"python": platform.python_version(), "numpy": np.__version__, "machine": platform.machine(),
                                      "processor": platform.processor() or "unknown", "evaluation_dataset_sha384": td.sha384},
                         executed_by=p.id, passed_gate=not gate_fail, gate_detail="; ".join(gate_fail) or "all laboratory gates met")
    db.add(ev)
    if mv.status in ("candidate", "evaluated"):
        mv.status = "evaluated"
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.evaluated", resource_type="model_version", resource_id=mv.id,
                 correlation_id=p.correlation_id, detail={"evaluation_id": ev.id, "gate_passed": not gate_fail, "f1": met["f1"]}, commit=False)
    db.commit()
    return ev


def request_approval(db: Session, p, version_id: str, findings: str) -> ModelVersion:
    mv = db.get(ModelVersion, version_id)
    if mv is None:
        raise ApiError(404, "NOT_FOUND", "Model version not found.")
    if mv.status != "evaluated":
        raise ApiError(409, "ILLEGAL_TRANSITION", f"Approval can be requested only for evaluated versions (status {mv.status}).")
    mv.status = "approval_requested"
    mv.findings = findings
    _approval(db, p, "model_version", mv.id, "requested", findings)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.approval_requested", resource_type="model_version", resource_id=mv.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return mv


def decide(db: Session, p, version_id: str, decision: str, reason: str) -> ModelVersion:
    mv = db.get(ModelVersion, version_id)
    if mv is None:
        raise ApiError(404, "NOT_FOUND", "Model version not found.")
    if decision not in ("approved", "rejected"):
        raise ApiError(422, "INVALID_ARGUMENT", "decision must be approved or rejected")
    if mv.status != "approval_requested":
        raise ApiError(409, "ILLEGAL_TRANSITION", f"Only versions awaiting approval can be decided (status {mv.status}).")
    if mv.created_by == p.id:
        raise ApiError(409, "SEPARATION_OF_DUTIES", "The creator of a model version cannot approve it.")
    if decision == "approved":
        evs = db.query(ModelEvaluation).filter(ModelEvaluation.model_version_id == mv.id).all()
        if not evs:
            raise ApiError(409, "NO_EVALUATION", "No evaluation is linked to this exact version.")
    mv.status = decision
    _approval(db, p, "model_version", mv.id, decision, reason)
    audit.record(db, actor_id=p.id, actor_role=p.role, action=f"model.{decision}", resource_type="model_version", resource_id=mv.id,
                 correlation_id=p.correlation_id, detail={"reason": reason}, commit=False)
    db.commit()
    return mv


def activate(db: Session, p, version_id: str, rollback: bool = False) -> ModelVersion:
    mv = db.get(ModelVersion, version_id)
    if mv is None:
        raise ApiError(404, "NOT_FOUND", "Model version not found.")
    if mv.status != "approved":
        audit.record(db, actor_id=p.id, actor_role=p.role, action="model.activate", resource_type="model_version", resource_id=mv.id,
                     outcome="denied", reason_code="NOT_APPROVED", correlation_id=p.correlation_id)
        raise ApiError(409, "NOT_APPROVED", f"Activation blocked: version {mv.id} is '{mv.status}', not approved.")
    _load_model(db, mv)  # integrity check before activation
    for other in db.query(ModelVersion).filter(ModelVersion.model_id == mv.model_id, ModelVersion.is_active.is_(True)).all():
        other.is_active = False
        other.deployment_history = other.deployment_history + [{"at": utcnow().isoformat(), "event": "deactivated", "by": p.id}]
    mv.is_active = True
    mv.deployment_history = mv.deployment_history + [{"at": utcnow().isoformat(), "event": "rollback-activated" if rollback else "activated", "by": p.id}]
    reg = db.get(ModelRegistry, mv.model_id)
    reg.active_version_id = mv.id
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.rollback" if rollback else "model.activated", resource_type="model_version",
                 resource_id=mv.id, correlation_id=p.correlation_id, detail={"note": "applies to experiments initialised after activation"}, commit=False)
    db.commit()
    return mv


def deactivate(db: Session, p) -> None:
    for other in db.query(ModelVersion).filter(ModelVersion.model_id == MODEL_ID, ModelVersion.is_active.is_(True)).all():
        other.is_active = False
        other.deployment_history = other.deployment_history + [{"at": utcnow().isoformat(), "event": "deactivated", "by": p.id}]
    reg = db.get(ModelRegistry, MODEL_ID)
    reg.active_version_id = None
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.deactivated", resource_type="model_registry", resource_id=MODEL_ID,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()


def archive(db: Session, p, version_id: str) -> ModelVersion:
    mv = db.get(ModelVersion, version_id)
    if mv is None:
        raise ApiError(404, "NOT_FOUND", "Model version not found.")
    if mv.is_active:
        raise ApiError(409, "ACTIVE_VERSION", "Deactivate or roll back before archiving the active version.")
    mv.status = "archived"
    audit.record(db, actor_id=p.id, actor_role=p.role, action="model.archived", resource_type="model_version", resource_id=mv.id,
                 correlation_id=p.correlation_id, commit=False)
    db.commit()
    return mv
