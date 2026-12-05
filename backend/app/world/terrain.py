"""Deterministic fictional terrain worlds (TR-01..TR-03).

A world is defined by a *spec*: world id, biome, seed, revision and parameters. The generator
version is part of the spec hash. From the spec alone the generator rebuilds, bit for bit:

* elevation (float32 grid), slope and aspect;
* drainage: priority-flood filled surface, D8 flow accumulation, rivers and lakes;
* terrain classes (sea, lake, river, coast, plain, valley, plateau, ridge, mountain, forest, scrub,
  barren, settlement);
* settlements, a fictional base airfield, roads with bridges and tunnels, buildings, utility
  structures, masts, wind turbines, towers and civilian ground stations;
* navigational abstractions: safe-clearance envelope grid, high-terrain zones, ground-obstacle
  notices and fictional temporary restricted areas (civil training/survey areas only);
* 4 x 4 tiles, each with SHA-384 hashes and measured byte sizes per layer.

Coordinate system: FICT-LTP-ENU. This is a local tangent plane in metres, x east and y north, with the
origin at the world centre. It is NOT georeferenced, and no latitude or longitude exists.
"""
from __future__ import annotations

import functools
import hashlib
import heapq
import json
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from ..simulation import terrain as legacy

GENERATOR_ID = "prism-terrain-generator"
GENERATOR_VERSION = "2.0.0"
COORDINATE_SYSTEM = ("FICT-LTP-ENU: local tangent plane, metres, x east / y north, origin at world centre; "
                     "not georeferenced (fictional world)")
EXTENT_M = legacy.EXTENT_M          # 80 km square, same frame as the GRAM-1 simulation
TILES = 4                           # 4 x 4 tiles
CLEARANCE_MARGIN_M = 305.0          # 1000 ft above the highest terrain/obstacle in a cell
CLEARANCE_CELL = 8                  # grid cells per safe-clearance envelope cell

CLASSES = ["sea", "lake", "river", "coastline", "plain", "valley", "plateau", "ridge", "mountain", "forest", "scrub",
           "barren", "settlement"]
CLS = {c: i for i, c in enumerate(CLASSES)}
ROAD_CLASSES = ["road", "bridge", "tunnel", "service_road", "airfield_access"]
OBJECT_KINDS = ["building_low_rise", "industrial_block", "utility_structure", "radio_mast", "wind_turbine", "tower",
                "ground_station", "runway"]

BIOMES: dict[str, dict[str, Any]] = {
    "highland-basin": {"title": "Highland Basin", "grid": 257,
                       "description": "Mountainous ridge lines around a broad basin, cold rivers, sparse roads, a small settlement."},
    "coastal-plateau": {"title": "Coastal Plateau", "grid": 257,
                        "description": "Sea to the west, cliffs to a plateau, river inlets, wooded slopes and roads."},
    "riverine-plain": {"title": "Riverine Plain", "grid": 257,
                       "description": "A wide meandering river, low hills, towns, farmland and roads; haze-prone."},
    "legacy-fbm": {"title": "Legacy fBm terrain (release 1.0)", "grid": legacy.GRID,
                   "description": "Release 1.0 height field, unchanged, with layers derived by generator 2.0."},
}

BUILTIN_WORLDS: dict[str, dict[str, Any]] = {
    "FT-HIGHLANDS-02": {"biome": "highland-basin", "seed": 410211, "revision": 1, "name": "Fictional Highland Basin 02"},
    "FT-COASTAL-PLATEAU-01": {"biome": "coastal-plateau", "seed": 520731, "revision": 1, "name": "Fictional Coastal Plateau 01"},
    "FT-RIVERINE-01": {"biome": "riverine-plain", "seed": 630517, "revision": 1, "name": "Fictional Riverine Plain 01"},
    # release 1.0 terrains keep their exact heightmaps so earlier recordings still match
    **{tid: {"biome": "legacy-fbm", "seed": legacy._seed(tid), "revision": 1, "name": cfg["name"]}
       for tid, cfg in legacy.TERRAINS.items()},
}
DEFAULT_PARAMS = {"relief_scale": 1.0, "settlements": 3, "river_threshold": 260, "forest_cover": 1.0, "turbines": 6, "masts": 4}
PARAM_LIMITS = {"relief_scale": (0.5, 1.5), "settlements": (1, 6), "river_threshold": (80, 2000), "forest_cover": (0.0, 2.0),
                "turbines": (0, 20), "masts": (0, 12)}


