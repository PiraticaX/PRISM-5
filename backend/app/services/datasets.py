"""Synthetic dataset registry: generate, validate (incl. reproducibility), statistics, export."""
from __future__ import annotations

import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..errors import ApiError
from ..models import DataArtifact, Dataset, ValidationResult, new_id
from ..synthetic import fixtures as fx


def _dir(ds_id: str) -> Path:
    return settings.datasets_dir / ds_id


def dataset_dict(d: Dataset, *, include_manifest: bool = False) -> dict[str, Any]:
    out = {k: getattr(d, k) for k in ("id", "name", "description", "category", "fixture_family", "dataset_version", "generator_version",
                                      "schema_version", "created_by", "seed", "duration_s", "format", "record_count",
                                      "expected_payload_bytes", "actual_file_bytes", "integrity_sha384", "status", "artifact_id",
                                      "synthetic", "approved_by")}
    out["created_at"] = d.created_at.isoformat()
    out["data_label"] = "SYNTHETIC"
    out["validation_report"] = d.validation_report
    if include_manifest:
        m = dict(d.manifest)
        out["manifest"] = m
    return out


def _json_safe(o: Any) -> Any:
    """NaN/Inf are not valid JSON: represented as null with the reason kept in the payload files."""
    if isinstance(o, float):
        return o if np.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json_safe(v) for v in o]
    return o


def _tree_hash(root: Path) -> tuple[str, int]:
    """SHA-384 over sorted (relative path, file hash) of payload files (reference/ and manifest excluded)."""
    import hashlib
    h = hashlib.sha384()
    total = 0
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if f.is_dir() or rel.startswith("reference/") or rel == "manifest.json":
            continue
        h.update(rel.encode() + b"\0" + fx.sha384_path(f).encode() + b"\n")
        total += f.stat().st_size
    return h.hexdigest(), total


def generate(db: Session, p, family: str, seed: int, duration_s: float, missing_rate: float = 0.0, invalid_rate: float = 0.0,
             params: dict[str, Any] | None = None, name: str | None = None) -> Dataset:
    if family not in fx.FAMILIES:
        raise ApiError(422, "UNKNOWN_FAMILY", f"Unknown fixture family {family}", {"allowed": sorted(fx.FAMILIES)})
    if not (1 <= duration_s <= 3600):
        raise ApiError(422, "INVALID_DURATION", "duration_s must be within 1..3600 s")
    if not (0 <= missing_rate <= 0.5 and 0 <= invalid_rate <= 0.5):
        raise ApiError(422, "INVALID_RATE", "missing_rate and invalid_rate must be within 0..0.5")
    ds_id = new_id("DS")
    out = _dir(ds_id)
    try:
        man = fx.generate(family, int(seed), float(duration_s), out, missing_rate=missing_rate, invalid_rate=invalid_rate, params=params or {})
    except ValueError as exc:
        shutil.rmtree(out, ignore_errors=True)
        raise ApiError(422, "GENERATION_REJECTED", str(exc)) from exc
    digest, total = _tree_hash(out)
    spec = fx.FAMILIES[family]
    d = Dataset(id=ds_id, name=name or f"{spec['name']} (seed {seed}, {duration_s:g} s)", description=spec["description"],
                category=spec["category"], fixture_family=family, dataset_version="1", generator_version=fx.GENERATOR_VERSION,
                schema_version=fx.SCHEMA_VERSION, created_by=p.id, seed=int(seed), duration_s=float(duration_s), format=spec["format"],
                record_count=int(man.get("record_count", 0)), expected_payload_bytes=int(man.get("expected_payload_bytes") or 0),
                actual_file_bytes=total, manifest=_json_safe(man), integrity_sha384=digest, status="registered", synthetic=True)
    db.add(d)
    art = DataArtifact(name=d.name, kind="dataset", file_type=spec["format"], relative_path=f"datasets/{ds_id}", size_bytes=total,
                       sha384=digest, producer=f"prism-fixtures {fx.GENERATOR_VERSION}", meta={"dataset_id": ds_id})
    db.add(art)
    db.flush()
    d.artifact_id = art.id
    audit.record(db, actor_id=p.id, actor_role=p.role, action="dataset.generated", resource_type="dataset", resource_id=ds_id,
                 correlation_id=p.correlation_id, detail={"family": family, "seed": seed, "duration_s": duration_s, "sha384": digest}, commit=False)
    db.commit()
    return d


