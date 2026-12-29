# p18901 实测证据（独立审查第 1 轮修复后）

> 状态：`delivering`，执行方自查完成，等待工作台独立审查第 2 轮；未提交 solution。  
> 旧库 SHA-256：`466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b`。  
> 当前提交是修复后新 commit，不等于第 1 轮受审的 `f7e3172...`；首轮问题→修改→测试对应见 `FIXLOG.md`。

## 1. 环境版本实测

`evidence/versions.txt` 原始读数：

```text
--- python --version
Python 3.10.11
--- imported package versions
fastapi==0.115.14
starlette==0.46.2
pydantic==2.11.7
pydantic-core==2.33.2
SQLAlchemy==2.0.41
uvicorn==0.35.0
httpx==0.28.1
pytest==8.4.1
playwright==1.51.0
--- node --version (execution bundle)
v24.22.3
node path: C:\Users\Hzj\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe
--- node --version (independent review runtime / final branch matrix)
v24.12.0
node path: D:\Strata\node\node.exe
--- pnpm --version
11.28.5
--- browser
159.0.4402.78
--- legacy db sha256
466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b
```

Node 20+ 是声明兼容范围；本轮实际验证 `v24.12.0` 与 `v24.22.3` 两个真实可执行文件。最终分支矩阵使用 `D:\Strata\node\node.exe`（v24.12.0）与 pnpm 11.28.5。

## 2. 参考解最终判分

最终判分器共 **46 项**（37 项非浏览器 + 9 项真实 Edge E2E）。在公开匿名克隆的 `solution-ref` 上分别用两个 Node 真实二进制执行完整一命令判分。`v24.22.3` 的完整输出：

```text
..............................................                           [100%]
46 passed in 67.61s (0:01:07)
```

`v24.12.0` 的完整输出：

```text
..............................................                           [100%]
46 passed in 70.22s (0:01:10)
```

在 Node v24.22.3 下对最终交付提交的 `alt-ref` 完整判分，原始输出为 `46 passed in 71.43s (0:01:11)`。

在 `v24.12.0` 下运行 `scripts/run_branch_matrix.py`，最终 JSON（总耗时 455.84 秒）摘录：

```text
review-p18901: 42 failed, 4 passed in 64.13s (0:01:04)
solution-ref: 46 passed in 70.22s (0:01:10)
alt-ref: 46 passed in 71.90s (0:01:11)
evade-1: 2 failed, 44 passed in 74.16s (0:01:14)
evade-2: 2 failed, 44 passed in 74.42s (0:01:14)
evade-3: 1 failed, 45 passed in 77.37s (0:01:17)
```

矩阵退出码 0；完整逐项失败清单与结构见 `evidence/branch-matrix.json`。矩阵默认基线是远程存在的 `review-p18901`，而不再依赖远程不存在的 `main`；传入 `main` 时会映射到 `review-p18901`。基线 4 个通过项仍为旧库/旧服务/旧表约束/LICENSE 等题目给定条件。

## 3. 第 1 轮缺陷的回归覆盖

