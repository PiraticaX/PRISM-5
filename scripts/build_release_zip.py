#!/usr/bin/env python3
"""Build release/PRISM-LAB_V1.0_FULL_SOURCE.zip (+ .sha256) from the repository's tracked and
non-ignored files. Ignored paths (node_modules, build output, var/, credential files, .env) are never
included; the script refuses to continue if any such path slips through."""
import hashlib
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "PRISM-LAB_V1.0_FULL_SOURCE.zip"
os.chdir(ROOT)
files = [f for f in subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard"], text=True).splitlines()
         if f and os.path.isfile(f) and not f.startswith("release/")]
bad = [f for f in files if any(x in f for x in ("node_modules", "__pycache__", "test-results", "/dist/", "_creds.json"))
       or os.path.basename(f) == ".env"]
if bad:
    sys.exit(f"refusing to package: {bad}")
os.makedirs("release", exist_ok=True)
out = os.path.join("release", NAME)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in sorted(files):
        z.write(f, "PRISM-LAB_V1.0/" + f)
digest = hashlib.sha256(open(out, "rb").read()).hexdigest()
with open(out + ".sha256", "w") as fh:
    fh.write(f"{digest}  {NAME}\n")
print(f"{out}: {len(files)} files, {os.path.getsize(out)} bytes, sha256 {digest}")
