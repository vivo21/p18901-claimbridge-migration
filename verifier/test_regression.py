from __future__ import annotations

import sqlite3
from pathlib import Path

import httpx

from verifier.support import (
    add_claim,
    copy_legacy,
    count,
    decision,
    live_backend,
    migrate,
    sqlite_one,
)


def _migrated(base_url: str) -> None:
    response = migrate(base_url)
    assert response.status_code == 200, response.text


def test_ac4_migration_replay_does_not_erase_new_approvals(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server.base_url)
        approved = decision(
            server.base_url,
            1001,
            2,
            note="票据齐全，同意报销",
            key="regression-approve-1001",
        )
        assert approved.status_code == 200, approved.text
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=1")["committed_cents"] == 243050
        assert count(server.db_path, "claim_events") == 30
        assert count(server.db_path, "idempotency_records") == 1

        replay = migrate(server.base_url)
        assert replay.status_code == 200, replay.text
        assert replay.json()["already_applied"] is True
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=1")["committed_cents"] == 243050
        assert sqlite_one(server.db_path, "SELECT status, version FROM claims WHERE id=1001") == {
            "status": "approved",
            "version": 3,
        }
        assert count(server.db_path, "claim_events") == 30
        assert count(server.db_path, "idempotency_records") == 1

        replay_again = migrate(server.base_url)
        assert replay_again.status_code == 200
        assert replay_again.json()["already_applied"] is True
        assert count(server.db_path, "claims") == 12
        assert count(server.db_path, "migration_runs") == 1
        old = httpx.get(server.base_url + "/api/claims/1001", timeout=20).json()
        assert old["status"] == "approved"
        assert [event["action"] for event in old["events"]] == ["created", "submitted", "approved"]


def test_ac4_a_conflicting_snapshot_after_approval_rolls_back_without_touching_audit(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server.base_url)
        approved = decision(server.base_url, 1001, 2, note="同意", key="conflict-after-approve")
        assert approved.status_code == 200
        before_claim = sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1001")
        before_budget = sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=1")
        add_claim(
            legacy,
            claim_id=2002,
            claim_no="CB-2026-2002",
            amount_text="10.00",
            status="SUBMITTED",
            department="产品设计",
            period="2026-10",
            purpose="应被回滚的新增申请",
            line_id=101,
            event_start=101,
        )
        conn = sqlite3.connect(str(legacy))
        conn.execute("UPDATE claims SET purpose=? WHERE id=1001", ("旧库中被改写的事由",))
        conn.commit()
        conn.close()
        response = migrate(server.base_url)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "migration_conflict"
        assert response.json()["error"]["details"] == {"entity": "claim", "id": 1001}
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1001") == before_claim
        assert sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=1") == before_budget
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claims WHERE id=2002")["n"] == 0
        assert count(server.db_path, "claim_events") == 30
        assert count(server.db_path, "migration_runs") == 1
        assert count(server.db_path, "idempotency_records") == 1
        with sqlite3.connect(str(server.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_ac3_decision_failure_does_not_change_visible_list_or_budget() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        baseline_list = httpx.get(server.base_url + "/api/claims", timeout=20).json()
        baseline_budgets = httpx.get(server.base_url + "/api/budgets", timeout=20).json()
        baseline_detail = httpx.get(server.base_url + "/api/claims/1011", timeout=20).json()
        failed = decision(server.base_url, 1011, 2, key="failed-visible-1011")
        assert failed.status_code == 409
        assert httpx.get(server.base_url + "/api/claims", timeout=20).json() == baseline_list
        assert httpx.get(server.base_url + "/api/budgets", timeout=20).json() == baseline_budgets
        assert httpx.get(server.base_url + "/api/claims/1011", timeout=20).json() == baseline_detail
        assert count(server.db_path, "idempotency_records") == 0
