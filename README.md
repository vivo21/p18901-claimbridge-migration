【18901 B5 重构迁移·FastAPI + React·专家】delivering / 2026-12-29

# ClaimBridge 报销审批台 · 基准题包

这是一个可独立构建、启动与判分的 FastAPI + React 重构迁移题：旧系统是单文件 FastAPI + SQLite，新系统要求保留旧数据与旧读契约，并实现幂等迁移、兼容查询、并发预算保护、审批幂等/乐观锁与中文 React 工作台。

## 1. 题包结构

| 路径 | 作用 |
|---|---|
| `TASK.md` | 候选人任务全文：数据模型、迁移语义、REST 契约、界面契约与内部 AC |
| `docs/AC-MAP.md` | 平台验收标准 → 题包证据、内部 AC → 测试映射 |
| `legacy/` | 冻结旧库 `claimbridge.db`、确定性生成脚本 `seed.py`、可独立运行的旧服务 `server.py` |
| `backend/` | 目标 FastAPI 服务；`main` 是初始骨架，参考解在 `solution-ref` |
| `frontend/` | 目标 React + TypeScript + Vite 工作台；`main` 是初始骨架 |
| `verifier/` | 独立 pytest + httpx + Playwright 判分器 |
| `scripts/` | 隔离启动辅助、分支判分矩阵 `run_branch_matrix.py`、截图生成 `shoot.py` |
| `evidence/` | 实测版本、分支矩阵 JSON、10 张截图与 `manifest.json`（均来自真实运行） |
| `EVIDENCE.md` | 环境实测、原始输出、分支判分账与已知取舍 |
| `SELF-CHECK.md` | 执行方八道闸门自查报告 |
| `SOURCES.md` / `LICENSE` / `THIRD_PARTY_NOTICES.md` | 来源、合成数据声明、授权与第三方依赖 |

## 2. 分支模型

| 分支 | 内容 | 预期判分 |
|---|---|---|
| `main` / `review-p18901` | 初始 workspace：冻结旧库、完整旧服务、目标 FastAPI/React 骨架、完整题面与判分器 | 基线：绝大多数判分失败，环境/旧库/文档检查通过 |
| `solution-ref` | 参考解：SQLAlchemy 2 + 显式写事务 + 模块化 React 组件 | 全部通过 |
| `alt-ref` | 第二套正确解：标准库 `sqlite3` 直连 SQL + 单文件 React 工作台 | 全部通过 |
| `evade-1` | 定向缺陷：缺少幂等重放，成功写入后同键重试被当作状态冲突 | AC4 幂等/并发用例失败 |
| `evade-2` | 定向缺陷：增量快照覆盖已有行而不是报告 `migration_conflict` | AC2/AC4 迁移冲突与回归用例失败 |
| `evade-3` | 定向缺陷：前端收到 `version_conflict` 不重新拉取详情 | AC5 版本冲突交互用例失败 |

冻结期间只推送 `review-p18901` 与可在公开分支上审查的实现分支，不推送交付仓库 `main`，也不向平台提交 solution。

## 3. 环境要求

本机实测版本：

```text
Python 3.10.11
FastAPI 0.115.14 / Uvicorn 0.35.0 / SQLAlchemy 2.0.41 / Pydantic 2.11.7
pytest 8.4.1 / HTTPX 0.28.1 / Playwright(Python) 1.51.0
Node.js 24.22.3 / pnpm 11.28.5
React 18.3.1 / React DOM 18.3.1 / Vite 5.4.14 / TypeScript 5.7.2
Chromium 或 Microsoft Edge（E2E 使用无头浏览器）
```

Python 3.10–3.12、Node.js 20+ 均可运行；需要 Python 的 `venv`、可用的 pnpm（或 npm）与 Chromium/Edge。判分器不依赖云服务、外部数据库或网络上的运行时资产。

## 4. 安装、构建与启动

以下命令在仓库根目录执行（Windows PowerShell 示例，Linux/macOS 只需把 `.venv\Scripts\` 换为 `.venv/bin/`）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r verifier\requirements.txt

Set-Location frontend
pnpm install --frozen-lockfile
pnpm run build
Set-Location ..
```

启动目标服务（空库会自动建表）：

```powershell
$env:CLAIMBRIDGE_DB = "$((Get-Location).Path)\var\claimbridge.sqlite3"
$env:CLAIMBRIDGE_LEGACY_DB = "$((Get-Location).Path)\legacy\claimbridge.db"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000/`，在页面顶部点击「导入旧库数据」；或在服务运行时运行判分器（其会自行创建隔离临时库）。旧服务可单独检查：

```powershell
.\.venv\Scripts\python.exe -m uvicorn legacy.server:app --host 127.0.0.1 --port 8001
```

`frontend/dist/` 与 `node_modules/` 不提交；必须先构建前端，FastAPI 才能在同源提供工作台。未构建时访问 `/` 返回 503，不会回退到 API 路由。

## 5. 判分器

```powershell
.\.venv\Scripts\python.exe verifier\run_verifier.py
```

脚本会调用 pnpm/npm 安装并构建前端，启动真实 FastAPI 子进程，用 httpx 与独立 SQLite oracle 核对迁移/接口/并发，再启动无头浏览器执行 5 条 E2E。`--skip-frontend-build` 复用已构建的 `frontend/dist`；`--browser` 指定 Chromium/Edge 可执行文件；`CLAIMBRIDGE_NODE` 与 `CLAIMBRIDGE_PNPM_SCRIPT` 可指向不在 PATH 中的 Node 与 pnpm 脚本。

判分器共 36 项断言（31 项非浏览器 + 5 项真实浏览器 E2E；具体数字与原始输出见 `EVIDENCE.md`）：

- `verifier/test_package.py`：旧库冻结哈希、旧读契约黄金对象、来源与许可证文件、旧库无隐藏约束；
- `verifier/test_environment.py`：空库启动、表/外键、同源前端资源、API 路由边界；
- `verifier/test_migration.py`：保真、幂等、并发只导入一次、增量、冲突回滚、预算超限、非法金额；
- `verifier/test_api_contract.py`：筛选/搜索/排序/分页/汇总、详情、预算、旧读兼容逐条对照；
- `verifier/test_decisions.py`：幂等重放、同键并发、不同键并发、预算竞争、身份与输入错误；
- `verifier/test_regression.py`：审批后同快照重放保留新状态、冲突不动新审批、失败请求无可见副作用；
- `verifier/test_ui_e2e.py`：迁移入口、筛选分页空态、详情、驳回校验、审批成功、版本冲突重载、预算不足、移动视口。

判分器不会导入候选人的 Python 模块：它只通过 HTTP 访问服务，并用独立 `sqlite3` 连接核对目标库事实；兼容接口同时与冻结旧服务的输出做 JSON 比较。期望值既有手算字面值，也有旧库独立枚举 oracle。

## 6. 初始数据

`legacy/claimbridge.db` 固定为 12 笔申请、24 条明细、29 条事件、6 条预算；SHA-256 为 `466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b`。所有人员、部门、事由与预算均为虚构合成数据，详见 `SOURCES.md`。

## 7. 范围与取舍

本题聚焦重构迁移、数据一致性、审批并发与前端工作台；登录、附件上传、真实支付、新建申请、多币种与消息通知不在范围内。身份用 `X-Actor`/`X-Role` 表示，以便在无外部账号的隔离环境稳定复现。迁移只做追加式导入；审批后若再导入内容变化的旧快照，按 `TASK.md` 的冲突保护规则返回 `migration_conflict`，不会用旧数据覆盖新审批。
