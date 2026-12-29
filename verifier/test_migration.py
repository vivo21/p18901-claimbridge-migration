from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from pathlib import Path

import httpx
import pytest

from verifier.support import (
    LEGACY_DB,
    add_budget,
    add_claim,
    copy_legacy,
    count,
    live_backend,
    migrate,
    money_to_cents,
    sqlite_one,
    sqlite_rows,
)

BASE_IMPORT = {"claims": 12, "lines": 24, "events": 29, "budgets": 6}


def _migrated(server) -> dict:
    response = migrate(server.base_url)
    assert response.status_code == 200, response.text
    return response.json()


def _assert_migration_invalid_details(error: dict) -> None:
    details = error["details"]
    assert isinstance(details, dict)
    assert isinstance(details.get("entity"), str) and details["entity"].strip()
    assert isinstance(details.get("reason"), str) and details["reason"].strip()
    assert any(
        key not in {"entity", "reason"} and value not in (None, "", [], {})
        for key, value in details.items()
    ), details


def test_ac2_first_migration_is_exact_and_matches_independent_oracle(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        response = migrate(server.base_url)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["already_applied"] is False
        assert body["imported"] == BASE_IMPORT
        assert body["total"] == BASE_IMPORT
        assert body["source_sha256"] == "466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b"
        assert body["migration_id"] == 1

        legacy_claims = {row["id"]: row for row in sqlite_rows(legacy, "SELECT * FROM claims ORDER BY id")}
        target_claims = {row["id"]: row for row in sqlite_rows(server.db_path, "SELECT * FROM claims ORDER BY id")}
        assert set(target_claims) == set(legacy_claims) == set(range(1001, 1013))
        status_map = {"DRAFT": "draft", "SUBMITTED": "submitted", "APPROVED": "approved", "REJECTED": "rejected", "PAID": "paid"}
        for claim_id, source in legacy_claims.items():
            target = target_claims[claim_id]
            assert target["claim_no"] == source["claim_no"]
            assert target["employee_name"] == source["employee"]
            assert target["department"] == source["department"]
            assert target["purpose"] == source["purpose"]
            assert target["status"] == status_map[source["status"]]
            assert target["currency"] == "CNY"
            assert target["period"] == source["budget_period"]
            assert target["version"] == source["version"]
            assert target["total_cents"] == money_to_cents(source["amount_text"])
            for field in ("created_at", "submitted_at", "decided_at", "paid_at"):
                legacy_value = source[field]
                target_value = target[field]
                if legacy_value is None:
                    assert target_value is None
                else:
                    assert target_value == legacy_value.replace(" ", "T") + "Z"
            non_null = [value for value in (source["created_at"], source["submitted_at"], source["decided_at"], source["paid_at"]) if value]
            assert target["updated_at"] == max(non_null).replace(" ", "T") + "Z"

        assert target_claims[1001]["total_cents"] == 128050
        assert target_claims[1002]["total_cents"] == 115000
        assert target_claims[1007]["total_cents"] == 18000
        assert target_claims[1011]["total_cents"] == 720000
        assert target_claims[1007]["submitted_at"] is None
        assert target_claims[1005]["updated_at"] == "2026-10-05T08:00:00Z"

        source_lines = {row["id"]: row for row in sqlite_rows(legacy, "SELECT * FROM claim_lines ORDER BY id")}
        target_lines = {row["id"]: row for row in sqlite_rows(server.db_path, "SELECT * FROM claim_lines ORDER BY id")}
        assert set(target_lines) == set(source_lines) == set(range(1, 25))
        for line_id, source in source_lines.items():
            assert target_lines[line_id]["claim_id"] == source["claim_id"]
            assert target_lines[line_id]["category"] == source["category"]
            assert target_lines[line_id]["description"] == source["description"]
            expected_cents = int(Decimal(source["amount_text"]) * 100)
            assert target_lines[line_id]["amount_cents"] == expected_cents
        assert target_lines[5]["amount_cents"] == -5000
        assert [target_lines[i]["amount_cents"] for i in (12, 13, 14)] == [18000, -10, 10]

        source_events = {row["id"]: row for row in sqlite_rows(legacy, "SELECT * FROM claim_events ORDER BY id")}
        target_events = {row["id"]: row for row in sqlite_rows(server.db_path, "SELECT * FROM claim_events ORDER BY id")}
        assert set(target_events) == set(source_events) == set(range(1, 30))
        for event_id, source in source_events.items():
            assert target_events[event_id]["claim_id"] == source["claim_id"]
            assert target_events[event_id]["action"] == source["action"]
            assert target_events[event_id]["actor"] == source["actor"]
            assert target_events[event_id]["note"] == source["note"]
            assert target_events[event_id]["created_at"] == source["created_at"].replace(" ", "T") + "Z"

        source_budgets = {row["id"]: row for row in sqlite_rows(legacy, "SELECT * FROM budgets ORDER BY id")}
        target_budgets = {row["id"]: row for row in sqlite_rows(server.db_path, "SELECT * FROM budgets ORDER BY id")}
        assert set(target_budgets) == set(source_budgets) == set(range(1, 7))
        committed: dict[tuple[str, str], int] = {}
        for claim in target_claims.values():
            if claim["status"] in {"approved", "paid"}:
                key = (claim["department"], claim["period"])
                committed[key] = committed.get(key, 0) + claim["total_cents"]
        for budget_id, target in target_budgets.items():
            source = source_budgets[budget_id]
            assert target["department"] == source["department"]
            assert target["period"] == source["period"]
            assert target["limit_cents"] == money_to_cents(source["limit_text"])
            assert target["committed_cents"] == committed.get((target["department"], target["period"]), 0)
        assert {key: target_budgets[key]["committed_cents"] for key in target_budgets} == {
            1: 115000, 2: 0, 3: 360000, 4: 0, 5: 0, 6: 197000
        }
        assert count(server.db_path, "migration_runs") == 1
        with sqlite3.connect(str(server.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        run = sqlite_one(server.db_path, "SELECT * FROM migration_runs")
        assert run["imported_claims"] == 12 and run["imported_lines"] == 24
        assert run["imported_events"] == 29 and run["imported_budgets"] == 6
        assert run["source_sha256"] == body["source_sha256"]
        assert run["applied_at"].endswith("Z")


def test_ac2_repeated_same_fingerprint_is_a_pure_replay(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        first = _migrated(server)
        before = {
            table: sqlite_rows(server.db_path, f"SELECT * FROM {table} ORDER BY 1")
            for table in ("claims", "claim_lines", "claim_events", "budgets")
        }
        second = httpx.post(server.base_url + "/api/admin/migrations/legacy", timeout=30)
        assert second.status_code == 200
        payload = second.json()
        assert payload["already_applied"] is True
        assert payload["migration_id"] == first["migration_id"]
        assert payload["imported"] == first["imported"]
        assert payload["total"] == first["total"]
        assert payload["source_sha256"] == first["source_sha256"]
        after = {
            table: sqlite_rows(server.db_path, f"SELECT * FROM {table} ORDER BY 1")
            for table in ("claims", "claim_lines", "claim_events", "budgets")
        }
        assert before == after
        assert count(server.db_path, "migration_runs") == 1


def test_ac2_concurrent_same_snapshot_imports_exactly_once(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    workers = 8
    barrier = Barrier(workers)
    with live_backend(legacy) as server:
        def call() -> tuple[int, dict]:
            barrier.wait(timeout=20)
            response = httpx.post(server.base_url + "/api/admin/migrations/legacy", timeout=60)
            return response.status_code, response.json()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda _: call(), range(workers)))
        assert [status for status, _ in results] == [200] * workers
        bodies = [body for _, body in results]
        assert len({body["migration_id"] for body in bodies}) == 1
        assert sum(1 for body in bodies if body["already_applied"] is False) == 1
        assert all(body["total"] == BASE_IMPORT for body in bodies)
        assert count(server.db_path, "claims") == 12
        assert count(server.db_path, "claim_lines") == 24
        assert count(server.db_path, "claim_events") == 29
        assert count(server.db_path, "budgets") == 6
        assert count(server.db_path, "migration_runs") == 1
        assert count(server.db_path, "idempotency_records") == 0


def test_ac2_incremental_snapshot_adds_only_missing_rows_and_conflict_rolls_back(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server)
        add_claim(
            legacy,
            claim_id=2001,
            claim_no="CB-2026-2001",
            amount_text="123.45",
            status="SUBMITTED",
            department="市场运营",
            period="2026-11",
            employee="测试员工",
            purpose="增量快照测试一",
            line_id=101,
            event_start=101,
        )
        added = migrate(server.base_url)
        assert added.status_code == 200, added.text
        payload = added.json()
        assert payload["already_applied"] is False
        assert payload["imported"] == {"claims": 1, "lines": 1, "events": 2, "budgets": 0}
        assert payload["total"] == {"claims": 13, "lines": 25, "events": 31, "budgets": 6}
        assert sqlite_one(server.db_path, "SELECT total_cents FROM claims WHERE id=2001")["total_cents"] == 12345
        assert count(server.db_path, "migration_runs") == 2
        committed_before = sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=5")["committed_cents"]
        assert committed_before == 0

        add_claim(
            legacy,
            claim_id=2002,
            claim_no="CB-2026-2002",
            amount_text="10.00",
            status="SUBMITTED",
            department="市场运营",
            period="2026-11",
            employee="测试员工",
            purpose="增量快照测试二",
            line_id=102,
            event_start=103,
        )
        conn = sqlite3.connect(str(legacy))
        conn.execute("UPDATE claims SET purpose=? WHERE id=1003", ("旧库中新增的事由改动",))
        conn.commit()
        conn.close()
        conflict = migrate(server.base_url)
        assert conflict.status_code == 409
        error = conflict.json()["error"]
        assert error["code"] == "migration_conflict"
        assert isinstance(error.get("details"), dict)
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claims WHERE id=2002")["n"] == 0
        assert count(server.db_path, "claims") == 13
        assert count(server.db_path, "claim_lines") == 25
        assert count(server.db_path, "claim_events") == 31
        assert count(server.db_path, "migration_runs") == 2
        assert sqlite_one(server.db_path, "SELECT purpose FROM claims WHERE id=1003")["purpose"] == "秋季投放复盘餐费"
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=5")["committed_cents"] == 0


def test_ac2_new_budget_and_approved_claim_initialize_budget_commitment(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server)
        add_budget(legacy, budget_id=7, department="客户成功", period="2026-11", limit_text="1000.00")
        add_claim(
            legacy,
            claim_id=2003,
            claim_no="CB-2026-2003",
            amount_text="500.00",
            status="APPROVED",
            department="客户成功",
            period="2026-11",
            employee="测试员工",
            purpose="新部门已通过申请",
            line_id=101,
            event_start=101,
        )
        response = migrate(server.base_url)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["imported"] == {"claims": 1, "lines": 1, "events": 3, "budgets": 1}
        assert payload["total"] == {"claims": 13, "lines": 25, "events": 32, "budgets": 7}
        budget = sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=7")
        assert budget["limit_cents"] == 100000
        assert budget["committed_cents"] == 50000
        claim = sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=2003")
        assert claim["status"] == "approved" and claim["version"] == 3
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claim_events WHERE claim_id=2003")["n"] == 3
        with sqlite3.connect(str(server.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_ac2_approved_claim_over_budget_rolls_back_the_whole_snapshot(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server)
        add_claim(
            legacy,
            claim_id=2004,
            claim_no="CB-2026-2004",
            amount_text="8000.00",
            status="APPROVED",
            department="研发中心",
            period="2026-11",
            employee="测试员工",
            purpose="超预算已通过申请",
            line_id=101,
            event_start=101,
        )
        response = migrate(server.base_url)
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "migration_invalid"
        _assert_migration_invalid_details(error)
        assert count(server.db_path, "claims") == 12
        assert count(server.db_path, "migration_runs") == 1
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claims WHERE id=2004")["n"] == 0
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=6")["committed_cents"] == 197000


def test_ac2_invalid_money_snapshot_is_rejected_without_any_write(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server)
        add_claim(
            legacy,
            claim_id=2005,
            claim_no="CB-2026-2005",
            amount_text="12.345",
            status="SUBMITTED",
            department="市场运营",
            period="2026-11",
            employee="测试员工",
            purpose="非法金额精度",
            line_id=101,
            event_start=101,
        )
        response = migrate(server.base_url)
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "migration_invalid"
        _assert_migration_invalid_details(error)
        assert count(server.db_path, "claims") == 12
        assert count(server.db_path, "claim_lines") == 24
        assert count(server.db_path, "claim_events") == 29
        assert count(server.db_path, "migration_runs") == 1
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claims WHERE id=2005")["n"] == 0


@pytest.mark.parametrize(
    "case",
    ["zero_total", "negative_total", "line_sum_mismatch", "missing_lines", "no_positive_lines"],
)
def test_ac2_legacy_totals_and_line_invariants_reject_without_writes(tmp_path: Path, case: str) -> None:
    legacy = copy_legacy(tmp_path / f"{case}.db")
    conn = sqlite3.connect(str(legacy))
    try:
        if case == "zero_total":
            conn.execute("UPDATE claims SET amount_text='0.00' WHERE id=1007")
            conn.execute("UPDATE claim_lines SET amount_text='10.00' WHERE id=12")
            conn.execute("UPDATE claim_lines SET amount_text='-10.10' WHERE id=13")
            conn.execute("UPDATE claim_lines SET amount_text='0.10' WHERE id=14")
        elif case == "negative_total":
            conn.execute("UPDATE claims SET amount_text='-10.00' WHERE id=1007")
            conn.execute("UPDATE claim_lines SET amount_text='-3.00' WHERE id=12")
            conn.execute("UPDATE claim_lines SET amount_text='-3.00' WHERE id=13")
            conn.execute("UPDATE claim_lines SET amount_text='-4.00' WHERE id=14")
        elif case == "line_sum_mismatch":
            conn.execute("UPDATE claims SET amount_text='180.01' WHERE id=1007")
        elif case == "missing_lines":
            conn.execute("DELETE FROM claim_lines WHERE claim_id=1007")
        elif case == "no_positive_lines":
            conn.execute("UPDATE claims SET amount_text='10.00' WHERE id=1007")
            conn.execute("UPDATE claim_lines SET amount_text='-5.00' WHERE id=12")
            conn.execute("UPDATE claim_lines SET amount_text='-5.00' WHERE id=13")
            conn.execute("DELETE FROM claim_lines WHERE id=14")
        conn.commit()
    finally:
        conn.close()
    with live_backend(legacy) as server:
        response = migrate(server.base_url)
        assert response.status_code == 422, (case, response.status_code, response.text)
        error = response.json()["error"]
        assert error["code"] == "migration_invalid", (case, error)
        _assert_migration_invalid_details(error)
        assert count(server.db_path, "claims") == 0, case
        assert count(server.db_path, "claim_lines") == 0, case
        assert count(server.db_path, "claim_events") == 0, case
        assert count(server.db_path, "budgets") == 0, case
        assert count(server.db_path, "migration_runs") == 0, case
        status = httpx.get(server.base_url + "/api/admin/migrations/legacy", timeout=20).json()
        assert status["applied"] is False, case
        assert status["total"] == {"claims": 0, "lines": 0, "events": 0, "budgets": 0}, case
