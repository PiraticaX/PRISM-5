"""Experiment runtime: the authoritative live simulation for one experiment.

One thread per active experiment ticks the GRAM-1 model at a fixed rate, samples registered
sources, applies laboratory fault tests, validates every record, maintains data-quality state,
evaluates advisories, records evidence and publishes role-filterable frames to the hub.
"""
from __future__ import annotations

import collections
import hashlib
import json
import logging
import math
import os
import secrets
import statistics
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable

import numpy as np
import psutil

from . import advisories
from .faults import FAULT_CASE_INDEX, ActiveFault, FaultInjector
from .model import MODEL_ID, MODEL_VERSION, SUBSYSTEM_CONDITIONS, Condition, GenericAircraftModel
from .recorder import Recorder
from .safety_controller import SafetyController
from .situation_advisories import CATEGORIES as _CAT_LABELS
from .situation import NavEstimator, TrafficSensing, terrain_awareness
from .sources import NODES, REDUNDANCY_GROUPS, SOURCE_INDEX, SOURCES, FixtureGenerator, SourceDef
from .validation import SCHEMA_VERSION, Validator, compute_mac

log = logging.getLogger("prism.runtime")

INSTRUMENT_GROUPS = {"IAS": ("IAS", "kt"), "ALT": ("ALT", "ft"), "VS": ("VS", "ft/min"), "PITCH": ("PITCH", "deg"),
                     "ROLL": ("ROLL", "deg"), "HDG": ("HDG", "deg")}
USABLE_FOR_DERIVATION = ("VALID", "DEGRADED", "UNCALIBRATED")
HEALTH_FEATURES = ["ENG-1.N1", "ENG-1.EGT", "ENG-1.OILP", "ENG-1.VIB", "ENG-2.N1", "ENG-2.EGT", "ENG-2.OILP", "ENG-2.VIB",
                   "HYD-A.P1", "HYD-B.P1", "ELEC.DCV", "ELEC.GEN1A", "ELEC.GEN2A"]


class Hub:
    """Thread-safe fan-out of frames to asyncio subscriber queues (coalescing when slow)."""

    def __init__(self):
        self._subs: dict[str, set] = collections.defaultdict(set)
        self._lock = threading.Lock()
        self.dropped = 0

    def subscribe(self, exp_id: str, loop, queue) -> None:
        with self._lock:
            self._subs[exp_id].add((loop, queue))

    def unsubscribe(self, exp_id: str, loop, queue) -> None:
        with self._lock:
            self._subs[exp_id].discard((loop, queue))

    def subscriber_count(self, exp_id: str) -> int:
        with self._lock:
            return len(self._subs.get(exp_id, ()))

    def publish(self, exp_id: str, msg: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs.get(exp_id, ()))
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(self._put, q, msg)
            except RuntimeError:
                pass

    def _put(self, q, msg) -> None:
        if q.full():
            try:
                q.get_nowait()
                self.dropped += 1
            except Exception:
                pass
        q.put_nowait(msg)


hub = Hub()


class RuntimeSink:
    """Persistence callbacks (implemented by services.experiments)."""

    def event(self, exp_id: str, ev: dict[str, Any]) -> None: ...
    def receipt(self, rec: dict[str, Any], evidence_obs: list[dict[str, Any]]) -> None: ...
    def retain(self, exp_id: str, obs: list[dict[str, Any]]) -> None: ...
    def fault_update(self, exp_id: str, res: dict[str, Any]) -> None: ...
    def finished(self, exp_id: str, failed: bool, reason: str) -> None: ...
    def next_receipt_id(self) -> str: ...
    def security_event(self, kind: str, detail: str, resource_id: str | None) -> None: ...


