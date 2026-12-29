# ClaimBridge 报销审批台 · FastAPI + React 重构迁移

> 难度：专家。建议用时：6–10 小时。本题为完整基准题包的一部分；`main` 是候选人拿到的初始 workspace，`solution-ref` 是参考解，`alt-ref` 是不同架构的第二套正确解，`evade-1..3` 是用于检验判分器的规避实现。

## 1. 背景与交付目标

ClaimBridge 是一个小型费用报销审批系统。现有系统是单文件 FastAPI + SQLite + 静态页：数据表没有外键与约束，金额以文本保存，审批写入没有事务保护，既没有幂等键也没有乐观锁，前端只能看第一页。财务团队已经确认新的业务规则，需要在不丢任何历史数据的前提下完成迁移，并把审批台重做成便于日常使用的 React 工作台。

你需要完成三件事：

1. **数据迁移**：把旧库的申请、明细、事件、部门预算原样迁入分层的新库，保留原 ID、单号、金额、文本、时间与全部事件；重复执行、增量快照、并发执行和坏快照都必须有确定结果。
2. **服务重构**：用 FastAPI 提供版本化新 API、旧客户仍会读取的兼容读接口，以及带幂等、乐观锁与并发预算保护的审批流。
3. **前端重做**：用 React 实现中文审批工作台，覆盖迁移入口、筛选分页、详情抽屉、审批/驳回、错误反馈与冲突后的重新加载。

## 2. 初始 workspace

`main` 分支包含：

- `legacy/claimbridge.db`：固定的合成旧库，包含 12 笔报销申请、跨 2 个费用期间、4 个部门、6 个部门预算，覆盖草稿、待审批、已通过、已驳回、已支付五种状态，含负向调整明细、空值时间、中文长文本与 0.10/0.20 元级精度。
- `legacy/seed.py`：确定性生成旧库的脚本，供审计数据来源；不得用它覆盖已入库的 `legacy/claimbridge.db`。
- `legacy/server.py`：可独立运行的旧服务，提供只读旧契约与一个无事务的旧审批写入接口。旧服务的读输出是兼容接口的黄金参照。
- `backend/`：目标 FastAPI 服务的初始骨架，目前只有健康检查和一个未实现提示。
- `frontend/`：目标 React 工作台的初始骨架，目前只有静态标题。
- `verifier/`：独立判分器与固定期望值。
- `scripts/`：隔离启动、构建前端、生成截图的脚本。

初始环境：

```text
Python 3.10.11（判分器实测版本）
FastAPI 0.115.14 / Uvicorn 0.35.0 / SQLAlchemy 2.0.41
React 18.3.1 / Vite 5.4.14 / TypeScript 5.7.2
SQLite 3（Python 标准库内置）
```

运行约定：

- 目标 ASGI 入口是 `backend.app.main:app`，从仓库根目录以 `app-dir=backend` 启动。
- 目标数据库路径由环境变量 `CLAIMBRIDGE_DB` 指定；默认 `var/claimbridge.sqlite3`。目标库文件或表不存在时，应用启动必须自动创建完整表结构，不得要求手工建表。
- 旧库路径由环境变量 `CLAIMBRIDGE_LEGACY_DB` 指定；默认 `legacy/claimbridge.db`。
- 前端源码在 `frontend/`，构建产物输出到 `frontend/dist/`。目标 FastAPI 在 `frontend/dist/index.html` 存在时把 `GET /` 与静态资源挂到同源，使一个端口即可打开工作台；产物不存在时 `GET /` 返回 503，不返回 500。
- 所有时间按 UTC 处理。旧库时间没有时区，按 UTC 解释；新库与 API 时间使用 `YYYY-MM-DDTHH:MM:SSZ`，精确到秒。旧读契约使用 `YYYY-MM-DD HH:MM:SS`。
- 金额在旧库是两位小数的十进制文本，在新库与 API 一律是整数分，不使用浮点数做金额运算。

## 3. 旧库结构

SQLite 表名与列名固定如下（旧库没有外键、检查约束与唯一索引；不能依赖它们）：

