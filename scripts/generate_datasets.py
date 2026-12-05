#!/usr/bin/env python3
"""Reproducible synthetic laboratory dataset generation (offline, no database needed).

Every dataset is a pure function of (family, seed, duration, fault rates, generator version):
running this twice with the same arguments produces byte-identical files and identical SHA-384
manifests. Use --verify to prove that on this host.

Examples:
  python scripts/generate_datasets.py --all --seed 1 --duration 60 --out synthetic-data/output
  python scripts/generate_datasets.py --family LAB-TEMP --seed 7 --duration 120 --missing 0.02 --invalid 0.01
  python scripts/generate_datasets.py --all --verify

To register datasets inside the platform (with validation, review and provenance), use the
Data Lab screen or POST /api/data/datasets; that path calls the same generator.
All output is SYNTHETIC laboratory data. It is not an aircraft recording.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.synthetic import fixtures  # noqa: E402

# Every family generates standalone (GRAM1-TELEMETRY runs the headless GRAM-1 model in-process).
STANDALONE = list(fixtures.FAMILIES)


def tree_hashes(d: Path) -> dict[str, str]:
    return {str(p.relative_to(d)): fixtures.sha384_path(p) for p in sorted(d.rglob("*")) if p.is_file() and p.name != "manifest.json"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--family", choices=STANDALONE)
    g.add_argument("--all", action="store_true")
    g.add_argument("--list", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--duration", type=float, default=60.0, help="seconds of simulated sampling")
    ap.add_argument("--missing", type=float, default=0.0, help="fraction of records deliberately missing")
    ap.add_argument("--invalid", type=float, default=0.0, help="fraction of records deliberately corrupted")
    ap.add_argument("--out", type=Path, default=ROOT / "synthetic-data" / "output")
    ap.add_argument("--verify", action="store_true", help="generate twice in temp dirs and compare SHA-384 of every file")
    a = ap.parse_args()
    if a.list:
        for k, v in fixtures.FAMILIES.items():
            print(f"{k:16} {v['format']:13} {v['rate_hz']:>5} Hz  {v['name']}" + ("" if k in STANDALONE else "  (platform API only)"))
        return 0
    fams = STANDALONE if a.all else [a.family]
    ok = True
    for fam in fams:
        kw = dict(missing_rate=a.missing, invalid_rate=a.invalid)
        if a.verify:
            t1, t2 = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
            try:
                fixtures.generate(fam, a.seed, a.duration, t1, **kw)
                fixtures.generate(fam, a.seed, a.duration, t2, **kw)
                h1, h2 = tree_hashes(t1), tree_hashes(t2)
                same = h1 == h2 and len(h1) > 0
                ok &= same
                print(f"{fam:16} files={len(h1):4} reproducible={'YES' if same else 'NO'}")
            finally:
                shutil.rmtree(t1, ignore_errors=True)
                shutil.rmtree(t2, ignore_errors=True)
        else:
            d = a.out / f"{fam}_seed{a.seed}_{int(a.duration)}s"
            if d.exists():
                shutil.rmtree(d)
            m = fixtures.generate(fam, a.seed, a.duration, d, **kw)
            print(f"{fam:16} -> {d.relative_to(ROOT) if d.is_relative_to(ROOT) else d}  records={m.get('record_count', '?')}  files={len(m.get('files', []))}  classification={m.get('classification')}")
    if a.verify:
        print("REPRODUCIBILITY:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
