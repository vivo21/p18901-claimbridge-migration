from __future__ import annotations

import hashlib
import sqlite3

import httpx

from verifier.support import LEGACY_DB, LEGACY_SHA256, ROOT, live_legacy, sqlite_rows


def test_ac1_legacy_database_is_frozen_and_complete() -> None:
    digest = hashlib.sha256(LEGACY_DB.read_bytes()).hexdigest()
    assert digest == LEGACY_SHA256
    counts = {
        table: sqlite_rows(LEGACY_DB, f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        for table in ("claims", "claim_lines", "claim_events", "budgets")
    }
    assert counts == {"claims": 12, "claim_lines": 24, "claim_events": 29, "budgets": 6}
    claim = sqlite_rows(LEGACY_DB, "SELECT * FROM claims WHERE id=1007")[0]
    assert claim["amount_text"] == "180.00"
    assert claim["submitted_at"] is None
    lines = sqlite_rows(LEGACY_DB, "SELECT * FROM claim_lines WHERE claim_id=1007 ORDER BY id")
    assert [line["amount_text"] for line in lines] == ["180.00", "-0.10", "0.10"]


def test_ac1_legacy_service_is_the_literal_read_oracle() -> None:
    with live_legacy() as base_url:
        listed = httpx.get(base_url + "/legacy/claims", timeout=20).json()
        assert listed["pagination"] == {"limit": 25, "offset": 0, "total": 12}
        assert [item["id"] for item in listed["items"]] == list(range(1001, 1013))
        item = httpx.get(base_url + "/legacy/claims/1002", timeout=20).json()
        assert item == {
            "id": 1002,
            "claim_no": "CB-2026-0002",
            "employee": "周宁",
            "department": "产品设计",
            "purpose": "设计工具年度订阅",
            "status": "APPROVED",
            "currency": "CNY",
            "amount": "1150.00",
            "budget_period": "2026-10",
            "version": 3,
            "created_at": "2026-10-02 02:10:00",
            "submitted_at": "2026-10-02 03:00:00",
            "decided_at": "2026-10-04 06:20:00",
            "paid_at": None,
            "lines": [
                {"id": 4, "category": "office", "description": "协作设计工具年费", "amount": "1200.00"},
                {"id": 5, "category": "adjustment", "description": "早鸟优惠减项", "amount": "-50.00"},
            ],
            "events": [
                {"id": 3, "action": "created", "actor": "周宁", "note": "创建报销申请", "at": "2026-10-02 02:10:00"},
                {"id": 4, "action": "submitted", "actor": "周宁", "note": "提交审批", "at": "2026-10-02 03:00:00"},
                {"id": 5, "action": "approved", "actor": "顾岚", "note": "票据齐全，同意报销", "at": "2026-10-04 06:20:00"},
            ],
        }
        missing = httpx.get(base_url + "/legacy/claims/999999", timeout=20)
        assert missing.status_code == 404
        assert missing.json() == {"detail": "Claim not found"}


def test_ac6_package_documents_and_license_are_present() -> None:
    for name in ("README.md", "TASK.md", "SOURCES.md", "THIRD_PARTY_NOTICES.md", "LICENSE", "EVIDENCE.md"):
        path = ROOT / name
        assert path.is_file(), name
        assert path.stat().st_size > 100, name
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Copyright" in license_text


def test_ac1_legacy_tables_have_no_hidden_foreign_key_or_unique_constraints() -> None:
    conn = sqlite3.connect(str(LEGACY_DB))
    try:
        for table in ("claims", "claim_lines", "claim_events", "budgets"):
            assert conn.execute(f"PRAGMA foreign_key_list({table})").fetchall() == []
            assert conn.execute(f"PRAGMA index_list({table})").fetchall() == []
    finally:
        conn.close()
