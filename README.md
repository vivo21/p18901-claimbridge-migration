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
| `evidence/` | 实测版本、分支矩阵 JSON、15 张截图与 `manifest.json`（均来自真实运行） |
| `EVIDENCE.md` | 环境实测、原始输出、分支判分账与已知取舍 |
| `SELF-CHECK.md` | 执行方八道闸门自查报告 |
| `FIXLOG.md` | 独立审查第 1 轮缺陷 → 修改 → 测试证据对应 |
| `SOURCES.md` / `LICENSE` / `THIRD_PARTY_NOTICES.md` | 来源、合成数据声明、授权与第三方依赖 |

## 2. 分支模型

| 分支 | 内容 | 预期判分 |
|---|---|---|
| `main` / `review-p18901` | 审查/交付包：冻结旧库、完整旧服务、目标 FastAPI/React 骨架、题面、判分器、文档与证据；做题者使用独立的干净 workspace 仓库 | 基线：绝大多数判分失败，环境/旧库/文档检查通过 |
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
Node.js v24.22.3（执行 bundle 路径）/ v24.12.0（独立复核与最终矩阵）/ pnpm 11.28.5
React 18.3.1 / React DOM 18.3.1 / Vite 5.4.14 / TypeScript 5.7.2
Chromium 或 Microsoft Edge（E2E 使用无头浏览器）
```

Python 3.10–3.12、Node.js 20+ 是声明兼容范围；本轮实际在两个 Node 版本上完成全量判分：`v24.12.0`（`D:\Strata\node\node.exe`，最终分支矩阵）与 `v24.22.3`（执行 bundle 中的 Node）。需要 Python 的 `venv`、可用的 pnpm（或 npm）与 Chromium/Edge。判分器不依赖云服务、外部数据库或网络上的运行时资产。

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

脚本会调用 pnpm/npm 安装并构建前端，启动真实 FastAPI 子进程，用 httpx 与独立 SQLite oracle 核对迁移/接口/并发，再启动无头浏览器执行 9 条 E2E。`--skip-frontend-build` 复用已构建的 `frontend/dist`；`--browser` 指定 Chromium/Edge 可执行文件；`CLAIMBRIDGE_NODE` 与 `CLAIMBRIDGE_PNPM_SCRIPT` 可指向不在 PATH 中的 Node 与 pnpm 脚本。加载延迟、加载失败重试、迁移失败与错误码注入使用浏览器级网络延迟和 Playwright `page.route` 拦截，作用于 fetch、XHR 等传输实现，不依赖或替换 `window.fetch`。E2E 只依赖 TASK 明文定义的 `data-testid`、aria-label、固定文案和交互；测试不使用可选“重置筛选”按钮，不限定请求指纹长度或算法，不要求错误 `message` 的特定措辞，也不要求标题使用 `<h1>`。note 超过 500 字符的 422 接受 FastAPI 默认结构或统一错误对象；reject 空备注仍必须返回 `note_required`。

判分器共 46 项断言（37 项非浏览器 + 9 项真实浏览器 E2E；具体数字与原始输出见 `EVIDENCE.md`）：

- `verifier/test_package.py`：旧库冻结哈希、旧读契约黄金对象、来源与许可证文件、旧库无隐藏约束；
- `verifier/test_environment.py`：空库启动、表/外键、同源前端资源、API 路由边界；
- `verifier/test_migration.py`：保真、幂等、并发只导入一次、增量、冲突回滚、预算超限、非法金额、零合计/负合计/明细合计不一致/缺明细/无正数明细的原子拒绝；
- `verifier/test_api_contract.py`：筛选/搜索/排序/分页/汇总、详情、预算、旧读兼容逐条对照；
- `verifier/test_decisions.py`：幂等重放、同键并发、不同键并发、预算竞争、身份与输入错误、备注/请求体校验先于申请查询与版本/状态检查；
- `verifier/test_regression.py`：审批后同快照重放保留新状态、冲突不动新审批、失败请求无可见副作用；
- `verifier/test_ui_e2e.py`：迁移入口、筛选分页空态、详情、驳回校验、审批成功、版本冲突重载、预算不足、移动视口、加载文案、加载失败重试、迁移失败提示、全部固定错误码映射。

判分器不会导入候选人的 Python 模块：它只通过 HTTP 访问服务，并用独立 `sqlite3` 连接核对目标库事实；兼容接口同时与冻结旧服务的输出做 JSON 比较。期望值既有手算字面值，也有旧库独立枚举 oracle。

### 5.1 分支判分矩阵

```powershell
.\.venv\Scripts\python.exe scripts\run_branch_matrix.py
```

默认依次验证远程存在的 `review-p18901`、`solution-ref`、`alt-ref`、`evade-1`、`evade-2`、`evade-3`。本地 `main` 只是 `review-p18901` 的同一提交指针；如果调用时传入 `main`，脚本会映射为 `review-p18901`。脚本要求干净工作树，逐分支构建前端并执行同一 `verifier`，输出 JSON 到 `evidence/branch-matrix.json`，最后恢复原分支。`review-p18901` 是预期失败基线，`solution-ref` / `alt-ref` 预期通过，三条规避分支预期定向失败；脚本对非预期结果返回非零。

## 6. 初始数据

`legacy/claimbridge.db` 固定为 12 笔申请、24 条明细、29 条事件、6 条预算；SHA-256 为 `466b8e262f1234ffa6f1b9c41ba8412aaa3e5a2bbc4e08fe91ba6813b7ca782b`。所有人员、部门、事由与预算均为虚构合成数据，详见 `SOURCES.md`。

## 7. 范围与取舍

本题聚焦重构迁移、数据一致性、审批并发与前端工作台；登录、附件上传、真实支付、新建申请、多币种与消息通知不在范围内。身份用 `X-Actor`/`X-Role` 表示，以便在无外部账号的隔离环境稳定复现。迁移只做追加式导入；审批后若再导入内容变化的旧快照，按 `TASK.md` 的冲突保护规则返回 `migration_conflict`，不会用旧数据覆盖新审批。

## 8. 做题者初始 workspace（干净仓库）

做题者可见的干净初始 workspace 单独托管在 https://github.com/vivo21/p18901-claimbridge-workspace （唯一分支 `workspace`，commit `63f19d1574ba0e2458375c80d5901feac8bd7830`）。该仓库只含 `README.md`、去答案化的 `TASK.md`、`LICENSE`、`legacy/`、`backend/` 骨架与 `frontend/` 骨架；不含参考解、答案补丁、答案分支、verifier、证据、审查记录或本机路径；`TASK.md` 已删除不存在的 `scripts/` 条目。公开匿名克隆复验：旧服务 `/legacy/claims` 返回 12 笔，目标骨架 `/api/health` 返回 `{"status":"ok","schema_version":0}`，前端构建退出码 0。
