from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import httpx

from verifier.support import (
    decision,
    live_backend,
    live_legacy,
    migrate,
    money_to_cents,
    sqlite_one,
    sqlite_rows,
)

ALL_IDS_DEFAULT = [1011, 1012, 1009, 1008, 1010, 1006, 1003, 1001, 1004, 1002, 1005, 1007]
TOTAL_ALL = 2330250


def _migrated(base_url: str) -> None:
    response = migrate(base_url)
    assert response.status_code == 200, response.text


def test_ac3_default_list_is_deterministic_with_null_submission_last() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        response = httpx.get(server.base_url + "/api/claims", timeout=20)
        assert response.status_code == 200
        body = response.json()
        assert [item["id"] for item in body["items"]] == ALL_IDS_DEFAULT
        assert body["total"] == 12
        assert body["page"] == 1 and body["page_size"] == 20 and body["pages"] == 1
        assert body["summary"] == {"count": 12, "total_cents": TOTAL_ALL}
        first = body["items"][0]
        assert first["claim_no"] == "CB-2026-0011"
        assert first["total_cents"] == 720000
        assert first["status"] == "submitted"
        assert first["submitted_at"] == "2026-11-10T02:40:00Z"
        assert "lines" not in first and "events" not in first
        last = body["items"][-1]
        assert last["id"] == 1007
        assert last["status"] == "draft"
        assert last["submitted_at"] is None
        assert last["total_cents"] == 18000


def test_ac3_filters_search_summary_and_combined_predicates_are_literal() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url

        def fetch(**params):
            response = httpx.get(base + "/api/claims", params=params, timeout=20)
            assert response.status_code == 200, response.text
            return response.json()

        submitted = fetch(status="submitted")
        assert [item["id"] for item in submitted["items"]] == [1011, 1009, 1008, 1006, 1003, 1001]
        assert submitted["total"] == 6
        assert submitted["summary"] == {"count": 6, "total_cents": 1250250}

        research = fetch(department="研发中心", period="2026-11")
        assert [item["id"] for item in research["items"]] == [1011, 1010]
        assert research["summary"] == {"count": 2, "total_cents": 917000}

        claim_no = fetch(q="  cb-2026-0001  ")
        assert [item["id"] for item in claim_no["items"]] == [1001]
        assert claim_no["summary"] == {"count": 1, "total_cents": 128050}

        purpose = fetch(q="客户答谢会")
        assert [item["id"] for item in purpose["items"]] == [1012]
        assert purpose["summary"] == {"count": 1, "total_cents": 180000}

        employee = fetch(q="孙予")
        assert [item["id"] for item in employee["items"]] == [1011, 1006]
        assert employee["summary"] == {"count": 2, "total_cents": 767640}

        escaped_percent = fetch(q="%")
        assert escaped_percent["total"] == 0
        assert escaped_percent["summary"] == {"count": 0, "total_cents": 0}
        assert escaped_percent["pages"] == 0
        escaped_underscore = fetch(q="_")
        assert escaped_underscore["total"] == 0
        blank = fetch(q="   ")
        assert blank["total"] == 12

        combined = fetch(status="submitted", department="研发中心", period="2026-11")
        assert [item["id"] for item in combined["items"]] == [1011]
        assert combined["summary"] == {"count": 1, "total_cents": 720000}
        impossible = fetch(status="paid", department="市场运营")
        assert impossible["items"] == []
        assert impossible["total"] == 0 and impossible["pages"] == 0
        assert impossible["summary"] == {"count": 0, "total_cents": 0}


