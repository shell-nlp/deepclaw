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
 * 判断任务是否由子智能体（task / start_async_task）发起。
 *
 * Args:
 *   notice: 异步任务通知。
 */
export function isSubagentNotice(notice: AsyncSubagentNotice): boolean {
  const toolName = notice.toolName || ''
  return toolName === 'task' || toolName.includes('start_async_task')
}
