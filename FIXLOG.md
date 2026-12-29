# 独立审查第 1 轮：缺陷 → 修改 → 测试证据

> 审查对象：`f7e3172a1ec753b71fbb9c7488070ff4e1b98f84`（review-p18901）。  
> 改后仅推公开审查/实现分支，不推远程 `main`，不调用平台 solution。  
> 本轮执行时复核机可发现的 Node 为 `v24.12.0`（`D:\Strata\node\node.exe`），执行 bundle Node 为 `v24.22.3`；最终分支矩阵使用 `v24.12.0`。

## HIGH 1 — `summary-total` 题面要求“合计 ¥…”而实现/判分/截图无前缀

- **复现**：旧 `solution-ref` 浏览器读取 `summary-total` 为 `¥23,302.50`、页面 `合计` 计数 0（审查报告 §7.1；修复前复现脚本同样输出）。
- **修改**：`solution-ref` 与 `alt-ref` 的 `frontend/src/App.tsx` 均改为 `合计 {formatMoney(...)}`；`verifier/test_ui_e2e.py` 四处期望改为 `合计 ¥23,302.50` / `合计 ¥1,280.50` / `合计 ¥9,170.00`；`scripts/shoot.py` 期望同步，重生成 `02/03/14` 等截图。
- **测试证据**：`verifier/test_ui_e2e.py` 的 summary 断言在 `46 passed` 全量中通过；新截图 `02-main-list.png`、`03-filter-empty.png` 画面可见“合计 ¥…”，manifest 的 DOM 实测记录匹配。

## HIGH 2 — `alt-ref` 接受零合计非法旧库快照，判分器漏检

- **复现**：用旧 `alt-ref` 跑审查方 `own_edge_tests.py`：

```text
SUMMARY ... passed=39 failed=3
FAILED_CASE A.migration_zero_total_422 status=200
FAILED_CASE A.migration_zero_total_no_writes claims=12 runs=1
```

- **修改**：`alt-ref` 的 `backend/app/store.py` 在解析 claim 金额后增加 `total <= 0` 的 `migration_invalid`，并在明细合计校验处同时要求 `line_total > 0`；参考解的既有 `line_sum <= 0` 校验保持。
- **新增判分**：`verifier/test_migration.py::test_ac2_legacy_totals_and_line_invariants_reject_without_writes` 参数化覆盖 `zero_total`、`negative_total`、`line_sum_mismatch`、`missing_lines`、`no_positive_lines` 五种旧库快照；每种均断言 422 `migration_invalid`、apply 前目标四表与 `migration_runs` 均为 0、迁移状态 `applied=false`。
- **测试证据**：旧 `alt-ref` 的 39/42 失败已在修复前复现；修复后对 `alt-ref` 与 `solution-ref` 分别运行审查方的 42 项 `own_edge_tests.py`，均 `passed=42 failed=0`（输出见交接 `fix-selfcheck` 附件/终端日志）；新判分器 46 项中两套实现均全过，旧实现缺陷会被新增参数化用例拦住。

## MEDIUM 3 — `run_branch_matrix.py` 默认 `main` 在公开仓库不存在

- **复现**：审查报告 §7.3；公开远程只有 `review-p18901`、`solution-ref`、`alt-ref`、`evade-1..3`。
- **修改**：`scripts/run_branch_matrix.py` 默认分支改为 `review-p18901,solution-ref,alt-ref,evade-1,evade-2,evade-3`；传入本地别名 `main` 时映射到 `review-p18901`；预期失败基线改为 `review-p18901`；JSON 增加 `baseline_branch` 与 `branch_alias`。README §5.1、EVIDENCE 同步写明。
- **测试证据**：使用 `D:\Strata\node\node.exe` v24.12.0 在干净工作树运行 `scripts/run_branch_matrix.py`，退出码 0：

```text
review-p18901: 42 failed, 4 passed
solution-ref: 46 passed
alt-ref: 46 passed
evade-1: 2 failed, 44 passed
evade-2: 2 failed, 44 passed
evade-3: 1 failed, 45 passed
```

公开 GitHub 匿名克隆上的最终分支矩阵复跑结果见交接 `selfcheck.md`。

## MEDIUM 4 — UI 加载、加载失败重试、迁移失败与多组错误映射缺测试/截图

- **新增 E2E（`verifier/test_ui_e2e.py`）**：
  - `test_ac5_loading_copy_is_visible_before_list_resolves`：在浏览器边界延迟 list 请求，断言加载文案真实可见，再等待列表恢复；
  - `test_ac5_load_failure_retry_recovers`：首次 list 请求失败，断言失败文案与“重试”按钮，点击后恢复 10 行与“合计 ¥23,302.50”；
  - `test_ac5_migration_failure_shows_error_and_keeps_empty_state`：POST 迁移失败，断言 `migration-error` 文本与未导入空态；
  - `test_ac5_all_fixed_error_codes_map_to_required_messages`：逐一模拟 `version_conflict`、`budget_exceeded`、`invalid_transition`、`budget_missing`、`idempotency_conflict`、`forbidden`、`not_found`、未知 `http_999`，断言对应中文提示，且真实后端申请保持 `submitted/version=2`。
