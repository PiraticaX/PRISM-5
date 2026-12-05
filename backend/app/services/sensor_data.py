"""Sensor data of a recorded run: export (CSV / Parquet) and statistical + physical validation.

Every synthetic observation is generated as  value = truth + N(0, sigma)  with sigma declared per source
(`app/simulation/sources.py`). The recorder writes the observation (`observations.jsonl`) and, separately,
its reference truth and any fault labels (`truth.jsonl`, restricted to `truth.view`). Validation tests the
recorded data against that declared generation model and against physical relations of the GRAM-1 model.
It is evidence about the *synthetic generator and pipeline*, never about any real aircraft or sensor.
"""
from __future__ import annotations

import csv
import io
import json
import math
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from scipy import stats

from ..config import settings
from ..simulation.sources import SOURCE_INDEX

NOTICE = ("SYNTHETIC LABORATORY DATA - GRAM-1 fictional model - simulated observations, not aircraft recordings - "
          "NOT FOR OPERATIONAL USE")
FAMILY_ALPHA = 0.01          # family-wise false-alarm rate for the per-source noise tests (Bonferroni-corrected)
MIN_SAMPLES = 30

BASE_COLUMNS = ["measurement_time_s", "received_at_s", "source_id", "source_type", "sequence_number", "value", "unit",
                "validity", "accepted", "quality_flags", "rejection_reasons", "observation_id", "data_type"]
TRUTH_COLUMNS = ["truth_value", "error", "declared_sigma", "fault_labels", "sensor_anomaly"]


class NoRecording(Exception):
    pass


def recording_dir(eid: str) -> Path:
    return settings.recordings_dir / eid


def _iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:  # a torn final line of a live recording
                continue


def _circular(sid: str) -> bool:
    sd = SOURCE_INDEX.get(sid)
    return bool(sd and sd.extra.get("circular"))


def _err(sid: str, v: float, tv: float) -> float:
    e = v - tv
    if _circular(sid):
        e = (e + 180.0) % 360.0 - 180.0
    return e


def load_rows(eid: str, include_truth: bool, sources: set[str] | None = None, t_from: float | None = None,
              t_to: float | None = None) -> list[dict[str, Any]]:
    """Join recorded observations with their truth records (FIFO per observation id, so duplicates pair correctly)."""
    root = recording_dir(eid)
    if not (root / "observations.jsonl").exists():
        raise NoRecording(eid)
    truth: dict[str, deque] = defaultdict(deque)
    if include_truth:
        for tr in _iter_jsonl(root / "truth.jsonl"):
            if "observation_id" in tr:          # other truth records (e.g. traffic association) are not per-observation
                truth[tr["observation_id"]].append(tr)
    rows = []
    for o in _iter_jsonl(root / "observations.jsonl"):
        sid = o.get("source_id")
        t = o.get("measurement_time")
        if sources and sid not in sources:
            continue
        if isinstance(t, (int, float)):
            if t_from is not None and t < t_from:
                continue
            if t_to is not None and t > t_to:
                continue
        v = (o.get("payload") or {}).get("value")
        r = {"measurement_time_s": t, "received_at_s": o.get("received_at"), "source_id": sid, "source_type": o.get("source_type"),
             "sequence_number": o.get("sequence_number"), "value": v, "unit": o.get("unit"), "validity": o.get("validity"),
             "accepted": bool(o.get("accepted")), "quality_flags": ";".join(o.get("quality_flags") or []),
             "rejection_reasons": ";".join(o.get("rejection_reasons") or []), "observation_id": o.get("observation_id"),
             "data_type": "SIMULATED_OBSERVATION"}
        if include_truth:
            q = truth.get(o.get("observation_id"))
            tr = q.popleft() if q else None
            tv = tr.get("truth_value") if tr else None
            r.update({"truth_value": tv,
                      "error": (_err(sid, float(v), float(tv)) if isinstance(v, (int, float)) and isinstance(tv, (int, float)) else None),
                      "declared_sigma": tr.get("sigma") if tr else None,
                      "fault_labels": ";".join(tr.get("fault_labels") or []) if tr else "",
                      "sensor_anomaly": (tr.get("sensor_anomaly") or "") if tr else ""})
        rows.append(r)
    return rows