| 表 | 列 |
|---|---|
| `claims` | `id INTEGER PRIMARY KEY`, `claim_no TEXT`, `employee TEXT`, `department TEXT`, `purpose TEXT`, `status TEXT`, `currency TEXT`, `amount_text TEXT`, `budget_period TEXT`, `version INTEGER`, `created_at TEXT`, `submitted_at TEXT NULL`, `decided_at TEXT NULL`, `paid_at TEXT NULL` |
| `claim_lines` | `id INTEGER PRIMARY KEY`, `claim_id INTEGER`, `category TEXT`, `description TEXT`, `amount_text TEXT` |
| `claim_events` | `id INTEGER PRIMARY KEY`, `claim_id INTEGER`, `action TEXT`, `actor TEXT`, `note TEXT`, `created_at TEXT` |
| `budgets` | `id INTEGER PRIMARY KEY`, `department TEXT`, `period TEXT`, `limit_text TEXT` |

旧库取值：

- `claims.status` ∈ `DRAFT`、`SUBMITTED`、`APPROVED`、`REJECTED`、`PAID`。
- `claims.currency` 固定为 `CNY`；`budget_period` 是 `YYYY-MM`。
- 行项目 `category` ∈ `transport`、`meal`、`lodging`、`office`、`other`、`adjustment`。
- 事件 `action` ∈ `created`、`submitted`、`approved`、`rejected`、`paid`。
- 所有金额文本符合 `^-?[0-9]+\.[0-9]{2}$`；每行金额不得为 0；每笔申请至少一行，至少有一行正数，合计必须大于 0，且等于 `claims.amount_text`。
- `claims.amount_text` 必须与行项目逐分相加的结果一致；`submitted_at`、`decided_at`、`paid_at` 可为空，但非空时必须能按 `%Y-%m-%d %H:%M:%S` 解析。

旧服务契约：

- `GET /legacy/claims?status=&limit=&offset=`：`status` 可为空或大写旧状态；`limit` 默认 25、范围 1..100；`offset` ≥ 0；按 `id` 升序。
- 返回 `{"items": [旧申请对象], "pagination": {"limit": 整数, "offset": 整数, "total": 整数}}`。
- 旧申请对象字段固定：`id`、`claim_no`、`employee`、`department`、`purpose`、`status`（大写旧状态）、`currency`、`amount`（两位小数字符串）、`budget_period`、`version`、`created_at`、`submitted_at`、`decided_at`、`paid_at`、`lines`、`events`。
- `lines` 按 `id` 升序，字段固定：`id`、`category`、`description`、`amount`（两位小数字符串）。
- `events` 按 `id` 升序，字段固定：`id`、`action`、`actor`、`note`、`at`（`YYYY-MM-DD HH:MM:SS`）。
- `GET /legacy/claims/{id}` 直接返回一个旧申请对象；不存在时返回旧格式 `{"detail":"Claim not found"}` 与 404。

## 4. 目标数据库

目标库必须是可独立用 SQLite 打开的文件，至少包含以下规范化表。列名与语义是判分契约；额外列、索引、触发器允许存在。