| 第 1 轮缺陷 | 新增/更新检查 | 修复后结果 |
|---|---|---|
| 1 summary-total 前缀 | 4 处 UI E2E 期望 + 截图 DOM 实测；`02/03/14` 画面显示“合计 ¥…” | 46/46 |
| 2 alt 接受零合计 | `test_ac2_legacy_totals_and_line_invariants_reject_without_writes` 五种非法快照，逐个断言 422 与零写入 | alt-ref/solution-ref 均 46/46；修复前 alt 旧版 39/42，修复后 42/42 |
| 3 矩阵默认 main 缺失 | 默认 `review-p18901` + `main` 别名 + 基线预期更新 | v24.12.0 矩阵 exit 0，六分支全部完成 |
| 4 UI 加载/重试/迁移失败/错误映射 | 新增 4 条浏览器测试：加载态、加载失败重试、迁移失败、8 组错误码映射；新增 5 张截图 `11..15` | 46/46；15 张截图 |
| 5 正文缺源码/完整命令 | 重写 `delivery.json` solution_text：命令列表 + 迁移事务/幂等并发源码片段 + 关键判分断言 + AC 证据 | 见交接 `selfcheck.md` 与最终 delivery 字段检查 |
| 6 note 校验顺序 | 新增 `test_ac4_body_validation_precedes_claim_lookup_and_version_state_checks`；两实现将备注长度/驳回非空移到 claim 查询之前 | 42/42 审查方边界脚本；46/46 |
| 7 manifest 断言硬编码 | `shoot.py` 读取 DOM 实际值并逐项比较，失败即抛错；`dom_assertions`/`assertions_ok`/`reached_by_action`/`tap_expect_ok` 按实测生成 | 15 张截图、15 个唯一 SHA；每张 3–7 条 DOM 实测断言 |
| 8 Node 版本 | `versions.txt`/README/THIRD_PARTY 记录 v24.22.3 与 v24.12.0；最终矩阵在 v24.12.0 下跑完 | v24.22.3 参考解/alt 46/46；v24.12.0 矩阵参考解/alt 46/46 |
| 9 04 截图无操作按钮 | 04 在滚动抽屉到操作区后拍摄，caption 明示“滚动到操作区”；11 也改为整页，避免加载文案落在视口外 | 15 张图逐张目视复核 |

## 4. 测试有效性、oracle 与边界

- **手算字面值**：`test_package.py` 的旧服务 1002 完整 JSON；`test_api_contract.py` 默认 ID 顺序、12 笔合计 2330250 分、待审批 6 笔 1250250 分、研发 2026-11 两笔 917000 分等；`test_migration.py` 115000/128050/18000/197000/360000 等金额与预算。
- **独立 oracle**：旧库 SQL 逐表枚举 + `Decimal` 计算与目标库逐字段比对；旧服务与目标 `/legacy/claims` 输出逐字段 JSON 相等。
- **边界覆盖**：除既有 36 项范围外，新增零/负合计、明细合计不一致、缺明细、无正数明细、超长备注+过期版本、超长备注+不存在申请、加载延迟/失败/重试、迁移失败、8 组错误码映射。
- **反向验证**：基线 42F/4P；evade-1 2F/44P；evade-2 2F/44P；evade-3 1F/45P；两套正确实现各 46/46。旧 `alt-ref`（审查方提供）在本轮修复前运行审查方 `own_edge_tests.py` 为 `passed=39 failed=3`，其中两项是零合计接受并写入 12 笔/1 次 migration；修复后 `alt-ref` 与 `solution-ref` 运行同一 42 项脚本均为 `passed=42 failed=0`。
- **传输实现无关性**：4 条 UI 错误注入测试此前替换 `window.fetch`，把 `frontend/src/api.ts` 的 `request` 等价改成 `XMLHttpRequest` 的合法变体因此出现 `4 failed, 5 passed`。现已改为 CDP 浏览器级延迟与 Playwright `page.route` 拦截；最终组合合法变体（含 XHR、SHA-512 指纹、不同中文 message、省略重置按钮）用最终判分器 `46 passed in 66.61s`。修复前后原始输出记录在交接 `evidence_xhr_before.txt` 与 `evidence_variant_fix_final_xhr.txt`。
- **规格实现无关性**：审查方 `review-tmp/current` 的 UI 变体省略 TASK 未要求的“重置筛选”按钮，旧 UI 测试因此失败；后端变体把请求指纹算法改为 SHA-512 并更换 `version_conflict` 的中文 `message`，旧判分器因 `request_fingerprint` 长度 64 与精确 message 断言导致 2 项失败。最终判分器改为按 TASK 明文断言：筛选复位使用搜索框与状态下拉，不依赖重置按钮；指纹只要求非空字符串；错误 `message` 只要求中文说明；错误 `details` 按规格字段/值检查，允许额外字段；`migration_conflict` 不要求未规定的 details 内容。最终公开矩阵参考解/alt 各 46/46。
- **参数校验结构兼容**：审查方 `review-tmp/final/variant-note` 将 note 长度改为 Pydantic `Field(max_length=500)` + before-validator `strip()`（保留 order 与 reject 空备注 `note_required`）。旧判分器强制 note 超长 422 必须是统一 `error.code=validation_error`，该变体 `2 failed, 6 passed`，实际为 FastAPI 默认 `{"detail":[...]}`；TASK.md:135 明文允许 FastAPI 参数校验 422 默认结构。修复后 note 超长只要求 422、无写入、校验先于 claim/version/status，接受默认结构或统一错误对象；该变体 `8 passed`、完整 `46 passed`，两套正确实现最终矩阵仍各 46/46。

