#!/usr/bin/env python3
"""Print the VV-001..VV-025 matrix (markdown) from ACTUAL test outputs in reports/:
backend vv_results.json + e2e-results.json, with definitions from reports/vv_definitions.tsv (FDD §VV table).
A case with no executed test is printed as NOT RUN."""
import json
import re
from pathlib import Path

R = Path(__file__).resolve().parents[1] / "reports"
defs = {l.split("\t")[0]: l.rstrip("\n").split("\t")[1:] for l in (R / "vv_definitions.tsv").read_text().splitlines() if l.startswith("VV-")}
be = json.loads((R / "vv_results.json").read_text())["cases"] if (R / "vv_results.json").exists() else {}
e2e: dict[str, list] = {}
if (R / "e2e-results.json").exists():
    def walk(s, prefix=""):
        for sp in s.get("specs", []):
            for t in sp["tests"]:
                st = "PASS" if t["status"] == "expected" else ("NOT RUN" if t["status"] == "skipped" else "FAIL")
                for v in re.findall(r"VV-0\d\d", sp["title"]):
                    e2e.setdefault(v, []).append((sp["title"], st))
        for c in s.get("suites", []):
            walk(c)
    for s in json.loads((R / "e2e-results.json").read_text())["suites"]:
        walk(s)
print("| VV | Test | Acceptance condition | Backend tests | E2E tests | Overall |")
print("|---|---|---|---|---|---|")
for v in sorted(defs):
    b = be.get(v, {}).get("tests", [])
    bs = f"{sum(t['status'] == 'PASS' for t in b)}/{len(b)} PASS" if b else "—"
    es = e2e.get(v, [])
    ess = f"{sum(s == 'PASS' for _, s in es)}/{len(es)} PASS" if es else "—"
    sts = [t["status"] for t in b] + [s for _, s in es]
    overall = "NOT RUN" if not sts else ("FAIL" if "FAIL" in sts else ("PASS" if all(s == "PASS" for s in sts) else "PARTIAL"))
    print(f"| {v} | {defs[v][0]} | {defs[v][1]} | {bs} | {ess} | **{overall}** |")
