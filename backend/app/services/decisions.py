from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from sqlalchemy import insert, select, update

from ..db import write_transaction
from ..errors import ApiError
from ..models import Budget, Claim, ClaimEvent, IdempotencyRecord
from ..schemas import DecisionBody
from ..serializers import claim_detail
from .migration import now_iso
from .queries import _load_detail

ACTOR_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,80}$")
ALLOWED_ROLES = {"approver", "finance"}


def _validate_headers(actor: str | None, role: str | None, idempotency_key: str | None) -> tuple[str, str]:
    if not actor or not role or not ACTOR_RE.fullmatch(actor):
        raise ApiError(401, "actor_required", "缺少有效的操作人身份")
    if role not in ALLOWED_ROLES:
        raise ApiError(403, "forbidden", "当前身份无权处理申请")
    if not idempotency_key or not IDEMPOTENCY_RE.fullmatch(idempotency_key):
        raise ApiError(422, "validation_error", "Idempotency-Key 不合法")
    return actor, role


def _fingerprint(claim_id: int, body: DecisionBody, note: str, actor: str) -> str:
    canonical = json.dumps(
        {
            "claim_id": claim_id,
            "action": body.action,
            "note": note,
            "expected_version": body.expected_version,
            "actor": actor,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def decide(
    claim_id: int,
    body: DecisionBody,
    *,
    actor: str | None,
    role: str | None,
    idempotency_key: str | None,
) -> dict[str, Any]:
    actor_value, _ = _validate_headers(actor, role, idempotency_key)
    key_value = idempotency_key or ""
    note = body.note.strip()

    with write_transaction() as conn:
        claim = conn.execute(select(Claim.__table__).where(Claim.id == claim_id)).mappings().one_or_none()
        if claim is None:
            raise ApiError(404, "not_found", "申请不存在")

        fingerprint = _fingerprint(claim_id, body, note, actor_value)
        existing = (
            conn.execute(select(IdempotencyRecord.__table__).where(IdempotencyRecord.key == key_value))
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            if existing["request_fingerprint"] != fingerprint:
                raise ApiError(409, "idempotency_conflict", "请求标识已用于不同请求", {"key": key_value})
            return json.loads(existing["response_json"]) if existing["status_code"] == 200 else {}

        if body.expected_version != claim["version"]:
            raise ApiError(
                409,
                "version_conflict",
                "数据已更新，请重新加载后重试",
                {"current_version": claim["version"]},
            )
        if claim["status"] != "submitted":
            raise ApiError(
                409,
                "invalid_transition",
                "该申请已处理",
                {"current_status": claim["status"]},
            )
        if len(note) > 500:
            raise ApiError(422, "validation_error", "审批意见最多 500 个字符")
        if body.action == "reject" and not note:
            raise ApiError(422, "note_required", "驳回时必须填写审批意见")

        budget = None
        if body.action == "approve":
            budget = (
                conn.execute(
                    select(Budget.__table__).where(
                        Budget.department == claim["department"], Budget.period == claim["period"]
                    )
                )
                .mappings()
                .one_or_none()
            )
            if budget is None:
                raise ApiError(409, "budget_missing", "该部门本期预算未配置", {"department": claim["department"], "period": claim["period"]})
            available = budget["limit_cents"] - budget["committed_cents"]
            if claim["total_cents"] > available:
                raise ApiError(
                    409,
                    "budget_exceeded",
                    "部门预算不足，无法通过",
                    {"available_cents": available, "required_cents": claim["total_cents"]},
                )

        now = now_iso()
        new_status = "approved" if body.action == "approve" else "rejected"
        conn.execute(
            update(Claim)
            .where(Claim.id == claim_id)
            .values(status=new_status, version=claim["version"] + 1, decided_at=now, updated_at=now)
        )
        if body.action == "approve" and budget is not None:
            conn.execute(
                update(Budget)
                .where(Budget.id == budget["id"])
                .values(committed_cents=budget["committed_cents"] + claim["total_cents"])
            )
        conn.execute(
            insert(ClaimEvent).values(
                claim_id=claim_id,
                action="approved" if body.action == "approve" else "rejected",
                actor=actor_value,
                note=note,
                created_at=now,
            )
        )
        loaded = _load_detail(conn, claim_id)
        if loaded is None:
            raise ApiError(404, "not_found", "申请不存在")
        response = {"claim": claim_detail(*loaded)}
        response_json = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
        conn.execute(
            insert(IdempotencyRecord).values(
                key=key_value,
                claim_id=claim_id,
                request_fingerprint=fingerprint,
                status_code=200,
                response_json=response_json,
                created_at=now,
            )
        )
        return response
