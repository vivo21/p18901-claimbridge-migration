# p18901 实测证据

> 状态：`delivering`。已完成执行方自查，等待工作台独立审查；未向平台提交 solution。  
> 固定旧库 SHA-256：`466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b`

## 1. 环境版本实测

命令（PowerShell，仓库根目录）：

```powershell
.\venv\Scripts\python.exe --version
.\venv\Scripts\python.exe -c "import importlib.metadata as m; names=['fastapi','starlette','pydantic','pydantic-core','SQLAlchemy','uvicorn','httpx','pytest','playwright']; print('\n'.join(f'{n}=={m.version(n)}' for n in names))"
node --version
pnpm --version
```

原始输出全文（同时存于 `evidence/versions.txt`）：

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
--- node --version
v24.22.3
--- pnpm --version
11.28.5
--- browser
159.0.4402.78
--- legacy db sha256
466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b
```

前端直接依赖实测：`react 18.3.1`、`react-dom 18.3.1`、`vite 5.4.14`、`@vitejs/plugin-react 4.3.4`、`typescript 5.7.2`、`@types/react 18.3.12`、`@types/react-dom 18.3.1`。浏览器为 `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`，文件版本 `159.0.4402.78`。

## 2. 参考解完整判分原始输出

在 `solution-ref` 上先执行前端构建，再运行一命令判分器。命令：

```powershell
.\venv\Scripts\python.exe verifier\run_verifier.py --skip-frontend-build
```

原始输出全文（退出码 0）：

```text
....................................                                     [100%]
36 passed in 46.60s
[verifier] browser: C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe
[verifier] run: D:\ClawHunt\deliverables\p18901-claimbridge-migration\.venv\Scripts\python.exe -m pytest -q verifier
```

该次运行覆盖 31 项非浏览器检查（旧库冻结、环境、迁移、兼容查询、审批/并发、回归）与 5 项真实浏览器 E2E（迁移入口、筛选分页空态、详情/驳回校验/通过、版本冲突恢复、移动视口）。

## 3. 分支判分账（反规避与多正确解）

命令（Node 与 pnpm 不在 PATH 时通过 `CLAIMBRIDGE_NODE`、`CLAIMBRIDGE_PNPM_SCRIPT` 指向真实文件）：

```powershell
.\venv\Scripts\python.exe scripts\run_branch_matrix.py
```

该命令在干净工作树上逐分支构建并运行 `python -m pytest -q --tb=no -rf verifier`，最终恢复原分支并写入 `evidence/branch-matrix.json`（退出码 0）。完整逐项失败清单见该 JSON；摘要如下：

| 分支 | 实测结果 | 定向失败用例 |
|---|---|---|
| `main`（初始骨架） | 32 failed, 4 passed | 除旧库/旧服务/许可证/旧表约束 4 项外的全部环境、迁移、接口、并发与 UI 检查 |
| `solution-ref`（SQLAlchemy 2 + 模块化 React） | **36 passed** | 无 |
| `alt-ref`（标准库 sqlite3 直连 SQL + 单文件 React） | **36 passed** | 无 |
| `evade-1`（写幂等键但不重放） | 2 failed, 34 passed | `test_ac4_idempotent_replay_conflicts_and_side_effect_free_failures`、`test_ac4_concurrent_same_key_retries_once_and_replays_identical_response` |
| `evade-2`（增量快照覆盖已有行） | 2 failed, 34 passed | `test_ac2_incremental_snapshot_adds_only_missing_rows_and_conflict_rolls_back`、`test_ac4_a_conflicting_snapshot_after_approval_rolls_back_without_touching_audit` |
| `evade-3`（版本冲突后抽屉不重载） | 1 failed, 35 passed | `test_ac5_version_conflict_shows_error_reloads_and_hides_actions` |

矩阵总耗时 337.81 秒；各分支构建均为 `ok`。这证明：

1. 不完整骨架无法靠空实现或旧服务冒充通过；
2. 两条实现路径（ORM + 分层组件 / 直连 SQL + 单文件组件）都通过同一公开契约；
3. 三条规避分别只命中其目标检查，没有把断言写成实现细节的镜像；
4. 移动端检查使用通用可滚动容器探测，未绑定 `.table-scroll` 之类的实现类名。

## 4. 期望值与 oracle

- **手算字面值**：`test_package.py` 手写旧服务 1002 的完整 JSON 期望；`test_api_contract.py` 手写默认排序 ID 列表、筛选总数与金额（全部 12 笔合计 `2330250` 分，待审批 6 笔合计 `1250250` 分，研发中心 2026-11 合计 `917000` 分等）；`test_migration.py` 手写 115000、128050、18000、197000、360000 等预算与金额。
- **独立枚举 oracle**：`test_migration.py` 用具名 SQL 从旧库逐表枚举、用 `Decimal` 独立计算分值，和目标库逐字段比对；`test_api_contract.py` 同时启动冻结旧服务与目标服务，对 12 笔详情、全部状态列表和分页输出做逐字段 JSON 相等断言。
- **反向验证**：`evade-1..3` 与 `main` 基线就是本题的缺陷注入/反规避矩阵，结果见上表；不需要对实现私有函数做白盒断言。
- **真实浏览器断言**：Playwright 对 `data-*`、可见文本、版本属性、按钮消失、toast 数量做 DOM 断言；截图脚本另对每张图做功能断言，并把结果写入 `evidence/screenshots/manifest.json`。

## 5. 截图与证据覆盖

命令：`.\venv\Scripts\python.exe scripts\shoot.py`。原始输出：`wrote 10 screenshots, unique_sha256=10`，退出码 0。

10 张截图与 SHA-256 清单见 `evidence/screenshots/manifest.json`；全部为真实 Edge 无头浏览器生成、逐张目视检查、10 个 SHA-256 互异。覆盖路径：

1. `01-migration-pending.png`：迁移前主视图和空态；
2. `02-main-list.png`：迁移后主列表、汇总卡、分页；
3. `03-filter-empty.png`：搜索无结果空态；
4. `04-detail-submitted.png`：详情抽屉、明细、轨迹；
5. `05-reject-validation.png`：驳回空意见内联校验；
6. `06-reject-success.png`：驳回成功与版本更新；
7. `07-approve-success.png`：通过成功与新事件；
8. `08-version-conflict.png`：外部审批后的版本冲突、错误提示、详情重载、审批区消失、无成功提示；
9. `09-budget-exceeded.png`：预算不足，申请仍可操作；
10. `10-mobile-main.png`：390×844 视口无页面横向溢出，列表在横向滚动容器内。

截图初版曾出现两处证据瑕疵并已修复：`03` 初始只截到空态上半部分，改为整页截图；`08` 曾残留上一笔“已通过”toast，修正实现后在新打开申请或开始审批时清理旧 toast，并重新生成截图和 DOM 断言。

## 6. 已知取舍与待独立审查事项

- 本题包为原创合成基准任务，未引用第三方真实语料/Excel/文档；因此没有“外部公开语料导入”这一层，改用两套独立正确实现、旧服务差异 oracle 和手算字面值交叉验证。这是范围选择，不是遗漏真实客户数据。
- 身份用 `X-Actor`/`X-Role` 模拟网关传入，未实现登录、密码或用户表；这是可隔离复现的刻意简化，TASK.md 已写明。
- 目标数据库使用 SQLite WAL + `BEGIN IMMEDIATE` 实现串行写事务，未引入 PostgreSQL；适合无外部服务的一键判分。若客户要求 PG，需要另立变更题包。
- `alt-ref` 与 `solution-ref` 共用公开契约和固定旧库，但目标后端不共享模块（一个使用 SQLAlchemy 2，一个只用标准库 `sqlite3`），前端一个为多组件、一个为单文件工作台。
- 内部 AC 与平台 AC 的完整映射见 `docs/AC-MAP.md`；`main` 是候选初始 workspace，不是参考解分支。
- 独立审查尚未发生；本文件不把“已自查”写成“已通过独立审查”。公开仓库链接校验、匿名克隆与全新目录复验结果记录在交接目录 `selfcheck.md`，不改变本提交的受审内容。
