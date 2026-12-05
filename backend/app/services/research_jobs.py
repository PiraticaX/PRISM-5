"""Background research jobs (QIO benchmarks, navigation comparisons, fusion evaluations).

Jobs run in a single worker thread (tracemalloc measurement is process-global, so runs are serialised
to keep memory measurements meaningful). Results are persisted; failures are recorded, never hidden.
"""
from __future__ import annotations

import os
import platform
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import psutil
from sqlalchemy.orm import Session

from .. import audit
from ..db import session_scope
from ..errors import ApiError
from ..models import BenchmarkDefinition, BenchmarkMetric, BenchmarkRun, Dataset, FusionEvaluation, NavigationGraph, new_id, utcnow
from ..research import fusion, navigation, qio
from .datasets import _dir as dataset_dir

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prism-research")
MAX_N = 200


def environment() -> dict[str, Any]:
    return {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.platform(),
            "cpu": platform.processor() or platform.machine(), "cpu_count": os.cpu_count(),
            "memory_total_mb": psutil.virtual_memory().total / 1e6, "accelerator": "none (CPU only)"}


def create_benchmark(db: Session, p, problem_class: str, size: int, seed: int, name: str | None = None) -> BenchmarkDefinition:
    if problem_class not in qio.GENERATORS:
        raise ApiError(422, "UNKNOWN_PROBLEM_CLASS", f"problem_class must be one of {sorted(qio.GENERATORS)}")
    if not 4 <= size <= MAX_N:
        raise ApiError(422, "INVALID_SIZE", f"size must be within 4..{MAX_N}")
    inst = qio.GENERATORS[problem_class](int(size), int(seed))
    inst = {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in inst.items()}
    Q = np.asarray(inst["Q"])
    ref = None
    if Q.shape[0] <= 20:
        r = qio.run_method("exhaustive", inst, 0, 120.0, {})
        ref = {"objective": r["objective"], "kind": "proven optimum (exhaustive)", "x": r["solution"]["x"], "wall_time_ms": r["wall_time_ms"]}
    b = BenchmarkDefinition(id=new_id("BM"), name=name or f"{problem_class} n={Q.shape[0]} seed={seed}", problem_class=problem_class,
                            domain="qio", size=int(Q.shape[0]), seed=int(seed), instance=inst, instance_sha384=qio.instance_hash(Q),
                            reference_solution=ref, description=inst.get("description", ""), created_by=p.id)
    db.add(b)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="benchmark.created", resource_type="benchmark", resource_id=b.id,
                 correlation_id=p.correlation_id, detail={"class": problem_class, "n": b.size, "seed": seed, "sha384": b.instance_sha384}, commit=False)
    db.commit()
    return b


def submit_qio(db: Session, p, benchmark_id: str, methods: list[str], repetitions: int, base_seed: int, limit_s: float,
               params: dict[str, Any] | None = None) -> BenchmarkRun:
    b = db.get(BenchmarkDefinition, benchmark_id)
    if b is None:
        raise ApiError(404, "NOT_FOUND", "Benchmark not found")
    bad = [m for m in methods if m not in qio.METHODS]
    if bad or not methods:
        raise ApiError(422, "UNKNOWN_METHOD", f"Unknown methods {bad}", {"allowed": sorted(qio.METHODS)})
    if "exhaustive" in methods and b.size > 22:
        raise ApiError(422, "EXHAUSTIVE_TOO_LARGE", "Exhaustive search is limited to n <= 22.")
    if not 1 <= repetitions <= 50 or not 0.05 <= limit_s <= 60:
        raise ApiError(422, "INVALID_PARAMETERS", "repetitions 1..50 and runtime limit 0.05..60 s")
    r = BenchmarkRun(benchmark_id=b.id, domain="qio", methods=methods, parameters=params or {}, repetitions=repetitions,
                     base_seed=base_seed, runtime_limit_s=limit_s, created_by=p.id, environment=environment())
    db.add(r)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="benchmark.run.submitted", resource_type="benchmark_run", resource_id=r.id,
                 correlation_id=p.correlation_id, detail={"methods": methods, "reps": repetitions}, commit=False)
    db.commit()
    _pool.submit(_run_qio, r.id)
    return r