| 表 | 必需列与约束 |
|---|---|
| `claims` | `id INTEGER PRIMARY KEY`, `claim_no TEXT NOT NULL UNIQUE`, `employee_name TEXT NOT NULL`, `department TEXT NOT NULL`, `purpose TEXT NOT NULL`, `status TEXT NOT NULL`, `currency TEXT NOT NULL`, `total_cents INTEGER NOT NULL`, `period TEXT NOT NULL`, `version INTEGER NOT NULL`, `created_at TEXT NOT NULL`, `submitted_at TEXT NULL`, `decided_at TEXT NULL`, `paid_at TEXT NULL`, `updated_at TEXT NOT NULL` |
| `claim_lines` | `id INTEGER PRIMARY KEY`, `claim_id INTEGER NOT NULL REFERENCES claims(id)`, `category TEXT NOT NULL`, `description TEXT NOT NULL`, `amount_cents INTEGER NOT NULL` |
| `claim_events` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `claim_id INTEGER NOT NULL REFERENCES claims(id)`, `action TEXT NOT NULL`, `actor TEXT NOT NULL`, `note TEXT NOT NULL`, `created_at TEXT NOT NULL` |
| `budgets` | `id INTEGER PRIMARY KEY`, `department TEXT NOT NULL`, `period TEXT NOT NULL`, `limit_cents INTEGER NOT NULL`, `committed_cents INTEGER NOT NULL`, `UNIQUE(department, period)` |
| `idempotency_records` | `key TEXT PRIMARY KEY`, `claim_id INTEGER NOT NULL`, `request_fingerprint TEXT NOT NULL`, `status_code INTEGER NOT NULL`, `response_json TEXT NOT NULL`, `created_at TEXT NOT NULL` |
| `migration_runs` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `source_sha256 TEXT NOT NULL UNIQUE`, `source_path TEXT NOT NULL`, `imported_claims INTEGER NOT NULL`, `imported_lines INTEGER NOT NULL`, `imported_events INTEGER NOT NULL`, `imported_budgets INTEGER NOT NULL`, `applied_at TEXT NOT NULL` |

目标状态值统一为小写：`draft`、`submitted`、`approved`、`rejected`、`paid`。连接必须启用 `PRAGMA foreign_keys=ON`，任何已提交数据都要通过 `PRAGMA foreign_key_check`。

迁移字段映射：

- `claims.employee` → `employee_name`；`claims.budget_period` → `period`；`amount_text` 按行项目求和后写 `total_cents`；状态映射为小写。
- 时间从旧库的无时区格式转成目标 UTC 带 `Z` 格式；`updated_at` 取该申请 `created_at`、`submitted_at`、`decided_at`、`paid_at` 中最晚的非空值（相同即取该值）。
- `claim_events` 保留原 ID；`claim_lines` 保留原 ID；`budgets.id` 保留原 ID；`budgets.committed_cents` 初始化为该部门该期间所有 `approved`/`paid` 申请 `total_cents` 之和。
- 新审批产生的事件从当前最大事件 ID 之后递增；新审批的 `updated_at` 与 `decided_at` 取当前 UTC 秒。

## 5. 迁移接口与确定语义

### 5.1 `POST /api/admin/migrations/legacy`

每次调用都重新读取 `CLAIMBRIDGE_LEGACY_DB` 指向的文件并计算其 SHA-256。

- 成功（首次或新快照）：200，返回

```json
{
  "migration_id": 1,
  "source_sha256": "64位小写十六进制",
  "already_applied": false,
  "imported": {"claims": 12, "lines": 24, "events": 29, "budgets": 6},
  "total": {"claims": 12, "lines": 24, "events": 29, "budgets": 6}
}
```

- 同一 SHA-256 再次调用：200，`already_applied` 为 `true`，`migration_id`、`imported` 与该次运行记录一致，`total` 为当前总数；不得新增或修改业务行。
- 新文件指纹：按主键只插入目标库缺失的 `claims`、`claim_lines`、`claim_events`、`budgets`；快照中没有的旧行保留，不执行删除。已有同主键行必须逐字段与快照规范化结果一致，否则整个事务回滚并返回 409 `migration_conflict`。
- 审批一旦发生，同一旧快照的重放必须保留新状态、新事件、幂等记录与已提交预算；若之后又导入一个内容发生变化的新快照，而其中已有主键行与目标库中被审批更新后的行不同，按上一条规则返回 409 `migration_conflict` 并整体回滚，保护新审批不被旧数据覆盖。
- 同一快照里可能同时含新增预算行与新增已通过/已支付申请。新增预算的 `committed_cents` 为快照中该预算下新增的 `approved`/`paid` 申请之和；已有预算只把本次新增的 `approved`/`paid` 金额累加进 `committed_cents`。
- 任何新快照在应用后必须满足每笔申请有匹配的 `(department, period)` 预算，且每个预算的 `committed_cents <= limit_cents`；不满足则 422 `migration_invalid`，整个事务回滚。
- 校验失败：422 `migration_invalid`，`details` 含 `entity`、`id`（或可定位的键）与 `reason`；不得写入任何业务行或迁移运行记录。
- 并发调用：同一时刻多个请求只能让一个请求写入业务行与该快照的运行记录；其余请求要么返回同次运行的回放（`already_applied: true`），要么在新快照场景下等待后按同一串行结果处理。最终不得重复行、不得出现两个相同 `source_sha256` 的运行记录。
- 所有业务写入、幂等记录与迁移运行记录必须在同一事务边界内；失败时不得留下部分结果。

