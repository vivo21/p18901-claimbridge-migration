import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ApiRequestError,
  decideClaim,
  getClaim,
  getMigrationStatus,
  listBudgets,
  listClaims,
  runMigration as submitMigration,
} from './api'
import {
  ACTION_LABELS,
  ACTOR_LABELS,
  CATEGORY_LABELS,
  STATUS_LABELS,
  errorMessage,
  formatDateTime,
  formatMoney,
} from './format'
import type {
  BudgetResponse,
  ClaimDetail,
  ClaimEvent,
  ClaimSummary,
  MigrationStatus,
} from './types'

type Action = 'approve' | 'reject'

function label(map: Record<string, string>, value: string): string {
  return map[value] ?? value
}

function errCode(error: unknown): string {
  return error instanceof ApiRequestError ? error.code : 'unknown'
}

function MigrationCard({
  status,
  loading,
  busy,
  error,
  onRun,
}: {
  status: MigrationStatus | null
  loading: boolean
  busy: boolean
  error: string | null
  onRun: () => void
}) {
  const ready = status?.applied === true
  return (
    <section className={`bridge-card ${ready ? 'bridge-ready' : 'bridge-pending'}`} aria-label="旧库迁移">
      <div className="bridge-head">
        <span className="mini-caps">旧库数据</span>
        <span className="bridge-run">{status?.migration_id ? `第 ${status.migration_id} 次导入` : '尚未开始'}</span>
      </div>
      <h3 data-testid="migration-status">
        {loading && status === null ? '正在检查旧库…' : ready ? '旧库数据已导入' : '尚未导入旧库数据'}
      </h3>
      <p>
        {ready
          ? `已接收 ${status?.total.claims ?? 0} 笔申请、${status?.total.events ?? 0} 条历史事件，审批工作台可以使用。`
          : '先导入历史申请、明细、审批事件与部门预算，再开始处理待审批队列。'}
      </p>
      {error && (
        <div className="inline-error" data-testid="migration-error" role="alert">
          {error}
        </div>
      )}
      {!ready && (
        <button
          type="button"
          className="btn btn-orange"
          data-testid="migrate-button"
          disabled={busy || loading}
          onClick={onRun}
        >
          {busy ? '导入中…' : '导入旧库数据'}
        </button>
      )}
    </section>
  )
}

