"""Alternative ClaimBridge persistence layer: direct SQL over the standard sqlite3 driver."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("CLAIMBRIDGE_DB", str(ROOT / "var" / "claimbridge.sqlite3"))).resolve()
LEGACY_DB_PATH = Path(os.environ.get("CLAIMBRIDGE_LEGACY_DB", str(ROOT / "legacy" / "claimbridge.db"))).resolve()
FRONTEND_DIST = ROOT / "frontend" / "dist"
SCHEMA_VERSION = 2

MONEY = re.compile(r"^-?[0-9]+\.[0-9]{2}$")
POSITIVE_MONEY = re.compile(r"^[0-9]+\.[0-9]{2}$")
LEGACY_TIME = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$")
PERIOD = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
STATUSES = {"draft", "submitted", "approved", "rejected", "paid"}
LEGACY_TO_STATUS = {"DRAFT": "draft", "SUBMITTED": "submitted", "APPROVED": "approved", "REJECTED": "rejected", "PAID": "paid"}
CATEGORIES = {"transport", "meal", "lodging", "office", "other", "adjustment"}
ACTIONS = {"created", "submitted", "approved", "rejected", "paid"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY,
    claim_no TEXT NOT NULL UNIQUE,
    employee_name TEXT NOT NULL,
    department TEXT NOT NULL,
    purpose TEXT NOT NULL,
    status TEXT NOT NULL,
    currency TEXT NOT NULL,
    total_cents INTEGER NOT NULL,
    period TEXT NOT NULL,
    version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    submitted_at TEXT NULL,
    decided_at TEXT NULL,
    paid_at TEXT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claim_lines (
    id INTEGER PRIMARY KEY,
    claim_id INTEGER NOT NULL REFERENCES claims(id),
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS claim_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id INTEGER NOT NULL REFERENCES claims(id),
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY,
    department TEXT NOT NULL,
    period TEXT NOT NULL,
    limit_cents INTEGER NOT NULL,
    committed_cents INTEGER NOT NULL,
    UNIQUE(department, period)
);
CREATE TABLE IF NOT EXISTS idempotency_records (
    key TEXT PRIMARY KEY,
    claim_id INTEGER NOT NULL,
    request_fingerprint TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS migration_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_sha256 TEXT NOT NULL UNIQUE,
    source_path TEXT NOT NULL,
    imported_claims INTEGER NOT NULL,
    imported_lines INTEGER NOT NULL,
    imported_events INTEGER NOT NULL,
    imported_budgets INTEGER NOT NULL,
    applied_at TEXT NOT NULL
);
"""


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_schema() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


