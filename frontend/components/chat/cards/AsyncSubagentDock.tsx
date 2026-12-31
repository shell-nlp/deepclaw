'use client'

import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

import type { RequestJson } from '../management/schedules'
import { AGUI_BACKGROUND_TASK_CANCEL_API_PATH } from '../utils/constants'
import {
  formatSubagentElapsed,
  isRunningSubagentStatus,
  isSubagentNotice,
  subagentStatusLabel,
  subagentStatusTone,
  type SubagentStatusTone,
} from '../utils/subagentTasks'
import type { AsyncSubagentNotice } from '../utils/types'
import { SubagentResultModal } from './SubagentResultModal'
import styles from './AsyncSubagentDock.module.css'

export type AsyncSubagentItem = {
  id: string
  createdAt?: number
  startedAt?: number
  finishedAt?: number
  notice: AsyncSubagentNotice
}

type TaskOverride = AsyncSubagentNotice & {
  finishedAt?: number
}

type BackgroundTaskCancelResponse = {
  task_id?: string
  status?: string
  summary?: string | null
  error?: string | null
}


const RUNNING_STATUSES = new Set(['pending', 'running', 'waiting'])
const ADVERSE_STATUSES = new Set(['error', 'timeout', 'cancelled'])
const CLOCK_INTERVAL_MS = 250

/**
 * 计算任务展示耗时，以浏览器时间为准。
 *
 * 只有前端记录到 startedAt 后才展示耗时；历史数据没有前端计时时不伪造。
 *
 * Args:
 *   item: 异步子代理展示项。
 *   now: 当前浏览器时间戳。
 */
function formatSubagentDuration(item: AsyncSubagentItem, now: number): string | null {
  if (item.startedAt === undefined) return null
  const finishedAt = item.finishedAt
  const endTime = finishedAt ?? (isRunningSubagentStatus(item.notice.status) ? now : undefined)
  if (endTime === undefined || endTime < item.startedAt) return null
  return formatSubagentElapsed(endTime - item.startedAt)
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
    case 'running':
    case 'waiting':
    case 'success':
    case 'error':
    case 'timeout':
    case 'cancelled':
      return subagentStatusLabel(notice.status)
    default:
      return '任务状态更新'
  }
}

/**
 * 判断任务状态对应的视觉色调。
 *
 * Args:
 *   status: Agent Protocol 任务状态。
 */
function statusTone(status: string): SubagentStatusTone {
  return subagentStatusTone(status)
}

/**
 * 渲染类似 Orca 的子代理运行状态浮层。
 *
 * Args:
 *   items: 当前会话中的异步子代理任务列表。
 *   initialExpanded: 是否默认展开任务列表。
 *   threadId: 当前会话 ID，用于查询任务完整输出。
 *   requestJson: 带认证信息的接口请求函数。
 */
