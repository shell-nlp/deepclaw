import type { AsyncSubagentNotice } from './types.ts'

const STATUS_LABELS: Record<string, string> = {
  success: '已完成',
  error: '失败',
  timeout: '超时',
  cancelled: '已取消',
  waiting: '等待输入',
  pending: '排队中',
  running: '工作中',
  unknown: '状态未知',
}

/**
 * 把子代理状态转换为中文文案。
 *
 * Args:
 *   status: Agent Protocol 任务状态。
 */
export function subagentStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

/**
 * 判断任务状态是否仍在进行中。
 *
 * Args:
 *   status: Agent Protocol 任务状态。
 */
export function isRunningSubagentStatus(status: string): boolean {
  return status === 'pending' || status === 'running' || status === 'waiting'
}

export type SubagentStatusTone = 'running' | 'success' | 'adverse' | 'waiting' | 'muted'

/**
 * 把任务状态归类为统一的视觉色调。
 *
 * Args:
 *   status: Agent Protocol 任务状态。
 */
export function subagentStatusTone(status: string): SubagentStatusTone {
  if (status === 'success') return 'success'
  if (status === 'waiting') return 'waiting'
  if (status === 'error' || status === 'timeout' || status === 'cancelled') return 'adverse'
  if (status === 'pending' || status === 'running') return 'running'
  return 'muted'
}

/**
 * 格式化异步子任务耗时。
 *
 * 一分钟内以秒显示，超过一分钟转成分钟并保留两位小数，
 * 超过一小时转成小时并保留两位小数。
 *
 * Args:
 *   ms: 前端计算的毫秒耗时。
 */
export function formatSubagentElapsed(ms: number): string {
  const elapsed = Math.max(0, ms)
  if (elapsed < 60_000) return `${Math.floor(elapsed / 1000)}s`
  if (elapsed < 3_600_000) return `${(elapsed / 60_000).toFixed(2)}m`
  return `${(elapsed / 3_600_000).toFixed(2)}h`
}

/**
 * 判断任务是否为子智能体（task / start_async_task）产生的。
 *
 * Args:
 *   notice: 异步任务通知。
 */
export function isSubagentNotice(notice: AsyncSubagentNotice): boolean {
  const toolName = notice.toolName || ''
  return toolName === 'task' || toolName.includes('start_async_task')
}
