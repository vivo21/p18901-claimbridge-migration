from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright

from verifier.support import decision, live_backend, migrate, require_built_frontend


def _browser_executable() -> str | None:
    configured = os.environ.get("VERIFIER_BROWSER_EXE") or os.environ.get("CLAIMBRIDGE_BROWSER_EXE")
    if configured and Path(configured).is_file():
        return configured
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


@pytest.fixture(scope="session")
def browser() -> Browser:
    require_built_frontend()
    playwright = sync_playwright().start()
    executable = _browser_executable()
    try:
        if executable:
            launched = playwright.chromium.launch(executable_path=executable, headless=True, args=["--no-sandbox"])
        else:
            launched = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        yield launched
    finally:
        try:
            launched.close()  # type: ignore[possibly-undefined]
        except Exception:
            pass
        playwright.stop()


def _new_page(browser: Browser, viewport: dict[str, int] | None = None):
    context = browser.new_context(
        viewport=viewport or {"width": 1440, "height": 900},
        locale="zh-CN",
        device_scale_factor=1,
    )
    return context, context.new_page()


def _open_claim(page: Page, claim_no: str) -> None:
    page.get_by_label(f"查看 {claim_no}").click()
    expect(page.get_by_test_id("claim-drawer")).to_be_visible()
    expect(page.get_by_test_id("drawer-status")).to_be_visible()


def test_ac5_migration_search_filters_empty_state_and_pagination(browser: Browser) -> None:
    with live_backend() as server:
        context, page = _new_page(browser)
        try:
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_role("heading", level=1)).to_have_text("ClaimBridge 报销审批台")
            expect(page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            expect(page.get_by_test_id("migrate-button")).to_have_text("导入旧库数据")
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            assert page.get_by_test_id("claim-row").count() == 0
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 0 / 0 页")

            page.get_by_test_id("migrate-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已导入旧库数据")
            expect(page.get_by_test_id("migration-status")).to_have_text("旧库数据已导入")
            expect(page.get_by_test_id("migrate-button")).to_have_count(0)
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            expect(page.get_by_test_id("summary-count")).to_have_text("共 12 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥23,302.50")
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 1 / 2 页")
            expect(page.get_by_test_id("page-prev")).to_be_disabled()

            page.get_by_test_id("page-next").click()
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 2 / 2 页")
            expect(page.get_by_test_id("claim-row")).to_have_count(2)
            expect(page.get_by_test_id("summary-count")).to_have_text("共 12 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥23,302.50")
            expect(page.get_by_test_id("page-next")).to_be_disabled()
            page.get_by_test_id("page-prev").click()
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 1 / 2 页")

            page.get_by_label("搜索申请").fill("CB-2026-0001")
            expect(page.get_by_test_id("summary-count")).to_have_text("共 1 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥1,280.50")
            expect(page.get_by_test_id("claim-row")).to_have_count(1)
            expect(page.locator('[data-testid="claim-row"][data-claim-id="1001"]')).to_contain_text("CB-2026-0001")
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 1 / 1 页")

            page.get_by_label("状态").select_option(label="已通过")
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            expect(page.get_by_test_id("summary-count")).to_have_text("共 0 笔")
            page.get_by_role("button", name="重置筛选").first.click()
            expect(page.get_by_test_id("summary-count")).to_have_text("共 12 笔")
            expect(page.get_by_test_id("claim-row")).to_have_count(10)

            page.get_by_label("搜索申请").fill("不存在的关键字")
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            expect(page.get_by_test_id("summary-count")).to_have_text("共 0 笔")
            page.get_by_role("button", name="重置筛选").first.click()
            expect(page.get_by_test_id("claim-row")).to_have_count(10)

            page.get_by_label("部门").select_option(label="研发中心")
            page.get_by_label("费用期间").select_option(label="2026-11")
            expect(page.get_by_test_id("claim-row")).to_have_count(2)
            expect(page.get_by_test_id("summary-count")).to_have_text("共 2 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥9,170.00")
            page.get_by_label("状态").select_option(label="待审批")
            expect(page.get_by_test_id("claim-row")).to_have_count(1)
            expect(page.locator('[data-testid="claim-row"][data-claim-id="1011"]')).to_contain_text("压测环境临时扩容")
            expect(page.get_by_test_id("summary-count")).to_have_text("共 1 笔")
        finally:
            context.close()


def test_ac5_detail_reject_validation_and_approve_success(browser: Browser) -> None:
    with live_backend() as server:
        context, page = _new_page(browser)
        try:
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            page.get_by_test_id("migrate-button").click()
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            expect(page.get_by_test_id("toast")).to_have_text("已导入旧库数据")

            _open_claim(page, "CB-2026-0008")
            drawer = page.get_by_test_id("claim-drawer")
            expect(drawer).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            expect(page.get_by_test_id("line-row")).to_have_count(2)
            expect(page.get_by_test_id("line-row").first).to_contain_text("办公")
            expect(page.get_by_test_id("line-row").last).to_contain_text("交通")
            expect(page.get_by_test_id("event-row")).to_have_count(2)
            expect(page.get_by_test_id("event-row").first).to_contain_text("创建")
            expect(page.get_by_test_id("event-row").last).to_contain_text("提交")

            page.get_by_test_id("reject-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("驳回时必须填写审批意见")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            expect(drawer).to_have_attribute("data-version", "2")
            assert httpx.get(server.base_url + "/api/claims/1008", timeout=20).json()["version"] == 2

            page.get_by_label("审批意见").fill("发票信息与行程不一致")
            page.get_by_test_id("reject-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已驳回")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已驳回")
            expect(drawer).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("approve-button")).to_have_count(0)
            expect(page.get_by_test_id("reject-button")).to_have_count(0)
            expect(page.get_by_test_id("event-row")).to_have_count(3)
            expect(page.get_by_test_id("event-row").last).to_contain_text("驳回")
            expect(page.get_by_test_id("event-row").last).to_contain_text("顾岚")
            expect(page.get_by_test_id("event-row").last).to_contain_text("发票信息与行程不一致")
            page.get_by_role("button", name="关闭详情").click()
            expect(drawer).to_have_count(0)

            _open_claim(page, "CB-2026-0001")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            page.get_by_label("审批意见").fill("票据齐全，同意报销")
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已通过")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已通过")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("approve-button")).to_have_count(0)
            expect(page.get_by_test_id("reject-button")).to_have_count(0)
            expect(page.get_by_test_id("event-row")).to_have_count(3)
            expect(page.get_by_test_id("event-row").last).to_contain_text("通过")
            expect(page.get_by_test_id("event-row").last).to_contain_text("顾岚")
            expect(page.get_by_test_id("event-row").last).to_contain_text("票据齐全，同意报销")
            page.get_by_role("button", name="关闭详情").click()
            expect(page.get_by_test_id("claim-drawer")).to_have_count(0)
            expect(page.locator('[data-testid="claim-row"][data-claim-id="1001"]')).to_contain_text("已通过")
            expect(page.locator('[data-testid="claim-row"][data-claim-id="1008"]')).to_contain_text("已驳回")
            assert httpx.get(server.base_url + "/api/claims/1001", timeout=20).json()["status"] == "approved"
            assert httpx.get(server.base_url + "/api/claims/1008", timeout=20).json()["status"] == "rejected"
        finally:
            context.close()


