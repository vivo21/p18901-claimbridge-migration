# p18901 执行方八道闸门自查报告

> 状态：`delivering`，等待工作台独立审查，未提交 solution。  
> 旧库冻结 SHA-256：`466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b`。  
> 本文件是仓库内版本；含最终 commit 与公开链接校验的完整交接记录见工作台 `tasks/p18901/selfcheck.md`。

## 4.1 内容与规格

**结论：通过。**

- `TASK.md` 完整定义旧表结构、金额/时间格式、目标表约束、迁移幂等/增量/冲突/并发语义、全部 REST 契约、错误码、中文界面固定文案、`data-testid`、内部 AC 与范围。
- 内部 AC1–AC6 均能落到测试名或截图：见 `docs/AC-MAP.md` 与 `verifier/test_*.py`。
- 边界输入覆盖：空库/空列表、搜索走空、非法金额精度、零/负向调整明细、空待办时间、空备注驳回、超 500 字备注、重复幂等键、同键并发、不同键并发、预算恰好不足、预算竞争、非法页大小/排序/期间、冲突回滚、迁移后审批保留、重启前快照重放。
- 数据为虚构合成：`legacy/seed.py` 生成 12 笔申请/24 条明细/29 条事件/6 条预算；不含真实客户、生产数据、有效凭证或个人信息。
- 界面固定文案全部为中文；动作、状态、类别、操作人映射均写进 `TASK.md` 和实现；`verifier/test_ui_e2e.py` 对可见文案与交互状态做断言。对“ClaimBridge”品牌名与 `CB-2026-*` 单号保留原文。

## 4.2 交付物逐项对照

| 平台 AC 原文（问题 18901） | 交付物/证据 | 状态 |
|---|---|---|
| 1. 一道完整的「FastAPI + React·重构迁移」题：任务说明、初始 workspace、参考解、verifier 齐全 | `TASK.md`；`main` 初始骨架与可运行旧服务；`solution-ref`、`alt-ref`；`verifier/` | 有 |
| 2. 环境能独立启动并稳定复现 | `README.md` 安装/构建/启动；无外部服务；`scripts/run_branch_matrix.py` 逐分支实测；交接 `selfcheck.md` 含全新克隆复验 | 有 |
| 3. verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互 | 36 项测试：独立 HTTP + SQLite oracle + 真实 Edge E2E；`EVIDENCE.md`；分支矩阵；独立审查待工作台 | 有（独立复核待工作台审查 Agent） |
| 4. 不完整实现与规避测试不通过；不同正确实现均通过 | `main` 4P/32F；`solution-ref` 36/36；`alt-ref` 36/36；`evade-1` 2F/34P；`evade-2` 2F/34P；`evade-3` 1F/35P | 有 |
| 5. 附来源与授权说明 | `SOURCES.md`、`LICENSE`（MIT）、`THIRD_PARTY_NOTICES.md` | 有 |

反向核对：交付的 10 张截图、判分器、题面、两套实现与三条规避均指向上述 5 条平台 AC 或 `TASK.md` 内部 AC；没有超出任务范围的实拍、录音或外部账号素材。

## 4.3 证据覆盖

**结论：通过。**

- 主视图：`01-migration-pending.png`、`02-main-list.png`（1440 宽整页）与 390×844 `10-mobile-main.png`。
- AC 点名的状态：空态、待审批详情、驳回校验、驳回成功、通过成功、版本冲突恢复、预算不足。
- 可点开控件的展开/结束态：迁移按钮、查看按钮打开抽屉、关闭按钮、两种审批按钮、备注输入、冲突后刷新与成功 toast。
- `scripts/shoot.py` 每张截图均有 DOM 断言并把 `assertions`、`assertions_ok`、`tap_expect_ok`、真实 SHA-256 写入 `manifest.json`；脚本在生成后先检查 10 个 SHA-256 互异，再写盘：`wrote 10 screenshots, unique_sha256=10`。
- 10 张截图均已逐张目视检查。`03` 已从视口截图改为整页以完整显示空态；`08` 通过清理旧 toast 的实现修复，确保错误画面不残留上一笔成功提示。
- 视口截图/整页截图前调用 `window.scrollTo(0,0)`；抽屉错误状态显式把 `.drawer-body` 滚到底部；详情截图使用视口以保持遮罩固定位置。

## 4.4 测试有效性（反向验证）

**结论：通过。**

