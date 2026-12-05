"""Generic scalar measurement-fusion teaching workbench (handbook §83).

Two benign readings of the same laboratory object. Methods are textbook estimators, not an aircraft
estimator and not tactical sensor fusion. Results are evaluated against a restricted reference.
"""
from __future__ import annotations

import math
import time
from typing import Any

import numpy as np

VERSIONS = {"sensor-a-only": "1.0.0", "sensor-b-only": "1.0.0", "arithmetic-mean": "1.0.0", "inverse-variance": "1.0.0",
            "kalman-random-walk": "1.0.0", "median-available": "1.0.0", "covariance-intersection": "1.1.0",
            "conservative-fallback": "1.1.0"}
METHOD_DOC = {
    "sensor-a-only": "Reading A; uncertainty = declared sigma_a.",
    "sensor-b-only": "Reading B; uncertainty = declared sigma_b.",
    "arithmetic-mean": "(a + b)/2; variance (va + vb)/4 assuming independence.",
    "inverse-variance": "(a/va + b/vb)/(1/va + 1/vb); variance 1/(1/va + 1/vb). Requires independence, same unit and quantity.",
    "kalman-random-walk": "Scalar Kalman filter, random-walk process noise q, sequential update with both readings.",
    "median-available": "Median of available readings (robust baseline, no uncertainty model).",
    "covariance-intersection": "Covariance intersection: consistent for any unknown cross-correlation. For two scalars the "
                               "trace-minimising weight is 0 or 1, so the result equals the more precise reading (no fusion gain claimed).",
    "conservative-fallback": "Inverse-variance when independence and time alignment are established; otherwise covariance "
                             "intersection. States which branch was used.",
}


def inverse_variance(a: float, b: float, va: float, vb: float) -> tuple[float, float]:
    if va <= 0 or vb <= 0:
        raise ValueError("variances must be positive")
    w = 1 / va + 1 / vb
    return (a / va + b / vb) / w, 1 / w


def textbook_check() -> dict[str, Any]:
    est, var = inverse_variance(22.0, 22.4, 0.04, 0.16)
    return {"inputs": {"a": 22.0, "b": 22.4, "va": 0.04, "vb": 0.16, "unit": "degC"}, "expected": {"estimate": 22.08, "variance": 0.032},
            "implementation": {"estimate": est, "variance": var},
            "independent_calculation": {"estimate": (22.0 * 25 + 22.4 * 6.25) / 31.25, "variance": 1 / 31.25},
            "pass": abs(est - 22.08) < 1e-9 and abs(var - 0.032) < 1e-12}


def assumption_checks(meta: dict[str, Any], a: np.ndarray, b: np.ndarray, ref: np.ndarray | None) -> list[dict[str, Any]]:
    out = []
    ua, ub = meta.get("sensor_a.unit"), meta.get("sensor_b.unit")
    out.append({"id": "SAME_UNIT", "description": "Both readings use the same unit", "result": "PASS" if ua == ub else "FAIL",
                "detail": f"{ua} vs {ub}"})
    sa, sb = float(meta.get("sensor_a.sigma", "nan")), float(meta.get("sensor_b.sigma", "nan"))
    out.append({"id": "POSITIVE_VARIANCE", "description": "Declared variances known and positive",
                "result": "PASS" if sa > 0 and sb > 0 else "FAIL", "detail": f"sigma_a={sa}, sigma_b={sb}"})
    out.append({"id": "SAME_QUANTITY", "description": "Readings refer to the same quantity of a static object",
                "result": "PASS" if meta.get("quantity") else "UNKNOWN", "detail": meta.get("quantity", "not declared")})
    m = ~np.isnan(a) & ~np.isnan(b)
    if ref is not None and m.sum() > 10:
        ra, rb = a[m] - ref[m], b[m] - ref[m]
        rho = float(np.corrcoef(ra, rb)[0, 1])
        bias = float(np.mean(rb) - np.mean(ra))
        out.append({"id": "INDEPENDENCE", "description": "Residual correlation |rho| <= 0.3 (evaluated against restricted reference)",
                    "result": "PASS" if abs(rho) <= 0.3 else "FAIL", "detail": f"empirical rho = {rho:.3f} over {int(m.sum())} paired samples"})
        out.append({"id": "NO_RELATIVE_BIAS", "description": "Mean residual difference within 3 standard errors",
                    "result": "PASS" if abs(bias) <= 3 * math.sqrt((sa ** 2 + sb ** 2) / m.sum()) else "FAIL",
                    "detail": f"mean(b-a residual) = {bias:.3f}"})
    else:
        out.append({"id": "INDEPENDENCE", "description": "Residual correlation", "result": "UNKNOWN",
                    "detail": "insufficient paired data or no reference"})
    return out