def test_ac5_version_conflict_shows_error_reloads_and_hides_actions(browser: Browser) -> None:
    with live_backend() as server:
        assert migrate(server.base_url).status_code == 200
        context, page = _new_page(browser)
        try:
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            _open_claim(page, "CB-2026-0009")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")

            external = decision(
                server.base_url,
                1009,
                2,
                action="reject",
                note="外部审批已先处理",
                key="ui-conflict-1009",
            )
            assert external.status_code == 200, external.text
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("数据已更新，请复核后重试")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已驳回")
            expect(page.get_by_test_id("approve-button")).to_have_count(0)
            expect(page.get_by_test_id("reject-button")).to_have_count(0)
            expect(page.get_by_test_id("toast")).to_have_count(0)
            expect(page.get_by_test_id("event-row")).to_have_count(3)
            expect(page.get_by_test_id("event-row").last).to_contain_text("外部审批已先处理")
            page.get_by_role("button", name="关闭详情").click()
            expect(page.locator('[data-testid="claim-row"][data-claim-id="1009"]')).to_contain_text("已驳回")
            detail = httpx.get(server.base_url + "/api/claims/1009", timeout=20).json()
            assert detail["status"] == "rejected" and detail["version"] == 3
            assert detail["events"][-1]["note"] == "外部审批已先处理"
        finally:
            context.close()


def test_ac5_budget_exceeded_keeps_claim_actionable(browser: Browser) -> None:
    with live_backend() as server:
        assert migrate(server.base_url).status_code == 200
        context, page = _new_page(browser)
        try:
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            _open_claim(page, "CB-2026-0011")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("部门预算不足，无法通过")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            expect(page.get_by_test_id("approve-button")).to_be_visible()
            expect(page.get_by_test_id("reject-button")).to_be_visible()
            expect(page.get_by_test_id("toast")).to_have_count(0)
            expect(page.get_by_test_id("event-row")).to_have_count(2)
            assert httpx.get(server.base_url + "/api/claims/1011", timeout=20).json()["version"] == 2
            page.get_by_role("button", name="关闭详情").click()
            expect(page.locator('[data-testid="claim-row"][data-claim-id="1011"]')).to_contain_text("待审批")
        finally:
            context.close()


