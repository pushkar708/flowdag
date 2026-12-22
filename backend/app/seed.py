from __future__ import annotations

from app import db
from app.dag import validate_and_normalize_dag
from app.models import TaskInput

SAMPLE_PIPELINES: list[dict] = [
    {
        "name": "Parallel ETL Pipeline",
        "description": "Fan-out/fan-in diamond workflow demonstrating concurrent transformation steps.",
        "tasks": [
            TaskInput(key="extract", name="Extract Raw Data", duration_ms=1200),
            TaskInput(key="clean_users", name="Clean Users", depends_on=["extract"], duration_ms=1800),
            TaskInput(key="clean_orders", name="Clean Orders", depends_on=["extract"], duration_ms=2400),
            TaskInput(key="enrich_geo", name="Enrich Geo Data", depends_on=["extract"], duration_ms=1500),
            TaskInput(
                key="aggregate",
                name="Join & Aggregate",
                depends_on=["clean_users", "clean_orders", "enrich_geo"],
                duration_ms=1400,
            ),
            TaskInput(key="publish", name="Publish Warehouse", depends_on=["aggregate"], duration_ms=1000),
        ],
    },
    {
        "name": "Genomics QC (With Failure)",
        "description": "Demonstrates graceful failure isolation: downstream tasks are skipped while independent branches finish.",
        "tasks": [
            TaskInput(key="ingest", name="Ingest FASTQ", duration_ms=1000),
            TaskInput(key="trim", name="Adapter Trimming", depends_on=["ingest"], duration_ms=1400),
            TaskInput(key="metadata", name="Verify Sample Metadata", depends_on=["ingest"], duration_ms=1800),
            TaskInput(
                key="align",
                name="Align Reads",
                depends_on=["trim"],
                duration_ms=1200,
                should_fail=True,
                error_message="Alignment index checksum mismatch on chromosome 12 (exit code 137).",
            ),
            TaskInput(key="call_variants", name="Call Variants", depends_on=["align"], duration_ms=1500),
            TaskInput(
                key="report",
                name="Generate QC Report",
                depends_on=["call_variants", "metadata"],
                duration_ms=900,
            ),
        ],
    },
    {
        "name": "CI Build & Release",
        "description": "Lint, parallel tests and build, integration suite, and staging deploy.",
        "tasks": [
            TaskInput(key="lint", name="Checkout & Lint", duration_ms=900),
            TaskInput(key="unit_tests", name="Unit Tests", depends_on=["lint"], duration_ms=2000),
            TaskInput(
                key="build_ui",
                name="Build Frontend",
                depends_on=["lint"],
                duration_ms=1000,
                max_retries=2,
                fail_first_n=1,
                error_message="Transient registry timeout while fetching packages.",
            ),
            TaskInput(
                key="integration",
                name="Integration Suite",
                depends_on=["unit_tests", "build_ui"],
                duration_ms=1800,
            ),
            TaskInput(key="deploy", name="Deploy Staging", depends_on=["integration"], duration_ms=1100),
        ],
    },
]


def seed_if_empty() -> None:
    if db.list_pipelines():
        return
    for sample in SAMPLE_PIPELINES:
        normalized, _ = validate_and_normalize_dag(sample["tasks"])
        db.create_pipeline(sample["name"], sample["description"], normalized)
