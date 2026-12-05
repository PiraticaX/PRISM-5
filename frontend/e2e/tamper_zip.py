"""Test helper: copy an evidence package ZIP, altering the content of one listed file (a well-formed ZIP with a modified member)."""
import sys
import zipfile

src, dst = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
    done = False
    for info in zi.infolist():
        data = zi.read(info.filename)
        base = info.filename.split("/", 1)[-1]
        if not done and base not in ("MANIFEST.json", "SIGNATURE.json") and not info.is_dir() and data:
            data = data + b"\n# modified after signing (E2E tamper test)\n"
            done = True
            print(base)
        zo.writestr(info, data)