- **新增截图**：`11-loading-state.png`、`12-migration-error.png`、`13-load-error.png`、`14-load-retry-recovered.png`、`15-error-mapping-forbidden.png`。原有 `04-detail-submitted.png` 已滚动到操作区并显示通过/驳回按钮；`11` 使用整页截图以完整显示“正在加载申请…”。
- **修改**：`docs/AC-MAP.md`、README、EVIDENCE 改为真实覆盖范围与 46 项（37 非浏览器 + 9 浏览器）；`evidence/screenshots/manifest.json` 记录 15 张图。

## MEDIUM 5 — 交付正文缺内联核心源码与完整命令

- **修改**：重写交接 `delivery_solution_text.md` / `delivery.json` 的 `solution_text`：保留仓库与完整分支 SHA、点名文件、逐条 AC 证据、原始输出，并加入迁移事务/幂等并发锁核心源码摘录、关键 verifier 断言摘录与可复制的复现命令（不放行未审查提交）。长度控制在 10000 字符内，禁词扫描为空；最终字数和 `delivery.json` SHA-256 记录在交接 `selfcheck.md`。
- **验证**：`scripts/linkcheck.py`、workbench `validateDeliveryFile` 与 `selfcheck.md` 的字段/禁词/字符检查在最终轮执行；见交接记录。

## LOW 6 — note 超 500 字符的校验顺序不符合 TASK §6.5 第 1 步

- **复现**：审查方 `own_edge_tests.py` G 组在旧参考解和旧 alt 上均报 `status=409 code=version_conflict`（请求为 `note='测'*501` 且 `expected_version=99`）。
- **修改**：`solution-ref` 的 `backend/app/services/decisions.py` 与 `alt-ref` 的 `backend/app/main.py` 都把 `note.strip()` 后的长度和 reject 非空校验移到 `write_transaction`/`immediate`/claim 查询之前；仍保留版本、状态、预算等后续检查。
- **新增判分**：`verifier/test_decisions.py::test_ac4_body_validation_precedes_claim_lookup_and_version_state_checks` 覆盖：501 字符 + 过期版本/不存在申请 → 422 `validation_error`；空驳回备注 + 不存在申请 → 422 `note_required`；500 字符有效体 + 过期版本 → 409 `version_conflict`；且无事件/幂等记录/状态副作用。
- **测试证据**：两套实现的审查方边界脚本均为 `42/42`；全量判分器 `46/46`。

## LOW 7 — manifest 断言字段硬编码，`tap_expect_ok` 不是断言结果

- **修改**：`scripts/shoot.py` 的 `snap()` 接收实际读回的 DOM 值（`inner_text`、计数、属性、viewport 尺寸）并逐项比对期望，生成 `dom_assertions`；`assertions_ok` 由所有比较结果计算，失败立即抛错退出 1；`reached_by_action` 与动作标签分开记录，`tap_expect_ok` 仅在动作驱动的截图等于实际断言结果、非动作截图为 `null`。manifest 增加 `assertion_semantics` 说明。
- **测试证据**：`scripts/shoot.py` 退出码 0，`wrote 15 screenshots, unique_sha256=15`；manifest 15/15 `assertions_ok=true`、每张含 3–7 条 `dom_assertions`，并与文件 SHA-256、字节数实算一致。已逐张目视复核 15 张截图。

## LOW 8 — Node 版本声明不可复核

- **现场**：执行 bundle Node 为 `v24.22.3`；复核机 `D:\Strata\node\node.exe` 为 `v24.12.0`，两者均可运行。
- **修改**：`README.md`、`THIRD_PARTY_NOTICES.md`、`evidence/versions.txt` 同时记录两个真实二进制路径与版本，并说明 Node 20+ 是声明兼容范围、实际验证版本为 v24.12.0 与 v24.22.3；最终矩阵使用 v24.12.0。`EVIDENCE.md` 写入两版本实测结果。
- **测试证据**：v24.22.3 下参考解/alt 开发轮均 `46 passed`；v24.12.0 下最终矩阵参考解/alt 各 `46 passed`，退出码 0。

## LOW 9 — 04 号截图 caption 声称含操作区但按钮在视口外

- **修改**：`scripts/shoot.py` 在打开 1008 后把 `.drawer-body` 滚到底部再拍 `04-detail-submitted.png`，caption 明确“滚动到操作区……通过/驳回按钮”；重新生成 manifest 与 SHA，并目视确认按钮可见。
- **附加修复**：目视 `11-loading-state.png` 初版只显示到加载文案上方时，将其改为整页截图，重新生成 manifest/SHA；最终 15 张均逐张查看，caption 与画面一致。

## 补充自检 — 浏览器失败注入绑定 `window.fetch`，合法 XHR 实现会被误判

