"""Application configuration. All values come from environment variables; no secrets are hard-coded."""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import APP_VERSION

REPO_ROOT = Path(__file__).resolve().parents[2]


def _build_id() -> str:
    env = os.getenv("PRISM_BUILD_ID")
    if env:
        return env
    try:
        rev = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=REPO_ROOT,
                             capture_output=True, text=True, timeout=2)
        if rev.returncode == 0 and rev.stdout.strip():
            return "git-" + rev.stdout.strip()
    except Exception:  # pragma: no cover - git not available in container
        pass
    stamp = REPO_ROOT / "BUILD_ID"
    if stamp.exists():
        return stamp.read_text().strip()
    return "unversioned-local"


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv(
        "PRISM_DATABASE_URL", "postgresql+psycopg://prism:prism_dev_only@localhost:5432/prism"))
    storage_dir: Path = field(default_factory=lambda: Path(os.getenv(
        "PRISM_STORAGE_DIR", str(REPO_ROOT / "var" / "storage"))))
    environment: str = field(default_factory=lambda: os.getenv("PRISM_ENVIRONMENT", "development"))
    deployment_profile: str = field(default_factory=lambda: os.getenv("PRISM_DEPLOYMENT_PROFILE", "offline"))
    keystore_key_b64: str | None = field(default_factory=lambda: os.getenv("PRISM_KEYSTORE_KEY"))
    session_idle_minutes: int = field(default_factory=lambda: int(os.getenv("PRISM_SESSION_IDLE_MINUTES", "30")))
    session_absolute_hours: int = field(default_factory=lambda: int(os.getenv("PRISM_SESSION_ABSOLUTE_HOURS", "8")))
    login_max_failures: int = field(default_factory=lambda: int(os.getenv("PRISM_LOGIN_MAX_FAILURES", "5")))
    login_lockout_seconds: int = field(default_factory=lambda: int(os.getenv("PRISM_LOGIN_LOCKOUT_SECONDS", "300")))
    sim_tick_hz: float = field(default_factory=lambda: float(os.getenv("PRISM_SIM_TICK_HZ", "10")))
    min_free_disk_mb: int = field(default_factory=lambda: int(os.getenv("PRISM_MIN_FREE_DISK_MB", "512")))
    frontend_dist: Path = field(default_factory=lambda: Path(os.getenv(
        "PRISM_FRONTEND_DIST", str(REPO_ROOT / "frontend" / "dist"))))
    allowed_origins: list[str] = field(default_factory=lambda: [o for o in os.getenv(
        "PRISM_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o])
    app_version: str = APP_VERSION
    build_id: str = field(default_factory=_build_id)

    @property
    def artifacts_dir(self) -> Path:
        return self.storage_dir / "artifacts"

    @property
    def recordings_dir(self) -> Path:
        return self.storage_dir / "recordings"

    @property
    def datasets_dir(self) -> Path:
        return self.storage_dir / "datasets"

    @property
    def keystore_dir(self) -> Path:
        return self.storage_dir / "keystore"

    @property
    def reports_dir(self) -> Path:
        return self.storage_dir / "reports"

    @property
    def models_dir(self) -> Path:
        return self.storage_dir / "models"


settings = Settings()


def ensure_dirs() -> None:
    for d in (settings.storage_dir, settings.artifacts_dir, settings.recordings_dir, settings.datasets_dir,
              settings.keystore_dir, settings.reports_dir, settings.models_dir):
        d.mkdir(parents=True, exist_ok=True)
