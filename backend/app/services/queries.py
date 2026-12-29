from __future__ import annotations

import re
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.engine import Connection

from ..db import ENGINE
from ..errors import ApiError
from ..models import Budget, Claim, ClaimEvent, ClaimLine
from ..serializers import claim_detail, claim_summary, legacy_claim

VALID_STATUSES = {"draft", "submitted", "approved", "rejected", "paid"}
VALID_SORTS = {"submitted_at_desc", "submitted_at_asc", "total_cents_desc", "total_cents_asc"}
PERIOD_RE = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")


def validate_period(period: str | None) -> None:
    if period is not None and not PERIOD_RE.fullmatch(period):
        raise ApiError(422, "validation_error", "费用期间必须是 YYYY-MM")


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_claims(
    *,
    status: str | None,
    department: str | None,
    period: str | None,
    q: str | None,
    sort: str,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    if status is not None and status not in VALID_STATUSES:
        raise ApiError(422, "validation_error", "状态取值不合法")
    if sort not in VALID_SORTS:
        raise ApiError(422, "validation_error", "排序取值不合法")
    validate_period(period)
    search = (q or "").strip()
    filters = []
    if status is not None:
        filters.append(Claim.status == status)
    if department is not None:
        filters.append(Claim.department == department)
    if period is not None:
        filters.append(Claim.period == period)
    if search:
        pattern = "%" + _escape_like(search.lower()) + "%"
        filters.append(
            or_(
                func.lower(Claim.claim_no).like(pattern, escape="\\"),
                func.lower(Claim.employee_name).like(pattern, escape="\\"),
                func.lower(Claim.purpose).like(pattern, escape="\\"),
            )
        )

    if sort.startswith("submitted_at"):
        direction = "desc" if sort.endswith("_desc") else "asc"
        null_rank = case((Claim.submitted_at.is_(None), 1), else_=0)
        time_expr = Claim.submitted_at.desc() if direction == "desc" else Claim.submitted_at.asc()
        order_by = [null_rank.asc(), time_expr, Claim.id.asc()]
    else:
        direction = Claim.total_cents.desc() if sort.endswith("_desc") else Claim.total_cents.asc()
        order_by = [direction, Claim.id.asc()]

    with ENGINE.connect() as conn:
        total, total_cents = conn.execute(
            select(func.count(Claim.id), func.coalesce(func.sum(Claim.total_cents), 0)).where(*filters)
        ).one()
        rows = (
            conn.execute(
                select(Claim.__table__)
                .where(*filters)
                .order_by(*order_by)
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
            .mappings()
            .all()
        )
    total = int(total)
    pages = (total + page_size - 1) // page_size if total else 0
    return {
        "items": [claim_summary(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": {"count": total, "total_cents": int(total_cents)},
    }


def _load_detail(conn: Connection, claim_id: int) -> tuple[Any, list[Any], list[Any]] | None:
    claim = conn.execute(select(Claim.__table__).where(Claim.id == claim_id)).mappings().one_or_none()
    if claim is None:
        return None
    lines = (
        conn.execute(select(ClaimLine.__table__).where(ClaimLine.claim_id == claim_id).order_by(ClaimLine.id.asc()))
        .mappings()
        .all()
    )
    events = (
        conn.execute(select(ClaimEvent.__table__).where(ClaimEvent.claim_id == claim_id).order_by(ClaimEvent.id.asc()))
        .mappings()
        .all()
    )
    return claim, list(lines), list(events)


def get_claim(claim_id: int) -> dict[str, Any]:
    with ENGINE.connect() as conn:
        loaded = _load_detail(conn, claim_id)
    if loaded is None:
        raise ApiError(404, "not_found", "申请不存在")
    return claim_detail(*loaded)


def list_budgets(period: str | None) -> dict[str, Any]:
    validate_period(period)
    with ENGINE.connect() as conn:
        periods = conn.execute(select(Budget.period).distinct().order_by(Budget.period.asc())).scalars().all()
        statement = select(Budget.__table__)
        if period is not None:
            statement = statement.where(Budget.period == period)
        rows = (
            conn.execute(statement.order_by(Budget.period.asc(), Budget.department.asc()))
            .mappings()
            .all()
        )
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
        "periods": list(periods),
    }


def list_legacy_claims(status: str | None, limit: int, offset: int) -> dict[str, Any]:
    with ENGINE.connect() as conn:
        filters = [Claim.status == status.lower()] if status else []
        total = conn.execute(select(func.count(Claim.id)).where(*filters)).scalar_one()
        rows = (
            conn.execute(select(Claim.__table__).where(*filters).order_by(Claim.id.asc()).limit(limit).offset(offset))
            .mappings()
            .all()
        )
        items = []
        for claim in rows:
            lines = (
                conn.execute(
                    select(ClaimLine.__table__).where(ClaimLine.claim_id == claim["id"]).order_by(ClaimLine.id.asc())
                )
                .mappings()
                .all()
            )
            events = (
                conn.execute(
                    select(ClaimEvent.__table__).where(ClaimEvent.claim_id == claim["id"]).order_by(ClaimEvent.id.asc())
                )
                .mappings()
                .all()
            )
            items.append(legacy_claim(claim, list(lines), list(events)))
    return {"items": items, "pagination": {"limit": limit, "offset": offset, "total": int(total)}}


def get_legacy_claim(claim_id: int) -> dict[str, Any] | None:
    with ENGINE.connect() as conn:
        loaded = _load_detail(conn, claim_id)
    if loaded is None:
        return None
    return legacy_claim(*loaded)
