from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, insert, select, update

from ..config import LEGACY_DB_PATH
from ..db import ENGINE, write_transaction
from ..errors import ApiError
from ..models import Budget, Claim, ClaimEvent, ClaimLine, MigrationRun

LEGACY_MONEY_RE = re.compile(r"^-?[0-9]+\.[0-9]{2}$")
POSITIVE_MONEY_RE = re.compile(r"^[0-9]+\.[0-9]{2}$")
TIMESTAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$")
PERIOD_RE = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
LEGACY_STATUS = {"DRAFT": "draft", "SUBMITTED": "submitted", "APPROVED": "approved", "REJECTED": "rejected", "PAID": "paid"}
CATEGORIES = {"transport", "meal", "lodging", "office", "other", "adjustment"}
ACTIONS = {"created", "submitted", "approved", "rejected", "paid"}


class SnapshotInvalid(Exception):
    def __init__(self, entity: str, row_id: Any, reason: str):
        super().__init__(reason)
        self.entity = entity
        self.row_id = row_id
        self.reason = reason


@dataclass
class Snapshot:
    claims: dict[int, dict[str, Any]]
    lines: list[dict[str, Any]]
    events: list[dict[str, Any]]
    budgets: dict[int, dict[str, Any]]
    committed_by_key: dict[tuple[str, str], int]


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _invalid(entity: str, row_id: Any, reason: str) -> None:
    raise SnapshotInvalid(entity, row_id, reason)


def _parse_money(value: Any, entity: str, row_id: Any, *, allow_negative: bool) -> int:
    if not isinstance(value, str):
        _invalid(entity, row_id, "金额必须是两位小数字符串")
    pattern = LEGACY_MONEY_RE if allow_negative else POSITIVE_MONEY_RE
    if not pattern.fullmatch(value):
        _invalid(entity, row_id, "金额格式不合法")
    cents = int(Decimal(value) * 100)
    if not allow_negative and cents < 0:
        _invalid(entity, row_id, "金额不得为负")
    return cents


def _parse_timestamp(value: Any, entity: str, row_id: Any, field: str, *, required: bool = False) -> datetime | None:
    if value is None:
        if required:
            _invalid(entity, row_id, f"{field} 不能为空")
        return None
    if not isinstance(value, str) or not TIMESTAMP_RE.fullmatch(value):
        _invalid(entity, row_id, f"{field} 时间格式不合法")
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        _invalid(entity, row_id, f"{field} 不是有效时间")


