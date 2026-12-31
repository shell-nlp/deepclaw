'use client'

import { useEffect, useState } from 'react'

import chatStyles from '../../ChatInterface.module.css'
import { AGUI_BACKGROUND_TASK_DETAIL_API_PATH } from '../utils/constants'
import {
  formatSubagentElapsed,
  isRunningSubagentStatus,
  isSubagentNotice,
  subagentStatusLabel,
  subagentStatusTone,
} from '../utils/subagentTasks'
import type { AsyncSubagentNotice } from '../utils/types'
import type { RequestJson } from '../management/schedules'
import { MarkdownMessage } from './AssistantMessageBody'
import styles from './SubagentResultModal.module.css'

type BackgroundTaskDetail = {
  task_id: string
  status?: string
  agent_name?: string | null
  title?: string | null
  summary?: string | null
  error?: string | null
  result_text?: string | null
}

const CLOCK_INTERVAL_MS = 250

interface SubagentResultModalProps {
  notice: AsyncSubagentNotice
  startedAt?: number
  finishedAt?: number
  threadId?: string
  requestJson?: RequestJson
  onClose: () => void
}

/**
 * 展示后台任务或异步子智能体输出的对话框，结果正文按 Markdown 渲染。
 *
 * Args:
 *   notice: 当前任务通知。
 *   startedAt: 前端记录的启动时间戳。
 *   finishedAt: 前端记录的结束时间戳。
 *   threadId: 当前会话 ID，用于查询任务详情。
 *   requestJson: 带认证信息的接口请求函数。
 *   onClose: 关闭对话框的回调。
 */
export function SubagentResultModal({
  notice,
  startedAt,
  finishedAt,
  threadId,
  requestJson,
  onClose,
}: SubagentResultModalProps) {
  const [detail, setDetail] = useState<BackgroundTaskDetail | null>(null)
  const [loading, setLoading] = useState(Boolean(threadId && requestJson))
  const [error, setError] = useState('')
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const controller = new AbortController()
    if (!threadId || !requestJson) {
      setLoading(false)
      return () => controller.abort()
    }
    setLoading(true)
    setError('')
    setDetail(null)
    void requestJson<BackgroundTaskDetail>(
      AGUI_BACKGROUND_TASK_DETAIL_API_PATH(threadId, notice.taskId),
      { signal: controller.signal },
    )
      .then((response) => {
        if (controller.signal.aborted) return
        setDetail(response)
      })
      .catch((loadError: unknown) => {
        if (controller.signal.aborted) return
        setError(loadError instanceof Error ? loadError.message : '加载任务详情失败。')
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [notice.status, notice.taskId, requestJson, threadId])

  useEffect(() => {
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  const subagent = isSubagentNotice(notice)
  const title = notice.title || detail?.title || notice.agentName || '子智能体'
  const agentName = detail?.agent_name || notice.agentName
  const status = detail?.status || notice.status
  const tone = subagentStatusTone(status)
  const isRunning = isRunningSubagentStatus(status)
  const resultText = detail?.result_text?.trim() || ''
  const detailError = detail?.error?.trim() || ''
  const fallbackSummary = detail?.summary?.trim() || notice.summary?.trim() || ''

  useEffect(() => {
    if (!isRunning || startedAt === undefined) return
    setNow(Date.now())
    const timer = window.setInterval(() => {
      setNow(Date.now())
    }, CLOCK_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [isRunning, startedAt])

  const endTime = finishedAt ?? (isRunning ? now : undefined)
  const duration = startedAt !== undefined && endTime !== undefined && endTime >= startedAt
    ? formatSubagentElapsed(endTime - startedAt)
    : null

  const metaItems = [
    agentName && agentName !== 'general-purpose' ? agentName : null,
    duration ? `耗时 ${duration}` : null,
    notice.taskId ? `任务 ${notice.taskId}` : null,
  ].filter((item): item is string => Boolean(item))

  return (
    <div className={chatStyles.extensionDialogOverlay} onClick={onClose}>
      <section
        className={`${chatStyles.extensionDialog} ${styles.dialog}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="subagent-result-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className={styles.header}>
          <div className={styles.heading}>
            <div className={styles.eyebrow}>
              <span className={`${styles.kind} ${styles[`kind_${tone}`]}`}>
                {subagent ? '子智能体输出' : '后台工具输出'}
              </span>
              <span className={`${styles.status} ${styles[`status_${tone}`]}`}>
                <span className={styles.statusDot} aria-hidden="true" />
                {subagentStatusLabel(status)}
              </span>
            </div>
            <h3 id="subagent-result-title" className={styles.title}>{title}</h3>
            {metaItems.length > 0 ? (
              <div className={styles.meta}>
                {metaItems.map((item, index) => (
                  <span key={item} className={styles.metaItem} title={item}>
                    {index > 0 ? <span className={styles.metaSeparator} aria-hidden="true">·</span> : null}
                    <span className={styles.metaText}>{item}</span>
                  </span>
                ))}
              </div>
            ) : null}
          </div>
          <button
            type="button"
            className={styles.closeButton}
            onClick={onClose}
            aria-label="关闭子智能体输出"
            title="关闭 (Esc)"
          >
            <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
              <path d="m4 4 8 8m0-8-8 8" />
            </svg>
          </button>
        </header>

        <div className={styles.body}>
          {loading ? (
            <div className={styles.state} role="status">
              <span className={styles.spinner} aria-hidden="true" />
              <span>正在加载任务详情…</span>
            </div>
          ) : error ? (
            <div className={styles.errorCard} role="alert">
              <span className={styles.errorTitle}>加载失败</span>
              <span className={styles.errorText}>{error}</span>
            </div>
          ) : resultText ? (
            <div className={styles.resultPaper}>
              <MarkdownMessage content={resultText} normalizeCharts />
            </div>
          ) : detailError ? (
            <div className={styles.errorCard} role="alert">
              <span className={styles.errorTitle}>任务执行失败</span>
              <span className={styles.errorText}>{detailError}</span>
            </div>
          ) : fallbackSummary ? (
            <div className={styles.resultPaper}>
              <MarkdownMessage content={fallbackSummary} normalizeCharts />
            </div>
          ) : isRunning ? (
            <div className={styles.state} role="status">
              <span className={styles.spinner} aria-hidden="true" />
              <span>子智能体正在执行中，完成后可再次打开查看完整输出。</span>
            </div>
          ) : (
            <div className={styles.state}>
              <span>该任务已结束，没有可查看的详细输出。</span>
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