- **现象**：4 条 UI 测试用 `page.add_init_script` 替换 `window.fetch` 模拟加载延迟、加载失败、迁移失败与错误码。把参考解 `frontend/src/api.ts` 的 `request` 等价改为 `XMLHttpRequest`（业务逻辑与文案不变）后，旧测试为 `4 failed, 5 passed`，失败发生在请求根本没有被注入的断言上。规格只要求浏览器可操作，并未规定 fetch 或 XHR。
- **修改**：加载态改用 CDP `Network.emulateNetworkConditions` 增加浏览器级延迟；加载失败重试、迁移失败与 8 组错误码改用 Playwright `page.route` 的 `abort` / `fulfill`。测试不再替换任何前端全局函数，对 fetch、XHR 或其他浏览器网络客户端等价生效。
- **验证**：同一 XHR 变体修复后 `46 passed in 67.43s`；正常 fetch 参考解 `46 passed in 73.76s`；两者退出码均为 0。最终分支矩阵与公开匿名克隆复跑结果见交接 `selfcheck.md`。

## 补充自检 2 — 判分器对规格外实现细节的硬编码

- **现象**：审查方 `review-tmp/current` 用合法变体验证。UI 变体省略 TASK 未要求的“重置筛选”按钮，旧 `test_ui_e2e.py` 在点击该按钮处失败（`1 failed, 8 deselected`）。后端变体把请求指纹从 SHA-256 改为 SHA-512（仍是规范化 JSON 的稳定指纹），并把 `version_conflict` 的中文 `message` 换成另一说明，旧判分器因 `request_fingerprint` 长度 64 与精确 message 断言失败（`2 failed, 6 passed`）。TASK 只要求计算请求指纹、`message` 为中文说明，并未规定哈希长度/算法或具体 message；也未要求重置按钮、`details` 精确字段集合或 `<h1>` 标签。
- **修改**：`test_decisions.py` 只要求 `request_fingerprint` 为非空字符串、`message` 为非空中文说明，保留 code/details 中规格要求的键与值并允许额外字段；`test_migration.py`/`test_regression.py` 不再对未规定的 `migration_conflict` details 内容做精确断言，`migration_invalid` details 检查 `entity`、`reason` 与任一可定位键；`test_ui_e2e.py` 用清空搜索并把状态选回“全部状态”完成筛选复位，不再点击可选按钮；标题只检查可见固定文本，不要求 `<h1>`。
- **验证**：执行方在独立临时克隆中合并合法变体（XHR 传输、SHA-512 请求指纹、另一中文错误 message、省略重置按钮），用修复后的最终判分器完整运行 `46 passed in 66.61s`；正常参考解在最终公开矩阵 `46 passed in 67.57s`，`alt-ref` `46 passed in 70.95s`；三条 evade 仍各按预期失败。

## 第 2 轮审查 HIGH — note 超长 422 被强制要求统一 `validation_error`

- **规格与复现**：`TASK.md:135` 明文允许 FastAPI 参数校验失败的 422 使用默认结构；`TASK.md:212` 只规定 note 最多 500 字符，仅 reject 空备注点名 `code=note_required`。审查方 `review-tmp/final/variant-note` 将 note 改为 Pydantic `Field(max_length=500)` + before-validator `strip()`，保留先于 claim/version/status 的校验顺序与 reject `note_required`；旧判分器在 3 处强制 `error.code == "validation_error"`，该变体运行旧 `test_decisions.py` 为 `2 failed, 6 passed in 9.64s`，实际响应为默认 `{"detail":[...]}`（`KeyError: 'error'`）。
- **修改**：`verifier/test_decisions.py` 新增 `_assert_note_length_422`：只要求状态 422，并接受 FastAPI 默认 `detail` 或含非空 `error.code` 的统一对象；保留无写入、校验先于 claim/version/status 的断言与 reject 空备注 `note_required`。不改 TASK 的错误码约定，也不把 `validation_error` 当成 note 超长的硬性要求。
- **验证**：同一 Pydantic 变体修复后 `8 passed in 9.62s`，完整 `46 passed in 70.28s`，退出码均为 0；最终公开矩阵 `solution-ref` 46 passed（70.22s）、`alt-ref` 46 passed（71.90s），Node v24.22.3 下分别为 67.61s 与 71.43s。

## 第 2 轮审查 LOW — 干净 workspace 的 TASK 仍列出不存在的 `scripts/`

- **规格与复现**：干净 workspace 仓库 `vivo21/p18901-claimbridge-workspace` @ `a5fa341` 的 `TASK.md:24` 写有 `scripts/`，但仓库 tracked 文件没有 scripts 目录。审查方据此记为 low 文档一致性缺陷。
- **修改**：`build_clean_workspace.py` 删除该条目并把 `scripts/` 加入脱敏禁词检查；重新生成 `clean-workspace/TASK.md`，在独立 workspace 仓库提交 `63f19d1574ba0e2458375c80d5901feac8bd7830` 并推送。完整题包 TASK 保留 `scripts/`（完整题包确实包含 scripts）；候选可见 TASK 不再提及不存在的目录。
- **验证**：匿名克隆新 workspace commit，`forbidden_scan_hits []`（含新增的 `scripts/` 规则）；`TASK.md` 中 `scripts/` 无匹配；旧服务 `pagination.total=12`、目标骨架 health `schema_version=0`、前端安装/构建退出码 0；真实 uvicorn 下 legacy `/legacy/claims` 200 且目标 `/api/claims` 501。