### 5.2 `GET /api/admin/migrations/legacy`

返回 `{"applied": 布尔, "migration_id": 整数或 null, "source_sha256": 字符串或 null, "applied_at": 字符串或 null, "total": {"claims": 整数, "lines": 整数, "events": 整数, "budgets": 整数}}`。`migration_id`/`source_sha256`/`applied_at` 取最近一次成功运行记录；无记录时 `applied=false`，其余可为空。`total` 始终为当前目标库计数。

## 6. 新 REST API

所有新 API 使用 JSON；时间字段是 UTC 带 `Z`；金额字段是整数分。业务错误统一为：

```json
{"error": {"code": "错误码", "message": "中文说明", "details": {}}}
```

`details` 可为空对象。FastAPI 参数校验失败的 422 允许使用其默认结构；下文点名要求错误码的场景必须返回统一业务错误对象。

### 6.1 健康检查

`GET /api/health` → 200 `{"status":"ok","schema_version":2}`。

### 6.2 申请列表

`GET /api/claims` 查询参数：

- `status`：可选，仅 `draft/submitted/approved/rejected/paid`。
- `department`：可选，精确匹配。
- `period`：可选，`YYYY-MM`。
- `q`：可选，先去首尾空白；空串等于不过滤；非空时对 `claim_no`、`employee_name`、`purpose` 做不区分大小写的子串匹配。
- `sort`：`submitted_at_desc`（默认）、`submitted_at_asc`、`total_cents_desc`、`total_cents_asc`。
- `page`：从 1 开始，默认 1；`page_size`：1..100，默认 20。

返回：

```json
{
  "items": [申请摘要],
  "total": 12,
  "page": 1,
  "page_size": 20,
  "pages": 1,
  "summary": {"count": 12, "total_cents": 999999}
}
```

- `total` 与 `summary` 都是**全部匹配当前筛选条件**的申请，不是当前页；`summary.count == total`，`summary.total_cents` 为匹配申请 `total_cents` 之和；`pages = ceil(total / page_size)`，`total=0` 时为 0。
- 排序：时间排序把 `submitted_at` 为 null 的申请放最后，其次按该时间与升/降序，最后按 `id` 升序；金额排序按 `total_cents` 升/降，最后按 `id` 升序。空筛选结果返回 200。
- 申请摘要包含：`id`、`claim_no`、`employee_name`、`department`、`purpose`、`status`、`currency`、`total_cents`、`period`、`version`、`created_at`、`submitted_at`、`decided_at`、`paid_at`、`updated_at`；不含 `lines`/`events`。
- 非法状态、期间、排序、页码或页大小返回 422。

### 6.3 申请详情

`GET /api/claims/{id}` → 200 申请详情：在摘要基础上增加：

- `lines`：按 `id` 升序的 `{id, claim_id, category, description, amount_cents}`。
- `events`：按 `id` 升序的 `{id, claim_id, action, actor, note, created_at}`。

不存在返回 404 `not_found`。

### 6.4 预算

`GET /api/budgets?period=YYYY-MM`（`period` 可选）→ 200：

```json
{
  "items": [
    {"id": 1, "department": "产品设计", "period": "2026-10", "limit_cents": 500000, "committed_cents": 115000, "available_cents": 385000}
  ],
  "periods": ["2026-10", "2026-11"]
}
```

- `periods` 始终是库内所有预算期间去重升序，不受 `period` 过滤影响。
- `items` 按 `period` 升序、`department` 升序；`available_cents = limit_cents - committed_cents`。
- 非法 `period` 返回 422。没有匹配项返回空 `items`。

