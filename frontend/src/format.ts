export const STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  submitted: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  paid: '已支付',
}

export const CATEGORY_LABELS: Record<string, string> = {
  transport: '交通',
  meal: '餐饮',
  lodging: '住宿',
  office: '办公',
  other: '其他',
  adjustment: '调整',
}

export const ACTION_LABELS: Record<string, string> = {
  created: '创建',
  submitted: '提交',
  approved: '通过',
  rejected: '驳回',
  paid: '支付',
}

export const ACTOR_LABELS: Record<string, string> = {
  'workbench.approver': '顾岚',
}

export const ERROR_MESSAGES: Record<string, string> = {
  version_conflict: '数据已更新，请复核后重试',
  budget_exceeded: '部门预算不足，无法通过',
  invalid_transition: '该申请已处理，请刷新列表',
  budget_missing: '该部门本期预算未配置，无法通过',
  idempotency_conflict: '请求标识冲突，请重新提交',
  forbidden: '当前身份无权处理申请',
  not_found: '申请不存在或已移除',
}

export function formatMoney(cents: number): string {
  const absolute = Math.abs(cents)
  const fixed = (absolute / 100).toFixed(2)
  const [whole, fraction] = fixed.split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${cents < 0 ? '-' : ''}¥${grouped}.${fraction}`
}

export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  return `${value.slice(0, 10)} ${value.slice(11, 16)}`
}

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

export function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? category
}

export function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action
}

export function actorLabel(actor: string): string {
  return ACTOR_LABELS[actor] ?? actor
}

export function errorMessage(code: string): string {
  return ERROR_MESSAGES[code] ?? '操作失败，请重试'
}
