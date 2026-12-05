"""Experiment lifecycle (FDD §16) — the backend is authoritative for run state.

State machine (illegal transitions are rejected with HTTP 409):

  CREATED --validate--> VALIDATED --initialise--> INITIALISED --start--> RUNNING <--pause/resume--> PAUSED
     ^  (invalid: stays CREATED with report)                                  |  step (PAUSED only)
                                                       stop: INITIALISED/RUNNING/PAUSED -> STOPPING -> COMPLETED
                                                       runtime exception -> FAILED (evidence still finalised)
  COMPLETED/FAILED --archive--> ARCHIVED ;  reset (any non-archived) -> new experiment identity, INITIALISED
"""
from __future__ import annotations

import copy
import base64
import hashlib
import json
import logging
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import APP_VERSION, audit
from ..config import settings
from ..db import SessionLocal, session_scope
from ..errors import ApiError
from ..models import (DataArtifact, DecisionReceipt, Experiment, ExperimentEvent, FaultTestResult, ObservationMetadata,
                      Scenario, ScenarioVersion, SecurityEvent, Workspace, new_id, utcnow)
from ..simulation.recorder import sha384_file
from ..simulation.runtime import ExperimentRuntime, RuntimeSink
from ..simulation.scenario_defaults import validate_config
from . import crypto

log = logging.getLogger("prism.experiments")

TRANSITIONS: dict[str, dict[str, str]] = {
    "validate": {"CREATED": "VALIDATED"},
    "initialise": {"VALIDATED": "INITIALISED"},
    "start": {"INITIALISED": "RUNNING"},
    "pause": {"RUNNING": "PAUSED"},
    "resume": {"PAUSED": "RUNNING"},
    "step": {"PAUSED": "PAUSED"},
    "stop": {"INITIALISED": "STOPPING", "RUNNING": "STOPPING", "PAUSED": "STOPPING"},
    "archive": {"COMPLETED": "ARCHIVED", "FAILED": "ARCHIVED"},
}
ACTIVE_STATES = ("INITIALISED", "RUNNING", "PAUSED", "STOPPING")


