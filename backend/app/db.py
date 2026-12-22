from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from app.config import EXECUTION_HISTORY_LIMIT, get_db_path
from app.dag import NormalizedTask, compute_topological_order_and_layers
from app.models import ExecutionStatus, TaskStatus

_lock = threading.RLock()

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS pipelines (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_tasks (
    id TEXT PRIMARY KEY,
    pipeline_id TEXT NOT NULL,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 1000,
    max_retries INTEGER NOT NULL DEFAULT 0,
    should_fail INTEGER NOT NULL DEFAULT 0,
    fail_first_n INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(id) ON DELETE CASCADE,
    UNIQUE (pipeline_id, key)
);

CREATE TABLE IF NOT EXISTS pipeline_task_deps (
    pipeline_id TEXT NOT NULL,
    task_key TEXT NOT NULL,
    depends_on_key TEXT NOT NULL,
    PRIMARY KEY (pipeline_id, task_key, depends_on_key),
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY,
    pipeline_id TEXT NOT NULL,
    pipeline_name TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    duration_ms INTEGER,
    error_summary TEXT,
    FOREIGN KEY (pipeline_id) REFERENCES pipelines(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS execution_tasks (
    id TEXT PRIMARY KEY,
    execution_id TEXT NOT NULL,
    task_key TEXT NOT NULL,
    task_name TEXT NOT NULL,
    depends_on_json TEXT NOT NULL,
    status TEXT NOT NULL,
    layer INTEGER NOT NULL DEFAULT 0,
    attempt INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    finished_at TEXT,
    duration_ms INTEGER,
    configured_duration_ms INTEGER NOT NULL DEFAULT 1000,
    should_fail INTEGER NOT NULL DEFAULT 0,
    fail_first_n INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    FOREIGN KEY (execution_id) REFERENCES executions(id) ON DELETE CASCADE,
    UNIQUE (execution_id, task_key)
);

CREATE INDEX IF NOT EXISTS idx_executions_pipeline_created
    ON executions(pipeline_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_execution_tasks_execution
    ON execution_tasks(execution_id);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


_ALLOWED_TABLES = {"executions", "execution_tasks"}
_COL_RE = re.compile(r"^[a-z_]+$")


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_db() -> None:
    with _lock:
        conn = get_connection()
        try:
            with conn:
                conn.executescript(SCHEMA_SQL)
                # Additive migrations for existing local SQLite databases
                _ensure_column(conn, "pipeline_tasks", "max_retries", "INTEGER NOT NULL DEFAULT 0")
                _ensure_column(conn, "pipeline_tasks", "fail_first_n", "INTEGER NOT NULL DEFAULT 0")
                _ensure_column(conn, "execution_tasks", "attempt", "INTEGER NOT NULL DEFAULT 0")
                _ensure_column(conn, "execution_tasks", "max_retries", "INTEGER NOT NULL DEFAULT 0")
                _ensure_column(conn, "execution_tasks", "fail_first_n", "INTEGER NOT NULL DEFAULT 0")
        finally:
            conn.close()


def _row_to_execution_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "pipeline_id": row["pipeline_id"],
        "pipeline_name": row["pipeline_name"],
        "status": row["status"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "duration_ms": row["duration_ms"],
        "error_summary": row["error_summary"],
    }


def _row_to_execution_task(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "execution_id": row["execution_id"],
        "task_key": row["task_key"],
        "task_name": row["task_name"],
        "depends_on": json.loads(row["depends_on_json"]),
        "status": row["status"],
        "layer": row["layer"],
        "attempt": row["attempt"],
        "max_retries": row["max_retries"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "duration_ms": row["duration_ms"],
        "configured_duration_ms": row["configured_duration_ms"],
        "should_fail": bool(row["should_fail"]),
        "fail_first_n": row["fail_first_n"],
        "error_message": row["error_message"],
    }


def _load_pipeline_graph(
    conn: sqlite3.Connection,
    pipeline_id: str,
) -> tuple[sqlite3.Row | None, list[sqlite3.Row], dict[str, list[str]], dict[str, int]]:
    pipeline_row = conn.execute(
        "SELECT * FROM pipelines WHERE id = ?", (pipeline_id,)
    ).fetchone()
    if not pipeline_row:
        return None, [], {}, {}

    task_rows = conn.execute(
        """
        SELECT * FROM pipeline_tasks
        WHERE pipeline_id = ?
        ORDER BY position ASC
        """,
        (pipeline_id,),
    ).fetchall()
    dep_rows = conn.execute(
        "SELECT task_key, depends_on_key FROM pipeline_task_deps WHERE pipeline_id = ?",
        (pipeline_id,),
    ).fetchall()

    deps_map: dict[str, list[str]] = {r["key"]: [] for r in task_rows}
    for d in dep_rows:
        deps_map.setdefault(d["task_key"], []).append(d["depends_on_key"])

    keys = [r["key"] for r in task_rows]
    layers: dict[str, int] = {}
    if keys:
        _, layers = compute_topological_order_and_layers(keys, deps_map)

    return pipeline_row, task_rows, deps_map, layers


def _update_row(
    table: str,
    where_clause: str,
    where_params: tuple[Any, ...],
    updates: dict[str, Any],
) -> sqlite3.Row | None:
    if table not in _ALLOWED_TABLES:
        raise ValueError(f"Unsupported table: {table}")
    filtered = {k: v for k, v in updates.items() if v is not None}
    for col in filtered:
        if not _COL_RE.match(col):
            raise ValueError(f"Invalid column name: {col}")
    with _lock:
        conn = get_connection()
        try:
            if filtered:
                assignments = ", ".join(f"{col} = ?" for col in filtered.keys())
                params = tuple(filtered.values()) + where_params
                with conn:
                    conn.execute(
                        f"UPDATE {table} SET {assignments} WHERE {where_clause}",
                        params,
                    )
            return conn.execute(
                f"SELECT * FROM {table} WHERE {where_clause}",
                where_params,
            ).fetchone()
        finally:
            conn.close()


def recover_orphaned_executions() -> int:
    """Mark executions stuck in QUEUED or RUNNING after restart as FAILED."""
    now = utc_now_iso()
    with _lock:
        conn = get_connection()
        try:
            with conn:
                rows = conn.execute(
                    "SELECT id FROM executions WHERE status IN (?, ?)",
                    (ExecutionStatus.QUEUED.value, ExecutionStatus.RUNNING.value),
                ).fetchall()
                if not rows:
                    return 0

                for row in rows:
                    exec_id = row["id"]
                    conn.execute(
                        """
                        UPDATE executions
                        SET status = ?, finished_at = ?, error_summary = ?
                        WHERE id = ?
                        """,
                        (
                            ExecutionStatus.FAILED.value,
                            now,
                            "Server restarted before execution completed.",
                            exec_id,
                        ),
                    )
                    conn.execute(
                        """
                        UPDATE execution_tasks
                        SET status = ?, finished_at = ?, error_message = ?
                        WHERE execution_id = ? AND status IN (?, ?, ?)
                        """,
                        (
                            TaskStatus.FAILED.value,
                            now,
                            "Aborted due to server restart.",
                            exec_id,
                            TaskStatus.RUNNING.value,
                            TaskStatus.QUEUED.value,
                            TaskStatus.PENDING.value,
                        ),
                    )
                return len(rows)
        finally:
            conn.close()


def _replace_pipeline_tasks(
    conn: sqlite3.Connection,
    pipeline_id: str,
    tasks: list[NormalizedTask],
) -> None:
    conn.execute("DELETE FROM pipeline_task_deps WHERE pipeline_id = ?", (pipeline_id,))
    conn.execute("DELETE FROM pipeline_tasks WHERE pipeline_id = ?", (pipeline_id,))
    for idx, task in enumerate(tasks):
        conn.execute(
            """
            INSERT INTO pipeline_tasks
            (id, pipeline_id, key, name, duration_ms, max_retries, should_fail, fail_first_n, error_message, position)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                pipeline_id,
                task.key,
                task.name,
                task.duration_ms,
                task.max_retries,
                1 if task.should_fail else 0,
                task.fail_first_n,
                task.error_message,
                idx,
            ),
        )
        for dep_key in task.depends_on:
            conn.execute(
                """
                INSERT INTO pipeline_task_deps (pipeline_id, task_key, depends_on_key)
                VALUES (?, ?, ?)
                """,
                (pipeline_id, task.key, dep_key),
            )


def create_pipeline(
    name: str,
    description: str,
    tasks: list[NormalizedTask],
) -> dict[str, Any]:
    pipeline_id = str(uuid.uuid4())
    now = utc_now_iso()

    with _lock:
        conn = get_connection()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO pipelines (id, name, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (pipeline_id, name.strip(), description.strip(), now, now),
                )
                _replace_pipeline_tasks(conn, pipeline_id, tasks)
        finally:
            conn.close()

    detail = get_pipeline(pipeline_id)
    assert detail is not None
    return detail


def update_pipeline(
    pipeline_id: str,
    name: str,
    description: str,
    tasks: list[NormalizedTask],
) -> dict[str, Any] | None:
    now = utc_now_iso()
    with _lock:
        conn = get_connection()
        try:
            with conn:
                cur = conn.execute(
                    """
                    UPDATE pipelines
                    SET name = ?, description = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (name.strip(), description.strip(), now, pipeline_id),
                )
                if cur.rowcount == 0:
                    return None
                _replace_pipeline_tasks(conn, pipeline_id, tasks)
        finally:
            conn.close()

    return get_pipeline(pipeline_id)


def list_pipelines() -> list[dict[str, Any]]:
    with _lock:
        conn = get_connection()
        try:
            pipelines = conn.execute(
                "SELECT * FROM pipelines ORDER BY created_at DESC"
            ).fetchall()
            result: list[dict[str, Any]] = []
            for p in pipelines:
                task_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM pipeline_tasks WHERE pipeline_id = ?",
                    (p["id"],),
                ).fetchone()["c"]
                latest_exec = conn.execute(
                    """
                    SELECT * FROM executions
                    WHERE pipeline_id = ?
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (p["id"],),
                ).fetchone()
                result.append(
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "description": p["description"],
                        "task_count": task_count,
                        "created_at": p["created_at"],
                        "updated_at": p["updated_at"],
                        "latest_execution": _row_to_execution_summary(latest_exec)
                        if latest_exec
                        else None,
                    }
                )
            return result
        finally:
            conn.close()


def get_pipeline(pipeline_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = get_connection()
        try:
            p, task_rows, deps_map, layers = _load_pipeline_graph(conn, pipeline_id)
            if not p:
                return None

            tasks = [
                {
                    "id": r["id"],
                    "key": r["key"],
                    "name": r["name"],
                    "depends_on": deps_map.get(r["key"], []),
                    "duration_ms": r["duration_ms"],
                    "max_retries": r["max_retries"],
                    "should_fail": bool(r["should_fail"]),
                    "fail_first_n": r["fail_first_n"],
                    "error_message": r["error_message"],
                    "layer": layers.get(r["key"], 0),
                }
                for r in task_rows
            ]

            exec_rows = conn.execute(
                """
                SELECT * FROM executions
                WHERE pipeline_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (pipeline_id, EXECUTION_HISTORY_LIMIT),
            ).fetchall()

            return {
                "id": p["id"],
                "name": p["name"],
                "description": p["description"],
                "created_at": p["created_at"],
                "updated_at": p["updated_at"],
                "tasks": tasks,
                "executions": [_row_to_execution_summary(r) for r in exec_rows],
            }
        finally:
            conn.close()


def delete_pipeline(pipeline_id: str) -> bool:
    with _lock:
        conn = get_connection()
        try:
            with conn:
                cur = conn.execute("DELETE FROM pipelines WHERE id = ?", (pipeline_id,))
                return cur.rowcount > 0
        finally:
            conn.close()


def create_execution(pipeline_id: str) -> dict[str, Any] | None:
    """Create a QUEUED execution and snapshot pipeline tasks atomically."""
    with _lock:
        conn = get_connection()
        try:
            p, task_rows, deps_map, layers = _load_pipeline_graph(conn, pipeline_id)
            if not p:
                return None

            execution_id = str(uuid.uuid4())
            now = utc_now_iso()

            with conn:
                conn.execute(
                    """
                    INSERT INTO executions
                    (id, pipeline_id, pipeline_name, status, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        execution_id,
                        pipeline_id,
                        p["name"],
                        ExecutionStatus.QUEUED.value,
                        now,
                    ),
                )
                for r in task_rows:
                    conn.execute(
                        """
                        INSERT INTO execution_tasks
                        (id, execution_id, task_key, task_name, depends_on_json,
                         status, layer, attempt, max_retries, configured_duration_ms,
                         should_fail, fail_first_n, error_message)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(uuid.uuid4()),
                            execution_id,
                            r["key"],
                            r["name"],
                            json.dumps(deps_map.get(r["key"], [])),
                            TaskStatus.PENDING.value,
                            layers.get(r["key"], 0),
                            0,
                            r["max_retries"],
                            r["duration_ms"],
                            r["should_fail"],
                            r["fail_first_n"],
                            r["error_message"],
                        ),
                    )
        finally:
            conn.close()

    return get_execution(execution_id)


def get_execution(execution_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = get_connection()
        try:
            ex = conn.execute(
                "SELECT * FROM executions WHERE id = ?", (execution_id,)
            ).fetchone()
            if not ex:
                return None
            task_rows = conn.execute(
                """
                SELECT * FROM execution_tasks
                WHERE execution_id = ?
                ORDER BY layer ASC, task_name ASC
                """,
                (execution_id,),
            ).fetchall()
            data = _row_to_execution_summary(ex)
            data["tasks"] = [_row_to_execution_task(r) for r in task_rows]
            return data
        finally:
            conn.close()


def list_executions_for_pipeline(pipeline_id: str) -> list[dict[str, Any]]:
    with _lock:
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT * FROM executions
                WHERE pipeline_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (pipeline_id, EXECUTION_HISTORY_LIMIT),
            ).fetchall()
            return [_row_to_execution_summary(r) for r in rows]
        finally:
            conn.close()


def update_execution(
    execution_id: str,
    *,
    status: ExecutionStatus | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
    duration_ms: int | None = None,
    error_summary: str | None = None,
) -> dict[str, Any] | None:
    row = _update_row(
        "executions",
        "id = ?",
        (execution_id,),
        {
            "status": status.value if status is not None else None,
            "started_at": started_at,
            "finished_at": finished_at,
            "duration_ms": duration_ms,
            "error_summary": error_summary,
        },
    )
    return _row_to_execution_summary(row) if row else None


def update_execution_task(
    execution_id: str,
    task_key: str,
    *,
    status: TaskStatus | None = None,
    attempt: int | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
    duration_ms: int | None = None,
    error_message: str | None = None,
) -> dict[str, Any] | None:
    row = _update_row(
        "execution_tasks",
        "execution_id = ? AND task_key = ?",
        (execution_id, task_key),
        {
            "status": status.value if status is not None else None,
            "attempt": attempt,
            "started_at": started_at,
            "finished_at": finished_at,
            "duration_ms": duration_ms,
            "error_message": error_message,
        },
    )
    return _row_to_execution_task(row) if row else None


def get_active_execution_ids_for_pipeline(pipeline_id: str) -> list[str]:
    with _lock:
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT id FROM executions
                WHERE pipeline_id = ? AND status IN (?, ?)
                """,
                (pipeline_id, ExecutionStatus.QUEUED.value, ExecutionStatus.RUNNING.value),
            ).fetchall()
            return [r["id"] for r in rows]
        finally:
            conn.close()
