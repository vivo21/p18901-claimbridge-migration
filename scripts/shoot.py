"""Generate the committed screenshots and manifest from the reference build.

Every manifest assertion is read back from the rendered DOM after the
Playwright waits. The written booleans are computed from those readings; they
are never constants supplied by the caller.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verifier.support import decision, live_backend, migrate  # noqa: E402

OUT = ROOT / "evidence" / "screenshots"


def find_browser() -> str | None:
    configured = os.environ.get("VERIFIER_BROWSER_EXE") or os.environ.get("CLAIMBRIDGE_BROWSER_EXE")
    if configured and Path(configured).is_file():
        return configured
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    entries: list[dict] = []
    browser_path = find_browser()
    playwright = sync_playwright().start()
    browser = (
        playwright.chromium.launch(executable_path=browser_path, headless=True, args=["--no-sandbox"])
        if browser_path
        else playwright.chromium.launch(headless=True, args=["--no-sandbox"])
    )

    def txt(page, testid: str) -> str:
        return page.get_by_test_id(testid).inner_text()

    def cnt(page, testid: str) -> str:
        return str(page.get_by_test_id(testid).count())

    def attr(page, testid: str, name: str) -> str:
        return page.get_by_test_id(testid).get_attribute(name) or ""

    def snap(
        page,
        name: str,
        caption: str,
        checks: list[tuple[str, str, str]],
        *,
        viewport: tuple[int, int] = (1440, 900),
        action: str | None = None,
        full_page: bool = False,
    ) -> None:
        records = [
            {"label": label, "actual": actual, "expected": expected, "ok": actual == expected}
            for label, actual, expected in checks
        ]
        ok = all(record["ok"] for record in records)
        if not ok:
            raise RuntimeError(f"screenshot DOM assertions failed for {name}: {records}")
        page.evaluate("() => window.scrollTo(0, 0)")
        path = OUT / name
        page.screenshot(path=str(path), full_page=full_page)
        entries.append(
            {
                "file": name,
                "caption": caption,
                "viewport": [viewport[0], viewport[1]],
                "reached_by_action": action is not None,
                "action": action,
                "dom_assertions": records,
                "assertions_ok": ok,
                "tap_expect_ok": ok if action is not None else None,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "bytes": path.stat().st_size,
            }
        )

    try:
        with live_backend() as server:
            context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", device_scale_factor=1)
            page = context.new_page()
            page.goto(server.base_url + "/", wait_until="networkidle")
            expect(page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            expect(page.get_by_test_id("migrate-button")).to_be_visible()
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            snap(
                page,
                "01-migration-pending.png",
                "主视图初始态：旧库尚未导入，迁移按钮可见，列表空态。",
                [
                    ("migration-status", txt(page, "migration-status"), "尚未导入旧库数据"),
                    ("migrate-button", txt(page, "migrate-button"), "导入旧库数据"),
                    ("claim-row count", cnt(page, "claim-row"), "0"),
                    ("empty-state count", str(page.get_by_text("没有符合条件的申请").count()), "1"),
                ],
                full_page=True,
            )

            page.get_by_test_id("migrate-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已导入旧库数据")
            expect(page.get_by_test_id("migration-status")).to_have_text("旧库数据已导入")
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            expect(page.get_by_test_id("summary-count")).to_have_text("共 12 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥23,302.50")
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 1 / 2 页")
            expect(page.get_by_test_id("toast")).to_have_count(0, timeout=6000)
            snap(
                page,
                "02-main-list.png",
                "主视图默认态：迁移完成后的 12 笔申请，10 条/页，汇总卡与第一页表格。",
                [
                    ("migration-status", txt(page, "migration-status"), "旧库数据已导入"),
                    ("claim-row count", cnt(page, "claim-row"), "10"),
                    ("summary-count", txt(page, "summary-count"), "共 12 笔"),
                    ("summary-total", txt(page, "summary-total"), "合计 ¥23,302.50"),
                    ("page-indicator", txt(page, "page-indicator"), "第 1 / 2 页"),
                    ("toast count", cnt(page, "toast"), "0"),
                ],
                action="点击导入旧库数据",
                full_page=True,
            )

            page.get_by_label("搜索申请").fill("不存在的关键字")
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            expect(page.get_by_test_id("summary-count")).to_have_text("共 0 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("合计 ¥0.00")
            snap(
                page,
                "03-filter-empty.png",
                "筛选空态：搜索无结果时显示空态、零汇总与重置入口。",
                [
                    ("empty-state count", str(page.get_by_text("没有符合条件的申请").count()), "1"),
                    ("summary-count", txt(page, "summary-count"), "共 0 笔"),
                    ("summary-total", txt(page, "summary-total"), "合计 ¥0.00"),
                    ("claim-row count", cnt(page, "claim-row"), "0"),
                ],
                action="搜索：不存在的关键字",
                full_page=True,
            )
            page.get_by_role("button", name="重置筛选").first.click()
            expect(page.get_by_test_id("claim-row")).to_have_count(10)

            page.get_by_label("查看 CB-2026-0008").click()
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            expect(page.get_by_test_id("line-row")).to_have_count(2)
            expect(page.get_by_test_id("event-row")).to_have_count(2)
            expect(page.get_by_test_id("approve-button")).to_be_visible()
            expect(page.get_by_test_id("reject-button")).to_be_visible()
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap(
                page,
                "04-detail-submitted.png",
                "详情抽屉（滚动到操作区）：待审批申请的明细、审批轨迹、备注输入与通过/驳回按钮。",
                [
                    ("drawer-status", txt(page, "drawer-status"), "待审批"),
                    ("data-version", attr(page, "claim-drawer", "data-version"), "2"),
                    ("line-row count", cnt(page, "line-row"), "2"),
                    ("event-row count", cnt(page, "event-row"), "2"),
                    ("approve-button count", cnt(page, "approve-button"), "1"),
                    ("reject-button count", cnt(page, "reject-button"), "1"),
                ],
                action="查看 CB-2026-0008 并滚动到操作区",
            )

            page.get_by_test_id("reject-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("驳回时必须填写审批意见")
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap(
                page,
                "05-reject-validation.png",
                "驳回空意见：抽屉内联错误提示，申请仍为待审批。",
                [
                    ("action-error", txt(page, "action-error"), "驳回时必须填写审批意见"),
                    ("drawer-status", txt(page, "drawer-status"), "待审批"),
                    ("data-version", attr(page, "claim-drawer", "data-version"), "2"),
                    ("approve-button count", cnt(page, "approve-button"), "1"),
                    ("reject-button count", cnt(page, "reject-button"), "1"),
                ],
                action="点击驳回（备注为空）",
            )

            page.get_by_label("审批意见").fill("发票信息与行程不一致")
            page.get_by_test_id("reject-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已驳回")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已驳回")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("approve-button")).to_have_count(0)
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = 0 }")
            snap(
                page,
                "06-reject-success.png",
                "驳回成功：成功提示、状态变更、版本递增且审批区消失。",
                [
                    ("toast", txt(page, "toast"), "已驳回"),
                    ("drawer-status", txt(page, "drawer-status"), "已驳回"),
                    ("data-version", attr(page, "claim-drawer", "data-version"), "3"),
                    ("approve-button count", cnt(page, "approve-button"), "0"),
                    ("reject-button count", cnt(page, "reject-button"), "0"),
                    ("event-row count", cnt(page, "event-row"), "3"),
                ],
                action="填写备注并点击驳回",
            )

            page.get_by_role("button", name="关闭详情").click()
            page.get_by_label("查看 CB-2026-0001").click()
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            page.get_by_label("审批意见").fill("票据齐全，同意报销")
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已通过")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已通过")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("event-row")).to_have_count(3)
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = 0 }")
            snap(
                page,
                "07-approve-success.png",
                "审批通过：成功提示、版本更新、新审批事件出现在时间线。",
                [
                    ("toast", txt(page, "toast"), "已通过"),
                    ("drawer-status", txt(page, "drawer-status"), "已通过"),
                    ("data-version", attr(page, "claim-drawer", "data-version"), "3"),
                    ("event-row count", cnt(page, "event-row"), "3"),
                    ("approve-button count", cnt(page, "approve-button"), "0"),
                    ("reject-button count", cnt(page, "reject-button"), "0"),
                ],
                action="填写备注并点击通过",
            )

            page.get_by_role("button", name="关闭详情").click()
            page.get_by_label("查看 CB-2026-0009").click()
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            external = decision(server.base_url, 1009, 2, action="reject", note="外部审批已先处理", key="screenshot-conflict-1009")
            assert external.status_code == 200, external.text
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("数据已更新，请复核后重试")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已驳回")
            expect(page.get_by_test_id("approve-button")).to_have_count(0)
            expect(page.get_by_test_id("toast")).to_have_count(0)
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap(
                page,
                "08-version-conflict.png",
                "版本冲突恢复：隐藏成功提示，显示重载提示，抽屉刷新为最新状态且隐藏审批区。",
                [
                    ("action-error", txt(page, "action-error"), "数据已更新，请复核后重试"),
                    ("drawer-status", txt(page, "drawer-status"), "已驳回"),
                    ("data-version", attr(page, "claim-drawer", "data-version"), "3"),
                    ("approve-button count", cnt(page, "approve-button"), "0"),
                    ("reject-button count", cnt(page, "reject-button"), "0"),
                    ("toast count", cnt(page, "toast"), "0"),
                    ("event-row count", cnt(page, "event-row"), "3"),
                ],
                action="外部审批后点击通过（版本冲突）",
            )

            page.get_by_role("button", name="关闭详情").click()
            page.get_by_label("查看 CB-2026-0011").click()
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("部门预算不足，无法通过")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("approve-button")).to_be_visible()
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap(
                page,
                "09-budget-exceeded.png",
                "预算不足：部门预算错误内联显示，申请保持待审批且操作区保留。",
                [
                    ("action-error", txt(page, "action-error"), "部门预算不足，无法通过"),
                    ("drawer-status", txt(page, "drawer-status"), "待审批"),
                    ("data-version", attr(page, "claim-drawer", "data-version"), "2"),
                    ("approve-button count", cnt(page, "approve-button"), "1"),
                    ("reject-button count", cnt(page, "reject-button"), "1"),
                    ("toast count", cnt(page, "toast"), "0"),
                ],
                action="对预算不足申请点击通过",
            )
            context.close()

            mobile = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", device_scale_factor=1)
            mobile_page = mobile.new_page()
            mobile_page.goto(server.base_url + "/", wait_until="networkidle")
            expect(mobile_page.get_by_test_id("claim-row")).to_have_count(10)
            metrics = mobile_page.evaluate(
                "() => ({inner: window.innerWidth, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth})"
            )
            assert metrics["doc"] <= metrics["inner"] + 1, metrics
            snap(
                mobile_page,
                "10-mobile-main.png",
                "移动视口主视图：390×844 下页面无横向溢出，表格位于横向滚动容器。",
                [
                    ("claim-row count", cnt(mobile_page, "claim-row"), "10"),
                    ("document scrollWidth == innerWidth", str(metrics["doc"] == metrics["inner"]), "True"),
                    ("body scrollWidth <= innerWidth + 1", str(metrics["body"] <= metrics["inner"] + 1), "True"),
                    ("page-indicator", txt(mobile_page, "page-indicator"), "第 1 / 2 页"),
                ],
                viewport=(390, 844),
                full_page=True,
            )
            mobile.close()

        with live_backend() as empty_server:
            # Loading state: delay the list request at the browser boundary, so
            # the loading branch is genuinely visible before data arrives.
            loading_context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", device_scale_factor=1)
            loading_page = loading_context.new_page()
            loading_page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    if (url.includes('/api/claims?')) {
                      return new Promise((resolve) => window.setTimeout(() => resolve(originalFetch(...args)), 5000));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            loading_page.goto(empty_server.base_url + "/", wait_until="domcontentloaded")
            expect(loading_page.get_by_text("正在加载申请…")).to_be_visible()
            snap(
                loading_page,
                "11-loading-state.png",
                "加载态：列表请求尚未返回时显示“正在加载申请…”，不提前渲染空态。",
                [
                    ("loading text count", str(loading_page.get_by_text("正在加载申请…").count()), "1"),
                    ("claim-row count", cnt(loading_page, "claim-row"), "0"),
                    ("empty-state count", str(loading_page.get_by_text("没有符合条件的申请").count()), "0"),
                ],
                full_page=True,
            )
            loading_context.close()

            migration_context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", device_scale_factor=1)
            migration_page = migration_context.new_page()
            migration_page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    const method = args[1] && args[1].method ? args[1].method : 'GET';
                    if (method === 'POST' && url.includes('/api/admin/migrations/legacy')) {
                      return Promise.reject(new TypeError('screenshot simulated migration failure'));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            migration_page.goto(empty_server.base_url + "/", wait_until="networkidle")
            expect(migration_page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            expect(migration_page.get_by_test_id("migrate-button")).to_be_enabled()
            migration_page.get_by_test_id("migrate-button").click()
            expect(migration_page.get_by_test_id("migration-error")).to_have_text("导入失败，请检查旧库后重试")
            snap(
                migration_page,
                "12-migration-error.png",
                "迁移失败：页面保持未导入态，按钮可再次尝试，并显示旧库检查提示。",
                [
                    ("migration-status", txt(migration_page, "migration-status"), "尚未导入旧库数据"),
                    ("migration-error", txt(migration_page, "migration-error"), "导入失败，请检查旧库后重试"),
                    ("migrate-button count", cnt(migration_page, "migrate-button"), "1"),
                    ("claim-row count", cnt(migration_page, "claim-row"), "0"),
                ],
                action="点击导入旧库数据（失败）",
                full_page=True,
            )
            migration_context.close()

            assert migrate(empty_server.base_url).status_code == 200
            error_context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", device_scale_factor=1)
            error_page = error_context.new_page()
            error_page.add_init_script(
                """
                (() => {
                  const originalFetch = window.fetch.bind(window);
                  let failed = false;
                  window.fetch = (...args) => {
                    const url = typeof args[0] === 'string' ? args[0] : ((args[0] && args[0].url) || '');
                    if (!failed && url.includes('/api/claims?')) {
                      failed = true;
                      return Promise.reject(new TypeError('screenshot simulated list failure'));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            error_page.goto(empty_server.base_url + "/", wait_until="domcontentloaded")
            expect(error_page.get_by_text("加载失败，请重试")).to_be_visible()
            expect(error_page.get_by_role("button", name="重试")).to_be_visible()
            snap(
                error_page,
                "13-load-error.png",
                "加载失败态：请求失败时显示“加载失败，请重试”和“重试”按钮。",
                [
                    ("error text count", str(error_page.get_by_text("加载失败，请重试").count()), "1"),
                    ("retry button count", str(error_page.get_by_role("button", name="重试").count()), "1"),
                    ("claim-row count", cnt(error_page, "claim-row"), "0"),
                ],
                full_page=True,
            )
            error_page.get_by_role("button", name="重试").click()
            expect(error_page.get_by_test_id("claim-row")).to_have_count(10)
            expect(error_page.get_by_test_id("summary-total")).to_have_text("合计 ¥23,302.50")
            snap(
                error_page,
                "14-load-retry-recovered.png",
                "重试恢复：点击“重试”后列表恢复显示 12 笔筛选汇总与 10 行第一页。",
                [
                    ("claim-row count", cnt(error_page, "claim-row"), "10"),
                    ("summary-count", txt(error_page, "summary-count"), "共 12 笔"),
                    ("summary-total", txt(error_page, "summary-total"), "合计 ¥23,302.50"),
                    ("error text count", str(error_page.get_by_text("加载失败，请重试").count()), "0"),
                ],
                action="点击重试按钮",
                full_page=True,
            )
            error_context.close()

            forbid_context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", device_scale_factor=1)
            forbid_page = forbid_context.new_page()
            forbid_page.add_init_script(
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
                        JSON.stringify({error: {code: spec.code, message: 'screenshot simulated error', details: {}}}),
                        {status: spec.status, headers: {'Content-Type': 'application/json'}}
                      ));
                    }
                    return originalFetch(...args);
                  };
                })();
                """
            )
            forbid_page.goto(empty_server.base_url + "/", wait_until="networkidle")
            expect(forbid_page.get_by_test_id("claim-row")).to_have_count(10)
            forbid_page.get_by_label("查看 CB-2026-0009").click()
            expect(forbid_page.get_by_test_id("drawer-status")).to_have_text("待审批")
            forbid_page.evaluate("() => { window.__nextDecisionError = {code: 'forbidden', status: 403}; }")
            forbid_page.get_by_test_id("approve-button").click()
            expect(forbid_page.get_by_test_id("action-error")).to_have_text("当前身份无权处理申请")
            forbid_page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap(
                forbid_page,
                "15-error-mapping-forbidden.png",
                "错误映射示例：服务端返回 forbidden 时，抽屉内联显示“当前身份无权处理申请”，申请保持待审批。",
                [
                    ("action-error", txt(forbid_page, "action-error"), "当前身份无权处理申请"),
                    ("drawer-status", txt(forbid_page, "drawer-status"), "待审批"),
                    ("data-version", attr(forbid_page, "claim-drawer", "data-version"), "2"),
                    ("approve-button count", cnt(forbid_page, "approve-button"), "1"),
                    ("reject-button count", cnt(forbid_page, "reject-button"), "1"),
                ],
                action="模拟 forbidden 错误后点击通过",
            )
            forbid_context.close()
    finally:
        browser.close()
        playwright.stop()

    hashes = [entry["sha256"] for entry in entries]
    if len(set(hashes)) != len(hashes):
        raise SystemExit("duplicate screenshot hashes detected")
    manifest = {
        "generated_by": "scripts/shoot.py",
        "reference_branch": "solution-ref",
        "assertion_semantics": (
            "dom_assertions are read from the rendered DOM after Playwright waits; assertions_ok is "
            "computed as every actual == expected; reached_by_action marks an action-driven state; "
            "tap_expect_ok equals assertions_ok only for action-driven screenshots and is null otherwise."
        ),
        "screenshots": entries,
        "all_sha256_unique": True,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(entries)} screenshots, unique_sha256={len(set(hashes))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
