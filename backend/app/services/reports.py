"""Evidence packages and experiment reports.

An evidence package is a ZIP containing machine-readable records (experiment, configuration, results,
receipts, fault tests, audit extract, approvals, limitations), a human-readable HTML report carrying the
QIRIS mark (unaltered file), a MANIFEST.json with SHA-384 per file, and an ML-DSA-65 signature over the
manifest made with the laboratory signing key. Only public key material is included.
"""
from __future__ import annotations

import base64
import html
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import APP_NAME, APP_SUBTITLE, APP_VERSION, audit
from ..config import REPO_ROOT, settings
from ..errors import ApiError
from ..models import (ApprovalRecord, AuditEvent, CryptographicKey, DataArtifact, DecisionReceipt, Experiment, ExperimentEvent,
                      FaultTestResult, ModelVersion, ReportRegistry, SignatureRecord, new_id)
from . import crypto

CLASSIFICATION = "LAB-SYNTHETIC / NON-OPERATIONAL"
STANDARD_LIMITATIONS = [
    "All aircraft data is SYNTHETIC output of GRAM-1, a fictional generic point-mass model. It is not representative of any real aircraft.",
    "Advisories are research outputs of deterministic rules (and any approved laboratory model); they are not certified alerting and must not be used operationally.",
    "Host CPU, memory and timing values are MEASURED on the laboratory host and depend on its hardware and workload.",
    "Post-quantum cryptographic tests demonstrate laboratory behaviour of ML-KEM / ML-DSA (FIPS 203 / 204) as implemented by the 'cryptography' library; they do not establish accreditation, certification or FIPS 140 validation.",
    "No claim of airworthiness, certification, DRDO approval, operational readiness or quantum advantage is made.",
]
LOGO = REPO_ROOT / "assets" / "brand" / "qiris-mark.png"


def _j(o: Any) -> bytes:
    return json.dumps(o, indent=2, default=str, sort_keys=True).encode()


def _row(o: Any, skip: tuple[str, ...] = ()) -> dict[str, Any]:
    return {c.name: getattr(o, c.name) for c in o.__table__.columns if c.name not in skip}


