import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app import db
from app.dag import validate_and_normalize_dag
from app.engine import ExecutionEngine
from app.main import app
from app.models import ExecutionStatus, TaskInput, TaskStatus


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "stress_flowdag.db"
    monkeypatch.setenv("FLOWDAG_DB_PATH", str(db_file))
    db.init_db()
    return db_file


def test_concurrent_executions_same_pipeline(isolated_db):
    tasks = [
        TaskInput(key="start", name="Start", duration_ms=30),
        TaskInput(key="a", name="Branch A", depends_on=["start"], duration_ms=60),
        TaskInput(key="b", name="Branch B", depends_on=["start"], duration_ms=60),
        TaskInput(key="join", name="Join", depends_on=["a", "b"], duration_ms=30),
    ]
    normalized, _ = validate_and_normalize_dag(tasks)
    pipeline = db.create_pipeline("Concurrent Stress", "10 parallel runs", normalized)

    run_count = 10
    execution_ids = []
    for _ in range(run_count):
        ex = db.create_execution(pipeline["id"])
        assert ex is not None
        execution_ids.append(ex["id"])

    async def run_all():
        engine = ExecutionEngine()
        return await asyncio.gather(*(engine.run_execution(eid) for eid in execution_ids))

    results = asyncio.run(run_all())
    assert len(results) == run_count
    for res in results:
        assert res is not None
        assert res["status"] == ExecutionStatus.SUCCEEDED.value
        assert len(res["tasks"]) == 4
        assert all(t["status"] == TaskStatus.SUCCEEDED.value for t in res["tasks"])
        assert all(t["duration_ms"] is not None for t in res["tasks"])


def test_wide_fanout_fanin_dag_32_nodes(isolated_db):
    tasks = [TaskInput(key="root", name="Root", duration_ms=25)]
    middle_keys = []
    for i in range(15):
        k = f"worker_{i}"
        middle_keys.append(k)
        tasks.append(TaskInput(key=k, name=f"Worker {i}", depends_on=["root"], duration_ms=150))

    post_keys = []
    for i in range(15):
        k = f"post_{i}"
        post_keys.append(k)
        tasks.append(
            TaskInput(key=k, name=f"Post {i}", depends_on=[f"worker_{i}"], duration_ms=40)
        )

    tasks.append(TaskInput(key="final", name="Final Join", depends_on=post_keys, duration_ms=25))
    normalized, _ = validate_and_normalize_dag(tasks)
    pipeline = db.create_pipeline("Wide DAG", "32 nodes", normalized)
    execution = db.create_execution(pipeline["id"])
    assert execution is not None

    start = time.monotonic()
    result = asyncio.run(ExecutionEngine().run_execution(execution["id"]))
    elapsed_ms = (time.monotonic() - start) * 1000

    assert result is not None
    assert result["status"] == ExecutionStatus.SUCCEEDED.value
    assert len(result["tasks"]) == 32
    # Sequential would be > 2900ms; concurrent should easily finish well under 1500ms
    assert elapsed_ms < 1500, f"Expected concurrent speedup, took {elapsed_ms:.0f}ms"


def test_multi_failure_isolation_stress(isolated_db):
    tasks = [
        TaskInput(key="init", name="Init", duration_ms=20),
        TaskInput(
            key="fail_a",
            name="Fail A",
            depends_on=["init"],
            duration_ms=30,
            should_fail=True,
            error_message="Err A",
        ),
        TaskInput(
            key="fail_b",
            name="Fail B",
            depends_on=["init"],
            duration_ms=40,
            should_fail=True,
            error_message="Err B",
        ),
        TaskInput(key="ok_a", name="OK A", depends_on=["init"], duration_ms=80),
        TaskInput(key="ok_b", name="OK B", depends_on=["ok_a"], duration_ms=30),
        TaskInput(key="down_a", name="Down A", depends_on=["fail_a"], duration_ms=20),
        TaskInput(key="down_ab", name="Down AB", depends_on=["fail_b", "ok_a"], duration_ms=20),
    ]
    normalized, _ = validate_and_normalize_dag(tasks)
    pipeline = db.create_pipeline("Multi Failure", "", normalized)
    execution = db.create_execution(pipeline["id"])
    assert execution is not None

    result = asyncio.run(ExecutionEngine().run_execution(execution["id"]))
    assert result is not None
    assert result["status"] == ExecutionStatus.FAILED.value
    assert "Fail A" in (result["error_summary"] or "")
    assert "Fail B" in (result["error_summary"] or "")

    by_key = {t["task_key"]: t for t in result["tasks"]}
    assert by_key["init"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["fail_a"]["status"] == TaskStatus.FAILED.value
    assert by_key["fail_b"]["status"] == TaskStatus.FAILED.value
    assert by_key["ok_a"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["ok_b"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["down_a"]["status"] == TaskStatus.SKIPPED.value
    assert by_key["down_ab"]["status"] == TaskStatus.SKIPPED.value


def test_orphaned_execution_recovery(isolated_db):
    normalized, _ = validate_and_normalize_dag([TaskInput(key="t1", name="T1", duration_ms=50)])
    pipeline = db.create_pipeline("Crash Sim", "", normalized)
    ex1 = db.create_execution(pipeline["id"])
    ex2 = db.create_execution(pipeline["id"])
    assert ex1 and ex2

    db.update_execution(ex1["id"], status=ExecutionStatus.RUNNING)
    db.update_execution_task(ex1["id"], "t1", status=TaskStatus.RUNNING)

    recovered = db.recover_orphaned_executions()
    assert recovered == 2

    for eid in (ex1["id"], ex2["id"]):
        detail = db.get_execution(eid)
        assert detail is not None
        assert detail["status"] == ExecutionStatus.FAILED.value
        assert "restarted" in (detail["error_summary"] or "").lower()
        assert all(t["status"] == TaskStatus.FAILED.value for t in detail["tasks"])


def test_api_rapid_trigger_burst(tmp_path, monkeypatch):
    db_file = tmp_path / "burst_api.db"
    monkeypatch.setenv("FLOWDAG_DB_PATH", str(db_file))
    with TestClient(app) as client:
        create_res = client.post(
            "/api/pipelines",
            json={
                "name": "Burst Pipeline",
                "tasks": [
                    {"key": "s1", "name": "Step 1", "duration_ms": 20},
                    {"key": "s2", "name": "Step 2", "depends_on": ["s1"], "duration_ms": 20},
                ],
            },
        )
        assert create_res.status_code == 201
        pid = create_res.json()["id"]

        exec_ids = []
        for _ in range(8):
            res = client.post(f"/api/pipelines/{pid}/executions")
            assert res.status_code == 202
            exec_ids.append(res.json()["id"])

        for eid in exec_ids:
            final_status = None
            for _ in range(40):
                r = client.get(f"/api/executions/{eid}")
                assert r.status_code == 200
                final_status = r.json()["status"]
                if final_status in ("SUCCEEDED", "FAILED"):
                    break
                time.sleep(0.05)
            assert final_status == "SUCCEEDED"
