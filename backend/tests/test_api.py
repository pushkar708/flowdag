import time

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("FLOWDAG_DB_PATH", str(db_file))
    with TestClient(app) as test_client:
        yield test_client


def test_health(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_seeds_sample_pipelines_on_boot(client: TestClient):
    res = client.get("/api/pipelines")
    assert res.status_code == 200
    data = res.json()
    assert len(data) >= 3
    names = {p["name"] for p in data}
    assert "Parallel ETL Pipeline" in names


def test_create_rejects_cycle(client: TestClient):
    payload = {
        "name": "Bad Cycle",
        "tasks": [
            {"key": "a", "name": "A", "depends_on": ["b"]},
            {"key": "b", "name": "B", "depends_on": ["a"]},
        ],
    }
    res = client.post("/api/pipelines", json=payload)
    assert res.status_code == 400
    assert "circular dependency" in res.json()["error"].lower()


def test_create_trigger_and_inspect_execution(client: TestClient):
    payload = {
        "name": "Quick API Test Pipeline",
        "description": "Created in API test",
        "tasks": [
            {"key": "start", "name": "Start", "duration_ms": 30},
            {"key": "end", "name": "End", "depends_on": ["start"], "duration_ms": 30},
        ],
    }
    create_res = client.post("/api/pipelines", json=payload)
    assert create_res.status_code == 201
    pipeline_id = create_res.json()["id"]

    exec_res = client.post(f"/api/pipelines/{pipeline_id}/executions")
    assert exec_res.status_code == 202
    execution_id = exec_res.json()["id"]

    # Poll briefly until background task finishes
    final_data = None
    for _ in range(30):
        detail_res = client.get(f"/api/executions/{execution_id}")
        assert detail_res.status_code == 200
        final_data = detail_res.json()
        if final_data["status"] in ("SUCCEEDED", "FAILED"):
            break
        time.sleep(0.05)

    assert final_data is not None
    assert final_data["status"] == "SUCCEEDED"
    assert len(final_data["tasks"]) == 2
    assert all(t["duration_ms"] is not None for t in final_data["tasks"])

    del_res = client.delete(f"/api/pipelines/{pipeline_id}")
    assert del_res.status_code == 204
    assert client.get(f"/api/pipelines/{pipeline_id}").status_code == 404


def test_update_pipeline_preserves_execution_history_and_validates_dag(client: TestClient):
    create_res = client.post(
        "/api/pipelines",
        json={
            "name": "Original Pipeline",
            "description": "v1",
            "tasks": [
                {"key": "a", "name": "Task A", "duration_ms": 20},
                {"key": "b", "name": "Task B", "depends_on": ["a"], "duration_ms": 20},
            ],
        },
    )
    assert create_res.status_code == 201
    pid = create_res.json()["id"]

    # Run once before editing
    run_res = client.post(f"/api/pipelines/{pid}/executions")
    assert run_res.status_code == 202
    eid = run_res.json()["id"]
    for _ in range(30):
        st = client.get(f"/api/executions/{eid}").json()["status"]
        if st in ("SUCCEEDED", "FAILED"):
            break
        time.sleep(0.05)

    # Reject circular dependency on update
    bad_res = client.put(
        f"/api/pipelines/{pid}",
        json={
            "name": "Bad Edit",
            "tasks": [
                {"key": "a", "name": "Task A", "depends_on": ["b"]},
                {"key": "b", "name": "Task B", "depends_on": ["a"]},
            ],
        },
    )
    assert bad_res.status_code == 400
    assert "circular dependency" in bad_res.json()["error"].lower()

    # Valid update with new task and modified duration
    update_res = client.put(
        f"/api/pipelines/{pid}",
        json={
            "name": "Updated Pipeline",
            "description": "v2",
            "tasks": [
                {"key": "a", "name": "Task A Renamed", "duration_ms": 40},
                {"key": "b", "name": "Task B", "depends_on": ["a"], "duration_ms": 30},
                {"key": "c", "name": "Task C New", "depends_on": ["a"], "duration_ms": 30},
            ],
        },
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["name"] == "Updated Pipeline"
    assert len(updated["tasks"]) == 3
    # Historical execution snapshot remains untouched
    old_exec = client.get(f"/api/executions/{eid}").json()
    assert len(old_exec["tasks"]) == 2
    assert old_exec["tasks"][0]["task_name"] in ("Task A", "Task B")

