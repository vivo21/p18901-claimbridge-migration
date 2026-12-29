from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import httpx

ROOT = Path(__file__).resolve().parents[1]
LEGACY_DB = ROOT / "legacy" / "claimbridge.db"
FRONTEND_DIST = ROOT / "frontend" / "dist"
LEGACY_SHA256 = "466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b"


@dataclass
class Server:
    base_url: str
    db_path: Path
    legacy_path: Path
    work_dir: Path
    process: subprocess.Popen
    log_path: Path

    def log_tail(self, limit: int = 4000) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")[-limit:]
        except OSError:
            return ""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(base_url: str, process: subprocess.Popen, log_path: Path, health_path: str = "/api/health") -> None:
    deadline = time.time() + 30
    last_error = ""
    while time.time() < deadline:
        if process.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
            raise RuntimeError(f"server exited early with {process.returncode}\n{log[-4000:]}")
        try:
            response = httpx.get(base_url + health_path, timeout=1.5)
            if response.status_code == 200:
                return
            last_error = f"HTTP {response.status_code}"
        except Exception as exc:  # startup race or still binding
            last_error = repr(exc)
        time.sleep(0.15)
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    raise RuntimeError(f"server did not become ready: {last_error}\n{log[-4000:]}")


def _stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=8)


@contextmanager
def live_backend(legacy_db: Path | None = None, *, log_level: str = "warning") -> Iterator[Server]:
    work_dir = Path(tempfile.mkdtemp(prefix="claimbridge-verify-"))
    db_path = work_dir / "target.sqlite3"
    legacy_path = Path(legacy_db) if legacy_db is not None else LEGACY_DB
    port = _free_port()
    log_path = work_dir / "uvicorn.log"
    env = os.environ.copy()
    env.update(
        {
            "CLAIMBRIDGE_DB": str(db_path),
            "CLAIMBRIDGE_LEGACY_DB": str(legacy_path),
            "PYTHONUNBUFFERED": "1",
            "PYTHONPATH": str(ROOT / "backend") + os.pathsep + env.get("PYTHONPATH", ""),
        }
    )
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        str(ROOT / "backend"),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        log_level,
    ]
    log_file = log_path.open("w", encoding="utf-8")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log_file, stderr=subprocess.STDOUT, creationflags=creationflags)
    server = Server(f"http://127.0.0.1:{port}", db_path, legacy_path, work_dir, process, log_path)
    try:
        _wait_ready(server.base_url, process, log_path)
        yield server
    finally:
        _stop_process(process)
        log_file.close()
        shutil.rmtree(work_dir, ignore_errors=True)


@contextmanager
def live_legacy(legacy_db: Path | None = None) -> Iterator[str]:
    work_dir = Path(tempfile.mkdtemp(prefix="claimbridge-legacy-"))
    legacy_path = Path(legacy_db) if legacy_db is not None else LEGACY_DB
    port = _free_port()
    log_path = work_dir / "legacy.log"
    env = os.environ.copy()
    env.update({"CLAIMBRIDGE_LEGACY_DB": str(legacy_path), "PYTHONUNBUFFERED": "1", "PYTHONPATH": str(ROOT)})
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "legacy.server:app",
        "--app-dir",
        str(ROOT),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]
    log_file = log_path.open("w", encoding="utf-8")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log_file, stderr=subprocess.STDOUT, creationflags=creationflags)
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_ready(base_url, process, log_path, health_path="/health")
        yield base_url
    finally:
        _stop_process(process)
        log_file.close()
        shutil.rmtree(work_dir, ignore_errors=True)