### 6.5 审批与驳回

`POST /api/claims/{id}/decision`

请求头：

- `X-Actor`：1..64 个字符，字符集 `[A-Za-z0-9._:-]`；缺失或非法返回 401 `actor_required`。
- `X-Role`：必须是 `approver` 或 `finance`；缺失返回 401 `actor_required`，其他值返回 403 `forbidden`。
- `Idempotency-Key`：8..80 个字符，字符集 `[A-Za-z0-9._:-]`；缺失或非法返回 422 `validation_error`。

请求体：

```json
{"action": "approve", "note": "票据齐全，同意报销", "expected_version": 2}
```

- `action` 只能是 `approve` 或 `reject`；`expected_version` 是 ≥1 的整数；`note` 可省略，字符串最多 500 个字符（先去除首尾空白再计长度与存储）；`reject` 的最终 `note` 必须非空，否则 422 `note_required`。

在一个写事务内依次执行：

1. 校验身份、请求头与请求体。
2. 申请不存在 → 404 `not_found`。
3. 计算请求指纹：`claim_id`、`action`、规范化 `note`、`expected_version`、`X-Actor` 的规范化 JSON。若 `Idempotency-Key` 已有记录：指纹相同则原样重放已保存的 `status_code` 与 `response_json`（不再检查版本/预算、不再写业务行）；指纹不同则 409 `idempotency_conflict`。
4. 仅成功审批/驳回才写入幂等记录；上述业务失败不占用键。
5. `expected_version` 必须等于当前 `version`，否则 409 `version_conflict`，`details.current_version` 为当前版本。
6. 申请状态必须为 `submitted`，否则 409 `invalid_transition`，`details.current_status` 为当前状态。
7. `reject` 的备注校验在成功记录前完成；`approve` 检查申请对应部门与期间的预算是否存在，缺预算 → 409 `budget_missing`。
8. `approve` 时若 `committed_cents + total_cents > limit_cents` → 409 `budget_exceeded`，`details` 含 `available_cents` 与 `required_cents`；拒绝（`reject`）不影响预算。
9. 成功时同一事务完成：状态改为 `approved`/`rejected`；`version += 1`；`decided_at` 与 `updated_at` 为当前 UTC 秒；`approve` 把申请金额加到预算 `committed_cents`；追加事件 `action=approved`/`rejected`、`actor=X-Actor`、`note=规范化备注`、`created_at=decided_at`；写入幂等记录。
10. 返回 200 `{"claim": 申请详情}`。

并发要求：

- 两个不同幂等键同时审批同一笔申请：只有一个成功，另一个必须得到 `version_conflict`（提交时携带旧版本）或 `invalid_transition`（提交时携带当前版本），不得重复扣预算或重复追加事件。
- 同一幂等键、同一请求体并发重试：每个请求都得到 200 且是同一个成功响应；只产生一次状态变化、一次预算扣减与一条事件。
- 两个不同申请竞争同一部门同一期间预算：两个请求可以都成功仅当两笔合计不超过上限；否则最多成功一笔，其余得到 `budget_exceeded` 或版本/状态冲突；已提交的预算变化必须与申请审批结果一致。
- SQLite 写锁需覆盖“幂等记录检查 → 状态/版本/预算检查 → 全部写入与提交”，使用可串行的写事务；不得只在进程内加锁来欺骗多连接并发。

### 6.6 旧读兼容接口

目标服务必须继续提供 `GET /legacy/claims` 与 `GET /legacy/claims/{id}`，参数、字段名、大写状态、金额字符串、时间格式、排序与嵌套结构都与第 3 节旧读契约一致，但数据来自已迁移的目标库：

- 对固定旧库完成迁移后、未做新审批时，每个申请的兼容输出必须与 `legacy/server.py` 对同一旧库的输出逐字段 JSON 相等（列表 JSON 对象相等，不要求文件字节相等）。
- 旧接口只读；新审批后，兼容视图反映当前状态、版本与事件。新事件在旧视图里用 `action=approved/rejected`，时间转回无时区格式。

