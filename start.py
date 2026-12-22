#!/usr/bin/env python3
"""Start the FastAPI backend and React frontend with a single command.

Uses backend/.venv for Python dependencies and installs frontend packages if
needed. Stop both processes with Ctrl+C.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
VENV_DIR = BACKEND_DIR / ".venv"


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def ensure_backend_venv() -> Path:
    py = venv_python()
    marker = VENV_DIR / ".deps_installed"
    req_file = BACKEND_DIR / "requirements.txt"

    if not py.exists():
        print("[setup] Creating backend virtual environment...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)

    if not marker.exists() or marker.stat().st_mtime < req_file.stat().st_mtime:
        print("[setup] Installing backend dependencies...")
        subprocess.run(
            [str(py), "-m", "pip", "install", "--quiet", "-r", str(req_file)],
            check=True,
        )
        marker.touch()

    return py


def ensure_frontend_deps() -> str:
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm was not found in PATH. Install Node.js 18 or newer.")

    if not (FRONTEND_DIR / "node_modules").exists():
        print("[setup] Installing frontend dependencies...")
        subprocess.run([npm, "install"], cwd=FRONTEND_DIR, check=True)

    return npm


def terminate_process(proc: subprocess.Popen, name: str) -> None:
    if proc.poll() is not None:
        return
    print(f"[shutdown] Stopping {name}...")
    try:
        if os.name != "nt":
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        else:
            proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            if os.name != "nt":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except Exception:
            pass


def main() -> int:
    py = ensure_backend_venv()
    npm = ensure_frontend_deps()

    popen_kwargs: dict = {}
    if os.name != "nt":
        popen_kwargs["preexec_fn"] = os.setsid

    print("[start] Backend API: http://127.0.0.1:8000 (docs: /docs)")
    backend_proc = subprocess.Popen(
        [
            str(py),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
            "--reload",
        ],
        cwd=BACKEND_DIR,
        **popen_kwargs,
    )

    print("[start] Frontend UI: http://localhost:5173")
    frontend_proc = subprocess.Popen(
        [npm, "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"],
        cwd=FRONTEND_DIR,
        **popen_kwargs,
    )

    try:
        while True:
            b_code = backend_proc.poll()
            f_code = frontend_proc.poll()
            if b_code is not None:
                print(f"[error] Backend exited with code {b_code}")
                return b_code or 1
            if f_code is not None:
                print(f"[error] Frontend exited with code {f_code}")
                return f_code or 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[shutdown] Caught Ctrl+C.")
    finally:
        terminate_process(frontend_proc, "frontend")
        terminate_process(backend_proc, "backend")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