def make_spec(world_id: str, biome: str, seed: int, revision: int = 1, params: dict[str, Any] | None = None,
              name: str | None = None) -> dict[str, Any]:
    if biome not in BIOMES:
        raise ValueError(f"unknown biome {biome}")
    p = dict(DEFAULT_PARAMS)
    for k, v in (params or {}).items():
        if k not in PARAM_LIMITS:
            raise ValueError(f"unknown terrain parameter {k}")
        lo, hi = PARAM_LIMITS[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            raise ValueError(f"terrain parameter {k}={v!r} outside [{lo}, {hi}]")
        p[k] = v
    spec = {"world_id": world_id, "name": name or world_id, "biome": biome, "seed": int(seed), "revision": int(revision),
            "params": p, "generator": GENERATOR_ID, "generator_version": GENERATOR_VERSION, "extent_m": EXTENT_M,
            "grid": BIOMES[biome]["grid"], "classification": "FICTIONAL-PROCEDURAL"}
    spec["spec_hash"] = hashlib.sha384(json.dumps(spec, sort_keys=True).encode()).hexdigest()
    return spec


def builtin_spec(world_id: str) -> dict[str, Any]:
    b = BUILTIN_WORLDS[world_id]
    return make_spec(world_id, b["biome"], b["seed"], b["revision"], None, b["name"])


# ====================================================================== noise
def _value_noise(rng: np.random.Generator, n: int, cells: int) -> np.ndarray:
    base = rng.random((cells, cells))
    xs = np.linspace(0, cells - 1, n)
    x0 = np.floor(xs).astype(int).clip(0, cells - 2)
    f = xs - x0
    f = f * f * (3 - 2 * f)
    a, b = base[np.ix_(x0, x0)], base[np.ix_(x0, x0 + 1)]
    c, d = base[np.ix_(x0 + 1, x0)], base[np.ix_(x0 + 1, x0 + 1)]
    fx, fy = f[None, :], f[:, None]
    return a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy


def _fbm(rng: np.random.Generator, n: int, octaves: int, base_cells: int = 3, ridged: bool = False) -> np.ndarray:
    h = np.zeros((n, n))
    amp, total = 1.0, 0.0
    for o in range(octaves):
        layer = _value_noise(rng, n, base_cells * (2 ** o) + 1)
        if ridged:
            layer = 1.0 - np.abs(2.0 * layer - 1.0)
        h += amp * layer
        total += amp
        amp *= 0.5
    h /= total
    return (h - h.min()) / max(1e-9, h.max() - h.min())


def _coords(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Grid coordinates in metres; row 0 = south (y = -extent/2), column 0 = west."""
    v = np.linspace(-EXTENT_M / 2, EXTENT_M / 2, n)
    return np.meshgrid(v, v)  # X[row, col], Y[row, col]


def _elevation(spec: dict[str, Any]) -> np.ndarray:
    n, biome, rs = spec["grid"], spec["biome"], float(spec["params"]["relief_scale"])
    if biome == "legacy-fbm":
        return legacy.heightmap(spec["world_id"]).astype(np.float64) if spec["world_id"] in legacy.TERRAINS else \
            legacy.heightmap("FT-HIGHLANDS-01").astype(np.float64)
    rng = np.random.default_rng(spec["seed"])
    X, Y = _coords(n)
    if biome == "highland-basin":
        ridges = _fbm(rng, n, 6, 3, ridged=True)
        hills = _fbm(rng, n, 5, 4)
        r = np.sqrt((X / 26000.0) ** 2 + (Y / 21000.0) ** 2)
        bowl = np.clip((r - 0.45) / 0.65, 0.0, 1.0) ** 1.4          # 0 in the basin, 1 on the surrounding ranges
        h = 380.0 + rs * (2250.0 * bowl * ridges ** 1.3 + 420.0 * hills * (0.35 + bowl))
    elif biome == "coastal-plateau":
        hills = _fbm(rng, n, 6, 3)
        coast_x = -14000.0 + 5000.0 * (_fbm(rng, n, 3, 2)[:, :1] - 0.5) * 2.0      # wavy coastline, per row
        d = (X - coast_x) / 2200.0                                                  # metres east of the coast, scaled
        cliff = 1.0 / (1.0 + np.exp(-3.0 * (d - 1.2)))                              # steep rise inland
        plateau = 640.0 + 380.0 * hills
        h = np.where(d < 0, -40.0 + 30.0 * d, 0.0) + rs * cliff * plateau
        # two river inlets cut through the plateau from the east
        for yc, w in ((-11000.0, 1500.0), (9000.0, 1800.0)):
            meander = yc + 2500.0 * np.sin(X / 7000.0 + yc)
            cut = np.exp(-((Y - meander) / w) ** 2) * np.clip((X + 16000.0) / 20000.0, 0.0, 1.0)
            h -= cut * np.maximum(0.0, h - 4.0) * 0.92
    elif biome == "riverine-plain":
        hills = _fbm(rng, n, 5, 3)
        meander = 4000.0 * np.sin(X / 9000.0) + 2200.0 * np.sin(X / 3300.0 + 1.3)
        valley = np.exp(-((Y - meander) / 5200.0) ** 2)
        h = 30.0 + rs * (300.0 * hills ** 1.5 * (1.0 - 0.85 * valley)) - 18.0 * valley
        h += (EXTENT_M / 2 - X) / EXTENT_M * 40.0                                 # gentle fall towards the east
    else:  # pragma: no cover - make_spec rejects unknown biomes
        raise ValueError(biome)
    return h


# ====================================================================== drainage
_D8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _priority_flood(h: np.ndarray, sea_level: float) -> np.ndarray:
    """Fill depressions so that every cell drains to the map edge or the sea (Barnes et al. priority-flood)."""
    n = h.shape[0]
    filled = h.copy()
    seen = np.zeros_like(h, dtype=bool)
    pq: list[tuple[float, int, int]] = []
    for r in range(n):
        for c in range(n):
            if r in (0, n - 1) or c in (0, n - 1) or h[r, c] <= sea_level:
                heapq.heappush(pq, (float(h[r, c]), r, c))
                seen[r, c] = True
    while pq:
        z, r, c = heapq.heappop(pq)
        for dr, dc in _D8:
            rr, cc = r + dr, c + dc
            if 0 <= rr < n and 0 <= cc < n and not seen[rr, cc]:
                seen[rr, cc] = True
                filled[rr, cc] = max(filled[rr, cc], z + 1e-4)
                heapq.heappush(pq, (float(filled[rr, cc]), rr, cc))
    return filled


def _flow_accumulation(f: np.ndarray) -> np.ndarray:
    n = f.shape[0]
    pad = np.pad(f, 1, constant_values=np.inf)
    best = np.full(f.shape, np.inf)
    target = np.full(f.shape + (2,), -1, dtype=np.int64)
    rr, cc = np.mgrid[0:n, 0:n]
    for dr, dc in _D8:
        nb = pad[1 + dr: n + 1 + dr, 1 + dc: n + 1 + dc]
        drop = (f - nb) / (math.sqrt(2) if dr and dc else 1.0)
        better = (nb < f) & (-drop < best)
        best = np.where(better, -drop, best)
        target[..., 0] = np.where(better, rr + dr, target[..., 0])
        target[..., 1] = np.where(better, cc + dc, target[..., 1])
    acc = np.ones(f.shape)
    order = np.argsort(-f, axis=None, kind="stable")
    tr, tc = target[..., 0].ravel(), target[..., 1].ravel()
    accf = acc.ravel()
    for k in order:
        r2 = tr[k]
        if r2 >= 0:
            accf[r2 * n + tc[k]] += accf[k]
    return accf.reshape(f.shape)


# ====================================================================== world build
@dataclass
class World:
    spec: dict[str, Any]
    elevation: np.ndarray          # float32 [row(south->north), col(west->east)]
    slope_deg: np.ndarray
    aspect_deg: np.ndarray
    classes: np.ndarray            # uint8
    accumulation: np.ndarray
    objects: list[dict[str, Any]]
    roads: list[dict[str, Any]]
    rivers: list[dict[str, Any]]
    settlements: list[dict[str, Any]]
    trees: np.ndarray              # (N, 3) x, y, height; L2 density
    zones: dict[str, Any]
    clearance: np.ndarray          # safe-clearance envelope (m), coarse grid

    @property
    def n(self) -> int:
        return self.elevation.shape[0]

    @property
    def spacing(self) -> float:
        return EXTENT_M / (self.n - 1)

    def rc(self, x: float, y: float) -> tuple[float, float]:
        return (y + EXTENT_M / 2) / self.spacing, (x + EXTENT_M / 2) / self.spacing

    def xy(self, r: float, c: float) -> tuple[float, float]:
        return c * self.spacing - EXTENT_M / 2, r * self.spacing - EXTENT_M / 2

    def inside(self, x: float, y: float) -> bool:
        return abs(x) <= EXTENT_M / 2 and abs(y) <= EXTENT_M / 2

    def elevation_at(self, x: float, y: float) -> float | None:
        """Bilinear terrain elevation (m) at a fictional-frame position; None outside the world."""
        if not self.inside(x, y):
            return None
        r, c = self.rc(x, y)
        r0, c0 = min(int(r), self.n - 2), min(int(c), self.n - 2)
        fr, fc = r - r0, c - c0
        e = self.elevation
        return float(e[r0, c0] * (1 - fr) * (1 - fc) + e[r0, c0 + 1] * (1 - fr) * fc + e[r0 + 1, c0] * fr * (1 - fc)
                     + e[r0 + 1, c0 + 1] * fr * fc)

    def class_at(self, x: float, y: float) -> str | None:
        if not self.inside(x, y):
            return None
        r, c = self.rc(x, y)
        return CLASSES[int(self.classes[int(round(r)), int(round(c))])]

    def clearance_at(self, x: float, y: float) -> float | None:
        if not self.inside(x, y):
            return None
        r, c = self.rc(x, y)
        k = CLEARANCE_CELL
        return float(self.clearance[min(int(r) // k, self.clearance.shape[0] - 1), min(int(c) // k, self.clearance.shape[1] - 1)])

    def tile_of(self, x: float, y: float) -> str | None:
        if not self.inside(x, y):
            return None
        size = EXTENT_M / TILES
        i = min(TILES - 1, int((y + EXTENT_M / 2) // size))
        j = min(TILES - 1, int((x + EXTENT_M / 2) // size))
        return f"T{i}{j}"


def _slope_aspect(h: np.ndarray, spacing: float) -> tuple[np.ndarray, np.ndarray]:
    gy, gx = np.gradient(h, spacing)  # gy: d/dnorth, gx: d/deast
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    aspect = (np.degrees(np.arctan2(-gx, -gy)) + 360.0) % 360.0  # downslope direction, 0 = north
    return slope.astype(np.float32), aspect.astype(np.float32)


def _classify(spec, h, slope, acc, filled, sea_level, rng) -> np.ndarray:
    n = h.shape[0]
    cls = np.full(h.shape, CLS["plain"], dtype=np.uint8)
    land = h > sea_level
    p30, p65, p85 = np.percentile(h[land], [30, 65, 85]) if land.any() else (0, 0, 0)
    lap = (np.roll(h, 1, 0) + np.roll(h, -1, 0) + np.roll(h, 1, 1) + np.roll(h, -1, 1) - 4 * h)
    moisture = np.clip(np.log1p(acc) / np.log1p(acc.max()), 0, 1)
    cls[(h <= p30) & (lap > 0.5)] = CLS["valley"]
    cls[(h > p65) & (slope < 6)] = CLS["plateau"] if spec["biome"] != "riverine-plain" else CLS["plain"]
    cls[(h > p65) & (slope >= 6)] = CLS["ridge"] if spec["biome"] != "riverine-plain" else CLS["scrub"]
    cls[(h > p85) & (slope >= 10)] = CLS["mountain"]
    cls[(h > p85) & (slope >= 22)] = CLS["barren"]
    fc = float(spec["params"]["forest_cover"])
    forest_noise = _fbm(rng, n, 4, 5)
    forest = (forest_noise * (0.5 + moisture) * fc > 0.55) & (slope < 28) & (h < p85 + 50) & land
    scrub = (~forest) & (forest_noise * fc > 0.45) & land & (cls == CLS["plain"])
    cls[forest] = CLS["forest"]
    cls[scrub] = CLS["scrub"]
    river = (acc >= float(spec["params"]["river_threshold"])) & land
    cls[river] = CLS["river"]
    # Lakes: enclosed depressions deeper than 2 m and no larger than 1.5 % of the map. Larger filled basins are
    # treated as draining through a (fictional) gorge, so they stay land and the river crosses them.
    from scipy import ndimage
    dep = ((filled - h) > 2.0) & land
    lab, nlab = ndimage.label(dep)
    if nlab:
        sizes = ndimage.sum(dep, lab, index=np.arange(1, nlab + 1))
        keep = np.zeros(nlab + 1, dtype=bool)
        keep[1:] = (sizes >= 6) & (sizes <= 0.015 * n * n)
        cls[keep[lab]] = CLS["lake"]
    cls[~land] = CLS["sea"]
    sea = ~land
    coast = land & (np.roll(sea, 1, 0) | np.roll(sea, -1, 0) | np.roll(sea, 1, 1) | np.roll(sea, -1, 1))
    cls[coast & (cls != CLS["river"])] = CLS["coastline"]
    return cls


def _astar(cost: np.ndarray, a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
    n = cost.shape[0]
    g = {a: 0.0}
    prev: dict[tuple[int, int], tuple[int, int]] = {}
    pq = [(0.0, a)]
    while pq:
        _, u = heapq.heappop(pq)
        if u == b:
            break
        for dr, dc in _D8:
            v = (u[0] + dr, u[1] + dc)
            if not (0 <= v[0] < n and 0 <= v[1] < n):
                continue
            step = (math.sqrt(2) if dr and dc else 1.0) * (cost[u] + cost[v]) / 2
            nd = g[u] + step
            if nd < g.get(v, math.inf):
                g[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd + math.hypot(v[0] - b[0], v[1] - b[1]), v))
    if b not in prev and a != b:
        return []
    path = [b]
    while path[-1] != a:
        path.append(prev[path[-1]])
    return path[::-1]


def _segments(world_xy, path, cls, slope, kind: str) -> list[dict[str, Any]]:
    """Split a grid path into road / bridge / tunnel runs."""
    out: list[dict[str, Any]] = []
    cur_kind, pts = None, []
    for r, c in path:
        water = cls[r, c] in (CLS["river"], CLS["lake"])
        steep = slope[r, c] > 24.0
        k = "bridge" if water else ("tunnel" if steep else kind)
        if k != cur_kind and pts:
            out.append({"class": cur_kind, "points": pts + [world_xy(r, c)]})
            pts = []
        cur_kind = k
        pts.append(world_xy(r, c))
    if len(pts) > 1:
        out.append({"class": cur_kind, "points": pts})
    return out


def _build(spec: dict[str, Any]) -> World:
    rng = np.random.default_rng(spec["seed"] + 101)
    h = _elevation(spec)
    n = h.shape[0]
    spacing = EXTENT_M / (n - 1)
    sea_level = 0.0
    filled = _priority_flood(h, sea_level)
    acc = _flow_accumulation(filled)
    river_thr = float(spec["params"]["river_threshold"])
    # carve river channels (depth grows with drained area), keep sea untouched
    land = h > sea_level
    carve = np.where((acc >= river_thr) & land, np.minimum(25.0, 4.0 * np.log1p(acc / river_thr)), 0.0)
    h = h - carve
    slope, aspect = _slope_aspect(h, spacing)
    cls = _classify(spec, h, slope, acc, filled, sea_level, rng)

    def wxy(r: int, c: int) -> list[float]:
        return [round(c * spacing - EXTENT_M / 2, 1), round(r * spacing - EXTENT_M / 2, 1)]

    # ---------------- settlements: flat, low, near water, separated
    water = np.isin(cls, [CLS["river"], CLS["lake"], CLS["coastline"]])
    dist_w = _distance_cells(water)
    score = (np.clip(1.0 - slope / 8.0, 0, 1) * np.exp(-dist_w / 12.0) * land
             * np.clip(1.0 - (h - np.percentile(h[land], 10)) / max(1.0, np.ptp(h[land])), 0, 1))
    score[:12, :] = score[-12:, :] = 0
    score[:, :12] = score[:, -12:] = 0
    score[water] = 0
    settlements: list[dict[str, Any]] = []
    min_sep = 12000.0 / spacing
    cand = np.argsort(-(score + rng.random(score.shape) * 1e-3), axis=None)
    for k in cand[: n * n // 4]:
        r, c = divmod(int(k), n)
        if score[r, c] <= 0.05:
            break
        if all(math.hypot(r - s["_rc"][0], c - s["_rc"][1]) >= min_sep for s in settlements):
            settlements.append({"_rc": (r, c)})
        if len(settlements) >= int(spec["params"]["settlements"]):
            break
    for i, s in enumerate(settlements):
        r, c = s["_rc"]
        s.update({"id": f"FT-SET-{i + 1:02d}", "name": f"Fictional settlement {chr(65 + i)}", "x_m": wxy(r, c)[0],
                  "y_m": wxy(r, c)[1], "elevation_m": round(float(h[r, c]), 1),
                  "population_class": ["small", "medium", "small", "medium", "small", "small"][i]})
    # airfield: flattest low cell between 4 and 14 km from the first settlement
    objects: list[dict[str, Any]] = []
    airfield = None
    if settlements:
        r0, c0 = settlements[0]["_rc"]
        rr, cc = np.mgrid[0:n, 0:n]
        d = np.hypot(rr - r0, cc - c0) * spacing
        ok = (d > 4000) & (d < 14000) & land & ~water & (cls != CLS["settlement"])
        flat = np.where(ok, slope + 0.002 * np.abs(h - h[r0, c0]), np.inf)
        k = int(np.argmin(flat))
        if np.isfinite(flat.ravel()[k]):
            ar, ac = divmod(k, n)
            airfield = {"id": "FT-AFLD-01", "name": "Fictional base airfield", "x_m": wxy(ar, ac)[0], "y_m": wxy(ar, ac)[1],
                        "elevation_m": round(float(h[ar, ac]), 1), "runway_heading_deg": float(rng.integers(0, 18) * 10),
                        "runway_length_m": 1800.0, "_rc": (ar, ac)}
            objects.append({"id": "FT-AFLD-01-RWY", "kind": "runway", "x_m": airfield["x_m"], "y_m": airfield["y_m"],
                            "ground_m": airfield["elevation_m"], "height_m": 0.0, "length_m": 1800.0, "width_m": 30.0,
                            "heading_deg": airfield["runway_heading_deg"]})
    # ---------------- roads: minimum spanning connection settlements (+ airfield) with A*
    cost = 1.0 + 0.35 * slope.astype(np.float64) + np.where(np.isin(cls, [CLS["river"], CLS["lake"]]), 6.0, 0.0) \
        + np.where(cls == CLS["sea"], 1e6, 0.0)
    nodes = [s["_rc"] for s in settlements] + ([airfield["_rc"]] if airfield else [])
    roads: list[dict[str, Any]] = []
    connected = [0] if nodes else []
    while nodes and len(connected) < len(nodes):
        best = min(((math.hypot(nodes[a][0] - nodes[b][0], nodes[a][1] - nodes[b][1]), a, b)
                    for a in connected for b in range(len(nodes)) if b not in connected))
        _, a, b = best
        path = _astar(cost, nodes[a], nodes[b])
        kind = "airfield_access" if airfield and b == len(nodes) - 1 else "road"
        roads += _segments(wxy, path, cls, slope, kind)
        connected.append(b)
    # ---------------- ground objects
    for s in settlements:
        r, c = s["_rc"]
        nb = 18 if s["population_class"] == "medium" else 10
        for i in range(nb):
            ang, dist = rng.uniform(0, 2 * math.pi), rng.uniform(150, 1400 if s["population_class"] == "medium" else 900)
            x, y = s["x_m"] + dist * math.cos(ang), s["y_m"] + dist * math.sin(ang)
            ri, ci = int(round((y + EXTENT_M / 2) / spacing)), int(round((x + EXTENT_M / 2) / spacing))
            if not (0 <= ri < n and 0 <= ci < n) or cls[ri, ci] in (CLS["river"], CLS["lake"], CLS["sea"]):
                continue
            cls[ri, ci] = CLS["settlement"]
            industrial = i % 6 == 5
            objects.append({"id": f"{s['id']}-B{i + 1:02d}", "kind": "industrial_block" if industrial else "building_low_rise",
                            "x_m": round(x, 1), "y_m": round(y, 1), "ground_m": round(float(h[ri, ci]), 1),
                            "height_m": round(float(rng.uniform(9, 16) if industrial else rng.uniform(5, 12)), 1),
                            "width_m": round(float(rng.uniform(40, 80) if industrial else rng.uniform(12, 28)), 1),
                            "length_m": round(float(rng.uniform(40, 90) if industrial else rng.uniform(12, 30)), 1),
                            "heading_deg": round(float(rng.uniform(0, 180)), 0)})
        objects.append({"id": f"{s['id']}-TWR", "kind": "tower", "x_m": s["x_m"] + 60.0, "y_m": s["y_m"] - 40.0,
                        "ground_m": s["elevation_m"], "height_m": 32.0})
        objects.append({"id": f"{s['id']}-SUB", "kind": "utility_structure", "x_m": s["x_m"] - 500.0, "y_m": s["y_m"] + 300.0,
                        "ground_m": s["elevation_m"], "height_m": 12.0})
    # masts on high points, turbines on gentle high ground
    hi_order = np.argsort(-np.where(land, h, -np.inf), axis=None)
    masts: list[tuple[int, int]] = []
    for k in hi_order:
        r, c = divmod(int(k), n)
        if len(masts) >= int(spec["params"]["masts"]):
            break
        if 6 < r < n - 6 and 6 < c < n - 6 and all(math.hypot(r - a, c - b) > 25 for a, b in masts):
            masts.append((r, c))
            x, y = wxy(r, c)
            objects.append({"id": f"FT-MAST-{len(masts):02d}", "kind": "radio_mast", "x_m": x, "y_m": y,
                            "ground_m": round(float(h[r, c]), 1), "height_m": round(float(rng.uniform(60, 140)), 0)})
    gentle = np.argwhere(land & (slope < 7) & (h > np.percentile(h[land], 55)) & ~water)
    if len(gentle):
        picks = rng.choice(len(gentle), size=min(len(gentle), int(spec["params"]["turbines"])), replace=False)
        for i, k in enumerate(sorted(picks)):
            r, c = gentle[k]
            x, y = wxy(int(r), int(c))
            objects.append({"id": f"FT-WTG-{i + 1:02d}", "kind": "wind_turbine", "x_m": x, "y_m": y,
                            "ground_m": round(float(h[r, c]), 1), "height_m": 150.0})
    # service roads from the nearest settlement to each mast and to the first turbine
    svc_targets = [o for o in objects if o["kind"] == "radio_mast"] + [o for o in objects if o["kind"] == "wind_turbine"][:1]
    for o in svc_targets:
        if not settlements:
            break
        tr_, tc_ = int(round((o["y_m"] + EXTENT_M / 2) / spacing)), int(round((o["x_m"] + EXTENT_M / 2) / spacing))
        src = min(settlements, key=lambda s_: math.hypot(s_["_rc"][0] - tr_, s_["_rc"][1] - tc_))["_rc"]
        roads += _segments(wxy, _astar(cost, src, (tr_, tc_)), cls, slope, "service_road")
    if settlements:
        s = settlements[-1]
        objects.append({"id": "FT-WX-RELAY-01", "kind": "ground_station", "x_m": s["x_m"] + 900.0, "y_m": s["y_m"] + 600.0,
                        "ground_m": s["elevation_m"], "height_m": 18.0,
                        "function": "fictional civil weather relay (QNH / visibility broadcast)"})
    # ---------------- rivers as polylines (downstream traces from the strongest headwaters)
    rivers = _river_lines(filled, acc, river_thr, wxy, rng)
    # ---------------- trees (L2 density) in forest cells
    fr, fcc = np.nonzero(cls == CLS["forest"])
    per = 3
    tx = (np.repeat(fcc, per) + rng.random(len(fcc) * per) - 0.5) * spacing - EXTENT_M / 2
    ty = (np.repeat(fr, per) + rng.random(len(fr) * per) - 0.5) * spacing - EXTENT_M / 2
    th = rng.uniform(8, 24, len(tx))
    trees = np.stack([tx, ty, th], axis=1).astype(np.float32) if len(tx) else np.zeros((0, 3), np.float32)
    # ---------------- navigational abstractions
    k = CLEARANCE_CELL
    m = (n - 1) // k
    obst = np.zeros_like(h)
    for o in objects:
        ri, ci = int(round((o["y_m"] + EXTENT_M / 2) / spacing)), int(round((o["x_m"] + EXTENT_M / 2) / spacing))
        if 0 <= ri < n and 0 <= ci < n:
            obst[ri, ci] = max(obst[ri, ci], float(o["height_m"]))
    top = np.maximum(h, 0.0) + obst
    clearance = np.zeros((m, m))
    for i in range(m):
        for j in range(m):
            cell_top = float(top[i * k:(i + 1) * k + 1, j * k:(j + 1) * k + 1].max())
            clearance[i, j] = math.ceil((cell_top + CLEARANCE_MARGIN_M) / 30.48) * 30.48  # round up to 100 ft
    p75 = float(np.percentile(clearance, 75))
    high_zones = [{"id": f"HTZ-{i:02d}{j:02d}", "x_m": round((j + 0.5) * k * spacing - EXTENT_M / 2, 1),
                   "y_m": round((i + 0.5) * k * spacing - EXTENT_M / 2, 1), "half_size_m": round(k * spacing / 2, 1),
                   "max_terrain_m": round(float(h[i * k:(i + 1) * k + 1, j * k:(j + 1) * k + 1].max()), 1),
                   "safe_clearance_m": round(float(clearance[i, j]), 1)}
                  for i in range(m) for j in range(m) if clearance[i, j] >= p75 and clearance[i, j] > 600]
    zr = np.random.default_rng(spec["seed"] + 202)
    restricted = []
    for i, label in enumerate(("fictional glider-training area", "fictional survey-flight area")):
        cx, cy = float(zr.uniform(-25000, 25000)), float(zr.uniform(-25000, 25000))
        restricted.append({"id": f"TRA-{i + 1:02d}", "label": label, "x_m": round(cx, 1), "y_m": round(cy, 1),
                           "radius_m": round(float(zr.uniform(3000, 6000)), 0),
                           "floor_m": 0.0, "ceiling_m": round(float(zr.choice([2400.0, 3000.0, 3600.0])), 0),
                           "active_from_s": float(zr.choice([0, 120, 240])), "active_to_s": None,
                           "published_by": "fictional notice feed FT-NOTICE-01"})
    notices = [{"id": f"NOT-{o['id']}", "kind": o["kind"], "x_m": o["x_m"], "y_m": o["y_m"],
                "top_m": round(o["ground_m"] + o["height_m"], 1), "text": f"Ground obstacle notice: {o['kind'].replace('_', ' ')} "
                f"top {round(o['ground_m'] + o['height_m'])} m (fictional)"} for o in objects if o["height_m"] >= 60]
    zones = {"high_terrain": high_zones, "restricted_areas": restricted, "obstacle_notices": notices,
             "clearance_margin_m": CLEARANCE_MARGIN_M, "clearance_cell_m": round(k * spacing, 1)}
    for s in settlements:
        s.pop("_rc", None)
    if airfield:
        airfield.pop("_rc", None)
        settlements_out = settlements + [{**airfield, "population_class": "airfield"}]
    else:
        settlements_out = settlements
    return World(spec=spec, elevation=h.astype(np.float32), slope_deg=slope, aspect_deg=aspect, classes=cls,
                 accumulation=acc.astype(np.float32), objects=objects, roads=roads, rivers=rivers, settlements=settlements_out,
                 trees=trees, zones=zones, clearance=clearance.astype(np.float32))


def _distance_cells(mask: np.ndarray, iters: int = 64) -> np.ndarray:
    """Approximate chamfer distance (cells) to the nearest True cell."""
    d = np.where(mask, 0.0, 1e9)
    for _ in range(iters):
        nd = np.minimum.reduce([d, np.roll(d, 1, 0) + 1, np.roll(d, -1, 0) + 1, np.roll(d, 1, 1) + 1, np.roll(d, -1, 1) + 1])
        if np.array_equal(nd, d):
            break
        d = nd
    return d


def _river_lines(filled, acc, thr, wxy, rng) -> list[dict[str, Any]]:
    n = filled.shape[0]
    river = acc >= thr
    # headwaters: river cells with no upstream river neighbour
    heads = []
    for r, c in np.argwhere(river):
        up = False
        for dr, dc in _D8:
            rr, cc = r + dr, c + dc
            if 0 <= rr < n and 0 <= cc < n and river[rr, cc] and filled[rr, cc] > filled[r, c] and acc[rr, cc] < acc[r, c]:
                up = True
                break
        if not up:
            heads.append((int(r), int(c)))
    heads.sort(key=lambda rc: -filled[rc])
    lines, used = [], set()
    for r, c in heads[:24]:
        pts = []
        while True:
            pts.append(wxy(r, c))
            if (r, c) in used:
                break
            used.add((r, c))
            nxt = None
            best = filled[r, c]
            for dr, dc in _D8:
                rr, cc = r + dr, c + dc
                if 0 <= rr < n and 0 <= cc < n and filled[rr, cc] < best:
                    best, nxt = filled[rr, cc], (rr, cc)
            if nxt is None or len(pts) > 4 * n:
                break
            r, c = nxt
        if len(pts) > 4:
            lines.append({"id": f"FT-RIV-{len(lines) + 1:02d}", "points": pts[::2] + ([pts[-1]] if len(pts) % 2 == 0 else []),
                          "max_drainage_cells": int(acc.max())})
    return lines


@functools.lru_cache(maxsize=12)
def _build_cached(spec_json: str) -> World:
    return _build(json.loads(spec_json))


def build(spec: dict[str, Any]) -> World:
    return _build_cached(json.dumps(spec, sort_keys=True))


# ====================================================================== LOD, tiles, manifests
LODS = {"L0": 4, "L1": 2, "L2": 1}   # grid stride per level of detail
TREE_BUDGET = {"L0": 0, "L1": 4000, "L2": 20000}


def lod_grid(w: World, lod: str) -> np.ndarray:
    s = LODS[lod]
    return np.ascontiguousarray(w.elevation[::s, ::s])


def tree_instances(w: World, lod: str) -> np.ndarray:
    budget = TREE_BUDGET[lod]
    if budget == 0 or len(w.trees) == 0:
        return np.zeros((0, 3), np.float32)
    step = max(1, math.ceil(len(w.trees) / budget))
    return np.ascontiguousarray(w.trees[::step][:budget])


def _sha(b: bytes) -> str:
    return hashlib.sha384(b).hexdigest()


def _in_box(p: list[float] | tuple[float, float], box: list[float]) -> bool:
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def tile(w: World, tid: str) -> dict[str, Any]:
    i, j = int(tid[1]), int(tid[2])
    if not (tid.startswith("T") and 0 <= i < TILES and 0 <= j < TILES):
        raise KeyError(tid)
    cells = (w.n - 1) // TILES
    r0, c0 = i * cells, j * cells
    sl = (slice(r0, r0 + cells + 1), slice(c0, c0 + cells + 1))
    size = EXTENT_M / TILES
    box = [-EXTENT_M / 2 + j * size, -EXTENT_M / 2 + i * size, -EXTENT_M / 2 + (j + 1) * size, -EXTENT_M / 2 + (i + 1) * size]
    elev = np.ascontiguousarray(w.elevation[sl])
    slope = np.ascontiguousarray(w.slope_deg[sl])
    aspect = np.ascontiguousarray(w.aspect_deg[sl])
    cls = np.ascontiguousarray(w.classes[sl])
    objs = [o for o in w.objects if _in_box((o["x_m"], o["y_m"]), box)]
    roads = [r for r in w.roads if any(_in_box(p, box) for p in r["points"])]
    trees = w.trees[(w.trees[:, 0] >= box[0]) & (w.trees[:, 0] < box[2]) & (w.trees[:, 1] >= box[1]) & (w.trees[:, 1] < box[3])] \
        if len(w.trees) else w.trees
    layers = {"elevation.f32": elev.astype("<f4").tobytes(), "slope.f32": slope.astype("<f4").tobytes(),
              "aspect.f32": aspect.astype("<f4").tobytes(), "classes.u8": cls.astype(np.uint8).tobytes(),
              "objects.json": json.dumps(objs, sort_keys=True).encode(), "roads.json": json.dumps(roads, sort_keys=True).encode(),
              "trees.f32": np.ascontiguousarray(trees).astype("<f4").tobytes()}
    manifest = {"tile_id": tid, "world_id": w.spec["world_id"], "world_revision": w.spec["revision"], "seed": w.spec["seed"],
                "generator_version": GENERATOR_VERSION, "coordinate_system": COORDINATE_SYSTEM, "bbox_m": box,
                "grid": [int(elev.shape[0]), int(elev.shape[1])], "spacing_m": round(w.spacing, 3), "lod": "L2 (full)",
                "layers": {k: {"sha384": _sha(v), "bytes": len(v)} for k, v in layers.items()},
                "counts": {"objects": len(objs), "road_segments": len(roads), "trees": int(len(trees))},
                "elevation_m": {"min": round(float(elev.min()), 1), "max": round(float(elev.max()), 1)},
                "class_histogram": {CLASSES[k]: int(v) for k, v in zip(*np.unique(cls, return_counts=True))},
                "measured_bytes": sum(len(v) for v in layers.values())}
    manifest["tile_sha384"] = _sha(json.dumps(manifest["layers"], sort_keys=True).encode())
    return {"manifest": manifest, "layers": layers, "elevation": elev, "objects": objs, "roads": roads, "classes": cls}


@functools.lru_cache(maxsize=12)
def _manifest_cached(spec_json: str) -> str:
    w = _build_cached(spec_json)
    tiles = [tile(w, f"T{i}{j}")["manifest"] for i in range(TILES) for j in range(TILES)]
    world_layers = {"rivers.json": json.dumps(w.rivers, sort_keys=True).encode(),
                    "settlements.json": json.dumps(w.settlements, sort_keys=True).encode(),
                    "zones.json": json.dumps(w.zones, sort_keys=True).encode(),
                    "clearance.f32": w.clearance.astype("<f4").tobytes()}
    man = {"world_id": w.spec["world_id"], "name": w.spec["name"], "biome": w.spec["biome"],
           "biome_title": BIOMES[w.spec["biome"]]["title"], "revision": w.spec["revision"], "seed": w.spec["seed"],
           "params": w.spec["params"], "spec_hash": w.spec["spec_hash"], "generator": GENERATOR_ID,
           "generator_version": GENERATOR_VERSION, "coordinate_system": COORDINATE_SYSTEM, "extent_m": EXTENT_M,
           "grid": w.n, "spacing_m": round(w.spacing, 3), "classification": "FICTIONAL-PROCEDURAL",
           "notice": "Fictional procedural terrain. Not real geography; no real locations, borders, routes or facilities.",
           "elevation_m": {"min": round(float(w.elevation.min()), 1), "max": round(float(w.elevation.max()), 1)},
           "tiles": [{"tile_id": t["tile_id"], "tile_sha384": t["tile_sha384"], "measured_bytes": t["measured_bytes"],
                      "bbox_m": t["bbox_m"], "counts": t["counts"]} for t in tiles],
           "world_layers": {k: {"sha384": _sha(v), "bytes": len(v)} for k, v in world_layers.items()},
           "counts": {"settlements": len(w.settlements), "objects": len(w.objects), "road_segments": len(w.roads),
                      "rivers": len(w.rivers), "trees_l2": int(len(w.trees)), "high_terrain_zones": len(w.zones["high_terrain"]),
                      "restricted_areas": len(w.zones["restricted_areas"]), "obstacle_notices": len(w.zones["obstacle_notices"])},
           "lod": {k: {"grid": int(lod_grid(w, k).shape[0]), "bytes": int(lod_grid(w, k).nbytes),
                       "tree_instances": int(len(tree_instances(w, k)))} for k in LODS},
           "class_histogram": {CLASSES[k]: int(v) for k, v in zip(*np.unique(w.classes, return_counts=True))}}
    man["measured_bytes"] = sum(t["measured_bytes"] for t in tiles) + sum(v["bytes"] for v in man["world_layers"].values())
    man["world_sha384"] = _sha(json.dumps({"tiles": [t["tile_sha384"] for t in tiles], "world": man["world_layers"]},
                                          sort_keys=True).encode())
    return json.dumps(man)


def manifest(spec: dict[str, Any]) -> dict[str, Any]:
    return json.loads(_manifest_cached(json.dumps(spec, sort_keys=True)))


def reproducibility_check(spec: dict[str, Any]) -> dict[str, Any]:
    """Regenerate the world from its spec without any cache and compare every tile and layer hash."""
    cached = manifest(spec)
    fresh_world = _build(json.loads(json.dumps(spec, sort_keys=True)))
    mismatches = []
    for t in cached["tiles"]:
        fresh = tile(fresh_world, t["tile_id"])["manifest"]
        if fresh["tile_sha384"] != t["tile_sha384"]:
            mismatches.append(t["tile_id"])
    return {"world_id": spec["world_id"], "revision": spec["revision"], "tiles_compared": len(cached["tiles"]),
            "mismatched_tiles": mismatches, "result": "PASS" if not mismatches else "FAIL",
            "world_sha384": cached["world_sha384"], "method": "full regeneration without cache; SHA-384 per tile layer"}
