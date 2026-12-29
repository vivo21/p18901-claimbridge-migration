import { STATUS_LABELS } from '../format'

interface FiltersProps {
  search: string
  status: string
  department: string
  period: string
  departments: string[]
  periods: string[]
  onSearch: (value: string) => void
  onStatus: (value: string) => void
  onDepartment: (value: string) => void
  onPeriod: (value: string) => void
  onReset: () => void
}

export function Filters({
  search,
  status,
  department,
  period,
  departments,
  periods,
  onSearch,
  onStatus,
  onDepartment,
  onPeriod,
  onReset,
}: FiltersProps) {
  return (
    <div className="filters" aria-label="筛选申请">
      <div className="filter filter-search">
        <label htmlFor="claim-search">搜索申请</label>
        <div className="search-field">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6.5" />
            <path d="m16 16 4.5 4.5" />
          </svg>
          <input
            id="claim-search"
            type="search"
            aria-label="搜索申请"
            placeholder="搜索单号、申请人或事由"
            value={search}
            onChange={(event) => onSearch(event.target.value)}
          />
        </div>
      </div>
      <div className="filter">
        <label htmlFor="claim-status">状态</label>
        <select id="claim-status" aria-label="状态" value={status} onChange={(event) => onStatus(event.target.value)}>
          <option value="">全部状态</option>
          <option value="draft">{STATUS_LABELS.draft}</option>
          <option value="submitted">{STATUS_LABELS.submitted}</option>
          <option value="approved">{STATUS_LABELS.approved}</option>
          <option value="rejected">{STATUS_LABELS.rejected}</option>
          <option value="paid">{STATUS_LABELS.paid}</option>
        </select>
      </div>
      <div className="filter">
        <label htmlFor="claim-department">部门</label>
        <select id="claim-department" aria-label="部门" value={department} onChange={(event) => onDepartment(event.target.value)}>
          <option value="">全部部门</option>
          {departments.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </div>
      <div className="filter">
        <label htmlFor="claim-period">费用期间</label>
        <select id="claim-period" aria-label="费用期间" value={period} onChange={(event) => onPeriod(event.target.value)}>
          <option value="">全部期间</option>
          {periods.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </div>
      <button type="button" className="button button-quiet filter-reset" onClick={onReset}>
        重置筛选
      </button>
    </div>
  )
}
