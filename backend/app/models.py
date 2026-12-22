from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class ExecutionStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


TERMINAL_EXECUTION_STATUSES = {
    ExecutionStatus.SUCCEEDED,
    ExecutionStatus.FAILED,
    ExecutionStatus.CANCELLED,
}


class TaskInput(BaseModel):
    key: Optional[str] = Field(
        default=None,
        max_length=80,
        description="Unique task identifier within the pipeline. Auto-generated from name if omitted.",
    )
    name: str = Field(..., min_length=1, max_length=120)
    depends_on: list[str] = Field(default_factory=list, max_length=100)
    duration_ms: int = Field(default=1000, ge=0, le=60000)
    max_retries: int = Field(default=0, ge=0, le=5)
    should_fail: bool = Field(default=False)
    fail_first_n: int = Field(
        default=0,
        ge=0,
        le=5,
        description="Fail the first N attempts before succeeding (useful for testing retries).",
    )
    error_message: Optional[str] = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Task name cannot be blank.")
        return value.strip()


class PipelineCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    tasks: list[TaskInput] = Field(..., min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Pipeline name cannot be blank.")
        return value.strip()


class PipelineTaskOut(BaseModel):
    id: str
    key: str
    name: str
    depends_on: list[str]
    duration_ms: int
    max_retries: int = 0
    should_fail: bool
    fail_first_n: int = 0
    error_message: Optional[str] = None
    layer: int = 0


class ExecutionSummaryOut(BaseModel):
    id: str
    pipeline_id: str
    pipeline_name: Optional[str] = None
    status: ExecutionStatus
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    duration_ms: Optional[int] = None
    error_summary: Optional[str] = None


class ExecutionTaskOut(BaseModel):
    id: str
    execution_id: str
    task_key: str
    task_name: str
    depends_on: list[str]
    status: TaskStatus
    layer: int = 0
    attempt: int = 0
    max_retries: int = 0
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    duration_ms: Optional[int] = None
    configured_duration_ms: int = 0
    should_fail: bool = False
    fail_first_n: int = 0
    error_message: Optional[str] = None


class ExecutionDetailOut(ExecutionSummaryOut):
    tasks: list[ExecutionTaskOut]


class PipelineSummaryOut(BaseModel):
    id: str
    name: str
    description: str
    task_count: int
    created_at: str
    updated_at: str
    latest_execution: Optional[ExecutionSummaryOut] = None


class PipelineDetailOut(BaseModel):
    id: str
    name: str
    description: str
    created_at: str
    updated_at: str
    tasks: list[PipelineTaskOut]
    executions: list[ExecutionSummaryOut]
