"""VV-020: backup with pg_dump and restore into a fresh database; approved test data and audit chain intact."""
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from conftest import TEST_DB


@pytest.mark.vv("VV-020")
def test_backup_and_restore(users):
    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("NOT RUN: pg_dump/pg_restore not available on this host")
    u = users["engineer"]
    d = u.post("/api/data/datasets", json={"family": "LAB-TEMP", "seed": 77, "duration_s": 30}).json()
    u.post(f"/api/data/datasets/{d['id']}/validate")
    assert users["reviewer"].post(f"/api/data/datasets/{d['id']}/decision", json={"decision": "approved"}).json()["status"] == "approved"
    url = make_url(TEST_DB)
    libpq = f"postgresql://{url.username}:{url.password}@{url.host}:{url.port or 5432}"
    tmp = Path(tempfile.mkdtemp())
    dump = tmp / "prism_test.dump"
    subprocess.run(["pg_dump", "-Fc", "-f", str(dump), f"{libpq}/{url.database}"], check=True)
    target = "prism_restore_test"
    admin = create_engine(TEST_DB.rsplit("/", 1)[0] + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {target}"))
        c.execute(text(f"CREATE DATABASE {target}"))
    subprocess.run(["pg_restore", "--no-owner", "-d", f"{libpq}/{target}", str(dump)], check=True)
    src, dst = create_engine(TEST_DB), create_engine(TEST_DB.rsplit("/", 1)[0] + "/" + target)
    try:
        with src.connect() as a, dst.connect() as b:
            for t in ("users", "experiments", "datasets", "audit_events", "decision_receipts", "cryptographic_keys"):
                na = a.execute(text(f"SELECT count(*) FROM {t}")).scalar()
                nb = b.execute(text(f"SELECT count(*) FROM {t}")).scalar()
                assert nb == na or (t == "audit_events" and nb <= na), t
            st = b.execute(text("SELECT status, integrity_sha384 FROM datasets WHERE id = :i"), {"i": d["id"]}).one()
            assert st[0] == "approved" and st[1] == d["integrity_sha384"]
            assert b.execute(text("SELECT count(*) FROM pg_trigger WHERE tgname='audit_events_immutable'")).scalar() == 1
        from sqlalchemy.orm import Session
        from app import audit
        with Session(dst) as s:
            assert audit.verify_chain(s)["intact"] is True
    finally:
        src.dispose()
        dst.dispose()
        with admin.connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {target}"))
        admin.dispose()
        shutil.rmtree(tmp, ignore_errors=True)
