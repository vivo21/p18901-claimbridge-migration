# p18901 AC → 测试映射（先写表，后写代码）

## 平台验收标准（问题 18901 原文）

| 平台 AC | 题包内对应的可验收证据 | 对应测试 / 文件 |
|---|---|---|
| 1. 一道完整的「FastAPI + React·重构迁移」题：任务说明、初始 workspace、参考解、verifier 齐全 | `TASK.md` 定义背景、数据/接口/界面契约与内部 AC；`main` 为可运行的 legacy 初始 workspace；`solution-ref` 与 `alt-ref` 为两套完整正确解；`evade-1..3` 为定向缺陷实现；`verifier/` 可在隔离数据库上直接判分 | `verifier/test_package.py`、`verifier/run_verifier.py`、`README.md` |
| 2. 环境能独立启动并稳定复现 | Python 依赖锁定、前端版本锁定、无外部服务；启动只依赖仓库内 legacy SQLite 与目标 SQLite；所有时间/数据固定，数据库路径可隔离；公开仓库匿名克隆后安装/构建/判分通过 | `verifier/test_environment.py`、`scripts/run_branch_matrix.py`、`evidence/versions.txt`、`EVIDENCE.md` |
| 3. verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互 | 46 项判分器不导入参考实现，经 HTTP 与独立 SQLite oracle 核对；覆盖迁移不变量、兼容读、查询、并发预算、幂等、版本冲突、备注校验顺序、前端加载/错误/重试/交互与回归；note 超长 422 接受 FastAPI 默认结构或统一错误对象；真实浏览器 9 条 E2E | `verifier/test_migration.py`、`test_api_contract.py`、`test_decisions.py`、`test_ui_e2e.py`、`test_regression.py`、`EVIDENCE.md` |
| 4. 不完整实现与规避测试不通过；不同正确实现均通过 | `review-p18901` 基线 4P/42F；`evade-1`（幂等/并发缺陷）2F/44P、`evade-2`（迁移保真/冲突缺陷）2F/44P、`evade-3`（前端版本冲突恢复缺陷）1F/45P；`solution-ref` 与 `alt-ref` 各 46/46 | `EVIDENCE.md` 分支判分账、`evidence/branch-matrix.json`、`scripts/run_branch_matrix.py` |
| 5. 附来源与授权说明 | 原创代码/文档/合成数据声明、无真实个人或生产数据、第三方依赖版本与许可证清单 | `SOURCES.md`、`THIRD_PARTY_NOTICES.md`、`LICENSE` |

## 题包内部 AC（`TASK.md` 的验收标准）

| 内部 AC | 验收点 | 测试名 / 证据 |
|---|---|---|
| AC1 | legacy 初始服务可启动，旧库数据可读；目标服务 health 与空库可启动 | `test_package.py::test_ac1_*`、`test_environment.py::test_ac1_*` |
| AC2 | 迁移保真、金额精确、可重复、并发只导入一次、增量只导入缺失行、冲突/无效快照原子回滚；零合计、负合计、明细合计不一致、缺明细、无正数明细均 422 且无写入 | `test_migration.py::test_ac2_*`（含 `test_ac2_legacy_totals_and_line_invariants_reject_without_writes`）、`test_regression.py`（重放与冲突回滚） |
| AC3 | 列表筛选/搜索/排序/分页/全量汇总、详情行与事件有序、旧读契约与 legacy 输出一致 | `test_api_contract.py::test_ac3_*`、`test_regression.py::test_ac3_*` |
| AC4 | 审批/驳回状态机、角色校验、幂等重放与冲突、乐观锁、并发预算不超支、事件与预算原子一致；备注/请求体校验先于申请查询与版本/状态检查 | `test_decisions.py::test_ac4_*`（含 `test_ac4_body_validation_precedes_claim_lookup_and_version_state_checks`）、`test_regression.py::test_ac4_*` |
| AC5 | 中文 React 工作台：迁移入口、筛选、加载态、加载失败重试、迁移失败、空态、分页、详情抽屉、驳回校验、成功反馈、版本冲突重载、预算不足提示、全部固定错误码映射 | `test_ui_e2e.py::test_ac5_*`（加载/失败注入使用 CDP 与 `page.route`，不绑定 fetch/XHR；筛选复位与标题断言只依赖 TASK 明文交互与文案）、`evidence/screenshots/manifest.json`（15 张图、DOM 实测断言） |
| AC6 | 独立克隆可构建/启动/判分，README 数字与实测一致，来源与许可证齐全 | `test_package.py::test_ac6_package_documents_and_license_are_present`、`EVIDENCE.md`、`SOURCES.md`、`THIRD_PARTY_NOTICES.md` |

> 设计原则：平台 AC 是题包的“交付物清单”，内部 AC 是题面给做题者的“合格线”。两者都在交付正文逐条点名。当前为第 2 轮独立审查缺陷修复后的版本，修订记录见 `FIXLOG.md`。
