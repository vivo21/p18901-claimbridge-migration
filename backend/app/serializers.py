from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

STATUS_LABELS = {
    "draft": "草稿",
    "submitted": "待审批",
    "approved": "已通过",
    "rejected": "已驳回",
    "paid": "已支付",
}
ACTION_LABELS = {
    "created": "创建",
    "submitted": "提交",
    "approved": "通过",
    "rejected": "驳回",
    "paid": "支付",
}
CATEGORY_LABELS = {
    "transport": "交通",
    "meal": "餐饮",
    "lodging": "住宿",
    "office": "办公",
    "other": "其他",
    "adjustment": "调整",
}


def check_timestamp(value: str) -> str:
    datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    return value


def legacy_from_target_timestamp(value: str | None) -> str | None:
    if value is None:
        return None
    return datetime.strptime(check_timestamp(value), "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M:%S")


def money_text(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    value = abs(cents)
    return f"{sign}{value // 100}.{value % 100:02d}"


def claim_summary(claim: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": claim["id"],
        "claim_no": claim["claim_no"],
        "employee_name": claim["employee_name"],
        "department": claim["department"],
        "purpose": claim["purpose"],
        "status": claim["status"],
        "currency": claim["currency"],
        "total_cents": claim["total_cents"],
        "period": claim["period"],
        "version": claim["version"],
        "created_at": claim["created_at"],
        "submitted_at": claim["submitted_at"],
        "decided_at": claim["decided_at"],
        "paid_at": claim["paid_at"],
        "updated_at": claim["updated_at"],
    }


def line_dict(line: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": line["id"],
        "claim_id": line["claim_id"],
        "category": line["category"],
        "description": line["description"],
        "amount_cents": line["amount_cents"],
    }


def event_dict(event: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": event["id"],
        "claim_id": event["claim_id"],
        "action": event["action"],
        "actor": event["actor"],
        "note": event["note"],
        "created_at": event["created_at"],
    }


def claim_detail(claim: Mapping[str, Any], lines: list[Mapping[str, Any]], events: list[Mapping[str, Any]]) -> dict[str, Any]:
    result = claim_summary(claim)
    result["lines"] = [line_dict(line) for line in lines]
    result["events"] = [event_dict(event) for event in events]
    return result


def legacy_claim(
    claim: Mapping[str, Any], lines: list[Mapping[str, Any]], events: list[Mapping[str, Any]]
) -> dict[str, Any]:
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
        "created_at": legacy_from_target_timestamp(claim["created_at"]),
        "submitted_at": legacy_from_target_timestamp(claim["submitted_at"]),
        "decided_at": legacy_from_target_timestamp(claim["decided_at"]),
        "paid_at": legacy_from_target_timestamp(claim["paid_at"]),
        "lines": [
            {
                "id": line["id"],
                "category": line["category"],
                "description": line["description"],
                "amount": money_text(line["amount_cents"]),
            }
            for line in lines
        ],
        "events": [
            {
                "id": event["id"],
                "action": event["action"],
                "actor": event["actor"],
                "note": event["note"],
                "at": legacy_from_target_timestamp(event["created_at"]),
            }
            for event in events
        ],
    }
