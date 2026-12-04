"""Deterministic fictional terrain height fields (value-noise fBm). Not real geography."""
from __future__ import annotations

import functools
import hashlib

import numpy as np

TERRAINS = {
    "FT-HIGHLANDS-01": {"name": "Fictional Highlands 01", "base_m": 250.0, "relief_m": 1400.0, "octaves": 6, "water_level_m": 0.0},
    "FT-COASTAL-02": {"name": "Fictional Coastal Plain 02", "base_m": -60.0, "relief_m": 520.0, "octaves": 5, "water_level_m": 0.0},
    "FT-PLAINS-03": {"name": "Fictional Plains 03", "base_m": 80.0, "relief_m": 260.0, "octaves": 4, "water_level_m": -999.0},
}
EXTENT_M = 80000.0  # square area centred on origin
GRID = 193


def _seed(tid: str) -> int:
    return int(hashlib.sha256(tid.encode()).hexdigest()[:8], 16)


@functools.lru_cache(maxsize=8)
def heightmap(tid: str) -> np.ndarray:
    cfg = TERRAINS[tid]
    rng = np.random.default_rng(_seed(tid))
    h = np.zeros((GRID, GRID), dtype=np.float64)
    amp, total = 1.0, 0.0
    for o in range(cfg["octaves"]):
        cells = 3 * (2 ** o) + 1
        base = rng.random((cells, cells))
        xs = np.linspace(0, cells - 1, GRID)
        x0 = np.floor(xs).astype(int).clip(0, cells - 2)
        fx = xs - x0
        fx = fx * fx * (3 - 2 * fx)
        a = base[np.ix_(x0, x0)]
        b = base[np.ix_(x0, x0 + 1)]
        c = base[np.ix_(x0 + 1, x0)]
        d = base[np.ix_(x0 + 1, x0 + 1)]
        fxx = fx[None, :]
        fyy = fx[:, None]
        layer = a * (1 - fxx) * (1 - fyy) + b * fxx * (1 - fyy) + c * (1 - fxx) * fyy + d * fxx * fyy
        h += amp * layer
        total += amp
        amp *= 0.5
    h /= total
    h = (h - h.min()) / (h.max() - h.min())
    return cfg["base_m"] + cfg["relief_m"] * h ** 1.6


def describe(tid: str) -> dict:
    hm = heightmap(tid)
    return {"id": tid, **TERRAINS[tid], "extent_m": EXTENT_M, "grid": GRID,
            "min_m": float(hm.min()), "max_m": float(hm.max()),
            "sha256": hashlib.sha256(hm.astype(np.float32).tobytes()).hexdigest(),
            "classification": "FICTIONAL-SYNTHETIC"}
