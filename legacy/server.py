"""Legacy ClaimBridge single-file service.

The read endpoints are the golden compatibility contract. The legacy write
endpoint intentionally keeps the old non-transactional shape so the migration
task has a realistic starting point; it is not part of the target contract.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "legacy" / "claimbridge.db"
app = FastAPI(title="ClaimBridge Legacy")


def db_path() -> Path:
    return Path(os.environ.get("CLAIMBRIDGE_LEGACY_DB", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path()), timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def legacy_claim(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    lines = conn.execute(
        "SELECT id, category, description, amount_text FROM claim_lines WHERE claim_id=? ORDER BY id",
        (row["id"],),
    ).fetchall()
    events = conn.execute(
        "SELECT id, action, actor, note, created_at FROM claim_events WHERE claim_id=? ORDER BY id",
        (row["id"],),
    ).fetchall()
    return {
        "id": row["id"],
        "claim_no": row["claim_no"],
        "employee": row["employee"],
        "department": row["department"],
        "purpose": row["purpose"],
        "status": row["status"],
        "currency": row["currency"],
        "amount": row["amount_text"],
        "budget_period": row["budget_period"],
        "version": row["version"],
        "created_at": row["created_at"],
        "submitted_at": row["submitted_at"],
        "decided_at": row["decided_at"],
        "paid_at": row["paid_at"],
        "lines": [
            {"id": line["id"], "category": line["category"], "description": line["description"], "amount": line["amount_text"]}
            for line in lines
        ],
        "events": [
            {"id": event["id"], "action": event["action"], "actor": event["actor"], "note": event["note"], "at": event["created_at"]}
            for event in events
        ],
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/legacy/claims")
def list_claims(
    status: str | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    conn = connect()
    try:
        where = " WHERE status = ?" if status else ""
        params: list[Any] = [status] if status else []
        total = conn.execute(f"SELECT COUNT(*) FROM claims{where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM claims{where} ORDER BY id LIMIT ? OFFSET ?", [*params, limit, offset]
        ).fetchall()
        return {
            "items": [legacy_claim(conn, row) for row in rows],
            "pagination": {"limit": limit, "offset": offset, "total": total},
        }
    finally:
        conn.close()


@app.get("/legacy/claims/{claim_id}")
def get_claim(claim_id: int) -> dict[str, Any]:
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Claim not found")
        return legacy_claim(conn, row)
    finally:
        conn.close()


class LegacyDecision(BaseModel):
    action: str
    note: str = ""


@app.post("/legacy/claims/{claim_id}/decision")
def legacy_decision(claim_id: int, body: LegacyDecision) -> dict[str, Any]:
    """Old non-transactional write path, kept only to demonstrate the starting point."""
    if body.action not in {"approve", "reject"}:
        raise HTTPException(status_code=422, detail="Unknown action")
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Claim not found")
        if row["status"] != "SUBMITTED":
            raise HTTPException(status_code=409, detail="Only submitted claims can be decided")
        new_status = "APPROVED" if body.action == "approve" else "REJECTED"
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE claims SET status=?, version=version+1, decided_at=? WHERE id=?",
            (new_status, now, claim_id),
        )
        conn.commit()
        # Deliberate legacy flaw: state and audit are two separate commits.
        conn.execute(
            "INSERT INTO claim_events (claim_id, action, actor, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (claim_id, "approved" if body.action == "approve" else "rejected", "legacy.approver", body.note, now),
        )
        conn.commit()
        return legacy_claim(conn, conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone())
    finally:
        conn.close()
