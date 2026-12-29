# p18901 执行方八道闸门自查报告（第 2 轮审查缺陷修复后）

> 状态：`delivering`，第 2 轮审查缺陷已修复，等待下一轮独立审查，未提交 solution。  
> 旧库冻结 SHA-256：`466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b`。  
> 本轮修复记录见 `FIXLOG.md`；含最终 commit SHA、公开链接校验与完整原始输出的交接记录见 `tasks/p18901/selfcheck.md`。

## 4.1 内容与规格 — 通过

- `TASK.md` 定义了旧表、目标表约束、迁移幂等/增量/冲突/并发语义、REST 错误 envelope、界面固定文案（包括 `summary-total` 的“合计 ¥…”）、错误码映射、内部 AC 与范围。
- 内部 AC1–AC6 逐条映射到 `docs/AC-MAP.md` 及测试；第 1 轮补足 AC2 旧库合计/明细不变量、AC4 请求体校验顺序、AC5 加载/错误/重试/迁移失败/错误映射；第 2 轮补足 AC4 note 超长 422 的结构兼容与干净 workspace 的 TASK/目录一致性。
- 边界：空库/空列表、空搜索、`%`/`_`/`\` 搜索、空 submitted_at、负向调整、0.01 精度、非法金额精度、零合计、负合计、合计不一致、缺明细、无正数明细、重复导入、8 路并发迁移、增量与冲突、同键/异键并发审批、预算竞争、空备注/超限备注、身份/角色/键/版本/状态错误、版本冲突恢复、预算不足、移动视口。
- 全部姓名、部门、事由、审批意见与金额为虚构合成数据；`SOURCES.md` 声明来源与授权。
- 中文固定文案由真实浏览器 E2E 与 `scripts/shoot.py` 的 DOM 实测断言检查；品牌名 `ClaimBridge`、单号 `CB-2026-*` 与操作人 ID 例外在 TASK.md 已限定。

## 4.2 交付物逐项对照 — 通过

| 平台 AC 原文（问题 18901） | 交付物/证据 | 状态 |
|---|---|---|
| 1. 一道完整的「FastAPI + React·重构迁移」题：任务说明、初始 workspace、参考解、verifier 齐全 | `TASK.md`；`review-p18901` 初始骨架与旧服务；`solution-ref`、`alt-ref`；`verifier/` | 有 |
| 2. 环境能独立启动并稳定复现 | 固定旧库、无外部服务、SQLite 自动建表；双 Node 版本实测；匿名克隆/全新目录记录在交接 `selfcheck.md` | 有 |
| 3. verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互 | 46 项（37 非浏览器 + 9 真实 Edge E2E）；旧服务/SQL oracle + 手算字面值；本轮补足首轮缺陷覆盖；独立复核待工作台审查 Agent | 有（第 2 轮独立审查待进行） |
| 4. 不完整实现与规避测试不通过；不同正确实现均通过 | 基线 4P/42F；`solution-ref` 46/46；`alt-ref` 46/46；`evade-1` 2F/44P；`evade-2` 2F/44P；`evade-3` 1F/45P | 有 |
| 5. 附来源与授权说明 | `SOURCES.md`、`LICENSE`（MIT）、`THIRD_PARTY_NOTICES.md` | 有 |

反向核对：仓库中每个交付文件均指向题面、判分、来源授权或证据；没有超出范围的实拍、录音、外部账号或来源不明素材。

## 4.3 证据覆盖 — 通过

- 15 张真实 Edge 截图（`01..15`），含主视图、空态、详情（滚动到操作区）、驳回校验/驳回成功/通过成功、版本冲突恢复、预算不足、移动视口、加载态、迁移失败、加载失败、重试恢复、权限错误映射。
- `scripts/shoot.py` 生成时对每张图读取实际 DOM 文本/计数/属性/视口尺寸并逐项比较，`assertions_ok` 由全部 `actual == expected` 计算，失败即抛错退出 1；`reached_by_action` 与 `tap_expect_ok` 分开，非动作驱动截图的 `tap_expect_ok` 为 null。manifest 含 `assertion_semantics`、`dom_assertions`、15 个互异 SHA-256 与字节数。
- 命令 `python scripts/shoot.py` 的原始输出：`wrote 15 screenshots, unique_sha256=15`，退出码 0。
- 15 张图已逐张目视检查；04 已滚动到操作区显示通过/驳回按钮；11 使用整页显示加载文案；旧版 03/08 的排版与 toast 瑕疵也在前一轮目视中修正。
- 截图前整页/视口均 `window.scrollTo(0,0)`；抽屉状态显式滚动 `.drawer-body`；状态图均有 DOM 断言与 manifest caption 对应。

## 4.4 测试有效性（反向验证） — 通过

- 参考解公开匿名克隆一命令判分：Node v24.12.0 `46 passed in 70.22s`，Node v24.22.3 `46 passed in 67.61s`；`alt-ref` 在 Node v24.22.3 为 `46 passed in 71.43s`，退出码均为 0。
- 最终 `scripts/run_branch_matrix.py`（v24.12.0，总耗时 455.84 秒）原始摘要：

```text
review-p18901: 42 failed, 4 passed in 64.13s (0:01:04)
solution-ref: 46 passed in 70.22s (0:01:10)
alt-ref: 46 passed in 71.90s (0:01:11)
evade-1: 2 failed, 44 passed in 74.16s (0:01:14)
evade-2: 2 failed, 44 passed in 74.42s (0:01:14)
evade-3: 1 failed, 45 passed in 77.37s (0:01:17)
```

- 基线 4 个通过项是冻结旧库/旧服务/旧表无隐藏约束/LICENSE；其余 42 项失败。
- `evade-1` 仅失败 AC4 幂等重放/同键并发；`evade-2` 仅失败 AC2 增量冲突回滚/AC4 审批后冲突回滚；`evade-3` 仅失败 AC5 版本冲突重载。
- 审查方自建 42 项边界脚本：修复前旧 `alt-ref` `passed=39 failed=3`（零合计 2 项 + note 顺序），修复后 `alt-ref` 与 `solution-ref` 均 `passed=42 failed=0`。
- 手算字面值、旧服务 oracle、SQL 枚举见 `EVIDENCE.md`；测试不共享参考实现的错误快照。
- 浏览器失败注入不绑定传输实现：旧版替换 `window.fetch`，合法 XHR 变体为 `4 failed, 5 passed`；改为 CDP 延迟 + Playwright `page.route` 后，最终组合合法变体（含 XHR）`46 passed in 66.61s`。
- 判分器不绑定规格外实现细节：审查方 UI 变体省略可选“重置筛选”按钮，旧测试失败；后端变体改用 SHA-512 请求指纹并换用另一中文错误 message，旧测试因 64 位长度与精确 message 断言失败。最终测试改为按 TASK 明文确定的控件、文案和字段断言；组合合法变体（XHR、SHA-512、不同中文 message、无重置按钮）`46 passed in 66.61s`。
- note 超长 422 结构不再写死：审查方 Pydantic `Field(max_length=500)` + before-validator strip 变体只返回 FastAPI 默认 `{"detail":[...]}`，旧测试为 `2 failed, 6 passed`（`KeyError: error`）；修复后该变体 `8 passed`、完整 `46 passed`。TASK.md:135 与 §6.5 明文允许参数校验默认 422，现测试同时接受默认结构与统一错误对象，并保留 422、无写入、先于 claim/version/status 的断言。

## 4.5 真实输入验证 — 范围内通过

- 固定旧库是本题的输入：12 笔申请、24 明细、29 事件、6 预算，逐行对照；零合计/负合计/明细不一致等非法快照作为负向输入均 422 且无写入。
- 旧服务与目标兼容接口逐条 JSON 相等；旧库 SQL 枚举 vs 目标 SQL 枚举逐字段相等。
- 未使用第三方公开语料：原创合成基准题的刻意范围选择，已在 `SOURCES.md`/`EVIDENCE.md` 说明。

## 4.6 仓库与可访问性 — 提交前通过，公开复核记录在交接

- 修复轮提交前已核对工作树只含预期变更；远程不存在 `main`，只推 `review-p18901`、`solution-ref`、`alt-ref`、`evade-1..3`。
- 最终公开仓库匿名克隆、GitHub raw/blob 逐字节校验、`scripts/linkcheck.py`、`validateDeliveryFile` 与公开矩阵复跑结果记录在交接 `selfcheck.md`；不在受审 commit 内追写结果以避免循环 SHA。
- 做题者初始 workspace 使用独立干净仓库 `vivo21/p18901-claimbridge-workspace`（唯一分支 `workspace`，commit `63f19d1574ba0e2458375c80d5901feac8bd7830`），不含参考解、答案分支、verifier、证据或本机路径；`TASK.md` 已删除不存在的 `scripts/` 条目。审查/交付包 `review-p18901` 保留完整题包与证据，二者分离。匿名克隆后旧服务 12 笔、目标骨架 health、前端构建均实测通过。
- 仓库无 `.venv`、`node_modules`、`dist`、临时数据库、个人数据或凭证；`gitattributes` 为 `* -text`。

## 4.7 自述一致性 — 通过

- README/EVIDENCE/SELF-CHECK/AC-MAP 均为 46 项（37 非浏览器 + 9 浏览器）、15 张截图、双 Node 版本；与实测矩阵和 `evidence/versions.txt` 一致。
- 代码修复后已重新构建前端、重生截图、重跑全矩阵；没有沿用首轮 36 项旧结论。
- `summary-total`、旧库不变量、校验顺序、矩阵默认分支、manifest 语义等首轮缺陷均有代码、测试或脚本改动；见 `FIXLOG.md`。
- `delivery.json` 的 `solution_text` 将在最终交接检查中回读字符数、禁词、`commit_sha`、workspace SHA 与链接；旧版本已作废。

## 4.8 经济动作 — 已核对

- 中标 10450 分（$104.50），escrow `funded`，截止 2027-01-01T03:55:06.318676Z，`hand_in_window_hours=72`，`max_rework_rounds=3`，`rework_count=0`，`delivery_channel=platform_only`。
- 未分享（25% 费）估算净额 `$78.38`；验收后 96 小时内到管理页分享可降至 10% 费，估算 `$94.05`。分享须在放款前完成。
- 尚未提交 solution，知识包窗口尚不成立；不自动提交知识包、不把免佣份额写成折扣。

## 4.9 结论与遗留

执行方自查通过；无已知阻塞。当前状态是 **`delivering`：第 2 轮审查缺陷已修复，等待下一轮独立审查**，不是“独立审查通过”。第 2 轮审查报告保持原样，未修改；下一轮审查由工作台执行。修复后未调用任何平台写接口、未推送远程 `main`。