@contextmanager
def immediate() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _text(value: Any, entity: str, row_id: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": entity, "id": row_id, "reason": f"{field} 不能为空"})
    return value


def _cents(value: Any, entity: str, row_id: Any, allow_negative: bool) -> int:
    pattern = MONEY if allow_negative else POSITIVE_MONEY
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": entity, "id": row_id, "reason": "金额格式不合法"})
    return int(Decimal(value) * 100)


def _moment(value: Any, entity: str, row_id: Any, field: str, required: bool = False) -> datetime | None:
    if value is None:
        if required:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": entity, "id": row_id, "reason": f"{field} 不能为空"})
        return None
    if not isinstance(value, str) or not LEGACY_TIME.fullmatch(value):
        raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": entity, "id": row_id, "reason": f"{field} 时间格式不合法"})
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": entity, "id": row_id, "reason": f"{field} 不是有效时间"})


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _legacy_iso(value: str | None) -> str | None:
    if value is None:
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M:%S")


def money_text(cents: int) -> str:
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def summary(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    keys = (
        "id", "claim_no", "employee_name", "department", "purpose", "status", "currency",
        "total_cents", "period", "version", "created_at", "submitted_at", "decided_at", "paid_at", "updated_at",
    )
    return {key: data[key] for key in keys}


def load_detail(conn: sqlite3.Connection, claim_id: int) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]] | None:
    claim = conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
    if claim is None:
        return None
    lines = [dict(row) for row in conn.execute("SELECT * FROM claim_lines WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()]
    events = [dict(row) for row in conn.execute("SELECT * FROM claim_events WHERE claim_id=? ORDER BY id", (claim_id,)).fetchall()]
    return dict(claim), lines, events


def detail_dict(claim: dict[str, Any], lines: list[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, Any]:
    result = summary(claim)
    result["lines"] = lines
    result["events"] = events
    return result


def legacy_view(claim: dict[str, Any], lines: list[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": claim["id"],
        "claim_no": claim["claim_no"],
        "employee": claim["employee_name"],
        "department": claim["department"],
        "purpose": claim["purpose"],
        "status": claim["status"].upper(),
        "currency": claim["currency"],
        "amount": money_text(claim["total_cents"]),
        "budget_period": claim["period"],
        "version": claim["version"],
        "created_at": _legacy_iso(claim["created_at"]),
        "submitted_at": _legacy_iso(claim["submitted_at"]),
        "decided_at": _legacy_iso(claim["decided_at"]),
        "paid_at": _legacy_iso(claim["paid_at"]),
        "lines": [
            {"id": line["id"], "category": line["category"], "description": line["description"], "amount": money_text(line["amount_cents"])}
            for line in lines
        ],
        "events": [
            {"id": event["id"], "action": event["action"], "actor": event["actor"], "note": event["note"], "at": _legacy_iso(event["created_at"])}
            for event in events
        ],
    }


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "claims": conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0],
        "lines": conn.execute("SELECT COUNT(*) FROM claim_lines").fetchone()[0],
        "events": conn.execute("SELECT COUNT(*) FROM claim_events").fetchone()[0],
        "budgets": conn.execute("SELECT COUNT(*) FROM budgets").fetchone()[0],
    }


def _read_snapshot(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not path.is_file():
        raise ApiError(422, "migration_invalid", "旧库文件不存在", {"entity": "file", "id": None, "reason": "missing"})
    try:
        conn = sqlite3.connect(str(path), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        names = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"claims", "claim_lines", "claim_events", "budgets"} <= names:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "schema", "id": None, "reason": "缺少数据表"})
        raw_budgets = [dict(row) for row in conn.execute("SELECT * FROM budgets ORDER BY id").fetchall()]
        raw_claims = [dict(row) for row in conn.execute("SELECT * FROM claims ORDER BY id").fetchall()]
        raw_lines = [dict(row) for row in conn.execute("SELECT * FROM claim_lines ORDER BY id").fetchall()]
        raw_events = [dict(row) for row in conn.execute("SELECT * FROM claim_events ORDER BY id").fetchall()]
    except ApiError:
        raise
    except sqlite3.Error as exc:
        raise ApiError(422, "migration_invalid", "旧库无法读取", {"entity": "file", "id": None, "reason": str(exc)})
    finally:
        try:
            conn.close()
        except Exception:
            pass

    budgets: list[dict[str, Any]] = []
    keys: dict[tuple[str, str], int] = {}
    for row in raw_budgets:
        row_id = row["id"]
        if not isinstance(row_id, int) or row_id <= 0:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "budget", "id": row_id, "reason": "ID 不合法"})
        department = _text(row["department"], "budget", row_id, "department")
        period = row["period"]
        if not isinstance(period, str) or not PERIOD.fullmatch(period):
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "budget", "id": row_id, "reason": "期间不合法"})
        if (department, period) in keys:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "budget", "id": row_id, "reason": "部门期间预算重复"})
        keys[(department, period)] = row_id
        budgets.append({"id": row_id, "department": department, "period": period, "limit_cents": _cents(row["limit_text"], "budget", row_id, False)})

    claims: list[dict[str, Any]] = []
    seen_claim_no: set[str] = set()
    for row in raw_claims:
        row_id = row["id"]
        if not isinstance(row_id, int) or row_id <= 0:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": row_id, "reason": "ID 不合法"})
        claim_no = _text(row["claim_no"], "claim", row_id, "claim_no")
        if claim_no in seen_claim_no:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": row_id, "reason": "claim_no 重复"})
        seen_claim_no.add(claim_no)
        employee = _text(row["employee"], "claim", row_id, "employee")
        department = _text(row["department"], "claim", row_id, "department")
        purpose = _text(row["purpose"], "claim", row_id, "purpose")
        status = LEGACY_TO_STATUS.get(row["status"])
        if status is None or row["currency"] != "CNY":
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": row_id, "reason": "状态或币种不合法"})
        period = row["budget_period"]
        if not isinstance(period, str) or not PERIOD.fullmatch(period) or (department, period) not in keys:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": row_id, "reason": "期间无匹配预算"})
        version = row["version"]
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": row_id, "reason": "version 不合法"})
        total = _cents(row["amount_text"], "claim", row_id, False)
        if total <= 0:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": row_id, "reason": "申请合计必须大于 0"})
        created = _moment(row["created_at"], "claim", row_id, "created_at", True)
        submitted = _moment(row["submitted_at"], "claim", row_id, "submitted_at")
        decided = _moment(row["decided_at"], "claim", row_id, "decided_at")
        paid = _moment(row["paid_at"], "claim", row_id, "paid_at")
        updated = max(value for value in (created, submitted, decided, paid) if value is not None)
        claims.append(
            {
                "id": row_id,
                "claim_no": claim_no,
                "employee_name": employee,
                "department": department,
                "purpose": purpose,
                "status": status,
                "currency": "CNY",
                "total_cents": total,
                "period": period,
                "version": version,
                "created_at": _iso(created),
                "submitted_at": _iso(submitted) if submitted else None,
                "decided_at": _iso(decided) if decided else None,
                "paid_at": _iso(paid) if paid else None,
                "updated_at": _iso(updated),
            }
        )

    claim_ids = {claim["id"] for claim in claims}
    lines: list[dict[str, Any]] = []
    by_claim: dict[int, list[dict[str, Any]]] = {}
    for row in raw_lines:
        row_id = row["id"]
        if not isinstance(row_id, int) or row_id <= 0 or row["claim_id"] not in claim_ids:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "line", "id": row_id, "reason": "明细归属不合法"})
        if row["category"] not in CATEGORIES:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "line", "id": row_id, "reason": "类别不合法"})
        line = {
            "id": row_id,
            "claim_id": row["claim_id"],
            "category": row["category"],
            "description": _text(row["description"], "line", row_id, "description"),
            "amount_cents": _cents(row["amount_text"], "line", row_id, True),
        }
        if line["amount_cents"] == 0:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "line", "id": row_id, "reason": "明细金额不得为 0"})
        lines.append(line)
        by_claim.setdefault(line["claim_id"], []).append(line)
    for claim in claims:
        own = by_claim.get(claim["id"], [])
        line_total = sum(line["amount_cents"] for line in own)
        if not own or line_total != claim["total_cents"] or line_total <= 0:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "claim", "id": claim["id"], "reason": "明细合计不一致"})

    events: list[dict[str, Any]] = []
    for row in raw_events:
        row_id = row["id"]
        if not isinstance(row_id, int) or row_id <= 0 or row["claim_id"] not in claim_ids:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "event", "id": row_id, "reason": "事件归属不合法"})
        if row["action"] not in ACTIONS or not isinstance(row["note"], str):
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "event", "id": row_id, "reason": "事件字段不合法"})
        occurred = _moment(row["created_at"], "event", row_id, "created_at", True)
        events.append(
            {
                "id": row_id,
                "claim_id": row["claim_id"],
                "action": row["action"],
                "actor": _text(row["actor"], "event", row_id, "actor"),
                "note": row["note"],
                "created_at": _iso(occurred),
            }
        )

    committed: dict[tuple[str, str], int] = {}
    for claim in claims:
        if claim["status"] in {"approved", "paid"}:
            key = (claim["department"], claim["period"])
            committed[key] = committed.get(key, 0) + claim["total_cents"]
    for key, value in committed.items():
        budget_id = keys[key]
        limit = next(budget["limit_cents"] for budget in budgets if budget["id"] == budget_id)
        if value > limit:
            raise ApiError(422, "migration_invalid", "旧库数据校验失败", {"entity": "budget", "id": budget_id, "reason": "已通过金额超过预算上限"})
    return claims, lines, events, budgets


