"""GRAM-1: Generic Research Aircraft Model (fictional, non-operational).

A deliberately simple, documented point-mass model with first-order autopilot loops, ISA
atmosphere and generic subsystem models (engine, fuel, hydraulic, electrical, structural).
It is NOT a model of any real aircraft. Every parameter below is a fictional laboratory
constant chosen for plausible-looking generic behaviour; none is derived from aircraft data.
See documentation/SCIENTIFIC_RESEARCH_METHODOLOGY.md §Simulation model.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

MODEL_ID = "GRAM-1"
MODEL_VERSION = "1.0.0"

G = 9.80665
R_AIR = 287.05287
GAMMA_AIR = 1.4
T0 = 288.15
P0 = 101325.0
RHO0 = 1.225
LAPSE = 0.0065
KT = 0.514444  # m/s per knot
FT = 0.3048

# Fictional airframe constants
EMPTY_MASS_KG = 9000.0
WING_AREA_M2 = 28.0
CD0 = 0.022
K_INDUCED = 0.055
CL_ALPHA = 5.0  # per rad
ALPHA0 = 0.02
THRUST_MAX_PER_ENGINE_N = 40000.0
TSFC = 1.9e-5  # kg / (N s)
IDLE_FF_KG_S = 0.03
BANK_LIMIT_RAD = math.radians(25.0)
VS_LIMIT_MS = 12.0

TURBULENCE_LEVELS = {"none": 0.0, "light": 0.35, "moderate": 0.8, "severe": 1.5}
PRECIPITATION_LEVELS = {"none": 0.0, "light": 1.5, "moderate": 6.0, "heavy": 20.0}  # mm/h nominal

NOMINAL_RANGES: dict[str, tuple[float, float, str]] = {
    # Laboratory reference ranges for GRAM-1 synthetic subsystems (fictional).
    "ENG.N1": (18.0, 102.0, "%"),
    "ENG.EGT": (300.0, 850.0, "degC"),
    "ENG.OILP": (180.0, 450.0, "kPa"),
    "ENG.OILT": (50.0, 125.0, "degC"),
    "ENG.VIB": (0.0, 7.0, "mm/s"),
    "HYD.P": (18.5, 22.5, "MPa"),
    "HYD.QTY": (70.0, 100.0, "%"),
    "ELEC.DCV": (26.5, 29.5, "V"),
    "ELEC.ACV": (108.0, 122.0, "V"),
    "ELEC.GENA": (0.0, 260.0, "A"),
    "ELEC.BATT": (60.0, 100.0, "%"),
    "STRUCT.NZ": (-0.5, 2.5, "g"),
    "STRUCT.STRAIN": (-400.0, 1400.0, "ue"),
    "FUEL.TOTAL": (800.0, 6000.0, "kg"),
    "FUEL.IMBALANCE": (0.0, 300.0, "kg"),
}


def wrap180(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def isa(alt_m: float, temp_offset_c: float = 0.0, qnh_hpa: float = 1013.25) -> dict[str, float]:
    """ISA troposphere/lower stratosphere with sea-level temperature offset and QNH scaling."""
    h = max(-500.0, alt_m)
    p_sl = qnh_hpa * 100.0
    if h <= 11000.0:
        t_std = T0 - LAPSE * h
        p = p_sl * (t_std / T0) ** (G / (LAPSE * R_AIR))
    else:
        t_std = T0 - LAPSE * 11000.0
        p11 = p_sl * (t_std / T0) ** (G / (LAPSE * R_AIR))
        p = p11 * math.exp(-G * (h - 11000.0) / (R_AIR * t_std))
    t = t_std + temp_offset_c
    rho = p / (R_AIR * t)
    a = math.sqrt(GAMMA_AIR * R_AIR * t)
    return {"T": t, "p": p, "rho": rho, "a": a}


def pressure_altitude_m(p_pa: float) -> float:
    return (T0 / LAPSE) * (1.0 - (p_pa / P0) ** (LAPSE * R_AIR / G))


@dataclass
class Condition:
    """A controller-applied synthetic subsystem condition (truth-level change)."""
    id: str
    kind: str
    intensity: float  # 0..1
    start_s: float
    duration_s: float | None
    initiated_by: str

    def active(self, t: float) -> bool:
        return t >= self.start_s and (self.duration_s is None or t < self.start_s + self.duration_s)

    def progress(self, t: float) -> float:
        return max(0.0, t - self.start_s)


SUBSYSTEM_CONDITIONS: dict[str, dict[str, str]] = {
    "ENG2_OIL_PRESSURE_DECLINE": {"subsystem": "engine", "label": "Engine 2 oil pressure decline (synthetic)"},
    "ENG1_EGT_RISE": {"subsystem": "engine", "label": "Engine 1 exhaust-gas temperature rise (synthetic)"},
    "ENG_VIBRATION_INCREASE": {"subsystem": "engine", "label": "Engine 1 vibration increase (synthetic)"},
    "HYD_B_PRESSURE_LOSS": {"subsystem": "hydraulic", "label": "Hydraulic system B pressure loss (synthetic)"},
    "ELEC_GEN2_OFFLINE": {"subsystem": "electrical", "label": "Generator 2 offline (synthetic)"},
    "FUEL_LEAK_L": {"subsystem": "fuel", "label": "Left tank fuel loss not via engine feed (synthetic)"},
    "STRUCT_GAUGE_DRIFT": {"subsystem": "structural", "label": "Wing-root strain gauge drift (synthetic test rig)"},
}


@dataclass
class AircraftState:
    x_m: float = 0.0
    y_m: float = 0.0
    alt_m: float = 1500.0
    tas_ms: float = 130.0
    hdg_deg: float = 90.0
    pitch_deg: float = 2.0
    roll_deg: float = 0.0
    vs_ms: float = 0.0
    throttle: float = 0.55
    speed_int: float = 0.0
    nz_g: float = 1.0
    fuel_kg: dict[str, float] = field(default_factory=lambda: {"L": 1600.0, "C": 1800.0, "R": 1600.0})
    n1: list[float] = field(default_factory=lambda: [80.0, 80.0])
    n2: list[float] = field(default_factory=lambda: [85.0, 85.0])
    egt: list[float] = field(default_factory=lambda: [650.0, 650.0])
    oil_t: list[float] = field(default_factory=lambda: [90.0, 90.0])
    ff_kg_s: list[float] = field(default_factory=lambda: [0.3, 0.3])
    hyd_qty: list[float] = field(default_factory=lambda: [96.0, 95.0])
    batt_soc: float = 98.0
    gust: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])  # roll, pitch, vertical


class GenericAircraftModel:
    """Truth-level simulation of GRAM-1 plus environment and neutral synthetic traffic."""

    def __init__(self, config: dict[str, Any], seed: int):
        self.cfg = config
        self.rng = np.random.default_rng(seed)
        init = config.get("aircraft", {}).get("initial", {})
        self.s = AircraftState()
        self.s.alt_m = float(init.get("altitude_m", 1500.0))
        self.s.hdg_deg = float(init.get("heading_deg", 90.0))
        self.s.x_m = float(init.get("x_m", 0.0))
        self.s.y_m = float(init.get("y_m", 0.0))
        fuel = init.get("fuel_kg") or {"L": 1600.0, "C": 1800.0, "R": 1600.0}
        self.s.fuel_kg = {k: float(fuel[k]) for k in ("L", "C", "R")}
        self.env = dict(config.get("environment", {}))
        atm = isa(self.s.alt_m, self.env.get("temperature_offset_c", 0.0), self.env.get("qnh_hpa", 1013.25))
        ias0 = float(init.get("ias_kt", 250.0)) * KT
        self.s.tas_ms = ias0 / math.sqrt(atm["rho"] / RHO0)
        self.profile = sorted(config.get("flight_profile", []), key=lambda p: p["t_s"])
        # Commanded targets (autopilot selection) override the flight-plan leg while set; None = follow plan.
        self.command: dict[str, float] | None = None
        self.conditions: list[Condition] = []
        self.t = 0.0
        tr = config.get("traffic", {})
        self._init_traffic(int(tr.get("count", 0)), int(tr.get("seed", seed + 7)))
        self.fuel_used_kg = 0.0
        self.fuel_leaked_kg = 0.0
        # Release 1.1: fictional world, weather and laboratory-condition effects (attached by the runtime).
        self.world = None             # world.terrain.World
        self.weather = None           # world.weather.WeatherField
        self.local_wx: dict[str, Any] | None = None
        self.terrain_contact = False
        self.terrain_contacts = 0
        self.ins_rng = np.random.default_rng(seed + 313)   # separate stream: release 1.0 runs stay bit-identical
        self.ins_drift = [0.0, 0.0]
        self.lab: dict[str, Any] = {"gnss_noise_mult": 1.0, "gnss_bias_m": 0.0, "gnss_outage": False, "rf_snr_loss_db": 0.0,
                                    "rf_latency_ms": 0.0, "relay_outage": False, "tiles_unavailable": set(),
                                    "transponder_off": set(), "notice_feed_outage": False}

    # ------------------------------------------------------------------ traffic
    def _init_traffic(self, n: int, seed: int) -> None:
        r = np.random.default_rng(seed)
        self.traffic = []
        for i in range(max(0, min(n, 12))):
            self.traffic.append({
                "id": f"TFC-{i + 1:02d}", "x_m": float(r.uniform(-25000, 25000)), "y_m": float(r.uniform(-25000, 25000)),
                "alt_m": float(r.uniform(900, 6000)), "hdg_deg": float(r.uniform(0, 360)),
                "gs_ms": float(r.uniform(70, 140)), "turn_dps": float(r.choice([0.0, 0.0, 0.6, -0.6])),
                "classification": "NEUTRAL-SYNTHETIC",
            })

    def set_traffic_count(self, n: int) -> None:
        seed = int(self.cfg.get("traffic", {}).get("seed", 7))
        self._init_traffic(n, seed)

    def _step_traffic(self, dt: float) -> None:
        for tf in self.traffic:
            tf["hdg_deg"] = (tf["hdg_deg"] + tf["turn_dps"] * dt) % 360.0
            h = math.radians(tf["hdg_deg"])
            tf["x_m"] += tf["gs_ms"] * math.sin(h) * dt
            tf["y_m"] += tf["gs_ms"] * math.cos(h) * dt
            for k in ("x_m", "y_m"):  # keep neutral traffic in the fictional area
                if tf[k] > 38000:
                    tf[k] -= 76000
                elif tf[k] < -38000:
                    tf[k] += 76000

    # ------------------------------------------------------------------ helpers
    def target(self) -> dict[str, float]:
        cur = self.profile[0] if self.profile else {"altitude_m": self.s.alt_m, "ias_kt": 250, "heading_deg": self.s.hdg_deg}
        for seg in self.profile:
            if seg["t_s"] <= self.t:
                cur = seg
        if self.command:
            return {**cur, **self.command, "mode": "COMMAND"}
        return {**cur, "mode": "FLIGHT_PLAN"}

    def set_command(self, altitude_m: float | None, ias_kt: float | None, heading_deg: float | None) -> dict[str, Any]:
        """Select autopilot targets; omitted values keep the current commanded (or flight-plan) value."""
        base = self.target()
        cmd = {"altitude_m": float(base.get("altitude_m", self.s.alt_m)), "ias_kt": float(base.get("ias_kt", 250.0)),
               "heading_deg": float(base.get("heading_deg", self.s.hdg_deg)) % 360.0}
        if altitude_m is not None:
            cmd["altitude_m"] = float(altitude_m)
        if ias_kt is not None:
            cmd["ias_kt"] = float(ias_kt)
        if heading_deg is not None:
            cmd["heading_deg"] = float(heading_deg) % 360.0
        self.command = cmd
        return self.target()

    def clear_command(self) -> dict[str, Any]:
        self.command = None
        return self.target()

    def cond(self, kind: str) -> Condition | None:
        for c in self.conditions:
            if c.kind == kind and c.active(self.t):
                return c
        return None

    def atmosphere(self) -> dict[str, float]:
        return isa(self.s.alt_m, float(self.env.get("temperature_offset_c", 0.0)), float(self.env.get("qnh_hpa", 1013.25)))

    def mass(self) -> float:
        return EMPTY_MASS_KG + sum(self.s.fuel_kg.values())

    # ------------------------------------------------------------------ step
    def step(self, dt: float) -> None:
        s = self.s
        self.t += dt
        atm = self.atmosphere()
        tgt = self.target()

        # Turbulence: Ornstein-Uhlenbeck gust states scaled by configured severity.
        sev = TURBULENCE_LEVELS.get(str(self.env.get("turbulence", "light")), 0.35)
        if self.weather is not None and self.weather.enabled:
            self.local_wx = self.weather.local(s.x_m, s.y_m, s.alt_m, self.t, atm["T"] - 273.15)
            sev = float(self.local_wx["turbulence"])
        tau = 1.2
        for i, scale in enumerate((2.0, 0.8, 1.6)):
            s.gust[i] += (-s.gust[i] / tau) * dt + sev * scale * math.sqrt(2 * dt / tau) * float(self.rng.normal())

        # Lateral: heading hold via bank command.
        hdg_err = wrap180(float(tgt.get("heading_deg", s.hdg_deg)) - s.hdg_deg)
        phi_cmd = max(-BANK_LIMIT_RAD, min(BANK_LIMIT_RAD, math.radians(hdg_err) * 1.2))
        phi = math.radians(s.roll_deg)
        phi += (phi_cmd - phi) * dt / 1.5
        s.roll_deg = math.degrees(phi) + s.gust[0] * dt * 2.0
        phi = math.radians(s.roll_deg)
        s.hdg_deg = (s.hdg_deg + math.degrees(G * math.tan(phi) / max(s.tas_ms, 40.0)) * dt) % 360.0

        # Vertical: altitude hold via vertical-speed command.
        vs_cmd = max(-VS_LIMIT_MS, min(VS_LIMIT_MS, 0.08 * (float(tgt.get("altitude_m", s.alt_m)) - s.alt_m)))
        s.vs_ms += (vs_cmd - s.vs_ms) * dt / 2.0 + s.gust[2] * dt
        gamma = math.asin(max(-0.3, min(0.3, s.vs_ms / max(s.tas_ms, 40.0))))

        # Longitudinal forces.
        q = 0.5 * atm["rho"] * s.tas_ms ** 2
        n_turn = 1.0 / max(math.cos(phi), 0.2)
        m = self.mass()
        cl = n_turn * m * G / max(q * WING_AREA_M2, 1.0)
        drag = q * WING_AREA_M2 * (CD0 + K_INDUCED * cl * cl)
        ias_target = float(tgt.get("ias_kt", 250.0)) * KT
        tas_target = ias_target / math.sqrt(atm["rho"] / RHO0)
        err = tas_target - s.tas_ms
        s.speed_int = max(-50.0, min(50.0, s.speed_int + err * dt))
        thr_cmd = max(0.05, min(1.0, 0.5 + 0.06 * err + 0.004 * s.speed_int + 0.02 * s.vs_ms))
        s.throttle += (thr_cmd - s.throttle) * dt / 1.0
        tmax = THRUST_MAX_PER_ENGINE_N * (atm["rho"] / RHO0) ** 0.75
        thrusts = []
        for e in range(2):
            avail = 1.0
            thrusts.append(s.throttle * tmax * avail)
        thrust = sum(thrusts)
        s.tas_ms += ((thrust - drag) / m - G * math.sin(gamma)) * dt
        s.tas_ms = max(55.0, s.tas_ms)

        alpha = cl / CL_ALPHA + ALPHA0
        s.pitch_deg = math.degrees(gamma + alpha) + s.gust[1] * 0.4
        s.nz_g = n_turn + s.gust[2] * 0.08

        wind_dir = math.radians(float(self.env.get("wind_dir_deg", 270.0)))
        wind_ms = float(self.env.get("wind_speed_kt", 0.0)) * KT
        h = math.radians(s.hdg_deg)
        s.x_m += (s.tas_ms * math.cos(gamma) * math.sin(h) - wind_ms * math.sin(wind_dir)) * dt
        s.y_m += (s.tas_ms * math.cos(gamma) * math.cos(h) - wind_ms * math.cos(wind_dir)) * dt
        s.alt_m += s.vs_ms * dt
        if self.world is not None:
            te = self.world.elevation_at(s.x_m, s.y_m)
            # Laboratory simplification: the fictional aircraft is held 10 m above the surface and the contact is
            # reported as an explicit simulation event (never hidden). No damage model exists.
            if te is not None and s.alt_m < max(te, 0.0) + 10.0:
                s.alt_m = max(te, 0.0) + 10.0
                s.vs_ms = max(0.0, s.vs_ms)
                if not self.terrain_contact:
                    self.terrain_contacts += 1
                self.terrain_contact = True
            else:
                self.terrain_contact = False
        q_ins = 0.8 * math.sqrt(dt)  # INS horizontal drift: random walk 0.8 m/sqrt(s) per axis (declared)
        self.ins_drift[0] += float(self.ins_rng.normal(0, q_ins))
        self.ins_drift[1] += float(self.ins_rng.normal(0, q_ins))

        self._step_engines(dt, thrusts, atm)
        self._step_fuel(dt)
        self._step_systems(dt)
        self._step_traffic(dt)

    def _step_engines(self, dt: float, thrusts: list[float], atm: dict[str, float]) -> None:
        s = self.s
        oat_c = atm["T"] - 273.15
        for e in range(2):
            n1_t = 20.0 + 80.0 * s.throttle ** 0.6
            n2_t = 55.0 + 45.0 * s.throttle ** 0.5
            s.n1[e] += (n1_t - s.n1[e]) * dt / 2.0
            s.n2[e] += (n2_t - s.n2[e]) * dt / 2.0
            egt_t = 350.0 + 420.0 * s.throttle + 0.8 * oat_c
            c = self.cond("ENG1_EGT_RISE")
            if e == 0 and c:
                egt_t += min(250.0, c.intensity * 3.0 * c.progress(self.t))
            s.egt[e] += (egt_t - s.egt[e]) * dt / 4.0
            s.oil_t[e] += ((70.0 + 40.0 * s.throttle) - s.oil_t[e]) * dt / 30.0
            s.ff_kg_s[e] = max(IDLE_FF_KG_S, TSFC * thrusts[e])

    def engine_truth(self, e: int) -> dict[str, float]:
        s = self.s
        oilp = 150.0 + 250.0 * (s.n2[e] / 100.0)
        c = self.cond("ENG2_OIL_PRESSURE_DECLINE")
        if e == 1 and c:
            oilp -= min(oilp - 40.0, c.intensity * 2.5 * c.progress(self.t))
        vib = 1.5 + 3.0 * s.n1[e] / 100.0
        c = self.cond("ENG_VIBRATION_INCREASE")
        if e == 0 and c:
            vib += min(9.0, c.intensity * 0.08 * c.progress(self.t))
        return {"N1": s.n1[e], "N2": s.n2[e], "EGT": s.egt[e], "OILP": oilp, "OILT": s.oil_t[e], "VIB": vib,
                "FF": s.ff_kg_s[e] * 3600.0}

    def _step_fuel(self, dt: float) -> None:
        s = self.s
        use = [s.ff_kg_s[0] * dt, s.ff_kg_s[1] * dt]
        for e, tank in ((0, "L"), (1, "R")):
            if s.fuel_kg["C"] > 200.0:
                s.fuel_kg["C"] = max(0.0, s.fuel_kg["C"] - use[e])
            else:
                s.fuel_kg[tank] = max(0.0, s.fuel_kg[tank] - use[e])
        self.fuel_used_kg += sum(use)
        c = self.cond("FUEL_LEAK_L")
        if c:
            leak = c.intensity * 0.6 * dt
            leak = min(leak, s.fuel_kg["L"])
            s.fuel_kg["L"] -= leak
            self.fuel_leaked_kg += leak

    def _step_systems(self, dt: float) -> None:
        s = self.s
        c = self.cond("HYD_B_PRESSURE_LOSS")
        if c:
            s.hyd_qty[1] = max(20.0, s.hyd_qty[1] - c.intensity * 0.15 * dt)
        gen2 = self.cond("ELEC_GEN2_OFFLINE") is None
        if not gen2:
            pass
        load_total = 160.0 + 20.0 * s.throttle
        if not gen2 and load_total > 250.0:
            s.batt_soc = max(0.0, s.batt_soc - 0.02 * dt)

    def hydraulic_truth(self) -> dict[str, float]:
        s = self.s
        pa = 20.7 + 0.15 * math.sin(self.t * 0.7)
        pb = 20.6 + 0.15 * math.sin(self.t * 0.9 + 1.0)
        c = self.cond("HYD_B_PRESSURE_LOSS")
        if c:
            pb = max(4.0, pb - c.intensity * 0.25 * c.progress(self.t))
        return {"A.P": pa, "B.P": pb, "A.QTY": s.hyd_qty[0], "B.QTY": s.hyd_qty[1]}

    def electrical_truth(self) -> dict[str, float]:
        s = self.s
        gen2_on = self.cond("ELEC_GEN2_OFFLINE") is None
        load = 160.0 + 20.0 * s.throttle
        g1 = load / 2.0 if gen2_on else load
        g2 = load / 2.0 if gen2_on else 0.0
        dcv = 28.0 if gen2_on else 27.6
        return {"DCV": dcv, "ACV": 115.0, "GEN1A": g1, "GEN2A": g2, "BATT": s.batt_soc}

    def structural_truth(self) -> dict[str, float]:
        return {"NZ": self.s.nz_g, "STRAIN": 450.0 * self.s.nz_g}

    def environment_truth(self) -> dict[str, float]:
        atm = self.atmosphere()
        if self.local_wx is not None and self.weather is not None and self.weather.enabled:
            return {"OAT": atm["T"] - 273.15, "PS": atm["p"] / 100.0, "VIS": float(self.local_wx["visibility_km"]),
                    "PRECIP": float(self.local_wx["precip_mmh"])}
        return {"OAT": atm["T"] - 273.15, "PS": atm["p"] / 100.0,
                "VIS": float(self.env.get("visibility_km", 20.0)),
                "PRECIP": PRECIPITATION_LEVELS.get(str(self.env.get("precipitation", "none")), 0.0)}

    # ------------------------------------------------------------------ release 1.1 truth getters
    def terrain_below_m(self) -> float | None:
        return None if self.world is None else self.world.elevation_at(self.s.x_m, self.s.y_m)

    def nav_truth(self) -> dict[str, float]:
        """True position (the reference). GNSS bias/extra noise and INS drift are sensor errors added by the sampler."""
        s = self.s
        return {"GNSS_X": s.x_m, "GNSS_Y": s.y_m, "GNSS_ALT": s.alt_m, "INS_X": s.x_m, "INS_Y": s.y_m}

    def radio_altitude_ft(self) -> float | None:
        te = self.terrain_below_m()
        return None if te is None else (self.s.alt_m - max(te, 0.0)) / FT

    def link_truth(self) -> dict[str, float]:
        pr = float(self.local_wx["precip_mmh"]) if self.local_wx else PRECIPITATION_LEVELS.get(str(self.env.get("precipitation", "none")), 0.0)
        return {"SNR": 24.0 - 0.15 * pr - float(self.lab.get("rf_snr_loss_db", 0.0)),
                "LAT": 35.0 + float(self.lab.get("rf_latency_ms", 0.0))}

    def air_data_truth(self) -> dict[str, float]:
        s = self.s
        atm = self.atmosphere()
        ias = s.tas_ms * math.sqrt(atm["rho"] / RHO0)
        return {"IAS_KT": ias / KT, "TAS_KT": s.tas_ms / KT, "ALT_FT": s.alt_m / FT, "VS_FPM": s.vs_ms / FT * 60.0,
                "MACH": s.tas_ms / atm["a"], "PITCH": s.pitch_deg, "ROLL": s.roll_deg, "HDG": s.hdg_deg % 360.0}

    def truth_snapshot(self) -> dict[str, Any]:
        s = self.s
        return {
            "t": round(self.t, 3), "position": {"x_m": s.x_m, "y_m": s.y_m, "alt_m": s.alt_m},
            "air_data": self.air_data_truth(), "engines": [self.engine_truth(0), self.engine_truth(1)],
            "fuel": {"tanks_kg": dict(s.fuel_kg), "total_kg": sum(s.fuel_kg.values()), "used_kg": self.fuel_used_kg,
                     "leaked_kg": self.fuel_leaked_kg},
            "hydraulic": self.hydraulic_truth(), "electrical": self.electrical_truth(),
            "structural": self.structural_truth(), "environment": self.environment_truth(),
            "throttle": s.throttle, "target": self.target(),
            "conditions": [{"id": c.id, "kind": c.kind, "intensity": c.intensity, "start_s": c.start_s,
                            "duration_s": c.duration_s, "active": c.active(self.t),
                            "label": SUBSYSTEM_CONDITIONS.get(c.kind, {}).get("label", c.kind)} for c in self.conditions],
        }
