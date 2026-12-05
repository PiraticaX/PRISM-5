"""Experiment evidence recorder (Tier 2 working storage).

Writes JSON Lines streams (frames, observations, events) and binary blob files for array and
image payloads. A storage fault test makes writes fail exactly as an unavailable destination
would; failures are counted, never hidden.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any


class Recorder:
    STREAMS = ("frames", "observations", "events", "truth", "tracks", "timing")

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self._fh = {s: open(root / f"{s}.jsonl", "a", encoding="utf-8") for s in self.STREAMS}
        self._blob = {"LAB-IMG": open(root / "lab_img.u8", "ab"), "LAB-VIB": open(root / "lab_vib.f32", "ab")}
        self.counts = {s: 0 for s in self.STREAMS}
        self.failures = {s: 0 for s in self.STREAMS}
        self.blob_bytes = {k: 0 for k in self._blob}
        self.frames_expected = 0
        self.fail_writes = False
        self.enabled = True
        self.closed = False
        self._lock = threading.Lock()

    def write(self, stream: str, obj: dict[str, Any]) -> bool:
        if not self.enabled or self.closed:
            return False
        if stream == "frames":
            self.frames_expected += 1
        with self._lock:
            if self.fail_writes:
                self.failures[stream] += 1
                return False
            self._fh[stream].write(json.dumps(obj, separators=(",", ":"), default=str) + "\n")
            self.counts[stream] += 1
            return True

    def write_blob(self, sid: str, data: bytes) -> str | None:
        if not self.enabled or self.closed:
            return None
        with self._lock:
            if self.fail_writes:
                self.failures["observations"] += 1
                return None
            fh = self._blob[sid]
            off = self.blob_bytes[sid]
            fh.write(data)
            self.blob_bytes[sid] += len(data)
            return f"{fh.name.rsplit(os.sep, 1)[-1]}#{off}+{len(data)}"

    def flush(self) -> None:
        with self._lock:
            for fh in list(self._fh.values()) + list(self._blob.values()):
                if not fh.closed:
                    fh.flush()

    def close(self) -> None:
        with self._lock:
            for fh in list(self._fh.values()) + list(self._blob.values()):
                if not fh.closed:
                    fh.close()
            self.closed = True

    def completeness(self) -> dict[str, Any]:
        exp = self.frames_expected
        pct = (100.0 * self.counts["frames"] / exp) if exp else None
        return {"frames_expected": exp, "frames_written": self.counts["frames"], "frame_completeness_pct": pct,
                "write_failures": dict(self.failures), "records_written": dict(self.counts), "blob_bytes": dict(self.blob_bytes)}


def sha384_file(p: Path) -> str:
    h = hashlib.sha384()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
