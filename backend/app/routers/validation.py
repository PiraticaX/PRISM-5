"""Validation Centre: live validation checks plus the recorded automated test-suite results (reports/)."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import Any

import numpy as np
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import REPO_ROOT
from ..db import get_db
from ..deps import Principal, require
from ..models import ValidationResult
from ..research import fusion, navigation, qio
from ..services import startup
from ._common import row

router = APIRouter(prefix="/api/validation", tags=["validation"])
REPORTS = REPO_ROOT / "reports"


def _junit(path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    cases = []
    for s in suites:
        for c in s.iter("testcase"):
            status = "PASS"
            msg = None
            for tag, st in (("failure", "FAIL"), ("error", "ERROR"), ("skipped", "NOT RUN")):
                el = c.find(tag)
                if el is not None:
                    status, msg = st, (el.get("message") or "")[:400]
            cases.append({"name": c.get("name"), "classname": c.get("classname"), "time_s": float(c.get("time") or 0), "status": status,
                          "message": msg})
    return {"file": path.name, "total": len(cases), "passed": sum(c["status"] == "PASS" for c in cases),
            "failed": sum(c["status"] in ("FAIL", "ERROR") for c in cases), "not_run": sum(c["status"] == "NOT RUN" for c in cases),
            "cases": cases}


@router.get("/summary")
def summary(p: Principal = Depends(require("validation.view")), db: Session = Depends(get_db)):
    vv = REPORTS / "vv_results.json"
    return {"backend": _junit(REPORTS / "backend-junit.xml"), "e2e": _junit(REPORTS / "e2e-junit.xml"),
            "vv_matrix": json.loads(vv.read_text()) if vv.exists() else None,
            "preflight": startup.LAST,
            "recent_live_checks": [row(v) for v in db.execute(select(ValidationResult).where(ValidationResult.subject_type == "system")
                                                              .order_by(ValidationResult.id.desc()).limit(50)).scalars()],
            "note": "Suite results are produced by running the automated tests (see documentation/TEST_REPORT.md §How to run); absent files mean the suite has not been run "
                    "in this deployment."}


def _live() -> list[dict[str, Any]]:
    out = []
    tb = fusion.textbook_check()
    out.append({"check_id": "LV-FUSION-IVW", "outcome": "PASS" if tb["pass"] else "FAIL",
                "detail": f"Inverse-variance textbook case: estimate {tb['implementation']['estimate']:.4f} (expected 22.08), "
                          f"variance {tb['implementation']['variance']:.4f} (expected 0.032).", "evidence": tb})
    inst = qio.GENERATORS["maxcut"](12, 7)
    Q = np.asarray(inst["Q"])
    brute = min(qio.energy(Q, np.array([(i >> b) & 1 for b in range(12)], dtype=float)) for i in range(1 << 12))
    ex = qio.run_method("exhaustive", inst, 0, 30, {})
    out.append({"check_id": "LV-QIO-EXHAUSTIVE", "outcome": "PASS" if abs(ex["objective"] - brute) < 1e-9 else "FAIL",
                "detail": f"Exhaustive solver optimum {ex['objective']:.3f} equals independent brute force {brute:.3f} (maxcut n=12).",
                "evidence": {"solver": ex["objective"], "brute_force": brute}})
    g = navigation.generate(5, 5, 3)
    ids = [n["id"] for n in g["nodes"]]
    r = navigation.run(g, ids[0], ids[-1], ["dijkstra", "astar", "bellman-ford"], 1, 2)
    ts = {m: v["travel_time_s"] for m, v in r["methods"].items()}
    ok = len({round(x, 6) for x in ts.values() if x is not None}) == 1
    out.append({"check_id": "LV-NAV-AGREEMENT", "outcome": "PASS" if ok else "FAIL",
                "detail": "Dijkstra, A* and Bellman-Ford return equal optimal travel time on a fictional 5x5 graph.", "evidence": ts})
    return out


@router.post("/live-checks")
def live(p: Principal = Depends(require("validation.run")), db: Session = Depends(get_db)):
    res = _live()
    for c in res:
        db.add(ValidationResult(subject_type="system", subject_id="live-checks", check_id=c["check_id"], outcome=c["outcome"],
                                detail=c["detail"], evidence=json.loads(json.dumps(c["evidence"], default=float)), executed_by=p.id))
    audit.record(db, actor_id=p.id, actor_role=p.role, action="validation.live_checks", resource_type="validation",
                 outcome="success" if all(c["outcome"] == "PASS" for c in res) else "failure", correlation_id=p.correlation_id,
                 detail={c["check_id"]: c["outcome"] for c in res}, commit=False)
    db.commit()
    return {"checks": res}