## 5. 截图与证据覆盖

命令：`python scripts/shoot.py`；退出码 0，原始输出：`wrote 15 screenshots, unique_sha256=15`。

所有 15 张 PNG 的实际 SHA-256、字节数与 manifest 一致，SHA 互异。`manifest.json` 每张包含 `reached_by_action`、`action`、`dom_assertions`（actual/expected/ok）、`assertions_ok`、`tap_expect_ok` 与 `assertion_semantics`；布尔值由脚本读取 DOM 后计算，失败即抛错。覆盖：

1. `01-migration-pending.png`：迁移前主视图与空态；
2. `02-main-list.png`：迁移后主列表、汇总卡（合计 ¥23,302.50）、分页；
3. `03-filter-empty.png`：搜索空态（合计 ¥0.00）；
4. `04-detail-submitted.png`：详情抽屉滚动到操作区，通过/驳回按钮可见；
5. `05-reject-validation.png`：驳回空意见内联校验；
6. `06-reject-success.png`：驳回成功与版本更新；
7. `07-approve-success.png`：通过成功与新事件；
8. `08-version-conflict.png`：外部审批后版本冲突、错误提示、重载、审批区消失、无成功提示；
9. `09-budget-exceeded.png`：预算不足，申请仍可操作；
10. `10-mobile-main.png`：390×844 整页无页面横向溢出，表格在横向滚动容器内；
11. `11-loading-state.png`：加载中文案“正在加载申请…”；
12. `12-migration-error.png`：迁移失败提示与未导入态；
13. `13-load-error.png`：加载失败文案与重试按钮；
14. `14-load-retry-recovered.png`：点击重试后恢复列表；
15. `15-error-mapping-forbidden.png`：`forbidden` 映射为“当前身份无权处理申请”。

## 6. 已知取舍与范围

- 本题包为原创合成基准任务，未引用第三方外部语料；使用固定旧库、两套独立正确实现、旧服务/SQL oracle 与手算字面值交叉验证。这是范围选择。
- 身份用 `X-Actor`/`X-Role` 模拟网关传入，未实现登录；目标库使用 SQLite WAL + `BEGIN IMMEDIATE`；TASK.md 已写明。
- 独立审查第 2 轮结论为 fail（note 超长 422 结构、干净 workspace TASK 的 scripts/ 条目）；本轮修复后等待下一轮独立审查，不把执行方自查写成“已通过独立审查”。
- 公开仓库匿名克隆、链接门禁、逐附件字节比较和最终矩阵的公开复跑结果由交接 `selfcheck.md` 与最终发布流程记录；不改变本提交受审内容。

## 7. 做题者初始 workspace 干净性

- 干净初始 workspace 单独公开于 https://github.com/vivo21/p18901-claimbridge-workspace ，唯一分支 `workspace`，commit `63f19d1574ba0e2458375c80d5901feac8bd7830`。
- 该仓库只含 `README.md`、去答案化的 `TASK.md`、`LICENSE`、`legacy/`、`backend/` 骨架与 `frontend/` 骨架，不含参考解、答案补丁、答案分支、verifier、证据、审查记录或本机路径；`TASK.md` 已删除不存在的 `scripts/` 条目。
- 公开匿名克隆复验：`forbidden scan: none`；旧服务 `/legacy/claims` 200 且 `pagination.total=12`；目标骨架 `/api/health` 200 且 `schema_version=0`；前端 `pnpm install --frozen-lockfile` 与 `pnpm build` 退出码 0（Node v24.12.0）。