def test_ac3_sorting_pagination_and_summary_are_independent_of_page() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url

        def fetch(sort: str, page: int = 1, page_size: int = 5):
            response = httpx.get(
                base + "/api/claims",
                params={"sort": sort, "page": page, "page_size": page_size},
                timeout=20,
            )
            assert response.status_code == 200, response.text
            return response.json()

        descending = [1011, 1005, 1004, 1010, 1012, 1008, 1009, 1001, 1002, 1006, 1003, 1007]
        ascending = [1007, 1003, 1006, 1002, 1001, 1009, 1008, 1012, 1010, 1004, 1005, 1011]
        time_ascending = [1005, 1002, 1004, 1001, 1003, 1006, 1010, 1008, 1009, 1012, 1011, 1007]

        first = fetch("total_cents_desc")
        assert [item["id"] for item in first["items"]] == descending[:5]
        assert first["total"] == 12 and first["pages"] == 3
        assert first["summary"] == {"count": 12, "total_cents": TOTAL_ALL}
        second = fetch("total_cents_desc", 2)
        third = fetch("total_cents_desc", 3)
        assert [item["id"] for item in second["items"]] == descending[5:10]
        assert [item["id"] for item in third["items"]] == descending[10:]
        assert second["summary"] == first["summary"] == third["summary"]
        beyond = fetch("total_cents_desc", 99)
        assert beyond["items"] == []
        assert beyond["total"] == 12 and beyond["summary"] == first["summary"]

        assert [item["id"] for item in fetch("total_cents_asc", 1, 100)["items"]] == ascending
        assert [item["id"] for item in fetch("submitted_at_asc", 1, 100)["items"]] == time_ascending
        assert [item["id"] for item in fetch("submitted_at_desc", 1, 100)["items"]] == ALL_IDS_DEFAULT
        # The UI uses page_size=10: 12 rows produce two pages.
        ui_first = fetch("submitted_at_desc", 1, 10)
        ui_second = fetch("submitted_at_desc", 2, 10)
        assert ui_first["pages"] == 2
        assert len(ui_first["items"]) == 10 and len(ui_second["items"]) == 2
        assert [item["id"] for item in ui_second["items"]] == [1005, 1007]

        for params in (
            {"status": "unknown"},
            {"period": "2026-13"},
            {"sort": "id_asc"},
            {"page": "0"},
            {"page": "abc"},
            {"page_size": "0"},
            {"page_size": "101"},
        ):
            bad = httpx.get(base + "/api/claims", params=params, timeout=20)
            assert bad.status_code == 422, (params, bad.text)


def test_ac3_detail_lines_events_and_missing_claim_are_exact() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url
        claim = httpx.get(base + "/api/claims/1001", timeout=20).json()
        assert claim["total_cents"] == 128050
        assert claim["lines"] == [
            {"id": 1, "claim_id": 1001, "category": "transport", "description": "高铁往返", "amount_cents": 88000},
            {"id": 2, "claim_id": 1001, "category": "lodging", "description": "两晚住宿", "amount_cents": 36050},
            {"id": 3, "claim_id": 1001, "category": "meal", "description": "访谈日餐费", "amount_cents": 4000},
        ]
        assert claim["events"] == [
            {"id": 1, "claim_id": 1001, "action": "created", "actor": "林晓", "note": "创建报销申请", "created_at": "2026-10-08T08:40:00Z"},
            {"id": 2, "claim_id": 1001, "action": "submitted", "actor": "林晓", "note": "提交审批", "created_at": "2026-10-08T09:15:00Z"},
        ]
        draft = httpx.get(base + "/api/claims/1007", timeout=20).json()
        assert draft["submitted_at"] is None
        assert [line["amount_cents"] for line in draft["lines"]] == [18000, -10, 10]
        assert [event["action"] for event in draft["events"]] == ["created"]
        explained = httpx.get(base + "/api/claims/1002", timeout=20).json()
        assert explained["total_cents"] == 115000
        assert [line["amount_cents"] for line in explained["lines"]] == [120000, -5000]
        assert [event["action"] for event in explained["events"]] == ["created", "submitted", "approved"]
        missing = httpx.get(base + "/api/claims/999999", timeout=20)
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"