## 7. React 工作台契约

固定文案全部使用中文（公司名、单号、人员 ID 与数据文本除外）：

- 页面主标题 `ClaimBridge 报销审批台`。
- 迁移状态区 `data-testid="migration-status"`：未导入时文本 `尚未导入旧库数据`，按钮 `data-testid="migrate-button"` 文本 `导入旧库数据`；成功导入后状态文本 `旧库数据已导入`，按钮消失。
- 筛选控件：搜索框 `aria-label="搜索申请"`，默认提示 `搜索单号、申请人或事由`；三个 `<select>` 的 `aria-label` 分别为 `状态`、`部门`、`费用期间`，首项分别是 `全部状态`、`全部部门`、`全部期间`。状态下拉选项文本：`草稿`、`待审批`、`已通过`、`已驳回`、`已支付`；部门与期间选项来自 `/api/budgets`。
- 汇总卡：`data-testid="summary-count"` 文本 `共 {total} 笔`；`data-testid="summary-total"` 文本 `合计 ¥{千分位两位小数}`。金额格式固定为 `¥1,280.50`，负数加 `-` 前缀。
- 表格：每行 `data-testid="claim-row"` 且带 `data-claim-id`；列为 `单号`、`申请人`、`部门`、`事由`、`金额`、`状态`、`提交时间`、`操作`。每行末尾有 `data-testid="view-claim"`、`aria-label="查看 {claim_no}"` 的按钮，文本 `查看`。状态文案与下拉一致；时间显示 `YYYY-MM-DD HH:mm`；空值显示 `—`。
- 分页：`data-testid="page-prev"` 文本 `上一页`，`data-testid="page-next"` 文本 `下一页`，`data-testid="page-indicator"` 文本 `第 {page} / {pages} 页`（无结果时为 `第 0 / 0 页`）。工作台固定使用 `page_size=10`，筛选变化重置到第 1 页。
- 初始加载中文案 `正在加载申请…`；空结果是 `没有符合条件的申请`；请求失败显示 `加载失败，请重试` 与文本 `重试` 的按钮。
- 点击查看按钮打开详情抽屉：`data-testid="claim-drawer"`，`role="dialog"`，`aria-label="申请详情"`，并带 `data-version="{claim.version}"`。抽屉显示单号、申请人、部门、事由、状态（`data-testid="drawer-status"`，中文状态）、总额、明细表与事件时间线（每条事件 `data-testid="event-row"`，包含中文动作、操作人、备注、时间）。明细行 `data-testid="line-row"`，类别显示中文映射：`transport=交通`、`meal=餐饮`、`lodging=住宿`、`office=办公`、`other=其他`、`adjustment=调整`。事件动作映射：`created=创建`、`submitted=提交`、`approved=通过`、`rejected=驳回`、`paid=支付`。操作人 `workbench.approver` 显示为 `顾岚`，其余操作人原样显示。
- 抽屉关闭按钮 `aria-label="关闭详情"`，文本 `关闭`。
- 仅 `submitted` 状态显示审批区：`textarea` 的 `aria-label="审批意见"`；按钮 `data-testid="approve-button"` 文本 `通过`，`data-testid="reject-button"` 文本 `驳回`。提交时禁用按钮，按钮文本可变为 `处理中…`。审批请求使用 `X-Actor: workbench.approver`、`X-Role: approver`，每次点击生成新的 `Idempotency-Key`，`expected_version` 取抽屉当前 `data-version`。
- 驳回时备注为空或仅空白：不发送请求，在 `data-testid="action-error"` 显示 `驳回时必须填写审批意见`。
- 审批/驳回成功后：列表与预算重新加载，抽屉展示最新申请状态且审批区消失，在 `data-testid="toast"` 显示 `已通过` 或 `已驳回`；新事件时间线可见。
- 错误映射（在 `data-testid="action-error"` 显示）：
  - `version_conflict` → `数据已更新，请复核后重试`，并立即重新获取该申请详情、列表与预算；保持抽屉打开，`data-version` 更新为最新版本。若最新状态已不是 `submitted`，隐藏审批区。不得显示成功提示。
  - `budget_exceeded` → `部门预算不足，无法通过`，申请保持待审批，审批区保留以便重试。
  - `invalid_transition` → `该申请已处理，请刷新列表`，并重新获取详情、列表与预算。
  - `budget_missing` → `该部门本期预算未配置，无法通过`。
  - `idempotency_conflict` → `请求标识冲突，请重新提交`。
  - `forbidden` → `当前身份无权处理申请`。
  - `not_found` → `申请不存在或已移除`。
  - 其他错误 → `操作失败，请重试`。