export function AsyncSubagentDock({
  items,
  initialExpanded = false,
  threadId,
  requestJson,
}: {
  items: AsyncSubagentItem[]
  initialExpanded?: boolean
  threadId?: string
  requestJson?: RequestJson
}) {
  const [expanded, setExpanded] = useState(initialExpanded)
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null)
  const [taskOverrides, setTaskOverrides] = useState<Record<string, TaskOverride>>({})
  const [stoppingTaskIds, setStoppingTaskIds] = useState<Set<string>>(new Set())
  const [stopError, setStopError] = useState('')
  const hasRunning = items.some((item) => isRunningSubagentStatus(item.notice.status))
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!hasRunning) return
    setNow(Date.now())
    const timer = window.setInterval(() => {
      setNow(Date.now())
    }, CLOCK_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [hasRunning])
  if (items.length === 0) return null
  const displayItems = items.map((item) => {
    const override = taskOverrides[item.notice.taskId]
    if (!override) return item
    return {
      ...item,
      notice: override,
      ...(item.startedAt !== undefined ? { startedAt: item.startedAt } : {}),
      finishedAt: item.finishedAt ?? override.finishedAt,
    }
  })
  const selectedItem = selectedTaskId
    ? displayItems.find((item) => item.notice.taskId === selectedTaskId) ?? null
    : null
  const selectedNotice = selectedItem?.notice ?? null

  const stopTask = async (notice: AsyncSubagentNotice) => {
    if (!threadId || !requestJson || stoppingTaskIds.has(notice.taskId)) return
    setStopError('')
    setStoppingTaskIds((previous) => new Set(previous).add(notice.taskId))
    try {
      const response = await requestJson<BackgroundTaskCancelResponse>(
        AGUI_BACKGROUND_TASK_CANCEL_API_PATH(threadId, notice.taskId),
        { method: 'POST' },
      )
      const status = typeof response.status === 'string' && response.status
        ? response.status
        : 'cancelled'
      const summary = (typeof response.error === 'string' && response.error.trim())
        || (typeof response.summary === 'string' && response.summary.trim())
        || notice.summary
      setTaskOverrides((previous) => ({
        ...previous,
        [notice.taskId]: {
          ...previous[notice.taskId],
          ...notice,
          status,
          ...(summary ? { summary } : {}),
          ...(!isRunningSubagentStatus(status) ? { finishedAt: Date.now() } : {}),
        },
      }))
    } catch (error: unknown) {
      setStopError(error instanceof Error ? error.message : '停止子智能体失败，请稍后重试。')
    } finally {
      setStoppingTaskIds((previous) => {
        const next = new Set(previous)
        next.delete(notice.taskId)
        return next
      })
    }
  }

  const runningCount = displayItems.filter((item) => RUNNING_STATUSES.has(item.notice.status)).length
  const adverseCount = displayItems.filter((item) => ADVERSE_STATUSES.has(item.notice.status)).length
  const completedCount = displayItems.filter((item) => item.notice.status === 'success').length
  const orderedItems = [...displayItems].sort((a, b) =>
    (b.startedAt ?? b.createdAt ?? 0) - (a.startedAt ?? a.createdAt ?? 0)
  )

  const basePillLabel = runningCount > 0
    ? `${runningCount} 个运行中`
    : adverseCount > 0
      ? `${adverseCount} 个需注意`
      : completedCount > 0
        ? `${completedCount} 个已完成`
        : `${displayItems.length} 个已结束`
  const allSubagents = displayItems.every((item) => isSubagentNotice(item.notice))
  const pillLabel = allSubagents ? `子智能体 · ${basePillLabel}` : basePillLabel
  const pillTone = runningCount > 0 ? 'running' : adverseCount > 0 ? 'adverse' : 'success'

  return (
    <div className={styles.dock} role="status" aria-live="polite">
      {expanded ? (
        <div className={styles.popover} role="list" aria-label="异步子代理任务列表">
          {orderedItems.map((item) => {
            const notice = item.notice
            const tone = statusTone(notice.status)
            const subagent = isSubagentNotice(notice)
            const stopping = stoppingTaskIds.has(notice.taskId)
            const canStop = RUNNING_STATUSES.has(notice.status) && Boolean(threadId && requestJson)
            return (
              <div key={item.id} className={styles.row} role="listitem">
                <button
                  type="button"
                  className={styles.rowButton}
                  title="查看输出"
                  aria-label={`查看 ${notice.title || notice.agentName || '子智能体'} 的输出`}
                  onClick={() => setSelectedTaskId(notice.taskId)}
                >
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
                  <span className={styles.rowHead}>
                    <span className={`${styles.rowKind} ${subagent ? styles.rowKindAgent : styles.rowKindTool}`}>
                      {subagent ? '子智能体' : '后台工具'}
                    </span>
                    <span className={styles.rowTitle} title={notice.title || notice.agentName}>
                      {notice.title || notice.agentName || '子智能体'}
                    </span>
                    <span className={styles.rowPreview}>
                      {subagent && notice.agentName && notice.agentName !== 'general-purpose'
                        ? `${notice.agentName} · `
                        : ''}
                      {noticePreview(notice)}
                    </span>
                  </span>
                  <span className={styles.rowTime}>
                    {formatSubagentDuration(item, now) ?? ''}
                  </span>
                </button>
                {canStop ? (
                  <button
                    type="button"
                    className={styles.stopButton}
                    title={subagent ? '停止子智能体' : '停止后台任务'}
                    aria-label={`停止 ${notice.title || notice.agentName || '子智能体'}`}
                    disabled={stopping}
                    onClick={() => void stopTask(notice)}
                  >
                    {stopping ? '停止中…' : '停止'}
                  </button>
                ) : null}
              </div>
            )
          })}
          {stopError ? (
            <p className={styles.stopError} role="alert">{stopError}</p>
          ) : null}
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
      {selectedNotice && typeof document !== 'undefined'
        ? createPortal(
          <SubagentResultModal
            notice={selectedNotice}
            startedAt={selectedItem?.startedAt}
            finishedAt={selectedItem?.finishedAt}
            threadId={threadId}
            requestJson={requestJson}
            onClose={() => setSelectedTaskId(null)}
          />,
          document.body,
        )
        : null}
    </div>
  )
}