def copy_legacy(destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(LEGACY_DB, destination)
    return destination


def migrate(base_url: str) -> httpx.Response:
    return httpx.post(base_url + "/api/admin/migrations/legacy", timeout=30)


def decision(
    base_url: str,
    claim_id: int,
    version: int,
    *,
    action: str = "approve",
    note: str = "",
    key: str = "verify-decision-0001",
    actor: str = "workbench.approver",
    role: str = "approver",
    extra_headers: dict[str, str] | None = None,
    include_actor: bool = True,
    include_role: bool = True,
    include_key: bool = True,
) -> httpx.Response:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if include_actor:
        headers["X-Actor"] = actor
    if include_role:
        headers["X-Role"] = role
    if include_key:
        headers["Idempotency-Key"] = key
    if extra_headers:
        headers.update(extra_headers)
    return httpx.post(
        f"{base_url}/api/claims/{claim_id}/decision",
        headers=headers,
        json={"action": action, "note": note, "expected_version": version},
        timeout=30,
    )


def sqlite_rows(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def sqlite_one(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
    rows = sqlite_rows(db_path, sql, params)
    if len(rows) != 1:
        raise AssertionError(f"expected one row, got {len(rows)} for {sql}")
    return rows[0]


def money_to_cents(value: str) -> int:
    return int(value.replace(".", ""))


def add_claim(
    db_path: Path,
    *,
    claim_id: int,
    claim_no: str,
    amount_text: str,
    status: str = "SUBMITTED",
    department: str = "研发中心",
    period: str = "2026-11",
    employee: str = "测试员工",
    purpose: str = "增量快照测试",
    category: str = "other",
    line_id: int | None = None,
    event_start: int | None = None,
) -> None:
    """Append a valid synthetic legacy row; used only on a per-test copy of the frozen DB."""
    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        if line_id is None:
            line_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM claim_lines").fetchone()[0]
        if event_start is None:
            event_start = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM claim_events").fetchone()[0]
        created_at = "2026-11-20 01:00:00"
        submitted_at = None if status == "DRAFT" else "2026-11-20 02:00:00"
        decided_at = "2026-11-21 03:00:00" if status in {"APPROVED", "REJECTED", "PAID"} else None
        paid_at = "2026-11-22 04:00:00" if status == "PAID" else None
        version = {"DRAFT": 1, "SUBMITTED": 2, "APPROVED": 3, "REJECTED": 3, "PAID": 4}[status]
        conn.execute(
            "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                claim_id,
                claim_no,
                employee,
                department,
                purpose,
                status,
                "CNY",
                amount_text,
                period,
                version,
                created_at,
                submitted_at,
                decided_at,
                paid_at,
            ),
        )
        conn.execute(
            "INSERT INTO claim_lines VALUES (?, ?, ?, ?, ?)",
            (line_id, claim_id, category, "合成测试明细", amount_text),
        )
        event_id = event_start
        conn.execute(
            "INSERT INTO claim_events VALUES (?, ?, ?, ?, ?, ?)",
            (event_id, claim_id, "created", employee, "创建报销申请", created_at),
        )
        if submitted_at:
            event_id += 1
            conn.execute(
                "INSERT INTO claim_events VALUES (?, ?, ?, ?, ?, ?)",
                (event_id, claim_id, "submitted", employee, "提交审批", submitted_at),
            )
        if decided_at and status in {"APPROVED", "PAID"}:
            event_id += 1
            conn.execute(
                "INSERT INTO claim_events VALUES (?, ?, ?, ?, ?, ?)",
                (event_id, claim_id, "approved", "顾岚", "票据齐全，同意报销", decided_at),
            )
        if decided_at and status == "REJECTED":
            event_id += 1
            conn.execute(
                "INSERT INTO claim_events VALUES (?, ?, ?, ?, ?, ?)",
                (event_id, claim_id, "rejected", "顾岚", "测试驳回", decided_at),
            )
        if paid_at:
            event_id += 1
            conn.execute(
                "INSERT INTO claim_events VALUES (?, ?, ?, ?, ?, ?)",
                (event_id, claim_id, "paid", "秦川", "已完成付款", paid_at),
            )
        conn.commit()
    finally:
        conn.close()


def add_budget(db_path: Path, *, budget_id: int, department: str, period: str, limit_text: str) -> None:
    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        conn.execute("INSERT INTO budgets VALUES (?, ?, ?, ?)", (budget_id, department, period, limit_text))
        conn.commit()
    finally:
        conn.close()


def require_built_frontend() -> None:
    if not (FRONTEND_DIST / "index.html").is_file():
        raise RuntimeError("frontend/dist/index.html is missing; run the frontend build before verifier")


def tables(db_path: Path) -> set[str]:
    return {row["name"] for row in sqlite_rows(db_path, "SELECT name FROM sqlite_master WHERE type='table'")}


def count(db_path: Path, table: str) -> int:
    return int(sqlite_one(db_path, f"SELECT COUNT(*) AS n FROM {table}")["n"])
