"""Fictional terrain worlds: registry, manifests, LOD grids, layers, tiles and reproducibility checks (TR-01..TR-04)."""
from __future__ import annotations

from typing import Any

import numpy as np
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..errors import ApiError
from ..services import terrain_svc as svc
from ..world import terrain as wt
from ._common import idempotent_get, idempotent_put

router = APIRouter(prefix="/api/terrain", tags=["terrain"])
VIEW = require("cockpit.view", "scenario.view", any_of=True)
NOTICE = "FICTIONAL PROCEDURAL TERRAIN - not real geography"


def _world(db: Session, wid: str, revision: int | None) -> wt.World:
    return wt.build(svc.resolve(db, wid, revision))


def _lod(lod: str) -> str:
    if lod not in wt.LODS:
        raise ApiError(422, "INVALID_LOD", f"lod must be one of {sorted(wt.LODS)}")
    return lod


def _binary(arr: np.ndarray, w: wt.World, extra: dict[str, str] | None = None) -> Response:
    import hashlib
    b = arr.tobytes()
    return Response(content=b, media_type="application/octet-stream",
                    headers={"X-Grid": str(arr.shape[0]), "X-Extent-M": str(wt.EXTENT_M), "X-World-Id": w.spec["world_id"],
                             "X-World-Revision": str(w.spec["revision"]), "X-SHA384": hashlib.sha384(b).hexdigest(),
                             "X-Classification": "FICTIONAL-PROCEDURAL", "X-PRISM-Notice": NOTICE,
                             "Cache-Control": "max-age=3600", **(extra or {})})


@router.get("/biomes")
def biomes(p: Principal = Depends(VIEW)):
    return {"biomes": [{"id": k, **v} for k, v in wt.BIOMES.items()], "params": wt.DEFAULT_PARAMS, "limits": wt.PARAM_LIMITS,
            "classes": wt.CLASSES, "road_classes": wt.ROAD_CLASSES, "object_kinds": wt.OBJECT_KINDS, "lods": wt.LODS,
            "tree_budget": wt.TREE_BUDGET, "generator_version": wt.GENERATOR_VERSION, "coordinate_system": wt.COORDINATE_SYSTEM}


