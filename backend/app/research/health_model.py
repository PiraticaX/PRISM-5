"""Research health-anomaly models for the synthetic GRAM-1 subsystems (non-operational).

Models (pure NumPy, deterministic given seed):
  * threshold-rule  — baseline: anomaly if any feature lies outside the GRAM-1 laboratory reference range.
  * logistic-regression — L2-regularised logistic regression trained by full-batch gradient descent.
  * gaussian-nb     — Gaussian naive Bayes.

Labels come from simulator *truth* (controller-applied subsystem conditions) and are available only
in the restricted research environment. A sample is labelled positive when a relevant condition has
been active for >= LABEL_ONSET_S seconds; samples inside the first LABEL_ONSET_S seconds of a
condition are excluded as ambiguous (documented label policy).
"""
from __future__ import annotations

import json
import math
import time
import tracemalloc
from typing import Any

import numpy as np

from ..simulation.model import NOMINAL_RANGES, GenericAircraftModel, Condition
from ..simulation.runtime import HEALTH_FEATURES
from ..simulation.scenario_defaults import default_config
from ..simulation.sources import SOURCE_INDEX

LABEL_ONSET_S = 10.0
HEALTH_CONDITIONS = ["ENG2_OIL_PRESSURE_DECLINE", "ENG1_EGT_RISE", "ENG_VIBRATION_INCREASE", "HYD_B_PRESSURE_LOSS", "ELEC_GEN2_OFFLINE"]
GENERATOR_VERSION = "1.0.0"


def _feature_truth(m: GenericAircraftModel) -> list[float]:
    e1, e2 = m.engine_truth(0), m.engine_truth(1)
    hy, el = m.hydraulic_truth(), m.electrical_truth()
    return [e1["N1"], e1["EGT"], e1["OILP"], e1["VIB"], e2["N1"], e2["EGT"], e2["OILP"], e2["VIB"], hy["A.P"], hy["B.P"],
            el["DCV"], el["GEN1A"], el["GEN2A"]]


def generate_labelled_dataset(seed: int, episodes: int = 24, episode_s: float = 240.0) -> dict[str, Any]:
    """Headless GRAM-1 runs with random truth-level conditions; features carry the registered sensor noise."""
    rng = np.random.default_rng(seed)
    sig = np.array([SOURCE_INDEX[s].sigma for s in HEALTH_FEATURES])
    X, y, kinds, ep = [], [], [], []
    base = default_config()
    for k in range(episodes):
        cfg = json.loads(json.dumps(base))
        cfg["environment"]["turbulence"] = str(rng.choice(["none", "light", "moderate"]))
        cfg["environment"]["temperature_offset_c"] = float(rng.uniform(-15, 15))
        cfg["aircraft"]["initial"]["altitude_m"] = float(rng.uniform(1000, 4000))
        m = GenericAircraftModel(cfg, int(seed * 1000 + k))
        plan = []
        if rng.random() < 0.75:
            kind = str(rng.choice(HEALTH_CONDITIONS))
            plan.append({"kind": kind, "at": float(rng.uniform(30, episode_s * 0.6)), "intensity": float(rng.uniform(0.3, 1.0)),
                         "dur": float(rng.uniform(60, 160))})
        dt, steps = 0.1, int(episode_s / 0.1)
        for i in range(steps):
            for pl in list(plan):
                if pl["at"] <= m.t:
                    m.conditions.append(Condition(id=f"G{k}", kind=pl["kind"], intensity=pl["intensity"], start_s=m.t,
                                                  duration_s=pl["dur"], initiated_by="generator"))
                    plan.remove(pl)
            m.step(dt)
            if i % 10 == 0 and m.t > 5:
                act = [c for c in m.conditions if c.active(m.t)]
                if act and act[0].progress(m.t) < LABEL_ONSET_S:
                    continue
                f = np.array(_feature_truth(m)) + rng.normal(0, 1, len(sig)) * sig
                X.append(f)
                y.append(1 if act else 0)
                kinds.append(act[0].kind if act else "NONE")
                ep.append(k)
    return {"X": np.array(X), "y": np.array(y, dtype=np.int64), "kinds": kinds, "episodes": ep, "feature_names": HEALTH_FEATURES,
            "generator_version": GENERATOR_VERSION, "seed": seed, "label_policy": f"positive if relevant condition active >= {LABEL_ONSET_S} s"}


