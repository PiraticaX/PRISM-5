import time

import pytest


def _wait(u, rid, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = u.get(f"/api/research/runs/{rid}").json()
        if r["status"] in ("completed", "failed"):
            return r
        time.sleep(0.3)
    raise AssertionError("run did not complete")


@pytest.mark.vv("VV-015")
def test_qio_comparison_comparable(users):
    u = users["engineer"]
    b = u.post("/api/research/benchmarks", json={"problem_class": "maxcut", "size": 14, "seed": 5})
    assert b.status_code == 200
    b = b.json()
    assert b["reference_solution"]["kind"].startswith("proven optimum")
    r = u.post("/api/research/qio/runs", json={"benchmark_id": b["id"], "methods": ["exhaustive", "greedy-1flip", "simulated-annealing",
                                                                                   "tabu-search", "sqa-pimc", "simulated-bifurcation"],
                                               "repetitions": 3, "base_seed": 7, "runtime_limit_s": 2})
    assert r.status_code == 200, r.text
    run = _wait(u, r.json()["id"])
    assert run["status"] == "completed", run.get("error")
    s = run["summary"]
    assert set(s["per_method"]) == {"exhaustive", "greedy-1flip", "simulated-annealing", "tabu-search", "sqa-pimc", "simulated-bifurcation"}
    ref = b["reference_solution"]["objective"]
    assert s["per_method"]["exhaustive"]["objective_best"] == pytest.approx(ref)
    for m, v in s["per_method"].items():
        assert v["objective_best"] >= ref - 1e-9  # nothing beats the proven optimum
        assert v["runs"] == 3 and v["wall_ms_mean"] > 0
    assert "No quantum advantage is claimed" in s["statement"]
    assert run["environment"]["accelerator"].startswith("none")
    assert len(run["metrics"]) == 18 and all(m["seed"] in (7, 8, 9) for m in run["metrics"])


@pytest.mark.vv("VV-015")
def test_qio_input_validation(users):
    u = users["engineer"]
    assert u.post("/api/research/benchmarks", json={"problem_class": "weapon-target", "size": 10, "seed": 1}).status_code == 422  # prohibited class is refused
    b = u.post("/api/research/benchmarks", json={"problem_class": "qubo-random", "size": 30, "seed": 1}).json()
    assert b["reference_solution"] is None
    r = u.post("/api/research/qio/runs", json={"benchmark_id": b["id"], "methods": ["exhaustive"]})
    assert r.status_code == 422


def test_navigation_classical_agree_and_revision(users):
    u = users["engineer"]
    g = u.post("/api/research/navigation/graphs", json={"rows": 5, "cols": 5, "seed": 4}).json()
    graph = u.get(f"/api/research/navigation/graphs/{g['id']}").json()["graph"]
    s, t = graph["nodes"][0]["id"], graph["nodes"][-1]["id"]
    r = u.post("/api/research/navigation/runs", json={"graph_id": g["id"], "origin": s, "destination": t,
                                                       "methods": ["dijkstra", "astar", "bellman-ford", "qubo-sa"]}).json()
    run = _wait(u, r["id"])
    m = run["summary"]["methods"]
    assert m["dijkstra"]["travel_time_s"] == pytest.approx(m["astar"]["travel_time_s"]) == pytest.approx(m["bellman-ford"]["travel_time_s"])
    assert "feasible" in m["qubo-sa"]
    edge = graph["edges"][0]["id"]
    rev = u.post(f"/api/research/navigation/graphs/{g['id']}/revisions", json={"edits": [{"edge_id": edge, "closed": True}]}).json()
    assert rev["revision"] == 2 and rev["parent_id"] == g["id"] and rev["graph_sha384"] != g["graph_sha384"]


def test_fusion_workbench(users):
    u = users["engineer"]
    assert u.get("/api/research/fusion/textbook-check").json()["pass"] is True
    d = u.post("/api/data/datasets", json={"family": "LAB-TEMP-PAIR", "seed": 3, "duration_s": 600,
                                           "params": {"sigma_a": 0.2, "sigma_b": 0.4}}).json()
    fe = u.post("/api/research/fusion/evaluations", json={"dataset_id": d["id"], "methods": ["sensor-a-only", "inverse-variance",
                                                                                             "arithmetic-mean", "kalman-random-walk"]})
    assert fe.status_code == 200, fe.text
    res = fe.json()["results"]["methods"]
    assert res["inverse-variance"]["rmse"] < res["sensor-a-only"]["rmse"]
    assert 0.85 < res["inverse-variance"]["coverage_95"] <= 1.0
    corr = u.post("/api/data/datasets", json={"family": "LAB-TEMP-PAIR", "seed": 4, "duration_s": 600,
                                              "params": {"sigma_a": 0.2, "sigma_b": 0.2, "rho": 0.9}}).json()
    fe2 = u.post("/api/research/fusion/evaluations", json={"dataset_id": corr["id"], "methods": ["inverse-variance"]}).json()
    assert fe2["results"]["methods"]["inverse-variance"]["status"] == "NO_RESULT"
    unit = u.post("/api/data/datasets", json={"family": "LAB-TEMP-PAIR", "seed": 5, "duration_s": 120, "params": {"unit_b": "degF"}}).json()
    fe3 = u.post("/api/research/fusion/evaluations", json={"dataset_id": unit["id"], "methods": ["inverse-variance"]}).json()
    assert fe3["results"]["methods"]["inverse-variance"]["status"] == "NO_RESULT"
