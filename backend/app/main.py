"""Alternative ClaimBridge API: direct SQL, one file, no SQLAlchemy model layer."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import store
from .store import (
    FRONTEND_DIST,
    PERIOD,
    SCHEMA_VERSION,
    STATUSES,
    ApiError,
    connect,
    detail_dict,
    immediate,
    init_schema,
    legacy_view,
    load_detail,
    migrate_legacy,
    migration_status,
    now_iso,
    summary,
)

init_schema()
app = FastAPI(title="ClaimBridge 替代实现", version="2.0.0")
ACTOR = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
KEY = re.compile(r"^[A-Za-z0-9._:-]{8,80}$")
ROLES = {"approver", "finance"}


class DecisionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    note: str = ""
    expected_version: int = Field(ge=1)


@app.exception_handler(ApiError)
async def api_error(_: Request, exc: ApiError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "schema_version": SCHEMA_VERSION}


def _bad_period(period: str | None) -> None:
    if period is not None and not PERIOD.fullmatch(period):
        raise ApiError(422, "validation_error", "费用期间必须是 YYYY-MM")


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@app.get("/api/claims")
def claims(
    status: str | None = None,
    department: str | None = None,
    period: str | None = None,
    q: str | None = None,
    sort: str = "submitted_at_desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    if status is not None and status not in STATUSES:
        raise ApiError(422, "validation_error", "状态取值不合法")
    if sort not in {"submitted_at_desc", "submitted_at_asc", "total_cents_desc", "total_cents_asc"}:
        raise ApiError(422, "validation_error", "排序取值不合法")
    _bad_period(period)
    where: list[str] = []
    args: list[Any] = []
    if status is not None:
        where.append("status = ?")
        args.append(status)
    if department is not None:
        where.append("department = ?")
        args.append(department)
    if period is not None:
        where.append("period = ?")
        args.append(period)
    search = (q or "").strip()
    if search:
        needle = "%" + _escape_like(search.lower()) + "%"
        where.append("(LOWER(claim_no) LIKE ? ESCAPE '\\' OR LOWER(employee_name) LIKE ? ESCAPE '\\' OR LOWER(purpose) LIKE ? ESCAPE '\\')")
        args.extend([needle, needle, needle])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    if sort.startswith("submitted_at"):
        direction = "DESC" if sort.endswith("_desc") else "ASC"
        order = f"CASE WHEN submitted_at IS NULL THEN 1 ELSE 0 END ASC, submitted_at {direction}, id ASC"
    else:
        direction = "DESC" if sort.endswith("_desc") else "ASC"
        order = f"total_cents {direction}, id ASC"
    conn = connect()
    try:
        aggregate = conn.execute(f"SELECT COUNT(*) AS n, COALESCE(SUM(total_cents), 0) AS cents FROM claims{clause}", args).fetchone()
        rows = conn.execute(
            f"SELECT * FROM claims{clause} ORDER BY {order} LIMIT ? OFFSET ?",
            [*args, page_size, (page - 1) * page_size],
        ).fetchall()
    finally:
        conn.close()
    total = int(aggregate["n"])
    return {
        "items": [summary(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size if total else 0,
        "summary": {"count": total, "total_cents": int(aggregate["cents"])},
    }


@app.get("/api/claims/{claim_id}")
def claim(claim_id: int) -> dict[str, Any]:
    conn = connect()
    try:
        loaded = load_detail(conn, claim_id)
    finally:
        conn.close()
    if loaded is None:
        raise ApiError(404, "not_found", "申请不存在")
    return detail_dict(*loaded)


@app.get("/api/budgets")
def budgets(period: str | None = None) -> dict[str, Any]:
    _bad_period(period)
    conn = connect()
    try:
        periods = [row["period"] for row in conn.execute("SELECT DISTINCT period FROM budgets ORDER BY period ASC").fetchall()]
        if period is not None:
            rows = conn.execute("SELECT * FROM budgets WHERE period=? ORDER BY period ASC, department ASC", (period,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM budgets ORDER BY period ASC, department ASC").fetchall()
    finally:
        conn.close()
    return {
        "items": [
            {
                "id": row["id"],
                "department": row["department"],
                "period": row["period"],
                "limit_cents": row["limit_cents"],
                "committed_cents": row["committed_cents"],
                "available_cents": row["limit_cents"] - row["committed_cents"],
            }
            for row in rows
        ],
        "periods": periods,
    }


@app.get("/legacy/claims")
def legacy_list(
    status: str | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    conn = connect()
    try:
        if status:
            total = conn.execute("SELECT COUNT(*) FROM claims WHERE status=?", (status.lower(),)).fetchone()[0]
            rows = conn.execute("SELECT * FROM claims WHERE status=? ORDER BY id LIMIT ? OFFSET ?", (status.lower(), limit, offset)).fetchall()
        else:
            total = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
            rows = conn.execute("SELECT * FROM claims ORDER BY id LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        items = []
        for row in rows:
            lines = [dict(item) for item in conn.execute("SELECT * FROM claim_lines WHERE claim_id=? ORDER BY id", (row["id"],)).fetchall()]
            events = [dict(item) for item in conn.execute("SELECT * FROM claim_events WHERE claim_id=? ORDER BY id", (row["id"],)).fetchall()]
            items.append(legacy_view(dict(row), lines, events))
    finally:
        conn.close()
    return {"items": items, "pagination": {"limit": limit, "offset": offset, "total": int(total)}}


@app.get("/legacy/claims/{claim_id}")
def legacy_get(claim_id: int) -> dict[str, Any]:
    conn = connect()
    try:
        loaded = load_detail(conn, claim_id)
    finally:
        conn.close()
    if loaded is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return legacy_view(*loaded)


def _fingerprint(claim_id: int, action: str, note: str, version: int, actor: str) -> str:
    payload = json.dumps(
        {"claim_id": claim_id, "action": action, "note": note, "expected_version": version, "actor": actor},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@app.post("/api/claims/{claim_id}/decision")
def decide(
    claim_id: int,
    body: DecisionPayload,
    actor: str | None = Header(default=None, alias="X-Actor"),
    role: str | None = Header(default=None, alias="X-Role"),
    idem_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if not actor or not role or not ACTOR.fullmatch(actor):
        raise ApiError(401, "actor_required", "缺少有效的操作人身份")
    if role not in ROLES:
        raise ApiError(403, "forbidden", "当前身份无权处理申请")
    if not idem_key or not KEY.fullmatch(idem_key):
        raise ApiError(422, "validation_error", "Idempotency-Key 不合法")
    note = body.note.strip()
    with immediate() as conn:
        row = conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "申请不存在")
        claim_data = dict(row)
        fingerprint = _fingerprint(claim_id, body.action, note, body.expected_version, actor)
        idem = conn.execute("SELECT * FROM idempotency_records WHERE key=?", (idem_key,)).fetchone()
        if idem is not None:
            if idem["request_fingerprint"] != fingerprint:
                raise ApiError(409, "idempotency_conflict", "请求标识已用于不同请求", {"key": idem_key})
            return json.loads(idem["response_json"])
        if body.expected_version != claim_data["version"]:
            raise ApiError(409, "version_conflict", "数据已更新，请重新加载后重试", {"current_version": claim_data["version"]})
        if claim_data["status"] != "submitted":
            raise ApiError(409, "invalid_transition", "该申请已处理", {"current_status": claim_data["status"]})
        if len(note) > 500:
            raise ApiError(422, "validation_error", "审批意见最多 500 个字符")
        if body.action == "reject" and not note:
            raise ApiError(422, "note_required", "驳回时必须填写审批意见")
        budget_data = None
        if body.action == "approve":
            budget_row = conn.execute(
                "SELECT * FROM budgets WHERE department=? AND period=?",
                (claim_data["department"], claim_data["period"]),
            ).fetchone()
            if budget_row is None:
                raise ApiError(409, "budget_missing", "该部门本期预算未配置", {"department": claim_data["department"], "period": claim_data["period"]})
            budget_data = dict(budget_row)
            available = budget_data["limit_cents"] - budget_data["committed_cents"]
            if claim_data["total_cents"] > available:
                raise ApiError(
                    409,
                    "budget_exceeded",
                    "部门预算不足，无法通过",
                    {"available_cents": available, "required_cents": claim_data["total_cents"]},
                )
        now = now_iso()
        target = "approved" if body.action == "approve" else "rejected"
        conn.execute(
            "UPDATE claims SET status=?, version=?, decided_at=?, updated_at=? WHERE id=?",
            (target, claim_data["version"] + 1, now, now, claim_id),
        )
        if body.action == "approve" and budget_data is not None:
            conn.execute(
                "UPDATE budgets SET committed_cents=? WHERE id=?",
                (budget_data["committed_cents"] + claim_data["total_cents"], budget_data["id"]),
            )
        conn.execute(
            "INSERT INTO claim_events (claim_id, action, actor, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (claim_id, target, actor, note, now),
        )
        loaded = load_detail(conn, claim_id)
        if loaded is None:
            raise ApiError(404, "not_found", "申请不存在")
        response_body = {"claim": detail_dict(*loaded)}
        conn.execute(
            "INSERT INTO idempotency_records (key, claim_id, request_fingerprint, status_code, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (idem_key, claim_id, fingerprint, 200, json.dumps(response_body, ensure_ascii=False, separators=(",", ":")), now),
        )
        return response_body


@app.get("/api/admin/migrations/legacy")
def legacy_migration_status() -> dict[str, Any]:
    return migration_status()


@app.post("/api/admin/migrations/legacy")
def legacy_migration() -> dict[str, Any]:
    return migrate_legacy()


@app.get("/{full_path:path}", include_in_schema=False)
def static_or_not_found(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("legacy/"):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    dist = FRONTEND_DIST.resolve()
    index = dist / "index.html"
    if not index.is_file():
        if not full_path:
            return JSONResponse(
                status_code=503,
                content={"error": {"code": "frontend_not_built", "message": "前端尚未构建", "details": {}}},
            )
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    if full_path:
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist)
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        if candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(index)
