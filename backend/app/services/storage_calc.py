"""Data volume and storage calculator (master instructions §18, handbook §82).

B_raw = f x S x C per source. All outputs are THEORETICAL unless labelled MEASURED.
Decimal units (1 MB = 10^6 B) are used for planning.
"""
from __future__ import annotations

from typing import Any

HANDBOOK_FIXTURES = [("LAB-TEMP", 32, 1.0, 1), ("LAB-PRESS", 32, 5.0, 1), ("LAB-HEALTH", 64, 2.0, 1), ("LAB-VIB", 512, 10.0, 1),
                     ("LAB-IMG", 4096, 2.0, 1), ("LAB-EVENT", 128, 1.0, 1), ("LAB-SCALAR", 32, 10.0, 1)]


def calculate(sources: list[dict[str, Any]], duration_s: float, metadata_overhead_pct: float, compression_ratio: float,
              retention_days: float, experiments_per_day: float) -> dict[str, Any]:
    if duration_s <= 0 or compression_ratio <= 0 or not 0 <= metadata_overhead_pct <= 1000 or retention_days < 0 or experiments_per_day < 0:
        raise ValueError("invalid parameters")
    rows = []
    total_bps = 0.0
    for s in sources:
        f, S, C, n = float(s["rate_hz"]), float(s["payload_bytes"]), float(s.get("channels", 1)), float(s.get("count", 1))
        if f < 0 or S < 0 or C < 1 or n < 1:
            raise ValueError(f"invalid source parameters: {s}")
        bps = f * S * C * n
        total_bps += bps
        rows.append({"name": s.get("name", "source"), "raw_bytes_per_s": bps, "formula": f"{f} Hz x {S:g} B x {C:g} ch x {n:g} src"})
    with_meta = total_bps * (1 + metadata_overhead_pct / 100.0)
    stored_bps = with_meta / compression_ratio
    per_exp = stored_bps * duration_s
    daily = per_exp * experiments_per_day
    return {"per_source": rows, "raw_bytes_per_s": total_bps, "with_metadata_bytes_per_s": with_meta,
            "stored_bytes_per_s": stored_bps, "bytes_per_experiment": per_exp, "daily_bytes": daily,
            "archive_bytes": daily * retention_days,
            "assumptions": {"metadata_overhead_pct": metadata_overhead_pct, "compression_ratio": compression_ratio,
                            "duration_s": duration_s, "experiments_per_day": experiments_per_day, "retention_days": retention_days},
            "data_type": "THEORETICAL", "units": "decimal bytes (1 MB = 1,000,000 B)",
            "note": "Compression ratio and metadata overhead are user assumptions, not measured values."}


def handbook_reference() -> dict[str, Any]:
    rate = sum(S * f * c for _, S, f, c in HANDBOOK_FIXTURES)
    return {"fixtures": [{"name": n, "payload_bytes": S, "rate_hz": f, "bytes_per_s": S * f} for n, S, f, _ in HANDBOOK_FIXTURES],
            "combined_bytes_per_s": rate, "windows": {str(w): rate * w for w in (60, 600, 3600, 86400)},
            "msdf_example": {"stream_MB_per_s": 20, "TB_per_day": 20e6 * 86400 / 1e12,
                             "note": "Illustrative arithmetic example from the MSDF proposal; not a requirement or a generator configuration."}}
