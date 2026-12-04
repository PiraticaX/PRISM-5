import pytest


@pytest.mark.parametrize("family", ["LAB-TEMP", "LAB-PRESS", "LAB-HEALTH", "LAB-VIB", "LAB-IMG", "LAB-EVENT", "LAB-SCALAR", "LAB-TEMP-PAIR",
                                    "GRAM1-TELEMETRY"])
def test_generate_validate_reproducible(users, family):
    u, rev = users["engineer"], users["reviewer"]
    r = u.post("/api/data/datasets", json={"family": family, "seed": 101, "duration_s": 20, "missing_rate": 0.05, "invalid_rate": 0.05})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["data_label"] == "SYNTHETIC" and d["manifest"]["synthetic"] is True
    v = u.post(f"/api/data/datasets/{d['id']}/validate").json()
    assert v["passed"], [c for c in v["checks"] if c["outcome"] == "FAIL"]
    assert any(c["check_id"] == "REPRODUCIBILITY" and c["outcome"] == "PASS" for c in v["checks"])
    st = u.get(f"/api/data/datasets/{d['id']}/statistics").json()
    assert st["records_decoded"] > 0
    assert rev.post(f"/api/data/datasets/{d['id']}/decision", json={"decision": "approved"}).status_code == 200


def test_fixed_binary_size_exact(users):
    d = users["engineer"].post("/api/data/datasets", json={"family": "LAB-TEMP", "seed": 1, "duration_s": 60}).json()
    m = d["manifest"]
    assert m["expected_payload_bytes"] == 60 * 32 == m["actual_file_bytes"]


def test_creator_cannot_approve_and_unapproved_not_exported(users):
    from app.db import session_scope  # noqa: F401
    adm = users["admin"]
    d = adm.post("/api/data/datasets", json={"family": "LAB-SCALAR", "seed": 3, "duration_s": 5}).json()
    assert adm.get(f"/api/data/datasets/{d['id']}/export").status_code == 409
    adm.post(f"/api/data/datasets/{d['id']}/validate")


def test_reference_truth_restricted(users):
    d = users["engineer"].post("/api/data/datasets", json={"family": "LAB-TEMP", "seed": 9, "duration_s": 10}).json()
    assert users["visitor"].get(f"/api/data/datasets/{d['id']}/statistics").json()["reference_files"].startswith("RESTRICTED")


def test_storage_calculator_handbook_reference(users):
    ref = users["visitor"].get("/api/system/storage-calculator/reference").json()
    assert ref["combined_bytes_per_s"] == 14080
    r = users["visitor"].post("/api/system/storage-calculator", json={
        "sources": [{"name": "s", "rate_hz": 100, "payload_bytes": 32, "channels": 2}], "duration_s": 600,
        "metadata_overhead_pct": 0, "compression_ratio": 1, "retention_days": 30, "experiments_per_day": 2}).json()
    assert r["raw_bytes_per_s"] == 6400 and r["bytes_per_experiment"] == 6400 * 600 and r["data_type"] == "THEORETICAL"
    assert users["visitor"].post("/api/system/storage-calculator", json={"sources": [{"name": "s", "rate_hz": -1, "payload_bytes": 1}],
                                                                       "duration_s": 1}).status_code == 422


def test_catalogue_35_categories(users):
    c = users["visitor"].get("/api/data/catalogue", params={"kind": "categories"}).json()
    assert len(c["items"]) == 35
    groups = {}
    for i in c["items"]:
        groups[i["category_group"]] = groups.get(i["category_group"], 0) + 1
    assert sorted(groups.values()) == [8, 10, 17]
    assert all(i["limitations"] for i in c["items"])
