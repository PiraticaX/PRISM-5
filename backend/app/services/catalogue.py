"""Sensor catalogue: 35 provisional MSDF categories (reference inventory) + registered laboratory sources.

The MSDF technical proposal (§4) that defines the original 35 categories was NOT supplied with this
handover; only the group counts (10 / 17 / 8) and the avionics-bus caveat are known from the FDD.
Category display names below are therefore generic reconstructions and are flagged as such.
No category is claimed to exist on any aircraft.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import DataSource
from ..simulation.sources import SOURCES

RECON = "Category name reconstructed from FDD group counts; original MSDF §4 inventory not supplied."
REF_ONLY = "Reference only"
REQ_AUTH = "Requires authorised aircraft-specific information"
SYNTH = "Generic synthetic representation available"
PLANNED = "Planned"
UNSUP = "Unsupported"
LAB_VALID = "Laboratory validated"

CATEGORIES = [
    # (id, name, group, status, linked runtime sources, note)
    ("MSDF-HB-01", "Electro-optical imaging", "high-bandwidth/signal", PLANNED, ["LAB-IMG"], "Generic 64x64 calibration images only (LAB-IMG)."),
    ("MSDF-HB-02", "Infrared imaging", "high-bandwidth/signal", REQ_AUTH, [], "No generator; excluded pending authorisation."),
    ("MSDF-HB-03", "Radar (primary sensing)", "high-bandwidth/signal", REF_ONLY, [], "Excluded: no radar signal or track generation (handbook §80)."),
    ("MSDF-HB-04", "Synthetic-aperture imaging", "high-bandwidth/signal", REF_ONLY, [], "Excluded: no SAR generation."),
    ("MSDF-HB-05", "Passive RF spectrum monitoring", "high-bandwidth/signal", REF_ONLY, [], "Excluded: no RF / EW datasets."),
    ("MSDF-HB-06", "Electronic-support receivers", "high-bandwidth/signal", REF_ONLY, [], "Excluded: no EW datasets."),
    ("MSDF-HB-07", "Infrared search sensors", "high-bandwidth/signal", REF_ONLY, [], "Excluded: no IRST generation."),
    ("MSDF-HB-08", "Cockpit / mission video recording", "high-bandwidth/signal", PLANNED, [], "Generic recording format only; not implemented."),
    ("MSDF-HB-09", "Acoustic / vibration high-rate", "high-bandwidth/signal", SYNTH, ["LAB-VIB"], "Abstract bench vibration blocks."),
    ("MSDF-HB-10", "Laser ranging", "high-bandwidth/signal", UNSUP, [], "Not supported in laboratory scope."),
    ("MSDF-NV-01", "Satellite navigation receiver", "navigation/warning/identification", SYNTH, ["NAV-GNSS.X", "NAV-GNSS.Y", "NAV-GNSS.ALT"],
     "Release 1.1: generic GNSS position in the fictional frame (sigma 4 m), with bounded laboratory degradation and outage."),
    ("MSDF-NV-02", "Inertial navigation", "navigation/warning/identification", SYNTH, ["AHRS-1.PITCH", "AHRS-2.PITCH", "NAV-INS.X", "NAV-INS.Y"],
     "Generic attitude (AHRS-*) and, from release 1.1, INS position with declared random-walk drift."),
    ("MSDF-NV-03", "Air data", "navigation/warning/identification", SYNTH, ["ADC-1.IAS", "ADC-2.IAS", "ADC-1.ALT", "ADC-2.ALT"], "Generic ISA air data (ADC-*)."),
    ("MSDF-NV-04", "Attitude and heading reference", "navigation/warning/identification", SYNTH, ["AHRS-1.HDG", "AHRS-2.HDG"], "Generic AHRS."),
    ("MSDF-NV-05", "Radio altimeter", "navigation/warning/identification", SYNTH, ["RALT"],
     "Release 1.1: generic radio height over fictional terrain; NOT_APPLICABLE above 2500 ft."),
    ("MSDF-NV-06", "Terrain awareness", "navigation/warning/identification", SYNTH, ["NAV-GNSS.X", "NAV-INS.X", "ADC-1.ALT", "RALT"],
     "Release 1.1: laboratory terrain-clearance research product over fictional procedural terrain (derived; not a certified "
     "terrain-awareness function)."),
    ("MSDF-NV-07", "Traffic / collision-avoidance surveillance", "navigation/warning/identification", SYNTH, [],
     "Release 1.1: abstract sensing and tracking of neutral synthetic civil traffic only (cooperative reports, range-bearing, "
     "visual contact); no identification, intent or classification. Not a certified collision-avoidance function."),
    ("MSDF-NV-08", "Weather radar", "navigation/warning/identification", REF_ONLY, [], "Environment configured directly; no radar."),
    ("MSDF-NV-09", "Automatic dependent surveillance", "navigation/warning/identification", REF_ONLY, [], "Not implemented."),
    ("MSDF-NV-10", "Identification (IFF)", "navigation/warning/identification", REF_ONLY, [], "Excluded from laboratory scope."),
    ("MSDF-NV-11", "Radio navigation aids", "navigation/warning/identification", UNSUP, [], "Not supported."),
    ("MSDF-NV-12", "Magnetic heading sensor", "navigation/warning/identification", PLANNED, [], "Not implemented."),
    ("MSDF-NV-13", "Angle of attack / sideslip", "navigation/warning/identification", PLANNED, [], "Model computes alpha internally; not exposed as a source."),
    ("MSDF-NV-14", "Threat / missile warning receivers", "navigation/warning/identification", REF_ONLY, [],
     "Excluded: no weapon-warning datasets will be generated (master instructions §17)."),
    ("MSDF-NV-15", "Tactical datalink", "navigation/warning/identification", REF_ONLY, [], "Excluded: no operational fleet communication."),
    ("MSDF-NV-16", "Time reference", "navigation/warning/identification", SYNTH, ["CMP.TICK"], "Simulation clock + measured host timing."),
    ("MSDF-NV-17", "Ice detection", "navigation/warning/identification", PLANNED, [], "Not implemented."),
    ("MSDF-HC-01", "Engine monitoring", "health/control/supporting", SYNTH, ["ENG-1.N1", "ENG-1.EGT", "ENG-1.OILP", "ENG-2.OILP"], "Generic engine model."),
    ("MSDF-HC-02", "Fuel quantity and flow", "health/control/supporting", SYNTH, ["FUEL-L.QTY", "FUEL-C.QTY", "FUEL-R.QTY", "FUEL-1.FF"], "Generic 3-tank model."),
    ("MSDF-HC-03", "Hydraulic system", "health/control/supporting", SYNTH, ["HYD-A.P1", "HYD-A.P2", "HYD-B.P1", "HYD-B.P2"], "Dual transducers per system."),
    ("MSDF-HC-04", "Electrical power", "health/control/supporting", SYNTH, ["ELEC.DCV", "ELEC.GEN1A", "ELEC.GEN2A"], "Generic two-generator model."),
    ("MSDF-HC-05", "Structural health / strain", "health/control/supporting", SYNTH, ["STRUCT.STRAIN", "STRUCT.NZ"], "Test-rig strain model only."),
    ("MSDF-HC-06", "Environmental control (cabin)", "health/control/supporting", PLANNED, [], "Not implemented."),
    ("MSDF-HC-07", "Flight-control actuators", "health/control/supporting", REQ_AUTH, [], "No control-system integration."),
    ("MSDF-HC-08", "Avionics bus monitoring", "health/control/supporting", REQ_AUTH, [], "Pending authority confirmation (FDD §20)."),
]
assert len(CATEGORIES) == 35


RELEASE_1_1_UPDATED = {"MSDF-NV-01", "MSDF-NV-02", "MSDF-NV-05", "MSDF-NV-06", "MSDF-NV-07"}


def seed(db: Session) -> None:
    for cid, name, group, status, linked, note in CATEGORIES:
        ex = db.get(DataSource, cid)
        if ex is not None and cid in RELEASE_1_1_UPDATED and ex.implementation_status != status:   # release 1.1 status change
            ex.implementation_status, ex.availability = status, "available" if linked else "unavailable"
            ex.integration_status = "mocked" if status == SYNTH else ex.integration_status
            ex.description = f"Provisional MSDF inventory category. {note}"
            ex.validation_evidence = [{"linked_sources": linked}]
        if ex is not None:
            continue
        db.add(DataSource(id=cid, display_name=name, family="msdf-category", category_group=group,
                          description=f"Provisional MSDF inventory category. {note}", representation="category",
                          schema_version="n/a", units="n/a", source_type="reference-category", implementation_status=status,
                          availability="available" if linked else "unavailable", timestamp_quality="n/a",
                          calibration_reference=None, dataset_reference=None, recording_policy="n/a",
                          integration_status={SYNTH: "mocked", PLANNED: "planned", REF_ONLY: "unsupported", REQ_AUTH: "unsupported",
                                              UNSUP: "unsupported", LAB_VALID: "validated"}[status],
                          sample_rate_hz=None, source_rate_reference="Not supplied (MSDF §4 not provided).",
                          documentation="documentation/SYNTHETIC_DATA_SPECIFICATION.md#catalogue",
                          validation_evidence=[{"linked_sources": linked}], limitations=RECON))
    for s in SOURCES:
        if db.get(DataSource, s.id):
            continue
        db.add(DataSource(id=s.id, display_name=s.display_name, family=s.family, category_group="laboratory-source",
                          description=s.description or f"Synthetic GRAM-1 {s.display_name.lower()} (noise sigma {s.sigma} {s.unit}).",
                          representation=s.representation, schema_version="1.0", units=s.unit,
                          source_type="measured (host)" if s.source_type == "measured-host" else "synthetic",
                          implementation_status=LAB_VALID if s.id.startswith(("ADC", "AHRS", "HYD", "LAB-TEMP")) else SYNTH,
                          availability="available", timestamp_quality="simulation clock, 0.1 ms resolution",
                          calibration_reference=s.calibration_reference, dataset_reference=None,
                          recording_policy="recorded with experiment (unselected-raw-30d)", integration_status="validated"
                          if s.id.startswith(("ADC", "AHRS", "HYD", "LAB-TEMP")) else "mocked",
                          sample_rate_hz=s.rate_hz, source_rate_reference=None, node_id=s.node,
                          documentation="documentation/SYNTHETIC_DATA_SPECIFICATION.md#runtime-sources",
                          validation_evidence=[{"tests": ["tests/test_simulation.py", "tests/test_quality.py"]}],
                          limitations="SYNTHETIC observation of the fictional GRAM-1 model." if s.source_type != "measured-host"
                          else "Measured on the host machine; depends on hardware and workload."))
    db.commit()