class ExperimentRuntime:
    def __init__(self, exp_id: str, config: dict[str, Any], seed: int, sink: RuntimeSink, recording_dir: Path | None,
                 health_model: Any = None, workspace_kind: str = "demonstration", tick_hz: float = 10.0):
        self.exp_id = exp_id
        self.cfg = config
        self.seed = int(seed)
        self.sink = sink
        self.workspace_kind = workspace_kind
        self.tick_hz = tick_hz
        self.dt = 1.0 / tick_hz
        self.model = GenericAircraftModel(config, self.seed)
        # Release 1.1: fictional world + deterministic weather attached to the model (TR-01, TR-05)
        from ..world import terrain as wt
        from ..world import weather as ww
        env_cfg = config.get("environment", {})
        spec = env_cfg.get("terrain_spec") or (wt.builtin_spec(env_cfg["terrain"]) if env_cfg.get("terrain") in wt.BUILTIN_WORLDS else None)
        self.world = wt.build(spec) if spec else None
        self.model.world = self.world
        self.model.weather = ww.WeatherField(self.model.env, config.get("weather"), self.world, self.seed)
        self.nav_estimator = NavEstimator()
        self.traffic_sensing = TrafficSensing(self.seed)
        self.nav: dict[str, Any] = {"mode": "UNAVAILABLE", "data_type": "UNAVAILABLE"}
        self.terrain_aw: dict[str, Any] = {"status": "UNAVAILABLE", "data_type": "UNAVAILABLE"}
        self.was_in_contact = False
        self.safety = SafetyController(self)
        # Release 1.1 timing observability (TR-10, TR-11): measured on this host, monotonic clock, milliseconds
        self.mono0 = time.perf_counter()
        self.wall0 = time.time()
        self.lat = {k: collections.deque(maxlen=2000) for k in ("capture_to_ingest", "ingest_to_validated", "validated_to_fusion",
                                                                 "fusion_to_send", "transport", "render", "total_server", "end_to_end")}
        self.client_reports: dict[str, dict[str, Any]] = {}
        self._tick_cap_mono = None
        self.fixtures = FixtureGenerator(self.seed)
        self.noise = np.random.default_rng(self.seed + 17)
        enabled = set(config.get("sources", {}).get("enabled") or [s.id for s in SOURCES])
        self.sources: dict[str, SourceDef] = {s.id: s for s in SOURCES if s.id in enabled}
        self.node_of = {s.id: s.node for s in SOURCES}
        self.plausible = {s.id: s.plausible for s in SOURCES}
        self.node_keys = {n: secrets.token_bytes(32) for n in NODES}  # per-run lab node keys; never exported
        self.validator = Validator(self.node_keys, SOURCE_INDEX)
        self.faults = FaultInjector(self.seed)
        self.health_model = health_model
        self.recorder = Recorder(recording_dir) if recording_dir is not None else None
        if self.recorder is not None:
            self.recorder.enabled = bool(config.get("recording", {}).get("enabled", True))
        self.state = "INITIALISED"
        self.lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.seq: dict[str, int] = {sid: 0 for sid in self.sources}
        self.next_due: dict[str, float] = {sid: 0.0 for sid in self.sources}
        self.obs_counter = 0
        self.latest: dict[str, dict[str, Any]] = {}
        self.status: dict[str, str] = {sid: "UNKNOWN" for sid in self.sources}
        self.status_since: dict[str, float] = {sid: 0.0 for sid in self.sources}
        self.last_accept_t: dict[str, float | None] = {sid: None for sid in self.sources}
        self.latest_age_on_receipt: dict[str, float] = {}
        self.last_nonvalid: dict[str, tuple[float, str]] = {}
        self.last_rejected: dict[str, float] = {}
        self.range_since: dict[str, float] = {}
        self.conflicts: set[str] = set()
        self.conflict_since: dict[str, float] = {}
        self.history: dict[str, collections.deque] = {sid: collections.deque(maxlen=600) for sid in self.sources}
        self.auth_failures: collections.deque = collections.deque()
        self.counters = collections.Counter()
        self.expected_records = 0.0
        self.events_buffer: collections.deque = collections.deque(maxlen=400)
        self.new_events: list[dict[str, Any]] = []
        self.active_adv: dict[str, dict[str, Any]] = {}
        self.receipts: collections.deque = collections.deque(maxlen=200)
        self.obs_ring: collections.OrderedDict = collections.OrderedDict()
        self.fuel_hist: collections.deque = collections.deque(maxlen=200)
        self.fuel_imbalance_since: float | None = None
        self.model_p_hist: collections.deque = collections.deque(maxlen=10)
        self.model_state = {"active": False, "since": None}
        self.tick_ms: collections.deque = collections.deque(maxlen=600)
        self.jitter_ms: collections.deque = collections.deque(maxlen=600)
        self.overruns = 0
        self.frame_seq = 0
        self.tick_count = 0
        self.env_revision = 1
        self.bookmarks: list[dict[str, Any]] = []
        self.not_applicable: dict[str, str] = {}     # source -> reason (no sample scheduled by design)
        self.suppressed: dict[str, str] = {}         # source -> reason (sample due but not delivered)
        self.proc = psutil.Process(os.getpid())
        self.proc.cpu_percent(None)
        psutil.cpu_percent(None)
        self._host_cache = {"t": -10.0, "cpu": None, "mem": None}
        self.last_frame: dict[str, Any] | None = None
        self.started_wall: float | None = None
        self.failure: str | None = None
        self.duration_s = float(config.get("duration_s", 600))
        self.planned_faults = sorted(config.get("planned_faults", []), key=lambda f: f["at_s"])
        self.planned_conditions = sorted(config.get("subsystem_conditions", []), key=lambda c: c["at_s"])
        self.pilot_sees_labels = bool(config.get("pilot_visibility", {}).get("show_fault_labels", False))

    # ================================================================== lifecycle
    def start(self) -> None:
        with self.lock:
            if self.state not in ("INITIALISED",):
                raise RuntimeError(f"cannot start from {self.state}")
            self.state = "RUNNING"
            self.started_wall = time.time()
            self._emit("simulation", "RUNTIME_STARTED", "Simulation runtime started.", data={"tick_hz": self.tick_hz})
            self._thread = threading.Thread(target=self._loop, name=f"prism-runtime-{self.exp_id}", daemon=True)
            self._thread.start()

    def pause(self) -> None:
        with self.lock:
            if self.state != "RUNNING":
                raise RuntimeError(f"cannot pause from {self.state}")
            self.state = "PAUSED"
            self._emit("simulation", "PAUSED", "Simulation paused.")

    def resume(self) -> None:
        with self.lock:
            if self.state != "PAUSED":
                raise RuntimeError(f"cannot resume from {self.state}")
            self.state = "RUNNING"
            self._emit("simulation", "RESUMED", "Simulation resumed.")

    def step(self, n: int) -> None:
        with self.lock:
            if self.state != "PAUSED":
                raise RuntimeError("step is only permitted while PAUSED")
            self._stepping = True
            try:
                k = max(1, min(n, 600))
                for i in range(k):
                    self._tick(time.perf_counter())
                    if i < k - 1:
                        self._build_frame()  # every stepped tick is recorded, as in real-time running
                self._emit("simulation", "STEPPED", f"Advanced {n} tick(s) while paused.", data={"ticks": n})
                self._publish(self._build_frame())
            finally:
                self._stepping = False

    def stop(self, reason: str = "operator stop") -> None:
        with self.lock:
            if self.state in ("STOPPED", "FAILED") or getattr(self, "_stop_called", False):
                return
            self._stop_called = True
            self._emit("simulation", "STOP_REQUESTED", f"Stop requested: {reason}.")
            prev = self.state
            self.state = "STOPPED"
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)
        self._finish(failed=False, reason=reason, prev_state=prev)

    def _finish(self, failed: bool, reason: str, prev_state: str = "") -> None:
        with self.lock:
            for f in self.faults.faults:
                if not f.ended:
                    self._end_fault(f, cleared=True)
            self.faults.shutdown()
            self._emit("simulation", "RUNTIME_FAILED" if failed else "RUNTIME_STOPPED",
                       f"Runtime {'failed' if failed else 'stopped'}: {reason}", severity="critical" if failed else "info")
            self._publish(self._build_frame())
            if self.recorder:
                self.recorder.flush()
        self.sink.finished(self.exp_id, failed, reason)

    # ================================================================== thread loop
    def _loop(self) -> None:
        period = self.dt
        next_t = time.perf_counter()
        last_pub = 0.0
        try:
            while not self._stop.is_set():
                now = time.perf_counter()
                if now < next_t:
                    time.sleep(min(next_t - now, 0.05))
                    continue
                self.jitter_ms.append((now - next_t) * 1000.0)
                with self.lock:
                    if self.state == "RUNNING":
                        self._tick(now)
                        self._publish(self._build_frame())
                        if self.model.t >= self.duration_s:
                            self._emit("simulation", "DURATION_REACHED", f"Planned duration {self.duration_s:.0f} s reached.")
                            self.state = "STOPPING"
                            threading.Thread(target=self.stop, args=("planned duration reached",), daemon=True).start()
                            next_t += period
                            continue
                    elif self.state == "PAUSED" and now - last_pub > 0.5:
                        self._publish(self._build_frame())
                        last_pub = now
                next_t += period
                if time.perf_counter() - next_t > period * 5:  # fell far behind; resynchronise, count overrun
                    self.overruns += 1
                    next_t = time.perf_counter()
        except Exception as exc:  # explicit failure, never hidden
            self.failure = f"{type(exc).__name__}: {exc}"
            log.error("runtime %s failed: %s\n%s", self.exp_id, exc, traceback.format_exc())
            with self.lock:
                self.state = "FAILED"
            self._finish(failed=True, reason=self.failure)

    # ================================================================== tick
    def _tick(self, wall_now: float) -> None:
        t0 = time.perf_counter()
        m = self.model
        m.step(self.dt)
        t = m.t
        self._tick_cap_mono = time.perf_counter()
        self._planned_actions(t)
        self._update_faults(t)
        raw = self._sample(t)
        delivered = self.faults.apply(raw, t, self.node_of, self.plausible)
        retained: list[dict[str, Any]] = []
        last_validated = None
        for rec in delivered:
            tags = rec.pop("_fault_tags", [])
            corrupt = rec.pop("_corrupt_mac", False)
            truth_v = rec.pop("_truth", None)
            sensor_anomaly = rec.pop("_sensor_anomaly", None)
            cap = rec.pop("_cap", None)
            ingest = time.perf_counter()
            sd = SOURCE_INDEX[rec["source_id"]]
            if "mac" not in rec:
                rec["mac"] = compute_mac(self.node_keys[sd.node], rec)
            if corrupt:
                rec["mac"] = "0" * 96
            rec["received_at"] = round(t, 4)
            res = self.validator.validate(rec, t)
            validated = time.perf_counter()
            last_validated = validated
            if cap is not None:
                self.lat["capture_to_ingest"].append((ingest - cap) * 1000.0)
                rec["_timing"] = {"capture_ms": round((cap - self.mono0) * 1000.0, 3), "ingest_ms": round((ingest - self.mono0) * 1000.0, 3),
                                  "validated_ms": round((validated - self.mono0) * 1000.0, 3)}
            self.lat["ingest_to_validated"].append((validated - ingest) * 1000.0)
            self._account(rec, res, tags, t)
            if self.recorder and rec.get("source_id") in self.sources:
                self.recorder.write("truth", {
                    "observation_id": rec.get("observation_id"), "source_id": rec.get("source_id"),
                    "measurement_time": rec.get("measurement_time"), "truth_value": truth_v, "sigma": sd.sigma,
                    "fault_labels": [f"{f.case_id}:{f.result_id}" for f in self.faults.faults if f.result_id in tags],
                    "sensor_anomaly": sensor_anomaly,
                    "data_type": "SIMULATED_REFERENCE"})
            if not res["accepted"] or res["validity"] != "VALID":
                retained.append(self._envelope(rec, res, "quarantine" if not res["accepted"] else "non-valid"))
        self._update_status(t)
        self._update_conflicts(t)
        self._situation(t)
        self.safety.update(t)
        if last_validated is not None:
            self.lat["validated_to_fusion"].append((time.perf_counter() - last_validated) * 1000.0)
        self.tick_count += 1
        if self.tick_count % max(1, int(round(self.tick_hz / 2))) == 0:
            self._fuel_balance_sample(t)
            self._health_model_step(t)
            self._advisories(t)
        if retained:
            self.sink.retain(self.exp_id, retained)
        dur = (time.perf_counter() - t0) * 1000.0
        self.tick_ms.append(dur)
        if dur > self.dt * 1000.0:
            self.overruns += 1

    def _situation(self, t: float) -> None:
        """Release 1.1 pilot situation products, computed from observations only (TR-12, TR-13, TR-20, TR-21)."""
        m = self.model
        self.nav = self.nav_estimator.update(self)
        ins = {g: self._instrument(g) for g in ("ALT", "HDG", "VS") if g in INSTRUMENT_GROUPS}
        self.terrain_aw = terrain_awareness(self, self.nav, ins)
        obs = self.traffic_sensing.step(self, self.nav, m.local_wx)
        if self.recorder and obs:
            for o in obs:
                self.recorder.write("tracks", {k: v for k, v in o.items() if k != "_truth"} | {"data_type": "SIMULATED_OBSERVATION"})
                self.recorder.write("truth", {"stream": "traffic_association", "t": o["t"], "source": o["source"],
                                              "truth_traffic_id": o["_truth"], "data_type": "SIMULATED_REFERENCE"})
        if m.terrain_contact and not self.was_in_contact:
            self._emit("simulation", "SIMULATION_TERRAIN_CONTACT",
                       "Simulation terrain-contact limit reached: the simplified model holds the aircraft 10 m above the fictional "
                       "terrain. This is a simulation boundary, not a modelled outcome.", severity="warning",
                       data={"contacts": m.terrain_contacts})
        self.was_in_contact = m.terrain_contact

    def _planned_actions(self, t: float) -> None:
        while self.planned_faults and self.planned_faults[0]["at_s"] <= t:
            pf = self.planned_faults.pop(0)
            self.inject_fault(pf["test_case_id"], pf["target"], int(pf.get("intensity", 50)), int(pf.get("duration_s", 15)),
                              "scenario-plan", _locked=True)
        while self.planned_conditions and self.planned_conditions[0]["at_s"] <= t:
            pc = self.planned_conditions.pop(0)
            self.apply_condition(pc["kind"], float(pc.get("intensity", 0.5)), pc.get("duration_s"), "scenario-plan", _locked=True)

    # ---------------------------------------------------------------- sampling
    def _host(self, t: float) -> dict[str, float]:
        if t - self._host_cache["t"] >= 1.0:
            self._host_cache = {"t": t, "cpu": psutil.cpu_percent(None), "mem": self.proc.memory_info().rss / 1e6}
        return self._host_cache

    def _sample(self, t: float) -> list[dict[str, Any]]:
        out = []
        cond_drift = self.model.cond("STRUCT_GAUGE_DRIFT")
        lab = self.model.lab
        for sid, sd in self.sources.items():
            if t + 1e-9 < self.next_due[sid]:
                continue
            self.next_due[sid] = max(self.next_due[sid] + sd.period_s, t - sd.period_s)
            avail = sd.availability(self.model) if sd.availability is not None else None
            if avail is not None and avail.startswith("NOT_APPLICABLE"):
                # no sample is scheduled by design (e.g. above sensor range): not expected, not missing
                self.not_applicable[sid] = avail.split(":", 1)[1]
                continue
            self.not_applicable.pop(sid, None)
            if avail is not None:                   # SUPPRESSED: due but not delivered -> counts as expected, becomes MISSING
                self.expected_records += 1
                self.suppressed[sid] = avail.split(":", 1)[1]
                continue
            self.suppressed.pop(sid, None)
            # Expected = scheduled emission slots (faults drop records after this point), so accepted
            # can never exceed expected and availability stays within 0-100 %.
            self.expected_records += 1
            self.seq[sid] += 1
            self.obs_counter += 1
            payload_ref = None
            truth_v: float | None = None
            sensor_anomaly: str | None = None
            if sd.getter is not None:
                truth_v = float(sd.getter(self.model))
                v = truth_v + (float(self.noise.normal(0, sd.sigma)) if sd.sigma else 0.0)
                if sd.extra.get("circular"):
                    v %= 360.0
                    truth_v %= 360.0
                if sid == "STRUCT.STRAIN" and cond_drift:
                    v += cond_drift.intensity * 4.0 * cond_drift.progress(t)
                    sensor_anomaly = "STRUCT_GAUGE_DRIFT"
                elif sd.extra.get("noise_model") == "random_walk":      # INS: declared random-walk drift is sensor error
                    v += self.model.ins_drift[0 if sid.endswith(".X") else 1]
                elif sid.startswith("NAV-GNSS.") and (lab["gnss_noise_mult"] != 1.0 or lab["gnss_bias_m"]):
                    v += (lab["gnss_noise_mult"] - 1.0) * float(self.noise.normal(0, sd.sigma))
                    v += lab["gnss_bias_m"] * {"NAV-GNSS.X": 1.0, "NAV-GNSS.Y": 0.6, "NAV-GNSS.ALT": 0.3}[sid]
                    sensor_anomaly = "GNSS_DEGRADATION"
            elif sid.startswith("CMP."):
                h = self._host(t)
                v = {"CMP.CPU": h["cpu"], "CMP.MEM": h["mem"],
                     "CMP.TICK": (statistics.fmean(list(self.tick_ms)[-10:]) if self.tick_ms else 0.0)}[sid]
                v = float(v if v is not None else 0.0)
            else:
                fv = self.fixtures.value(sid, t)
                if isinstance(fv, np.ndarray):
                    data = fv.tobytes()
                    payload_ref = self.recorder.write_blob(sid, data) if self.recorder else None
                    payload_ref = payload_ref or f"unrecorded:{len(data)}B"
                    v = float(fv.mean())
                else:
                    v = float(fv)
            rec = {"schema_version": SCHEMA_VERSION, "observation_id": f"OB-{self.exp_id[4:]}-{self.obs_counter:08d}",
                   "experiment_id": self.exp_id, "source_id": sid, "source_type": sd.source_type,
                   "measurement_time": round(t, 4), "sequence_number": self.seq[sid], "value": v, "unit": sd.unit,
                   "coordinate_frame": sd.coordinate_frame, "validity": "UNKNOWN",
                   "uncertainty_reference": f"UNC-{sid}-sigma={sd.sigma}", "calibration_reference": sd.calibration_reference,
                   "payload_reference": payload_ref,
                   "_truth": truth_v, "_sensor_anomaly": sensor_anomaly, "_cap": time.perf_counter()}
            out.append(rec)
        return out

    # ---------------------------------------------------------------- accounting
    def _envelope(self, rec: dict[str, Any], res: dict[str, Any], reason: str) -> dict[str, Any]:
        env = {k: rec.get(k) for k in ("observation_id", "experiment_id", "source_id", "schema_version", "source_type",
                                       "sequence_number", "measurement_time", "received_at", "unit", "calibration_reference",
                                       "coordinate_frame", "uncertainty_reference", "payload_reference")}
        env.update({"validity": res["validity"], "accepted": res["accepted"], "quality_flags": res["quality_flags"],
                    "rejection_reasons": res["rejection_reasons"], "processing_history": res["processing_history"],
                    "payload": {"value": rec.get("value") if isinstance(rec.get("value"), (int, float, type(None))) else str(rec.get("value"))},
                    "retained_reason": reason})
        if rec.get("_timing"):
            env["timing"] = rec["_timing"]
            env["payload"]["timing_ms"] = rec["_timing"]
        if env["schema_version"] is None:
            env["schema_version"] = "?"
        if env["source_type"] is None:
            env["source_type"] = "?"
        return env

    def _account(self, rec: dict[str, Any], res: dict[str, Any], tags: list[str], t: float) -> None:
        sid = rec.get("source_id")
        c = self.counters
        c["received"] += 1
        if res["accepted"]:
            c["accepted"] += 1
        else:
            c["rejected"] += 1
            if sid in self.sources and res["validity"] == "INVALID":
                self.last_rejected[sid] = t
        c["validity:" + res["validity"]] += 1
        for fl in res["quality_flags"]:
            if fl == "DUPLICATE":
                c["duplicate"] += 1
            elif fl == "OUT_OF_ORDER":
                c["out_of_order"] += 1
            elif fl == "AUTH_FAIL":
                c["auth_failures"] += 1
                self.auth_failures.append((t, sid, rec.get("observation_id")))
        if res["validity"] == "STALE":
            c["stale"] += 1
        # detection attribution for fault tests
        if tags:
            flagged = (not res["accepted"]) or res["validity"] != "VALID"
            for f in self.faults.faults:
                if f.result_id in tags and flagged:
                    f.detected += 1
                    if f.first_detection_s is None:
                        f.first_detection_s = t
        env = self._envelope(rec, res, "ring")
        self.obs_ring[rec["observation_id"]] = env
        if len(self.obs_ring) > 20000:
            self.obs_ring.popitem(last=False)
        if self.recorder:
            self.recorder.write("observations", env)
        if res["accepted"] and sid in self.sources:
            age = float(rec["received_at"]) - float(rec["measurement_time"])
            self.latest_age_on_receipt[sid] = age
            if res["validity"] != "VALID":
                self.last_nonvalid[sid] = (t, res["validity"])
            if res.get("use_as_latest", True):
                self.latest[sid] = {"value": rec["value"], "unit": rec["unit"], "validity": res["validity"],
                                    "observation_id": rec["observation_id"], "measurement_time": float(rec["measurement_time"]),
                                    "received_at": float(rec["received_at"]), "flags": res["quality_flags"]}
                self.last_accept_t[sid] = t
                self.history[sid].append((round(float(rec["measurement_time"]), 2), rec["value"], res["validity"]))

    def _set_status(self, sid: str, st: str, t: float) -> None:
        prev = self.status.get(sid)
        if prev == st:
            return
        self.status[sid] = st
        self.status_since[sid] = t
        if prev is None or (prev == "UNKNOWN" and st == "VALID"):
            return
        sev = "info" if st == "VALID" else ("caution" if st in ("STALE", "DEGRADED", "UNCALIBRATED", "CONFLICTING") else "warning")
        if st == "MISSING":
            self.counters["missing_transitions"] += 1
        self._emit("quality", "SOURCE_STATUS_CHANGED", f"{sid}: {prev} -> {st}", severity=sev,
                   data={"source_id": sid, "from": prev, "to": st})

    def _update_status(self, t: float) -> None:
        for sid, sd in self.sources.items():
            if sid in self.not_applicable:
                self._set_status(sid, "NOT_APPLICABLE", t)
                continue
            last = self.last_accept_t[sid]
            if self.status.get(sid) == "NOT_APPLICABLE" and (last is None or t - last > sd.freshness_s):
                self.last_accept_t[sid] = last = t    # restart the freshness clock when the source becomes applicable
                if sid not in self.latest:
                    continue
            if last is None:
                if t > sd.freshness_s + 0.5:
                    self._set_status(sid, "MISSING", t)
                continue
            if t - last > sd.freshness_s:
                rj = self.last_rejected.get(sid)
                # records are arriving but every recent one was rejected as invalid: INVALID, not MISSING
                self._set_status(sid, "INVALID" if rj is not None and t - rj <= sd.freshness_s else "MISSING", t)
                continue
            if sid not in self.latest:
                continue
            lv = self.latest[sid]
            st = lv["validity"]
            nv = self.last_nonvalid.get(sid)
            if st == "VALID" and nv is not None and t - nv[0] < 1.0:
                st = nv[1]  # hysteresis: status returns to VALID only after 1 s without non-valid records
            grp = sd.redundancy_group
            if grp and grp in self.conflicts and st in USABLE_FOR_DERIVATION:
                st = "CONFLICTING"
            self._set_status(sid, st, t)
            if sd.nominal_key and isinstance(lv["value"], (int, float)):
                from .model import NOMINAL_RANGES
                lo, hi, _ = NOMINAL_RANGES[sd.nominal_key]
                if lo <= lv["value"] <= hi:
                    self.range_since.pop(sid, None)
                else:
                    self.range_since.setdefault(sid, t)

    def _update_conflicts(self, t: float) -> None:
        for grp, sids in REDUNDANCY_GROUPS.items():
            vals = []
            for s in sids:
                lv = self.latest.get(s)
                if lv and s in self.sources and self.last_accept_t[s] is not None and \
                        t - self.last_accept_t[s] <= self.sources[s].freshness_s and lv["validity"] in USABLE_FOR_DERIVATION:
                    vals.append(lv["value"])
            if len(vals) < 2:
                self.conflict_since.pop(grp, None)
                if grp in self.conflicts:
                    self.conflicts.discard(grp)
                    self._emit("quality", "CONFLICT_UNRESOLVABLE", f"{grp}: fewer than two usable sources; conflict check suspended.")
                continue
            d = abs(vals[0] - vals[1])
            if SOURCE_INDEX[sids[0]].extra.get("circular"):
                d = min(d, 360 - d)
            tol = SOURCE_INDEX[sids[0]].conflict_tolerance
            if d > tol:
                since = self.conflict_since.setdefault(grp, t)
                if t - since >= 1.0 and grp not in self.conflicts:
                    self.conflicts.add(grp)
                    self._emit("quality", "CONFLICT_DETECTED", f"{grp}: redundant measurements disagree by {d:.2f} (tolerance {tol}).",
                               severity="caution", data={"group": grp, "difference": d, "tolerance": tol})
            else:
                self.conflict_since.pop(grp, None)
                if grp in self.conflicts:
                    self.conflicts.discard(grp)
                    self._emit("quality", "CONFLICT_CLEARED", f"{grp}: redundant measurements agree within tolerance.")

    # ---------------------------------------------------------------- fuel & health model
    def _fuel_balance_sample(self, t: float) -> None:
        q = [self.latest.get(f"FUEL-{k}.QTY") for k in ("L", "C", "R")]
        f = [self.latest.get(f"FUEL-{k}.FF") for k in ("1", "2")]
        ok = all(x and self.status.get(f"FUEL-{k}.QTY") in ("VALID", "DEGRADED") for x, k in zip(q, "LCR")) and \
            all(x and self.status.get(f"FUEL-{k}.FF") in ("VALID", "DEGRADED") for x, k in zip(f, "12"))
        if not ok:
            self.fuel_hist.clear()
            return
        self.fuel_hist.append((t, sum(x["value"] for x in q), sum(x["value"] for x in f)))
        imb = abs(q[0]["value"] - q[2]["value"])
        if imb > 300:
            self.fuel_imbalance_since = self.fuel_imbalance_since or t
        else:
            self.fuel_imbalance_since = None

    def fuel_balance(self) -> dict[str, Any] | None:
        h = list(self.fuel_hist)
        if len(h) < 4:
            return None
        end = h[-1]
        start = next((x for x in h if end[0] - x[0] <= 60.0), h[0])
        window = end[0] - start[0]
        if window <= 0:
            return None
        pts = [x for x in h if x[0] >= start[0]]
        flow_used = 0.0
        for a, b in zip(pts, pts[1:]):
            flow_used += (a[2] + b[2]) / 2.0 / 3600.0 * (b[0] - a[0])
        qty_drop = start[1] - end[1]
        sigma = math.sqrt(2 * 3 * 4.0 ** 2) / math.sqrt(3) + 1.0  # averaged tank noise + flow integration allowance
        return {"window_s": round(window, 1), "qty_drop_kg": round(qty_drop, 2), "flow_used_kg": round(flow_used, 2),
                "discrepancy_kg": round(qty_drop - flow_used, 2), "sigma_kg": round(sigma, 2), "data_type": "ESTIMATED"}

    def health_features(self) -> tuple[list[float] | None, list[dict[str, Any]]]:
        vals, ev = [], []
        for sid in HEALTH_FEATURES:
            lv = self.latest.get(sid)
            if lv is None or self.status.get(sid) not in ("VALID", "DEGRADED", "CONFLICTING"):
                return None, []
            vals.append(float(lv["value"]))
            ev.append({"source_id": sid, "observation_id": lv["observation_id"], "value": lv["value"], "unit": lv["unit"],
                       "validity": self.status.get(sid), "measurement_time": lv["measurement_time"]})
        return vals, ev

    def _health_model_step(self, t: float) -> None:
        self._model_drafts = []
        hm = self.health_model
        if hm is None:
            return
        x, ev = self.health_features()
        if x is None:
            self.model_p_hist.append(None)
            return
        p = float(hm.predict_proba([x])[0])
        self.model_p_hist.append(p)
        recent = [v for v in list(self.model_p_hist)[-6:]]
        if all(v is not None and v >= 0.5 for v in recent) and len(recent) == 6:
            self._model_drafts.append(advisories.Draft(
                key="model:health", category="subsystem-health", advisory_type="HEALTH_MODEL_INDICATION", severity="caution",
                title="Research health model indicates anomalous subsystem pattern", subsystem="engine/hydraulic/electrical",
                evidence=ev, missing=["The research model does not identify a specific cause."],
                limitations=["Research model trained on synthetic GRAM-1 data only; not validated for any aircraft.",
                             f"Model probability {p:.2f} is a research score, not calibrated operational confidence."],
                explanation=f"Active research model {hm.model_id} v{hm.version} scored {p:.2f} (>= 0.50) for 3 s.",
                uncertainty=f"Evaluation calibration error (ECE) on held-out synthetic set: {hm.metrics.get('calibration_error', 'UNKNOWN')}.",
                model_id=hm.model_id, model_version=hm.version, params={"p": p}))

    # ---------------------------------------------------------------- advisories
    def _advisories(self, t: float) -> None:
        view = _View(self, t)
        drafts = advisories.evaluate(view)
        current = {d.key: d for d in drafts}
        for key, d in current.items():
            if key in self.active_adv:
                continue
            rid = self.sink.next_receipt_id()
            ind = advisories.independent_check(d, {s.id: s.nominal_key for s in SOURCES})
            body = {"receipt_id": rid, "experiment_id": self.exp_id, "sim_time_s": round(t, 3), "advisory_category": d.category,
                    "advisory_type": d.advisory_type, "severity": d.severity, "title": d.title, "subsystem": d.subsystem,
                    "observations": d.evidence,
                    "evidence_ids": [e.get("observation_id") for e in d.evidence if e and e.get("observation_id")],
                    "missing_information": d.missing, "data_quality_limitations": d.limitations, "model_id": d.model_id,
                    "model_version": d.model_version, "independent_validation": ind, "explanation": d.explanation,
                    "uncertainty": d.uncertainty,
                    "extensions": {"evidence_class": d.evidence_class, "assumptions": d.assumptions, "projection": d.projection,
                                   "safety_options": [{"id": f"OPT-{i + 1}", "text": o} for i, o in enumerate(d.options)],
                                   "options_note": "Options for the pilot's own review. Not commands; nothing is executed automatically.",
                                   "category_label": _CAT_LABELS.get(d.category, d.category)}}
            body["record_hash"] = hashlib.sha384(json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
            body["created_at_wall"] = time.time()
            self.active_adv[key] = body
            self.receipts.append(body)
            ev_obs = [self.obs_ring[i] for i in body["evidence_ids"] if i in self.obs_ring]
            self.sink.receipt(body, ev_obs)
            self._emit("advisory", "ADVISORY_ISSUED", f"{rid}: {d.title}", severity=d.severity,
                       data={"receipt_id": rid, "key": key, "independent_validation": ind["result"]})
        for key in list(self.active_adv):
            if key not in current:
                b = self.active_adv.pop(key)
                b["cleared_at_sim_s"] = round(t, 3)
                self._emit("advisory", "ADVISORY_CLEARED", f"{b['receipt_id']}: condition no longer present.",
                           data={"receipt_id": b["receipt_id"], "key": key})

    # ---------------------------------------------------------------- faults & conditions
    def inject_fault(self, case_id: str, target: str, intensity_pct: int, duration_s: int, initiated_by: str,
                     result_id: str | None = None, _locked: bool = False) -> ActiveFault:
        case = FAULT_CASE_INDEX.get(case_id)
        if case is None:
            raise ValueError(f"unknown fault test case {case_id}")
        if intensity_pct % 5 != 0 or not 0 <= intensity_pct <= 100:
            raise ValueError("intensity must be 0-100 in 5% increments")
        if not 1 <= duration_s <= 60:
            raise ValueError("duration must be 1-60 s")
        tk = case["target_kind"]
        if tk == "source" and target not in self.sources:
            raise ValueError(f"unknown or disabled source {target}")
        if tk == "node" and target not in NODES:
            raise ValueError(f"unknown node {target}")
        if tk == "service" and target not in ("ecop", "research", "crypto"):
            raise ValueError("service target must be one of ecop, research, crypto")
        if case_id == "FT-CONS-01" and not SOURCE_INDEX[target].redundancy_group:
            raise ValueError("conflicting-measurement test requires a source in a redundant pair")
        ctx = self.lock if not _locked else _Null()
        with ctx:
            f = ActiveFault(result_id=result_id or f"FTR-{secrets.token_hex(5).upper()}", case_id=case_id, category=case["category"],
                            target=target, intensity=intensity_pct / 100.0, start_s=self.model.t, duration_s=float(duration_s),
                            initiated_by=initiated_by)
            self.faults.faults.append(f)
            self.faults.start_platform_fault(f)
            if f.category == "storage" and self.recorder:
                self.recorder.fail_writes = True
            msg = f"Fault test {case_id} ({case['name']}) on {target} at {intensity_pct}% for {duration_s} s."
            self._emit("fault", "FAULT_TEST_STARTED", msg, severity="caution", pilot_visible=self.pilot_sees_labels,
                       data={"result_id": f.result_id, "case_id": case_id, "target": target, "intensity_pct": intensity_pct,
                             "duration_s": duration_s, "initiated_by": initiated_by})
            self.sink.fault_update(self.exp_id, self._fault_result(f, status="active"))
            return f

    def clear_faults(self, by: str) -> int:
        with self.lock:
            n = 0
            for f in self.faults.faults:
                if not f.ended and f.active(self.model.t):
                    self._end_fault(f, cleared=True)
                    n += 1
            self._emit("fault", "FAULTS_CLEARED", f"{n} active fault test(s) cleared by {by}.", pilot_visible=self.pilot_sees_labels)
            return n

    def _update_faults(self, t: float) -> None:
        for f in self.faults.faults:
            if not f.ended and t >= f.start_s + f.duration_s:
                self._end_fault(f, cleared=False)
        for f in self.faults.faults:
            if f.ended and f.case_id not in ("FT-COMP-01", "FT-MEM-01", "FT-STOR-01", "FT-SVC-01") and not getattr(f, "_recovered", False):
                srcs = f.affected_sources or ({s for s, sd in self.sources.items() if sd.node == f.target} if f.category == "connectivity" else {f.target})
                if srcs and all(self.status.get(s) == "VALID" for s in srcs if s in self.sources):
                    f._recovered = True  # type: ignore[attr-defined]
                    rec_t = t - (f.start_s + f.duration_s)
                    f.notes.append(f"recovered: all affected sources VALID {rec_t:.1f} s after fault end")
                    self.sink.fault_update(self.exp_id, self._fault_result(f, status="completed", recovery=f"Recovered: affected sources VALID {rec_t:.1f} s after test end."))
                    self._emit("fault", "FAULT_RECOVERY_CONFIRMED", f"{f.result_id}: sources recovered {rec_t:.1f} s after test end.",
                               pilot_visible=self.pilot_sees_labels)

    def _end_fault(self, f: ActiveFault, cleared: bool) -> None:
        f.ended = True
        self.faults.end_platform_fault(f)
        if f.category == "storage" and self.recorder and self.faults.storage_fault is None:
            self.recorder.fail_writes = False
        self._emit("fault", "FAULT_TEST_ENDED", f"Fault test {f.result_id} {'cleared' if cleared else 'completed'}.",
                   pilot_visible=self.pilot_sees_labels, data={"result_id": f.result_id})
        self.sink.fault_update(self.exp_id, self._fault_result(f, status="cleared" if cleared else "completed"))

    def _fault_result(self, f: ActiveFault, status: str, recovery: str | None = None) -> dict[str, Any]:
        case = FAULT_CASE_INDEX[f.case_id]
        detection, containment, notification = None, None, None
        t = self.model.t
        if f.category in ("availability", "connectivity") or f.case_id == "FT-TEMP-02":
            srcs = sorted(f.affected_sources)
            went_missing = [s for s in srcs if any(e["kind"] == "SOURCE_STATUS_CHANGED" and e["data"].get("source_id") == s
                                                    and e["data"].get("to") == "MISSING" and e["sim_time_s"] >= f.start_s
                                                    for e in self.events_buffer)]
            detection = (f"{len(went_missing)}/{len(srcs)} affected source(s) transitioned to MISSING" if srcs
                         else "No records were affected (intensity 0 or no samples).")
            containment = "Absent observations are displayed UNAVAILABLE; no substitution with zero or last value."
            notification = "SOURCE_STATUS_CHANGED events and (for critical sources >= 2 s) a decision receipt."
        elif f.category in ("computation", "memory"):
            detection = "Measured via CMP.CPU / CMP.MEM / CMP.TICK host observations; see observations window."
            containment = "Simulation continues; tick overruns are counted and reported." if f.category == "computation" else \
                "Ballast is released at test end."
            notification = "Host measurements visible in SYS tab and Command Centre."
        elif f.category == "storage":
            rc = self.recorder.completeness() if self.recorder else {}
            detection = f"Recording write failures: {rc.get('write_failures')}"
            containment = "Simulation continues; recording completeness is reduced and reported in manifest."
            notification = "RECORDING_WRITE_FAILED events; completeness shown in recording status."
        elif f.category == "application":
            detection = f"Service '{f.target}' reported UNAVAILABLE in health and returns HTTP 503 SERVICE_INTERRUPTED_TEST."
            containment = "Other services unaffected."
            notification = "System tab service status."
        elif f.category == "consistency":
            grp = SOURCE_INDEX[f.target].redundancy_group
            hits = [e for e in self.events_buffer if e["kind"] == "CONFLICT_DETECTED" and e["data"].get("group") == grp
                    and e["sim_time_s"] >= f.start_s]
            detection = (f"Redundant group {grp} flagged CONFLICTING {hits[0]['sim_time_s'] - f.start_s:.2f} s after start."
                         if hits else f"Redundant group {grp} not flagged: injected bias did not exceed tolerance "
                         f"{SOURCE_INDEX[f.target].conflict_tolerance} {SOURCE_INDEX[f.target].unit} (or test still active).")
            containment = "Displayed value marked CONFLICTING (mean of sources, not confirmed); decision receipt issued after onset."
            notification = "CONFLICT_DETECTED event; ADVISORY_ISSUED with independent check."
        else:
            detection = f"{f.detected}/{f.affected} affected record(s) flagged by the validator." if f.affected else "No records affected."
            if f.case_id == "FT-ORDER-01":
                detection += " (Each duplicated record yields one original, expected VALID, and one duplicate, expected rejected.)"
            if f.case_id == "FT-ORDER-02":
                detection += " (Swapping two records displaces one; only the late record is expected to be flagged.)"
            if f.first_detection_s is not None:
                detection += f" First detection {f.first_detection_s - f.start_s:.2f} s after start."
            containment = "Rejected records quarantined and excluded from derived values; non-VALID accepted records labelled."
            notification = "Quality events, CONF/SENSE tab status and decision receipts where rules apply."
        return {"id": f.result_id, "test_case_id": f.case_id, "initiated_by": f.initiated_by, "target": f.target,
                "intensity_pct": int(round(f.intensity * 100)), "duration_s": int(f.duration_s), "sim_start_s": f.start_s,
                "sim_end_s": (f.start_s + f.duration_s) if status != "active" else None, "status": status,
                "affected_records": f.affected, "detected_records": f.detected, "detection": detection,
                "containment": containment, "notification": notification, "recovery": recovery,
                "observations": {"affected_sources": sorted(f.affected_sources), "notes": f.notes, "sim_time_now": t,
                                 "expected_detection": case["expected_detection"]}}

    def apply_condition(self, kind: str, intensity: float, duration_s: float | None, by: str, _locked: bool = False) -> Condition:
        if kind not in SUBSYSTEM_CONDITIONS:
            raise ValueError(f"unknown subsystem condition {kind}")
        if not 0.0 < intensity <= 1.0:
            raise ValueError("intensity must be in (0, 1]")
        ctx = self.lock if not _locked else _Null()
        with ctx:
            c = Condition(id=f"CND-{secrets.token_hex(4).upper()}", kind=kind, intensity=intensity, start_s=self.model.t,
                          duration_s=float(duration_s) if duration_s else None, initiated_by=by)
            self.model.conditions.append(c)
            self._emit("controller", "SUBSYSTEM_CONDITION_APPLIED", f"{SUBSYSTEM_CONDITIONS[kind]['label']} applied (intensity {intensity:.2f}).",
                       pilot_visible=self.pilot_sees_labels, data={"condition_id": c.id, "kind": kind, "intensity": intensity,
                                                                  "duration_s": duration_s, "by": by})
            return c

    def clear_condition(self, cid: str | None, by: str) -> int:
        with self.lock:
            n = 0
            for c in self.model.conditions:
                if (cid is None or c.id == cid) and c.active(self.model.t):
                    c.duration_s = max(0.0, self.model.t - c.start_s)
                    n += 1
            self._emit("controller", "SUBSYSTEM_CONDITION_CLEARED", f"{n} subsystem condition(s) cleared by {by}.",
                       pilot_visible=self.pilot_sees_labels)
            return n

    def set_environment(self, changes: dict[str, Any], by: str) -> dict[str, Any]:
        with self.lock:
            before = {k: self.model.env.get(k) for k in changes}
            self.model.env.update(changes)
            self.env_revision += 1
            self._emit("controller", "ENVIRONMENT_CHANGED", f"Environment revision {self.env_revision}: " +
                       ", ".join(f"{k}={v}" for k, v in changes.items()), data={"before": before, "after": changes, "by": by,
                                                                                "revision": self.env_revision})
            return {"revision": self.env_revision, "environment": dict(self.model.env)}

    def set_flight_command(self, altitude_m: float | None, ias_kt: float | None, heading_deg: float | None, by: str) -> dict[str, Any]:
        with self.lock:
            tgt = self.model.set_command(altitude_m, ias_kt, heading_deg)
            ap = self._autopilot(tgt)
            self._emit("flight", "FLIGHT_COMMAND", f"Autopilot targets selected: {ap['altitude_ft']:.0f} ft, {ap['ias_kt']:.0f} kt, "
                       f"heading {ap['heading_deg']:03.0f}.", data={**ap, "by": by})
            return ap

    def clear_flight_command(self, by: str) -> dict[str, Any]:
        with self.lock:
            ap = self._autopilot(self.model.clear_command())
            self._emit("flight", "FLIGHT_PLAN_RESUMED", "Autopilot returned to the scenario flight plan.", data={**ap, "by": by})
            return ap

    @staticmethod
    def _autopilot(tgt: dict[str, Any]) -> dict[str, Any]:
        return {"mode": tgt.get("mode", "FLIGHT_PLAN"), "altitude_ft": round(float(tgt.get("altitude_m", 0.0)) / 0.3048, 0),
                "ias_kt": round(float(tgt.get("ias_kt", 0.0)), 1), "heading_deg": round(float(tgt.get("heading_deg", 0.0)) % 360.0, 1),
                "data_type": "COMMANDED"}

    def set_traffic(self, n: int, by: str) -> None:
        with self.lock:
            self.model.set_traffic_count(n)
            self._emit("controller", "TRAFFIC_CHANGED", f"Neutral synthetic traffic count set to {n}.", data={"count": n, "by": by})

    def bookmark(self, label: str, by: str) -> dict[str, Any]:
        with self.lock:
            b = {"sim_time_s": round(self.model.t, 3), "label": label, "by": by}
            self.bookmarks.append(b)
            self._emit("bookmark", "BOOKMARK", label, data=b)
            return b

    def review_option(self, receipt_id: str, option_id: str, decision: str, note: str, by: str) -> dict[str, Any]:
        """Record the pilot's review of a listed safety option. Recording only: nothing is executed."""
        with self.lock:
            b = next((x for x in self.receipts if x["receipt_id"] == receipt_id), None)
            if b is None:
                raise KeyError("receipt")
            opt = next((o for o in b["extensions"]["safety_options"] if o["id"] == option_id), None)
            if opt is None:
                raise KeyError("option")
            review = {"decision": decision, "note": note, "by": by, "sim_time_s": round(self.model.t, 3)}
            # the issued receipt (hashed) is never modified: reviews are kept alongside it
            b.setdefault("option_reviews", {})[option_id] = review
            opt = {"id": option_id, "text": opt["text"], "review": review}
            self._emit("advisory", "SAFETY_OPTION_REVIEWED", f"{receipt_id} {option_id} reviewed: {decision}.",
                       data={"receipt_id": receipt_id, "option_id": option_id, "decision": decision})
            return {"receipt_id": receipt_id, "option": opt}

    def acknowledge(self, receipt_id: str, by: str) -> None:
        with self.lock:
            self._emit("advisory", "ADVISORY_ACKNOWLEDGED", f"{receipt_id} acknowledged by {by}; condition is not resolved by acknowledgement.",
                       data={"receipt_id": receipt_id, "by": by})

    def service_interrupted(self, service: str) -> bool:
        return service in self.faults.service_interruptions

    # ---------------------------------------------------------------- events & frames
    def _emit(self, layer: str, kind: str, message: str, severity: str = "info", pilot_visible: bool = True,
              data: dict[str, Any] | None = None) -> None:
        ev = {"experiment_id": self.exp_id, "sim_time_s": round(self.model.t, 3), "wall_time": time.time(), "layer": layer,
              "kind": kind, "severity": severity, "message": message, "pilot_visible": pilot_visible, "data": data or {}}
        self.events_buffer.append(ev)
        self.new_events.append(ev)
        if self.recorder:
            ok = self.recorder.write("events", ev)
            if not ok and self.recorder.fail_writes and kind != "RECORDING_WRITE_FAILED":
                self.counters["recording_write_failures_events"] += 1
        self.sink.event(self.exp_id, ev)

    def _instrument(self, grp: str) -> dict[str, Any]:
        sids = [s for s in REDUNDANCY_GROUPS.get(grp, []) if s in self.sources]
        unit = INSTRUMENT_GROUPS.get(grp, (grp, ""))[1]
        usable = [s for s in sids if self.status.get(s) in USABLE_FOR_DERIVATION + ("CONFLICTING",)]
        if not usable:
            stale = [s for s in sids if self.status.get(s) == "STALE" and s in self.latest]
            if stale:
                lv = self.latest[stale[0]]
                return {"value": lv["value"], "unit": unit, "validity": "STALE", "data_type": "SIMULATED_OBSERVATION",
                        "sources": stale, "observation_ids": [lv["observation_id"]], "age_s": round(self.model.t - lv["measurement_time"], 2)}
            return {"value": None, "unit": unit, "validity": "MISSING", "data_type": "UNAVAILABLE", "sources": sids,
                    "observation_ids": [], "age_s": None}
        vals = [self.latest[s]["value"] for s in usable]
        if SOURCE_INDEX[usable[0]].extra.get("circular") and len(vals) == 2:
            a, b = vals
            d = ((b - a + 180) % 360) - 180
            value = (a + d / 2) % 360
        else:
            value = sum(vals) / len(vals)
        if grp in self.conflicts:
            validity = "CONFLICTING"
        elif len(usable) < len(sids):
            validity = "DEGRADED"
        else:
            worst = {self.status.get(s) for s in usable}
            validity = "UNCALIBRATED" if "UNCALIBRATED" in worst else ("DEGRADED" if "DEGRADED" in worst else "VALID")
        ages = [self.model.t - self.latest[s]["measurement_time"] for s in usable]
        return {"value": value, "unit": unit, "validity": validity, "data_type": "DERIVED" if len(usable) > 1 else "SIMULATED_OBSERVATION",
                "sources": usable, "observation_ids": [self.latest[s]["observation_id"] for s in usable], "age_s": round(max(ages), 2),
                "flags": ["SINGLE_SOURCE"] if len(usable) == 1 and len(sids) > 1 else [],
                "fusion": self._fusion(grp, usable, validity)}

    def _fusion(self, grp: str, usable: list[str], validity: str) -> dict[str, Any]:
        """Live conservative fusion (TR-13): inverse-variance only when sources agree and are time-aligned;
        otherwise the fused value is WITHHELD (never silently averaged into a single number)."""
        sds = [SOURCE_INDEX[s] for s in usable]
        circ = bool(sds[0].extra.get("circular"))
        assumptions = ["independent errors with the declared sigma", "sources time-aligned within one sample period",
                       "no common-mode error (not verifiable from these observations)"]
        if validity == "CONFLICTING":
            return {"method": "WITHHELD", "value": None, "reason": "redundant sources disagree beyond tolerance", "assumptions": assumptions,
                    "data_type": "UNAVAILABLE"}
        if len(usable) == 1:
            sd = sds[0]
            return {"method": "SINGLE_SOURCE", "value": self.latest[usable[0]]["value"], "sigma": sd.sigma,
                    "contributions": {usable[0]: 1.0}, "assumptions": assumptions[:1], "data_type": "SIMULATED_OBSERVATION",
                    "note": "no redundancy available: no cross-check is possible"}
        times = [self.latest[s]["measurement_time"] for s in usable]
        skew = max(times) - min(times)
        tol = max(sd.period_s for sd in sds) + 1e-6
        if skew > tol:
            return {"method": "WITHHELD", "value": None, "reason": f"time misalignment {skew:.2f} s exceeds {tol:.2f} s",
                    "time_skew_s": round(skew, 3), "assumptions": assumptions, "data_type": "UNAVAILABLE"}
        w = [1.0 / max(sd.sigma, 1e-6) ** 2 for sd in sds]
        sw = sum(w)
        vals = [self.latest[s]["value"] for s in usable]
        if circ:
            ref = vals[0]
            rel = [((v - ref + 180.0) % 360.0) - 180.0 for v in vals]
            fused = (ref + sum(wi * r for wi, r in zip(w, rel)) / sw) % 360.0
            resid = [(((v - fused + 180.0) % 360.0) - 180.0) for v in vals]
        else:
            fused = sum(wi * v for wi, v in zip(w, vals)) / sw
            resid = [v - fused for v in vals]
        sigma = math.sqrt(1.0 / sw)
        nres = [r / sd.sigma if sd.sigma else None for r, sd in zip(resid, sds)]
        return {"method": "INVERSE_VARIANCE", "value": fused, "sigma": round(sigma, 4),
                "contributions": {s: round(wi / sw, 4) for s, wi in zip(usable, w)},
                "residuals": {s: round(r, 4) for s, r in zip(usable, resid)},
                "normalized_residuals": {s: (None if n is None else round(n, 3)) for s, n in zip(usable, nres)},
                "time_skew_s": round(skew, 3), "assumptions": assumptions, "data_type": "ESTIMATE"}

    def _single(self, sid: str) -> dict[str, Any]:
        sd = self.sources.get(sid)
        if sd is None:
            return {"value": None, "validity": "UNKNOWN", "unit": "", "data_type": "UNAVAILABLE", "reason": "source disabled"}
        st = self.status.get(sid, "UNKNOWN")
        lv = self.latest.get(sid)
        if st == "NOT_APPLICABLE":
            return {"value": None, "unit": sd.unit, "validity": "NOT_APPLICABLE", "data_type": "NOT_APPLICABLE", "source_id": sid,
                    "reason": self.not_applicable.get(sid), "age_s": None}
        if st == "MISSING" or lv is None:
            return {"value": None, "unit": sd.unit, "validity": "MISSING" if lv is None or st == "MISSING" else st,
                    "data_type": "UNAVAILABLE", "source_id": sid, "last_observation_id": lv["observation_id"] if lv else None,
                    "age_s": round(self.model.t - lv["measurement_time"], 2) if lv else None}
        return {"value": lv["value"], "unit": sd.unit, "validity": st,
                "data_type": "MEASURED" if sd.source_type == "measured-host" else "SIMULATED_OBSERVATION",
                "source_id": sid, "observation_id": lv["observation_id"], "age_s": round(self.model.t - lv["measurement_time"], 2),
                "sigma": sd.sigma, "nominal_key": sd.nominal_key}

    def _build_frame(self) -> dict[str, Any]:
        m = self.model
        self.frame_seq += 1
        ins = {g: self._instrument(g) for g in INSTRUMENT_GROUPS}
        ins["MACH"] = self._single("ADC-1.MACH")
        subs = {sid: self._single(sid) for sid in self.sources if not sid.startswith(("ADC", "AHRS", "LAB-IMG", "LAB-VIB"))}
        tanks = [subs.get(f"FUEL-{k}.QTY") for k in "LCR"]
        ffs = [subs.get(f"FUEL-{k}.FF") for k in "12"]
        fuel: dict[str, Any] = {"tanks": {k: tanks[i] for i, k in enumerate("LCR")}, "flow": {k: ffs[i] for i, k in enumerate("12")}}
        if all(t and t["value"] is not None and t["validity"] in ("VALID", "DEGRADED") for t in tanks):
            total = sum(t["value"] for t in tanks)
            fuel["total"] = {"value": total, "unit": "kg", "validity": "VALID", "data_type": "DERIVED"}
            if all(f and f["value"] is not None for f in ffs):
                ff = sum(f["value"] for f in ffs)
                fuel["total_flow"] = {"value": ff, "unit": "kg/h", "validity": "VALID", "data_type": "DERIVED"}
                fuel["endurance"] = {"value": (total - 800.0) / ff * 60.0 if ff > 0 else None, "unit": "min",
                                     "validity": "ESTIMATED", "data_type": "ESTIMATED",
                                     "basis": "(total - 800 kg laboratory reserve) / current total fuel flow"}
                remain_s = max(0.0, self.duration_s - m.t)
                fuel["at_scenario_end"] = {"value": total - ff / 3600.0 * remain_s, "unit": "kg", "validity": "PREDICTED",
                                           "data_type": "PREDICTED", "basis": f"linear projection over remaining {remain_s:.0f} s at current flow"}
        else:
            fuel["total"] = {"value": None, "unit": "kg", "validity": "MISSING", "data_type": "UNAVAILABLE",
                             "reason": "one or more tank quantities unavailable or not valid"}
        fuel["balance_check"] = self.fuel_balance()
        sources = [{"id": sid, "status": self.status.get(sid), "since_s": round(self.status_since.get(sid, 0.0), 2),
                    "age_s": round(m.t - self.latest[sid]["measurement_time"], 2) if sid in self.latest else None,
                    "node": sd.node, "family": sd.family, "unit": sd.unit, "rate_hz": sd.rate_hz,
                    "value": self.latest[sid]["value"] if sid in self.latest else None,
                    "observation_id": self.latest[sid]["observation_id"] if sid in self.latest else None}
                   for sid, sd in self.sources.items()]
        c = self.counters
        received = c["received"]
        quality = {"received": received, "accepted": c["accepted"], "rejected": c["rejected"], "duplicate": c["duplicate"],
                   "out_of_order": c["out_of_order"], "stale": c["stale"], "auth_failures": c["auth_failures"],
                   "missing_transitions": c["missing_transitions"],
                   "by_validity": {k.split(":", 1)[1]: v for k, v in c.items() if k.startswith("validity:")},
                   "expected_records": int(self.expected_records),
                   "availability_pct": (100.0 * c["accepted"] / self.expected_records) if self.expected_records > 0 else None,
                   "sources_by_status": dict(collections.Counter(self.status.values())), "conflicts": sorted(self.conflicts)}
        tick = list(self.tick_ms)
        jit = list(self.jitter_ms)
        perf = {"tick_ms_mean": statistics.fmean(tick) if tick else None,
                "tick_ms_p95": float(np.percentile(tick, 95)) if len(tick) > 5 else None,
                "jitter_ms_p95": float(np.percentile(jit, 95)) if len(jit) > 5 else None, "overruns": self.overruns,
                "tick_hz": self.tick_hz, "subscribers": hub.subscriber_count(self.exp_id), "hub_dropped": hub.dropped,
                "host_cpu_pct": self._host_cache.get("cpu"), "process_rss_mb": self._host_cache.get("mem")}
        frame = {
            "type": "frame", "experiment_id": self.exp_id, "seq": self.frame_seq, "state": self.state,
            "sim_time_s": round(m.t, 3), "wall_time": time.time(), "duration_s": self.duration_s,
            "model": {"id": MODEL_ID, "version": MODEL_VERSION},
            "instruments": ins, "subsystems": subs, "fuel": fuel, "sources": sources, "quality": quality,
            "environment": {"configured": dict(m.env), "revision": self.env_revision,
                            "observed": {k: subs.get(f"ENV.{k}") for k in ("OAT", "PS", "VIS", "PRECIP")}},
            "position": {"x_m": self.nav.get("x_m"), "y_m": self.nav.get("y_m"),
                         "alt_m": None if ins["ALT"].get("value") is None else round(ins["ALT"]["value"] * 0.3048, 1),
                         "sigma_m": self.nav.get("sigma_m"), "mode": self.nav.get("mode"),
                         "data_type": "ESTIMATE" if self.nav.get("x_m") is not None else "UNAVAILABLE",
                         "note": "Navigation estimate from simulated GNSS/INS observations (fictional frame); not reference truth."},
            "navigation": self.nav,
            "terrain_awareness": self.terrain_aw,
            "weather": self._weather_view(subs),
            "timing": self._timing_view(),
            "notices": self._notices_view(),
            "health_trends": self._health_trends(),
            "autopilot": self._autopilot(m.target()),
            "traffic": self.traffic_sensing.products(self, self.nav),
            "advisories": [{k: b[k] for k in ("receipt_id", "title", "severity", "advisory_category", "advisory_type", "subsystem",
                                               "sim_time_s", "explanation", "independent_validation", "model_id", "model_version",
                                               "missing_information", "data_quality_limitations", "evidence_ids", "uncertainty", "extensions")}
                           | {"option_reviews": b.get("option_reviews", {})}
                           for b in self.active_adv.values()],
            "events": list(self.new_events), "perf": perf,
            "recording": ({"enabled": self.recorder.enabled, **self.recorder.completeness(), "failing": self.recorder.fail_writes}
                          if self.recorder else {"enabled": False}),
            "services": {s: ("UNAVAILABLE (fault test)" if self.service_interrupted(s) else "AVAILABLE") for s in ("ecop", "research", "crypto")},
            "health_model": ({"model_id": self.health_model.model_id, "version": self.health_model.version,
                              "probability": self.model_p_hist[-1] if self.model_p_hist else None, "data_type": "PREDICTED"}
                             if self.health_model else {"status": "UNAVAILABLE", "reason": "No approved research health model is active."}),
            "bookmarks": self.bookmarks[-20:],
            "controller": {"faults": [self._fault_result(f, "active" if f.active(m.t) else ("cleared" if f.ended else "pending"))
                                      for f in self.faults.faults[-30:]],
                           "safety_conditions": self.safety.state(),
                           "truth": {**m.truth_snapshot(),
                                     "traffic": [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in tf.items() if k != "turn_dps"}
                                                 for tf in m.traffic],
                                     "weather_reference": m.weather.reference(m.t) if m.weather is not None else None,
                                     "weather_local": m.local_wx,
                                     "terrain_below_m": m.terrain_below_m(),
                                     "terrain_contacts": m.terrain_contacts,
                                     "ins_drift_m": [round(d, 2) for d in m.ins_drift],
                                     "lab_conditions": {k: (sorted(v) if isinstance(v, set) else v) for k, v in m.lab.items()},
                                     "nav_error_m": (None if self.nav.get("x_m") is None else
                                                     round(math.hypot(self.nav["x_m"] - m.s.x_m, self.nav["y_m"] - m.s.y_m), 1)),
                                     "data_type": "REFERENCE_TRUTH"}},
        }
        if self._tick_cap_mono is not None:
            total = (time.perf_counter() - self._tick_cap_mono) * 1000.0
            self.lat["total_server"].append(total)
            frame["timing"]["frame_server_ms"] = round(total, 3)
            self._tick_cap_mono = None
        frame["timing"]["frame_built_mono_ms"] = round((time.perf_counter() - self.mono0) * 1000.0, 3)
        self.last_frame = frame
        # Events are delivered with the next frame built after they occur, including events emitted between
        # ticks by API calls (flight commands, traffic, bookmarks); clear only once a frame has carried them.
        self.new_events = []
        if self.recorder and self.state in ("RUNNING", "PAUSED", "STOPPED", "FAILED"):
            if self.state == "RUNNING" or getattr(self, "_stepping", False) or frame["events"]:
                ok = self.recorder.write("frames", frame)
                if not ok and self.recorder.fail_writes:
                    self.counters["recording_write_failures"] += 1
                    if self.counters["recording_write_failures"] % 50 == 1:
                        self.new_events.append({"experiment_id": self.exp_id, "sim_time_s": round(m.t, 3), "wall_time": time.time(),
                                                "layer": "system", "kind": "RECORDING_WRITE_FAILED", "severity": "warning",
                                                "message": "Recording destination unavailable: frame not written.",
                                                "pilot_visible": True, "data": {"failures": self.recorder.failures}})
                        self.sink.event(self.exp_id, self.new_events[-1])
        return frame

    def _weather_view(self, subs: dict[str, Any]) -> dict[str, Any]:
        """Pilot weather picture: observations, a derived turbulence index, an icing proxy (ESTIMATE) and the relay forecast."""
        m = self.model
        obs = {k: subs.get(f"ENV.{k}") for k in ("OAT", "VIS", "PRECIP")}
        obs["QNH"] = subs.get("GND-WX.QNH")
        nz = [v for (_, v, st) in list(self.history.get("STRUCT.NZ", []))[-50:] if st == "VALID"]
        turb = ({"value": round(float(np.std(nz)), 3), "unit": "g (std dev of normal load factor, last 5 s)", "data_type": "DERIVED",
                 "class": "LIGHT" if np.std(nz) < 0.15 else ("MODERATE" if np.std(nz) < 0.35 else "SEVERE"),
                 "basis": "derived from STRUCT.NZ observations"}
                if len(nz) >= 20 else {"value": None, "data_type": "UNAVAILABLE", "reason": "fewer than 20 valid STRUCT.NZ samples"})
        oat, vis, pr = (obs[k] or {} for k in ("OAT", "VIS", "PRECIP"))
        if oat.get("value") is None or (vis.get("value") is None and pr.get("value") is None):
            icing = {"status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "reason": "OAT or moisture observations unavailable"}
        else:
            moist = (pr.get("value") or 0.0) > 0.2 or (vis.get("value") is not None and vis["value"] < 2.0)
            band = -15.0 <= oat["value"] <= 2.0
            icing = {"status": "POSSIBLE" if (moist and band) else "NOT_INDICATED", "data_type": "ESTIMATE",
                     "basis": "OAT in -15..+2 C with visible moisture (precipitation > 0.2 mm/h or visibility < 2 km)",
                     "limitation": "laboratory proxy only; not an icing detection or certified icing model (KL-27)"}
        fc = (m.weather.forecast(m.t, self.noise) if m.weather is not None
              else {"status": "NOT_APPLICABLE", "data_type": "NOT_APPLICABLE", "reason": "no weather field"})
        return {"observed": obs, "turbulence_index": turb, "icing_proxy": icing, "forecast": fc,
                "dynamic": bool(m.weather is not None and m.weather.enabled)}

    TREND_SOURCES = ("ENG-1.EGT", "ENG-2.EGT", "ENG-1.OILP", "ENG-2.OILP", "ENG-1.VIB", "ENG-2.VIB", "HYD-A.P1", "HYD-B.P1",
                     "ELEC.DCV", "ELEC.BATT", "FUEL-L.QTY", "FUEL-R.QTY")

    def _health_trends(self) -> dict[str, Any]:
        """TR-19: linear trend of validated observations over the last 60 s and, where the trend heads toward a laboratory
        nominal bound, a PREDICTION of when it would be reached (with an interval from the slope's standard error)."""
        if self.frame_seq % 10 != 1 and hasattr(self, "_trend_cache"):
            return self._trend_cache
        from .model import NOMINAL_RANGES
        t = self.model.t
        out = []
        for sid in self.TREND_SOURCES:
            sd = self.sources.get(sid)
            if sd is None:
                continue
            pts = [(ht, v) for ht, v, st in self.history.get(sid, ()) if st == "VALID" and t - ht <= 60.0]
            base = {"source_id": sid, "unit": sd.unit, "window_s": 60, "n": len(pts)}
            if len(pts) < 20 or pts[-1][0] - pts[0][0] < 20.0:
                out.append({**base, "status": "INSUFFICIENT_DATA", "data_type": "UNAVAILABLE", "reason": "fewer than 20 valid samples over 20 s"})
                continue
            x = np.array([p[0] for p in pts]); y = np.array([p[1] for p in pts])
            xc = x - x.mean(); sxx = float((xc ** 2).sum())
            slope = float((xc * (y - y.mean())).sum() / sxx)
            resid = y - (y.mean() + slope * xc)
            se = math.sqrt(float((resid ** 2).sum()) / max(len(x) - 2, 1) / sxx)
            d = {**base, "slope_per_min": round(slope * 60, 4), "slope_se_per_min": round(se * 60, 4), "current": round(float(y[-1]), 3),
                 "data_type": "DERIVED", "significant": abs(slope) > 3 * se}
            rng_ = NOMINAL_RANGES.get(sd.nominal_key or "")
            if rng_ and d["significant"]:
                lo, hi = rng_[0], rng_[1]
                bound = hi if slope > 0 else lo
                if (slope > 0 and y[-1] < hi) or (slope < 0 and y[-1] > lo):
                    ts = [(bound - y[-1]) / s_ for s_ in (slope, slope + 2 * se * np.sign(slope), slope - 2 * se * np.sign(slope))
                          if s_ != 0 and (bound - y[-1]) / s_ > 0]
                    if ts:
                        d["projection"] = {"bound": bound, "time_to_bound_s": round(ts[0], 0),
                                           "interval_s": [round(min(ts), 0), round(max(ts), 0)] if len(ts) > 1 else None,
                                           "data_type": "PREDICTION", "label": "linear extrapolation of the last 60 s",
                                           "applicability": "valid only while the operating regime (throttle, altitude, configuration) is unchanged",
                                           "invalidation_rule": "void on a regime change or if the next 60 s fit differs by more than 3 standard errors"}
            out.append(d)
        self._trend_cache = {"trends": out, "limitations": "Trend projections are laboratory research products from synthetic data; "
                             "nominal bounds are laboratory ranges, not aircraft limits.", "data_type": "DERIVED"}
        return self._trend_cache

    def _notices_view(self) -> dict[str, Any]:
        """Fictional notice feed FT-NOTICE-01: obstacle notices and area notices near the estimated position."""
        w = self.world
        if w is None:
            return {"status": "NOT_APPLICABLE", "data_type": "NOT_APPLICABLE", "reason": "scenario has no fictional terrain world"}
        if self.model.lab["notice_feed_outage"]:
            return {"status": "UNAVAILABLE", "data_type": "UNAVAILABLE", "reason": "fictional notice feed FT-NOTICE-01 not reporting"}
        nx, ny = self.nav.get("x_m"), self.nav.get("y_m")
        t = self.model.t

        def near(z, r=25000.0):
            return nx is None or math.hypot(z["x_m"] - nx, z["y_m"] - ny) <= r
        areas = [dict(z, active=(z["active_from_s"] <= t and (z["active_to_s"] is None or t < z["active_to_s"])),
                      distance_m=None if nx is None else round(math.hypot(z["x_m"] - nx, z["y_m"] - ny), 0))
                 for z in w.zones["restricted_areas"]]
        obst = sorted(({**o, "distance_m": None if nx is None else round(math.hypot(o["x_m"] - nx, o["y_m"] - ny), 0)}
                       for o in w.zones["obstacle_notices"] if near(o)), key=lambda o: o["distance_m"] or 0)[:40]
        return {"status": "AVAILABLE", "data_type": "REFERENCE", "source": "FT-NOTICE-01 (fictional notice feed)",
                "world_id": w.spec["world_id"], "areas": areas, "obstacles": obst,
                "high_terrain_zones": len(w.zones["high_terrain"]), "notice": "FICTIONAL PROCEDURAL TERRAIN"}

    def latency_summary(self) -> dict[str, Any]:
        """Measured latency per stage on this host (ms), with a 40 ms laboratory budget verdict (TR-11)."""
        out: dict[str, Any] = {}
        for k, dq in self.lat.items():
            v = list(dq)
            out[k] = ({"n": len(v), "p50": round(float(np.percentile(v, 50)), 3), "p95": round(float(np.percentile(v, 95)), 3),
                       "p99": round(float(np.percentile(v, 99)), 3), "max": round(max(v), 3)}
                      if len(v) >= 5 else {"n": len(v), "status": "NOT_MEASURED", "reason": "fewer than 5 samples"})
        e2e = out.get("end_to_end", {})
        srv = out.get("total_server", {})
        basis = e2e if "p95" in e2e else srv
        verdict = "NOT_MEASURED" if "p95" not in basis else ("WITHIN" if basis["p95"] <= 40.0 else "EXCEEDED")
        return {"stages": out, "budget_ms": 40.0, "budget_label": "laboratory budget, not a claim",
                "verdict": verdict, "verdict_basis": ("end_to_end p95 (client reports)" if "p95" in e2e else
                                                      "total_server p95 only (no client reports yet)" if "p95" in srv else None),
                "dropped_frames": hub.dropped, "out_of_order": self.counters["out_of_order"],
                "clients": {k: {kk: vv for kk, vv in r.items() if kk != "raw"} for k, r in self.client_reports.items()},
                "clock": "server stamps use a monotonic clock relative to experiment start; client offsets estimated from round trips"}

    def _timing_view(self) -> dict[str, Any]:
        if self.frame_seq % 10 == 1 or not hasattr(self, "_lat_cache"):
            self._lat_cache = self.latency_summary()
        c = self._lat_cache
        return {"budget_ms": 40.0, "verdict": c["verdict"], "verdict_basis": c["verdict_basis"],
                "p95_ms": {k: v.get("p95") for k, v in c["stages"].items()}, "budget_label": c["budget_label"],
                "data_type": "MEASURED"}

    def client_timing(self, client_id: str, report: dict[str, Any]) -> dict[str, Any]:
        """Record a client-side timing report (TR-10). Values are client measurements; offset is an estimate."""
        warnings = []
        for k in ("transport_ms", "render_ms", "end_to_end_ms"):
            v = report.get(k)
            if v is not None:
                if v < 0:
                    warnings.append(f"{k} negative ({v:.1f} ms): client/server clock skew; sample discarded")
                    continue
                self.lat[k[:-3]].append(float(v))
        off, rtt = report.get("clock_offset_ms"), report.get("rtt_ms")
        if off is not None and rtt is not None and abs(off) > max(5.0, rtt / 2):
            warnings.append(f"clock offset {off:.1f} ms exceeds half the round trip ({rtt / 2:.1f} ms): stage times across hosts are unreliable")
        rec = {"client_id": client_id, "sim_time_s": round(self.model.t, 3), "received_mono_ms": round((time.perf_counter() - self.mono0) * 1000.0, 3),
               **{k: report.get(k) for k in ("frame_seq", "transport_ms", "render_ms", "end_to_end_ms", "clock_offset_ms", "rtt_ms", "fps")},
               "warnings": warnings, "data_type": "MEASURED"}
        self.client_reports[client_id] = rec
        if len(self.client_reports) > 20:
            self.client_reports.pop(next(iter(self.client_reports)))
        if self.recorder:
            self.recorder.write("timing", rec)
        return rec

    def record_send(self, built_mono_ms: float | None) -> None:
        if built_mono_ms is not None:
            self.lat["fusion_to_send"].append((time.perf_counter() - self.mono0) * 1000.0 - built_mono_ms)

    def _publish(self, frame: dict[str, Any]) -> None:
        hub.publish(self.exp_id, frame)

    # ---------------------------------------------------------------- queries
    def snapshot(self) -> dict[str, Any] | None:
        with self.lock:
            return self.last_frame or self._build_frame()

    def source_history(self, sid: str) -> list[tuple]:
        with self.lock:
            return list(self.history.get(sid, []))

    def observation(self, oid: str) -> dict[str, Any] | None:
        with self.lock:
            return self.obs_ring.get(oid)


class _Null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _View:
    """Read-only view handed to the advisory rules (no truth access)."""

    def __init__(self, rt: ExperimentRuntime, t: float):
        self.t = t
        self.latest = rt.latest
        self.status = rt.status
        self.sources = rt.sources
        self.groups = {g: [s for s in sids if s in rt.sources] for g, sids in REDUNDANCY_GROUPS.items()}
        self.conflicts = rt.conflicts
        self.status_age = {s: t - rt.status_since.get(s, t) for s in rt.sources}
        self.range_age = {s: t - since for s, since in rt.range_since.items()}
        self.latest_age_on_receipt = rt.latest_age_on_receipt
        while rt.auth_failures and t - rt.auth_failures[0][0] > 5.0:
            rt.auth_failures.popleft()
        self.recent_auth_failures = collections.Counter(s for _, s, _ in rt.auth_failures)
        self.recent_auth_failure_ids = collections.defaultdict(list)
        for _, s, oid in rt.auth_failures:
            self.recent_auth_failure_ids[s].append(oid)
        self.fuel_balance = rt.fuel_balance()
        self.fuel_imbalance_age = (t - rt.fuel_imbalance_since) if rt.fuel_imbalance_since else 0.0
        self.model_drafts = getattr(rt, "_model_drafts", [])
        # release 1.1 pilot situation products (observation-derived; no truth)
        self.nav = rt.nav
        self.terrain_aw = rt.terrain_aw
        self.tracks = rt.traffic_sensing.products(rt, rt.nav)
        subs = {sid: rt._single(sid) for sid in ("ENV.OAT", "ENV.VIS", "ENV.PRECIP", "GND-WX.QNH") if sid in rt.sources}
        self.weather = rt._weather_view(subs)
        self.latency = rt.latency_summary() if rt.tick_count % 50 == 0 or not hasattr(rt, "_lat_cache") else rt._lat_cache


def run_headless(config: dict[str, Any], seed: int, seconds: float, conditions: list[dict[str, Any]] | None = None,
                 sample_hz: float = 1.0, health_cb: Callable | None = None) -> GenericAircraftModel:
    """Run the truth model without real time (used by synthetic training-data generation)."""
    m = GenericAircraftModel(config, seed)
    conds = sorted(conditions or [], key=lambda c: c["at_s"])
    dt = 0.1
    steps = int(seconds / dt)
    every = max(1, int(1 / (sample_hz * dt)))
    for i in range(steps):
        while conds and conds[0]["at_s"] <= m.t:
            c = conds.pop(0)
            m.conditions.append(Condition(id=f"H{i}", kind=c["kind"], intensity=c["intensity"], start_s=m.t,
                                          duration_s=c.get("duration_s"), initiated_by="generator"))
        m.step(dt)
        if health_cb and i % every == 0:
            health_cb(m)
    return m
