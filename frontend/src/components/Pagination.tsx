interface PaginationProps {
  page: number
  pages: number
  onPrev: () => void
  onNext: () => void
}

export function Pagination({ page, pages, onPrev, onNext }: PaginationProps) {
  const shownPage = pages === 0 ? 0 : page
  return (
    <nav className="pagination" aria-label="申请分页">
      <button type="button" className="button button-quiet" data-testid="page-prev" onClick={onPrev} disabled={pages === 0 || page <= 1}>
        上一页
      </button>
      <span className="page-indicator" data-testid="page-indicator">
        第 {shownPage} / {pages} 页
      </span>
      <button type="button" className="button button-quiet" data-testid="page-next" onClick={onNext} disabled={pages === 0 || page >= pages}>
        下一页
      </button>
    </nav>
  )
}
