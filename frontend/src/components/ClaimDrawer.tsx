import { useEffect, useState } from 'react'
import type { ClaimDetail } from '../types'
import {
  actionLabel,
  actorLabel,
  categoryLabel,
  formatDateTime,
  formatMoney,
  statusLabel,
} from '../format'

interface ClaimDrawerProps {
  detail: ClaimDetail | null
  loading: boolean
  actionError: string | null
  pendingAction: 'approve' | 'reject' | null
  onClose: () => void
  onDecision: (action: 'approve' | 'reject', note: string) => void
}

export function ClaimDrawer({ detail, loading, actionError, pendingAction, onClose, onDecision }: ClaimDrawerProps) {
  const [note, setNote] = useState('')

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div className="drawer-overlay" onMouseDown={onClose}>
      <aside
        className="claim-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="申请详情"
        data-testid="claim-drawer"
        data-version={detail?.version ?? 0}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="drawer-header">
          <div>
            <span className="section-kicker">申请详情</span>
            <h2>{detail?.claim_no ?? '正在读取申请'}</h2>
          </div>
          <button type="button" className="button button-quiet drawer-close" aria-label="关闭详情" onClick={onClose}>
            关闭
          </button>
        </header>

        {loading && !detail ? (
          <div className="drawer-loading">
            <span className="spinner" aria-hidden="true" />
            正在加载详情…
          </div>
        ) : detail ? (
          <div className="drawer-body">
            <div className="drawer-summary">
              <div>
                <div className="drawer-purpose">{detail.purpose}</div>
                <div className="drawer-meta">
                  <span>{detail.employee_name}</span>
                  <span className="meta-dot" aria-hidden="true" />
                  <span>{detail.department}</span>
                  <span className="meta-dot" aria-hidden="true" />
                  <span>{detail.period}</span>
                </div>
              </div>
              <div className="drawer-total">
                <span>申请金额</span>
                <strong>{formatMoney(detail.total_cents)}</strong>
              </div>
            </div>

            <div className="drawer-facts">
              <div>
                <span>当前状态</span>
                <strong className={`drawer-status status-text-${detail.status}`} data-testid="drawer-status">
                  {statusLabel(detail.status)}
                </strong>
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
              <div className="section-heading">
                <h3>费用明细</h3>
                <span>{detail.lines.length} 项</span>
              </div>
              <div className="line-table-wrap">
                <table className="line-table">
                  <thead>
                    <tr>
                      <th>类别</th>
                      <th>说明</th>
                      <th className="numeric">金额</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.lines.map((line) => (
                      <tr key={line.id} data-testid="line-row">
                        <td>
                          <span className="category-chip">{categoryLabel(line.category)}</span>
                        </td>
                        <td>{line.description}</td>
                        <td className={`numeric ${line.amount_cents < 0 ? 'negative-amount' : ''}`}>
                          {formatMoney(line.amount_cents)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="drawer-section">
              <div className="section-heading">
                <h3>审批轨迹</h3>
                <span>{detail.events.length} 条记录</span>
              </div>
              <ol className="timeline">
                {detail.events.map((event) => (
                  <li key={event.id} data-testid="event-row" className="timeline-item">
                    <span className={`timeline-mark timeline-${event.action}`} aria-hidden="true" />
                    <div className="timeline-content">
                      <div className="timeline-top">
                        <strong>{actionLabel(event.action)}</strong>
                        <span>{formatDateTime(event.created_at)}</span>
                      </div>
                      <div className="timeline-actor">{actorLabel(event.actor)}</div>
                      {event.note && <p className="timeline-note">{event.note}</p>}
                    </div>
                  </li>
                ))}
              </ol>
            </section>

            {actionError && (
              <div className="action-error" data-testid="action-error" role="alert">
                {actionError}
              </div>
            )}

            {detail.status === 'submitted' && (
              <section className="decision-panel">
                <div className="section-heading">
                  <h3>审批处理</h3>
                  <span>第 {detail.version} 版</span>
                </div>
                <label htmlFor="decision-note">审批意见</label>
                <textarea
                  id="decision-note"
                  aria-label="审批意见"
                  value={note}
                  maxLength={500}
                  onChange={(event) => setNote(event.target.value)}
                  placeholder="通过时可选，驳回时请说明原因"
                />
                <div className="decision-actions">
                  <button
                    type="button"
                    className="button button-reject"
                    data-testid="reject-button"
                    onClick={() => onDecision('reject', note)}
                    disabled={pendingAction !== null}
                  >
                    {pendingAction === 'reject' ? '处理中…' : '驳回'}
                  </button>
                  <button
                    type="button"
                    className="button button-approve"
                    data-testid="approve-button"
                    onClick={() => onDecision('approve', note)}
                    disabled={pendingAction !== null}
                  >
                    {pendingAction === 'approve' ? '处理中…' : '通过'}
                  </button>
                </div>
              </section>
            )}
          </div>
        ) : (
          <div className="drawer-loading">申请暂时无法显示</div>
        )}
      </aside>
    </div>
  )
}
