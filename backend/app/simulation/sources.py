"""Registered synthetic laboratory sources for the GRAM-1 runtime.

Each source samples a truth quantity from the generic model (or from the host computer for
`CMP.*`, or from a benign laboratory fixture for `LAB-*`) and adds documented Gaussian noise.
All observations are SYNTHETIC except CMP.* which are MEASURED from the host machine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .model import GenericAircraftModel


@dataclass
class SourceDef:
    id: str
    display_name: str
    family: str
    subsystem: str
    node: str
    rate_hz: float
    unit: str
    sigma: float
    plausible: tuple[float, float]
    getter: Callable[[GenericAircraftModel], float] | None
    source_type: str = "synthetic"
    representation: str = "scalar-record"
    redundancy_group: str | None = None
    conflict_tolerance: float | None = None
    critical: bool = False
    nominal_key: str | None = None
    calibration_reference: str = "CAL-LAB-2026-001"
    payload_bytes: int = 32
    description: str = ""
    coordinate_frame: str = "none"
    extra: dict[str, Any] = field(default_factory=dict)
    # Release 1.1: availability(model) -> None (available), "NOT_APPLICABLE:<reason>" (no sample is scheduled, e.g. radio
    # altimeter above its range) or "SUPPRESSED:<reason>" (a sample is due but not delivered, e.g. relay outage -> MISSING).
    availability: Callable[[GenericAircraftModel], str | None] | None = None

    @property
    def period_s(self) -> float:
        return 1.0 / self.rate_hz

    @property
    def freshness_s(self) -> float:
        """Approved freshness criterion: three nominal sample periods, minimum 0.5 s."""
        return max(0.5, 3.0 / self.rate_hz)


def _eng(e: int, k: str) -> Callable[[GenericAircraftModel], float]:
    return lambda m: m.engine_truth(e)[k]


def _ad(k: str) -> Callable[[GenericAircraftModel], float]:
    return lambda m: m.air_data_truth()[k]


SOURCES: list[SourceDef] = []


def _add(*a, **k) -> None:
    SOURCES.append(SourceDef(*a, **k))


# Air data computers (redundant pair)
for i in (1, 2):
    _add(f"ADC-{i}.IAS", f"Air data computer {i} — indicated airspeed", "air-data", "flight", f"NODE-ADC{i}", 10, "kt", 0.8,
         (0, 700), _ad("IAS_KT"), redundancy_group="IAS", conflict_tolerance=8.0, critical=True, coordinate_frame="body",
         description="Synthetic indicated airspeed derived from GRAM-1 TAS and ISA density (EAS approximation).")
    _add(f"ADC-{i}.ALT", f"Air data computer {i} — pressure altitude", "air-data", "flight", f"NODE-ADC{i}", 10, "ft", 8.0,
         (-1500, 60000), _ad("ALT_FT"), redundancy_group="ALT", conflict_tolerance=120.0, critical=True,
         description="Synthetic altitude (QNH-referenced ISA model).")
    _add(f"ADC-{i}.VS", f"Air data computer {i} — vertical speed", "air-data", "flight", f"NODE-ADC{i}", 10, "ft/min", 35.0,
         (-20000, 20000), _ad("VS_FPM"), redundancy_group="VS", conflict_tolerance=600.0,
         description="Synthetic vertical speed.")
_add("ADC-1.MACH", "Air data computer 1 — Mach", "air-data", "flight", "NODE-ADC1", 5, "Mach", 0.002, (0, 3.0), _ad("MACH"),
     description="Synthetic Mach number = TAS / local speed of sound (ISA).")
# Attitude/heading reference (redundant pair)
for i in (1, 2):
    _add(f"AHRS-{i}.PITCH", f"Attitude reference {i} — pitch", "attitude", "flight", f"NODE-AHRS{i}", 10, "deg", 0.1,
         (-90, 90), _ad("PITCH"), redundancy_group="PITCH", conflict_tolerance=3.0, critical=True, coordinate_frame="body-NED")
    _add(f"AHRS-{i}.ROLL", f"Attitude reference {i} — roll", "attitude", "flight", f"NODE-AHRS{i}", 10, "deg", 0.1,
         (-180, 180), _ad("ROLL"), redundancy_group="ROLL", conflict_tolerance=3.0, critical=True, coordinate_frame="body-NED")
    _add(f"AHRS-{i}.HDG", f"Attitude reference {i} — heading", "attitude", "flight", f"NODE-AHRS{i}", 10, "deg", 0.3,
         (0, 360), _ad("HDG"), redundancy_group="HDG", conflict_tolerance=5.0, critical=True, coordinate_frame="body-NED",
         extra={"circular": True})
# Engines
for e in (0, 1):
    n = e + 1
    _add(f"ENG-{n}.N1", f"Engine {n} — fan speed N1", "engine", "engine", f"NODE-ENG{n}", 2, "%", 0.3, (0, 120), _eng(e, "N1"),
         nominal_key="ENG.N1", critical=True)
    _add(f"ENG-{n}.EGT", f"Engine {n} — exhaust gas temperature", "engine", "engine", f"NODE-ENG{n}", 2, "degC", 3.0, (-60, 1200),
         _eng(e, "EGT"), nominal_key="ENG.EGT")
    _add(f"ENG-{n}.OILP", f"Engine {n} — oil pressure", "engine", "engine", f"NODE-ENG{n}", 2, "kPa", 3.0, (0, 800),
         _eng(e, "OILP"), nominal_key="ENG.OILP", critical=True)
    _add(f"ENG-{n}.OILT", f"Engine {n} — oil temperature", "engine", "engine", f"NODE-ENG{n}", 1, "degC", 0.8, (-60, 200),
         _eng(e, "OILT"), nominal_key="ENG.OILT")
    _add(f"ENG-{n}.VIB", f"Engine {n} — vibration velocity", "engine", "engine", f"NODE-ENG{n}", 2, "mm/s", 0.15, (0, 50),
         _eng(e, "VIB"), nominal_key="ENG.VIB")
    _add(f"FUEL-{n}.FF", f"Engine {n} — fuel flow", "fuel", "fuel", "NODE-FUEL", 2, "kg/h", 8.0, (0, 6000), _eng(e, "FF"))
for t in ("L", "C", "R"):
    _add(f"FUEL-{t}.QTY", f"Fuel tank {t} — quantity", "fuel", "fuel", "NODE-FUEL", 1, "kg", 4.0, (-50, 4000),
         (lambda tank: (lambda m: m.s.fuel_kg[tank]))(t), critical=True)
# Hydraulics (dual transducers per system)
for sysn in ("A", "B"):
    for p in (1, 2):
        _add(f"HYD-{sysn}.P{p}", f"Hydraulic system {sysn} — pressure transducer {p}", "hydraulic", "hydraulic", "NODE-HYD", 5,
             "MPa", 0.08, (0, 40), (lambda k: (lambda m: m.hydraulic_truth()[k]))(f"{sysn}.P"), redundancy_group=f"HYD-{sysn}.P",
             conflict_tolerance=1.5, critical=True, nominal_key="HYD.P")
    _add(f"HYD-{sysn}.QTY", f"Hydraulic system {sysn} — reservoir quantity", "hydraulic", "hydraulic", "NODE-HYD", 1, "%", 0.4,
         (0, 110), (lambda k: (lambda m: m.hydraulic_truth()[k]))(f"{sysn}.QTY"), nominal_key="HYD.QTY")
# Electrical
for k, name, unit, sig, rng, nk in (("DCV", "DC bus voltage", "V", 0.05, (0, 40), "ELEC.DCV"),
                                     ("ACV", "AC bus voltage", "V", 0.3, (0, 150), "ELEC.ACV"),
                                     ("GEN1A", "Generator 1 load current", "A", 1.5, (0, 400), "ELEC.GENA"),
                                     ("GEN2A", "Generator 2 load current", "A", 1.5, (0, 400), "ELEC.GENA"),
                                     ("BATT", "Battery state of charge", "%", 0.2, (0, 100), "ELEC.BATT")):
    _add(f"ELEC.{k}", name, "electrical", "electrical", "NODE-ELEC", 2, unit, sig, rng,
         (lambda kk: (lambda m: m.electrical_truth()[kk]))(k), nominal_key=nk, critical=k == "DCV")
# Structural test measurements
_add("STRUCT.NZ", "Normal load factor", "structural", "structural", "NODE-STRUCT", 10, "g", 0.01, (-6, 10),
     lambda m: m.structural_truth()["NZ"], nominal_key="STRUCT.NZ")
_add("STRUCT.STRAIN", "Wing-root strain gauge (test rig)", "structural", "structural", "NODE-STRUCT", 5, "ue", 6.0,
     (-3000, 5000), lambda m: m.structural_truth()["STRAIN"], nominal_key="STRUCT.STRAIN",
     description="Structural-health TEST measurement from a fictional strain-gauge model; not an airframe load measurement.")
# Environment
for k, name, unit, sig, rng, rate in (("OAT", "Outside air temperature", "degC", 0.3, (-90, 60), 1),
                                       ("PS", "Static pressure", "hPa", 0.3, (100, 1100), 1),
                                       ("VIS", "Visibility (synthetic sensor)", "km", 0.3, (0, 100), 0.5),
                                       ("PRECIP", "Precipitation rate", "mm/h", 0.2, (0, 200), 0.5)):
    _add(f"ENV.{k}", name, "environment", "environment", "NODE-ENV", rate, unit, sig, rng,
         (lambda kk: (lambda m: m.environment_truth()[kk]))(k))
# ---------------------------------------------------------------- release 1.1 generic sources (fictional, abstract)
def _gnss_avail(m: GenericAircraftModel) -> str | None:
    return "SUPPRESSED:GNSS outage (laboratory condition)" if m.lab.get("gnss_outage") else None


def _ralt_avail(m: GenericAircraftModel) -> str | None:
    h = m.radio_altitude_ft()
    if h is None:
        return "NOT_APPLICABLE:no terrain surface (outside the fictional world)"
    return "NOT_APPLICABLE:above 2500 ft radio-altimeter range" if h > 2500.0 else None


def _relay_avail(m: GenericAircraftModel) -> str | None:
    return "SUPPRESSED:fictional weather relay outage (laboratory condition)" if m.lab.get("relay_outage") else None


for k, sig, name in (("X", 4.0, "east position"), ("Y", 4.0, "north position"), ("ALT", 6.0, "altitude")):
    _add(f"NAV-GNSS.{k}", f"Generic satellite navigation receiver — {name}", "navigation", "navigation", "NODE-NAV", 5, "m", sig,
         (-60000, 60000) if k != "ALT" else (-1000, 20000), (lambda kk: (lambda m: m.nav_truth()[f"GNSS_{kk}"]))(k),
         coordinate_frame="FICT-LTP-ENU", availability=_gnss_avail,
         description="Abstract GNSS position in the fictional local frame (no constellation, no signal model). Noise N(0, sigma); "
                     "laboratory conditions can add noise, bias or an outage.")
for k, name in (("X", "east position"), ("Y", "north position")):
    _add(f"NAV-INS.{k}", f"Generic inertial navigation — {name}", "navigation", "navigation", "NODE-NAV", 10, "m", 1.0,
         (-60000, 60000), (lambda kk: (lambda m: m.nav_truth()[f"INS_{kk}"]))(k), coordinate_frame="FICT-LTP-ENU",
         extra={"noise_model": "random_walk", "drift_m_per_sqrt_s": 0.8},
         description="Abstract inertial position: truth + random-walk drift (0.8 m/sqrt(s) per axis) + N(0, 1 m).")
_add("RALT", "Generic radio altimeter — height above terrain", "navigation", "flight", "NODE-RALT", 10, "ft", 5.0, (-50, 2600),
     lambda m: m.radio_altitude_ft() or 0.0, availability=_ralt_avail, critical=False,
     description="Abstract height above the fictional terrain surface, 0-2500 ft; NOT_APPLICABLE above range.")
_add("RF-1.SNR", "Generic laboratory data link — signal-to-noise ratio", "rf", "communications", "NODE-RF", 2, "dB", 0.8, (-20, 60),
     lambda m: m.link_truth()["SNR"], description="Abstract link quality (no waveform or content). Rain fade 0.15 dB per mm/h.")
_add("RF-1.LAT", "Generic laboratory data link — one-way latency", "rf", "communications", "NODE-RF", 2, "ms", 3.0, (0, 5000),
     lambda m: m.link_truth()["LAT"], description="Abstract link latency; laboratory conditions add delay.")
_add("GND-WX.QNH", "Fictional weather relay FT-WX-RELAY-01 — QNH broadcast", "environment", "ground-services", "NODE-GND", 0.5, "hPa",
     0.1, (900, 1100), lambda m: float(m.env.get("qnh_hpa", 1013.25)), availability=_relay_avail,
     description="QNH broadcast by the fictional civil weather relay; MISSING during a relay outage condition.")

# Host computer (MEASURED, not synthetic)
_add("CMP.CPU", "Host CPU utilisation", "computing", "computing", "NODE-COMPUTE", 1, "%", 0.0, (0, 100), None,
     source_type="measured-host", description="Measured with psutil from the machine running PRISM-LAB.")
_add("CMP.MEM", "Runtime process resident memory", "computing", "computing", "NODE-COMPUTE", 1, "MB", 0.0, (0, 1e6), None,
     source_type="measured-host")
_add("CMP.TICK", "Simulation tick compute time", "computing", "computing", "NODE-COMPUTE", 1, "ms", 0.0, (0, 1e5), None,
     source_type="measured-host")
# Benign laboratory fixtures (handbook §80)
_add("LAB-TEMP-01", "Laboratory temperature reference A", "lab-fixture", "laboratory", "NODE-LAB", 1, "degC", 0.2, (-40, 80),
     None, payload_bytes=32, redundancy_group="LAB-TEMP", conflict_tolerance=2.0,
     description="Benign environmental fixture: static laboratory object at 22.0 degC reference, sensor A (sigma 0.2).")
_add("LAB-TEMP-02", "Laboratory temperature reference B", "lab-fixture", "laboratory", "NODE-LAB", 1, "degC", 0.4, (-40, 80),
     None, payload_bytes=32, redundancy_group="LAB-TEMP", conflict_tolerance=2.0,
     description="Second independent sensor on the same static object (sigma 0.4).")
_add("LAB-PRESS", "Laboratory equipment pressure", "lab-fixture", "laboratory", "NODE-LAB", 5, "kPa", 0.5, (0, 1000), None,
     payload_bytes=32)
_add("LAB-HEALTH", "Generic equipment status word", "lab-fixture", "laboratory", "NODE-LAB", 2, "code", 0.0, (0, 65535), None,
     payload_bytes=64, representation="status-record")
_add("LAB-VIB", "Abstract bench vibration block", "lab-fixture", "laboratory", "NODE-LAB", 10, "mm/s", 0.0, (0, 100), None,
     payload_bytes=512, representation="vector-block", description="128 float32 samples per block (512 B).")
_add("LAB-IMG", "Fictional 64x64 grayscale calibration image", "lab-fixture", "laboratory", "NODE-LAB", 2, "DN", 0.0,
     (0, 255), None, payload_bytes=4096, representation="image",
     description="Procedural calibration target (checkerboard + gradient + noise). Not imagery of any real scene.")
_add("LAB-EVENT", "Fixed test-event record", "lab-fixture", "laboratory", "NODE-LAB", 1, "event", 0.0, (0, 1e9), None,
     payload_bytes=128, representation="event")
_add("LAB-SCALAR", "Abstract repeated scalar measurement", "lab-fixture", "laboratory", "NODE-LAB", 10, "1", 0.05, (-100, 100),
     None, payload_bytes=32)

SOURCE_INDEX: dict[str, SourceDef] = {s.id: s for s in SOURCES}
NODES = sorted({s.node for s in SOURCES})
REDUNDANCY_GROUPS: dict[str, list[str]] = {}
for _s in SOURCES:
    if _s.redundancy_group:
        REDUNDANCY_GROUPS.setdefault(_s.redundancy_group, []).append(_s.id)


class FixtureGenerator:
    """Deterministic benign fixture values for LAB-* sources."""

    def __init__(self, seed: int):
        self.rng = np.random.default_rng(seed + 991)
        self.event_counter = 0

    def value(self, sid: str, t: float) -> Any:
        r = self.rng
        if sid == "LAB-TEMP-01":
            return 22.0 + float(r.normal(0, 0.2))
        if sid == "LAB-TEMP-02":
            return 22.0 + float(r.normal(0, 0.4))
        if sid == "LAB-PRESS":
            return 101.3 + 0.8 * math.sin(t / 30.0) + float(r.normal(0, 0.5))
        if sid == "LAB-HEALTH":
            return int(0x0100 | (int(t) % 8))
        if sid == "LAB-SCALAR":
            return 5.0 + float(r.normal(0, 0.05))
        if sid == "LAB-EVENT":
            self.event_counter += 1
            return self.event_counter
        if sid == "LAB-VIB":
            x = np.linspace(0, 2 * math.pi * 4, 128, dtype=np.float32)
            blk = (1.2 * np.sin(x + t) + r.normal(0, 0.1, 128)).astype(np.float32)
            return blk
        if sid == "LAB-IMG":
            yy, xx = np.mgrid[0:64, 0:64]
            board = (((xx // 8) + (yy // 8)) % 2) * 120
            grad = (xx * 2).astype(np.int32)
            noise = r.integers(0, 12, (64, 64))
            img = np.clip(board + grad + noise + int(t) % 16, 0, 255).astype(np.uint8)
            return img
        raise KeyError(sid)
