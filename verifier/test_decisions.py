from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import httpx

from verifier.support import (
    add_claim,
    copy_legacy,
    count,
    decision,
    live_backend,
    migrate,
    sqlite_one,
    sqlite_rows,
)


def _migrated(base_url: str) -> None:
    response = migrate(base_url)
    assert response.status_code == 200, response.text


def _assert_note_length_422(response: httpx.Response) -> None:
    assert response.status_code == 422, response.text
    body = response.json()
    if "detail" in body:
        return
    error = body.get("error")
    assert isinstance(error, dict), body
    assert isinstance(error.get("code"), str) and error["code"].strip(), body


def test_ac4_approval_is_atomic_and_updates_claim_budget_event_and_idempotency() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        before_events = count(server.db_path, "claim_events")
        response = decision(
            server.base_url,
            1001,
            2,
            note="  票据齐全，同意报销  ",
            key="approve-1001-0001",
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        claim = payload["claim"]
        assert claim["id"] == 1001
        assert claim["status"] == "approved"
        assert claim["version"] == 3
        assert claim["decided_at"] == claim["updated_at"]
        assert claim["decided_at"].endswith("Z")
        assert claim["paid_at"] is None
        assert [event["action"] for event in claim["events"]] == ["created", "submitted", "approved"]
        assert claim["events"][-1]["actor"] == "workbench.approver"
        assert claim["events"][-1]["note"] == "票据齐全，同意报销"
        assert claim["events"][-1]["created_at"] == claim["decided_at"]
        assert claim["events"][-1]["id"] == 30

        stored_claim = sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1001")
        assert stored_claim["status"] == "approved" and stored_claim["version"] == 3
        budget = sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=1")
        assert budget["committed_cents"] == 115000 + 128050 == 243050
        assert budget["limit_cents"] - budget["committed_cents"] == 256950
        assert count(server.db_path, "claim_events") == before_events + 1
        event = sqlite_one(server.db_path, "SELECT * FROM claim_events WHERE id=30")
        assert event["claim_id"] == 1001
        assert event["action"] == "approved"
        assert event["actor"] == "workbench.approver"
        assert event["note"] == "票据齐全，同意报销"
        assert event["created_at"] == stored_claim["decided_at"]
        idem = sqlite_one(server.db_path, "SELECT * FROM idempotency_records WHERE key='approve-1001-0001'")
        assert idem["claim_id"] == 1001
        assert idem["status_code"] == 200
        assert isinstance(idem["request_fingerprint"], str) and idem["request_fingerprint"].strip()
        assert count(server.db_path, "idempotency_records") == 1
        with sqlite3.connect(str(server.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

        api_budgets = httpx.get(server.base_url + "/api/budgets", params={"period": "2026-10"}, timeout=20).json()
        product = next(item for item in api_budgets["items"] if item["department"] == "产品设计")
        assert product["committed_cents"] == 243050
        assert product["available_cents"] == 256950
        assert httpx.get(server.base_url + "/api/claims/1001", timeout=20).json() == claim


def test_ac4_rejection_requires_note_and_never_reserves_budget() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url
        before = sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1003")
        budget_before = sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=2")
        empty = decision(base, 1003, 2, action="reject", note="   ", key="reject-empty-1003")
        assert empty.status_code == 422
        assert empty.json()["error"]["code"] == "note_required"
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1003") == before
        assert sqlite_unit_count(server.db_path) == 0

        rejected = decision(
            base,
            1003,
            2,
            action="reject",
            note="  发票抬头有误，请补正后重新提交  ",
            key="reject-1003-0001",
        )
        assert rejected.status_code == 200, rejected.text
        claim = rejected.json()["claim"]
        assert claim["status"] == "rejected"
        assert claim["version"] == 3
        assert claim["events"][-1]["action"] == "rejected"
        assert claim["events"][-1]["note"] == "发票抬头有误，请补正后重新提交"
        assert sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=2") == budget_before
        assert count(server.db_path, "claim_events") == 30
        assert count(server.db_path, "idempotency_records") == 1

        current_version_retry = decision(base, 1003, 3, action="reject", note="再次驳回", key="reject-1003-0002")
        assert current_version_retry.status_code == 409
        assert current_version_retry.json()["error"]["code"] == "invalid_transition"
        assert current_version_retry.json()["error"]["details"].get("current_status") == "rejected"
        stale = decision(base, 1003, 2, action="reject", note="旧版本再次驳回", key="reject-1003-0003")
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "version_conflict"
        assert stale.json()["error"]["details"].get("current_version") == 3
        assert count(server.db_path, "claim_events") == 30
        assert count(server.db_path, "idempotency_records") == 1


def sqlite_unit_count(db_path: Path) -> int:
    return int(sqlite_one(db_path, "SELECT COUNT(*) AS n FROM idempotency_records")["n"])


def test_ac4_idempotent_replay_conflicts_and_side_effect_free_failures() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url
        first = decision(base, 1008, 2, note="票据齐全，同意报销", key="replay-1008-0001")
        assert first.status_code == 200, first.text
        after_first = {
            "claim": sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1008"),
            "budget": sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=4"),
            "events": count(server.db_path, "claim_events"),
            "idem": count(server.db_path, "idempotency_records"),
        }
        replay = decision(base, 1008, 2, note="票据齐全，同意报销", key="replay-1008-0001")
        assert replay.status_code == 200
        assert replay.json() == first.json()
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1008") == after_first["claim"]
        assert sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=4") == after_first["budget"]
        assert count(server.db_path, "claim_events") == after_first["events"]
        assert count(server.db_path, "idempotency_records") == after_first["idem"]

        conflict = decision(base, 1008, 2, note="不同备注", key="replay-1008-0001")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "idempotency_conflict"
        conflict_other_claim = decision(base, 1009, 2, note="票据齐全，同意报销", key="replay-1008-0001")
        assert conflict_other_claim.status_code == 409
        assert conflict_other_claim.json()["error"]["code"] == "idempotency_conflict"
        stale = decision(base, 1008, 2, note="票据齐全，同意报销", key="replay-1008-0002")
        assert stale.status_code == 409
        stale_error = stale.json()["error"]
        assert stale_error["code"] == "version_conflict"
        assert stale_error["details"].get("current_version") == 3
        assert isinstance(stale_error["message"], str) and stale_error["message"].strip()
        assert any("\u4e00" <= char <= "\u9fff" for char in stale_error["message"])
        already = decision(base, 1008, 3, note="票据齐全，同意报销", key="replay-1008-0003")
        assert already.status_code == 409
        assert already.json()["error"]["code"] == "invalid_transition"
        assert already.json()["error"]["details"].get("current_status") == "approved"
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1008") == after_first["claim"]
        assert sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=4") == after_first["budget"]
        assert count(server.db_path, "claim_events") == after_first["events"]
        assert count(server.db_path, "idempotency_records") == after_first["idem"]

        budget_exceeded = decision(base, 1011, 2, action="approve", key="budget-exceeded-1011")
        assert budget_exceeded.status_code == 409
        assert budget_exceeded.json()["error"]["code"] == "budget_exceeded"
        budget_details = budget_exceeded.json()["error"]["details"]
        assert budget_details.get("available_cents") == 703000
        assert budget_details.get("required_cents") == 720000
        missing_note = decision(base, 1009, 2, action="reject", note="", key="no-note-1009")
        assert missing_note.status_code == 422
        assert missing_note.json()["error"]["code"] == "note_required"
        assert count(server.db_path, "idempotency_records") == after_first["idem"]
        assert count(server.db_path, "claim_events") == after_first["events"]
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1011")["version"] == 2
        assert sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=6")["committed_cents"] == 197000
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1009")["status"] == "submitted"


def test_ac4_identity_header_validation_and_input_validation() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url

        no_actor = decision(base, 1009, 2, include_actor=False, key="headers-test-0001")
        assert no_actor.status_code == 401
        assert no_actor.json()["error"]["code"] == "actor_required"
        no_role = decision(base, 1009, 2, include_role=False, key="headers-test-0002")
        assert no_role.status_code == 401
        assert no_role.json()["error"]["code"] == "actor_required"
        bad_actor = decision(base, 1009, 2, actor="bad actor", key="headers-test-0003")
        assert bad_actor.status_code == 401
        assert bad_actor.json()["error"]["code"] == "actor_required"
        viewer = decision(base, 1009, 2, role="viewer", key="headers-test-0004")
        assert viewer.status_code == 403
        assert viewer.json()["error"]["code"] == "forbidden"
        short_key = decision(base, 1009, 2, key="short")
        assert short_key.status_code == 422
        assert short_key.json()["error"]["code"] == "validation_error"
        no_key = decision(base, 1009, 2, include_key=False)
        assert no_key.status_code == 422
        bad_action = decision(base, 1009, 2, action="pay", key="headers-test-0005")
        assert bad_action.status_code == 422
        bad_version = decision(base, 1009, 0, key="headers-test-0006")
        assert bad_version.status_code == 422
        missing = decision(base, 999999, 2, key="headers-test-0007")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"
        long_note = decision(base, 1009, 2, action="reject", note="测" * 501, key="headers-test-0008")
        _assert_note_length_422(long_note)
        assert sqlite_one(server.db_path, "SELECT * FROM claims WHERE id=1009")["version"] == 2
        assert count(server.db_path, "idempotency_records") == 0
        assert count(server.db_path, "claim_events") == 29


def test_ac4_concurrent_same_key_retries_once_and_replays_identical_response() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        workers = 6
        barrier = Barrier(workers)

        def call(_: int) -> tuple[int, dict]:
            barrier.wait(timeout=20)
            response = decision(
                server.base_url,
                1008,
                2,
                note="并发重试，只应通过一次",
                key="race-same-key-0001",
            )
            assert response.status_code == 200, response.text
            return response.status_code, response.json()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(call, range(workers)))
        assert {status for status, _ in results} == {200}
        assert all(body == results[0][1] for _, body in results)
        assert sqlite_one(server.db_path, "SELECT status, version FROM claims WHERE id=1008") == {
            "status": "approved",
            "version": 3,
        }
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=4")["committed_cents"] == 172000
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claim_events WHERE claim_id=1008")["n"] == 3
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM idempotency_records WHERE key='race-same-key-0001'")["n"] == 1
        assert count(server.db_path, "claim_events") == 30


def test_ac4_concurrent_different_keys_only_one_approval_wins() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        workers = 4
        barrier = Barrier(workers)

        def call(index: int) -> httpx.Response:
            barrier.wait(timeout=20)
            return decision(
                server.base_url,
                1009,
                2,
                note=f"并发审批第 {index} 个请求",
                key=f"race-different-{index:04d}",
            )

        with ThreadPoolExecutor(max_workers=workers) as pool:
            responses = list(pool.map(call, range(workers)))
        success = [response for response in responses if response.status_code == 200]
        conflicts = [response for response in responses if response.status_code == 409]
        assert len(success) == 1
        assert len(conflicts) == workers - 1
        assert {response.json()["error"]["code"] for response in conflicts} == {"version_conflict"}
        assert sqlite_one(server.db_path, "SELECT status, version FROM claims WHERE id=1009") == {
            "status": "approved",
            "version": 3,
        }
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=5")["committed_cents"] == 153000
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claim_events WHERE claim_id=1009")["n"] == 3
        assert count(server.db_path, "idempotency_records") == 1
        assert count(server.db_path, "claim_events") == 30


def test_ac4_two_claims_competing_for_one_budget_never_overspend(tmp_path: Path) -> None:
    legacy = copy_legacy(tmp_path / "legacy.db")
    with live_backend(legacy) as server:
        _migrated(server.base_url)
        add_claim(
            legacy,
            claim_id=2001,
            claim_no="CB-2026-2001",
            amount_text="4000.00",
            status="SUBMITTED",
            department="研发中心",
            period="2026-11",
            purpose="预算竞争测试一",
            line_id=101,
            event_start=101,
        )
        add_claim(
            legacy,
            claim_id=2002,
            claim_no="CB-2026-2002",
            amount_text="5000.00",
            status="SUBMITTED",
            department="研发中心",
            period="2026-11",
            purpose="预算竞争测试二",
            line_id=102,
            event_start=103,
        )
        migrated = migrate(server.base_url)
        assert migrated.status_code == 200, migrated.text
        assert sqlite_one(server.db_path, "SELECT committed_cents FROM budgets WHERE id=6")["committed_cents"] == 197000
        barrier = Barrier(2)

        def call(claim_id: int) -> httpx.Response:
            barrier.wait(timeout=20)
            return decision(
                server.base_url,
                claim_id,
                2,
                note="竞争预算",
                key=f"race-budget-{claim_id}",
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = dict(zip([2001, 2002], pool.map(call, [2001, 2002])))
        statuses = {claim_id: response.status_code for claim_id, response in responses.items()}
        assert sorted(statuses.values()) == [200, 409], {claim_id: response.text for claim_id, response in responses.items()}
        loser_id = next(claim_id for claim_id, status in statuses.items() if status == 409)
        winner_id = next(claim_id for claim_id, status in statuses.items() if status == 200)
        assert responses[loser_id].json()["error"]["code"] == "budget_exceeded"
        winner_amount = 400000 if winner_id == 2001 else 500000
        budget = sqlite_one(server.db_path, "SELECT * FROM budgets WHERE id=6")
        assert budget["committed_cents"] == 197000 + winner_amount
        assert budget["committed_cents"] <= budget["limit_cents"]
        assert sqlite_one(server.db_path, "SELECT status, version FROM claims WHERE id=?", (winner_id,)) == {
            "status": "approved",
            "version": 3,
        }
        assert sqlite_one(server.db_path, "SELECT status, version FROM claims WHERE id=?", (loser_id,)) == {
            "status": "submitted",
            "version": 2,
        }
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claim_events WHERE claim_id=?", (loser_id,))["n"] == 2
        assert sqlite_one(server.db_path, "SELECT COUNT(*) AS n FROM claim_events WHERE claim_id=?", (winner_id,))["n"] == 3
        assert count(server.db_path, "idempotency_records") == 1
        with sqlite3.connect(str(server.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_ac4_body_validation_precedes_claim_lookup_and_version_state_checks() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url
        long_note = "测" * 501

        stale_long = decision(base, 1009, 99, note=long_note, key="order-stale-0001")
        _assert_note_length_422(stale_long)

        missing_long = decision(base, 999999, 2, note=long_note, key="order-missing-0001")
        _assert_note_length_422(missing_long)

        missing_empty_reject = decision(
            base,
            999999,
            2,
            action="reject",
            note="   ",
            key="order-missing-0002",
        )
        assert missing_empty_reject.status_code == 422, missing_empty_reject.text
        assert missing_empty_reject.json()["error"]["code"] == "note_required"

        valid_body_stale = decision(base, 1009, 99, note="测" * 500, key="order-valid-0001")
        assert valid_body_stale.status_code == 409, valid_body_stale.text
        assert valid_body_stale.json()["error"]["code"] == "version_conflict"
        assert valid_body_stale.json()["error"]["details"].get("current_version") == 2

        assert count(server.db_path, "claim_events") == 29
        assert count(server.db_path, "idempotency_records") == 0
        claim = sqlite_one(server.db_path, "SELECT status, version FROM claims WHERE id=1009")
        assert claim == {"status": "submitted", "version": 2}
