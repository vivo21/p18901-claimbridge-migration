export type ClaimStatus = 'draft' | 'submitted' | 'approved' | 'rejected' | 'paid'

export interface ClaimSummary {
  id: number
  claim_no: string
  employee_name: string
  department: string
  purpose: string
  status: ClaimStatus
  currency: string
  total_cents: number
  period: string
  version: number
  created_at: string
  submitted_at: string | null
  decided_at: string | null
  paid_at: string | null
  updated_at: string
}

export interface ClaimLine {
  id: number
  claim_id: number
  category: string
  description: string
  amount_cents: number
}

export interface ClaimEvent {
  id: number
  claim_id: number
  action: string
  actor: string
  note: string
  created_at: string
}

export interface ClaimDetail extends ClaimSummary {
  lines: ClaimLine[]
  events: ClaimEvent[]
}

export interface ClaimListResponse {
  items: ClaimSummary[]
  total: number
  page: number
  page_size: number
  pages: number
  summary: { count: number; total_cents: number }
}

export interface BudgetItem {
  id: number
  department: string
  period: string
  limit_cents: number
  committed_cents: number
  available_cents: number
}

export interface BudgetResponse {
  items: BudgetItem[]
  periods: string[]
}

export interface MigrationStatus {
  applied: boolean
  migration_id: number | null
  source_sha256: string | null
  applied_at: string | null
  total: { claims: number; lines: number; events: number; budgets: number }
}

export interface MigrationResult {
  migration_id: number
  source_sha256: string
  already_applied: boolean
  imported: { claims: number; lines: number; events: number; budgets: number }
  total: { claims: number; lines: number; events: number; budgets: number }
}

export interface DecisionResponse {
  claim: ClaimDetail
}