def _run_qio(run_id: str) -> None:
    with session_scope() as db:
        r = db.get(BenchmarkRun, run_id)
        b = db.get(BenchmarkDefinition, r.benchmark_id)
        r.status, r.started_at = "running", utcnow()
        db.commit()
        try:
            rows = []
            for m in r.methods:
                for rep in range(r.repetitions):
                    seed = int(r.base_seed) + rep
                    res = qio.run_method(m, b.instance, seed, r.runtime_limit_s, r.parameters)
                    ref = (b.reference_solution or {}).get("objective")
                    db.add(BenchmarkMetric(run_id=r.id, method=m, method_version=res["method_version"], repetition=rep, seed=seed,
                                           objective=res["objective"], feasible=res["feasible"], wall_time_ms=res["wall_time_ms"],
                                           cpu_time_ms=res["cpu_time_ms"], preprocessing_ms=res["preprocessing_ms"],
                                           peak_memory_kb=res["peak_memory_kb"], iterations=res["iterations"],
                                           gap_to_reference=None if ref is None else res["objective"] - ref,
                                           solution=res["solution"], extra=res["extra"]))
                    rows.append(res)
            ref = b.reference_solution
            if ref is None:
                best = min(x["objective"] for x in rows)
                r.summary = qio.summarise(rows, best, "best observed across methods (no proven optimum: n > 20)")
            else:
                r.summary = qio.summarise(rows, ref["objective"], ref["kind"])
            r.status = "completed"
        except Exception as exc:
            r.status, r.error = "failed", f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1500:]}"
        r.finished_at = utcnow()
        audit.record(db, actor_id="system", actor_role="system", action=f"benchmark.run.{r.status}", resource_type="benchmark_run",
                     resource_id=r.id, outcome="success" if r.status == "completed" else "failure", commit=False)
        db.commit()


def create_graph(db: Session, p, rows: int, cols: int, seed: int, name: str | None = None) -> NavigationGraph:
    if not (2 <= rows <= 20 and 2 <= cols <= 20):
        raise ApiError(422, "INVALID_SIZE", "rows and cols must be within 2..20")
    g = navigation.generate(rows, cols, seed)
    ng = NavigationGraph(name=name or f"Fictional town {rows}x{cols} seed {seed}", seed=seed, graph=g, graph_sha384=navigation.graph_hash(g),
                         created_by=p.id, change_log=[{"rev": 1, "change": "generated", "by": p.id, "at": utcnow().isoformat()}])
    db.add(ng)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="navigation.graph.created", resource_type="navigation_graph",
                 resource_id=ng.id, correlation_id=p.correlation_id, detail={"rows": rows, "cols": cols, "seed": seed}, commit=False)
    db.commit()
    return ng


def edit_graph(db: Session, p, graph_id: str, edits: list[dict[str, Any]]) -> NavigationGraph:
    """Edits create a new revision (closures, weather/congestion multipliers). Original stays immutable."""
    base = db.get(NavigationGraph, graph_id)
    if base is None:
        raise ApiError(404, "NOT_FOUND", "Graph not found")
    import copy
    g = copy.deepcopy(base.graph)
    index = {e["id"]: e for e in g["edges"]}
    applied = []
    for ed in edits:
        e = index.get(ed.get("edge_id"))
        if e is None:
            raise ApiError(422, "UNKNOWN_EDGE", f"Unknown edge {ed.get('edge_id')}")
        for k in ("closed", "congestion", "weather"):
            if k in ed:
                v = ed[k]
                if k != "closed" and not (1.0 <= float(v) <= 10.0):
                    raise ApiError(422, "INVALID_MULTIPLIER", f"{k} multiplier must be within 1..10")
                e[k] = bool(v) if k == "closed" else float(v)
        applied.append(ed)
    ng = NavigationGraph(name=base.name, seed=base.seed, revision=base.revision + 1, parent_id=base.id, graph=g,
                         graph_sha384=navigation.graph_hash(g), created_by=p.id,
                         change_log=list(base.change_log) + [{"rev": base.revision + 1, "change": applied, "by": p.id, "at": utcnow().isoformat()}])
    db.add(ng)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="navigation.graph.revised", resource_type="navigation_graph",
                 resource_id=ng.id, correlation_id=p.correlation_id, detail={"parent": base.id, "edits": len(applied)}, commit=False)
    db.commit()
    return ng


def submit_navigation(db: Session, p, graph_id: str, origin: str, destination: str, methods: list[str], seed: int, limit_s: float) -> BenchmarkRun:
    ng = db.get(NavigationGraph, graph_id)
    if ng is None:
        raise ApiError(404, "NOT_FOUND", "Graph not found")
    nodes = {n["id"] for n in ng.graph["nodes"]}
    if origin not in nodes or destination not in nodes or origin == destination:
        raise ApiError(422, "INVALID_ENDPOINTS", "Origin and destination must be distinct nodes of the graph.")
    allowed = {"dijkstra", "astar", "bellman-ford", "qubo-sa", "qubo-sqa"}
    if not methods or set(methods) - allowed:
        raise ApiError(422, "UNKNOWN_METHOD", "Unknown navigation method", {"allowed": sorted(allowed)})
    bm_id = f"NAVBM-{ng.id}"
    if db.get(BenchmarkDefinition, bm_id) is None:
        db.add(BenchmarkDefinition(id=bm_id, name=f"Navigation on {ng.name} r{ng.revision}", problem_class="navigation", domain="navigation",
                                   size=len(ng.graph["edges"]), seed=ng.seed, instance={"graph_id": ng.id}, instance_sha384=ng.graph_sha384,
                                   created_by=p.id))
        db.flush()
    r = BenchmarkRun(benchmark_id=bm_id, domain="navigation", methods=methods, repetitions=1, base_seed=seed, runtime_limit_s=limit_s,
                     parameters={"graph_id": ng.id, "origin": origin, "destination": destination}, created_by=p.id, environment=environment())
    db.add(r)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="navigation.run.submitted", resource_type="benchmark_run", resource_id=r.id,
                 correlation_id=p.correlation_id, detail={"graph": ng.id, "methods": methods}, commit=False)
    db.commit()
    _pool.submit(_run_nav, r.id)
    return r


