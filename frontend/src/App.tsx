import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiRequestError, decideClaim, getClaim, getMigrationStatus, listBudgets, listClaims, runMigration } from './api'
import { ClaimDrawer } from './components/ClaimDrawer'
import { ClaimTable } from './components/ClaimTable'
import { Filters } from './components/Filters'
import { MigrationBanner } from './components/MigrationBanner'
import { Pagination } from './components/Pagination'
import { Toast } from './components/Toast'
import { errorMessage, formatMoney } from './format'
import type {
  BudgetResponse,
  ClaimDetail,
  ClaimSummary,
  MigrationStatus,
} from './types'

type LoadState = 'loading' | 'ready' | 'error'

function codeOf(error: unknown): string {
  return error instanceof ApiRequestError ? error.code : 'unknown'
}

export default function App() {
  const [searchText, setSearchText] = useState('')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [department, setDepartment] = useState('')
  const [period, setPeriod] = useState('')
  const [page, setPage] = useState(1)
  const [items, setItems] = useState<ClaimSummary[]>([])
  const [pages, setPages] = useState(0)
  const [summary, setSummary] = useState({ count: 0, total_cents: 0 })
  const [loadState, setLoadState] = useState<LoadState>('loading')
  const [refreshTick, setRefreshTick] = useState(0)
  const [budgets, setBudgets] = useState<BudgetResponse>({ items: [], periods: [] })

  const [migrationStatus, setMigrationStatus] = useState<MigrationStatus | null>(null)
  const [migrationLoading, setMigrationLoading] = useState(true)
  const [migrating, setMigrating] = useState(false)
  const [migrationError, setMigrationError] = useState<string | null>(null)

  const [drawerId, setDrawerId] = useState<number | null>(null)
  const [detail, setDetail] = useState<ClaimDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailTick, setDetailTick] = useState(0)
  const [actionError, setActionError] = useState<string | null>(null)
  const [pendingAction, setPendingAction] = useState<'approve' | 'reject' | null>(null)
  const [toast, setToast] = useState<{ id: number; message: string } | null>(null)

  const departments = useMemo(
    () => Array.from(new Set(budgets.items.map((item) => item.department))),
    [budgets.items],
  )

  const reloadMigration = useCallback(async () => {
    setMigrationLoading(true)
    try {
      setMigrationStatus(await getMigrationStatus())
    } catch {
      setMigrationStatus(null)
    } finally {
      setMigrationLoading(false)
    }
  }, [])

  const refreshData = useCallback(() => {
    setRefreshTick((value) => value + 1)
  }, [])

  useEffect(() => {
    void reloadMigration()
  }, [reloadMigration])

  useEffect(() => {
    let alive = true
    listBudgets()
      .then((response) => {
        if (alive) setBudgets(response)
      })
      .catch(() => {
        if (alive) setBudgets({ items: [], periods: [] })
      })
    return () => {
      alive = false
    }
  }, [refreshTick])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const next = searchText.trim()
      if (next !== q) {
        setQ(next)
        setPage(1)
      }
    }, 250)
    return () => window.clearTimeout(timer)
  }, [searchText, q])

  useEffect(() => {
    let alive = true
    setLoadState('loading')
    listClaims({ q, status, department, period, page })
      .then((response) => {
        if (!alive) return
        setItems(response.items)
        setPages(response.pages)
        setSummary(response.summary)
        setLoadState('ready')
      })
      .catch(() => {
        if (alive) setLoadState('error')
      })
    return () => {
      alive = false
    }
  }, [q, status, department, period, page, refreshTick])

  useEffect(() => {
    if (drawerId === null) {
      setDetail(null)
      setDetailLoading(false)
      return
    }
    let alive = true
    setDetailLoading(true)
    getClaim(drawerId)
      .then((claim) => {
        if (!alive) return
        setDetail(claim)
        setDetailLoading(false)
      })
      .catch((error: unknown) => {
        if (!alive) return
        setDetailLoading(false)
        setActionError(errorMessage(codeOf(error)))
      })
    return () => {
      alive = false
    }
  }, [drawerId, detailTick])

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), 3600)
    return () => window.clearTimeout(timer)
  }, [toast])

  const showToast = (message: string) => setToast({ id: Date.now(), message })

  const handleMigrate = async () => {
    if (migrating) return
    setMigrating(true)
    setMigrationError(null)
    setToast(null)
    try {
      await runMigration()
      showToast('已导入旧库数据')
      await reloadMigration()
      refreshData()
    } catch {
      setMigrationError('导入失败，请检查旧库后重试')
    } finally {
      setMigrating(false)
    }
  }

  const openClaim = (id: number) => {
    setDrawerId(id)
    setDetail(null)
    setActionError(null)
    setPendingAction(null)
    setToast(null)
    setDetailTick((value) => value + 1)
  }

  const closeDrawer = () => {
    setDrawerId(null)
    setDetail(null)
    setActionError(null)
    setPendingAction(null)
  }

  const resetFilters = () => {
    setSearchText('')
    setQ('')
    setStatus('')
    setDepartment('')
    setPeriod('')
    setPage(1)
  }

  const handleDecision = async (action: 'approve' | 'reject', note: string) => {
    if (drawerId === null || detail === null || pendingAction !== null) return
    setActionError(null)
    setToast(null)
    if (action === 'reject' && !note.trim()) {
      setActionError('驳回时必须填写审批意见')
      return
    }
    setPendingAction(action)
    try {
      const response = await decideClaim(drawerId, action, note, detail.version)
      setDetail(response.claim)
      setActionError(null)
      showToast(action === 'approve' ? '已通过' : '已驳回')
      refreshData()
    } catch (error: unknown) {
      const code = codeOf(error)
      setToast(null)
      setActionError(errorMessage(code))
      if (code === 'version_conflict' || code === 'invalid_transition' || code === 'not_found') {
        setDetailTick((value) => value + 1)
        refreshData()
      }
    } finally {
      setPendingAction(null)
    }
  }

  const periods = budgets.periods
  const periodCaption = periods.length > 0 ? `费用期间 ${periods[0]} — ${periods[periods.length - 1]}` : '费用期间待导入'

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-block">
          <div className="brand-mark" aria-hidden="true">
            <span>C</span>
            <span>B</span>
          </div>
          <div>
            <div className="brand-line">
              <span className="brand-name">财务运营 · 报销审批</span>
              <span className="brand-chip">内部工作台</span>
            </div>
            <h1>ClaimBridge 报销审批台</h1>
          </div>
        </div>
        <div className="topbar-right">
          <div className="topbar-note">
            <span className="topbar-note-label">当前视图</span>
            <span className="topbar-note-value">{periodCaption}</span>
          </div>
          <div className="user-badge" aria-label="当前操作人：顾岚">
            <span className="user-avatar" aria-hidden="true">顾</span>
            <div>
              <span className="user-name">顾岚</span>
              <span className="user-role">审批员</span>
            </div>
          </div>
        </div>
      </header>

      <main className="page">
        <section className="hero">
          <div className="hero-copy">
            <span className="section-kicker">从旧库到新工作台</span>
            <h2>
              每一笔报销，
              <br />
              都审得清楚。
            </h2>
            <p>
              保留历史审批轨迹，把预算校验、版本核对和审批动作放在同一张工作台上。
              先完成旧库迁移，再从待审批队列开始处理。
            </p>
          </div>
          <MigrationBanner
            status={migrationStatus}
            loading={migrationLoading}
            migrating={migrating}
            error={migrationError}
            onMigrate={handleMigrate}
          />
        </section>

        <section className="summary-grid" aria-label="筛选汇总">
          <article className="summary-card summary-card-primary">
            <div>
              <span className="summary-label">筛选结果</span>
              <strong className="summary-value" data-testid="summary-count">
                共 {summary.count} 笔
              </strong>
            </div>
            <div className="summary-orbit" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
            <p className="summary-footnote">按当前条件汇总全部匹配申请，不受分页影响</p>
          </article>
          <article className="summary-card">
            <div>
              <span className="summary-label">报销总额</span>
              <strong className="summary-value summary-amount" data-testid="summary-total">
                合计 {formatMoney(summary.total_cents)}
              </strong>
            </div>
            <div className="summary-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24">
                <path d="M4 7h16v12H4z" />
                <path d="M7 7V5h10v2" />
                <path d="M8 12h8" />
                <path d="M8 15h5" />
              </svg>
            </div>
            <p className="summary-footnote">金额以人民币分为单位存储，展示到两位小数</p>
          </article>
          <article className="summary-card summary-card-budget">
            <div>
              <span className="summary-label">部门预算</span>
              <strong className="summary-value">
                {budgets.items.length > 0 ? `${departments.length} 个部门` : '等待迁移'}
              </strong>
            </div>
            <div className="budget-ticks" aria-hidden="true">
              {Array.from({ length: 7 }).map((_, index) => (
                <span key={index} style={{ height: `${18 + ((index * 13) % 28)}px` }} />
              ))}
            </div>
            <p className="summary-footnote">
              {periods.length > 0 ? `覆盖 ${periods.join('、')} 两个费用期间` : '迁移完成后显示可审批的预算期间'}
            </p>
          </article>
        </section>

        <section className="workspace-card">
          <div className="workspace-heading">
            <div>
              <span className="section-kicker">报销申请</span>
              <h2>审批队列</h2>
            </div>
            <span className="workspace-hint">固定每页 10 笔 · 默认按提交时间倒序</span>
          </div>

          <Filters
            search={searchText}
            status={status}
            department={department}
            period={period}
            departments={departments}
            periods={periods}
            onSearch={setSearchText}
            onStatus={(value) => {
              setStatus(value)
              setPage(1)
            }}
            onDepartment={(value) => {
              setDepartment(value)
              setPage(1)
            }}
            onPeriod={(value) => {
              setPeriod(value)
              setPage(1)
            }}
            onReset={resetFilters}
          />

          <div className="table-shell">
            {loadState === 'loading' && (
              <div className="state-box">
                <span className="spinner" aria-hidden="true" />
                正在加载申请…
              </div>
            )}
            {loadState === 'error' && (
              <div className="state-box state-error">
                <span className="state-symbol" aria-hidden="true">!</span>
                <p>加载失败，请重试</p>
                <button type="button" className="button button-quiet" onClick={refreshData}>
                  重试
                </button>
              </div>
            )}
            {loadState === 'ready' && items.length === 0 && (
              <div className="state-box state-empty">
                <div className="empty-illustration" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </div>
                <p>没有符合条件的申请</p>
                <button type="button" className="button button-quiet" onClick={resetFilters}>
                  重置筛选
                </button>
              </div>
            )}
            {loadState === 'ready' && items.length > 0 && <ClaimTable items={items} onView={openClaim} />}
          </div>

          {loadState === 'ready' && (
            <Pagination
              page={page}
              pages={pages}
              onPrev={() => setPage((value) => Math.max(1, value - 1))}
              onNext={() => setPage((value) => value + 1)}
            />
          )}
        </section>

        <footer className="page-footer">
          <span>ClaimBridge 报销审批台</span>
          <span className="footer-dot" aria-hidden="true" />
          <span>数据迁移与审批留痕</span>
        </footer>
      </main>

      {drawerId !== null && (
        <ClaimDrawer
          key={drawerId}
          detail={detail}
          loading={detailLoading}
          actionError={actionError}
          pendingAction={pendingAction}
          onClose={closeDrawer}
          onDecision={handleDecision}
        />
      )}
      <Toast message={toast?.message ?? null} />
    </div>
  )
}
