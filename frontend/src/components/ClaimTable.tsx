import type { ClaimSummary } from '../types'
import { formatDateTime, formatMoney, statusLabel } from '../format'

interface ClaimTableProps {
  items: ClaimSummary[]
  onView: (id: number) => void
}

export function ClaimTable({ items, onView }: ClaimTableProps) {
  return (
    <div className="table-scroll">
      <table className="claim-table">
        <thead>
          <tr>
            <th>单号</th>
            <th>申请人</th>
            <th>部门</th>
            <th>事由</th>
            <th className="numeric">金额</th>
            <th>状态</th>
            <th>提交时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          {items.map((claim) => (
            <tr key={claim.id} data-testid="claim-row" data-claim-id={claim.id}>
              <td>
                <span className="claim-no">{claim.claim_no}</span>
              </td>
              <td>{claim.employee_name}</td>
              <td>
                <span className="department-tag">{claim.department}</span>
              </td>
              <td className="purpose-cell" title={claim.purpose}>
                {claim.purpose}
              </td>
              <td className="numeric amount-cell">{formatMoney(claim.total_cents)}</td>
              <td>
                <span className={`status-pill status-${claim.status}`}>
                  <span className="status-dot" aria-hidden="true" />
                  {statusLabel(claim.status)}
                </span>
              </td>
              <td className="time-cell">{formatDateTime(claim.submitted_at)}</td>
              <td>
                <button
                  type="button"
                  className="view-button"
                  data-testid="view-claim"
                  aria-label={`查看 ${claim.claim_no}`}
                  onClick={() => onView(claim.id)}
                >
                  查看
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
