#!/usr/bin/env python3
"""Build release/PRISM-LAB_V<major.minor>_FULL_SOURCE.zip (+ .sha256): the repository's tracked and non-ignored files
plus the production frontend build (frontend/dist), so the package serves the UI without a Node toolchain.

Never included: node_modules, caches, test output, var/, .env files (except .env.example), *.pem / *.key, keystores,
credential files. The script refuses to continue if any such path slips through, and it scans every packaged text
file for private-key blocks. Run `npm run build` in frontend/ first."""
import hashlib
import os
import re
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, "backend"))
from app import APP_VERSION  # noqa: E402

MM = ".".join(APP_VERSION.split(".")[:2])
NAME = f"PRISM-LAB_V{MM}_FULL_SOURCE.zip"
PREFIX = f"PRISM-LAB_V{MM}/"

files = [f for f in subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard"], text=True).splitlines()
         if f and os.path.isfile(f) and not f.startswith("release/")]
dist = [os.path.relpath(os.path.join(d, n), ROOT) for d, _, ns in os.walk("frontend/dist") for n in ns]
if not any(f.endswith("frontend/dist/index.html") for f in dist):
    sys.exit("frontend/dist/index.html missing: run `npm run build` in frontend/ first")
files += dist

def forbidden(f: str) -> bool:
    b = os.path.basename(f)
    return (any(x in f for x in ("node_modules", "__pycache__", "test-results", "playwright-report", "/keystore/"))
            or f.startswith("var/") or (b.startswith(".env") and b != ".env.example")
            or b.endswith((".pem", ".key", ".p12", ".pfx")) or b.endswith("_creds.json") or b.startswith("credentials"))

bad = [f for f in files if forbidden(f)]
if bad:
    sys.exit(f"refusing to package: {bad}")
KEY_BLOCK = re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")
leaks = [f for f in files if KEY_BLOCK.search(open(f, "rb").read())]
if leaks:
    sys.exit(f"refusing to package: private-key block in {leaks}")

os.makedirs("release", exist_ok=True)
out = os.path.join("release", NAME)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in sorted(set(files)):
        z.write(f, PREFIX + f)
digest = hashlib.sha256(open(out, "rb").read()).hexdigest()
with open(out + ".sha256", "w") as fh:
    fh.write(f"{digest}  {NAME}\n")
print(f"{out}: {len(set(files))} files ({len(dist)} built frontend files), {os.path.getsize(out)} bytes, sha256 {digest}")
