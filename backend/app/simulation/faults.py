"""Laboratory fault-test injection layer (FDD §19).

Faults act on the *data path* (raw observation records) or on *platform resources* (compute,
memory, storage, services). They never alter truth; truth-level subsystem changes are
`Condition`s in model.py. Every modified record carries an internal tag that is stripped
before validation, so detection statistics can be computed honestly afterwards.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

FAULT_TEST_CASES: list[dict[str, Any]] = [
    {"id": "FT-AVAIL-01", "category": "availability", "name": "Missing synthetic observations",
     "description": "Drops records from the target source with probability = intensity.", "target_kind": "source",
     "default_intensity": 100, "default_duration_s": 15,
     "expected_detection": "Source marked MISSING once no record arrives within its freshness criterion."},
    {"id": "FT-INTEG-01", "category": "integrity", "name": "Invalid / corrupted test records",
     "description": "Corrupts fields of records (null value, non-numeric value, out-of-range value, missing unit).",
     "target_kind": "source", "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Corrupted records rejected as INVALID with reason; quarantined."},
    {"id": "FT-TEMP-01", "category": "temporal", "name": "Stale timestamps",
     "description": "Shifts measurement_time into the past by intensity x 10 s.", "target_kind": "source",
     "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Records classified STALE when age exceeds freshness criterion."},
    {"id": "FT-TEMP-02", "category": "temporal", "name": "Delayed observations",
     "description": "Holds records in transit for intensity x 5 s before delivery.", "target_kind": "source",
     "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Gap detected (MISSING) and late records classified STALE on arrival."},
    {"id": "FT-ORDER-01", "category": "ordering", "name": "Duplicate records",
     "description": "Re-sends records with an identical sequence number (probability = intensity).", "target_kind": "source",
     "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Duplicates rejected (DUPLICATE_SEQUENCE)."},
    {"id": "FT-ORDER-02", "category": "ordering", "name": "Reordered records",
     "description": "Swaps consecutive records of the target source (probability = intensity).", "target_kind": "source",
     "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Out-of-order records flagged OUT_OF_ORDER and not used as latest value."},
    {"id": "FT-CONS-01", "category": "consistency", "name": "Conflicting synthetic measurements",
     "description": "Adds a bias of intensity x 10% of plausible span to one source of a redundant pair.",
     "target_kind": "source", "default_intensity": 25, "default_duration_s": 20,
     "expected_detection": "Redundant pair flagged CONFLICTING; decision receipt issued."},
    {"id": "FT-CAL-01", "category": "calibration", "name": "Invalid calibration metadata",
     "description": "Replaces calibration_reference with an invalid/expired reference (probability = intensity).",
     "target_kind": "source", "default_intensity": 100, "default_duration_s": 15,
     "expected_detection": "Records classified UNCALIBRATED."},
    {"id": "FT-CONN-01", "category": "connectivity", "name": "Unavailable laboratory node",
     "description": "Drops every record from all sources hosted on the target node (probability = intensity).",
     "target_kind": "node", "default_intensity": 100, "default_duration_s": 15,
     "expected_detection": "All node sources marked MISSING."},
    {"id": "FT-COMP-01", "category": "computation", "name": "Compute-resource pressure",
     "description": "Runs real CPU-burning worker threads at intensity duty cycle on the host.", "target_kind": "compute",
     "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Host CPU and tick-time measurements rise; overruns reported if period exceeded."},
    {"id": "FT-MEM-01", "category": "memory", "name": "Memory pressure",
     "description": "Allocates intensity x 4 MB of real process memory for the duration.", "target_kind": "compute",
     "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Process resident memory measurement rises."},
    {"id": "FT-STOR-01", "category": "storage", "name": "Recording destination unavailable",
     "description": "Recording writer refuses writes for the duration (simulated I/O error).", "target_kind": "recording",
     "default_intensity": 100, "default_duration_s": 10,
     "expected_detection": "Recording write failures counted; recording completeness < 100%; event raised."},
    {"id": "FT-SVC-01", "category": "application", "name": "Laboratory service interruption",
     "description": "Marks a named laboratory service (ecop, research, crypto) unavailable; its API returns 503.",
     "target_kind": "service", "default_intensity": 100, "default_duration_s": 15,
     "expected_detection": "Service reported UNAVAILABLE in health view; API callers receive explicit 503."},
    {"id": "FT-SEC-01", "category": "security", "name": "Invalid laboratory signature",
     "description": "Corrupts the node message-authentication tag of records (probability = intensity).",
     "target_kind": "source", "default_intensity": 50, "default_duration_s": 15,
     "expected_detection": "Records rejected as INVALID (SIGNATURE_INVALID); security event raised."},
]
FAULT_CASE_INDEX = {c["id"]: c for c in FAULT_TEST_CASES}
SERVICES_INTERRUPTIBLE = ("ecop", "research", "crypto")


@dataclass
class ActiveFault:
    result_id: str
    case_id: str
    category: str
    target: str
    intensity: float  # 0..1
    start_s: float
    duration_s: float
    initiated_by: str
    affected: int = 0
    affected_sources: set[str] = field(default_factory=set)
    detected: int = 0
    first_detection_s: float | None = None
    notes: list[str] = field(default_factory=list)
    ended: bool = False

    def active(self, t: float) -> bool:
        return not self.ended and self.start_s <= t < self.start_s + self.duration_s

    def matches(self, rec: dict[str, Any], node: str) -> bool:
        if self.category == "connectivity":
            return node == self.target
        return rec.get("source_id") == self.target


class ResourcePressure:
    """Real CPU and memory pressure used by FT-COMP-01 / FT-MEM-01."""

    def __init__(self):
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._ballast: bytearray | None = None

    def cpu(self, duty: float, threads: int = 2) -> None:
        self.stop_cpu()
        self._stop.clear()

        def burn():
            while not self._stop.is_set():
                t0 = time.perf_counter()
                while time.perf_counter() - t0 < 0.02 * duty:
                    math.sqrt(12345.6789) * math.sin(0.5)
                time.sleep(max(0.0, 0.02 * (1 - duty)))
        for _ in range(threads):
            th = threading.Thread(target=burn, daemon=True, name="prism-cpu-pressure")
            th.start()
            self._threads.append(th)

    def stop_cpu(self) -> None:
        self._stop.set()
        for th in self._threads:
            th.join(timeout=1)
        self._threads.clear()

    def memory(self, mb: int) -> None:
        self._ballast = bytearray(mb * 1024 * 1024)
        for i in range(0, len(self._ballast), 4096):  # touch pages so RSS really grows
            self._ballast[i] = 1

    def release_memory(self) -> None:
        self._ballast = None


class FaultInjector:
    def __init__(self, seed: int):
        self.rng = np.random.default_rng(seed + 31337)
        self.faults: list[ActiveFault] = []
        self.delayed: list[tuple[float, dict[str, Any]]] = []
        self.reorder_hold: dict[str, dict[str, Any]] = {}
        self.pressure = ResourcePressure()
        self.service_interruptions: dict[str, ActiveFault] = {}
        self.storage_fault: ActiveFault | None = None

    def active(self, t: float) -> list[ActiveFault]:
        return [f for f in self.faults if f.active(t)]

    def apply(self, recs: list[dict[str, Any]], t: float, node_of: dict[str, str], plausible: dict[str, tuple[float, float]]) -> list[dict[str, Any]]:
        """Return the records that actually reach ingestion this tick (after faults)."""
        out: list[dict[str, Any]] = []
        active = [f for f in self.active(t) if f.category not in ("computation", "memory", "storage", "application")]
        for rec in recs:
            sid = rec["source_id"]
            node = node_of.get(sid, "")
            dropped = False
            emit_dup = False
            for f in active:
                if not f.matches(rec, node):
                    continue
                hit = self.rng.random() < f.intensity
                if not hit:
                    continue
                f.affected += 1
                f.affected_sources.add(sid)
                rec.setdefault("_fault_tags", []).append(f.result_id)
                c = f.category
                if c in ("availability", "connectivity"):
                    dropped = True
                elif c == "integrity":
                    mode = int(self.rng.integers(0, 4))
                    if mode == 0:
                        rec["value"] = None
                    elif mode == 1:
                        rec["value"] = "###CORRUPT###"
                    elif mode == 2 and isinstance(rec.get("value"), (int, float)):
                        lo, hi = plausible.get(sid, (0, 1))
                        rec["value"] = hi + abs(hi - lo) * 10 + 1
                    else:
                        rec.pop("unit", None)
                elif c == "temporal" and f.case_id == "FT-TEMP-01":
                    rec["measurement_time"] = rec["measurement_time"] - f.intensity * 10.0
                elif c == "temporal" and f.case_id == "FT-TEMP-02":
                    self.delayed.append((t + f.intensity * 5.0, rec))
                    dropped = True
                elif f.case_id == "FT-ORDER-01":
                    emit_dup = True
                elif f.case_id == "FT-ORDER-02":
                    held = self.reorder_hold.pop(sid, None)
                    if held is None:
                        self.reorder_hold[sid] = rec
                        dropped = True
                    else:
                        out.append(rec)
                        rec = held
                elif c == "consistency" and isinstance(rec.get("value"), (int, float)):
                    lo, hi = plausible.get(sid, (0, 1))
                    rec["value"] = float(rec["value"]) + f.intensity * 0.1 * (hi - lo)
                elif c == "calibration":
                    rec["calibration_reference"] = "CAL-EXPIRED-1999-000"
                elif c == "security":
                    rec["_corrupt_mac"] = True
            if not dropped:
                out.append(rec)
                if emit_dup:
                    dup = dict(rec)
                    dup["_fault_tags"] = list(rec.get("_fault_tags", []))
                    out.append(dup)
        # release delayed records that are due
        due = [r for (when, r) in self.delayed if when <= t]
        self.delayed = [(w, r) for (w, r) in self.delayed if w > t]
        out.extend(due)
        # release reorder holds for sources no longer faulted
        for sid in list(self.reorder_hold):
            if not any(f.case_id == "FT-ORDER-02" and f.target == sid for f in active):
                out.append(self.reorder_hold.pop(sid))
        return out

    def start_platform_fault(self, f: ActiveFault) -> None:
        if f.category == "computation":
            self.pressure.cpu(max(0.05, f.intensity))
            f.notes.append(f"CPU pressure started: 2 threads at {f.intensity:.0%} duty")
        elif f.category == "memory":
            mb = int(max(1, f.intensity * 400))
            self.pressure.memory(mb)
            f.notes.append(f"Allocated {mb} MB ballast")
        elif f.category == "storage":
            self.storage_fault = f
        elif f.category == "application":
            self.service_interruptions[f.target] = f

    def end_platform_fault(self, f: ActiveFault) -> None:
        if f.category == "computation":
            self.pressure.stop_cpu()
        elif f.category == "memory":
            self.pressure.release_memory()
        elif f.category == "storage" and self.storage_fault is f:
            self.storage_fault = None
        elif f.category == "application":
            if self.service_interruptions.get(f.target) is f:
                self.service_interruptions.pop(f.target, None)

    def shutdown(self) -> None:
        self.pressure.stop_cpu()
        self.pressure.release_memory()
