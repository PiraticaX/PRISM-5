"""Research: QIO benchmarking, civilian navigation research, scalar fusion workbench."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..models import BenchmarkDefinition, BenchmarkMetric, BenchmarkRun, FusionEvaluation, NavigationGraph
from ..research import fusion, navigation, qio
from ..services import experiments as svc
from ..services import research_jobs as rj
from ._common import row

router = APIRouter(prefix="/api/research", tags=["research"])


def _service_guard() -> None:
    for rt in list(svc.RUNTIMES.values()):
        if rt.service_interrupted("research"):
            raise ApiError(503, "SERVICE_UNAVAILABLE", "Research service unavailable (laboratory service-interruption test active).")


@router.get("/methods")
def methods(p: Principal = Depends(require("data.view", "research.run", any_of=True))):
    return {"qio": qio.METHODS, "qio_problem_classes": sorted(qio.GENERATORS),
            "navigation": {"dijkstra": "classical", "astar": "classical", "bellman-ford": "classical",
                           "qubo-sa": "classical (QUBO formulation)", "qubo-sqa": "quantum-inspired (QUBO formulation)"},
            "fusion": {m: {"version": fusion.VERSIONS[m], "description": fusion.METHOD_DOC[m]} for m in fusion.VERSIONS},
            "statement": "Quantum-inspired methods run on classical CPU. No quantum hardware is used and no quantum advantage is claimed."}


class BenchIn(BaseModel):
    problem_class: str
    size: int = Field(ge=4, le=200)
    seed: int = Field(ge=0, le=2**31 - 1)
    name: str | None = Field(default=None, max_length=160)


@router.get("/benchmarks")
def benchmarks(domain: str | None = None, p: Principal = Depends(require("data.view", "research.run", any_of=True)),
               db: Session = Depends(get_db)):
    q = select(BenchmarkDefinition).order_by(BenchmarkDefinition.created_at.desc()).limit(200)
    if domain:
        q = q.where(BenchmarkDefinition.domain == domain)
    return [row(b, skip=("instance",)) for b in db.execute(q).scalars()]


@router.post("/benchmarks")
def create_benchmark(body: BenchIn, p: Principal = Depends(require("research.run")), db: Session = Depends(get_db)):
    _service_guard()
    return row(rj.create_benchmark(db, p, body.problem_class, body.size, body.seed, body.name), skip=("instance",))


@router.get("/benchmarks/{bid}")
def get_benchmark(bid: str, p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    b = db.get(BenchmarkDefinition, bid)
    if b is None:
        raise ApiError(404, "NOT_FOUND", "Benchmark not found")
    d = row(b)
    inst = dict(b.instance)
    if "Q" in inst:
        inst["Q_shape"] = [len(inst["Q"]), len(inst["Q"])]
        if len(inst["Q"]) > 40:
            inst["Q"] = "omitted (n > 40); see instance_sha384"
    d["instance"] = inst
    return d


class QioRunIn(BaseModel):
    benchmark_id: str
    methods: list[str] = Field(min_length=1, max_length=8)
    repetitions: int = Field(default=5, ge=1, le=50)
    base_seed: int = Field(default=1, ge=0, le=2**31 - 1)
    runtime_limit_s: float = Field(default=2.0, ge=0.05, le=60)
    params: dict[str, Any] = {}


@router.post("/qio/runs")
def qio_run(body: QioRunIn, p: Principal = Depends(require("research.run")), db: Session = Depends(get_db)):
    _service_guard()
    return row(rj.submit_qio(db, p, body.benchmark_id, body.methods, body.repetitions, body.base_seed, body.runtime_limit_s, body.params))


@router.get("/runs")
def runs(domain: str | None = None, p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    q = select(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()).limit(200)
    if domain:
        q = q.where(BenchmarkRun.domain == domain)
    return [row(r) for r in db.execute(q).scalars()]


@router.get("/runs/{rid}")
def get_run(rid: str, p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    r = db.get(BenchmarkRun, rid)
    if r is None:
        raise ApiError(404, "NOT_FOUND", "Run not found")
    d = row(r)
    d["metrics"] = [row(m, skip=("solution",)) for m in db.execute(select(BenchmarkMetric).where(BenchmarkMetric.run_id == rid)
                                                                  .order_by(BenchmarkMetric.method, BenchmarkMetric.repetition)).scalars()]
    if r.domain == "navigation":
        d["paths"] = {m.method: (m.solution or {}).get("path") for m in db.execute(select(BenchmarkMetric).where(BenchmarkMetric.run_id == rid)).scalars()}
    return d


class GraphIn(BaseModel):
    rows: int = Field(ge=2, le=20)
    cols: int = Field(ge=2, le=20)
    seed: int = Field(ge=0, le=2**31 - 1)
    name: str | None = Field(default=None, max_length=128)


@router.get("/navigation/graphs")
def graphs(p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    return [row(g, skip=("graph",)) | {"nodes": len(g.graph["nodes"]), "edges": len(g.graph["edges"])}
            for g in db.execute(select(NavigationGraph).order_by(NavigationGraph.created_at.desc()).limit(100)).scalars()]


@router.post("/navigation/graphs")
def create_graph(body: GraphIn, p: Principal = Depends(require("navigation.edit", "research.run"))):
    from ..db import session_scope
    with session_scope() as db:
        return row(rj.create_graph(db, p, body.rows, body.cols, body.seed, body.name))


@router.get("/navigation/graphs/{gid}")
def get_graph(gid: str, p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    g = db.get(NavigationGraph, gid)
    if g is None:
        raise ApiError(404, "NOT_FOUND", "Graph not found")
    return row(g)


class EditIn(BaseModel):
    edits: list[dict[str, Any]] = Field(min_length=1, max_length=200)


@router.post("/navigation/graphs/{gid}/revisions")
def edit_graph(gid: str, body: EditIn, p: Principal = Depends(require("navigation.edit")), db: Session = Depends(get_db)):
    return row(rj.edit_graph(db, p, gid, body.edits))


class NavRunIn(BaseModel):
    graph_id: str
    origin: str
    destination: str
    methods: list[str] = Field(min_length=1, max_length=5)
    seed: int = Field(default=1, ge=0, le=2**31 - 1)
    runtime_limit_s: float = Field(default=3.0, ge=0.05, le=60)


@router.post("/navigation/runs")
def nav_run(body: NavRunIn, p: Principal = Depends(require("research.run")), db: Session = Depends(get_db)):
    _service_guard()
    return row(rj.submit_navigation(db, p, body.graph_id, body.origin, body.destination, body.methods, body.seed, body.runtime_limit_s))


class FusionIn(BaseModel):
    dataset_id: str
    methods: list[str] = Field(min_length=1, max_length=8)
    q: float = Field(default=1e-4, gt=0, le=10)
    clock_skew_samples: int = Field(default=0, ge=-50, le=50)


@router.post("/fusion/evaluations")
def fusion_eval(body: FusionIn, p: Principal = Depends(require("research.run")), db: Session = Depends(get_db)):
    _service_guard()
    fe = rj.run_fusion(db, p, body.dataset_id, body.methods, body.q, body.clock_skew_samples)
    d = row(fe)
    if not p.can("truth.view"):
        d["note"] = "Error metrics are computed against restricted reference values (reference values themselves are not shown)."
    return d


@router.get("/fusion/evaluations")
def fusion_list(p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    return [row(f, skip=("results",)) for f in db.execute(select(FusionEvaluation).order_by(FusionEvaluation.created_at.desc()).limit(100)).scalars()]


@router.get("/fusion/evaluations/{fid}")
def fusion_get(fid: str, p: Principal = Depends(require("data.view", "research.run", any_of=True)), db: Session = Depends(get_db)):
    f = db.get(FusionEvaluation, fid)
    if f is None:
        raise ApiError(404, "NOT_FOUND", "Fusion evaluation not found")
    return row(f)


@router.get("/fusion/textbook-check")
def textbook(p: Principal = Depends(require("data.view", "research.run", any_of=True))):
    return fusion.textbook_check()
