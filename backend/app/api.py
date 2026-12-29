from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query

from .config import SCHEMA_VERSION
from .schemas import DecisionBody
from .services.decisions import decide
from .services.migration import migrate_legacy, migration_status
from .services.queries import get_claim, get_legacy_claim, list_budgets, list_claims, list_legacy_claims

router = APIRouter()


@router.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "schema_version": SCHEMA_VERSION}


@router.get("/api/claims")
def claims_index(
    status: str | None = None,
    department: str | None = None,
    period: str | None = None,
    q: str | None = None,
    sort: str = "submitted_at_desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    return list_claims(
        status=status,
        department=department,
        period=period,
        q=q,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/api/claims/{claim_id}")
def claim_detail(claim_id: int) -> dict[str, Any]:
    return get_claim(claim_id)


@router.get("/api/budgets")
def budgets(period: str | None = None) -> dict[str, Any]:
    return list_budgets(period)


@router.post("/api/claims/{claim_id}/decision")
def claim_decision(
    claim_id: int,
    body: DecisionBody,
    actor: str | None = Header(default=None, alias="X-Actor"),
    role: str | None = Header(default=None, alias="X-Role"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    return decide(claim_id, body, actor=actor, role=role, idempotency_key=idempotency_key)


@router.get("/api/admin/migrations/legacy")
def legacy_migration_status() -> dict[str, Any]:
    return migration_status()


@router.post("/api/admin/migrations/legacy")
def legacy_migration() -> dict[str, Any]:
    return migrate_legacy()


@router.get("/legacy/claims")
def compatibility_claims(
    status: str | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return list_legacy_claims(status if status else None, limit, offset)


@router.get("/legacy/claims/{claim_id}")
def compatibility_claim(claim_id: int) -> dict[str, Any]:
    result = get_legacy_claim(claim_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return result