def test_ac5_mobile_viewport_is_operable_without_page_horizontal_overflow(browser: Browser) -> None:
    with live_backend() as server:
        assert migrate(server.base_url).status_code == 200
        context, page = _new_page(browser, {"width": 390, "height": 844})
        try:
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_role("heading", level=1)).to_be_visible()
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            metrics = page.evaluate(
                "() => ({inner: window.innerWidth, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth})"
            )
            assert metrics["doc"] <= metrics["inner"] + 1, metrics
            assert metrics["body"] <= metrics["inner"] + 1, metrics
            has_scrollable_table = page.evaluate(
                """() => Array.from(document.querySelectorAll('div, section, table')).some((el) => {
                    const style = window.getComputedStyle(el);
                    return el.scrollWidth > el.clientWidth + 1 && (style.overflowX === 'auto' || style.overflowX === 'scroll');
                })"""
            )
            assert has_scrollable_table is True
            first_view = page.get_by_test_id("view-claim").first
            first_view.scroll_into_view_if_needed()
            first_view.click()
            expect(page.get_by_test_id("claim-drawer")).to_be_visible()
            page.wait_for_timeout(350)
            drawer_box = page.get_by_test_id("claim-drawer").bounding_box()
            assert drawer_box is not None
            assert drawer_box["x"] >= -1 and drawer_box["x"] + drawer_box["width"] <= 391
            page.get_by_test_id("approve-button").scroll_into_view_if_needed()
            expect(page.get_by_test_id("approve-button")).to_be_visible()
            expect(page.get_by_test_id("reject-button")).to_be_visible()
            expect(page.get_by_label("审批意见")).to_be_visible()
        finally:
            context.close()


def test_ac5_loading_copy_is_visible_before_list_resolves(browser: Browser) -> None:
    with live_backend() as server:
        assert migrate(server.base_url).status_code == 200
        context, page = _new_page(browser)
        try:
            page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    if (url.includes('/api/claims?')) {
                      return new Promise((resolve) => window.setTimeout(() => resolve(originalFetch(...args)), 3000));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            page.goto(server.base_url + "/", wait_until="domcontentloaded")
            expect(page.get_by_text("正在加载申请…")).to_be_visible()
            assert page.get_by_test_id("claim-row").count() == 0
            expect(page.get_by_test_id("claim-row")).to_have_count(10, timeout=12000)
        finally:
            context.close()


def test_ac5_load_failure_retry_recovers(browser: Browser) -> None:
    with live_backend() as server:
        assert migrate(server.base_url).status_code == 200
        context, page = _new_page(browser)
        try:
            page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  let failed = false;
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    if (!failed && url.includes('/api/claims?')) {
                      failed = true;
                      return Promise.reject(new TypeError('verifier simulated list failure'));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            page.goto(server.base_url + "/", wait_until="domcontentloaded")
            expect(page.get_by_text("加载失败，请重试")).to_be_visible()
            expect(page.get_by_role("button", name="重试")).to_be_visible()
            page.get_by_role("button", name="重试").click()
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥23,302.50")
        finally:
            context.close()


def test_ac5_migration_failure_shows_error_and_keeps_empty_state(browser: Browser) -> None:
    with live_backend() as server:
        context, page = _new_page(browser)
        try:
            page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    const method = args[1] && args[1].method ? args[1].method : 'GET';
                    if (method === 'POST' && url.includes('/api/admin/migrations/legacy')) {
                      return Promise.reject(new TypeError('verifier simulated migration failure'));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            expect(page.get_by_test_id("migrate-button")).to_be_enabled()
            page.get_by_test_id("migrate-button").click()
            expect(page.get_by_test_id("migration-error")).to_have_text("导入失败，请检查旧库后重试")
            expect(page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            status = httpx.get(server.base_url + "/api/admin/migrations/legacy", timeout=20).json()
            assert status["applied"] is False
        finally:
            context.close()


def test_ac5_all_fixed_error_codes_map_to_required_messages(browser: Browser) -> None:
    with live_backend() as server:
        assert migrate(server.base_url).status_code == 200
        context, page = _new_page(browser)
        try:
            page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  window.__nextDecisionError = null;
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    if (url.includes('/decision') && window.__nextDecisionError) {
                      const spec = window.__nextDecisionError;
                      window.__nextDecisionError = null;
                      return Promise.resolve(new Response(
                        JSON.stringify({error: {code: spec.code, message: 'verifier simulated error', details: {}}}),
                        {status: spec.status, headers: {'Content-Type': 'application/json'}}
                      ));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            _open_claim(page, "CB-2026-0009")
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            cases = [
                ("version_conflict", 409, "数据已更新，请复核后重试"),
                ("budget_exceeded", 409, "部门预算不足，无法通过"),
                ("invalid_transition", 409, "该申请已处理，请刷新列表"),
                ("budget_missing", 409, "该部门本期预算未配置，无法通过"),
                ("idempotency_conflict", 409, "请求标识冲突，请重新提交"),
                ("forbidden", 403, "当前身份无权处理申请"),
                ("not_found", 404, "申请不存在或已移除"),
                ("http_999", 500, "操作失败，请重试"),
            ]
            for code, status, message in cases:
                page.evaluate(
                    "({code, status}) => { window.__nextDecisionError = {code, status}; }",
                    {"code": code, "status": status},
                )
                page.get_by_test_id("approve-button").click()
                expect(page.get_by_test_id("action-error")).to_have_text(message)
            real = httpx.get(server.base_url + "/api/claims/1009", timeout=20).json()
            assert real["status"] == "submitted" and real["version"] == 2
            assert [event["action"] for event in real["events"]] == ["created", "submitted"]
        finally:
            context.close()
