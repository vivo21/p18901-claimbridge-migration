import type {
  BudgetResponse,
  ClaimDetail,
  ClaimListResponse,
  DecisionResponse,
  MigrationResult,
  MigrationStatus,
} from './types'

export class ApiRequestError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message?: string) {
    super(message ?? code)
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiRequestError(0, 'network_error')
  }
  let payload: unknown = null
  try {
    payload = await response.json()
  } catch {
    payload = null
  }
  if (!response.ok) {
    const body = payload as { error?: { code?: string; message?: string } } | null
    throw new ApiRequestError(response.status, body?.error?.code ?? `http_${response.status}`, body?.error?.message)
  }
  return payload as T
}

export interface ClaimQuery {
  q: string
  status: string
  department: string
  period: string
  page: number
}

export function listClaims(query: ClaimQuery): Promise<ClaimListResponse> {
  const params = new URLSearchParams({ page: String(query.page), page_size: '10' })
  if (query.q) params.set('q', query.q)
  if (query.status) params.set('status', query.status)
  if (query.department) params.set('department', query.department)
  if (query.period) params.set('period', query.period)
  return request<ClaimListResponse>(`/api/claims?${params.toString()}`)
}

export function getClaim(id: number): Promise<ClaimDetail> {
  return request<ClaimDetail>(`/api/claims/${id}`)
}

export function listBudgets(): Promise<BudgetResponse> {
  return request<BudgetResponse>('/api/budgets')
}

export function getMigrationStatus(): Promise<MigrationStatus> {
  return request<MigrationStatus>('/api/admin/migrations/legacy')
}

export function runMigration(): Promise<MigrationResult> {
  return request<MigrationResult>('/api/admin/migrations/legacy', { method: 'POST' })
}

function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `web-${crypto.randomUUID()}`
  }
  return `web-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
}

export function decideClaim(
  id: number,
  action: 'approve' | 'reject',
  note: string,
  expectedVersion: number,
): Promise<DecisionResponse> {
  return request<DecisionResponse>(`/api/claims/${id}/decision`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Actor': 'workbench.approver',
      'X-Role': 'approver',
      'Idempotency-Key': newIdempotencyKey(),
    },
    body: JSON.stringify({ action, note, expected_version: expectedVersion }),
  })
}