class BaseModel:
    architecture = ""
    model_id = "HEALTH-ANOMALY"
    version = "0"
    metrics: dict[str, Any] = {}

    def predict_proba(self, X) -> np.ndarray:
        raise NotImplementedError

    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError

    @property
    def parameter_count(self) -> int:
        return 0


class ThresholdRuleModel(BaseModel):
    architecture = "threshold-rule (laboratory reference ranges)"

    def __init__(self):
        self.ranges = []
        for sid in HEALTH_FEATURES:
            nk = SOURCE_INDEX[sid].nominal_key
            self.ranges.append(NOMINAL_RANGES[nk][:2] if nk else (-math.inf, math.inf))

    def predict_proba(self, X) -> np.ndarray:
        X = np.asarray(X, dtype=float)
        lo = np.array([r[0] for r in self.ranges])
        hi = np.array([r[1] for r in self.ranges])
        return ((X < lo) | (X > hi)).any(axis=1).astype(float)

    def to_dict(self):
        return {"type": "threshold-rule", "ranges": self.ranges, "features": HEALTH_FEATURES}

    @property
    def parameter_count(self):
        return 2 * len(self.ranges)


class LogisticRegressionModel(BaseModel):
    architecture = "logistic-regression (L2, full-batch gradient descent, standardised inputs)"

    def __init__(self, w=None, b=0.0, mu=None, sd=None, cfg=None):
        self.w = None if w is None else np.asarray(w, dtype=float)
        self.b = float(b)
        self.mu = None if mu is None else np.asarray(mu, dtype=float)
        self.sd = None if sd is None else np.asarray(sd, dtype=float)
        self.cfg = cfg or {"l2": 1e-3, "lr": 0.5, "epochs": 1500}

    def fit(self, X, y, seed: int = 0):
        X = np.asarray(X, float)
        y = np.asarray(y, float)
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.mu) / self.sd
        rng = np.random.default_rng(seed)
        self.w = rng.normal(0, 0.01, Z.shape[1])
        self.b = 0.0
        pos = max(y.mean(), 1e-6)
        sw = np.where(y == 1, 0.5 / pos, 0.5 / max(1 - pos, 1e-6))  # class-balanced weights
        losses = []
        for ep in range(self.cfg["epochs"]):
            p = 1 / (1 + np.exp(-(Z @ self.w + self.b)))
            g = sw * (p - y)
            self.w -= self.cfg["lr"] * ((Z.T @ g) / len(y) + self.cfg["l2"] * self.w)
            self.b -= self.cfg["lr"] * g.mean()
            if ep % 100 == 0:
                losses.append(float(np.mean(sw * -(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12)))))
        self.cfg["loss_curve"] = losses
        return self

    def predict_proba(self, X):
        Z = (np.asarray(X, float) - self.mu) / self.sd
        return 1 / (1 + np.exp(-(Z @ self.w + self.b)))

    def to_dict(self):
        return {"type": "logistic-regression", "w": self.w.tolist(), "b": self.b, "mu": self.mu.tolist(), "sd": self.sd.tolist(),
                "cfg": {k: v for k, v in self.cfg.items()}, "features": HEALTH_FEATURES}

    @property
    def parameter_count(self):
        return len(self.w) + 1


