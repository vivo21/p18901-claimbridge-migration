import type { MigrationStatus } from '../types'

interface MigrationBannerProps {
  status: MigrationStatus | null
  loading: boolean
  migrating: boolean
  error: string | null
  onMigrate: () => void
}

export function MigrationBanner({ status, loading, migrating, error, onMigrate }: MigrationBannerProps) {
  const applied = status?.applied === true
  return (
    <section className={`migration-banner ${applied ? 'is-ready' : 'is-pending'}`} aria-label="旧库迁移">
      <div className="migration-glyph" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <div className="migration-copy">
        <div className="migration-meta">
          <span className="section-kicker">数据底座</span>
          <span className="migration-divider" aria-hidden="true" />
          <span className="migration-id">{status?.migration_id ? `第 ${status.migration_id} 次导入` : '等待首次导入'}</span>
        </div>
        <p className="migration-status-text" data-testid="migration-status">
          {loading && status === null
            ? '正在检查旧库…'
            : applied
              ? '旧库数据已导入'
              : '尚未导入旧库数据'}
        </p>
        <p className="migration-description">
          {applied
            ? `已接收 ${status?.total.claims ?? 0} 笔申请、${status?.total.events ?? 0} 条历史事件；数据已按新结构落库。`
            : '把旧库中的申请、明细、审批事件与部门预算迁入新库，随后即可在这里审批。'}
        </p>
        {error && (
          <p className="migration-error" data-testid="migration-error" role="alert">
            {error}
          </p>
        )}
      </div>
      {!applied && (
        <button
          type="button"
          className="button button-primary migration-button"
          data-testid="migrate-button"
          onClick={onMigrate}
          disabled={migrating || loading}
        >
          {migrating ? '导入中…' : '导入旧库数据'}
        </button>
      )}
      {applied && (
        <span className="ready-seal" aria-hidden="true">
          已核对
        </span>
      )}
    </section>
  )
}