def config_hash(cfg: dict[str, Any]) -> str:
    return hashlib.sha384(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ============================================================================ DB sink
class DBSink(RuntimeSink):
    """Persists runtime output through a single background writer thread (batched)."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue(maxsize=50000)
        self.dropped = 0
        self._t = threading.Thread(target=self._run, name="prism-db-writer", daemon=True)
        self._t.start()

    def _put(self, item) -> None:
        try:
            self.q.put_nowait(item)
        except queue.Full:
            self.dropped += 1

    def _run(self) -> None:
        while True:
            items = [self.q.get()]
            try:
                while len(items) < 500:
                    items.append(self.q.get_nowait())
            except queue.Empty:
                pass
            try:
                with session_scope() as db:
                    for kind, payload in items:
                        self._apply(db, kind, payload)
            except Exception:
                log.exception("db writer batch failed (%d items)", len(items))
                for kind, payload in items:  # retry individually so one bad item does not lose the batch
                    try:
                        with session_scope() as db:
                            self._apply(db, kind, payload)
                    except Exception:
                        log.exception("db writer item failed: %s", kind)
            for _ in items:
                self.q.task_done()

    def _apply(self, db: Session, kind: str, p: Any) -> None:
        if kind == "event":
            db.add(ExperimentEvent(experiment_id=p["experiment_id"], sim_time_s=p["sim_time_s"], layer=p["layer"], kind=p["kind"],
                                   severity=p["severity"], message=p["message"], pilot_visible=p["pilot_visible"],
                                   data=p.get("data", {}), actor_id=(p.get("data") or {}).get("by")))
        elif kind == "retain":
            for o in p:
                db.merge(ObservationMetadata(
                    observation_id=o["observation_id"], experiment_id=o["experiment_id"], source_id=str(o["source_id"]),
                    schema_version=str(o["schema_version"]), source_type=str(o["source_type"]), sequence_number=o.get("sequence_number"),
                    measurement_time=o.get("measurement_time"), received_at=o.get("received_at"), unit=o.get("unit"),
                    validity=o["validity"], accepted=o["accepted"], quality_flags=o["quality_flags"],
                    rejection_reasons=o["rejection_reasons"], payload=o.get("payload", {}),
                    uncertainty={"reference": o.get("uncertainty_reference")}, calibration_reference=o.get("calibration_reference"),
                    processing_history=o["processing_history"], retained_reason=o["retained_reason"]))
        elif kind == "receipt":
            rec, ev_obs = p
            self._apply(db, "retain", [dict(o, retained_reason="evidence") for o in ev_obs])
            db.add(DecisionReceipt(receipt_id=rec["receipt_id"], experiment_id=rec["experiment_id"], sim_time_s=rec["sim_time_s"],
                                   advisory_category=rec["advisory_category"], advisory_type=rec["advisory_type"],
                                   severity=rec["severity"], title=rec["title"], subsystem=rec["subsystem"],
                                   observations=rec["observations"], evidence_ids=rec["evidence_ids"],
                                   missing_information=rec["missing_information"],
                                   data_quality_limitations=rec["data_quality_limitations"], model_id=rec["model_id"],
                                   model_version=rec["model_version"], independent_validation=rec["independent_validation"],
                                   explanation=rec["explanation"], uncertainty=rec["uncertainty"], record_hash=rec["record_hash"],
                                   extensions=rec.get("extensions"), option_reviews=[]))
            db.flush()
            audit.record(db, actor_id="system", actor_role="system", action="receipt.generated", resource_type="decision_receipt",
                         resource_id=rec["receipt_id"], experiment_id=rec["experiment_id"], evidence_reference=rec["record_hash"][:48],
                         detail={"advisory_type": rec["advisory_type"], "independent_validation": rec["independent_validation"]["result"]},
                         commit=False)
        elif kind == "fault":
            exp_id, r = p
            fr = db.get(FaultTestResult, r["id"])
            if fr is None:
                fr = FaultTestResult(id=r["id"], experiment_id=exp_id, test_case_id=r["test_case_id"], initiated_by=r["initiated_by"],
                                     target=r["target"], intensity_pct=r["intensity_pct"], duration_s=r["duration_s"],
                                     sim_start_s=r["sim_start_s"])
                db.add(fr)
            fr.status = r["status"]
            fr.sim_end_s = r.get("sim_end_s")
            if r["status"] != "active" and fr.ended_at is None:
                fr.ended_at = utcnow()
            fr.affected_records = r["affected_records"]
            fr.detected_records = r["detected_records"]
            fr.detection, fr.containment, fr.notification = r["detection"], r["containment"], r["notification"]
            if r.get("recovery"):
                fr.recovery = r["recovery"]
            fr.observations = r["observations"]
        elif kind == "security":
            db.add(SecurityEvent(**p))
        elif kind == "call":
            p(db)

    # RuntimeSink API
    def event(self, exp_id, ev):
        self._put(("event", ev))
        if ev["kind"] == "AUTH" or (ev["layer"] == "quality" and "SIGNATURE" in ev["message"]):
            pass

    def receipt(self, rec, evidence_obs):
        self._put(("receipt", (rec, evidence_obs)))

    def retain(self, exp_id, obs):
        self._put(("retain", obs))

    def fault_update(self, exp_id, res):
        self._put(("fault", (exp_id, res)))

    def security_event(self, kind, detail, resource_id):
        self._put(("security", {"kind": kind, "severity": "warning", "detail": detail, "resource_type": "experiment",
                                "resource_id": resource_id}))

    def next_receipt_id(self) -> str:
        with SessionLocal() as db:
            n = db.execute(text("SELECT nextval('decision_receipt_seq')")).scalar()
        return f"DR-{n:06d}"

    def finished(self, exp_id: str, failed: bool, reason: str) -> None:
        threading.Thread(target=finalize, args=(exp_id, failed, reason), daemon=True, name=f"prism-finalize-{exp_id}").start()

    def flush(self, timeout: float = 10.0) -> None:
        t0 = time.time()
        while self.q.unfinished_tasks and time.time() - t0 < timeout:
            time.sleep(0.02)


_sink: DBSink | None = None
RUNTIMES: dict[str, ExperimentRuntime] = {}
_rt_lock = threading.Lock()
_finalized: dict[str, threading.Event] = {}


def sink() -> DBSink:
    global _sink
    if _sink is None:
        _sink = DBSink()
    return _sink


def runtime(exp_id: str) -> ExperimentRuntime | None:
    return RUNTIMES.get(exp_id)


# ============================================================================ helpers
def _get(db: Session, exp_id: str) -> Experiment:
    e = db.get(Experiment, exp_id)
    if e is None:
        raise ApiError(404, "EXPERIMENT_NOT_FOUND", f"Experiment {exp_id} not found.")
    return e


def _transition(e: Experiment, cmd: str) -> str:
    allowed = TRANSITIONS.get(cmd, {})
    if e.status not in allowed:
        raise ApiError(409, "ILLEGAL_TRANSITION", f"Command '{cmd}' is not permitted in state {e.status}.",
                       {"state": e.status, "command": cmd, "permitted_from": sorted(allowed)})
    return allowed[e.status]


def experiment_dict(e: Experiment, *, include_config: bool = True) -> dict[str, Any]:
    rt = RUNTIMES.get(e.id)
    d = {"id": e.id, "title": e.title, "scenario_id": e.scenario_id, "scenario_version_id": e.scenario_version_id,
         "workspace_id": e.workspace_id, "owner_id": e.owner_id, "status": e.status, "created_at": e.created_at,
         "started_at": e.started_at, "ended_at": e.ended_at, "config_hash": e.config_hash, "seed": e.seed,
         "application_version": e.application_version, "build_id": e.build_id, "model_versions": e.model_versions,
         "dataset_manifests": e.dataset_manifests, "recording_enabled": e.recording_enabled, "recording_ref": e.recording_ref,
         "sim_time_s": (rt.model.t if rt else e.sim_time_s), "results": e.results, "limitations": e.limitations,
         "failure_reason": e.failure_reason, "parent_experiment_id": e.parent_experiment_id, "review_status": e.review_status,
         "evidence_locked": e.evidence_locked, "runtime_attached": rt is not None,
         "runtime_state": rt.state if rt else None, "duration_s": e.config.get("duration_s")}
    if include_config:
        d["config"] = e.config
    return d


def create_experiment(db: Session, p, scenario_version_id: str, title: str | None = None, parent: str | None = None) -> Experiment:
    sv = db.get(ScenarioVersion, scenario_version_id)
    if sv is None:
        raise ApiError(404, "SCENARIO_VERSION_NOT_FOUND", "Scenario version not found.")
    sc = db.get(Scenario, sv.scenario_id)
    from .models_registry import active_model_versions
    cfg = sv.config
    e = Experiment(id=new_id("EXP"), scenario_id=sc.id, scenario_version_id=sv.id, workspace_id=sc.workspace_id, owner_id=p.id,
                   title=title or f"{sc.name} r{sv.revision}", status="CREATED", config=cfg, config_hash=config_hash(cfg),
                   seed=int(cfg.get("seed", 0)), application_version=APP_VERSION, build_id=settings.build_id,
                   model_versions={"simulation": "GRAM-1 1.0.0", "advisory_rules": "prism-advisory-rules 1.0.0",
                                   "independent_check": "prism-independent-check 1.0.0", "validator": "prism-ingest-validator 1.0.0",
                                   "ecop": "prism-ecop-rules 1.0.0", **active_model_versions(db)},
                   dataset_manifests=[], recording_enabled=bool(cfg.get("recording", {}).get("enabled", True)),
                   parent_experiment_id=parent,
                   limitations=["Synthetic, non-operational laboratory experiment using the fictional GRAM-1 model.",
                                "Values are simulated observations of a fictional model; not aircraft measurements.",
                                "Host performance values (CMP.*) are measured on the machine running PRISM-LAB."])
    db.add(e)
    db.flush()
    audit.record(db, actor_id=p.id, actor_role=p.role, action="experiment.created", resource_type="experiment", resource_id=e.id,
                 experiment_id=e.id, correlation_id=p.correlation_id, workspace_id=e.workspace_id,
                 detail={"scenario_version_id": sv.id, "config_hash": e.config_hash[:32], "parent": parent}, commit=False)
    db.commit()
    return e


def _storage_ok() -> tuple[bool, str]:
    try:
        settings.recordings_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.recordings_dir / ".probe"
        probe.write_bytes(b"ok")
        probe.unlink()
        free = shutil.disk_usage(settings.recordings_dir).free / 1e6
        if free < settings.min_free_disk_mb:
            return False, f"free disk {free:.0f} MB below reserve {settings.min_free_disk_mb} MB"
        return True, f"writable; {free:.0f} MB free"
    except Exception as exc:
        return False, f"recording destination not writable: {exc}"


def command(db: Session, p, exp_id: str, cmd: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    args = args or {}
    e = _get(db, exp_id)
    if e.status == "ARCHIVED":
        raise ApiError(409, "EXPERIMENT_ARCHIVED", "Archived experiments are immutable.")
    if cmd == "reset":
        return reset(db, p, e)
    if cmd == "record":
        return set_recording(db, p, e, bool(args.get("enabled", True)))
    new_state = _transition(e, cmd)
    detail: dict[str, Any] = {"from": e.status, "to": new_state}
    if cmd == "validate":
        rep = validate_config(e.config)
        detail["validation"] = rep
        if not rep["valid"]:
            audit.record(db, actor_id=p.id, actor_role=p.role, action="experiment.validate", resource_type="experiment",
                         resource_id=e.id, outcome="failure", reason_code="INVALID_CONFIGURATION", experiment_id=e.id,
                         correlation_id=p.correlation_id, detail={"errors": rep["errors"][:20]})
            raise ApiError(422, "INVALID_CONFIGURATION", "Scenario configuration failed validation; experiment remains CREATED.", rep)
        e.status = new_state
    elif cmd == "initialise":
        ok, msg = _storage_ok()
        rec_dir = None
        if e.recording_enabled and ok:
            rec_dir = settings.recordings_dir / e.id
            e.recording_ref = e.id
        elif e.recording_enabled:
            e.recording_enabled = False
            detail["recording"] = f"DISABLED: {msg}"
        ws = db.get(Workspace, e.workspace_id)
        from .models_registry import load_active_health_model
        from . import terrain_svc
        run_cfg = copy.deepcopy(e.config)
        envc = run_cfg.setdefault("environment", {})
        tspec = terrain_svc.resolve(db, envc.get("terrain", ""), envc.get("terrain_revision"))  # 404 if unregistered: explicit
        envc["terrain_spec"] = tspec
        detail["terrain"] = {"world_id": tspec["world_id"], "revision": tspec["revision"], "spec_hash": tspec["spec_hash"]}
        rt = ExperimentRuntime(e.id, run_cfg, e.seed, sink(), rec_dir, health_model=load_active_health_model(db),
                               workspace_kind=ws.kind if ws else "demonstration", tick_hz=settings.sim_tick_hz)
        if rec_dir is None:
            rt._emit("system", "RECORDING_UNAVAILABLE", f"Recording not available: {detail.get('recording', 'disabled by configuration')}",
                     severity="caution")
        with _rt_lock:
            RUNTIMES[e.id] = rt
        _finalized[e.id] = threading.Event()
        e.status = new_state
        detail["recording_destination"] = msg
        detail["health_model"] = rt.health_model.version if rt.health_model else None
    elif cmd == "archive":
        e.status = new_state
        e.evidence_locked = True
    else:
        rt = RUNTIMES.get(e.id)
        if rt is None:
            raise ApiError(409, "RUNTIME_NOT_ATTACHED", "No live runtime is attached to this experiment (it may have been "
                           "interrupted by an application restart). Use reset to create a new run.")
        try:
            if cmd == "start":
                rt.start()
                e.started_at = utcnow()
            elif cmd == "pause":
                rt.pause()
            elif cmd == "resume":
                rt.resume()
            elif cmd == "step":
                n = int(args.get("ticks", 10))
                if not 1 <= n <= 600:
                    raise ApiError(422, "INVALID_ARGUMENT", "ticks must be 1-600")
                rt.step(n)
                detail["ticks"] = n
            elif cmd == "stop":
                e.status = "STOPPING"
                db.commit()
                threading.Thread(target=rt.stop, args=(args.get("reason") or f"stopped by {p.user.username}",), daemon=True).start()
                new_state = "STOPPING"
        except RuntimeError as exc:
            raise ApiError(409, "ILLEGAL_TRANSITION", str(exc))
        e.status = new_state
        e.sim_time_s = rt.model.t
    audit.record(db, actor_id=p.id, actor_role=p.role, action=f"experiment.{cmd}", resource_type="experiment", resource_id=e.id,
                 experiment_id=e.id, correlation_id=p.correlation_id, workspace_id=e.workspace_id, detail=detail, commit=False)
    db.commit()
    return {"experiment": experiment_dict(e, include_config=False), "accepted": True, "command": cmd, "detail": detail}


def set_recording(db: Session, p, e: Experiment, enabled: bool) -> dict[str, Any]:
    if e.status not in ("INITIALISED", "RUNNING", "PAUSED"):
        raise ApiError(409, "ILLEGAL_TRANSITION", f"Recording can only be changed while INITIALISED/RUNNING/PAUSED (state {e.status}).")
    rt = RUNTIMES.get(e.id)
    if rt is None or rt.recorder is None:
        raise ApiError(409, "RECORDING_UNAVAILABLE", "Recording destination was not available at initialisation.")
    rt.recorder.enabled = enabled
    e.recording_enabled = enabled
    rt._emit("system", "RECORDING_ENABLED" if enabled else "RECORDING_DISABLED", f"Recording {'enabled' if enabled else 'disabled'} by {p.user.username}.")
    audit.record(db, actor_id=p.id, actor_role=p.role, action="experiment.record", resource_type="experiment", resource_id=e.id,
                 experiment_id=e.id, correlation_id=p.correlation_id, detail={"enabled": enabled}, commit=False)
    db.commit()
    return {"experiment": experiment_dict(e, include_config=False), "accepted": True, "command": "record"}


def reset(db: Session, p, e: Experiment) -> dict[str, Any]:
    rt = RUNTIMES.get(e.id)
    if rt is not None and e.status in ("RUNNING", "PAUSED", "INITIALISED"):
        e.status = "STOPPING"
        db.commit()
        rt.stop(f"reset by {p.user.username}")
        wait_finalized(e.id, 20)
        db.refresh(e)
    new = create_experiment(db, p, e.scenario_version_id, title=e.title, parent=e.id)
    command(db, p, new.id, "validate")
    command(db, p, new.id, "initialise")
    audit.record(db, actor_id=p.id, actor_role=p.role, action="experiment.reset", resource_type="experiment", resource_id=e.id,
                 experiment_id=e.id, correlation_id=p.correlation_id, detail={"new_experiment_id": new.id})
    db.refresh(new)
    return {"experiment": experiment_dict(new, include_config=False), "accepted": True, "command": "reset", "previous_experiment_id": e.id}


def wait_finalized(exp_id: str, timeout: float = 30.0) -> bool:
    ev = _finalized.get(exp_id)
    return ev.wait(timeout) if ev else True


# ============================================================================ finalisation
def finalize(exp_id: str, failed: bool, reason: str) -> None:
    """Close recording, write Parquet + manifest, sign it with the laboratory ML-DSA key, register artifacts."""
    rt = RUNTIMES.get(exp_id)
    sink().flush(15)
    try:
        with session_scope() as db:
            e = db.get(Experiment, exp_id)
            e.ended_at = utcnow()
            e.sim_time_s = rt.model.t if rt else e.sim_time_s
            results: dict[str, Any] = {}
            if rt is not None:
                fr = rt.last_frame or {}
                results = {"sim_time_s": rt.model.t, "quality": fr.get("quality"), "perf": fr.get("perf"),
                           "recording": fr.get("recording"), "receipts_issued": len(rt.receipts),
                           "fault_tests": [rt._fault_result(f, "completed" if f.ended else "active") for f in rt.faults.faults],
                           "bookmarks": rt.bookmarks, "final_truth": fr.get("controller", {}).get("truth"),
                           "environment_revision": rt.env_revision}
                results["acceptance"] = evaluate_acceptance(rt, results)
            manifest = None
            if rt is not None and rt.recorder is not None:
                rt.recorder.close()
                manifest = _write_recording_manifest(db, e, rt, failed, reason)
                results["recording_manifest"] = {k: manifest[k] for k in ("artifact_id", "signature_id", "completeness")}
            e.results = results
            e.status = "FAILED" if failed else "COMPLETED"
            if failed:
                e.failure_reason = reason
            audit.record(db, actor_id="system", actor_role="system", action="experiment.finalised", resource_type="experiment",
                         resource_id=e.id, experiment_id=e.id, outcome="failure" if failed else "success",
                         reason_code="RUNTIME_FAILED" if failed else None,
                         evidence_reference=(manifest or {}).get("manifest_sha384", "")[:48] or None,
                         detail={"reason": reason, "status": e.status}, commit=False)
    except Exception:
        log.exception("finalisation failed for %s", exp_id)
        with session_scope() as db:
            e = db.get(Experiment, exp_id)
            e.status = "FAILED"
            e.failure_reason = f"evidence finalisation error after: {reason}"
    finally:
        with _rt_lock:
            RUNTIMES.pop(exp_id, None)
        ev = _finalized.get(exp_id)
        if ev:
            ev.set()


def evaluate_acceptance(rt: ExperimentRuntime, results: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    data_faults = [f for f in results["fault_tests"] if f["test_case_id"] not in ("FT-COMP-01", "FT-MEM-01", "FT-STOR-01", "FT-SVC-01")]
    undetected = [f["id"] for f in data_faults if f["affected_records"] > 0 and not (
        f["detected_records"] > 0 or ("transitioned to MISSING" in (f["detection"] or "") and not f["detection"].startswith("0/"))
        or "flagged CONFLICTING" in (f["detection"] or ""))]
    out.append({"id": "AC-1", "description": "Every injected data-path fault test is detected.",
                "result": "NOT_APPLICABLE" if not data_faults else ("PASS" if not undetected else "FAIL"),
                "evidence": {"fault_tests": len(data_faults), "undetected": undetected}})
    rec = results.get("recording") or {}
    storage_faults = [f for f in results["fault_tests"] if f["test_case_id"] == "FT-STOR-01"]
    if not rec.get("enabled"):
        r = "NOT_APPLICABLE"
    elif storage_faults:
        r = "NOT_APPLICABLE"
    else:
        r = "PASS" if rec.get("frame_completeness_pct") == 100.0 else "FAIL"
    out.append({"id": "AC-2", "description": "Recording completeness 100% when no storage fault is active.", "result": r,
                "evidence": {"completeness_pct": rec.get("frame_completeness_pct"), "storage_fault_tests": len(storage_faults)}})
    missing_ind = [b["receipt_id"] for b in rt.receipts if not b.get("independent_validation", {}).get("result")]
    out.append({"id": "AC-3", "description": "Every advisory carries an independent-check result.",
                "result": "NOT_APPLICABLE" if not rt.receipts else ("PASS" if not missing_ind else "FAIL"),
                "evidence": {"receipts": len(rt.receipts), "without_check": missing_ind}})
    return out


def _write_recording_manifest(db: Session, e: Experiment, rt: ExperimentRuntime, failed: bool, reason: str) -> dict[str, Any]:
    root = settings.recordings_dir / e.id
    obs_path = root / "observations.jsonl"
    parquet_path = root / "observations.parquet"
    try:
        rows = []
        with open(obs_path, encoding="utf-8") as fh:
            for line in fh:
                o = json.loads(line)
                v = o.get("payload", {}).get("value")
                rows.append({"observation_id": o["observation_id"], "source_id": str(o["source_id"]), "sequence_number": o.get("sequence_number"),
                             "measurement_time": o.get("measurement_time"), "received_at": o.get("received_at"),
                             "value": float(v) if isinstance(v, (int, float)) else None, "unit": o.get("unit"),
                             "validity": o["validity"], "accepted": o["accepted"], "quality_flags": ";".join(o["quality_flags"]),
                             "rejection_reasons": ";".join(o["rejection_reasons"]), "payload_reference": o.get("payload_reference")})
        if rows:
            pq.write_table(pa.Table.from_pylist(rows), parquet_path, compression="zstd")
    except Exception as exc:
        log.warning("parquet conversion failed for %s: %s", e.id, exc)
    files = []
    for f in sorted(root.iterdir()):
        if f.is_file() and f.name not in ("manifest.json", "manifest.sig.json"):
            files.append({"name": f.name, "size_bytes": f.stat().st_size, "sha384": sha384_file(f)})
    comp = rt.recorder.completeness()
    manifest = {"manifest_type": "PRISM-LAB experiment recording", "manifest_version": "1.0", "experiment_id": e.id,
                "scenario_version_id": e.scenario_version_id, "config_hash": e.config_hash, "seed": e.seed,
                "application_version": e.application_version, "build_id": e.build_id, "model_versions": e.model_versions,
                "created_at": utcnow().isoformat(), "classification": "LAB-SYNTHETIC / NON-OPERATIONAL",
                "sim_time_s": rt.model.t, "tick_hz": rt.tick_hz, "status": "FAILED" if failed else "COMPLETED", "end_reason": reason,
                "completeness": comp, "files": files,
                "streams": {"frames.jsonl": "role-filtered on replay; contains controller truth (restricted)",
                            "observations.jsonl": "every ingested record with validation outcome",
                            "events.jsonl": "experiment timeline events",
                            "truth.jsonl": "restricted: reference truth value and fault labels per observation, and traffic "
                                           "associations (truth.view only)",
                            "tracks.jsonl": "abstract neutral-traffic sensing observations (cooperative, range-bearing, visual)",
                            "timing.jsonl": "client timing reports (transport, render, end-to-end, clock offset)",
                            "lab_img.u8": "LAB-IMG raw 64x64 uint8 payloads (offset+length in payload_reference)",
                            "lab_vib.f32": "LAB-VIB raw float32 blocks", "observations.parquet": "columnar copy of observations"}}
    mbytes = crypto.canonical_json(manifest)
    (root / "manifest.json").write_bytes(mbytes)
    msha = crypto.sha384(mbytes)
    total = sum(f["size_bytes"] for f in files) + len(mbytes)
    art = DataArtifact(id=new_id("ART"), name=f"Recording {e.id}", kind="recording", file_type="directory",
                       relative_path=str(root.relative_to(settings.storage_dir)), size_bytes=total, sha384=msha, producer="experiment-runtime",
                       experiment_id=e.id, retention_class=e.config.get("recording", {}).get("retention_class", "unselected-raw-30d"),
                       verification_status="unverified", meta={"manifest": "manifest.json", "files": len(files)})
    db.add(art)
    db.flush()
    sig_id = None
    try:
        k = crypto.ensure_lab_signing_key(db)
        sr = crypto.sign_bytes(db, k.id, mbytes, f"Recording manifest {e.id}", "system", artifact_id=art.id)
        (root / "manifest.sig.json").write_text(json.dumps({"signature_id": sr.id, "key_id": k.id, "algorithm": f"ML-DSA-{k.parameter_set}",
                                                            "message_sha384": msha, "signature_b64": sr.signature_b64}))
        art.verification_status = "signed"
        sig_id = sr.id
    except Exception as exc:
        art.meta = {**art.meta, "signing_error": str(exc)}
    e.recording_ref = art.id
    return {"artifact_id": art.id, "signature_id": sig_id, "completeness": comp, "manifest_sha384": msha}


def recover_interrupted() -> int:
    """Experiments whose runtime died with the process are marked FAILED with an explicit reason."""
    n = 0
    with session_scope() as db:
        for e in db.query(Experiment).filter(Experiment.status.in_(ACTIVE_STATES)).all():
            if e.id in RUNTIMES:
                continue
            e.status = "FAILED"
            e.failure_reason = "Application restart interrupted the live runtime; partial recording retained unsigned."
            e.ended_at = utcnow()
            audit.record(db, actor_id="system", actor_role="system", action="experiment.interrupted", resource_type="experiment",
                         resource_id=e.id, experiment_id=e.id, outcome="failure", reason_code="APPLICATION_RESTART", commit=False)
            n += 1
    return n
