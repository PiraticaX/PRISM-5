"""Observation ingestion validator implementing the FDD §23 data-validity framework.

Order of checks (first failing check decides rejection; later checks add flags):
  1. schema           -> INVALID (SCHEMA_*)
  2. authentication   -> INVALID (SIGNATURE_INVALID)          node HMAC-SHA384 tag
  3. duplicate        -> rejected (DUPLICATE_SEQUENCE)
  4. plausible range  -> INVALID (RANGE)
  5. ordering         -> DEGRADED + OUT_OF_ORDER (not used as latest)
  6. calibration      -> UNCALIBRATED
  7. freshness        -> STALE
  otherwise VALID. Missing data never becomes zero: absent records produce MISSING source status.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
from typing import Any

SCHEMA_VERSION = "1.0"
REQUIRED_FIELDS = ("schema_version", "observation_id", "experiment_id", "source_id", "source_type", "measurement_time",
                   "received_at", "sequence_number", "unit", "validity", "calibration_reference", "mac")
VALID_CALIBRATIONS = {"CAL-LAB-2026-001": {"valid_until": "2027-12-31", "authority": "PRISM-LAB internal calibration register"}}
VALIDITY_STATES = ("VALID", "DEGRADED", "STALE", "MISSING", "INVALID", "CONFLICTING", "UNCALIBRATED", "UNKNOWN",
                   "ESTIMATED", "PREDICTED")
VALIDATOR_ID = "prism-ingest-validator"
VALIDATOR_VERSION = "1.0.0"


def mac_input(rec: dict[str, Any]) -> bytes:
    body = {k: rec.get(k) for k in ("observation_id", "source_id", "sequence_number", "measurement_time", "value", "unit",
                                    "payload_reference")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()


def compute_mac(key: bytes, rec: dict[str, Any]) -> str:
    return hmac.new(key, mac_input(rec), hashlib.sha384).hexdigest()


class Validator:
    def __init__(self, node_keys: dict[str, bytes], sources: dict[str, Any]):
        self.node_keys = node_keys
        self.sources = sources
        self.last_seq: dict[str, int] = {}
        self.seen: dict[str, set[int]] = {}

    def validate(self, rec: dict[str, Any], now: float) -> dict[str, Any]:
        flags: list[str] = []
        reasons: list[str] = []
        history = [{"step": "ingest", "by": f"{VALIDATOR_ID}/{VALIDATOR_VERSION}", "at": round(now, 3)}]
        sid = rec.get("source_id")
        sdef = self.sources.get(sid)

        # 1. schema
        missing = [f for f in REQUIRED_FIELDS if f not in rec]
        if missing:
            reasons.append("SCHEMA_MISSING_FIELDS:" + ",".join(missing))
        if rec.get("schema_version") not in (SCHEMA_VERSION,):
            reasons.append(f"SCHEMA_UNSUPPORTED_VERSION:{rec.get('schema_version')}")
        if sdef is None:
            reasons.append("SCHEMA_UNKNOWN_SOURCE")
        val = rec.get("value")
        if rec.get("payload_reference") is None:
            if val is None:
                reasons.append("SCHEMA_VALUE_NULL")
            elif not isinstance(val, (int, float)) or isinstance(val, bool):
                reasons.append("SCHEMA_VALUE_TYPE")
            elif not math.isfinite(float(val)):
                reasons.append("SCHEMA_VALUE_NONFINITE")
        if sdef is not None and "unit" in rec and rec["unit"] != sdef.unit:
            reasons.append(f"SCHEMA_UNIT_MISMATCH:{rec['unit']}!={sdef.unit}")
        if reasons:
            return self._out(rec, "INVALID", False, flags, reasons, history + [{"step": "schema", "result": "fail"}])
        history.append({"step": "schema", "result": "pass"})

        # 2. authentication tag
        key = self.node_keys.get(sdef.node)
        if key is None or not hmac.compare_digest(compute_mac(key, rec), str(rec.get("mac", ""))):
            reasons.append("SIGNATURE_INVALID")
            return self._out(rec, "INVALID", False, flags + ["AUTH_FAIL"], reasons, history + [{"step": "auth", "result": "fail"}])
        history.append({"step": "auth", "result": "pass", "method": "HMAC-SHA384"})

        # 3. duplicate
        seq = int(rec["sequence_number"])
        seen = self.seen.setdefault(sid, set())
        if seq in seen:
            return self._out(rec, "INVALID", False, flags + ["DUPLICATE"], ["DUPLICATE_SEQUENCE"],
                             history + [{"step": "duplicate", "result": "fail"}])
        seen.add(seq)
        if len(seen) > 4000:
            cutoff = seq - 2000
            self.seen[sid] = {s for s in seen if s > cutoff}

        # 4. range
        if rec.get("payload_reference") is None:
            lo, hi = sdef.plausible
            if not (lo <= float(val) <= hi):
                return self._out(rec, "INVALID", False, flags + ["RANGE"], [f"RANGE:{val} not in [{lo},{hi}]"],
                                 history + [{"step": "range", "result": "fail"}])
        history.append({"step": "range", "result": "pass"})

        validity = "VALID"
        use_as_latest = True
        # 5. ordering
        last = self.last_seq.get(sid)
        if last is not None and seq < last:
            flags.append("OUT_OF_ORDER")
            validity = "DEGRADED"
            use_as_latest = False
        else:
            self.last_seq[sid] = seq
        # 6. calibration
        cal = rec.get("calibration_reference")
        if sdef.source_type == "synthetic" and cal not in VALID_CALIBRATIONS:
            flags.append("CALIBRATION_INVALID")
            validity = "UNCALIBRATED"
        # 7. freshness
        age = float(rec["received_at"]) - float(rec["measurement_time"])
        if age > sdef.freshness_s:
            flags.append(f"AGE_{age:.2f}s>{sdef.freshness_s:.2f}s")
            validity = "STALE"
        history.append({"step": "classify", "result": validity})
        out = self._out(rec, validity, True, flags, reasons, history)
        out["use_as_latest"] = use_as_latest
        return out

    @staticmethod
    def _out(rec, validity, accepted, flags, reasons, history) -> dict[str, Any]:
        return {"validity": validity, "accepted": accepted, "quality_flags": flags, "rejection_reasons": reasons,
                "processing_history": history, "use_as_latest": accepted}
