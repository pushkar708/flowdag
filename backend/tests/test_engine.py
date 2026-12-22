import asyncio
import time

import pytest

from app import db
from app.dag import validate_and_normalize_dag
from app.engine import ExecutionEngine
from app.models import ExecutionStatus, TaskInput, TaskStatus


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_flowdag.db"
    monkeypatch.setenv("FLOWDAG_DB_PATH", str(db_file))
    db.init_db()
    return db_file


def test_linear_chain_respects_order(isolated_db):
    tasks = [
        TaskInput(key="a", name="Step A", duration_ms=80),
        TaskInput(key="b", name="Step B", depends_on=["a"], duration_ms=80),
        TaskInput(key="c", name="Step C", depends_on=["b"], duration_ms=80),
    ]
    normalized, _ = validate_and_normalize_dag(tasks)
    pipeline = db.create_pipeline("Linear", "", normalized)
    execution = db.create_execution(pipeline["id"])
    assert execution is not None

    engine = ExecutionEngine()
    result = asyncio.run(engine.run_execution(execution["id"]))
    assert result is not None
    assert result["status"] == ExecutionStatus.SUCCEEDED.value

    by_key = {t["task_key"]: t for t in result["tasks"]}
    assert by_key["a"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["b"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["c"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["a"]["finished_at"] <= by_key["b"]["started_at"]
    assert by_key["b"]["finished_at"] <= by_key["c"]["started_at"]


def test_diamond_dag_runs_branches_concurrently(isolated_db):
    tasks = [
        TaskInput(key="root", name="Root", duration_ms=60),
        TaskInput(key="branch_1", name="Branch 1", depends_on=["root"], duration_ms=250),
        TaskInput(key="branch_2", name="Branch 2", depends_on=["root"], duration_ms=250),
        TaskInput(key="join", name="Join", depends_on=["branch_1", "branch_2"], duration_ms=60),
    ]
    normalized, _ = validate_and_normalize_dag(tasks)
    pipeline = db.create_pipeline("Diamond", "", normalized)
    execution = db.create_execution(pipeline["id"])
    assert execution is not None

    start = time.monotonic()
    engine = ExecutionEngine()
    result = asyncio.run(engine.run_execution(execution["id"]))
    elapsed_ms = (time.monotonic() - start) * 1000

    assert result is not None
    assert result["status"] == ExecutionStatus.SUCCEEDED.value
    # Sequential would be >= 620ms; concurrent should be comfortably under ~520ms
    assert elapsed_ms < 540, f"Expected parallel execution, took {elapsed_ms:.0f}ms"

    by_key = {t["task_key"]: t for t in result["tasks"]}
    assert by_key["branch_1"]["finished_at"] <= by_key["join"]["started_at"]
    assert by_key["branch_2"]["finished_at"] <= by_key["join"]["started_at"]


def test_failure_skips_downstream_and_lets_independent_branch_finish(isolated_db):
    tasks = [
        TaskInput(key="root", name="Root", duration_ms=40),
        TaskInput(
            key="bad",
            name="Failing Step",
            depends_on=["root"],
            duration_ms=50,
            should_fail=True,
            error_message="Boom!",
        ),
        TaskInput(key="good", name="Independent Step", depends_on=["root"], duration_ms=140),
        TaskInput(key="down", name="Downstream Of Bad", depends_on=["bad"], duration_ms=50),
        TaskInput(key="join", name="Final Join", depends_on=["down", "good"], duration_ms=50),
    ]
    normalized, _ = validate_and_normalize_dag(tasks)
    pipeline = db.create_pipeline("Failure Test", "", normalized)
    execution = db.create_execution(pipeline["id"])
    assert execution is not None

    engine = ExecutionEngine()
    result = asyncio.run(engine.run_execution(execution["id"]))
    assert result is not None
    assert result["status"] == ExecutionStatus.FAILED.value
    assert "Failing Step" in (result["error_summary"] or "")

    by_key = {t["task_key"]: t for t in result["tasks"]}
    assert by_key["root"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["bad"]["status"] == TaskStatus.FAILED.value
    assert by_key["bad"]["error_message"] == "Boom!"
    assert by_key["good"]["status"] == TaskStatus.SUCCEEDED.value
    assert by_key["down"]["status"] == TaskStatus.SKIPPED.value
    assert by_key["join"]["status"] == TaskStatus.SKIPPED.value
    assert "Failing Step" in (by_key["down"]["error_message"] or "")
