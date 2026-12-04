"""Observability: request metrics, host metrics, Prometheus text exposition, health sampling."""
from __future__ import annotations

import collections
import os
import shutil
import subprocess
import threading
import time
from typing import Any

import psutil
from sqlalchemy import text

from ..config import settings


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.lat = collections.deque(maxlen=5000)
        self.requests = 0
        self.errors = 0
        self.exceptions = 0
        self.by_route: dict[str, list] = collections.defaultdict(lambda: [0, 0.0])
        self.started = time.time()

    def observe(self, route: str, status: int, ms: float) -> None:
        with self.lock:
            self.requests += 1
            if status >= 500:
                self.errors += 1
            self.lat.append((time.time(), ms))
            r = self.by_route[route]
            r[0] += 1
            r[1] += ms

    def record_exception(self) -> None:
        with self.lock:
            self.exceptions += 1

    def percentiles(self, window_s: float = 300) -> dict[str, float | None]:
        now = time.time()
        with self.lock:
            v = sorted(ms for t, ms in self.lat if now - t <= window_s)
        if not v:
            return {"p50": None, "p95": None, "count": 0}
        return {"p50": v[len(v) // 2], "p95": v[min(len(v) - 1, int(len(v) * 0.95))], "count": len(v)}


metrics = Metrics()
_proc = psutil.Process(os.getpid())


def gpu_info() -> dict[str, Any]:
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=2).stdout.strip()
            if out:
                n, u, mu, mt = [x.strip() for x in out.splitlines()[0].split(",")]
                return {"status": "AVAILABLE", "name": n, "utilisation_pct": float(u), "memory_used_mb": float(mu), "memory_total_mb": float(mt)}
        except Exception as exc:
            return {"status": "UNAVAILABLE", "reason": f"nvidia-smi failed: {exc}"}
    return {"status": "UNAVAILABLE", "reason": "No GPU detected (nvidia-smi not present). GPU metrics are not displayed as zero."}


def db_latency_ms() -> float | None:
    from ..db import engine
    try:
        t0 = time.perf_counter()
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return (time.perf_counter() - t0) * 1000
    except Exception:
        return None


def host_snapshot() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    du = shutil.disk_usage(settings.storage_dir if settings.storage_dir.exists() else "/")
    la = os.getloadavg() if hasattr(os, "getloadavg") else (None, None, None)
    return {"cpu_percent": psutil.cpu_percent(None), "cpu_count": psutil.cpu_count(), "load_avg": la,
            "memory_percent": vm.percent, "memory_total_mb": vm.total / 1e6, "process_rss_mb": _proc.memory_info().rss / 1e6,
            "process_threads": _proc.num_threads(), "disk_free_mb": du.free / 1e6, "disk_total_mb": du.total / 1e6,
            "gpu": gpu_info(), "uptime_s": time.time() - metrics.started, "platform": os.uname().sysname + " " + os.uname().release,
            "data_type": "MEASURED"}


def prometheus_text(extra: dict[str, float]) -> str:
    p = metrics.percentiles()
    lines = ["# HELP prism_http_requests_total HTTP requests served", "# TYPE prism_http_requests_total counter",
             f"prism_http_requests_total {metrics.requests}",
             "# TYPE prism_http_errors_total counter", f"prism_http_errors_total {metrics.errors}",
             "# TYPE prism_exceptions_total counter", f"prism_exceptions_total {metrics.exceptions}",
             "# TYPE prism_http_latency_p95_ms gauge", f"prism_http_latency_p95_ms {p['p95'] if p['p95'] is not None else 'NaN'}",
             "# TYPE prism_process_rss_bytes gauge", f"prism_process_rss_bytes {_proc.memory_info().rss}"]
    for k, v in extra.items():
        lines += [f"# TYPE prism_{k} gauge", f"prism_{k} {v}"]
    return "\n".join(lines) + "\n"


class HealthSampler(threading.Thread):
    """Stores a system_health_records row every `period` seconds (measured values only)."""

    def __init__(self, period: float = 15.0):
        super().__init__(daemon=True, name="prism-health-sampler")
        self.period = period
        self._stop = threading.Event()

    def run(self) -> None:
        from ..db import session_scope
        from ..models import SystemHealthRecord
        from . import experiments
        psutil.cpu_percent(None)
        while not self._stop.wait(self.period):
            try:
                h = host_snapshot()
                p = metrics.percentiles(self.period * 4)
                ticks = [x for rt in list(experiments.RUNTIMES.values()) for x in list(rt.tick_ms)[-100:]]
                with session_scope() as db:
                    db.add(SystemHealthRecord(cpu_percent=h["cpu_percent"], memory_percent=h["memory_percent"],
                                              process_rss_mb=h["process_rss_mb"], disk_free_mb=h["disk_free_mb"], gpu=h["gpu"],
                                              db_latency_ms=db_latency_ms(), api_p50_ms=p["p50"], api_p95_ms=p["p95"],
                                              api_requests=metrics.requests, api_errors=metrics.errors,
                                              active_runtimes=len(experiments.RUNTIMES),
                                              sim_tick_p95_ms=sorted(ticks)[int(len(ticks) * 0.95)] if ticks else None,
                                              services={}))
            except Exception:
                pass

    def stop(self) -> None:
        self._stop.set()