function Drawer({
  detail,
  loading,
  error,
  action,
  onClose,
  onAction,
}: {
  detail: ClaimDetail | null
  loading: boolean
  error: string | null
  action: Action | null
  onClose: () => void
  onAction: (action: Action, note: string) => void
}) {
  const [note, setNote] = useState('')

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onClose])

  const eventRow = (event: ClaimEvent) => {
    const actor = ACTOR_LABELS[event.actor] ?? event.actor
    return (
      <li key={event.id} data-testid="event-row" className="timeline-row">
        <span className={`timeline-dot dot-${event.action}`} aria-hidden="true" />
        <div className="timeline-text">
          <div className="timeline-head">
            <strong>{label(ACTION_LABELS, event.action)}</strong>
            <time>{formatDateTime(event.created_at)}</time>
          </div>
          <span className="timeline-actor">{actor}</span>
          {event.note && <p>{event.note}</p>}
        </div>
      </li>
    )
  }

  return (
    <div className="drawer-shade" onMouseDown={onClose}>
      <section
        className="alt-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="申请详情"
        data-testid="claim-drawer"
        data-version={detail?.version ?? 0}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="drawer-top">
          <div>
            <span className="mini-caps">申请详情</span>
            <h2>{detail?.claim_no ?? '正在读取申请'}</h2>
          </div>
          <button type="button" className="btn btn-plain" aria-label="关闭详情" onClick={onClose}>
            关闭
          </button>
        </header>
        {loading && !detail ? (
          <div className="drawer-placeholder">
            <span className="loader" aria-hidden="true" />
            正在加载详情…
          </div>
        ) : detail ? (
          <div className="drawer-content">
            <div className="drawer-title-card">
              <div>
                <h3>{detail.purpose}</h3>
                <p>
                  {detail.employee_name} · {detail.department} · {detail.period}
                </p>
              </div>
              <div className="drawer-price">
                <span>申请金额</span>
                <strong>{formatMoney(detail.total_cents)}</strong>
              </div>
            </div>
            <div className="fact-row">
              <div>
                <span>状态</span>
                <strong data-testid="drawer-status">{label(STATUS_LABELS, detail.status)}</strong>
              </div>
              <div>
                <span>提交时间</span>
                <strong>{formatDateTime(detail.submitted_at)}</strong>
              </div>
              <div>
                <span>数据版本</span>
                <strong>第 {detail.version} 版</strong>
              </div>
            </div>
            <section className="drawer-section">
              <div className="drawer-section-title">
                <h3>费用明细</h3>
                <span>{detail.lines.length} 项</span>
              </div>
              <div className="detail-lines">
                <table>
                  <thead>
                    <tr>
                      <th>类别</th>
                      <th>说明</th>
                      <th className="number">金额</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.lines.map((line) => (
                      <tr key={line.id} data-testid="line-row">
                        <td>
                          <span className="type-chip">{label(CATEGORY_LABELS, line.category)}</span>
                        </td>
                        <td>{line.description}</td>
                        <td className={`number ${line.amount_cents < 0 ? 'minus' : ''}`}>
                          {formatMoney(line.amount_cents)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section className="drawer-section">
              <div className="drawer-section-title">
                <h3>审批轨迹</h3>
                <span>{detail.events.length} 条记录</span>
              </div>
              <ol className="timeline">{detail.events.map(eventRow)}</ol>
            </section>
            {error && (
              <div className="inline-error" data-testid="action-error" role="alert">
                {error}
              </div>
            )}
            {detail.status === 'submitted' && (
              <section className="review-box">
                <div className="drawer-section-title">
                  <h3>审批处理</h3>
                  <span>第 {detail.version} 版</span>
                </div>
                <label htmlFor="alt-note">审批意见</label>
                <textarea
                  id="alt-note"
                  aria-label="审批意见"
                  value={note}
                  maxLength={500}
                  placeholder="通过时可选，驳回时请说明原因"
                  onChange={(event) => setNote(event.target.value)}
                />
                <div className="review-buttons">
                  <button
                    type="button"
                    className="btn btn-ghost-red"
                    data-testid="reject-button"
                    disabled={action !== null}
                    onClick={() => onAction('reject', note)}
                  >
                    {action === 'reject' ? '处理中…' : '驳回'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-teal"
                    data-testid="approve-button"
                    disabled={action !== null}
                    onClick={() => onAction('approve', note)}
                  >
                    {action === 'approve' ? '处理中…' : '通过'}
                  </button>
                </div>
              </section>
            )}
          </div>
        ) : (
          <div className="drawer-placeholder">申请暂时无法显示</div>
        )}
      </section>
    </div>
  )
}

export default function App() {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [department, setDepartment] = useState('')
  const [period, setPeriod] = useState('')
  const [query, setQuery] = useState({ q: '', status: '', department: '', period: '' })
  const [page, setPage] = useState(1)
  const [rows, setRows] = useState<ClaimSummary[]>([])
  const [pages, setPages] = useState(0)
  const [stats, setStats] = useState({ count: 0, total_cents: 0 })
  const [listState, setListState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [budgets, setBudgets] = useState<BudgetResponse>({ items: [], periods: [] })
  const [refresh, setRefresh] = useState(0)
  const [migration, setMigration] = useState<MigrationStatus | null>(null)
  const [migrationLoading, setMigrationLoading] = useState(true)
  const [migrating, setMigrating] = useState(false)
  const [migrationError, setMigrationError] = useState<string | null>(null)
  const [drawerId, setDrawerId] = useState<number | null>(null)
  const [detail, setDetail] = useState<ClaimDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailTick, setDetailTick] = useState(0)
  const [actionError, setActionError] = useState<string | null>(null)
  const [pendingAction, setPendingAction] = useState<Action | null>(null)
  const [toast, setToast] = useState<{ id: number; message: string } | null>(null)

  const departments = useMemo(
    () => Array.from(new Set(budgets.items.map((item) => item.department))),
    [budgets.items],
  )

  const loadMigration = useCallback(async () => {
    setMigrationLoading(true)
    try {
      setMigration(await getMigrationStatus())
    } catch {
      setMigration(null)
    } finally {
      setMigrationLoading(false)
    }
  }, [])

  const refreshAll = useCallback(() => setRefresh((value) => value + 1), [])
  const say = (message: string) => setToast({ id: Date.now(), message })

  useEffect(() => {
    void loadMigration()
  }, [loadMigration])

  useEffect(() => {
    let live = true
    listBudgets()
      .then((response) => {
        if (live) setBudgets(response)
      })
      .catch(() => {
        if (live) setBudgets({ items: [], periods: [] })
      })
    return () => {
      live = false
    }
  }, [refresh])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery({ q: search.trim(), status, department, period })
      setPage(1)
    }, 280)
    return () => window.clearTimeout(timer)
  }, [search, status, department, period])

  useEffect(() => {
    let live = true
    setListState('loading')
    listClaims({ ...query, page })
      .then((response) => {
        if (!live) return
        setRows(response.items)
        setPages(response.pages)
        setStats(response.summary)
        setListState('ready')
      })
      .catch(() => {
        if (live) setListState('error')
      })
    return () => {
      live = false
    }
  }, [query, page, refresh])

  useEffect(() => {
    if (drawerId === null) {
      setDetail(null)
      setDetailLoading(false)
      return
    }
    let live = true
    setDetailLoading(true)
    getClaim(drawerId)
      .then((claim) => {
        if (!live) return
        setDetail(claim)
        setDetailLoading(false)
      })
      .catch((error: unknown) => {
        if (!live) return
        setDetailLoading(false)
        setActionError(errorMessage(errCode(error)))
      })
    return () => {
      live = false
    }
  }, [drawerId, detailTick])

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), 3600)
    return () => window.clearTimeout(timer)
  }, [toast])

  const resetFilters = () => {
    setSearch('')
    setStatus('')
    setDepartment('')
    setPeriod('')
    setPage(1)
  }

  const openClaim = (id: number) => {
    setDrawerId(id)
    setDetail(null)
    setActionError(null)
    setPendingAction(null)
    setToast(null)
    setDetailTick((value) => value + 1)
  }

  const closeClaim = () => {
    setDrawerId(null)
    setDetail(null)
    setActionError(null)
    setPendingAction(null)
  }

  const runMigration = async () => {
    if (migrating) return
    setMigrating(true)
    setMigrationError(null)
    setToast(null)
    try {
      await submitMigration()
      say('已导入旧库数据')
      await loadMigration()
      refreshAll()
    } catch {
      setMigrationError('导入失败，请检查旧库后重试')
    } finally {
      setMigrating(false)
    }
  }

  const decide = async (chosen: Action, note: string) => {
    if (drawerId === null || detail === null || pendingAction !== null) return
    setActionError(null)
    setToast(null)
    if (chosen === 'reject' && !note.trim()) {
      setActionError('驳回时必须填写审批意见')
      return
    }
    setPendingAction(chosen)
    try {
      const result = await decideClaim(drawerId, chosen, note, detail.version)
      setDetail(result.claim)
      setActionError(null)
      say(chosen === 'approve' ? '已通过' : '已驳回')
      refreshAll()
    } catch (error: unknown) {
      const code = errCode(error)
      setToast(null)
      setActionError(errorMessage(code))
      if (code === 'version_conflict' || code === 'invalid_transition' || code === 'not_found') {
        setDetailTick((value) => value + 1)
        refreshAll()
      }
    } finally {
      setPendingAction(null)
    }
  }

  const changeFilter = (setter: (value: string) => void, value: string) => {
    setter(value)
    setPage(1)
  }

  return (
    <div className="alt-root">
      <header className="alt-bar">
        <div className="alt-brand">
          <span className="alt-mark" aria-hidden="true">CB</span>
          <div>
            <span className="alt-dept">财务共享中心 · 报销审批</span>
            <h1>ClaimBridge 报销审批台</h1>
          </div>
        </div>
        <div className="alt-operator">
          <span>当前审批人</span>
          <strong>顾岚</strong>
        </div>
      </header>

      <main className="alt-main">
        <section className="alt-intro">
          <div>
            <span className="mini-caps">迁移 · 查询 · 审批</span>
            <h2>
              把旧账本里的每一笔，
              <br />
              接进清楚的新流程。
            </h2>
            <p>保留申请、明细与审批轨迹，用新的数据库和中文工作台完成日常审批。</p>
          </div>
          <MigrationCard
            status={migration}
            loading={migrationLoading}
            busy={migrating}
            error={migrationError}
            onRun={runMigration}
          />
        </section>

        <section className="alt-stats" aria-label="筛选汇总">
          <article className="stat-tile stat-dark">
            <span>筛选结果</span>
            <strong data-testid="summary-count">共 {stats.count} 笔</strong>
            <small>全部匹配结果，跨页一致</small>
          </article>
          <article className="stat-tile">
            <span>报销总额</span>
            <strong data-testid="summary-total">合计 {formatMoney(stats.total_cents)}</strong>
            <small>按当前筛选条件聚合</small>
          </article>
          <article className="stat-tile stat-budget">
            <span>部门预算</span>
            <strong>{budgets.items.length ? `${departments.length} 个部门` : '等待迁移'}</strong>
            <small>{budgets.periods.length ? budgets.periods.join(' · ') : '导入后显示费用期间'}</small>
          </article>
        </section>

        <section className="alt-board">
          <header className="alt-board-head">
            <div>
              <span className="mini-caps">申请列表</span>
              <h2>报销审批队列</h2>
            </div>
            <span className="alt-board-note">每页 10 笔 · 提交时间倒序</span>
          </header>

          <div className="alt-filters">
            <div className="alt-field alt-search">
              <label htmlFor="alt-search">搜索申请</label>
              <input
                id="alt-search"
                type="search"
                aria-label="搜索申请"
                placeholder="搜索单号、申请人或事由"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
            <div className="alt-field">
              <label htmlFor="alt-status">状态</label>
              <select id="alt-status" aria-label="状态" value={status} onChange={(event) => changeFilter(setStatus, event.target.value)}>
                <option value="">全部状态</option>
                <option value="draft">草稿</option>
                <option value="submitted">待审批</option>
                <option value="approved">已通过</option>
                <option value="rejected">已驳回</option>
                <option value="paid">已支付</option>
              </select>
            </div>
            <div className="alt-field">
              <label htmlFor="alt-department">部门</label>
              <select id="alt-department" aria-label="部门" value={department} onChange={(event) => changeFilter(setDepartment, event.target.value)}>
                <option value="">全部部门</option>
                {departments.map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
            </div>
            <div className="alt-field">
              <label htmlFor="alt-period">费用期间</label>
              <select id="alt-period" aria-label="费用期间" value={period} onChange={(event) => changeFilter(setPeriod, event.target.value)}>
                <option value="">全部期间</option>
                {budgets.periods.map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
            </div>
            <button type="button" className="btn btn-plain" onClick={resetFilters}>
              重置筛选
            </button>
          </div>

          <div className="alt-list">
            {listState === 'loading' && (
              <div className="alt-state">
                <span className="loader" aria-hidden="true" />
                正在加载申请…
              </div>
            )}
            {listState === 'error' && (
              <div className="alt-state alt-state-error">
                <span className="state-bang" aria-hidden="true">!</span>
                <p>加载失败，请重试</p>
                <button type="button" className="btn btn-plain" onClick={refreshAll}>重试</button>
              </div>
            )}
            {listState === 'ready' && rows.length === 0 && (
              <div className="alt-state alt-state-empty">
                <span className="empty-stack" aria-hidden="true" />
                <p>没有符合条件的申请</p>
                <button type="button" className="btn btn-plain" onClick={resetFilters}>重置筛选</button>
              </div>
            )}
            {listState === 'ready' && rows.length > 0 && (
              <div className="alt-table-scroll">
                <table className="alt-table">
                  <thead>
                    <tr>
                      <th>单号</th>
                      <th>申请人</th>
                      <th>部门</th>
                      <th>事由</th>
                      <th className="number">金额</th>
                      <th>状态</th>
                      <th>提交时间</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((claim) => (
                      <tr key={claim.id} data-testid="claim-row" data-claim-id={claim.id}>
                        <td><span className="mono">{claim.claim_no}</span></td>
                        <td>{claim.employee_name}</td>
                        <td><span className="dept-badge">{claim.department}</span></td>
                        <td className="purpose-text" title={claim.purpose}>{claim.purpose}</td>
                        <td className="number money">{formatMoney(claim.total_cents)}</td>
                        <td>
                          <span className={`state-tag state-${claim.status}`}>
                            {label(STATUS_LABELS, claim.status)}
                          </span>
                        </td>
                        <td className="date-cell">{formatDateTime(claim.submitted_at)}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-small"
                            data-testid="view-claim"
                            aria-label={`查看 ${claim.claim_no}`}
                            onClick={() => openClaim(claim.id)}
                          >
                            查看
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {listState === 'ready' && (
            <footer className="alt-pager">
              <button
                type="button"
                className="btn btn-plain"
                data-testid="page-prev"
                disabled={pages === 0 || page <= 1}
                onClick={() => setPage((value) => Math.max(1, value - 1))}
              >
                上一页
              </button>
              <span data-testid="page-indicator">
                第 {pages === 0 ? 0 : page} / {pages} 页
              </span>
              <button
                type="button"
                className="btn btn-plain"
                data-testid="page-next"
                disabled={pages === 0 || page >= pages}
                onClick={() => setPage((value) => value + 1)}
              >
                下一页
              </button>
            </footer>
          )}
        </section>

        <footer className="alt-footer">ClaimBridge 报销审批台 · 迁移与审批留痕</footer>
      </main>

      {drawerId !== null && (
        <Drawer
          key={drawerId}
          detail={detail}
          loading={detailLoading}
          error={actionError}
          action={pendingAction}
          onClose={closeClaim}
          onAction={decide}
        />
      )}
      {toast && (
        <div className="alt-toast" data-testid="toast" role="status">
          {toast.message}
        </div>
      )}
    </div>
  )
}