def time_alignment(a: np.ndarray, b: np.ndarray, max_lag: int = 20) -> dict[str, Any]:
    """Estimate the sample lag between the two readings from the cross-correlation of their detrended levels."""
    m = ~np.isnan(a) & ~np.isnan(b)
    if m.sum() < 50:
        return {"id": "TIME_ALIGNMENT", "description": "Readings time-aligned (cross-correlation lag = 0)", "result": "UNKNOWN",
                "detail": "fewer than 50 paired samples"}
    idx = np.arange(len(a))[m]
    da, db = a[m], b[m]
    for arr in (da, db):                                   # remove linear trend; the common signal is what remains
        arr -= np.polyval(np.polyfit(idx, arr, 1), idx)
    best, bl = None, 0
    for lag in range(-max_lag, max_lag + 1):
        x, y = (da[lag:], db[:len(db) - lag]) if lag >= 0 else (da[:lag], db[-lag:])
        if len(x) < 30:
            continue
        c = float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-12))
        if best is None or c > best:
            best, bl = c, lag
    signal = best is not None and best > 0.5
    return {"id": "TIME_ALIGNMENT", "description": "Readings time-aligned (cross-correlation lag = 0)",
            "result": "UNKNOWN" if not signal else ("PASS" if bl == 0 else "FAIL"), "lag_samples": bl if signal else None,
            "detail": (f"peak correlation {best:.2f} at lag {bl} samples" if signal else
                       "no common signal strong enough to estimate a lag (static object): alignment not established")}


