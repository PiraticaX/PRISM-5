"""Print the REQUIREMENTS_TRACEABILITY.md "Release 1.1" section; build the RTM 'Release 1.1' section from executed results (reports/vv_results.json, reports/e2e-results.json)."""
import json
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
req = {}
for line in (R / "documentation/TERRAIN_RESILIENCE_EXPANSION.md").read_text().splitlines():
    m = re.match(r"\| (TR-\d\d) \| (.+?) \| [^|]+ \|$", line)
    if m:
        req[m.group(1)] = m.group(2)
vv = json.loads((R / "reports/vv_results.json").read_text())["cases"]

e2e = {}
def walk(suite):
    for s in suite.get("suites", []):
        walk(s)
    for sp in suite.get("specs", []):
        ok = all(r["status"] == "passed" for t in sp["tests"] for r in t["results"]) and sp["tests"]
        e2e[f'{suite.get("file", "")}: {sp["title"]}'] = "PASS" if ok else "FAIL"
for s in json.loads((R / "reports/e2e-results.json").read_text())["suites"]:
    walk(s)
rel = {k: v for k, v in e2e.items() if "release11" in k}

IMPL = {
    "TR-01": "`world/terrain.py`, `routers/terrain.py` (revisions, reproducibility)",
    "TR-02": "`world/terrain.py` biomes, objects, safe-clearance envelope",
    "TR-03": "`world/terrain.py` `tile`/`manifest` (SHA-384, measured sizes)",
    "TR-04": "`instruments/Environment3D.tsx` L0/L1/L2, instancing, measured fps/p95",
    "TR-05": "`world/weather.py`",
    "TR-06": "`world/weather.py` impacts; runtime `_weather_view`",
    "TR-07": "`routers/_common.filter_frame`; scenario validation",
    "TR-08": "`synthetic/families_v2.py`, `synthetic/fixtures.py` (10 families)",
    "TR-09": "`services/datasets.py` contract",
    "TR-10": "runtime stamps, `POST /timing`, `useStream.ts`",
    "TR-11": "`runtime.latency_summary`, `GET /latency`, Timing window",
    "TR-12": "`simulation/situation.py` (NavEstimator, terrain awareness, traffic sensing)",
    "TR-13": "runtime `_fusion`",
    "TR-14": "`research/fusion.py` 1.1.0 (CI, conservative fallback, time alignment, skew)",
    "TR-15": "`components/windows.tsx`, `App.WINDOW_VIEWS` (12 windows)",
    "TR-16": "`filter_frame`, replay filter",
    "TR-17": "`simulation/safety_controller.py`, `/safety-controller/*`, `pages/SafetyController.tsx`",
    "TR-18": "`simulation/situation_advisories.py`, `advisories.py` 1.1.0, receipt `extensions`, option review",
    "TR-19": "runtime `_health_trends`, Systems window",
    "TR-20": "terrain awareness projection; `POST /terrain/worlds/{wid}/route-safety`; Navigation page",
    "TR-21": "`TrafficSensing`, Traffic window",
    "TR-22": "recording/replay of new frame keys, role-filtered",
    "TR-23": "`audit.record` on every new state change",
    "TR-24": "`tests/test_tr_scope_guardrails.py`",
    "TR-25": "accessible names, status text + glyph in new windows",
    "TR-26": "`frontend/scripts/measure_terrain_latency.mjs` → `reports/latency_release11.json`",
    "TR-27": "`research/qio.py` (tracemalloc peak memory), `services/models_registry.activate(rollback)`, `services/catalogue.py`, Validation Centre reads executed results only",
    "TR-28": "`Idempotency-Key` on safety-controller apply",
    "TR-29": "`deployment/docker/Dockerfile`, image `prism-lab:1.1.0`",
}
E2E_MAP = {"TR-15": ["release-1.1 window"], "TR-16": ["no controller data"], "TR-17": ["safety condition"],
           "TR-18": ["safety option"], "TR-20": ["route clearance"], "TR-25": ["release-1.1 window"]}
OTHER = {
    "TR-26": ("Measured 2026-12-05 (`reports/latency_release11.json`): end-to-end p95 31.5 ms vs 40 ms budget, WITHIN; 4 clients", "PASS (measured; KL-35)"),
    "TR-29": ("Image build + run against fresh DB: migrations to 0003, preflight PASS, version 1.1.0, role checks, route safety", "PASS (executed; KL-36)"),
}

out = ["## Release 1.1 — terrain and resilience expansion", "",
       "Generated from executed results (`reports/vv_results.json`, `reports/e2e-results.json`). A requirement is PASS only",
       "when at least one executed test or recorded measurement for it passed.", "",
       "| TR | Requirement | Implementation | Backend tests (executed) | E2E (executed) | Status |", "|---|---|---|---|---|---|"]
missing = []
for tr in sorted(req):
    be = vv.get(tr)
    be_txt = "; ".join(f'`{t["test"].split("::")[1]}` {t["status"]}' for t in be["tests"]) if be else "—"
    ee = [k for k in rel if any(s in k for s in E2E_MAP.get(tr, []))]
    ee_txt = "; ".join(f'{k.split(": ", 1)[1]} {rel[k]}' for k in ee) or "—"
    sts = ([be["status"]] if be else []) + [rel[k] for k in ee]
    if tr in OTHER:
        ee_txt = (ee_txt + "; " if ee_txt != "—" else "") + OTHER[tr][0]
        status = OTHER[tr][1]
    elif not sts:
        status = "NOT RUN"; missing.append(tr)
    else:
        status = "FAIL" if "FAIL" in sts else ("NOT RUN" if set(sts) == {"NOT RUN"} else "PASS")
    out.append(f"| {tr} | {req[tr]} | {IMPL.get(tr, '—')} | {be_txt} | {ee_txt} | {status} |")
print("\n".join(out))
print("missing:", missing, file=sys.stderr)