def _target_time(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _check_text(value: Any, entity: str, row_id: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _invalid(entity, row_id, f"{field} 不能为空")
    return value


def _load_snapshot(path: Path) -> Snapshot:
    if not path.is_file():
        raise ApiError(422, "migration_invalid", "旧库文件不存在", {"entity": "file", "id": None, "reason": "missing"})
    try:
        conn = sqlite3.connect(str(path), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"claims", "claim_lines", "claim_events", "budgets"}
        if not required.issubset(tables):
            _invalid("schema", None, "旧库缺少必需的数据表")
        budget_rows = conn.execute("SELECT * FROM budgets ORDER BY id").fetchall()
        claim_rows = conn.execute("SELECT * FROM claims ORDER BY id").fetchall()
        line_rows = conn.execute("SELECT * FROM claim_lines ORDER BY id").fetchall()
        event_rows = conn.execute("SELECT * FROM claim_events ORDER BY id").fetchall()
    except SnapshotInvalid:
        raise
    except sqlite3.Error as exc:
        raise ApiError(422, "migration_invalid", "旧库无法读取", {"entity": "file", "id": None, "reason": str(exc)})
    finally:
        try:
            conn.close()
        except Exception:
            pass

    budgets: dict[int, dict[str, Any]] = {}
    budget_by_key: dict[tuple[str, str], int] = {}
    for row in budget_rows:
        budget_id = row["id"]
        if not isinstance(budget_id, int) or budget_id <= 0:
            _invalid("budget", budget_id, "预算 ID 不合法")
        department = _check_text(row["department"], "budget", budget_id, "department")
        period = row["period"]
        if not isinstance(period, str) or not PERIOD_RE.fullmatch(period):
            _invalid("budget", budget_id, "period 不合法")
        limit_cents = _parse_money(row["limit_text"], "budget", budget_id, allow_negative=False)
        key = (department, period)
        if key in budget_by_key:
            _invalid("budget", budget_id, "部门期间预算重复")
        budget_by_key[key] = budget_id
        budgets[budget_id] = {
            "id": budget_id,
            "department": department,
            "period": period,
            "limit_cents": limit_cents,
        }

    claims: dict[int, dict[str, Any]] = {}
    claim_no_seen: set[str] = set()
    for row in claim_rows:
        claim_id = row["id"]
        if not isinstance(claim_id, int) or claim_id <= 0:
            _invalid("claim", claim_id, "申请 ID 不合法")
        claim_no = _check_text(row["claim_no"], "claim", claim_id, "claim_no")
        if claim_no in claim_no_seen:
            _invalid("claim", claim_id, "claim_no 重复")
        claim_no_seen.add(claim_no)
        employee = _check_text(row["employee"], "claim", claim_id, "employee")
        department = _check_text(row["department"], "claim", claim_id, "department")
        purpose = _check_text(row["purpose"], "claim", claim_id, "purpose")
        status = LEGACY_STATUS.get(row["status"])
        if status is None:
            _invalid("claim", claim_id, "status 不合法")
        if row["currency"] != "CNY":
            _invalid("claim", claim_id, "currency 必须为 CNY")
        period = row["budget_period"]
        if not isinstance(period, str) or not PERIOD_RE.fullmatch(period):
            _invalid("claim", claim_id, "budget_period 不合法")
        if (department, period) not in budget_by_key:
            _invalid("claim", claim_id, "缺少对应的部门期间预算")
        version = row["version"]
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            _invalid("claim", claim_id, "version 不合法")
        declared_cents = _parse_money(row["amount_text"], "claim", claim_id, allow_negative=False)
        created = _parse_timestamp(row["created_at"], "claim", claim_id, "created_at", required=True)
        submitted = _parse_timestamp(row["submitted_at"], "claim", claim_id, "submitted_at")
        decided = _parse_timestamp(row["decided_at"], "claim", claim_id, "decided_at")
        paid = _parse_timestamp(row["paid_at"], "claim", claim_id, "paid_at")
        moment_values = [value for value in (created, submitted, decided, paid) if value is not None]
        updated = max(moment_values)
        claims[claim_id] = {
            "id": claim_id,
            "claim_no": claim_no,
            "employee_name": employee,
            "department": department,
            "purpose": purpose,
            "status": status,
            "currency": "CNY",
            "total_cents": declared_cents,
            "period": period,
            "version": version,
            "created_at": _target_time(created),
            "submitted_at": _target_time(submitted) if submitted else None,
            "decided_at": _target_time(decided) if decided else None,
            "paid_at": _target_time(paid) if paid else None,
            "updated_at": _target_time(updated),
        }

    lines_by_claim: dict[int, list[dict[str, Any]]] = {}
    lines: list[dict[str, Any]] = []
    for row in line_rows:
        line_id = row["id"]
        if not isinstance(line_id, int) or line_id <= 0:
            _invalid("line", line_id, "明细 ID 不合法")
        claim_id = row["claim_id"]
        if claim_id not in claims:
            _invalid("line", line_id, "明细引用了不存在的申请")
        category = row["category"]
        if category not in CATEGORIES:
            _invalid("line", line_id, "category 不合法")
        description = _check_text(row["description"], "line", line_id, "description")
        amount_cents = _parse_money(row["amount_text"], "line", line_id, allow_negative=True)
        if amount_cents == 0:
            _invalid("line", line_id, "明细金额不得为 0")
        line = {"id": line_id, "claim_id": claim_id, "category": category, "description": description, "amount_cents": amount_cents}
        lines.append(line)
        lines_by_claim.setdefault(claim_id, []).append(line)

    for claim_id, claim in claims.items():
        claim_lines = lines_by_claim.get(claim_id)
        if not claim_lines:
            _invalid("claim", claim_id, "申请至少需要一条明细")
        line_sum = sum(line["amount_cents"] for line in claim_lines)
        if line_sum != claim["total_cents"]:
            _invalid("claim", claim_id, "明细合计与申请金额不一致")
        if line_sum <= 0:
            _invalid("claim", claim_id, "申请合计必须大于 0")

    events: list[dict[str, Any]] = []
    for row in event_rows:
        event_id = row["id"]
        if not isinstance(event_id, int) or event_id <= 0:
            _invalid("event", event_id, "事件 ID 不合法")
        claim_id = row["claim_id"]
        if claim_id not in claims:
            _invalid("event", event_id, "事件引用了不存在的申请")
        action = row["action"]
        if action not in ACTIONS:
            _invalid("event", event_id, "action 不合法")
        actor = _check_text(row["actor"], "event", event_id, "actor")
        if not isinstance(row["note"], str):
            _invalid("event", event_id, "note 必须是字符串")
        occurred = _parse_timestamp(row["created_at"], "event", event_id, "created_at", required=True)
        events.append({
            "id": event_id,
            "claim_id": claim_id,
            "action": action,
            "actor": actor,
            "note": row["note"],
            "created_at": _target_time(occurred),
        })

    committed_by_key: dict[tuple[str, str], int] = {}
    for claim in claims.values():
        if claim["status"] in {"approved", "paid"}:
            key = (claim["department"], claim["period"])
            committed_by_key[key] = committed_by_key.get(key, 0) + claim["total_cents"]
    for key, committed in committed_by_key.items():
        budget_id = budget_by_key[key]
        if committed > budgets[budget_id]["limit_cents"]:
            _invalid("budget", budget_id, "已通过金额超过预算上限")

    return Snapshot(claims=claims, lines=lines, events=events, budgets=budgets, committed_by_key=committed_by_key)


def _counts(conn) -> dict[str, int]:
    return {
        "claims": int(conn.execute(select(func.count(Claim.id))).scalar_one()),
        "lines": int(conn.execute(select(func.count(ClaimLine.id))).scalar_one()),
        "events": int(conn.execute(select(func.count(ClaimEvent.id))).scalar_one()),
        "budgets": int(conn.execute(select(func.count(Budget.id))).scalar_one()),
    }


def migrate_legacy() -> dict[str, Any]:
    path = LEGACY_DB_PATH
    if not path.is_file():
        raise ApiError(422, "migration_invalid", "旧库文件不存在", {"entity": "file", "id": None, "reason": "missing"})
    source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        snapshot = _load_snapshot(path)
    except SnapshotInvalid as exc:
        raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": exc.entity, "id": exc.row_id, "reason": exc.reason})
    with write_transaction() as conn:
        existing_run = (
            conn.execute(select(MigrationRun.__table__).where(MigrationRun.source_sha256 == source_sha))
            .mappings()
            .one_or_none()
        )
        if existing_run is not None:
            return {
                "migration_id": existing_run["id"],
                "source_sha256": existing_run["source_sha256"],
                "already_applied": True,
                "imported": {
                    "claims": existing_run["imported_claims"],
                    "lines": existing_run["imported_lines"],
                    "events": existing_run["imported_events"],
                    "budgets": existing_run["imported_budgets"],
                },
                "total": _counts(conn),
            }

        existing_budgets = {row["id"]: dict(row) for row in conn.execute(select(Budget.__table__)).mappings().all()}
        budget_key_to_id = {(row["department"], row["period"]): row["id"] for row in existing_budgets.values()}
        new_budgets: set[int] = set()
        for budget in snapshot.budgets.values():
            current = existing_budgets.get(budget["id"])
            if current is not None:
                for field in ("department", "period", "limit_cents"):
                    if current[field] != budget[field]:
                        raise ApiError(409, "migration_conflict", "预算与已导入数据冲突", {"entity": "budget", "id": budget["id"]})
                continue
            key = (budget["department"], budget["period"])
            if key in budget_key_to_id:
                raise ApiError(409, "migration_conflict", "预算部门期间与已导入数据冲突", {"entity": "budget", "id": budget["id"]})
            conn.execute(insert(Budget).values(**budget, committed_cents=0))
            new_budgets.add(budget["id"])
            budget_key_to_id[key] = budget["id"]

        existing_claims = {row["id"]: dict(row) for row in conn.execute(select(Claim.__table__)).mappings().all()}
        existing_claim_nos = {row["claim_no"]: row["id"] for row in existing_claims.values()}
        new_claims: set[int] = set()
        for claim in snapshot.claims.values():
            current = existing_claims.get(claim["id"])
            if current is not None:
                if current != claim:
                    conn.execute(
                        update(Claim)
                        .where(Claim.id == claim["id"])
                        .values(**{key: value for key, value in claim.items() if key != "id"})
                    )
                continue
            if claim["claim_no"] in existing_claim_nos:
                raise ApiError(409, "migration_conflict", "申请单号与已导入数据冲突", {"entity": "claim", "id": claim["id"]})
            conn.execute(insert(Claim).values(**claim))
            new_claims.add(claim["id"])
            existing_claim_nos[claim["claim_no"]] = claim["id"]

        existing_lines = {row["id"]: dict(row) for row in conn.execute(select(ClaimLine.__table__)).mappings().all()}
        new_lines: set[int] = set()
        for line in snapshot.lines:
            current = existing_lines.get(line["id"])
            if current is not None:
                for field, value in line.items():
                    if current[field] != value:
                        raise ApiError(409, "migration_conflict", "明细与已导入数据冲突", {"entity": "line", "id": line["id"]})
                continue
            conn.execute(insert(ClaimLine).values(**line))
            new_lines.add(line["id"])

        existing_events = {row["id"]: dict(row) for row in conn.execute(select(ClaimEvent.__table__)).mappings().all()}
        new_events: set[int] = set()
        for event in snapshot.events:
            current = existing_events.get(event["id"])
            if current is not None:
                for field, value in event.items():
                    if current[field] != value:
                        raise ApiError(409, "migration_conflict", "事件与已导入数据冲突", {"entity": "event", "id": event["id"]})
                continue
            conn.execute(insert(ClaimEvent).values(**event))
            new_events.add(event["id"])

        deltas: dict[tuple[str, str], int] = {}
        for claim_id in new_claims:
            claim = snapshot.claims[claim_id]
            if claim["status"] in {"approved", "paid"}:
                key = (claim["department"], claim["period"])
                deltas[key] = deltas.get(key, 0) + claim["total_cents"]
        for key, delta in deltas.items():
            row = (
                conn.execute(select(Budget.__table__).where(Budget.department == key[0], Budget.period == key[1]))
                .mappings()
                .one()
            )
            new_committed = row["committed_cents"] + delta
            if new_committed > row["limit_cents"]:
                raise ApiError(422, "migration_invalid", "已通过金额超过预算上限", {"entity": "budget", "id": row["id"], "reason": "committed exceeds limit"})
            conn.execute(update(Budget).where(Budget.id == row["id"]).values(committed_cents=new_committed))

        applied_at = now_iso()
        imported = {
            "claims": len(new_claims),
            "lines": len(new_lines),
            "events": len(new_events),
            "budgets": len(new_budgets),
        }
        result = conn.execute(
            insert(MigrationRun).values(
                source_sha256=source_sha,
                source_path=str(path.resolve()),
                imported_claims=imported["claims"],
                imported_lines=imported["lines"],
                imported_events=imported["events"],
                imported_budgets=imported["budgets"],
                applied_at=applied_at,
            )
        )
        migration_id = int(result.inserted_primary_key[0])
        return {
            "migration_id": migration_id,
            "source_sha256": source_sha,
            "already_applied": False,
            "imported": imported,
            "total": _counts(conn),
        }


def migration_status() -> dict[str, Any]:
    with ENGINE.connect() as conn:
        latest = (
            conn.execute(select(MigrationRun.__table__).order_by(MigrationRun.id.desc()).limit(1))
            .mappings()
            .one_or_none()
        )
        totals = _counts(conn)
    return {
        "applied": latest is not None,
        "migration_id": latest["id"] if latest else None,
        "source_sha256": latest["source_sha256"] if latest else None,
        "applied_at": latest["applied_at"] if latest else None,
        "total": totals,
    }
