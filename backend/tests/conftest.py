from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def test_env_dir():
    with tempfile.TemporaryDirectory(prefix="crop_pytest_") as tmp:
        yield Path(tmp)


@pytest.fixture(scope="session")
def live_server_url(test_env_dir: Path):
    port = _find_free_port()
    db_path = test_env_dir / "test_crop.db"
    storage_dir = test_env_dir / "object_store"
    storage_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{BACKEND_DIR}"
    env["APP_ENV"] = "test"
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["STORAGE_BACKEND"] = "local"
    env["LOCAL_STORAGE_ROOT"] = str(storage_dir)
    env["TASK_BACKEND"] = "background"
    env["ENABLE_DEMO_SEED"] = "false"
    env["JWT_SECRET_KEY"] = "pytest_super_secret_key_minimum_32_characters_long_2026"

    log_file = test_env_dir / "uvicorn_test.log"
    log_fh = log_file.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                resp = httpx.get(f"{base_url}/api/health", timeout=2.0)
                if resp.status_code == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            log_fh.flush()
            raise RuntimeError(f"Test server failed to start:\n{log_file.read_text(encoding='utf-8')}")
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_fh.close()


@pytest.fixture()
def api_client(live_server_url: str):
    with httpx.Client(base_url=live_server_url, timeout=15.0) as client:
        yield client