def to_csv(rows: list[dict[str, Any]], columns: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode("utf-8")


def to_parquet(rows: list[dict[str, Any]], columns: list[str], meta: dict[str, str]) -> bytes:
    import pyarrow as pa
    import pyarrow.parquet as pq
    table = pa.Table.from_pylist([{c: r.get(c) for c in columns} for r in rows])
    if not rows:
        table = pa.table({c: pa.array([], pa.string()) for c in columns})
    table = table.replace_schema_metadata({**(table.schema.metadata or {}), **{k.encode(): v.encode() for k, v in meta.items()}})
    sink = io.BytesIO()
    pq.write_table(table, sink, compression="zstd")
    return sink.getvalue()


# ------------------------------------------------------------------------------------------------ validation
def _fmt_p(p: float) -> float:
    return float(f"{p:.3g}")


def _noise_tests(e: np.ndarray, sigma: float, alpha: float) -> dict[str, Any]:
    n = len(e)
    mean, sd = float(e.mean()), float(e.std(ddof=1))
    z_bias = mean / (sigma / math.sqrt(n))
    p_bias = 2 * stats.norm.sf(abs(z_bias))
    chi2 = (n - 1) * sd ** 2 / sigma ** 2
    p_var = 2 * min(stats.chi2.cdf(chi2, n - 1), stats.chi2.sf(chi2, n - 1))
    p_ks = float(stats.kstest(e / sigma, "norm").pvalue)
    r1 = float(np.corrcoef(e[:-1], e[1:])[0, 1]) if n > 3 and e[:-1].std() > 0 and e[1:].std() > 0 else 0.0
    p_ac = 2 * stats.norm.sf(abs(r1) * math.sqrt(n))
    tests = {"bias": {"statistic": round(z_bias, 3), "p_value": _fmt_p(p_bias), "pass": bool(p_bias >= alpha),
                      "what": "mean error = 0 (z-test with declared sigma)"},
             "variance": {"statistic": round(chi2 / (n - 1), 4), "p_value": _fmt_p(p_var), "pass": bool(p_var >= alpha),
                          "what": "error variance = sigma^2 (chi-square; statistic shown as s^2/sigma^2)"},
             "normality": {"statistic": None, "p_value": _fmt_p(p_ks), "pass": bool(p_ks >= alpha),
                           "what": "error/sigma ~ N(0,1) (Kolmogorov-Smirnov)"},
             "independence": {"statistic": round(r1, 4), "p_value": _fmt_p(p_ac), "pass": bool(p_ac >= alpha),
                              "what": "lag-1 autocorrelation = 0"}}
    return {"n": n, "mean_error": mean, "std_error": sd, "declared_sigma": sigma, "tests": tests,
            "result": "PASS" if all(t["pass"] for t in tests.values()) else "FAIL"}


def _near_bound(sid: str, truth: np.ndarray, sigma: float) -> bool:
    sd = SOURCE_INDEX.get(sid)
    if not sd or not sd.plausible:
        return False
    lo, hi = sd.plausible
    return bool(np.any(truth - 4 * sigma < lo) or np.any(truth + 4 * sigma > hi))


def _series(rows: list[dict[str, Any]], sid: str) -> tuple[np.ndarray, np.ndarray]:
    """Valid, accepted observations of one source: what an analyst sees. Truth and fault labels are NOT used,
    so physical checks can genuinely detect anomalies the live pipeline let through."""
    pts = [(r["measurement_time_s"], float(r["value"])) for r in rows
           if r["source_id"] == sid and r["accepted"] and r["validity"] == "VALID"
           and isinstance(r["value"], (int, float)) and isinstance(r["measurement_time_s"], (int, float))]
    pts.sort()
    if not pts:
        return np.array([]), np.array([])
    a = np.array(pts)
    return a[:, 0], a[:, 1]


def _redundancy_checks(rows: list[dict[str, Any]], alpha: float) -> list[dict[str, Any]]:
    out = []
    pairs = [("ADC-1.IAS", "ADC-2.IAS"), ("ADC-1.ALT", "ADC-2.ALT"), ("ADC-1.VS", "ADC-2.VS"), ("AHRS-1.PITCH", "AHRS-2.PITCH"),
             ("AHRS-1.ROLL", "AHRS-2.ROLL"), ("AHRS-1.HDG", "AHRS-2.HDG"), ("HYD-A.P1", "HYD-A.P2"), ("HYD-B.P1", "HYD-B.P2")]
    for a, b in pairs:
        ta, va = _series(rows, a)
        tb, vb = _series(rows, b)
        common, ia, ib = np.intersect1d(np.round(ta, 4), np.round(tb, 4), return_indices=True)
        name = f"Redundant pair {a} vs {b}"
        if len(common) < MIN_SAMPLES:
            out.append({"id": f"RED-{a}", "name": name, "result": "NOT_RUN", "detail": f"{len(common)} time-aligned valid pairs (< {MIN_SAMPLES})."})
            continue
        d = va[ia] - vb[ib]
        if _circular(a):
            d = (d + 180.0) % 360.0 - 180.0
        sig = math.sqrt(SOURCE_INDEX[a].sigma ** 2 + SOURCE_INDEX[b].sigma ** 2)
        z = float(d.mean()) / (sig / math.sqrt(len(d)))
        ratio = float(d.std(ddof=1)) / sig
        p = 2 * stats.norm.sf(abs(z))
        ok = p >= alpha and 0.8 <= ratio <= 1.25
        out.append({"id": f"RED-{a}", "name": name, "result": "PASS" if ok else "FAIL", "n": int(len(d)),
                    "detail": f"mean difference {d.mean():.4g} (z {z:.2f}, p {p:.3g}); spread {ratio:.3f} x expected "
                              f"sqrt(sigma_a^2+sigma_b^2) = {sig:.4g}. Pass: p >= {alpha:.2g} and spread ratio 0.8-1.25."})
    return out


def _window_slope(t: np.ndarray, v: np.ndarray) -> tuple[float, float]:
    tc = t - t.mean()
    sxx = float((tc ** 2).sum())
    slope = float((tc * (v - v.mean())).sum() / sxx)
    resid = v - (v.mean() + slope * tc)
    se = math.sqrt(float((resid ** 2).sum()) / max(len(t) - 2, 1) / sxx)
    return slope, se


def _alt_vs_check(rows: list[dict[str, Any]], window_s: float = 5.0) -> dict[str, Any]:
    ta, alt = _series(rows, "ADC-1.ALT")
    tv, vs = _series(rows, "ADC-1.VS")
    name = "Kinematics: d(ADC-1.ALT)/dt agrees with ADC-1.VS"
    if len(ta) < 50 or len(tv) < 50:
        return {"id": "PHY-ALT-VS", "name": name, "result": "NOT_RUN", "detail": "Too few valid altitude / vertical-speed samples."}
    zs, diffs = [], []
    t0 = max(ta.min(), tv.min())
    while t0 + window_s <= min(ta.max(), tv.max()):
        ma = (ta >= t0) & (ta < t0 + window_s)
        mv = (tv >= t0) & (tv < t0 + window_s)
        if ma.sum() >= 10 and mv.sum() >= 10:
            slope, se = _window_slope(ta[ma], alt[ma])          # ft/s
            vs_mean = float(vs[mv].mean()) / 60.0               # ft/s
            se_vs = float(vs[mv].std(ddof=1)) / 60.0 / math.sqrt(mv.sum())
            diffs.append((slope - vs_mean) * 60.0)
            zs.append((slope - vs_mean) / math.sqrt(se ** 2 + se_vs ** 2))
        t0 += window_s
    if len(zs) < 6:
        return {"id": "PHY-ALT-VS", "name": name, "result": "NOT_RUN", "detail": f"Only {len(zs)} complete {window_s:.0f}-s windows."}
    z = np.abs(np.array(zs))
    frac = float((z <= 3.0).mean())
    ok = frac >= 0.95
    return {"id": "PHY-ALT-VS", "name": name, "result": "PASS" if ok else "FAIL", "n": len(zs),
            "detail": f"{len(zs)} windows of {window_s:.0f} s; median |difference| {np.median(np.abs(diffs)):.1f} ft/min; "
                      f"{frac * 100:.1f}% of windows within 3 combined standard errors (pass >= 95%)."}


def _fuel_balance_check(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Q_total(t) + integral(FF1 + FF2) dt should be constant. Fit a line to that residual; its slope is the unmetered
    loss rate (kg/s) and must be zero within 3 standard errors (or below 1 % of the burn rate)."""
    name = "Mass balance: fuel-quantity decrease equals integrated fuel flow"
    tanks = [_series(rows, s) for s in ("FUEL-L.QTY", "FUEL-C.QTY", "FUEL-R.QTY")]
    ff = [_series(rows, s) for s in ("FUEL-1.FF", "FUEL-2.FF")]
    if any(len(t) < 20 for t, _ in tanks) or any(len(t) < 20 for t, _ in ff):
        return {"id": "PHY-FUEL", "name": name, "result": "NOT_RUN", "detail": "Too few valid fuel-quantity / fuel-flow samples (needs ~20 s of run)."}
    t0 = max(float(t[0]) for t, _ in tanks + ff)
    t1 = min(float(t[-1]) for t, _ in tanks + ff)
    grid = np.round(tanks[0][0][(tanks[0][0] >= t0) & (tanks[0][0] <= t1)], 4)
    if len(grid) < 20:
        return {"id": "PHY-FUEL", "name": name, "result": "NOT_RUN", "detail": "Not enough overlapping fuel samples."}
    total = sum(np.interp(grid, t, v) for t, v in tanks)
    fine = np.linspace(grid[0], grid[-1], max(200, len(grid) * 10))
    flow = sum(np.interp(fine, t, v) for t, v in ff) / 3600.0                       # kg/s
    cum = np.concatenate([[0.0], np.cumsum(0.5 * (flow[1:] + flow[:-1]) * np.diff(fine))])
    resid = total + np.interp(grid, fine, cum)                                      # constant if mass balance holds
    slope, se = _window_slope(grid, resid)                                          # kg/s
    burn = float(cum[-1] / (fine[-1] - fine[0]))
    loss_kgh, se_kgh = -slope * 3600.0, se * 3600.0
    ok = abs(slope) <= max(3.0 * se, 0.01 * burn)
    return {"id": "PHY-FUEL", "name": name, "result": "PASS" if ok else "FAIL", "n": int(len(grid)),
            "detail": f"over {grid[-1] - grid[0]:.0f} s: burn by flow {burn * 3600:.0f} kg/h; unmetered loss {loss_kgh:+.1f} "
                      f"+/- {se_kgh:.1f} kg/h (pass: within 3 standard errors or below 1% of burn). A FAIL with a positive "
                      f"loss means fuel disappears without passing the flow meters, e.g. a fuel-leak condition."}


INS_DRIFT_RATE = 0.8    # m/sqrt(s): declared random-walk drift of the simulated INS (simulation/model.py)


def _ins_drift_check(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """INS error must stay inside its declared random-walk envelope: |e(t)| <= 3 * sqrt(q^2 t + sigma^2)."""
    name = "INS drift within declared random-walk bound (3 sigma envelope)"
    pts = [(r["measurement_time_s"], r["error"], r["declared_sigma"] or 0.0) for r in rows
           if r["source_id"] in ("NAV-INS.X", "NAV-INS.Y") and r["accepted"] and r["validity"] == "VALID"
           and isinstance(r.get("error"), (int, float)) and not r["fault_labels"]]
    if len(pts) < MIN_SAMPLES:
        return {"id": "PHY-INS-DRIFT", "name": name, "result": "NOT_RUN", "detail": f"{len(pts)} clean INS samples (< {MIN_SAMPLES})."}
    inside = [abs(e) <= 3.0 * math.sqrt(INS_DRIFT_RATE ** 2 * max(t, 0.0) + sg ** 2) for t, e, sg in pts]
    frac = sum(inside) / len(pts)
    worst = max(abs(e) / math.sqrt(INS_DRIFT_RATE ** 2 * max(t, 0.0) + sg ** 2) for t, e, sg in pts)
    ok = frac >= 0.97
    return {"id": "PHY-INS-DRIFT", "name": name, "result": "PASS" if ok else "FAIL", "n": len(pts),
            "detail": f"{frac * 100:.1f}% of samples inside the 3-sigma envelope (pass >= 97%; samples of one random walk are "
                      f"correlated, so the threshold is below the pointwise 99.7%); worst |error| / envelope sigma = {worst:.2f}."}


def validate(eid: str, conditions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    rows = load_rows(eid, include_truth=True)
    by_src: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_src[r["source_id"]].append(r)
    testable = [sid for sid, sd in SOURCE_INDEX.items() if sd.getter is not None and sd.sigma > 0]
    alpha = FAMILY_ALPHA / max(1, 4 * len(testable))
    per_source = []
    for sid in testable:
        rs = by_src.get(sid, [])
        clean = [r for r in rs if r["accepted"] and r["validity"] == "VALID" and not r["fault_labels"] and not r["sensor_anomaly"]
                 and isinstance(r.get("error"), (int, float))]
        base = {"source_id": sid, "unit": SOURCE_INDEX[sid].unit, "recorded": len(rs), "used": len(clean),
                "excluded_faulted": sum(1 for r in rs if r["fault_labels"] or r["sensor_anomaly"]),
                "excluded_not_valid": sum(1 for r in rs if not (r["accepted"] and r["validity"] == "VALID"))}
        if len(clean) < MIN_SAMPLES:
            per_source.append({**base, "result": "NOT_RUN", "reason": f"{len(clean)} clean samples (< {MIN_SAMPLES})."})
            continue
        e = np.array([r["error"] for r in sorted(clean, key=lambda r: (r["measurement_time_s"], r["sequence_number"] or 0))])
        tv = np.array([r["truth_value"] for r in clean], dtype=float)
        sigma = float(SOURCE_INDEX[sid].sigma)
        if SOURCE_INDEX[sid].extra.get("noise_model") == "random_walk":
            per_source.append({**base, "result": "NOT_APPLICABLE",
                               "reason": "Declared random-walk drift source: errors are not independent N(0, sigma) draws, so the "
                                         "white-noise tests do not apply. Drift is checked against its declared bound instead."})
            continue
        if _near_bound(sid, tv, sigma):
            per_source.append({**base, "result": "NOT_APPLICABLE",
                               "reason": "Truth lies within 4 sigma of the plausibility bound; out-of-range draws are rejected by "
                                         "the ingest validator, so the error distribution is truncated by design."})
            continue
        per_source.append({**base, **_noise_tests(e, sigma, alpha)})

    # anomaly signatures: what the labelled faults did to the data, and how often the pipeline flagged them
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        for lab in filter(None, (r.get("fault_labels") or "").split(";")):
            groups[lab.split(":")[0]].append(r)
        if r.get("sensor_anomaly"):
            groups["CONDITION:" + r["sensor_anomaly"]].append(r)
    signatures = []
    for lab, rs in sorted(groups.items()):
        errs = [r["error"] / r["declared_sigma"] for r in rs if isinstance(r.get("error"), (int, float)) and r.get("declared_sigma")]
        flagged = sum(1 for r in rs if not r["accepted"] or r["validity"] != "VALID")
        signatures.append({"label": lab, "records": len(rs), "sources": sorted({r["source_id"] for r in rs}),
                           "flagged_by_pipeline": flagged, "flagged_pct": round(100.0 * flagged / len(rs), 1),
                           "mean_error_sigma": round(float(np.mean(errs)), 2) if errs else None,
                           "rms_error_sigma": round(float(np.sqrt(np.mean(np.square(errs)))), 2) if errs else None})

    physical = _redundancy_checks(rows, alpha) + [_alt_vs_check(rows), _fuel_balance_check(rows), _ins_drift_check(rows)]
    # Explain each physical inconsistency with the hidden anomaly labels (truth) of the sources it used.
    labels_by_src: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r["accepted"] and r["validity"] == "VALID":
            for lab in filter(None, (r.get("fault_labels") or "").split(";")):
                labels_by_src[r["source_id"]].add(lab.split(":")[0])
            if r.get("sensor_anomaly"):
                labels_by_src[r["source_id"]].add("CONDITION:" + r["sensor_anomaly"])
    check_sources = {"PHY-INS-DRIFT": ["NAV-INS.X", "NAV-INS.Y"], "PHY-ALT-VS": ["ADC-1.ALT", "ADC-1.VS"], "PHY-FUEL": ["FUEL-L.QTY", "FUEL-C.QTY", "FUEL-R.QTY", "FUEL-1.FF", "FUEL-2.FF"]}
    model_conds = sorted({c.get("kind") for c in (conditions or []) if c.get("kind")})
    for c in physical:
        srcs = check_sources.get(c["id"]) or [s.strip() for s in c["name"].replace("Redundant pair ", "").split(" vs ")]
        expl = sorted(set().union(*(labels_by_src.get(s, set()) for s in srcs)))
        if c["id"] == "PHY-FUEL":
            expl += [f"CONDITION:{k}" for k in model_conds if k.startswith("FUEL_LEAK")]
        c["anomaly_labels_on_inputs"] = expl
        if c["result"] == "FAIL":
            c["explained"] = bool(expl)
    ran = [s for s in per_source if s["result"] in ("PASS", "FAIL")]
    phys_ran = [c for c in physical if c["result"] in ("PASS", "FAIL")]
    noise_failed = [s["source_id"] for s in ran if s["result"] == "FAIL"]
    phys_failed = [c["id"] for c in phys_ran if c["result"] == "FAIL"]
    noise_res = "NOT_RUN" if not ran else ("PASS" if not noise_failed else "FAIL")
    phys_res = "NOT_RUN" if not phys_ran else ("PASS" if not phys_failed else "FAIL")
    failed = noise_failed + phys_failed
    overall = "NOT_RUN" if noise_res == "NOT_RUN" else ("PASS" if not failed else "FAIL")
    unexplained = [c["id"] for c in phys_ran if c["result"] == "FAIL" and not c.get("explained")]
    leak_active = any(str(k).startswith("FUEL_LEAK") for k in model_conds)
    return {
        "experiment_id": eid, "overall": overall, "failed": failed, "records_analysed": len(rows),
        "noise_model_result": noise_res, "physical_consistency_result": phys_res,
        "unexplained_inconsistencies": unexplained, "model_conditions_applied": model_conds,
        "sources_tested": len(ran), "sources_passed": sum(1 for s in ran if s["result"] == "PASS"),
        "physical_checks_run": len(phys_ran), "physical_checks_passed": sum(1 for c in phys_ran if c["result"] == "PASS"),
        "alpha_per_test": alpha, "family_alpha": FAMILY_ALPHA,
        "method": ("Each synthetic observation is generated as value = truth + N(0, sigma). For every source with a declared "
                   "sigma, the recorded errors of VALID, unfaulted records are tested for zero bias, variance sigma^2, normality "
                   "and independence; Bonferroni-corrected so that a correct generator fails any test with probability <= "
                   f"{FAMILY_ALPHA:g}. Physical checks use the recorded observations only (no truth)."),
        "per_source": per_source, "physical_checks": physical, "anomaly_signatures": signatures,
        "notes": (["A fuel-leak condition was applied in this run; the fuel mass-balance check is expected to FAIL."] if leak_active else [])
                 + (["Physical checks use observations only and therefore also catch anomalies that passed live validation "
                     "(e.g. sub-tolerance conflicts); each FAIL lists the hidden anomaly labels on its inputs."] if phys_failed else [])
                 + ["Records removed by missing-data faults never reach the recording; their effect is the MISSING status, not a row.",
                    NOTICE],
        "data_type": "DERIVED",
    }