def run(a: np.ndarray, b: np.ndarray, ref: np.ndarray | None, meta: dict[str, Any], methods: list[str],
        q: float = 1e-4, clock_skew_samples: int = 0) -> dict[str, Any]:
    if clock_skew_samples:                         # laboratory stimulus: reading B delivered with a clock skew
        k = int(clock_skew_samples)
        b = np.concatenate([np.full(k, np.nan), b[:-k]]) if k > 0 else np.concatenate([b[-k:], np.full(-k, np.nan)])
    checks = assumption_checks(meta, a, b, ref)
    checks.append(time_alignment(a, b))
    misaligned = any(c["id"] == "TIME_ALIGNMENT" and c["result"] == "FAIL" for c in checks)
    blocking = {c["id"] for c in checks if c["result"] == "FAIL" and c["id"] in ("SAME_UNIT", "POSITIVE_VARIANCE")}
    indep_fail = any(c["id"] == "INDEPENDENCE" and c["result"] == "FAIL" for c in checks)
    sa, sb = float(meta.get("sensor_a.sigma", "nan")), float(meta.get("sensor_b.sigma", "nan"))
    va, vb = sa * sa, sb * sb
    n = len(a)
    results: dict[str, Any] = {}
    for meth in methods:
        t0 = time.perf_counter()
        if blocking and meth not in ("sensor-a-only", "sensor-b-only", "median-available"):
            results[meth] = {"status": "NO_RESULT", "reason": f"Required assumptions not established: {sorted(blocking)}"}
            continue
        if meth == "inverse-variance" and indep_fail:
            results[meth] = {"status": "NO_RESULT", "reason": "Independence assumption violated (correlated residuals); IVW variance would be wrong."}
            continue
        if meth in ("inverse-variance", "arithmetic-mean", "kalman-random-walk") and misaligned:
            results[meth] = {"status": "NO_RESULT", "reason": "Readings are not time-aligned (clock skew detected); fusing them would combine different instants."}
            continue
        branch = None
        if meth == "conservative-fallback":
            branch = "inverse-variance" if not (indep_fail or misaligned) else "covariance-intersection"
        est = np.full(n, np.nan)
        var = np.full(n, np.nan)
        if meth == "sensor-a-only":
            est, var = a.copy(), np.where(np.isnan(a), np.nan, va)
        elif meth == "sensor-b-only":
            est, var = b.copy(), np.where(np.isnan(b), np.nan, vb)
        elif meth == "arithmetic-mean":
            both = ~np.isnan(a) & ~np.isnan(b)
            est[both] = (a[both] + b[both]) / 2
            var[both] = (va + vb) / 4
        elif meth == "inverse-variance":
            for i in range(n):
                ha, hb = not math.isnan(a[i]), not math.isnan(b[i])
                if ha and hb:
                    est[i], var[i] = inverse_variance(a[i], b[i], va, vb)
                elif ha:
                    est[i], var[i] = a[i], va
                elif hb:
                    est[i], var[i] = b[i], vb
        elif meth == "kalman-random-walk":
            x, P = None, None
            for i in range(n):
                if x is not None:
                    P += q
                for z, r in ((a[i], va), (b[i], vb)):
                    if math.isnan(z):
                        continue
                    if x is None:
                        x, P = z, r
                    else:
                        K = P / (P + r)
                        x += K * (z - x)
                        P *= (1 - K)
                if x is not None:
                    est[i], var[i] = x, P
        elif meth == "covariance-intersection" or branch == "covariance-intersection":
            w = 1.0 if va <= vb else 0.0                  # scalar CI: trace-minimising weight is at a bound
            for i in range(n):
                ha, hb = not math.isnan(a[i]), not math.isnan(b[i])
                if ha and hb:
                    var[i] = 1.0 / (w / va + (1 - w) / vb)
                    est[i] = var[i] * (w * a[i] / va + (1 - w) * b[i] / vb)
                elif ha:
                    est[i], var[i] = a[i], va
                elif hb:
                    est[i], var[i] = b[i], vb
        elif branch == "inverse-variance":
            for i in range(n):
                ha, hb = not math.isnan(a[i]), not math.isnan(b[i])
                if ha and hb:
                    est[i], var[i] = inverse_variance(a[i], b[i], va, vb)
                elif ha:
                    est[i], var[i] = a[i], va
                elif hb:
                    est[i], var[i] = b[i], vb
        elif meth == "median-available":
            est = np.nanmedian(np.vstack([a, b]), axis=0) if n else est
        runtime = (time.perf_counter() - t0) * 1000
        avail = ~np.isnan(est)
        r: dict[str, Any] = {"status": "OK", "version": VERSIONS[meth], "description": METHOD_DOC[meth], "runtime_ms": runtime,
                             "estimates_available": int(avail.sum()), "estimates_missing": int((~avail).sum())}
        if branch:
            r["branch_used"] = branch
            r["branch_reason"] = ("independence and time alignment established" if branch == "inverse-variance"
                                  else "independence or time alignment not established")
        if ref is not None and avail.any():
            err = est[avail] - ref[avail]
            r.update({"rmse": float(np.sqrt(np.mean(err ** 2))), "mae": float(np.mean(np.abs(err))), "bias": float(np.mean(err)),
                      "max_abs_error": float(np.max(np.abs(err))),
                      "residual_histogram": np.histogram(err, bins=20)[0].tolist(),
                      "residual_bin_edges": np.histogram(err, bins=20)[1].tolist()})
            vv = ~np.isnan(var) & avail
            if vv.any():
                sig = np.sqrt(var[vv])
                inside = np.abs(est[vv] - ref[vv]) <= 1.96 * sig
                r.update({"mean_reported_sigma": float(sig.mean()), "coverage_95": float(inside.mean()),
                          "coverage_note": "Fraction of reference values inside reported 95% interval (ideal ~0.95)."})
            else:
                r["uncertainty"] = "Not modelled by this method."
        step = max(1, n // 400)
        r["series"] = {"index": list(range(0, n, step)), "estimate": [None if math.isnan(v) else float(v) for v in est[::step]],
                       "sigma": [None if math.isnan(v) else float(math.sqrt(v)) for v in var[::step]]}
        results[meth] = r
    return {"methods": results, "assumption_checks": checks, "textbook_check": textbook_check(),
            "clock_skew_samples": int(clock_skew_samples)}