- 迁移按钮点击成功：迁移状态变为 `旧库数据已导入`，显示 `data-testid="toast"` 文本 `已导入旧库数据`，并刷新预算和申请列表；迁移失败时在 `data-testid="migration-error"` 显示 `导入失败，请检查旧库后重试`。
- 输入搜索词/切换筛选后自动刷新列表；搜索输入做短暂防抖即可，不要求特定时长。

界面应在 1440×900 桌面视口完整可用，并在 390×844 视口保持可操作（表格可横向滚动，抽屉不溢出页面）。使用语义化按钮、可见焦点与足够的文字对比度。

## 8. 验收标准（内部 AC，也是判分器的分组）

1. **AC1 环境与初始状态**：旧服务能从旧库读出 12 笔申请；目标服务在空目标库启动成功，健康检查正常；目标库表结构、外键与约束存在。
2. **AC2 迁移保真与一致性**：第 5 节全部语义；旧库所有申请/明细/事件/预算逐条出现在目标库，金额与文本无丢失；重复、并发、增量、冲突、坏快照均有规定结果。
3. **AC3 查询与旧读兼容**：第 6.1–6.4、6.6 节；筛选组合、搜索大小写、四种排序、空值时间、分页汇总、详情顺序与旧格式兼容全部正确。
4. **AC4 审批一致性与并发**：第 6.5 节；身份校验、驳回备注、幂等重放与冲突、版本冲突、预算保护、并发与事件顺序全部正确，失败请求无副作用。
5. **AC5 中文 React 工作台**：第 7 节；五个核心路径（迁移入口、筛选/分页/空态、详情、驳回校验与成功审批、版本冲突重载）与预算不足路径均在真实浏览器可操作，固定文案与错误反馈符合映射。
6. **AC6 可复现与来源**：提交不修改旧库与判分器；README 中的测试数量、版本与命令与实测一致；独立克隆安装依赖后能构建、启动并运行判分器；来源、许可证、数据合成声明齐全。

## 9. 判分方式

从仓库根目录运行判分器（需要 Python 依赖、Node.js、pnpm 或 npm、Chromium 或 Edge）。判分器会：

1. 用全新的隔离目标库启动目标服务，并检查固定旧库 SHA-256 未被修改。
2. 通过 HTTP 触发迁移与审批、通过独立 `sqlite3` 连接核对库内事实；兼容接口同时对照固定旧库与独立期望值。
3. 起真实浏览器访问构建后的 React 页面，执行第 7 节交互并断言 DOM 可见文本、`data-*` 状态与刷新后的数据。
4. 用基线、两套正确解与三条定向规避分支验证判分器自身的区分度。

候选人可阅读并运行 `verifier/` 中的测试；**不得修改 `verifier/`、`legacy/claimbridge.db`、`legacy/seed.py`、`TASK.md`、`SOURCES.md` 与 `LICENSE`** 来使测试通过。实现可以调整 `backend/`、`frontend/` 与新增自己的测试，但必须保持旧服务与上述文件不变。

## 10. 明确范围

本题不包含登录、真实支付、附件上传、新建报销申请、邮件通知、外部对象存储与多租户。身份由 `X-Actor`/`X-Role` 表示，工作台固定使用演示审批员。预算单位固定为人民币分，所有部门共享单一币种 CNY。迁移只做追加式导入，旧库中删除的行不会从目标库删除。
