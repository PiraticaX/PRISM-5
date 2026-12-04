"""Civilian navigation research on fictional road graphs (non-operational).

Graph: jittered grid town 'Fictional Town' with road segments (length m, speed limit km/h,
congestion factor, open/closed). Cost = travel time (s). Classical: Dijkstra, A*, Bellman-Ford.
Quantum-inspired: edge-selection QUBO with flow-conservation penalties solved by SA and SQA;
decoded solutions are checked for feasibility (a connected simple s->t path).
"""
from __future__ import annotations

import hashlib
import heapq
import json
import math
import time
from typing import Any

import numpy as np

from . import qio


def generate(rows: int, cols: int, seed: int) -> dict[str, Any]:
    r = np.random.default_rng(seed)
    nodes = []
    for i in range(rows):
        for j in range(cols):
            nodes.append({"id": f"N{i:02d}{j:02d}", "x": float(j * 500 + r.uniform(-120, 120)), "y": float(i * 500 + r.uniform(-120, 120))})
    idx = {n["id"]: n for n in nodes}
    edges = []
    for i in range(rows):
        for j in range(cols):
            for di, dj in ((0, 1), (1, 0)):
                if i + di < rows and j + dj < cols:
                    a, b = f"N{i:02d}{j:02d}", f"N{i + di:02d}{j + dj:02d}"
                    if r.random() < 0.08:
                        continue  # some blocks have no through road
                    L = math.dist((idx[a]["x"], idx[a]["y"]), (idx[b]["x"], idx[b]["y"]))
                    edges.append({"id": f"E-{a}-{b}", "a": a, "b": b, "length_m": round(L, 1),
                                  "speed_kmh": float(r.choice([30, 40, 50, 60])), "congestion": 1.0, "closed": False})
    return {"name": f"Fictional Town {rows}x{cols}", "nodes": nodes, "edges": edges, "classification": "FICTIONAL"}


def graph_hash(g: dict[str, Any]) -> str:
    return hashlib.sha384(json.dumps(g, sort_keys=True).encode()).hexdigest()


def cost(e: dict[str, Any]) -> float:
    return e["length_m"] / (e["speed_kmh"] / 3.6) * e.get("congestion", 1.0) * e.get("weather", 1.0)


def adjacency(g):
    adj: dict[str, list] = {n["id"]: [] for n in g["nodes"]}
    for e in g["edges"]:
        if e["closed"]:
            continue
        c = cost(e)
        adj[e["a"]].append((e["b"], c, e["id"]))
        adj[e["b"]].append((e["a"], c, e["id"]))
    return adj


def _path(prev, s, t):
    if t not in prev and s != t:
        return None
    p, cur = [t], t
    while cur != s:
        cur = prev[cur][0]
        p.append(cur)
    return p[::-1]


def dijkstra(g, s, t):
    adj = adjacency(g)
    dist, prev, pq, it = {s: 0.0}, {}, [(0.0, s)], 0
    while pq:
        d, u = heapq.heappop(pq)
        it += 1
        if u == t:
            break
        if d > dist.get(u, math.inf):
            continue
        for v, c, eid in adj[u]:
            nd = d + c
            if nd < dist.get(v, math.inf):
                dist[v], prev[v] = nd, (u, eid)
                heapq.heappush(pq, (nd, v))
    return _path(prev, s, t), dist.get(t), it


def astar(g, s, t):
    adj = adjacency(g)
    pos = {n["id"]: (n["x"], n["y"]) for n in g["nodes"]}
    vmax = max([e["speed_kmh"] for e in g["edges"]] + [1]) / 3.6
    h = lambda u: math.dist(pos[u], pos[t]) / vmax
    dist, prev, pq, it = {s: 0.0}, {}, [(h(s), s)], 0
    while pq:
        _, u = heapq.heappop(pq)
        it += 1
        if u == t:
            break
        for v, c, eid in adj[u]:
            nd = dist[u] + c
            if nd < dist.get(v, math.inf):
                dist[v], prev[v] = nd, (u, eid)
                heapq.heappush(pq, (nd + h(v), v))
    return _path(prev, s, t), dist.get(t), it


def bellman_ford(g, s, t):
    dist = {n["id"]: math.inf for n in g["nodes"]}
    dist[s] = 0.0
    prev, it = {}, 0
    E = [(e["a"], e["b"], cost(e), e["id"]) for e in g["edges"] if not e["closed"]]
    E += [(b, a, c, i) for a, b, c, i in E]
    for _ in range(len(dist) - 1):
        changed = False
        for a, b, c, eid in E:
            it += 1
            if dist[a] + c < dist[b]:
                dist[b], prev[b], changed = dist[a] + c, (a, eid), True
        if not changed:
            break
    return _path(prev, s, t), (dist[t] if dist[t] < math.inf else None), it


