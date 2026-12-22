from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT_DIR / "data" / "flowdag.db"
EXECUTION_HISTORY_LIMIT = 50
SSE_QUEUE_MAX_SIZE = 256
SSE_HEARTBEAT_SECONDS = 15.0

CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def get_db_path() -> Path:
    override = os.getenv("FLOWDAG_DB_PATH")
    if override:
        return Path(override)
    return DEFAULT_DB_PATH
