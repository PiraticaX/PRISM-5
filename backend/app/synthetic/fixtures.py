"""Benign laboratory fixture generator (handbook §80–82).

Each fixture family has a fixed record layout. The generator writes the payload file in the
family's native format, a separate restricted reference file (expected values / labels), and a
manifest with expected payload bytes vs. measured file bytes. Deliberate gaps and corrupted
records are injected only when requested and are declared in the manifest so validation can
confirm they are detected. All data are SYNTHETIC.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import struct
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from PIL import Image

GENERATOR_VERSION = "1.2.0"
SCHEMA_VERSION = "1.0"
VALIDITY_CODES = {0: "valid", 1: "missing", 2: "invalid", 3: "stale", 4: "conflicting"}
UNIT_CODES = {1: "degC", 2: "kPa", 3: "1", 4: "code", 5: "event", 6: "mm/s", 7: "DN"}

# struct layouts (little endian)
SCALAR_FMT = "<4sIqdHBBI"     # magic, sample_index, sample_time_ms, value, unit_code, validity, flags, crc32 -> 32 B
HEALTH_FMT = "<4sIqHBB8f8xI"  # magic, idx, time_ms, status_word, validity, flags, 8 channels, reserved, crc32 -> 64 B
EVENT_FMT = "<4sIqHBB96s8xI"  # magic, idx, time_ms, event_code, validity, flags, text, reserved, crc32 -> 128 B
assert struct.calcsize(SCALAR_FMT) == 32 and struct.calcsize(HEALTH_FMT) == 64 and struct.calcsize(EVENT_FMT) == 128

FAMILIES: dict[str, dict[str, Any]] = {
    "LAB-TEMP": {"name": "Laboratory temperature (static object)", "category": "environmental", "record_bytes": 32, "rate_hz": 1.0,
                 "format": "fixed-binary", "unit": "degC", "magic": b"LTMP", "unit_code": 1,
                 "value_domain": "[-40, 80] degC", "noise": "Gaussian, sigma 0.2 degC, reference 22.0 degC",
                 "description": "Fixed 32-byte binary environmental record of a static laboratory object at 22.0 degC."},
    "LAB-PRESS": {"name": "Laboratory equipment pressure", "category": "subsystem-health", "record_bytes": 32, "rate_hz": 5.0,
                  "format": "fixed-binary", "unit": "kPa", "magic": b"LPRS", "unit_code": 2, "value_domain": "[0, 1000] kPa",
                  "noise": "101.3 + 0.8 sin(t/30) + N(0, 0.5) kPa", "description": "Fixed 32-byte binary equipment pressure record."},
    "LAB-HEALTH": {"name": "Generic equipment status", "category": "subsystem-health", "record_bytes": 64, "rate_hz": 2.0,
                   "format": "fixed-binary", "unit": "code + 8 channels", "magic": b"LHLT", "unit_code": 4,
                   "value_domain": "status word 0..65535; channels documented", "noise": "channel-specific Gaussian",
                   "description": "64-byte equipment status word with 8 float32 channels (temperatures degC, voltages V)."},
    "LAB-VIB": {"name": "Abstract bench vibration block", "category": "inertial-research", "record_bytes": 512, "rate_hz": 10.0,
                "format": "numpy-npy", "unit": "mm/s", "value_domain": "[-10, 10] mm/s", "noise": "1.2 sin(...) + N(0, 0.1)",
                "description": "128 x float32 samples per block, stored as an (N, 128) NumPy array."},
    "LAB-IMG": {"name": "Fictional 64x64 grayscale calibration image", "category": "laboratory-image", "record_bytes": 4096,
                "rate_hz": 2.0, "format": "png-sequence", "unit": "DN", "value_domain": "uint8 0..255",
                "noise": "uniform integer 0..11 DN", "description": "Procedural checkerboard + gradient calibration targets as PNG files."},
    "LAB-EVENT": {"name": "Fixed test-event record", "category": "event-record", "record_bytes": 128, "rate_hz": 1.0,
                  "format": "fixed-binary", "unit": "event", "magic": b"LEVT", "unit_code": 5, "value_domain": "event codes 1..8",
                  "noise": "Poisson arrivals, mean 1 Hz (one record per second slot; empty slots carry code 0)",
                  "description": "128-byte generic test-event record with short ASCII text."},
    "LAB-SCALAR": {"name": "Abstract repeated scalar measurement", "category": "abstract-numeric", "record_bytes": 32, "rate_hz": 10.0,
                   "format": "fixed-binary", "unit": "1", "magic": b"LSCL", "unit_code": 3, "value_domain": "[-100, 100]",
                   "noise": "5.0 + N(0, 0.05)", "description": "Fixed 32-byte binary abstract scalar record."},
    "LAB-TEMP-PAIR": {"name": "Dual independent temperature sensors (fusion workbench)", "category": "fusion-research",
                      "record_bytes": 0, "rate_hz": 1.0, "format": "parquet", "unit": "degC",
                      "value_domain": "[-40, 80] degC", "noise": "sensor A sigma_a, sensor B sigma_b, optional correlation rho and bias",
                      "description": "Two benign readings of the same laboratory object; static or slow random-walk reference."},
    "GRAM1-TELEMETRY": {"name": "Generic GRAM-1 simulated telemetry", "category": "software-telemetry", "record_bytes": 0,
                        "rate_hz": 1.0, "format": "csv+parquet", "unit": "mixed (declared per column)",
                        "value_domain": "see unit dictionary", "noise": "registered sensor sigma per channel",
                        "description": "Headless GRAM-1 run sampled at 1 Hz: generic air data, engine, fuel, hydraulic, electrical."},
}


from .families_v2 import V2_FAMILIES, generate_v2, read_v2  # noqa: E402  (release 1.1 families)

FAMILIES.update(V2_FAMILIES)


def _crc(b: bytes) -> int:
    return zlib.crc32(b) & 0xFFFFFFFF


def sha384_bytes(b: bytes) -> str:
    return hashlib.sha384(b).hexdigest()


def sha384_path(p: Path) -> str:
    h = hashlib.sha384()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pack_scalar(magic: bytes, idx: int, t_ms: int, value: float, unit_code: int, validity: int, flags: int = 0) -> bytes:
    body = struct.pack(SCALAR_FMT[:-1], magic, idx, t_ms, value, unit_code, validity, flags)
    return body + struct.pack("<I", _crc(body))


def unpack_scalar(rec: bytes) -> dict[str, Any]:
    magic, idx, t_ms, value, unit_code, validity, flags, crc = struct.unpack(SCALAR_FMT, rec)
    return {"magic": magic, "sample_index": idx, "sample_time_ms": t_ms, "value": value, "unit_code": unit_code,
            "validity": validity, "flags": flags, "crc_ok": _crc(rec[:-4]) == crc}


def generate(family: str, seed: int, duration_s: float, out_dir: Path, *, missing_rate: float = 0.0, invalid_rate: float = 0.0,
             params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Generate one fixture dataset into out_dir. Returns the manifest (also written to manifest.json)."""
    if family not in FAMILIES:
        raise ValueError(f"unknown fixture family {family}")
    params = params or {}
    spec = FAMILIES[family]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "reference").mkdir(exist_ok=True)
    rng = np.random.default_rng(seed)
    n = int(round(duration_s * spec["rate_hz"]))
    gap_idx = set(np.nonzero(rng.random(n) < missing_rate)[0].tolist()) if missing_rate > 0 else set()
    bad_idx = set(np.nonzero(rng.random(n) < invalid_rate)[0].tolist()) - gap_idx if invalid_rate > 0 else set()
    files: list[dict[str, Any]] = []
    reference: dict[str, Any] = {"family": family, "seed": seed}
    payload_records = 0
    unit_dict: dict[str, str] = {}
    preview: list[dict[str, Any]] = []

    def t_of(i: int) -> float:
        return i / spec["rate_hz"]

    if family in ("LAB-TEMP", "LAB-PRESS", "LAB-SCALAR"):
        buf = bytearray()
        truth = []
        for i in range(n):
            t = t_of(i)
            if family == "LAB-TEMP":
                ref = 22.0
                v = ref + float(rng.normal(0, 0.2))
            elif family == "LAB-PRESS":
                ref = 101.3 + 0.8 * math.sin(t / 30.0)
                v = ref + float(rng.normal(0, 0.5))
            else:
                ref = 5.0
                v = ref + float(rng.normal(0, 0.05))
            truth.append(ref)
            if i in gap_idx:
                continue
            rec = pack_scalar(spec["magic"], i, int(t * 1000), v, spec["unit_code"], 0)
            if i in bad_idx:
                rec = rec[:20] + bytes([rec[20] ^ 0xFF]) + rec[21:]  # corrupt a payload byte -> CRC failure
            buf += rec
            payload_records += 1
            if len(preview) < 20:
                preview.append({"sample_index": i, "sample_time_s": t, "value": v, "unit": spec["unit"], "validity": "valid"})
        p = out_dir / f"{family.lower()}.bin"
        p.write_bytes(bytes(buf))
        files.append({"name": p.name, "role": "payload", "format": "fixed-binary", "layout": SCALAR_FMT})
        reference["expected_values"] = {"type": "per-sample reference", "count": n, "mean": float(np.mean(truth))}
        np.save(out_dir / "reference" / "reference_values.npy", np.array(truth))
        unit_dict = {"value": spec["unit"], "sample_time_ms": "ms"}
    elif family == "LAB-HEALTH":
        buf = bytearray()
        labels = []
        anomaly_start = int(n * 0.6)
        for i in range(n):
            t = t_of(i)
            anomalous = i >= anomaly_start and i < anomaly_start + max(1, n // 10)
            ch = [40 + rng.normal(0, 0.3), 41 + rng.normal(0, 0.3), 12.0 + rng.normal(0, 0.02), 5.0 + rng.normal(0, 0.01),
                  25 + rng.normal(0, 0.2), 0.0, 0.0, 0.0]
            if anomalous:
                ch[0] += 15.0
            labels.append(int(anomalous))
            if i in gap_idx:
                continue
            status = 0x0100 | (0x0008 if anomalous else 0)
            body = struct.pack(HEALTH_FMT[:-1], b"LHLT", i, int(t * 1000), status, 0, 0, *[float(c) for c in ch])
            rec = body + struct.pack("<I", _crc(body))
            if i in bad_idx:
                rec = rec[:30] + bytes([rec[30] ^ 0xFF]) + rec[31:]
            buf += rec
            payload_records += 1
            if len(preview) < 20:
                preview.append({"sample_index": i, "sample_time_s": t, "status_word": status, "ch0_degC": ch[0], "ch2_V": ch[2]})
        p = out_dir / "lab-health.bin"
        p.write_bytes(bytes(buf))
        files.append({"name": p.name, "role": "payload", "format": "fixed-binary", "layout": HEALTH_FMT})
        np.save(out_dir / "reference" / "labels.npy", np.array(labels, dtype=np.int8))
        reference["labels"] = {"positive": int(sum(labels)), "negative": int(n - sum(labels)), "definition": "ch0 +15 degC injected"}
        unit_dict = {"ch0": "degC", "ch1": "degC", "ch2": "V", "ch3": "V", "ch4": "degC", "ch5-7": "unused (0.0)"}
    elif family == "LAB-EVENT":
        buf = bytearray()
        msgs = ["SELF-TEST PASS", "CAL CHECK", "HEARTBEAT", "MODE CHANGE", "OPERATOR NOTE", "LOG ROTATE", "SYNC", "IDLE"]
        for i in range(n):
            t = t_of(i)
            code = int(rng.poisson(1.0) > 0) * int(rng.integers(1, 9))
            if i in gap_idx:
                continue
            text = (msgs[code - 1] if code else "").encode().ljust(96, b"\0")
            body = struct.pack(EVENT_FMT[:-1], b"LEVT", i, int(t * 1000), code, 0, 0, text)
            rec = body + struct.pack("<I", _crc(body))
            if i in bad_idx:
                rec = rec[:40] + bytes([rec[40] ^ 0xFF]) + rec[41:]
            buf += rec
            payload_records += 1
            if len(preview) < 20:
                preview.append({"sample_index": i, "sample_time_s": t, "event_code": code, "text": text.rstrip(b'\0').decode()})
        p = out_dir / "lab-event.bin"
        p.write_bytes(bytes(buf))
        files.append({"name": p.name, "role": "payload", "format": "fixed-binary", "layout": EVENT_FMT})
        unit_dict = {"event_code": "enum 0..8", "sample_time_ms": "ms"}
    elif family == "LAB-VIB":
        blocks, index = [], []
        for i in range(n):
            t = t_of(i)
            x = np.linspace(0, 2 * math.pi * 4, 128, dtype=np.float32)
            blk = (1.2 * np.sin(x + t) + rng.normal(0, 0.1, 128)).astype(np.float32)
            if i in gap_idx:
                continue
            if i in bad_idx:
                blk[int(rng.integers(0, 128))] = np.nan
            blocks.append(blk)
            index.append(i)
            payload_records += 1
        arr = np.stack(blocks) if blocks else np.zeros((0, 128), np.float32)
        np.save(out_dir / "lab-vib.npy", arr)
        np.save(out_dir / "lab-vib-index.npy", np.array(index, dtype=np.uint32))
        files += [{"name": "lab-vib.npy", "role": "payload", "format": "numpy-npy", "layout": "(N,128) float32"},
                  {"name": "lab-vib-index.npy", "role": "index", "format": "numpy-npy", "layout": "(N,) uint32 sample_index"}]
        preview = [{"sample_index": index[k], "mean": float(arr[k].mean()), "rms": float(np.sqrt(np.nanmean(arr[k] ** 2)))}
                   for k in range(min(20, len(index)))]
        unit_dict = {"samples": "mm/s", "block": "128 samples"}
    elif family == "LAB-IMG":
        imgdir = out_dir / "images"
        imgdir.mkdir(exist_ok=True)
        for i in range(n):
            if i in gap_idx:
                continue
            yy, xx = np.mgrid[0:64, 0:64]
            board = (((xx // 8) + (yy // 8)) % 2) * 120
            img = np.clip(board + xx * 2 + rng.integers(0, 12, (64, 64)) + i % 16, 0, 255).astype(np.uint8)
            name = f"img_{i:06d}.png"
            Image.fromarray(img, mode="L").save(imgdir / name, optimize=True)
            if i in bad_idx:
                b = (imgdir / name).read_bytes()
                (imgdir / name).write_bytes(b[: len(b) // 2])  # truncated file -> decoding failure
            payload_records += 1
            if len(preview) < 20:
                preview.append({"sample_index": i, "file": f"images/{name}", "mean_dn": float(img.mean())})
        files.append({"name": "images/", "role": "payload", "format": "png-sequence", "layout": "64x64 uint8 grayscale"})
        unit_dict = {"pixel": "DN (uint8)"}
    elif family == "LAB-TEMP-PAIR":
        sa, sb = float(params.get("sigma_a", 0.2)), float(params.get("sigma_b", 0.4))
        rho, bias_b = float(params.get("rho", 0.0)), float(params.get("bias_b", 0.0))
        drift = float(params.get("drift_sigma", 0.0))
        unit_b = params.get("unit_b", "degC")
        ref = 22.0 + np.cumsum(rng.normal(0, drift, n)) if drift > 0 else np.full(n, 22.0)
        z1 = rng.normal(0, 1, n)
        z2 = rho * z1 + math.sqrt(max(0.0, 1 - rho * rho)) * rng.normal(0, 1, n)
        a = ref + sa * z1
        b = ref + bias_b + sb * z2
        if unit_b == "degF":
            b = b * 9 / 5 + 32
        miss_a = rng.random(n) < missing_rate
        miss_b = rng.random(n) < missing_rate
        tbl = pa.table({"sample_index": np.arange(n, dtype=np.int64), "sample_time_s": np.arange(n) / spec["rate_hz"],
                        "sensor_a": pa.array(np.where(miss_a, np.nan, a), mask=miss_a),
                        "sensor_b": pa.array(np.where(miss_b, np.nan, b), mask=miss_b)},
                       metadata={"sensor_a.unit": "degC", "sensor_b.unit": unit_b, "sensor_a.sigma": str(sa), "sensor_b.sigma": str(sb),
                                 "quantity": "temperature of static laboratory object LAB-OBJ-1",
                                 "declared_independent": "true"})
        pq.write_table(tbl, out_dir / "lab-temp-pair.parquet")
        pq.write_table(pa.table({"sample_index": np.arange(n), "reference_degC": ref}), out_dir / "reference" / "reference.parquet")
        files.append({"name": "lab-temp-pair.parquet", "role": "payload", "format": "parquet", "layout": "sample_index, sample_time_s, sensor_a, sensor_b"})
        payload_records = n
        unit_dict = {"sensor_a": "degC", "sensor_b": unit_b, "sample_time_s": "s"}
        reference.update({"sigma_a": sa, "sigma_b": sb, "rho_true": rho, "bias_b_true": bias_b, "drift_sigma": drift})
        preview = [{"sample_index": i, "sensor_a": None if miss_a[i] else float(a[i]), "sensor_b": None if miss_b[i] else float(b[i])}
                   for i in range(min(20, n))]
        gap_idx = set(np.nonzero(miss_a | miss_b)[0].tolist())
    elif family == "GRAM1-TELEMETRY":
        from ..simulation.model import GenericAircraftModel
        from ..simulation.scenario_defaults import default_config
        m = GenericAircraftModel(default_config(), seed)
        cols: dict[str, list] = {k: [] for k in ("t_s", "ias_kt", "alt_ft", "vs_fpm", "pitch_deg", "roll_deg", "hdg_deg", "mach",
                                                  "eng1_n1_pct", "eng2_n1_pct", "eng1_egt_degC", "eng2_oilp_kPa", "fuel_total_kg",
                                                  "hyd_a_MPa", "hyd_b_MPa", "dc_bus_V")}
        for i in range(n):
            for _ in range(10):
                m.step(0.1)
            a = m.air_data_truth()
            e1, e2 = m.engine_truth(0), m.engine_truth(1)
            hy, el = m.hydraulic_truth(), m.electrical_truth()
            row = [m.t, a["IAS_KT"] + rng.normal(0, 0.8), a["ALT_FT"] + rng.normal(0, 8), a["VS_FPM"] + rng.normal(0, 35),
                   a["PITCH"] + rng.normal(0, 0.1), a["ROLL"] + rng.normal(0, 0.1), (a["HDG"] + rng.normal(0, 0.3)) % 360, a["MACH"],
                   e1["N1"] + rng.normal(0, 0.3), e2["N1"] + rng.normal(0, 0.3), e1["EGT"] + rng.normal(0, 3), e2["OILP"] + rng.normal(0, 3),
                   sum(m.s.fuel_kg.values()) + rng.normal(0, 4), hy["A.P"] + rng.normal(0, 0.08), hy["B.P"] + rng.normal(0, 0.08),
                   el["DCV"] + rng.normal(0, 0.05)]
            for k, v in zip(cols, row):
                cols[k].append(None if i in gap_idx and k != "t_s" else float(v))
        tbl = pa.table(cols)
        pq.write_table(tbl, out_dir / "gram1-telemetry.parquet")
        with open(out_dir / "gram1-telemetry.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(cols.keys())
            for i in range(n):
                w.writerow(["" if cols[k][i] is None else f"{cols[k][i]:.4f}" for k in cols])
        files += [{"name": "gram1-telemetry.parquet", "role": "payload", "format": "parquet"},
                  {"name": "gram1-telemetry.csv", "role": "payload-copy", "format": "csv"}]
        payload_records = n
        unit_dict = {k: k.rsplit("_", 1)[-1] for k in cols}
        preview = [{k: cols[k][i] for k in list(cols)[:8]} for i in range(min(20, n))]

    elif family in V2_FAMILIES:
        r = generate_v2(family, seed, duration_s, out_dir, missing_rate, invalid_rate, params)
        files += r["files"]
        if (out_dir / "receipts.jsonl").exists():
            files.append({"name": "receipts.jsonl", "role": "payload-copy", "format": "jsonl", "layout": "one receipt per line"})
        payload_records = r["payload_records"]
        unit_dict = r["unit_dictionary"]
        preview = r["preview"]
        gap_idx, bad_idx = r["gap"], r["bad"]
        reference["expected_records"] = r["expected_records"]
        reference["limitations"] = r["limitations"]

    # integrity + size accounting
    actual = 0
    for f in files:
        p = out_dir / f["name"]
        if p.is_dir():
            sizes = [(q, q.stat().st_size) for q in sorted(p.iterdir())]
            f["size_bytes"] = sum(s for _, s in sizes)
            h = hashlib.sha384()
            for q, _ in sizes:
                h.update(q.name.encode())
                h.update(q.read_bytes())
            f["sha384"] = h.hexdigest()
            f["file_count"] = len(sizes)
        else:
            f["size_bytes"] = p.stat().st_size
            f["sha384"] = sha384_path(p)
        if f["role"] != "payload-copy":
            actual += f["size_bytes"]
    (out_dir / "reference" / "reference.json").write_text(json.dumps(reference, indent=2, default=str))
    expected_payload = payload_records * spec["record_bytes"] if spec["record_bytes"] else None
    manifest = {
        "fixture_family": family, "name": spec["name"], "description": spec["description"], "category": spec["category"],
        "schema_version": SCHEMA_VERSION, "generator_version": GENERATOR_VERSION, "seed": seed, "duration_s": duration_s,
        "missing_rate": missing_rate, "invalid_rate": invalid_rate,
        "sampling": {"rate_hz": spec["rate_hz"], "nominal_samples": n}, "format": spec["format"],
        "record_count": payload_records, "record_bytes": spec["record_bytes"] or None,
        "expected_records": reference.get("expected_records", n),
        "expected_payload_bytes": expected_payload, "actual_file_bytes": actual,
        "size_difference_bytes": (actual - expected_payload) if expected_payload is not None else None,
        "unit_dictionary": unit_dict, "value_domain": spec["value_domain"], "noise_model": spec["noise"],
        "missing_value_policy": "Missing samples are absent from the payload (gap in sample_index) or null in columnar formats; never zero-filled.",
        "declared_missing": sorted(int(i) for i in gap_idx), "declared_invalid": sorted(int(i) for i in bad_idx),
        "params": params, "files": files, "reference_location": "reference/ (restricted: truth.view permission)",
        "licence": "Synthetic data generated by PRISM-LAB; internal laboratory use.",
        "allowed_use": "Non-operational laboratory research, testing and demonstration only.",
        "limitations": " ".join(["SYNTHETIC benign fixture. Not an aircraft sensor format, not recorded from any platform."]
                                + list(reference.get("limitations", []))),
        "classification": "LAB-SYNTHETIC / NON-OPERATIONAL", "synthetic": True, "preview": preview,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    return manifest


def read_records(family: str, out_dir: Path) -> dict[str, Any]:
    """Parse payload back, verifying CRC / decodability; returns records + rejected list with reasons."""
    spec = FAMILIES[family]
    recs, rejected = [], []
    if family in V2_FAMILIES:
        return read_v2(family, out_dir)
    if spec["format"] == "fixed-binary":
        size = spec["record_bytes"]
        data = (out_dir / f"{family.lower()}.bin").read_bytes()
        if len(data) % size:
            rejected.append({"offset": len(data) - len(data) % size, "reason": "TRAILING_PARTIAL_RECORD"})
        fmt = {32: SCALAR_FMT, 64: HEALTH_FMT, 128: EVENT_FMT}[size]
        for off in range(0, len(data) - len(data) % size, size):
            raw = data[off:off + size]
            fields = struct.unpack(fmt, raw)
            crc_ok = _crc(raw[:-4]) == fields[-1]
            idx = fields[1]
            if fields[0] != spec["magic"]:
                rejected.append({"sample_index": idx, "offset": off, "reason": "BAD_MAGIC"})
                continue
            if not crc_ok:
                rejected.append({"sample_index": idx, "offset": off, "reason": "CRC_MISMATCH"})
                continue
            if size == 32:
                recs.append({"sample_index": idx, "t": fields[2] / 1000, "value": fields[3]})
            elif size == 64:
                recs.append({"sample_index": idx, "t": fields[2] / 1000, "value": fields[6], "status_word": fields[3],
                             "channels": list(fields[6:14])})
            else:
                recs.append({"sample_index": idx, "t": fields[2] / 1000, "value": fields[3],
                             "text": fields[6].rstrip(b"\0").decode(errors="replace")})
    elif family == "LAB-VIB":
        arr = np.load(out_dir / "lab-vib.npy")
        idx = np.load(out_dir / "lab-vib-index.npy")
        for k, i in enumerate(idx.tolist()):
            if not np.isfinite(arr[k]).all():
                rejected.append({"sample_index": i, "reason": "NON_FINITE_SAMPLE"})
                continue
            recs.append({"sample_index": i, "t": i / spec["rate_hz"], "value": float(np.sqrt((arr[k] ** 2).mean()))})
    elif family == "LAB-IMG":
        for f in sorted((out_dir / "images").iterdir()):
            i = int(f.stem.split("_")[1])
            try:
                with Image.open(f) as im:
                    im.load()
                    a = np.asarray(im)
                if a.shape != (64, 64):
                    raise ValueError("shape")
                recs.append({"sample_index": i, "t": i / spec["rate_hz"], "value": float(a.mean())})
            except Exception:
                rejected.append({"sample_index": i, "reason": "IMAGE_DECODE_FAILED"})
    elif family == "LAB-TEMP-PAIR":
        t = pq.read_table(out_dir / "lab-temp-pair.parquet").to_pydict()
        for i, a, b in zip(t["sample_index"], t["sensor_a"], t["sensor_b"]):
            recs.append({"sample_index": i, "t": float(i), "value": a, "value_b": b})
    elif family == "GRAM1-TELEMETRY":
        t = pq.read_table(out_dir / "gram1-telemetry.parquet").to_pydict()
        for i in range(len(t["t_s"])):
            recs.append({"sample_index": i, "t": t["t_s"][i], "value": t["ias_kt"][i], **{k: t[k][i] for k in t}})
    return {"records": recs, "rejected": rejected}
