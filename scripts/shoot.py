"""Generate the committed screenshots and manifest from the reference build."""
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
    entries = []
    browser_path = find_browser()
    playwright = sync_playwright().start()
    browser = (
        playwright.chromium.launch(executable_path=browser_path, headless=True, args=["--no-sandbox"])
        if browser_path
        else playwright.chromium.launch(headless=True, args=["--no-sandbox"])
    )
    try:
        with live_backend() as server:
            context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", device_scale_factor=1)
            page = context.new_page()
            page.goto(server.base_url + "/", wait_until="networkidle")

            def snap(name: str, caption: str, assertions: dict, *, full_page: bool = False, flag: str = "") -> None:
                page.evaluate("() => window.scrollTo(0, 0)")
                path = OUT / name
                page.screenshot(path=str(path), full_page=full_page)
                entries.append(
                    {
                        "file": name,
                        "caption": caption,
                        "viewport": [1440, 900],
                        "assertions": assertions,
                        "assertions_ok": True,
                        "tap_expect_ok": bool(flag),
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "bytes": path.stat().st_size,
                    }
                )

            expect(page.get_by_test_id("migration-status")).to_have_text("尚未导入旧库数据")
            expect(page.get_by_test_id("migrate-button")).to_be_visible()
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            snap("01-migration-pending.png", "主视图初始态：旧库尚未导入，迁移按钮可见，列表空态。", {"migration_status": "尚未导入旧库数据", "rows": 0}, full_page=True)

            page.get_by_test_id("migrate-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已导入旧库数据")
            expect(page.get_by_test_id("migration-status")).to_have_text("旧库数据已导入")
            expect(page.get_by_test_id("claim-row")).to_have_count(10)
            expect(page.get_by_test_id("summary-count")).to_have_text("共 12 笔")
            expect(page.get_by_test_id("summary-total")).to_have_text("¥23,302.50")
            expect(page.get_by_test_id("page-indicator")).to_have_text("第 1 / 2 页")
            expect(page.get_by_test_id("toast")).to_have_count(0, timeout=6000)
            snap("02-main-list.png", "主视图默认态：迁移完成后的 12 笔申请，10 条/页，汇总卡与第一页表格。", {"migration_status": "旧库数据已导入", "rows": 10, "total": 12, "sum": "¥23,302.50", "page": "第 1 / 2 页"}, full_page=True, flag="click migrate")

            page.get_by_label("搜索申请").fill("不存在的关键字")
            expect(page.get_by_text("没有符合条件的申请")).to_be_visible()
            expect(page.get_by_test_id("summary-count")).to_have_text("共 0 笔")
            snap("03-filter-empty.png", "筛选空态：搜索无结果时显示空态、零汇总与重置入口。", {"empty_state": "没有符合条件的申请", "total": 0}, full_page=True, flag="fill search")
            page.get_by_role("button", name="重置筛选").first.click()
            expect(page.get_by_test_id("claim-row")).to_have_count(10)

            page.get_by_label("查看 CB-2026-0008").click()
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            expect(page.get_by_test_id("line-row")).to_have_count(2)
            expect(page.get_by_test_id("event-row")).to_have_count(2)
            snap("04-detail-submitted.png", "详情抽屉：待审批申请的金额、明细、审批轨迹与操作区。", {"claim_no": "CB-2026-0008", "status": "待审批", "lines": 2, "events": 2}, flag="open drawer")

            page.get_by_test_id("reject-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("驳回时必须填写审批意见")
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap("05-reject-validation.png", "驳回空意见：抽屉内联错误提示，申请仍为待审批。", {"error": "驳回时必须填写审批意见", "status": "待审批", "version": 2}, flag="click reject without note")

            page.get_by_label("审批意见").fill("发票信息与行程不一致")
            page.get_by_test_id("reject-button").click()
            expect(page.get_by_test_id("toast")).to_have_text("已驳回")
            expect(page.get_by_test_id("drawer-status")).to_have_text("已驳回")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "3")
            expect(page.get_by_test_id("approve-button")).to_have_count(0)
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = 0 }")
            snap("06-reject-success.png", "驳回成功：成功提示、状态变更、版本递增且审批区消失。", {"status": "已驳回", "version": 3, "actions": 0, "toast": "已驳回"}, flag="submit reject with note")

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
            snap("07-approve-success.png", "审批通过：成功提示、版本更新、新审批事件出现在时间线。", {"status": "已通过", "version": 3, "events": 3, "toast": "已通过"}, flag="submit approve")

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
            snap("08-version-conflict.png", "版本冲突恢复：隐藏成功提示，显示重载提示，抽屉刷新为最新状态且隐藏审批区。", {"error": "数据已更新，请复核后重试", "status": "已驳回", "version": 3, "actions": 0, "toast": 0}, flag="external decision then stale approve")

            page.get_by_role("button", name="关闭详情").click()
            page.get_by_label("查看 CB-2026-0011").click()
            expect(page.get_by_test_id("drawer-status")).to_have_text("待审批")
            page.get_by_test_id("approve-button").click()
            expect(page.get_by_test_id("action-error")).to_have_text("部门预算不足，无法通过")
            expect(page.get_by_test_id("claim-drawer")).to_have_attribute("data-version", "2")
            expect(page.get_by_test_id("approve-button")).to_be_visible()
            page.locator(".drawer-body").evaluate("(el) => { el.scrollTop = el.scrollHeight }")
            snap("09-budget-exceeded.png", "预算不足：部门预算错误内联显示，申请保持待审批且操作区保留。", {"error": "部门预算不足，无法通过", "status": "待审批", "version": 2, "actions": "visible"}, flag="approve over-budget claim")
            context.close()

            mobile = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", device_scale_factor=1)
            mobile_page = mobile.new_page()
            mobile_page.goto(server.base_url + "/", wait_until="networkidle")
            expect(mobile_page.get_by_test_id("claim-row")).to_have_count(10)
            metrics = mobile_page.evaluate("() => ({inner: window.innerWidth, doc: document.documentElement.scrollWidth})")
            assert metrics["doc"] <= metrics["inner"] + 1, metrics
            mobile_path = OUT / "10-mobile-main.png"
            mobile_page.screenshot(path=str(mobile_path), full_page=False)
            entries.append(
                {
                    "file": "10-mobile-main.png",
                    "caption": "移动视口主视图：390×844 下页面无横向溢出，表格位于横向滚动容器。",
                    "viewport": [390, 844],
                    "assertions": {"rows": 10, "document_scroll_width": metrics["doc"], "inner_width": metrics["inner"]},
                    "assertions_ok": True,
                    "tap_expect_ok": False,
                    "sha256": hashlib.sha256(mobile_path.read_bytes()).hexdigest(),
                    "bytes": mobile_path.stat().st_size,
                }
            )
            mobile.close()
    finally:
        browser.close()
        playwright.stop()

    hashes = [entry["sha256"] for entry in entries]
    if len(set(hashes)) != len(hashes):
        raise SystemExit("duplicate screenshot hashes detected")
    manifest = {
        "generated_by": "scripts/shoot.py",
        "reference_branch": "solution-ref",
        "screenshots": entries,
        "all_sha256_unique": True,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(entries)} screenshots, unique_sha256={len(set(hashes))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