def test_ac3_budgets_are_sorted_and_available_is_limit_minus_committed() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url
        response = httpx.get(base + "/api/budgets", timeout=20)
        assert response.status_code == 200
        body = response.json()
        assert body["periods"] == ["2026-10", "2026-11"]
        expected_pairs = sorted(
            [
                ("2026-10", "产品设计", 500000, 115000),
                ("2026-10", "市场运营", 300000, 0),
                ("2026-10", "研发中心", 900000, 360000),
                ("2026-11", "产品设计", 400000, 0),
                ("2026-11", "市场运营", 250000, 0),
                ("2026-11", "研发中心", 900000, 197000),
            ],
            key=lambda row: (row[0], row[1]),
        )
        assert [(row["period"], row["department"], row["limit_cents"], row["committed_cents"]) for row in body["items"]] == expected_pairs
        for row in body["items"]:
            assert row["available_cents"] == row["limit_cents"] - row["committed_cents"]
        assert [(row["id"], row["available_cents"]) for row in body["items"] if row["period"] == "2026-10"] == [
            (row["id"], row["limit_cents"] - row["committed_cents"])
            for row in body["items"]
            if row["period"] == "2026-10"
        ]
        october = httpx.get(base + "/api/budgets", params={"period": "2026-10"}, timeout=20).json()
        assert len(october["items"]) == 3
        assert october["periods"] == ["2026-10", "2026-11"]
        empty = httpx.get(base + "/api/budgets", params={"period": "2026-12"}, timeout=20).json()
        assert empty["items"] == [] and empty["periods"] == ["2026-10", "2026-11"]
        invalid = httpx.get(base + "/api/budgets", params={"period": "2026-13"}, timeout=20)
        assert invalid.status_code == 422


def test_ac3_legacy_compat_matches_the_oracle_for_all_rows_and_pages() -> None:
    with live_backend() as server, live_legacy() as legacy_url:
        _migrated(server.base_url)
        target = httpx.Client(base_url=server.base_url, timeout=20)
        oracle = httpx.Client(base_url=legacy_url, timeout=20)
        try:
            for claim_id in range(1001, 1013):
                assert target.get(f"/legacy/claims/{claim_id}").json() == oracle.get(f"/legacy/claims/{claim_id}").json()
            for status in ["", "DRAFT", "SUBMITTED", "APPROVED", "REJECTED", "PAID"]:
                params = {"limit": 100, "offset": 0}
                if status:
                    params["status"] = status
                assert target.get("/legacy/claims", params=params).json() == oracle.get("/legacy/claims", params=params).json()
            page = target.get("/legacy/claims", params={"limit": 5, "offset": 5}).json()
            assert page == oracle.get("/legacy/claims", params={"limit": 5, "offset": 5}).json()
            assert target.get("/legacy/claims/999999").status_code == 404
            assert target.get("/legacy/claims/999999").json() == {"detail": "Claim not found"}
        finally:
            target.close()
            oracle.close()


def test_ac3_compat_view_reflects_a_new_decision() -> None:
    with live_backend() as server:
        _migrated(server.base_url)
        base = server.base_url
        approved = decision(base, 1001, 2, note="  票据齐全，同意报销  ", key="compat-approve-1001")
        assert approved.status_code == 200, approved.text
        compat = httpx.get(base + "/legacy/claims/1001", timeout=20)
        assert compat.status_code == 200
        view = compat.json()
        assert view["status"] == "APPROVED"
        assert view["version"] == 3
        assert view["amount"] == "1280.50"
        assert view["events"][-1]["action"] == "approved"
        assert view["events"][-1]["actor"] == "workbench.approver"
        assert view["events"][-1]["note"] == "票据齐全，同意报销"
        assert view["events"][-1]["at"].endswith("Z") is False
        assert len(view["events"]) == 3
        new_list = httpx.get(base + "/legacy/claims", params={"status": "APPROVED"}, timeout=20).json()
        assert [item["id"] for item in new_list["items"]] == [1001, 1002, 1010]