def _html_report(e: Experiment, results: dict[str, Any], receipts: list[dict], faults: list[dict], limitations: list[str],
                 manifest_hash: str | None) -> str:
    esc = html.escape
    acc = "".join(f"<tr><td>{esc(a['id'])}</td><td>{esc(a['description'])}</td><td class='{esc(a['result'])}'>{esc(a['result'])}</td></tr>"
                  for a in results.get("acceptance", []))
    rc = "".join(f"<tr><td>{esc(r['receipt_id'])}</td><td>{r['sim_time_s']:.1f}</td><td>{esc(r['severity'])}</td><td>{esc(r['title'])}</td>"
                 f"<td>{esc(str(r['independent_validation'].get('result')))}</td><td>{esc(r['review_status'])}</td></tr>" for r in receipts)
    ft = "".join(f"<tr><td>{esc(f['test_case_id'])}</td><td>{esc(f['target'])}</td><td>{f['intensity_pct']}%</td>"
                 f"<td>{f['affected_records']}</td><td>{f['detected_records']}</td><td>{esc(f.get('detection') or '')}</td></tr>" for f in faults)
    lim = "".join(f"<li>{esc(x)}</li>" for x in limitations)
    q = results.get("quality") or {}
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{esc(e.id)} evidence report</title>
<style>body{{font-family:'IBM Plex Sans',Arial,sans-serif;background:#fff;color:#111;margin:32px;max-width:1000px}}
h1,h2{{font-family:'Barlow Semi Condensed','DIN Alternate',Arial,sans-serif;letter-spacing:.04em;text-transform:uppercase}}
h1{{font-size:20px;margin:0}}h2{{font-size:14px;border-bottom:1px solid #333;padding-bottom:4px;margin-top:28px}}
table{{border-collapse:collapse;width:100%;font-size:12px}}td,th{{border:1px solid #bbb;padding:4px 6px;text-align:left;vertical-align:top}}
th{{background:#eee}}.PASS{{color:#1b6b2a;font-weight:600}}.FAIL{{color:#a11;font-weight:600}}
code,.mono{{font-family:'IBM Plex Mono',monospace;font-size:11px}}header{{display:flex;gap:16px;align-items:center;border-bottom:2px solid #111;padding-bottom:12px}}
.banner{{border:1px solid #111;padding:6px 10px;font-size:12px;margin:12px 0;font-weight:600}}</style></head><body>
<header><img src="qiris-mark.png" alt="QIRIS" width="56" height="56"><div><h1>{esc(APP_NAME)} &mdash; Experiment Evidence Report</h1>
<div>{esc(APP_SUBTITLE)}</div></div></header>
<div class="banner">{CLASSIFICATION}. Synthetic laboratory evidence. Not for operational use.</div>
<h2>Experiment</h2><table>
<tr><th>Experiment ID</th><td class="mono">{esc(e.id)}</td><th>Status</th><td>{esc(e.status)}</td></tr>
<tr><th>Title</th><td>{esc(e.title)}</td><th>Seed</th><td class="mono">{e.seed}</td></tr>
<tr><th>Scenario version</th><td class="mono">{esc(e.scenario_version_id)}</td><th>Config SHA-384</th><td class="mono">{esc(e.config_hash[:32])}&hellip;</td></tr>
<tr><th>Application</th><td>{esc(e.application_version)} / {esc(e.build_id)}</td><th>Simulated time</th><td>{e.sim_time_s:.1f} s</td></tr>
<tr><th>Started</th><td>{esc(str(e.started_at))}</td><th>Ended</th><td>{esc(str(e.ended_at))}</td></tr>
<tr><th>Failure reason</th><td colspan="3">{esc(e.failure_reason or 'none')}</td></tr></table>
<h2>Acceptance criteria</h2><table><tr><th>ID</th><th>Criterion</th><th>Result</th></tr>{acc or '<tr><td colspan=3>Not evaluated</td></tr>'}</table>
<h2>Data quality (final frame)</h2><p class="mono">{esc(json.dumps(q.get('counts', q), default=str)[:1200])}</p>
<h2>Fault tests</h2><table><tr><th>Case</th><th>Target</th><th>Intensity</th><th>Affected</th><th>Detected</th><th>Detection</th></tr>{ft or '<tr><td colspan=6>None executed</td></tr>'}</table>
<h2>Decision receipts</h2><table><tr><th>Receipt</th><th>Sim t (s)</th><th>Severity</th><th>Advisory</th><th>Independent check</th><th>Review</th></tr>{rc or '<tr><td colspan=6>None issued</td></tr>'}</table>
<h2>Limitations</h2><ul>{lim}</ul>
<h2>Integrity</h2><p>Every file in this package is listed with its SHA-384 in <code>MANIFEST.json</code>. The manifest is signed with
ML-DSA-65 (FIPS 204) using the laboratory signing key; see <code>SIGNATURE.json</code>. Manifest SHA-384: <code>{esc(manifest_hash or 'n/a')}</code>.
A valid signature shows the package was not modified after generation; it does not constitute accreditation.</p>
<p style="font-size:11px;color:#555">Generated by {esc(APP_NAME)} {esc(APP_VERSION)}.</p></body></html>"""


def build_evidence_package(db: Session, p, exp_id: str) -> ReportRegistry:
    e = db.get(Experiment, exp_id)
    if e is None:
        raise ApiError(404, "NOT_FOUND", "Experiment not found")
    if e.status not in ("COMPLETED", "FAILED", "ARCHIVED"):
        raise ApiError(409, "EXPERIMENT_NOT_FINISHED", "Evidence packages are generated after an experiment completes or fails.")
    files: dict[str, bytes] = {}
    receipts = [_row(r) for r in db.execute(select(DecisionReceipt).where(DecisionReceipt.experiment_id == exp_id)
                                           .order_by(DecisionReceipt.seq)).scalars()]
    faults = [_row(f) for f in db.execute(select(FaultTestResult).where(FaultTestResult.experiment_id == exp_id)).scalars()]
    events = [_row(x) for x in db.execute(select(ExperimentEvent).where(ExperimentEvent.experiment_id == exp_id)
                                          .order_by(ExperimentEvent.id)).scalars()]
    aud = [audit.to_dict(a) for a in db.execute(select(AuditEvent).where(or_(AuditEvent.experiment_id == exp_id,
                                                                           AuditEvent.resource_id == exp_id)).order_by(AuditEvent.seq)).scalars()]
    approvals = [_row(a) for a in db.execute(select(ApprovalRecord)).scalars()
                 if a.subject_id in set((e.model_versions or {}).values()) | {e.id, e.scenario_version_id}]
    mvs = [_row(m) for m in db.execute(select(ModelVersion).where(ModelVersion.id.in_(list((e.model_versions or {}).values())))).scalars()]
    arts = [_row(a) for a in db.execute(select(DataArtifact).where(DataArtifact.experiment_id == exp_id)).scalars()]
    limitations = STANDARD_LIMITATIONS + [str(x) for x in (e.limitations or [])]
    exp_meta = _row(e, skip=("config", "results"))
    files["experiment.json"] = _j(exp_meta)
    files["configuration.json"] = _j({"config": e.config, "config_sha384": e.config_hash})
    files["results.json"] = _j(e.results)
    files["decision_receipts.json"] = _j(receipts)
    files["fault_tests.json"] = _j(faults)
    files["events.json"] = _j(events)
    files["audit_extract.json"] = _j({"events": aud, "chain_verification": audit.verify_chain(db)})
    files["approvals.json"] = _j(approvals)
    files["model_versions.json"] = _j(mvs)
    files["artifacts.json"] = _j(arts)
    files["limitations.json"] = _j(limitations)
    rec_manifest = settings.recordings_dir / exp_id / "manifest.json"
    if rec_manifest.exists():
        files["recording/manifest.json"] = rec_manifest.read_bytes()
        sig = rec_manifest.with_name("manifest.sig.json")
        if sig.exists():
            files["recording/manifest.sig.json"] = sig.read_bytes()
    if LOGO.exists():
        files["qiris-mark.png"] = LOGO.read_bytes()
    manifest = {"package": "PRISM-LAB evidence package", "experiment_id": exp_id, "classification": CLASSIFICATION,
                "application_version": APP_VERSION, "build_id": settings.build_id, "generated_by": p.id,
                "files": {k: {"sha384": crypto.sha384(v), "size": len(v)} for k, v in sorted(files.items())}}
    pre = _html_report(e, e.results or {}, receipts, faults, limitations, None)
    manifest["files"]["report.html"] = {"sha384": crypto.sha384(pre.encode()), "size": len(pre.encode())}
    files["report.html"] = pre.encode()
    mbytes = crypto.canonical_json(manifest)
    key = crypto.ensure_lab_signing_key(db)
    srec = crypto.sign_bytes(db, key.id, mbytes, f"evidence package manifest {exp_id}", p.id)
    files["MANIFEST.json"] = json.dumps(manifest, indent=2, sort_keys=True).encode()
    files["SIGNATURE.json"] = _j({"signature_id": srec.id, "algorithm": "ML-DSA", "parameter_set": key.parameter_set,
                                  "standard": "FIPS 204", "key_id": key.id, "public_key_fingerprint_sha384": key.public_key_fingerprint,
                                  "public_key_b64": key.public_key_b64, "signed_message": "canonical JSON of MANIFEST.json",
                                  "message_sha384": crypto.sha384(mbytes), "signature_b64": srec.signature_b64,
                                  "note": "Public key only. Private key material is never exported."})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in sorted(files.items()):
            z.writestr(f"{exp_id}-evidence/{k}", v)
    data = buf.getvalue()
    rid = new_id("RPT")
    path = settings.reports_dir / f"{rid}_{exp_id}_evidence.zip"
    path.write_bytes(data)
    art = DataArtifact(name=f"Evidence package {exp_id}", kind="evidence_package", file_type="zip",
                       relative_path=str(path.relative_to(settings.storage_dir)), size_bytes=len(data), sha384=crypto.sha384(data),
                       producer=f"prism-reports {APP_VERSION}", experiment_id=exp_id, protected=True, verification_status="signed",
                       meta={"manifest_sha384": crypto.sha384(mbytes), "signature_id": srec.id})
    db.add(art)
    db.flush()
    srec.artifact_id = art.id
    rep = ReportRegistry(id=rid, kind="evidence_package", title=f"Evidence package - {e.title or exp_id}", experiment_id=exp_id,
                         artifact_id=art.id, created_by=p.id, contents=sorted(files), signature_id=srec.id)
    db.add(rep)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="report.evidence_package.generated", resource_type="report", resource_id=rid,
                 experiment_id=exp_id, correlation_id=p.correlation_id, evidence_reference=art.sha384[:48],
                 detail={"files": len(files), "signature_id": srec.id}, commit=False)
    db.commit()
    return rep


def verify_package(db: Session, data: bytes) -> dict[str, Any]:
    """Verify an evidence package ZIP: every file hash against MANIFEST.json and the ML-DSA signature over the manifest."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return {"outcome": "REJECTED", "reason": "NOT_A_ZIP", "checks": []}
    names = z.namelist()
    prefix = names[0].split("/")[0] + "/" if names else ""
    try:
        manifest = json.loads(z.read(prefix + "MANIFEST.json"))
        sig = json.loads(z.read(prefix + "SIGNATURE.json"))
    except KeyError:
        return {"outcome": "REJECTED", "reason": "MANIFEST_OR_SIGNATURE_MISSING", "checks": []}
    checks = []
    for name, meta in manifest["files"].items():
        try:
            got = crypto.sha384(z.read(prefix + name))
            checks.append({"file": name, "result": "MATCH" if got == meta["sha384"] else "MODIFIED"})
        except KeyError:
            checks.append({"file": name, "result": "MISSING"})
    extra = [n[len(prefix):] for n in names if n[len(prefix):] not in manifest["files"] and n[len(prefix):] not in ("MANIFEST.json", "SIGNATURE.json")]
    for x in extra:
        checks.append({"file": x, "result": "UNLISTED"})
    k = db.get(CryptographicKey, sig.get("key_id"))
    v = crypto.verify_bytes(k, crypto.canonical_json(manifest), sig.get("signature_b64", ""), enforce_status=False)
    if k is not None and base64.b64decode(k.public_key_b64) != base64.b64decode(sig.get("public_key_b64", "")):
        v = {"outcome": "REJECTED", "reason": "PUBLIC_KEY_MISMATCH", "detail": "Embedded public key differs from the registered key."}
    files_ok = all(c["result"] == "MATCH" for c in checks)
    outcome = "VALID" if files_ok and v["outcome"] == "VALID" else ("INVALID" if v["outcome"] in ("VALID", "INVALID") else v["outcome"])
    return {"outcome": outcome, "files_ok": files_ok, "signature": v, "checks": checks, "experiment_id": manifest.get("experiment_id"),
            "note": "A VALID result shows integrity and origin from the laboratory key; it is not accreditation."}


def report_dict(r: ReportRegistry, db: Session) -> dict[str, Any]:
    a = db.get(DataArtifact, r.artifact_id)
    return {"id": r.id, "kind": r.kind, "title": r.title, "experiment_id": r.experiment_id, "artifact_id": r.artifact_id,
            "created_at": r.created_at.isoformat(), "created_by": r.created_by, "classification": r.classification,
            "contents": r.contents, "signature_id": r.signature_id, "size_bytes": a.size_bytes if a else None,
            "sha384": a.sha384 if a else None}


def package_path(db: Session, r: ReportRegistry) -> Path:
    a = db.get(DataArtifact, r.artifact_id)
    return settings.storage_dir / a.relative_path
