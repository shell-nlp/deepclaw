'use client'

import { useEffect, useState } from 'react'

import chatStyles from '../../ChatInterface.module.css'
import { AGUI_BACKGROUND_TASK_DETAIL_API_PATH } from '../utils/constants'
import { isSubagentNotice, subagentStatusLabel } from '../utils/subagentTasks'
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

const RUNNING_STATUSES = new Set(['pending', 'running', 'waiting'])

interface SubagentResultModalProps {
  notice: AsyncSubagentNotice
  threadId?: string
  requestJson?: RequestJson
  onClose: () => void
}

/**
 * 展示后台任务（异步子智能体）的完整输出，正文按 Markdown 渲染。
 *
 * Args:
 *   notice: 当前任务通知数据。
 *   threadId: 当前会话 ID，用于查询任务详情。
 *   requestJson: 带认证信息的接口请求函数。
 *   onClose: 关闭弹窗回调。
 */
export function SubagentResultModal({
  notice,
  threadId,
  requestJson,
  onClose,
}: SubagentResultModalProps) {
  const [detail, setDetail] = useState<BackgroundTaskDetail | null>(null)
  const [loading, setLoading] = useState(Boolean(threadId && requestJson))
  const [error, setError] = useState('')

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
        setError(loadError instanceof Error ? loadError.message : '子智能体输出加载失败。')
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
  const resultText = detail?.result_text?.trim() || ''
  const detailError = detail?.error?.trim() || ''
  const fallbackSummary = detail?.summary?.trim() || notice.summary?.trim() || ''
  const isRunning = RUNNING_STATUSES.has(status)

  return (
    <div className={chatStyles.extensionDialogOverlay} onClick={onClose}>
      <section
        className={`${chatStyles.extensionDialog} ${styles.dialog}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="subagent-result-title"
        onClick={(event) => event.stopPropagation()}
      >
        <div className={chatStyles.extensionDialogHeader}>
          <div className={styles.heading}>
            <span className={styles.kind}>{subagent ? '子智能体输出' : '后台工具输出'}</span>
            <h3 id="subagent-result-title">{title}</h3>
          </div>
          <button
            type="button"
            className={chatStyles.extensionIconButton}
            onClick={onClose}
            aria-label="关闭子智能体输出"
          >
            ×
          </button>
        </div>
        <div className={styles.meta}>
          <span className={styles.status}>{subagentStatusLabel(status)}</span>
          {agentName && agentName !== 'general-purpose' ? (
            <span className={styles.metaItem}>{agentName}</span>
          ) : null}
          {notice.taskId ? <span className={styles.metaItem}>任务 {notice.taskId}</span> : null}
        </div>
        <div className={styles.body}>
          {loading ? (
            <p className={styles.state} role="status">正在加载子智能体输出…</p>
          ) : error ? (
            <p className={styles.error} role="alert">{error}</p>
          ) : resultText ? (
            <MarkdownMessage content={resultText} normalizeCharts />
          ) : detailError ? (
            <p className={styles.error} role="alert">{detailError}</p>
          ) : fallbackSummary ? (
            <MarkdownMessage content={fallbackSummary} normalizeCharts />
          ) : isRunning ? (
            <p className={styles.state} role="status">子智能体仍在执行中，完成后可重新打开查看最终输出。</p>
          ) : (
            <p className={styles.state}>该子智能体暂无可查看的输出。</p>
          )}
        </div>
      </section>
    </div>
  )
}