def _run_nav(run_id: str) -> None:
    with session_scope() as db:
        r = db.get(BenchmarkRun, run_id)
        ng = db.get(NavigationGraph, r.parameters["graph_id"])
        r.status, r.started_at = "running", utcnow()
        db.commit()
        try:
            res = navigation.run(ng.graph, r.parameters["origin"], r.parameters["destination"], r.methods, int(r.base_seed), r.runtime_limit_s)
            for m, v in res["methods"].items():
                db.add(BenchmarkMetric(run_id=r.id, method=m, method_version="1.0.0", repetition=0, seed=int(r.base_seed),
                                       objective=v.get("travel_time_s"), feasible=v.get("feasible"), wall_time_ms=v.get("wall_time_ms", 0.0),
                                       cpu_time_ms=v.get("wall_time_ms", 0.0), preprocessing_ms=v.get("preprocessing_ms", 0.0), peak_memory_kb=0.0,
                                       iterations=v.get("iterations"), gap_to_reference=v.get("gap_to_best_pct"),
                                       solution={"path": v.get("path")}, extra={k: v[k] for k in v if k not in ("path",)}))
            r.summary = res
            r.status = "completed"
        except Exception as exc:
            r.status, r.error = "failed", f"{type(exc).__name__}: {exc}"
        r.finished_at = utcnow()
        audit.record(db, actor_id="system", actor_role="system", action=f"navigation.run.{r.status}", resource_type="benchmark_run",
                     resource_id=r.id, outcome="success" if r.status == "completed" else "failure", commit=False)
        db.commit()


def run_fusion(db: Session, p, dataset_id: str, methods: list[str], q: float = 1e-4, clock_skew_samples: int = 0) -> FusionEvaluation:
    d = db.get(Dataset, dataset_id)
    if d is None:
        raise ApiError(404, "NOT_FOUND", "Dataset not found")
    if d.fixture_family != "LAB-TEMP-PAIR":
        raise ApiError(422, "WRONG_DATASET_FAMILY", "Fusion workbench requires a LAB-TEMP-PAIR dataset.")
    bad = set(methods) - set(fusion.VERSIONS)
    if bad or not methods:
        raise ApiError(422, "UNKNOWN_METHOD", f"Unknown fusion methods {sorted(bad)}", {"allowed": sorted(fusion.VERSIONS)})
    root = dataset_dir(dataset_id)
    t = pq.read_table(root / "lab-temp-pair.parquet")
    meta = {k.decode(): v.decode() for k, v in (t.schema.metadata or {}).items()}
    a = np.array([np.nan if v is None else v for v in t.column("sensor_a").to_pylist()], dtype=float)
    b = np.array([np.nan if v is None else v for v in t.column("sensor_b").to_pylist()], dtype=float)
    refp = root / "reference" / "reference.parquet"
    ref = np.asarray(pq.read_table(refp).column("reference_degC").to_pylist(), dtype=float) if refp.exists() else None
    t0 = time.perf_counter()
    res = fusion.run(a, b, ref, meta, methods, q, clock_skew_samples)
    ms = (time.perf_counter() - t0) * 1000
    fe = FusionEvaluation(dataset_id=d.id, dataset_sha384=d.integrity_sha384, methods=methods, parameters={"q": q, "clock_skew_samples": clock_skew_samples, "meta": meta},
                          algorithm_versions={m: fusion.VERSIONS[m] for m in methods}, seed=d.seed,
                          status="completed", results=res, assumption_checks=res.get("assumption_checks", []), runtime_ms=ms, created_by=p.id)
    db.add(fe)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="fusion.evaluated", resource_type="fusion_evaluation", resource_id=fe.id,
                 correlation_id=p.correlation_id, detail={"dataset": d.id, "methods": methods}, commit=False)
    db.commit()
    return fe


def wait_idle(timeout: float = 60.0) -> None:
    f = _pool.submit(lambda: None)
    f.result(timeout=timeout)
