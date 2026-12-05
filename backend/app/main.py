"""PRISM-LAB FastAPI application entry point."""
from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import APP_NAME, APP_VERSION, errors
from .config import REPO_ROOT, ensure_dirs, settings
from .routers import admin, audit, auth, crypto, data, docs, ecop, experiments, models, reports, research, scenarios, system, validation, terrain
from .services import observability, startup

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("prism")
_sampler: observability.HealthSampler | None = None


def _boot() -> None:
    from .db import session_scope
    from .seed import seed
    from .services import experiments as exsvc
    try:
        with session_scope() as db:
            seed(db)
        n = exsvc.recover_interrupted()
        if n:
            log.warning("marked %d interrupted experiment(s) FAILED after restart", n)
    except Exception:
        log.exception("bootstrap failed (schema missing? run: python -m app.cli migrate)")
    startup.run_all()
    log.info("preflight %s", startup.LAST["status"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _sampler
    ensure_dirs()
    threading.Thread(target=_boot, daemon=True, name="prism-boot").start()
    _sampler = observability.HealthSampler()
    _sampler.start()
    yield
    _sampler.stop()
    from .services import experiments as exsvc
    for eid, rt in list(exsvc.RUNTIMES.items()):
        try:
            rt.stop("application shutdown")
            exsvc.wait_finalized(eid, 15)
        except Exception:
            log.exception("shutdown finalisation failed for %s", eid)


def create_app() -> FastAPI:
    app = FastAPI(title=f"{APP_NAME} API", version=APP_VERSION, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None,
                  # no external telemetry: offline-capable, nothing leaves the host
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False})
    errors.install(app)
    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key",
                                                                                       "X-Correlation-ID"])

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or f"COR-{uuid.uuid4().hex[:16]}"
        request.state.correlation_id = cid[:48]
        t0 = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        route = request.scope.get("route")
        if request.url.path.startswith("/api/"):
            observability.metrics.observe(getattr(route, "path", request.url.path), response.status_code, ms)
            response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        response.headers["X-Correlation-ID"] = request.state.correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                                       "script-src 'self'; connect-src 'self' ws: wss:; font-src 'self' data:; "
                                                       "frame-ancestors 'self'")
        return response

    for r in (auth, system, admin, scenarios, experiments, ecop, data, research, models, crypto, audit, reports, validation, docs,
              terrain):
        app.include_router(r.router)
    app.include_router(experiments.ws_router)

    brand = REPO_ROOT / "assets" / "brand"
    app.mount("/brand", StaticFiles(directory=brand), name="brand")

    dist = settings.frontend_dist
    if (dist / "index.html").exists():
        if (dist / "assets").exists():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith(("api/", "ws/")):
                return JSONResponse({"error": {"code": "NOT_FOUND", "message": "Not found"}}, status_code=404)
            f = (dist / full_path).resolve()
            if full_path and f.is_file() and dist.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
    return app


app = create_app()
