"""Quantum-inspired optimisation (QIO) benchmarking on abstract QUBO problems.

Objective: minimise E(x) = x^T Q x, x in {0,1}^n (Q symmetric; diagonal holds linear terms).

Classical methods: exhaustive (n <= 22, proves optimum), greedy 1-flip local search with restarts,
simulated annealing (Metropolis single-flip), tabu search.
Quantum-inspired methods (run on classical hardware): simulated quantum annealing via path-integral
Monte Carlo (SQA-PIMC) and ballistic simulated bifurcation (bSB, Goto et al. 2021).

No method is assumed superior. Reported quantities are measured: wall time, thread CPU time,
preprocessing time, peak Python memory (tracemalloc), iterations, objective, feasibility.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import tracemalloc
from typing import Any, Callable

import numpy as np

METHODS: dict[str, dict[str, str]] = {
    "exhaustive": {"family": "classical", "version": "1.0.0", "description": "Gray-code enumeration of all 2^n states (n <= 22)."},
    "greedy-1flip": {"family": "classical", "version": "1.0.0", "description": "Steepest-descent single-bit flips from random starts."},
    "simulated-annealing": {"family": "classical", "version": "1.0.0", "description": "Metropolis single-flip annealing, geometric schedule."},
    "tabu-search": {"family": "classical", "version": "1.0.0", "description": "Best non-tabu single flip, tenure ~ n/4, aspiration."},
    "sqa-pimc": {"family": "quantum-inspired", "version": "1.0.0",
                 "description": "Simulated quantum annealing: path-integral Monte Carlo with P Trotter replicas, decreasing transverse field."},
    "simulated-bifurcation": {"family": "quantum-inspired", "version": "1.0.0",
                              "description": "Ballistic simulated bifurcation (Kerr-parametric-oscillator inspired dynamics)."},
}


# ------------------------------------------------------------------ problem generators
def _sym(Q: np.ndarray) -> np.ndarray:
    return (Q + Q.T) / 2.0


def gen_random(n: int, seed: int, density: float = 1.0) -> dict[str, Any]:
    r = np.random.default_rng(seed)
    Q = r.integers(-10, 11, (n, n)).astype(float)
    Q *= r.random((n, n)) < density
    return {"Q": _sym(Q), "constraints": None, "meta": {"density": density}}


def gen_maxcut(n: int, seed: int, p: float = 0.3) -> dict[str, Any]:
    r = np.random.default_rng(seed)
    A = np.triu((r.random((n, n)) < p).astype(float), 1)
    A = A + A.T
    # maximise cut = sum_{ij in E} x_i + x_j - 2 x_i x_j  -> minimise negative
    Q = -np.diag(A.sum(1)) + A
    return {"Q": Q, "constraints": None, "meta": {"edges": int(A.sum() / 2), "p": p, "note": "objective = -cut size"}}


def gen_partition(n: int, seed: int) -> dict[str, Any]:
    r = np.random.default_rng(seed)
    a = r.integers(1, 50, n).astype(float)
    S = a.sum()
    # (S - 2 a.x)^2 = S^2 - 4 S a.x + 4 (a.x)^2 ; drop constant
    Q = 4 * np.outer(a, a)
    Q[np.diag_indices(n)] += -4 * S * a
    return {"Q": Q, "constraints": None, "meta": {"numbers": a.tolist(), "offset": S * S,
                                                    "note": "objective + offset = (sum difference)^2"}}


def gen_knapsack(n: int, seed: int) -> dict[str, Any]:
    r = np.random.default_rng(seed)
    items = max(2, n - int(math.ceil(math.log2(n + 1))) - 1)
    w = r.integers(1, 20, items).astype(float)
    v = r.integers(1, 30, items).astype(float)
    cap = float(np.floor(w.sum() * 0.4))
    nslack = int(math.ceil(math.log2(cap + 1)))
    coef = np.concatenate([w, 2.0 ** np.arange(nslack)])
    N = items + nslack
    A = float(v.max() * 2 + 1)
    # minimise -v.x + A (w.x + s - cap)^2
    Q = A * np.outer(coef, coef)
    Q[np.diag_indices(N)] += -2 * A * cap * coef
    Q[np.arange(items), np.arange(items)] -= v
    return {"Q": Q, "constraints": {"type": "knapsack", "weights": w.tolist(), "values": v.tolist(), "capacity": cap, "items": items},
            "meta": {"penalty": A, "slack_bits": nslack, "offset": A * cap * cap}}


def gen_assignment(n: int, seed: int) -> dict[str, Any]:
    """Synthetic scheduling: J jobs x M machines one-hot assignment minimising cost; n ~= J*M."""
    r = np.random.default_rng(seed)
    M = 3
    J = max(2, n // M)
    cost = r.integers(1, 20, (J, M)).astype(float)
    N = J * M
    A = float(cost.max() * 2 + 1)
    Q = np.zeros((N, N))
    for j in range(J):
        idx = [j * M + m for m in range(M)]
        for a in idx:
            Q[a, a] += cost[j, a - j * M] - A  # A(sum x - 1)^2 = A(sum x^2 + 2 sum_{a<b} x_a x_b - 2 sum x + 1)
            for b in idx:
                if a != b:
                    Q[a, b] += A
    return {"Q": Q, "constraints": {"type": "assignment", "jobs": J, "machines": M, "cost": cost.tolist()},
            "meta": {"penalty": A, "offset": A * J}}


GENERATORS: dict[str, Callable[[int, int], dict[str, Any]]] = {
    "qubo-random": gen_random, "maxcut": gen_maxcut, "partition": gen_partition, "knapsack": gen_knapsack, "assignment": gen_assignment}


def instance_hash(Q: np.ndarray) -> str:
    return hashlib.sha384(np.ascontiguousarray(Q, dtype=np.float64).tobytes()).hexdigest()


def energy(Q: np.ndarray, x: np.ndarray) -> float:
    return float(x @ Q @ x)


def feasible(inst: dict[str, Any], x: np.ndarray) -> bool | None:
    c = inst.get("constraints")
    if not c:
        return None
    if c["type"] == "knapsack":
        it = c["items"]
        return bool(np.dot(np.array(c["weights"]), x[:it]) <= c["capacity"] + 1e-9)
    if c["type"] == "assignment":
        J, M = c["jobs"], c["machines"]
        return bool(all(int(x[j * M:(j + 1) * M].sum()) == 1 for j in range(J)))
    return None


# ------------------------------------------------------------------ solvers
def _deadline(limit_s: float) -> Callable[[], bool]:
    end = time.perf_counter() + limit_s
    return lambda: time.perf_counter() > end


def solve_exhaustive(Q, rng, limit_s, **_):
    n = len(Q)
    if n > 22:
        raise ValueError("exhaustive search limited to n <= 22")
    x = np.zeros(n)
    h = np.zeros(n)  # h = Q x
    E = 0.0
    best, bx = 0.0, x.copy()
    it = 0
    over = _deadline(limit_s)
    for k in range(1, 2 ** n):
        i = (k & -k).bit_length() - 1
        d = 1 - 2 * x[i]
        E += (2 * h[i] + Q[i, i]) if x[i] == 0 else (-2 * h[i] + Q[i, i])
        x[i] += d
        h += d * Q[:, i]
        it += 1
        if E < best:
            best, bx = E, x.copy()
        if (k & 0xFFFF) == 0 and over():
            return bx, it, {"complete": False, "note": "runtime limit reached before enumeration finished"}
    return bx, it, {"complete": True}


def solve_greedy(Q, rng, limit_s, restarts: int = 20, **_):
    n = len(Q)
    over = _deadline(limit_s)
    best, bx, it = math.inf, None, 0
    diag = np.diag(Q)
    for _ in range(restarts):
        x = (rng.random(n) < 0.5).astype(float)
        h = Q @ x
        while True:
            dE = np.where(x == 0, 2 * h + diag, -2 * h + diag)
            i = int(np.argmin(dE))
            it += 1
            if dE[i] >= -1e-12:
                break
            d = 1 - 2 * x[i]
            x[i] += d
            h += d * Q[:, i]
        e = energy(Q, x)
        if e < best:
            best, bx = e, x.copy()
        if over():
            break
    return bx, it, {"restarts": restarts}


def solve_sa(Q, rng, limit_s, sweeps: int = 400, **_):
    n = len(Q)
    over = _deadline(limit_s)
    diag = np.diag(Q)
    x = (rng.random(n) < 0.5).astype(float)
    h = Q @ x
    E = energy(Q, x)
    scale = float(np.abs(Q).sum(1).max()) or 1.0
    T0, T1 = scale, scale * 1e-3
    best, bx, it = E, x.copy(), 0
    for s in range(sweeps):
        T = T0 * (T1 / T0) ** (s / max(1, sweeps - 1))
        u = rng.random(n)
        for i in rng.permutation(n):
            dE = (2 * h[i] + diag[i]) if x[i] == 0 else (-2 * h[i] + diag[i])
            it += 1
            if dE <= 0 or u[i] < math.exp(-dE / T):
                d = 1 - 2 * x[i]
                x[i] += d
                h += d * Q[:, i]
                E += dE
                if E < best:
                    best, bx = E, x.copy()
        if over():
            return bx, it, {"sweeps_completed": s + 1, "note": "runtime limit reached"}
    return bx, it, {"sweeps_completed": sweeps, "T0": T0, "T1": T1}


def solve_tabu(Q, rng, limit_s, iterations: int = 3000, **_):
    n = len(Q)
    over = _deadline(limit_s)
    diag = np.diag(Q)
    x = (rng.random(n) < 0.5).astype(float)
    h = Q @ x
    E = energy(Q, x)
    best, bx = E, x.copy()
    tabu = np.zeros(n, dtype=int)
    tenure = max(2, n // 4)
    for k in range(1, iterations + 1):
        dE = np.where(x == 0, 2 * h + diag, -2 * h + diag)
        allowed = (tabu < k) | (E + dE < best - 1e-12)
        dE_m = np.where(allowed, dE, np.inf)
        i = int(np.argmin(dE_m))
        if not np.isfinite(dE_m[i]):
            break
        d = 1 - 2 * x[i]
        x[i] += d
        h += d * Q[:, i]
        E += dE[i]
        tabu[i] = k + tenure + int(rng.integers(0, 3))
        if E < best - 1e-12:
            best, bx = E, x.copy()
        if (k & 63) == 0 and over():
            return bx, k, {"note": "runtime limit reached", "tenure": tenure}
    return bx, iterations, {"tenure": tenure}


def _to_ising(Q):
    # x = (1+s)/2 ; E = s^T J s + h^T s + c
    J = Q / 4.0
    hvec = Q.sum(1) / 2.0
    Jd = np.diag(J).copy()
    np.fill_diagonal(J, 0.0)
    c = float(Q.sum() / 4.0 + Jd.sum())
    return J, hvec, c


def solve_sqa(Q, rng, limit_s, sweeps: int = 200, trotter: int = 12, beta: float | None = None, **_):
    t0 = time.perf_counter()
    J, hv, _c = _to_ising(Q)
    pre_ms = (time.perf_counter() - t0) * 1000
    n = len(Q)
    over = _deadline(limit_s)
    P = trotter
    scale = float(np.abs(J).sum(1).max() + np.abs(hv).max()) or 1.0
    beta = beta or 10.0 / scale
    S = np.where(rng.random((P, n)) < 0.5, -1.0, 1.0)
    F = S @ J  # local fields per replica (J symmetric, zero diag)
    G0, G1 = 3.0 * scale, 1e-3 * scale
    it = 0
    best, bs = math.inf, None
    for s in range(sweeps):
        G = G0 * (G1 / G0) ** (s / max(1, sweeps - 1))
        Jperp = -0.5 / beta * math.log(math.tanh(beta * G / P))
        for k in range(P):
            up, dn = S[(k + 1) % P], S[(k - 1) % P]
            u = rng.random(n)
            for i in rng.permutation(n):
                si = S[k, i]
                dE = -2 * si * ((2 * F[k, i] + hv[i]) / P + Jperp * (up[i] + dn[i]))
                it += 1
                if dE <= 0 or u[i] < math.exp(-beta * dE):
                    S[k, i] = -si
                    F[k] += -2 * si * J[i]
        if s % 10 == 0 or s == sweeps - 1:
            X = (1 + S) / 2
            es = np.einsum("pi,ij,pj->p", X, Q, X)
            j = int(np.argmin(es))
            if es[j] < best:
                best, bs = float(es[j]), X[j].copy()
        if over():
            return bs, it, {"sweeps_completed": s + 1, "trotter": P, "preprocessing_ms": pre_ms, "note": "runtime limit reached"}
    return bs, it, {"sweeps_completed": sweeps, "trotter": P, "beta": beta, "preprocessing_ms": pre_ms}


def solve_sb(Q, rng, limit_s, steps: int = 2000, dt: float = 0.5, **_):
    t0 = time.perf_counter()
    J, hv, _c = _to_ising(Q)
    n = len(Q)
    # bSB minimises s^T J s + h s : use extended spin for linear terms
    Jx = np.zeros((n + 1, n + 1))
    Jx[:n, :n] = -2 * J
    Jx[:n, n] = -hv
    Jx[n, :n] = -hv
    norm = math.sqrt(((Jx ** 2).sum()) / (n * (n + 1))) or 1.0
    c0 = 0.5 / (norm * math.sqrt(n + 1))
    pre_ms = (time.perf_counter() - t0) * 1000
    over = _deadline(limit_s)
    x = rng.uniform(-0.1, 0.1, n + 1)
    y = rng.uniform(-0.1, 0.1, n + 1)
    best, bs = math.inf, None
    for k in range(steps):
        a = k / steps
        y += (-(1 - a) * x + c0 * (Jx @ x)) * dt
        x += y * dt
        m = np.abs(x) > 1
        x[m] = np.sign(x[m])
        y[m] = 0
        if k % 50 == 0 or k == steps - 1:
            s = np.sign(x)
            s[s == 0] = 1
            s = s[:n] * s[n]
            X = (1 + s) / 2
            e = energy(Q, X)
            if e < best:
                best, bs = e, X
            if over():
                return bs, k + 1, {"steps_completed": k + 1, "preprocessing_ms": pre_ms, "note": "runtime limit reached"}
    return bs, steps, {"steps_completed": steps, "dt": dt, "c0": c0, "preprocessing_ms": pre_ms}


SOLVERS = {"exhaustive": solve_exhaustive, "greedy-1flip": solve_greedy, "simulated-annealing": solve_sa, "tabu-search": solve_tabu,
           "sqa-pimc": solve_sqa, "simulated-bifurcation": solve_sb}


def run_method(method: str, inst: dict[str, Any], seed: int, limit_s: float, params: dict[str, Any]) -> dict[str, Any]:
    Q = np.asarray(inst["Q"], dtype=float)
    rng = np.random.default_rng(seed)
    tracemalloc.start()
    w0, c0 = time.perf_counter(), time.thread_time()
    x, iters, extra = SOLVERS[method](Q, rng, limit_s, **params.get(method, {}))
    wall = (time.perf_counter() - w0) * 1000
    cpu = (time.thread_time() - c0) * 1000
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    x = np.asarray(x, dtype=float)
    return {"method": method, "method_version": METHODS[method]["version"], "seed": seed, "objective": energy(Q, x),
            "feasible": feasible(inst, x), "wall_time_ms": wall, "cpu_time_ms": cpu, "preprocessing_ms": float(extra.pop("preprocessing_ms", 0.0)),
            "peak_memory_kb": peak / 1024, "iterations": int(iters), "solution": {"x": x.astype(int).tolist()}, "extra": extra}


def _ci95(v: np.ndarray) -> list[float] | None:
    """Two-sided 95 % Student-t confidence interval of the mean (None for fewer than 2 runs)."""
    if len(v) < 2:
        return None
    from scipy import stats
    h = float(stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v)))
    return [float(v.mean()) - h, float(v.mean()) + h]


def summarise(rows: list[dict[str, Any]], reference: float | None, reference_kind: str) -> dict[str, Any]:
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["method"], []).append(r)
    out = {}
    for m, rs in by.items():
        obj = np.array([r["objective"] for r in rs])
        wt = np.array([r["wall_time_ms"] for r in rs])
        feas = [r["feasible"] for r in rs]
        f_rate = None if all(f is None for f in feas) else float(np.mean([bool(f) for f in feas]))
        hits = None if reference is None else float(np.mean(np.abs(obj - reference) < 1e-6))
        out[m] = {"family": METHODS[m]["family"], "version": METHODS[m]["version"], "runs": len(rs),
                  "objective_best": float(obj.min()), "objective_mean": float(obj.mean()), "objective_std": float(obj.std(ddof=1)) if len(rs) > 1 else 0.0,
                  "wall_ms_mean": float(wt.mean()), "wall_ms_std": float(wt.std(ddof=1)) if len(rs) > 1 else 0.0,
                  "wall_ms_median": float(np.median(wt)), "wall_ms_ci95": _ci95(wt), "objective_ci95": _ci95(obj), "cpu_ms_mean": float(np.mean([r["cpu_time_ms"] for r in rs])),
                  "preprocessing_ms_mean": float(np.mean([r["preprocessing_ms"] for r in rs])),
                  "peak_memory_kb_max": float(max(r["peak_memory_kb"] for r in rs)), "feasibility_rate": f_rate,
                  "reference_hit_rate": hits,
                  "gap_mean": None if reference is None else float(np.mean(obj - reference))}
    ranking = sorted(out, key=lambda m: (out[m]["objective_mean"], out[m]["wall_ms_mean"]))
    return {"per_method": out, "reference": reference, "reference_kind": reference_kind, "ranking_by_mean_objective": ranking,
            "statement": ("Ranking reflects this instance, these parameters and this hardware only. "
                          "No quantum advantage is claimed; quantum-inspired methods ran on classical CPU.")}
