from __future__ import annotations

import sqlite3

import httpx

from verifier.support import FRONTEND_DIST, live_backend, tables


def test_ac1_target_boots_on_empty_database_and_reports_health() -> None:
    with live_backend() as server:
        health = httpx.get(server.base_url + "/api/health", timeout=20)
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "schema_version": 2}
        assert {"claims", "claim_lines", "claim_events", "budgets", "idempotency_records", "migration_runs"} <= tables(server.db_path)
        with sqlite3.connect(str(server.db_path)) as conn:
            for table in ("claims", "claim_lines", "claim_events", "budgets", "idempotency_records", "migration_runs"):
                fks = conn.execute(f"PRAGMA foreign_key_list({table})").fetchall()
                if table == "claim_lines":
                    assert {row[2] for row in fks} == {"claims"}
                elif table == "claim_events":
                    assert {row[2] for row in fks} == {"claims"}
                else:
                    assert fks == []
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        empty = httpx.get(server.base_url + "/api/claims", timeout=20)
        assert empty.status_code == 200
        assert empty.json()["total"] == 0
        assert empty.json()["pages"] == 0
        assert empty.json()["summary"] == {"count": 0, "total_cents": 0}
        status = httpx.get(server.base_url + "/api/admin/migrations/legacy", timeout=20)
        assert status.status_code == 200
        assert status.json()["applied"] is False
        assert status.json()["total"] == {"claims": 0, "lines": 0, "events": 0, "budgets": 0}


def test_ac1_built_frontend_is_served_from_the_same_origin() -> None:
    assert (FRONTEND_DIST / "index.html").is_file(), "frontend must be built before running the UI verifier"
    with live_backend() as server:
        root = httpx.get(server.base_url + "/", timeout=20)
        assert root.status_code == 200
        assert "text/html" in root.headers["content-type"]
        assert "ClaimBridge 报销审批台" in root.text
        asset_paths = [
            part.strip('"')
            for part in root.text.replace("<", " ").replace(">", " ").split()
            if part.startswith("/assets/")
        ]
        # Vite puts script/link paths in attributes; use a simple fallback search.
        import re

        asset_paths = re.findall(r'(?:src|href)="(/assets/[^"]+)"', root.text)
        assert asset_paths, "built index must reference a hashed JS asset"
        for asset in asset_paths:
            asset_response = httpx.get(server.base_url + asset, timeout=20)
            assert asset_response.status_code == 200
            assert len(asset_response.content) > 100


def test_ac1_unknown_api_and_frontend_routes_do_not_leak_to_spa() -> None:
    with live_backend() as server:
        api_404 = httpx.get(server.base_url + "/api/does-not-exist", timeout=20)
        assert api_404.status_code == 404
        legacy_404 = httpx.get(server.base_url + "/legacy/does-not-exist", timeout=20)
        assert legacy_404.status_code == 404
