"""Deterministic synthetic source database for the ClaimBridge migration task.

All names, claims, budgets and events are fictional and created for this task.
The committed database is the source of truth; this script documents how it was
generated and is intentionally not run by the verifier.
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CLAIMS = [
    {
        "id": 1001, "claim_no": "CB-2026-0001", "employee": "林晓", "department": "产品设计",
        "purpose": "杭州客户访谈差旅", "status": "SUBMITTED", "period": "2026-10", "version": 2,
        "created_at": "2026-10-08 08:40:00", "submitted_at": "2026-10-08 09:15:00",
        "decided_at": None, "paid_at": None,
        "lines": [
            (1, "transport", "高铁往返", "880.00"),
            (2, "lodging", "两晚住宿", "360.50"),
            (3, "meal", "访谈日餐费", "40.00"),
        ],
    },
    {
        "id": 1002, "claim_no": "CB-2026-0002", "employee": "周宁", "department": "产品设计",
        "purpose": "设计工具年度订阅", "status": "APPROVED", "period": "2026-10", "version": 3,
        "created_at": "2026-10-02 02:10:00", "submitted_at": "2026-10-02 03:00:00",
        "decided_at": "2026-10-04 06:20:00", "paid_at": None,
        "lines": [
            (4, "office", "协作设计工具年费", "1200.00"),
            (5, "adjustment", "早鸟优惠减项", "-50.00"),
        ],
    },
    {
        "id": 1003, "claim_no": "CB-2026-0003", "employee": "陈澄", "department": "市场运营",
        "purpose": "秋季投放复盘餐费", "status": "SUBMITTED", "period": "2026-10", "version": 2,
        "created_at": "2026-10-11 11:20:00", "submitted_at": "2026-10-12 01:30:00",
        "decided_at": None, "paid_at": None,
        "lines": [
            (6, "meal", "投放团队复盘午餐", "260.00"),
            (7, "transport", "往返打车", "35.60"),
        ],
    },
    {
        "id": 1004, "claim_no": "CB-2026-0004", "employee": "陈澄", "department": "市场运营",
        "purpose": "展会物料加急采购 & 运费", "status": "REJECTED", "period": "2026-10", "version": 3,
        "created_at": "2026-10-04 02:00:00", "submitted_at": "2026-10-05 02:30:00",
        "decided_at": "2026-10-06 07:45:00", "paid_at": None,
        "reject_note": "超出当期预算安排",
        "lines": [(8, "office", "加急印刷物料", "2100.00")],
    },
    {
        "id": 1005, "claim_no": "CB-2026-0005", "employee": "赵衡", "department": "研发中心",
        "purpose": "测试机柜托管费", "status": "PAID", "period": "2026-10", "version": 4,
        "created_at": "2026-10-01 03:00:00", "submitted_at": "2026-10-02 01:10:00",
        "decided_at": "2026-10-03 04:30:00", "paid_at": "2026-10-05 08:00:00",
        "lines": [(9, "office", "季度机柜托管", "3600.00")],
    },
    {
        "id": 1006, "claim_no": "CB-2026-0006", "employee": "孙予", "department": "研发中心",
        "purpose": "线上故障复盘餐费", "status": "SUBMITTED", "period": "2026-10", "version": 2,
        "created_at": "2026-10-15 08:00:00", "submitted_at": "2026-10-15 09:10:00",
        "decided_at": None, "paid_at": None,
        "lines": [
            (10, "meal", "复盘会晚餐", "420.00"),
            (11, "transport", "夜间打车", "56.40"),
        ],
    },
    {
        "id": 1007, "claim_no": "CB-2026-0007", "employee": "林晓", "department": "产品设计",
        "purpose": "用户访谈礼品采购", "status": "DRAFT", "period": "2026-11", "version": 1,
        "created_at": "2026-11-02 01:40:00", "submitted_at": None,
        "decided_at": None, "paid_at": None,
        "lines": [
            (12, "other", "受访者礼品", "180.00"),
            (13, "adjustment", "批量采购让利", "-0.10"),
            (14, "transport", "配送费", "0.10"),
        ],
    },
    {
        "id": 1008, "claim_no": "CB-2026-0008", "employee": "周宁", "department": "产品设计",
        "purpose": "可用性测试场地费", "status": "SUBMITTED", "period": "2026-11", "version": 2,
        "created_at": "2026-11-04 04:00:00", "submitted_at": "2026-11-04 06:10:00",
        "decided_at": None, "paid_at": None,
        "lines": [
            (15, "office", "测试场地租赁", "1600.00"),
            (16, "transport", "设备搬运", "120.00"),
        ],
    },
    {
        "id": 1009, "claim_no": "CB-2026-0009", "employee": "罗晴", "department": "市场运营",
        "purpose": "十一月内容拍摄差旅", "status": "SUBMITTED", "period": "2026-11", "version": 2,
        "created_at": "2026-11-06 02:30:00", "submitted_at": "2026-11-07 00:50:00",
        "decided_at": None, "paid_at": None,
        "lines": [
            (17, "transport", "高铁往返", "920.00"),
            (18, "lodging", "两晚住宿", "480.00"),
            (19, "meal", "拍摄日餐费", "130.00"),
        ],
    },
    {
        "id": 1010, "claim_no": "CB-2026-0010", "employee": "赵衡", "department": "研发中心",
        "purpose": "数据库巡检差旅", "status": "APPROVED", "period": "2026-11", "version": 3,
        "created_at": "2026-11-03 03:10:00", "submitted_at": "2026-11-03 05:00:00",
        "decided_at": "2026-11-04 02:20:00", "paid_at": None,
        "lines": [
            (20, "transport", "往返高铁", "1320.00"),
            (21, "lodging", "两晚住宿", "560.00"),
            (22, "meal", "巡检日餐费", "90.00"),
        ],
    },
    {
        "id": 1011, "claim_no": "CB-2026-0011", "employee": "孙予", "department": "研发中心",
        "purpose": "压测环境临时扩容", "status": "SUBMITTED", "period": "2026-11", "version": 2,
        "created_at": "2026-11-10 01:20:00", "submitted_at": "2026-11-10 02:40:00",
        "decided_at": None, "paid_at": None,
        "lines": [(23, "office", "临时计算资源", "7200.00")],
    },
    {
        "id": 1012, "claim_no": "CB-2026-0012", "employee": "罗晴", "department": "市场运营",
        "purpose": "客户答谢会场地定金", "status": "REJECTED", "period": "2026-11", "version": 3,
        "created_at": "2026-11-08 05:30:00", "submitted_at": "2026-11-08 06:10:00",
        "decided_at": "2026-11-09 03:00:00", "paid_at": None,
        "reject_note": "活动方案尚未确认",
        "lines": [(24, "office", "答谢会场地定金", "1800.00")],
    },
]

BUDGETS = [
    (1, "产品设计", "2026-10", "5000.00"),
    (2, "市场运营", "2026-10", "3000.00"),
    (3, "研发中心", "2026-10", "9000.00"),
    (4, "产品设计", "2026-11", "4000.00"),
    (5, "市场运营", "2026-11", "2500.00"),
    (6, "研发中心", "2026-11", "9000.00"),
]


def build(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE claims (
            id INTEGER PRIMARY KEY,
            claim_no TEXT,
            employee TEXT,
            department TEXT,
            purpose TEXT,
            status TEXT,
            currency TEXT,
            amount_text TEXT,
            budget_period TEXT,
            version INTEGER,
            created_at TEXT,
            submitted_at TEXT,
            decided_at TEXT,
            paid_at TEXT
        );
        CREATE TABLE claim_lines (
            id INTEGER PRIMARY KEY,
            claim_id INTEGER,
            category TEXT,
            description TEXT,
            amount_text TEXT
        );
        CREATE TABLE claim_events (
            id INTEGER PRIMARY KEY,
            claim_id INTEGER,
            action TEXT,
            actor TEXT,
            note TEXT,
            created_at TEXT
        );
        CREATE TABLE budgets (
            id INTEGER PRIMARY KEY,
            department TEXT,
            period TEXT,
            limit_text TEXT
        );
        """
    )
    for budget in BUDGETS:
        conn.execute("INSERT INTO budgets VALUES (?, ?, ?, ?)", budget)
    event_id = 0
    for claim in CLAIMS:
        line_sum = sum(int(amount.replace(".", "")) for _, _, _, amount in claim["lines"])
        amount_text = f"{line_sum // 100}.{line_sum % 100:02d}"
        conn.execute(
            "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                claim["id"], claim["claim_no"], claim["employee"], claim["department"], claim["purpose"],
                claim["status"], "CNY", amount_text, claim["period"], claim["version"], claim["created_at"],
                claim["submitted_at"], claim["decided_at"], claim["paid_at"],
            ),
        )
        for line_id, category, description, amount in claim["lines"]:
            conn.execute(
                "INSERT INTO claim_lines VALUES (?, ?, ?, ?, ?)",
                (line_id, claim["id"], category, description, amount),
            )
        event_id += 1
        events = [(event_id, claim["id"], "created", claim["employee"], "创建报销申请", claim["created_at"])]
        if claim["submitted_at"]:
            event_id += 1
            events.append((event_id, claim["id"], "submitted", claim["employee"], "提交审批", claim["submitted_at"]))
        if claim["decided_at"] and claim["status"] in {"APPROVED", "PAID"}:
            event_id += 1
            events.append((event_id, claim["id"], "approved", "顾岚", "票据齐全，同意报销", claim["decided_at"]))
        if claim["decided_at"] and claim["status"] == "REJECTED":
            event_id += 1
            events.append((event_id, claim["id"], "rejected", "顾岚", claim["reject_note"], claim["decided_at"]))
        if claim["paid_at"]:
            event_id += 1
            events.append((event_id, claim["id"], "paid", "秦川", "已完成付款", claim["paid_at"]))
        conn.executemany("INSERT INTO claim_events VALUES (?, ?, ?, ?, ?, ?)", events)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "legacy" / "claimbridge.db"))
    args = parser.parse_args()
    build(Path(args.out))
    print(f"seeded {args.out}: {len(CLAIMS)} claims, 24 lines, 29 events, {len(BUDGETS)} budgets")