def migrate_legacy() -> dict[str, Any]:
    path = LEGACY_DB_PATH
    if not path.is_file():
        raise ApiError(422, "migration_invalid", "旧库文件不存在", {"entity": "file", "id": None, "reason": "missing"})
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    claims, lines, events, budgets = _read_snapshot(path)
    with immediate() as conn:
        existing_run = conn.execute("SELECT * FROM migration_runs WHERE source_sha256=?", (sha,)).fetchone()
        if existing_run is not None:
            return {
                "migration_id": existing_run["id"],
                "source_sha256": sha,
                "already_applied": True,
                "imported": {
                    "claims": existing_run["imported_claims"],
                    "lines": existing_run["imported_lines"],
                    "events": existing_run["imported_events"],
                    "budgets": existing_run["imported_budgets"],
                },
                "total": table_counts(conn),
            }
        existing_budgets = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM budgets").fetchall()}
        budget_by_key = {(row["department"], row["period"]): row["id"] for row in existing_budgets.values()}
        new_budget_ids: set[int] = set()
        for budget in budgets:
            current = existing_budgets.get(budget["id"])
            if current is not None:
                if any(current[field] != budget[field] for field in ("department", "period", "limit_cents")):
                    raise ApiError(409, "migration_conflict", "预算与已导入数据冲突", {"entity": "budget", "id": budget["id"]})
                continue
            key = (budget["department"], budget["period"])
            if key in budget_by_key:
                raise ApiError(409, "migration_conflict", "预算与已导入数据冲突", {"entity": "budget", "id": budget["id"]})
            conn.execute(
                "INSERT INTO budgets (id, department, period, limit_cents, committed_cents) VALUES (?, ?, ?, ?, 0)",
                (budget["id"], budget["department"], budget["period"], budget["limit_cents"]),
            )
            new_budget_ids.add(budget["id"])
            budget_by_key[key] = budget["id"]

        existing_claims = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM claims").fetchall()}
        claim_no_ids = {row["claim_no"]: row["id"] for row in existing_claims.values()}
        new_claim_ids: set[int] = set()
        for claim in claims:
            current = existing_claims.get(claim["id"])
            if current is not None:
                if current != claim:
                    raise ApiError(409, "migration_conflict", "申请与已导入数据冲突", {"entity": "claim", "id": claim["id"]})
                continue
            if claim["claim_no"] in claim_no_ids:
                raise ApiError(409, "migration_conflict", "申请与已导入数据冲突", {"entity": "claim", "id": claim["id"]})
            conn.execute(
                "INSERT INTO claims (id, claim_no, employee_name, department, purpose, status, currency, total_cents, period, version, created_at, submitted_at, decided_at, paid_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                tuple(claim[key] for key in ("id", "claim_no", "employee_name", "department", "purpose", "status", "currency", "total_cents", "period", "version", "created_at", "submitted_at", "decided_at", "paid_at", "updated_at")),
            )
            new_claim_ids.add(claim["id"])
            claim_no_ids[claim["claim_no"]] = claim["id"]

        existing_lines = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM claim_lines").fetchall()}
        new_line_ids: set[int] = set()
        for line in lines:
            current = existing_lines.get(line["id"])
            if current is not None:
                if current != line:
                    raise ApiError(409, "migration_conflict", "明细与已导入数据冲突", {"entity": "line", "id": line["id"]})
                continue
            conn.execute(
                "INSERT INTO claim_lines (id, claim_id, category, description, amount_cents) VALUES (?, ?, ?, ?, ?)",
                (line["id"], line["claim_id"], line["category"], line["description"], line["amount_cents"]),
            )
            new_line_ids.add(line["id"])

        existing_events = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM claim_events").fetchall()}
        new_event_ids: set[int] = set()
        for event in events:
            current = existing_events.get(event["id"])
            if current is not None:
                if current != event:
                    raise ApiError(409, "migration_conflict", "事件与已导入数据冲突", {"entity": "event", "id": event["id"]})
                continue
            conn.execute(
                "INSERT INTO claim_events (id, claim_id, action, actor, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (event["id"], event["claim_id"], event["action"], event["actor"], event["note"], event["created_at"]),
            )
            new_event_ids.add(event["id"])

        deltas: dict[tuple[str, str], int] = {}
        for claim in claims:
            if claim["id"] in new_claim_ids and claim["status"] in {"approved", "paid"}:
                key = (claim["department"], claim["period"])
                deltas[key] = deltas.get(key, 0) + claim["total_cents"]
        for key, delta in deltas.items():
            row = conn.execute("SELECT * FROM budgets WHERE department=? AND period=?", key).fetchone()
            committed = row["committed_cents"] + delta
            if committed > row["limit_cents"]:
                raise ApiError(422, "migration_invalid", "已通过金额超过预算上限", {"entity": "budget", "id": row["id"], "reason": "committed exceeds limit"})
            conn.execute("UPDATE budgets SET committed_cents=? WHERE id=?", (committed, row["id"]))

        imported = {"claims": len(new_claim_ids), "lines": len(new_line_ids), "events": len(new_event_ids), "budgets": len(new_budget_ids)}
        cursor = conn.execute(
            "INSERT INTO migration_runs (source_sha256, source_path, imported_claims, imported_lines, imported_events, imported_budgets, applied_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sha, str(path.resolve()), imported["claims"], imported["lines"], imported["events"], imported["budgets"], now_iso()),
        )
        return {
            "migration_id": cursor.lastrowid,
            "source_sha256": sha,
            "already_applied": False,
            "imported": imported,
            "total": table_counts(conn),
        }


def migration_status() -> dict[str, Any]:
    conn = connect()
    try:
        latest = conn.execute("SELECT * FROM migration_runs ORDER BY id DESC LIMIT 1").fetchone()
        return {
            "applied": latest is not None,
            "migration_id": latest["id"] if latest else None,
            "source_sha256": latest["source_sha256"] if latest else None,
            "applied_at": latest["applied_at"] if latest else None,
            "total": table_counts(conn),
        }
    finally:
        conn.close()