@router.get("/worlds")
def worlds(p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return {"worlds": svc.list_worlds(db), "notice": NOTICE}


class WorldIn(BaseModel):
    world_id: str = Field(min_length=6, max_length=44)
    name: str = Field(min_length=3, max_length=120)
    biome: str
    seed: int = Field(ge=0, le=2**31 - 1)
    params: dict[str, float] = Field(default_factory=dict)


@router.post("/worlds")
def create_world(body: WorldIn, request: Request, p: Principal = Depends(require("terrain.edit")), db: Session = Depends(get_db)):
    if (rec := idempotent_get(db, request, p)) is not None:
        return rec.response
    if body.biome == "legacy-fbm":
        raise ApiError(422, "INVALID_TERRAIN_SPEC", "The legacy biome is reserved for release 1.0 terrains.")
    man = svc.create_revision(db, p, body.world_id, body.biome, body.seed, body.params, body.name)
    idempotent_put(db, request, p, man)
    return man


@router.get("/worlds/{wid}")
def world_manifest(wid: str, revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return svc.manifest(db, wid, revision)


@router.post("/worlds/{wid}/reproducibility")
def reproducibility(wid: str, revision: int | None = None, p: Principal = Depends(require("validation.run")), db: Session = Depends(get_db)):
    spec = svc.resolve(db, wid, revision)
    res = wt.reproducibility_check(spec)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="terrain.reproducibility_checked", resource_type="terrain",
                 resource_id=f"{wid}@r{spec['revision']}", outcome="success" if res["result"] == "PASS" else "failure",
                 correlation_id=p.correlation_id, detail={"result": res["result"], "mismatched_tiles": res["mismatched_tiles"]})
    return res


@router.get("/worlds/{wid}/elevation")
def elevation(wid: str, lod: str = "L1", revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    w = _world(db, wid, revision)
    return _binary(wt.lod_grid(w, _lod(lod)).astype("<f4"), w, {"X-LOD": lod})


@router.get("/worlds/{wid}/classes")
def classes(wid: str, lod: str = "L1", revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    w = _world(db, wid, revision)
    s = wt.LODS[_lod(lod)]
    return _binary(np.ascontiguousarray(w.classes[::s, ::s]).astype(np.uint8), w, {"X-LOD": lod, "X-Classes": ",".join(wt.CLASSES)})


@router.get("/worlds/{wid}/trees")
def trees(wid: str, lod: str = "L1", revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    w = _world(db, wid, revision)
    t = wt.tree_instances(w, _lod(lod)).astype("<f4")
    return _binary(t, w, {"X-LOD": lod, "X-Count": str(len(t)), "X-Layout": "x_m,y_m,height_m float32"})


@router.get("/worlds/{wid}/layers")
def layers(wid: str, revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    w = _world(db, wid, revision)
    return {"world_id": wid, "revision": w.spec["revision"], "notice": NOTICE, "roads": w.roads, "rivers": w.rivers,
            "settlements": w.settlements, "objects": w.objects, "zones": w.zones,
            "clearance": {"grid": w.clearance.round(1).tolist(), "cell_m": w.zones["clearance_cell_m"],
                          "margin_m": wt.CLEARANCE_MARGIN_M, "data_type": "DERIVED",
                          "basis": "highest terrain or obstacle in the cell + 1000 ft, rounded up to 100 ft"}}


@router.get("/worlds/{wid}/tiles/{tid}")
def tile(wid: str, tid: str, revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    w = _world(db, wid, revision)
    try:
        t = wt.tile(w, tid)
    except (KeyError, ValueError, IndexError):
        raise ApiError(404, "TILE_NOT_FOUND", f"Tile {tid} does not exist (T00..T33).")
    return {"manifest": t["manifest"], "objects": t["objects"], "roads": t["roads"], "notice": NOTICE}


@router.get("/worlds/{wid}/tiles/{tid}/{layer}")
def tile_layer(wid: str, tid: str, layer: str, revision: int | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    w = _world(db, wid, revision)
    try:
        t = wt.tile(w, tid)
    except (KeyError, ValueError, IndexError):
        raise ApiError(404, "TILE_NOT_FOUND", f"Tile {tid} does not exist (T00..T33).")
    if layer not in t["layers"]:
        raise ApiError(404, "LAYER_NOT_FOUND", f"Layer must be one of {sorted(t['layers'])}")
    import hashlib
    b = t["layers"][layer]
    return Response(content=b, media_type="application/json" if layer.endswith(".json") else "application/octet-stream",
                    headers={"X-SHA384": hashlib.sha384(b).hexdigest(), "X-Classification": "FICTIONAL-PROCEDURAL"})


@router.get("/worlds/{wid}/profile")
def profile(wid: str, x0: float, y0: float, x1: float, y1: float, samples: int = 64, revision: int | None = None,
            p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    """Elevation and safe-clearance profile along a straight line (terrain DB lookup, DERIVED)."""
    w = _world(db, wid, revision)
    n = max(2, min(samples, 512))
    pts = []
    for i in range(n):
        f = i / (n - 1)
        x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        pts.append({"x_m": round(x, 1), "y_m": round(y, 1), "elevation_m": w.elevation_at(x, y), "safe_clearance_m": w.clearance_at(x, y),
                    "class": w.class_at(x, y)})
    return {"world_id": wid, "points": pts, "data_type": "DERIVED", "notice": NOTICE}


class Waypoint(BaseModel):
    x_m: float = Field(ge=-40000, le=40000)
    y_m: float = Field(ge=-40000, le=40000)


class RouteIn(BaseModel):
    waypoints: list[Waypoint] = Field(min_length=2, max_length=20)
    altitude_m: float = Field(ge=100, le=12000)
    position_sigma_m: float = Field(default=50.0, ge=1, le=1000)
    sim_time_s: float = Field(default=0.0, ge=0, le=86400)
    revision: int | None = None


@router.post("/worlds/{wid}/route-safety")
def route_safety(wid: str, body: RouteIn, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    """TR-20 route-safety research check over FICTIONAL terrain: per-leg conservative terrain clearance (maximum terrain
    within 3 sigma of each sample), published safe clearance, high-terrain zones and fictional restricted areas crossed.
    Navigation research only: it plans nothing and recommends nothing beyond the stated clearance assessment."""
    import math
    from ..simulation.situation import _disc_max
    w = _world(db, wid, body.revision)
    r3 = min(3.0 * body.position_sigma_m, 3000.0)
    legs, worst = [], None
    for k in range(len(body.waypoints) - 1):
        a, b = body.waypoints[k], body.waypoints[k + 1]
        length = math.hypot(b.x_m - a.x_m, b.y_m - a.y_m)
        n = max(2, min(400, int(length // 250) + 2))
        lowest, at, msa_max = None, None, 0.0
        for i in range(n):
            f = i / (n - 1)
            x, y = a.x_m + (b.x_m - a.x_m) * f, a.y_m + (b.y_m - a.y_m) * f
            te = _disc_max(w, x, y, r3)
            if te is None:
                continue
            c = body.altitude_m - te
            msa_max = max(msa_max, w.clearance_at(x, y) or 0.0)
            if lowest is None or c < lowest:
                lowest, at = c, {"x_m": round(x, 0), "y_m": round(y, 0), "terrain_m": round(te, 1)}

        def crosses(cx: float, cy: float, rad: float) -> bool:
            dx, dy = b.x_m - a.x_m, b.y_m - a.y_m
            L2 = dx * dx + dy * dy or 1.0
            tt = max(0.0, min(1.0, ((cx - a.x_m) * dx + (cy - a.y_m) * dy) / L2))
            return math.hypot(a.x_m + tt * dx - cx, a.y_m + tt * dy - cy) <= rad
        areas = [z["id"] for z in w.zones["restricted_areas"] if crosses(z["x_m"], z["y_m"], z["radius_m"])
                 and body.altitude_m <= z["ceiling_m"] and z["active_from_s"] <= body.sim_time_s]
        high = [z["id"] for z in w.zones["high_terrain"] if crosses(z["x_m"], z["y_m"], z["half_size_m"] * 1.4142)]
        assess = "UNAVAILABLE" if lowest is None else ("CLEAR" if lowest >= 300 else ("REVIEW" if lowest >= 150 else "CAUTION"))
        if areas and assess == "CLEAR":
            assess = "REVIEW"
        legs.append({"leg": k + 1, "length_m": round(length, 0), "lowest_clearance_m": None if lowest is None else round(lowest, 1),
                     "lowest_at": at, "max_published_safe_clearance_m": round(msa_max, 1), "below_safe_clearance": body.altitude_m < msa_max,
                     "restricted_areas_crossed": areas, "high_terrain_zones_crossed": high, "assessment": assess})
        rank = {"CLEAR": 0, "REVIEW": 1, "CAUTION": 2, "UNAVAILABLE": 3}
        worst = assess if worst is None or rank[assess] > rank[worst] else worst
    audit.record(db, actor_id=p.id, actor_role=p.role, action="terrain.route_safety_checked", resource_type="terrain_world", resource_id=wid,
                 correlation_id=p.correlation_id, detail={"legs": len(legs), "altitude_m": body.altitude_m, "overall": worst})
    return {"world_id": wid, "revision": w.spec["revision"], "altitude_m": body.altitude_m, "search_radius_m": r3, "legs": legs,
            "overall": worst, "data_type": "DERIVED", "notice": NOTICE,
            "basis": "per-leg minimum of (altitude - max terrain within 3 sigma); >= 300 m CLEAR, 150-300 m REVIEW, < 150 m CAUTION; "
                     "crossing an active fictional restricted area below its ceiling raises CLEAR to REVIEW",
            "limitations": ["fictional procedural terrain database", "weather is not considered by this check",
                            "constant altitude per route; no climb or descent modelled"]}