class GaussianNBModel(BaseModel):
    architecture = "gaussian-naive-bayes"

    def __init__(self, params=None):
        self.params = params

    def fit(self, X, y, seed: int = 0):
        X = np.asarray(X, float)
        y = np.asarray(y)
        self.params = {}
        for c in (0, 1):
            Xc = X[y == c]
            self.params[str(c)] = {"prior": float(len(Xc) / len(X)), "mu": Xc.mean(0).tolist(), "var": (Xc.var(0) + 1e-6).tolist()}
        return self

    def predict_proba(self, X):
        X = np.asarray(X, float)
        ll = []
        for c in ("0", "1"):
            p = self.params[c]
            mu, var = np.array(p["mu"]), np.array(p["var"])
            ll.append(np.log(max(p["prior"], 1e-12)) - 0.5 * np.sum(np.log(2 * np.pi * var) + (X - mu) ** 2 / var, axis=1))
        a = np.vstack(ll)
        a -= a.max(0)
        e = np.exp(a)
        return e[1] / e.sum(0)

    def to_dict(self):
        return {"type": "gaussian-nb", "params": self.params, "features": HEALTH_FEATURES}

    @property
    def parameter_count(self):
        return 2 * 2 * len(HEALTH_FEATURES) + 2


def from_dict(d: dict[str, Any]) -> BaseModel:
    t = d["type"]
    if t == "threshold-rule":
        return ThresholdRuleModel()
    if t == "logistic-regression":
        return LogisticRegressionModel(d["w"], d["b"], d["mu"], d["sd"], d.get("cfg"))
    if t == "gaussian-nb":
        return GaussianNBModel(d["params"])
    raise ValueError(f"unknown model type {t}")


def _safe_div(a: float, b: float) -> float | None:
    return None if b == 0 else a / b


def evaluate(model: BaseModel, X, y, kinds: list[str]) -> dict[str, Any]:
    X = np.asarray(X, float)
    y = np.asarray(y)
    tracemalloc.start()
    t0 = time.perf_counter()
    p = model.predict_proba(X)
    batch_s = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    singles = []
    for i in range(min(200, len(X))):
        s0 = time.perf_counter()
        model.predict_proba(X[i:i + 1])
        singles.append((time.perf_counter() - s0) * 1e3)
    pred = (p >= 0.5).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    tn = int(((pred == 0) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = None if precision is None or recall is None or (precision + recall) == 0 else 2 * precision * recall / (precision + recall)
    fpr = _safe_div(fp, fp + tn)
    fnr = _safe_div(fn, fn + tp)
    bins = np.linspace(0, 1, 11)
    ece = 0.0
    rel = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (p >= lo) & ((p < hi) if hi < 1 else (p <= hi))
        if m.sum():
            conf, acc = float(p[m].mean()), float(y[m].mean())
            ece += m.sum() / len(p) * abs(conf - acc)
            rel.append({"bin": [round(lo, 1), round(hi, 1)], "count": int(m.sum()), "mean_confidence": conf, "observed_rate": acc})
    undefined = [k for k, v in {"precision": precision, "recall": recall, "f1": f1, "false_positive_rate": fpr,
                                "false_negative_rate": fnr}.items() if v is None]
    coverage = {}
    for k in sorted(set(kinds)):
        idx = [i for i, kk in enumerate(kinds) if kk == k]
        if k == "NONE":
            coverage[k] = {"samples": len(idx), "specificity": float((pred[idx] == 0).mean()) if idx else None}
        else:
            coverage[k] = {"samples": len(idx), "recall": float((pred[idx] == 1).mean()) if idx else None}
    return {"metrics": {"precision": precision, "recall": recall, "f1": f1, "false_positive_rate": fpr, "false_negative_rate": fnr,
                        "accuracy": float((pred == y).mean()), "calibration_error": round(float(ece), 4),
                        "inference_latency_ms_single_p50": float(np.median(singles)) if singles else None,
                        "inference_latency_ms_single_p95": float(np.percentile(singles, 95)) if singles else None,
                        "inference_batch_ms": batch_s * 1e3, "inference_peak_memory_kb": peak / 1024,
                        "model_parameter_bytes": model.parameter_count * 8, "samples": int(len(y)), "positives": int(y.sum())},
            "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn}, "undefined_metrics": undefined, "reliability": rel,
            "coverage": coverage}
