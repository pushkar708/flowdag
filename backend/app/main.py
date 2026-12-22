from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app import db
from app.config import CORS_ORIGINS
from app.dag import DAGValidationError, validate_and_normalize_dag
from app.engine import engine
from app.events import broadcaster
from app.models import (
    ExecutionDetailOut,
    ExecutionStatus,
    ExecutionSummaryOut,
    PipelineCreate,
    PipelineDetailOut,
    PipelineSummaryOut,
    TERMINAL_EXECUTION_STATUSES,
)
from app.seed import seed_if_empty


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    db.recover_orphaned_executions()
    seed_if_empty()
    yield
    await engine.wait_for_all()


app = FastAPI(
    title="FlowDAG - Workflow Automation API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_pipeline_or_404(pipeline_id: str) -> dict:
    pipeline = db.get_pipeline(pipeline_id)
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found.")
    return pipeline


def _get_execution_or_404(execution_id: str) -> dict:
    execution = db.get_execution(execution_id)
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found.")
    return execution


@app.exception_handler(DAGValidationError)
async def dag_validation_handler(_request: Request, exc: DAGValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"error": exc.message, "details": exc.details},
    )


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/events")
async def stream_events() -> StreamingResponse:
    return StreamingResponse(
        broadcaster.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/pipelines", response_model=list[PipelineSummaryOut])
async def list_pipelines() -> list[dict]:
    return db.list_pipelines()


@app.post(
    "/api/pipelines",
    response_model=PipelineDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_pipeline(payload: PipelineCreate) -> dict:
    normalized, _ = validate_and_normalize_dag(payload.tasks)
    pipeline = db.create_pipeline(payload.name, payload.description, normalized)
    await broadcaster.publish(
        "pipeline.created",
        {
            "id": pipeline["id"],
            "name": pipeline["name"],
            "task_count": len(pipeline["tasks"]),
        },
    )
    return pipeline


@app.get("/api/pipelines/{pipeline_id}", response_model=PipelineDetailOut)
async def get_pipeline(pipeline_id: str) -> dict:
    return _get_pipeline_or_404(pipeline_id)


@app.put("/api/pipelines/{pipeline_id}", response_model=PipelineDetailOut)
async def update_pipeline(pipeline_id: str, payload: PipelineCreate) -> dict:
    normalized, _ = validate_and_normalize_dag(payload.tasks)
    pipeline = db.update_pipeline(
        pipeline_id,
        payload.name,
        payload.description,
        normalized,
    )
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found.")
    await broadcaster.publish(
        "pipeline.updated",
        {
            "id": pipeline["id"],
            "name": pipeline["name"],
            "task_count": len(pipeline["tasks"]),
        },
    )
    return pipeline


@app.delete("/api/pipelines/{pipeline_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_pipeline(pipeline_id: str) -> None:
    _get_pipeline_or_404(pipeline_id)
    await engine.cancel_for_pipeline(pipeline_id)
    db.delete_pipeline(pipeline_id)
    await broadcaster.publish("pipeline.deleted", {"id": pipeline_id})


@app.post(
    "/api/pipelines/{pipeline_id}/executions",
    response_model=ExecutionDetailOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_execution(pipeline_id: str) -> dict:
    execution = db.create_execution(pipeline_id)
    if not execution:
        raise HTTPException(status_code=404, detail="Pipeline not found.")

    summary = {k: v for k, v in execution.items() if k != "tasks"}
    await broadcaster.publish("execution.updated", summary)
    engine.enqueue(execution["id"])
    return execution


@app.get(
    "/api/pipelines/{pipeline_id}/executions",
    response_model=list[ExecutionSummaryOut],
)
async def list_pipeline_executions(pipeline_id: str) -> list[dict]:
    _get_pipeline_or_404(pipeline_id)
    return db.list_executions_for_pipeline(pipeline_id)


@app.get("/api/executions/{execution_id}", response_model=ExecutionDetailOut)
async def get_execution(execution_id: str) -> dict:
    return _get_execution_or_404(execution_id)


@app.post("/api/executions/{execution_id}/cancel", response_model=ExecutionDetailOut)
async def cancel_execution(execution_id: str) -> dict:
    execution = _get_execution_or_404(execution_id)
    current_status = ExecutionStatus(execution["status"])
    if current_status in TERMINAL_EXECUTION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Execution is already {current_status.value} and cannot be cancelled.",
        )

    signaled = engine.request_cancel(execution_id)
    if not signaled:
        # Handle race where status in DB is QUEUED/RUNNING but worker task has exited
        now = db.utc_now_iso()
        summary = db.update_execution(
            execution_id,
            status=ExecutionStatus.CANCELLED,
            finished_at=now,
            error_summary="Cancelled by user.",
        )
        if summary:
            await broadcaster.publish("execution.updated", summary)
    return _get_execution_or_404(execution_id)
