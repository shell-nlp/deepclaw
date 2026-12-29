'use client'

import { useState } from 'react'

import type { AsyncSubagentNotice } from '../utils/types'
import styles from './AsyncSubagentDock.module.css'

export type AsyncSubagentItem = {
  id: string
  createdAt?: number
  notice: AsyncSubagentNotice
}


const RUNNING_STATUSES = new Set(['pending', 'running', 'waiting'])
const ADVERSE_STATUSES = new Set(['error', 'timeout', 'cancelled'])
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
function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

/**
 * 把任务创建时间转换为紧凑的展示文案。
 *
 * Args:
 *   item: 异步子代理展示项。
 */
function formatSubagentTime(item: AsyncSubagentItem): string {
  if (!item.createdAt) return '此刻'
  const delta = Date.now() - item.createdAt
  if (delta >= 0 && delta < 60_000) return '此刻'
  return new Date(item.createdAt).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

/**
 * 为任务行生成简短的状态预览。
 *
 * Args:
 *   notice: 异步子代理通知。
 */
function noticePreview(notice: AsyncSubagentNotice): string {
  if (notice.summary) return notice.summary
  switch (notice.status) {
    case 'pending':
      return '排队中'
    case 'running':
      return '工作中'
    case 'waiting':
      return '等待输入'
    case 'success':
      return '已完成'
    case 'error':
      return '失败'
    case 'timeout':
      return '超时'
    case 'cancelled':
      return '已取消'
    default:
      return '任务状态更新'
  }
}

/**
 * 判断任务是否由子智能体（task / start_async_task）发起。
 *
 * Args:
 *   notice: 异步任务通知。
 */
function isSubagentNotice(notice: AsyncSubagentNotice): boolean {
  const toolName = notice.toolName || ''
  return toolName === 'task' || toolName.includes('start_async_task')
}

/**
 * 判断任务状态对应的视觉色调。
 *
 * Args:
 *   status: Agent Protocol 任务状态。
 */
function statusTone(status: string): 'running' | 'success' | 'adverse' | 'waiting' | 'muted' {
  if (status === 'success') return 'success'
  if (status === 'waiting') return 'waiting'
  if (status === 'error' || status === 'timeout' || status === 'cancelled') return 'adverse'
  if (status === 'pending' || status === 'running') return 'running'
  return 'muted'
}

/**
 * 渲染类似 Orca 的子代理运行状态浮层。
 *
 * Args:
 *   items: 当前会话中的异步子代理任务列表。
 *   initialExpanded: 是否默认展开任务列表。
 */
export function AsyncSubagentDock({
  items,
  initialExpanded = false,
}: {
  items: AsyncSubagentItem[]
  initialExpanded?: boolean
}) {
  const [expanded, setExpanded] = useState(initialExpanded)
  if (items.length === 0) return null

  const runningCount = items.filter((item) => RUNNING_STATUSES.has(item.notice.status)).length
  const adverseCount = items.filter((item) => ADVERSE_STATUSES.has(item.notice.status)).length
  const completedCount = items.filter((item) => item.notice.status === 'success').length
  const orderedItems = [...items].sort((a, b) => (b.createdAt ?? 0) - (a.createdAt ?? 0))

  const basePillLabel = runningCount > 0
    ? `${runningCount} 个运行中`
    : adverseCount > 0
      ? `${adverseCount} 个需注意`
      : completedCount > 0
        ? `${completedCount} 个已完成`
        : `${items.length} 个已结束`
  const allSubagents = items.every((item) => isSubagentNotice(item.notice))
  const pillLabel = allSubagents ? `子智能体 · ${basePillLabel}` : basePillLabel
  const pillTone = runningCount > 0 ? 'running' : adverseCount > 0 ? 'adverse' : 'success'

  return (
    <div className={styles.dock} role="status" aria-live="polite">
      {expanded ? (
        <div className={styles.popover} role="list" aria-label="异步子代理任务列表">
          {orderedItems.map((item) => {
            const tone = statusTone(item.notice.status)
            const subagent = isSubagentNotice(item.notice)
            return (
              <div key={item.id} className={styles.row} role="listitem">
                <span className={`${styles.rowIcon} ${styles[tone]}`} aria-hidden="true">
                  {tone === 'success' ? (
                    <svg viewBox="0 0 16 16" focusable="false">
                      <path d="M3.3 8.3 6.4 11.2 12.6 5.2" />
                    </svg>
                  ) : tone === 'running' ? (
                    <span className={styles.rowDots}><i /><i /><i /></span>
                  ) : tone === 'adverse' ? (
                    <span className={styles.rowExclamation}>!</span>
                  ) : (
                    <span className={styles.rowDot} />
                  )}
                </span>
                <span className={styles.rowBody}>
                  <span className={styles.rowHead}>
                    <span className={`${styles.rowKind} ${subagent ? styles.rowKindAgent : styles.rowKindTool}`}>
                      {subagent ? '子智能体' : '后台工具'}
                    </span>
                    <span className={styles.rowTitle} title={item.notice.title || item.notice.agentName}>
                      {item.notice.title || item.notice.agentName || '子智能体'}
                    </span>
                  </span>
                  <span className={styles.rowPreview}>
                    {subagent && item.notice.agentName && item.notice.agentName !== 'general-purpose'
                      ? `${item.notice.agentName} · `
                      : ''}
                    {noticePreview(item.notice)}
                  </span>
                </span>
                <span className={styles.rowTime}>{formatSubagentTime(item)}</span>
              </div>
            )
          })}
        </div>
      ) : null}
      <button
        type="button"
        className={`${styles.pill} ${styles[pillTone]}`}
        aria-expanded={expanded}
        aria-label={pillLabel}
        onClick={() => setExpanded((value) => !value)}
      >
        {pillTone === 'running' ? (
          <span className={styles.dotGrid} aria-hidden="true">
            <i /><i /><i /><i /><i /><i /><i /><i /><i />
          </span>
        ) : pillTone === 'success' ? (
          <span className={styles.checkBadge} aria-hidden="true">
            <svg viewBox="0 0 16 16" focusable="false">
              <path d="M3.3 8.3 6.4 11.2 12.6 5.2" />
            </svg>
          </span>
        ) : (
          <span className={styles.adverseBadge} aria-hidden="true">!</span>
        )}
        <span>{pillLabel}</span>
        <svg
          className={`${styles.chevron} ${expanded ? styles.chevronOpen : ''}`}
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="m4.5 9.5 3.5-3 3.5 3" />
        </svg>
      </button>
    </div>
  )
}