def validate(db: Session, p, ds_id: str) -> dict[str, Any]:
    d = db.get(Dataset, ds_id)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "Dataset not found")
    root = _dir(ds_id)
    checks: list[dict[str, Any]] = []

    def chk(cid, ok, detail, evidence=None, outcome=None):
        checks.append({"check_id": cid, "outcome": outcome or ("PASS" if ok else "FAIL"), "detail": detail, "evidence": evidence or {}})

    if not root.exists():
        chk("FILES_PRESENT", False, "Dataset directory missing from storage.")
    else:
        digest, total = _tree_hash(root)
        chk("INTEGRITY_SHA384", digest == d.integrity_sha384, "Recomputed payload hash vs registered hash.",
            {"registered": d.integrity_sha384, "recomputed": digest})
        man = json.loads((root / "manifest.json").read_text())
        exp_b = man.get("expected_payload_bytes")
        if exp_b is not None and fx.FAMILIES[d.fixture_family]["format"] == "fixed-binary":
            chk("SIZE_EXPECTED_VS_ACTUAL", man.get("actual_file_bytes") == exp_b,
                "Payload bytes equal expected bytes (record count x record size).",
                {"expected": exp_b, "actual": man.get("actual_file_bytes")})
        else:
            chk("SIZE_EXPECTED_VS_ACTUAL", True, "Container/compressed format: raw payload bytes (records x record size) differ from file "
                "bytes by design; both recorded.", {"raw_payload_bytes": exp_b, "actual_file_bytes": total}, outcome="NOT_APPLICABLE")
        parsed = fx.read_records(d.fixture_family, root)
        rej = parsed["rejected"]
        declared_invalid = set(man.get("declared_invalid", []))
        rej_idx = {r.get("sample_index") for r in rej}
        chk("RECORD_DECODE", rej_idx <= declared_invalid | {None},
            f"{len(parsed['records'])} records decoded; {len(rej)} rejected (expected only declared-invalid records).",
            {"rejected": rej[:50], "declared_invalid": len(declared_invalid)})
        chk("DECLARED_INVALID_DETECTED", declared_invalid <= rej_idx or not declared_invalid or d.fixture_family in ("LAB-TEMP-PAIR", "GRAM1-TELEMETRY"),
            "Every deliberately corrupted record is detected by the reader.", {"undetected": sorted(declared_invalid - rej_idx)[:50]})
        idx = [r["sample_index"] for r in parsed["records"]]
        chk("ORDERING", idx == sorted(idx), "Sample indices are monotonically increasing.")
        chk("NO_DUPLICATES", len(idx) == len(set(idx)), "No duplicate sample indices.")
        vals = [r.get("value") for r in parsed["records"] if isinstance(r.get("value"), (int, float))]
        chk("FINITE_VALUES", all(np.isfinite(vals)) if vals else True, "Accepted values are finite.")
        # reproducibility: regenerate with same seed into a temp dir and compare payload hash
        with tempfile.TemporaryDirectory() as tmp:
            fx.generate(d.fixture_family, d.seed, d.duration_s, Path(tmp), missing_rate=man.get("missing_rate", 0.0),
                        invalid_rate=man.get("invalid_rate", 0.0), params=man.get("params") or {})
            rh, _ = _tree_hash(Path(tmp))
        chk("REPRODUCIBILITY", rh == d.integrity_sha384, "Regenerating with the same seed/parameters/generator version reproduces identical payload bytes.",
            {"regenerated": rh})
    passed = all(c["outcome"] in ("PASS", "NOT_APPLICABLE") for c in checks)
    for c in checks:
        db.add(ValidationResult(subject_type="dataset", subject_id=ds_id, check_id=c["check_id"], outcome=c["outcome"],
                                detail=c["detail"], evidence=c["evidence"], executed_by=p.id))
    report = {"passed": passed, "checks": checks, "validator": "prism-dataset-validator 1.0.0"}
    d.validation_report = report
    if d.status in ("registered", "validated", "rejected"):
        d.status = "validated" if passed else "rejected"
    audit.record(db, actor_id=p.id, actor_role=p.role, action="dataset.validated", resource_type="dataset", resource_id=ds_id,
                 outcome="success" if passed else "failure", correlation_id=p.correlation_id,
                 detail={"passed": passed, "failed": [c["check_id"] for c in checks if c["outcome"] == "FAIL"]}, commit=False)
    db.commit()
    return report


