"""VV-021: required features work with all non-loopback network connections blocked."""
import socket

import pytest

from conftest import run_experiment, step, stop_and_wait


@pytest.mark.vv("VV-021")
def test_core_features_without_internet(users, monkeypatch):
    real = socket.socket.connect
    attempts = []

    def guarded(self, addr):
        host = addr[0] if isinstance(addr, tuple) else addr
        if isinstance(host, str) and not (host.startswith("127.") or host in ("localhost", "::1") or host.startswith("/")):
            attempts.append(host)
            raise OSError(f"offline test: outbound connection to {host} blocked")
        return real(self, addr)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    ctl, eng, pil = users["controller"], users["engineer"], users["pilot"]
    eid = run_experiment(ctl, ticks=50)
    ctl.post(f"/api/experiments/{eid}/faults", json={"case_id": "FT-AVAIL-01", "target": "ADC-2.IAS", "intensity_pct": 100, "duration_s": 5})
    step(ctl, eid, 40)
    assert pil.post("/api/ecop/ask", json={"question": "How reliable is this information?", "experiment_id": eid}).status_code == 200
    assert eng.post("/api/crypto/keys", json={"algorithm": "ML-DSA", "parameter_set": "65", "usage": "offline"}).status_code == 200
    assert eng.post("/api/data/datasets", json={"family": "LAB-PRESS", "seed": 2, "duration_s": 10}).status_code == 200
    assert eng.get("/api/research/fusion/textbook-check").json()["pass"]
    assert stop_and_wait(ctl, eid) == "COMPLETED"
    assert attempts == [], f"outbound connection attempts: {attempts}"
