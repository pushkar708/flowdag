from __future__ import annotations

import asyncio
import time
from typing import Any

from app import db
from app.dag import build_downstream_map, get_transitive_dependents
from app.events import broadcaster
from app.models import ExecutionStatus, TaskStatus


class ExecutionEngine:
    """Async DAG execution engine with parallel dispatch, retries, and cancellation."""

    def __init__(self) -> None:
        self._active_executions: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}

    def enqueue(self, execution_id: str) -> None:
        """Schedule an execution to run concurrently on the current event loop."""
        cancel_event = asyncio.Event()
        self._cancel_events[execution_id] = cancel_event
        task = asyncio.create_task(
            self._run_execution_safely(execution_id, cancel_event),
            name=f"execution-{execution_id}",
        )
        self._active_executions[execution_id] = task

        def _cleanup(_: asyncio.Task[None]) -> None:
            self._active_executions.pop(execution_id, None)
            self._cancel_events.pop(execution_id, None)

        task.add_done_callback(_cleanup)

    def request_cancel(self, execution_id: str) -> bool:
        """Signal an in-flight execution to cancel. Returns True if signaled."""
        event = self._cancel_events.get(execution_id)
        if not event:
            return False
        event.set()
        return True

    async def cancel_for_pipeline(self, pipeline_id: str) -> None:
        """Request cancellation for any active executions belonging to a pipeline."""
        active_ids = db.get_active_execution_ids_for_pipeline(pipeline_id)
        tasks_to_await: list[asyncio.Task[None]] = []
        for eid in active_ids:
            self.request_cancel(eid)
            aio_task = self._active_executions.get(eid)
            if aio_task:
                tasks_to_await.append(aio_task)
        if tasks_to_await:
            await asyncio.gather(*tasks_to_await, return_exceptions=True)

    async def wait_for_all(self) -> None:
        if self._active_executions:
            await asyncio.gather(*list(self._active_executions.values()), return_exceptions=True)

    async def _sleep_interruptible(self, seconds: float, cancel_event: asyncio.Event) -> bool:
        """Sleep up to `seconds`. Returns True if interrupted by cancel_event."""
        if seconds <= 0:
            return cancel_event.is_set()
        try:
            await asyncio.wait_for(cancel_event.wait(), timeout=seconds)
            return True
        except asyncio.TimeoutError:
            return False

    async def _run_execution_safely(
        self,
        execution_id: str,
        cancel_event: asyncio.Event,
    ) -> None:
        try:
            await self.run_execution(execution_id, cancel_event=cancel_event)
        except asyncio.CancelledError:
            await self._finalize_cancelled(execution_id, None)
        except Exception as exc:
            now = db.utc_now_iso()
            summary = db.update_execution(
                execution_id,
                status=ExecutionStatus.FAILED,
                finished_at=now,
                error_summary=f"Unexpected engine error: {exc}",
            )
            if summary:
                await broadcaster.publish("execution.updated", summary)

    async def _finalize_cancelled(
        self,
        execution_id: str,
        exec_start_mono: float | None,
    ) -> dict[str, Any] | None:
        now = db.utc_now_iso()
        current = db.get_execution(execution_id)
        if not current:
            return None

        for task in current["tasks"]:
            if task["status"] in (
                TaskStatus.PENDING.value,
                TaskStatus.QUEUED.value,
                TaskStatus.RUNNING.value,
            ):
                row = db.update_execution_task(
                    execution_id,
                    task["task_key"],
                    status=TaskStatus.CANCELLED,
                    finished_at=now,
                    error_message="Cancelled by user.",
                )
                if row:
                    await broadcaster.publish("task.updated", row)

        duration_ms = (
            int((time.monotonic() - exec_start_mono) * 1000)
            if exec_start_mono is not None
            else 0
        )
        summary = db.update_execution(
            execution_id,
            status=ExecutionStatus.CANCELLED,
            finished_at=now,
            duration_ms=duration_ms,
            error_summary="Cancelled by user.",
        )
        if summary:
            await broadcaster.publish("execution.updated", summary)
        return db.get_execution(execution_id)

    async def _execute_single_task(
        self,
        execution_id: str,
        task_data: dict[str, Any],
        cancel_event: asyncio.Event,
    ) -> tuple[str, str, str | None, int, int]:
        """Run a task with optional retries.

        Returns (task_key, outcome, error_message, elapsed_ms, attempt_count)
        where outcome is one of: 'SUCCEEDED', 'FAILED', 'CANCELLED'.
        """
        task_key = task_data["task_key"]
        task_name = task_data["task_name"]
        duration_sec = max(0, int(task_data.get("configured_duration_ms", 0))) / 1000.0
        max_retries = max(0, min(5, int(task_data.get("max_retries", 0))))
        should_fail = bool(task_data.get("should_fail"))
        fail_first_n = max(0, min(5, int(task_data.get("fail_first_n", 0))))
        configured_error = (
            task_data.get("error_message")
            or f"Task '{task_name}' failed during execution."
        )

        start_mono = time.monotonic()
        total_attempts = 1 + max_retries

        for attempt in range(1, total_attempts + 1):
            if cancel_event.is_set():
                elapsed_ms = int((time.monotonic() - start_mono) * 1000)
                return task_key, "CANCELLED", "Cancelled by user.", elapsed_ms, attempt

            row = db.update_execution_task(
                execution_id,
                task_key,
                status=TaskStatus.RUNNING,
                attempt=attempt,
                error_message=(
                    f"Retry attempt {attempt} of {total_attempts}..."
                    if attempt > 1
                    else None
                ),
            )
            if row:
                await broadcaster.publish("task.updated", row)

            attempt_should_fail = should_fail or (attempt <= fail_first_n)
            sleep_sec = min(duration_sec, 1.5) if (attempt_should_fail and duration_sec > 0) else duration_sec
            cancelled = await self._sleep_interruptible(sleep_sec, cancel_event)
            if cancelled:
                elapsed_ms = int((time.monotonic() - start_mono) * 1000)
                return task_key, "CANCELLED", "Cancelled by user.", elapsed_ms, attempt

            if not attempt_should_fail:
                elapsed_ms = int((time.monotonic() - start_mono) * 1000)
                return task_key, "SUCCEEDED", None, elapsed_ms, attempt

            # Attempt failed; retry with capped exponential backoff if attempts remain
            if attempt < total_attempts:
                backoff_sec = min(0.25 * (2 ** (attempt - 1)), 2.0)
                retry_msg = (
                    f"Attempt {attempt}/{total_attempts} failed: {configured_error} "
                    f"Retrying in {int(backoff_sec * 1000)} ms..."
                )
                row = db.update_execution_task(
                    execution_id,
                    task_key,
                    status=TaskStatus.RUNNING,
                    attempt=attempt,
                    error_message=retry_msg,
                )
                if row:
                    await broadcaster.publish("task.updated", row)
                if await self._sleep_interruptible(backoff_sec, cancel_event):
                    elapsed_ms = int((time.monotonic() - start_mono) * 1000)
                    return task_key, "CANCELLED", "Cancelled by user.", elapsed_ms, attempt

        elapsed_ms = int((time.monotonic() - start_mono) * 1000)
        final_err = (
            f"{configured_error} (failed after {total_attempts} attempts)"
            if max_retries > 0
            else configured_error
        )
        return task_key, "FAILED", final_err, elapsed_ms, total_attempts

    async def run_execution(
        self,
        execution_id: str,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> dict[str, Any] | None:
        if cancel_event is None:
            cancel_event = asyncio.Event()
            self._cancel_events[execution_id] = cancel_event

        execution = db.get_execution(execution_id)
        if not execution:
            return None

        # Check cancel race before starting any work
        if cancel_event.is_set():
            return await self._finalize_cancelled(execution_id, None)

        tasks: list[dict[str, Any]] = execution["tasks"]
        if not tasks:
            now = db.utc_now_iso()
            updated = db.update_execution(
                execution_id,
                status=ExecutionStatus.SUCCEEDED,
                started_at=now,
                finished_at=now,
                duration_ms=0,
            )
            if updated:
                await broadcaster.publish("execution.updated", updated)
            return db.get_execution(execution_id)

        exec_start_mono = time.monotonic()
        exec_started_at = db.utc_now_iso()
        summary = db.update_execution(
            execution_id,
            status=ExecutionStatus.RUNNING,
            started_at=exec_started_at,
        )
        if summary:
            await broadcaster.publish("execution.updated", summary)

        task_by_key: dict[str, dict[str, Any]] = {t["task_key"]: t for t in tasks}
        deps_map: dict[str, list[str]] = {t["task_key"]: list(t["depends_on"]) for t in tasks}
        keys = list(task_by_key.keys())
        downstream_map = build_downstream_map(keys, deps_map)

        status_map: dict[str, TaskStatus] = {k: TaskStatus.PENDING for k in keys}
        failed_tasks: list[tuple[str, str]] = []
        in_flight: dict[asyncio.Task[tuple[str, str, str | None, int, int]], str] = {}

        async def dispatch_ready_tasks() -> None:
            if cancel_event.is_set():
                return
            for key in keys:
                if status_map[key] != TaskStatus.PENDING:
                    continue
                if all(status_map[dep] == TaskStatus.SUCCEEDED for dep in deps_map[key]):
                    status_map[key] = TaskStatus.RUNNING
                    task_started = db.utc_now_iso()
                    row = db.update_execution_task(
                        execution_id,
                        key,
                        status=TaskStatus.RUNNING,
                        attempt=1,
                        started_at=task_started,
                    )
                    if row:
                        await broadcaster.publish("task.updated", row)
                    coro = self._execute_single_task(execution_id, task_by_key[key], cancel_event)
                    aio_task = asyncio.create_task(coro, name=f"{execution_id}:{key}")
                    in_flight[aio_task] = key

        await dispatch_ready_tasks()

        while in_flight:
            done, _ = await asyncio.wait(
                set(in_flight.keys()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for aio_task in done:
                key = in_flight.pop(aio_task)
                try:
                    _, outcome, err_msg, elapsed_ms, attempt_count = aio_task.result()
                except Exception as exc:
                    outcome, err_msg, elapsed_ms, attempt_count = "FAILED", str(exc), 0, 1

                finished_at = db.utc_now_iso()
                if outcome == "SUCCEEDED":
                    status_map[key] = TaskStatus.SUCCEEDED
                    success_note = (
                        f"Succeeded on attempt {attempt_count} (after retrying)."
                        if attempt_count > 1
                        else ""
                    )
                    row = db.update_execution_task(
                        execution_id,
                        key,
                        status=TaskStatus.SUCCEEDED,
                        attempt=attempt_count,
                        finished_at=finished_at,
                        duration_ms=elapsed_ms,
                        error_message=success_note,
                    )
                    if row:
                        await broadcaster.publish("task.updated", row)
                elif outcome == "CANCELLED":
                    status_map[key] = TaskStatus.CANCELLED
                    row = db.update_execution_task(
                        execution_id,
                        key,
                        status=TaskStatus.CANCELLED,
                        attempt=attempt_count,
                        finished_at=finished_at,
                        duration_ms=elapsed_ms,
                        error_message="Cancelled by user.",
                    )
                    if row:
                        await broadcaster.publish("task.updated", row)
                else:
                    status_map[key] = TaskStatus.FAILED
                    final_err = err_msg or "Task failed."
                    failed_tasks.append((task_by_key[key]["task_name"], final_err))
                    row = db.update_execution_task(
                        execution_id,
                        key,
                        status=TaskStatus.FAILED,
                        attempt=attempt_count,
                        finished_at=finished_at,
                        duration_ms=elapsed_ms,
                        error_message=final_err,
                    )
                    if row:
                        await broadcaster.publish("task.updated", row)

                    for dep_key in get_transitive_dependents(key, downstream_map):
                        if status_map[dep_key] == TaskStatus.PENDING:
                            status_map[dep_key] = TaskStatus.SKIPPED
                            skip_reason = (
                                f"Skipped due to upstream failure in '{task_by_key[key]['task_name']}'."
                            )
                            skipped_row = db.update_execution_task(
                                execution_id,
                                dep_key,
                                status=TaskStatus.SKIPPED,
                                finished_at=finished_at,
                                duration_ms=0,
                                error_message=skip_reason,
                            )
                            if skipped_row:
                                await broadcaster.publish("task.updated", skipped_row)

            await dispatch_ready_tasks()

        if cancel_event.is_set():
            return await self._finalize_cancelled(execution_id, exec_start_mono)

        total_duration_ms = int((time.monotonic() - exec_start_mono) * 1000)
        exec_finished_at = db.utc_now_iso()

        if failed_tasks:
            final_status = ExecutionStatus.FAILED
            names = ", ".join(name for name, _ in failed_tasks)
            error_summary = f"{len(failed_tasks)} task(s) failed: {names}."
        else:
            final_status = ExecutionStatus.SUCCEEDED
            error_summary = None

        final_summary = db.update_execution(
            execution_id,
            status=final_status,
            finished_at=exec_finished_at,
            duration_ms=total_duration_ms,
            error_summary=error_summary,
        )
        if final_summary:
            await broadcaster.publish("execution.updated", final_summary)

        return db.get_execution(execution_id)


engine = ExecutionEngine()