- 基线 `main`：`32 failed, 4 passed`；4 个通过项是冻结旧库/旧读 oracle、旧表无隐藏约束与许可证文件，这些是题目给定条件，不应由候选实现改变。
- 两套正确实现：`solution-ref` 和 `alt-ref` 均 `36 passed`。
- 规避矩阵：
  - `evade-1`：重复同键不重放，只让 `test_ac4_idempotent_replay...` 与 `test_ac4_concurrent_same_key...` 失败；
  - `evade-2`：增量快照覆盖旧行，只让 `test_ac2_incremental...` 与 `test_ac4_a_conflicting_snapshot...` 失败；
  - `evade-3`：冲突后不重新拉取详情，只让 `test_ac5_version_conflict...` 失败。
- 人工核过的字面期望值：`test_package.py` 1002 完整旧 JSON；`test_api_contract.py` 默认 ID 顺序、筛选总数与金额；`test_migration.py` 预算/金额字面值。
- 测试不共享实现的错误假设：期望值来自旧服务、旧库 SQL 枚举与手算字面值；兼容接口与旧服务输出做 JSON 相等比较，不调用参考实现生成期望。

## 4.5 真实输入验证

**结论：以本题范围内的固定合成旧库与双实现对照通过；未引入外部语料，属已知范围取舍。**

- 输入是冻结的 `legacy/claimbridge.db`（12 笔、24 明细、29 事件、6 预算，含负向调整与 0.10/0.20 元精度）。
- 独立 oracle：旧服务读接口 vs 目标兼容读接口；旧库 SQL 枚举 vs 目标库 SQL 枚举。
- 旧实现 vs 新实现差异量：无数据丢失（标题、人事、明细、事件、预算逐条相等）；旧系统无法满足的幂等、并发预算、乐观锁由 verifier 定向检出。
- 没有使用第三方公开语料，因为本题包为原创合成基准任务；后续如客户要求真实语料，需另附授权来源。

## 4.6 仓库与可访问性

**结论：提交前本地检查通过；公开仓库与匿名复验记录在交接文件（同一受审内容）。**

- 本地 `.gitignore` 排除 `.venv`、`node_modules`、`dist`、`var`、`__pycache__` 与日志；仓库无临时数据库、无密钥、无 token。
- `git status` 提交后干净；分支：`main`、`solution-ref`、`alt-ref`、`evade-1`、`evade-2`、`evade-3`、`review-p18901`。
- 公开仓库只推 `review-p18901` 与实现分支，不推 `main`；不调用 `/solution`、`/messages`、`/bid`、认领、放弃、取消或知识包 API。
- 全新空目录克隆与安装/构建/判分、`scripts/linkcheck.py` 与完整文件名清单校验在交接 `selfcheck.md` 中给出原始输出，避免在受审 commit 内追写结果造成循环 SHA。

## 4.7 自述一致性

**结论：通过。**

- `README.md` 写 36 项判分（31 非浏览器 + 5 真实浏览器），与 `EVIDENCE.md`、`evidence/branch-matrix.json` 的 36 passed/36 passed 一致。
- 版本号来自 `importlib.metadata`、Node/pnpm 命令与 Edge 文件版本，不靠记忆；见 `evidence/versions.txt`。
- `TASK.md` 固定旧库 SHA-256 与 `SOURCES.md`、`evidence/versions.txt` 一致。
- 截图在渲染后实际生成，manifest 中的 SHA-256 与文件实算一致；`scripts/shoot.py` 自检 SHA 互异。

## 4.8 经济动作

**结论：已核对并记录。**

- 平台任务：p18901（problem 18901），中标金额 10450 分 = 104.50 美元，托管 `escrow_status=funded`；交付截止 2027-01-01T03:55:06.318676Z，`hand_in_window_hours=72`，`max_rework_rounds=3`，`rework_count=0`，`delivery_channel=platform_only`（按 SOP §4.9 读为平台未开交付工作区，公开仓库是正规交付形态）。
- 未分享订单：按 25% 平台费估算净额 78.38 美元；验收后 96 小时内去管理页分享，费率降至 10%，估算净额 94.05 美元。金额为估算，实际以平台放款为准。
- 知识包：当前尚未提交 solution，窗口尚不成立；待提交后按 SOP §4.10 评估窗口/收益/素材，不自动提交，不将免佣份额写成折扣。
- 交付渠道与动作：本会话只准备公开分支与交接文件；没有调用任何改变平台订单状态的 API，没有推交付仓库 `main`。

## 4.9 交接与遗留

- 已完成范围：题包、旧库/旧服务、参考解、第二套正确解、三条规避、36 项判分器、10 张截图与 manifest、文档、来源授权。
- 待办：工作台独立审查 Agent 复核；随后由宿主/最终发布 Agent 按放行配置推送交付仓库 `main` 并提交 solution（本会话禁止执行）。
- 无阻塞；独立审查可能提出文档或测试建议，按审查意见修复后重跑 P4→P5→P6。