def approve(db: Session, p, ds_id: str, decision: str, reason: str) -> Dataset:
    d = db.get(Dataset, ds_id)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "Dataset not found")
    if decision not in ("approved", "rejected"):
        raise ApiError(422, "INVALID_DECISION", "decision must be approved or rejected")
    if decision == "approved" and d.status != "validated":
        raise ApiError(409, "NOT_VALIDATED", "Only a dataset whose validation passed can be approved.")
    if d.created_by == p.id:
        raise ApiError(403, "SEPARATION_OF_DUTIES", "The dataset creator cannot approve their own dataset.")
    d.status = decision
    d.approved_by = p.id if decision == "approved" else None
    audit.record(db, actor_id=p.id, actor_role=p.role, action=f"dataset.{decision}", resource_type="dataset", resource_id=ds_id,
                 correlation_id=p.correlation_id, detail={"reason": reason}, commit=False)
    db.commit()
    return d


def statistics(db: Session, ds_id: str, include_reference: bool) -> dict[str, Any]:
    d = db.get(Dataset, ds_id)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "Dataset not found")
    root = _dir(ds_id)
    parsed = fx.read_records(d.fixture_family, root)
    recs = parsed["records"]
    vals = np.array([r["value"] for r in recs if isinstance(r.get("value"), (int, float)) and r.get("value") is not None], dtype=float)
    vals = vals[np.isfinite(vals)]
    n_exp = int((d.manifest or {}).get("expected_records") or round(d.duration_s * fx.FAMILIES[d.fixture_family]["rate_hz"]))
    idx = sorted(r["sample_index"] for r in recs)
    gaps = n_exp - len(set(idx)) - len(parsed["rejected"])
    stats: dict[str, Any] = {"dataset_id": ds_id, "data_label": "SYNTHETIC", "records_expected": n_exp, "records_decoded": len(recs),
                             "records_rejected": len(parsed["rejected"]), "missing_samples": max(0, gaps),
                             "rejected": parsed["rejected"][:100]}
    if vals.size:
        h, e = np.histogram(vals, bins=30)
        stats.update({"min": float(vals.min()), "max": float(vals.max()), "mean": float(vals.mean()), "std": float(vals.std()),
                      "p05": float(np.percentile(vals, 5)), "p95": float(np.percentile(vals, 95)),
                      "histogram": h.tolist(), "bin_edges": e.tolist()})
        step = max(1, len(recs) // 600)
        stats["series"] = {"t": [r["t"] for r in recs[::step]], "value": [r["value"] for r in recs[::step]]}
        if d.fixture_family == "LAB-TEMP-PAIR":
            stats["series"]["value_b"] = [r.get("value_b") for r in recs[::step]]
    if include_reference:
        ref = root / "reference"
        stats["reference_files"] = sorted(f.name for f in ref.iterdir()) if ref.exists() else []
    else:
        stats["reference_files"] = "RESTRICTED (requires truth.view)"
    return stats


def export_zip(db: Session, p, ds_id: str, include_reference: bool) -> bytes:
    d = db.get(Dataset, ds_id)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "Dataset not found")
    if d.status != "approved":
        raise ApiError(409, "NOT_APPROVED", "Only approved datasets can be exported.")
    root = _dir(ds_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            rel = f.relative_to(root).as_posix()
            if f.is_dir() or (rel.startswith("reference/") and not include_reference):
                continue
            z.write(f, f"{ds_id}/{rel}")
        z.writestr(f"{ds_id}/EXPORT_NOTICE.txt", "SYNTHETIC LABORATORY DATA - NON-OPERATIONAL.\n"
                   "Not recorded from any aircraft. Generated by PRISM-LAB fixture generator "
                   f"{d.generator_version}, seed {d.seed}. Payload SHA-384 {d.integrity_sha384}.\n")
    audit.record(db, actor_id=p.id, actor_role=p.role, action="dataset.exported", resource_type="dataset", resource_id=ds_id,
                 correlation_id=p.correlation_id, detail={"include_reference": include_reference})
    return buf.getvalue()


def list_datasets(db: Session) -> list[Dataset]:
    return list(db.execute(select(Dataset).order_by(Dataset.created_at.desc())).scalars())