def path_cost(g, path):
    if not path:
        return None
    em = {}
    for e in g["edges"]:
        if not e["closed"]:
            em[(e["a"], e["b"])] = em[(e["b"], e["a"])] = cost(e)
    try:
        return sum(em[(u, v)] for u, v in zip(path, path[1:]))
    except KeyError:
        return None


def qubo_path(g, s, t, method: str, seed: int, limit_s: float) -> dict[str, Any]:
    """Edge-variable QUBO: minimise sum c_e x_e + A * sum_v (out_v - in_v - b_v)^2 over directed open edges."""
    t0 = time.perf_counter()
    arcs = []
    for e in g["edges"]:
        if not e["closed"]:
            c = cost(e)
            arcs.append((e["a"], e["b"], c))
            arcs.append((e["b"], e["a"], c))
    n = len(arcs)
    if n > 160:
        return {"status": "NOT_RUN", "reason": f"QUBO size {n} exceeds laboratory limit 160 variables for this research demo."}
    A = 2.0 * max(a[2] for a in arcs) + 1.0  # penalty > any single arc cost
    Q = np.zeros((n, n))
    for k, (_, _, c) in enumerate(arcs):
        Q[k, k] += c
    nodes = [nd["id"] for nd in g["nodes"]]
    for v in nodes:
        coef = np.zeros(n)
        for k, (a, b, _) in enumerate(arcs):
            if a == v:
                coef[k] += 1
            if b == v:
                coef[k] -= 1
        bv = 1.0 if v == s else (-1.0 if v == t else 0.0)
        if not coef.any():
            continue
        Q += A * np.outer(coef, coef)
        Q[np.diag_indices(n)] += -2 * A * bv * coef
    pre = (time.perf_counter() - t0) * 1000
    res = qio.run_method(method, {"Q": Q}, seed, limit_s, {})
    x = np.array(res["solution"]["x"])
    chosen = [arcs[k] for k in range(n) if x[k]]
    # decode: follow arcs from s
    nxt = {}
    for a, b, _ in chosen:
        nxt.setdefault(a, []).append(b)
    path, cur, seen, ok = [s], s, {s}, True
    while cur != t:
        if len(nxt.get(cur, [])) != 1:
            ok = False
            break
        cur = nxt[cur][0]
        if cur in seen:
            ok = False
            break
        seen.add(cur)
        path.append(cur)
    ok = ok and len(chosen) == len(path) - 1
    return {"status": "OK", "variables": n, "penalty": A, "preprocessing_ms": pre, "wall_time_ms": res["wall_time_ms"],
            "objective_qubo": res["objective"], "feasible": ok, "path": path if ok else None,
            "travel_time_s": path_cost(g, path) if ok else None, "selected_arcs": len(chosen),
            "explanation": None if ok else "Decoded edge selection is not a single connected s-t path (penalty constraints violated)."}


def run(g, s, t, methods: list[str], seed: int, limit_s: float) -> dict[str, Any]:
    out = {}
    for m in methods:
        t0 = time.perf_counter()
        if m in ("dijkstra", "astar", "bellman-ford"):
            fn = {"dijkstra": dijkstra, "astar": astar, "bellman-ford": bellman_ford}[m]
            p, d, it = fn(g, s, t)
            out[m] = {"family": "classical", "status": "OK", "path": p, "travel_time_s": d, "iterations": it, "feasible": p is not None,
                      "wall_time_ms": (time.perf_counter() - t0) * 1000,
                      "explanation": None if p else "No path exists between origin and destination under current closures."}
        elif m in ("qubo-sa", "qubo-sqa"):
            r = qubo_path(g, s, t, "simulated-annealing" if m == "qubo-sa" else "sqa-pimc", seed, limit_s)
            r["family"] = "classical (QUBO formulation)" if m == "qubo-sa" else "quantum-inspired (QUBO formulation)"
            out[m] = r
        else:
            out[m] = {"status": "NOT_RUN", "reason": "unknown method"}
    opt = min([r["travel_time_s"] for r in out.values() if r.get("travel_time_s") is not None], default=None)
    for r in out.values():
        if r.get("travel_time_s") is not None and opt:
            r["gap_to_best_pct"] = 100.0 * (r["travel_time_s"] - opt) / opt
    return {"methods": out, "best_travel_time_s": opt,
            "note": "Generic fictional-graph benchmark; does not validate any operational aircraft navigation."}
