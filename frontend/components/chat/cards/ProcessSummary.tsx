import { useEffect, useState } from 'react'

import styles from './ProcessSummary.module.css'
import type { Message, ReasoningBlock, ToolData } from '../utils/types'
import { formatDuration } from '../utils'
import { getAssistantMessageItems } from '../utils/assistantMessage'
import {
  build_process_groups,
  get_tool_activity_label,
} from '../utils/toolPresentation'
import { ReasoningCard } from './ReasoningCard'
import { ToolRunCard } from './ToolRunCard'

interface ProcessSummaryProps {
  msg: Message
  reasoningBlocks: ReasoningBlock[]
  toolCallDurations?: Record<string, number>
  isProcessing: boolean
}

/**
 * 展示 AI 消息的推理和工具调用过程，并允许用户展开查看完整过程。
 *
 * Args:
 *   msg: 当前 AI 消息及其过程数据。
 *   reasoningBlocks: 当前消息的推理分段。
 *   toolCallDurations: 基于浏览器端时间计算的工具调用耗时映射。
 *   isProcessing: 当前消息是否仍在处理中。
 */
export function ProcessSummary({
  msg,
  reasoningBlocks,
  toolCallDurations,
  isProcessing,
}: ProcessSummaryProps) {
  const assistantItems = getAssistantMessageItems(msg)
  const tool_by_id = new Map<string, ToolData>(
    (msg.toolData || []).map((tool) => [tool.toolCall.id, tool])
  )
  const visible_items = assistantItems.filter((item) => {
    if (item.type === 'reasoning') {
      return reasoningBlocks.some((block) =>
        block.id === item.reasoningBlockId && block.content.trim()
      )
    }
    if (item.type === 'tool') return tool_by_id.has(item.toolCallId)
    return true
  })
  const processItems = visible_items.filter(
    (item) => item.type === 'reasoning' || item.type === 'tool'
  )
  const reasoningCount = processItems.filter((item) => item.type === 'reasoning').length
  const toolCount = processItems.filter((item) => item.type === 'tool').length
  const summary = [
    reasoningCount > 0 ? `${reasoningCount} 段思考` : '',
    toolCount > 0 ? `${toolCount} 个工具调用` : '',
  ]
    .filter(Boolean)
    .join(' · ')
  const [now, setNow] = useState(() => Date.now())
  const total_duration =
    msg.duration ??
    (msg.startedAt !== undefined ? Math.max(0, now - msg.startedAt) : 0)
  const has_frontend_timing =
    msg.duration !== undefined || msg.startedAt !== undefined
  const duration_summary = has_frontend_timing
    ? `总耗时 ${formatDuration(total_duration)}`
    : ''
  const process_meta = [summary, duration_summary].filter(Boolean).join(' · ')

  /**
   * 使用浏览器时钟显示工具执行耗时，人工等待期间不计时。
   *
   * Args:
   *   tool_call_id: 工具调用标识。
   */
  const get_tool_duration = (tool_call_id: string): number | undefined => {
    const tool = tool_by_id.get(tool_call_id)
    if (!tool || tool.approvalStatus === 'pending' || tool.approvalStatus === 'rejected') return undefined
    if (tool.duration !== undefined) return tool.duration
    const has_result = tool.toolOutput?.some((output) => output.kind !== 'decision')
    if (isProcessing && !has_result && tool.startedAt !== undefined) {
      return Math.max(0, now - tool.startedAt)
    }
    return undefined
  }

  const durations_by_tool_id: Record<string, number | undefined> = {}
  for (const tool of msg.toolData || []) {
    const duration = get_tool_duration(tool.toolCall.id)
    if (duration !== undefined) durations_by_tool_id[tool.toolCall.id] = duration
  }

  useEffect(() => {
    if (!isProcessing) return
    setNow(Date.now())
    const timer = window.setInterval(() => {
      setNow(Date.now())
    }, 1000)
    return () => window.clearInterval(timer)
  }, [isProcessing, msg.startedAt])

  const latest_item = assistantItems.at(-1)
  const latest_tool = latest_item?.type === 'tool'
    ? tool_by_id.get(latest_item.toolCallId)
    : undefined
  let activity_label = '已完成'
  if (isProcessing) {
    activity_label = '正在处理中...'
    if (latest_item?.type === 'content') activity_label = '正在生成回答'
    if (latest_item?.type === 'reasoning') activity_label = '正在思考'
    if (latest_tool) activity_label = get_tool_activity_label(latest_tool)
  }
  const process_groups = build_process_groups(visible_items, tool_by_id)
  const has_process = processItems.length > 0
  const show_completed_request = !isProcessing && msg.thinkingRequest === 'completed'

  const header_status = (
    <>
      <span
        className={`${styles.processSummaryStatus} ${
          isProcessing ? styles.processSummaryStatusActive : ''
        }`}
        data-tone={isProcessing ? 'active' : 'done'}
        aria-hidden='true'
      />
      <span
        className={`${styles.processSummaryLabel} ${
          isProcessing ? styles.processSummaryLabelActive : ''
        }`}
      >
        执行过程
      </span>
      <span
        className={`${styles.processSummaryActivity} ${
          isProcessing ? styles.processSummaryActivityActive : ''
        }`}
        aria-live='polite'
      >
        {activity_label}
      </span>
      {process_meta ? <span className={styles.processSummaryMeta}>{process_meta}</span> : null}
    </>
  )

  if (!has_process && !show_completed_request) {
    return isProcessing ? (
      <div className={styles.processSummaryWaiting} role='status'>{header_status}</div>
    ) : null
  }

  return (
    <details className={styles.processSummary}>
      <summary className={styles.processSummaryHeader}>
        <svg
          className={styles.processSummaryChevron}
          viewBox='0 0 16 16'
          fill='none'
          stroke='currentColor'
          strokeWidth='1.5'
          strokeLinecap='round'
          strokeLinejoin='round'
          aria-hidden='true'
        >
          <path d='m6 3.8 3.7 4.2L6 12.2' />
        </svg>
        {header_status}
        <span className={styles.srOnly}>
          <span className={styles.processWhenClosed}>查看执行过程</span>
          <span className={styles.processWhenOpen}>收起执行过程</span>
        </span>
      </summary>
      <div className={styles.processSummaryDetails}>
        {!has_process && (
          <p className={styles.processEmpty}>本次未返回思考内容，也没有调用工具。</p>
        )}
        {process_groups.map((group) => {
          if (group.kind === 'reasoning') {
            const block = reasoningBlocks.find((item) => item.id === group.reasoning_block_id)
            return block ? (
              <ReasoningCard
                key={group.id}
                block={block}
                duration={block.duration ?? (isProcessing && block.startedAt !== undefined
                  ? Math.max(0, now - block.startedAt) : undefined)}
                is_processing={isProcessing}
              />
            ) : null
          }
          return (
            <ToolRunCard
              key={group.id}
              tools={group.tools}
              durations={durations_by_tool_id}
              is_processing={isProcessing}
            />
          )
        })}
      </div>
    </details>
  )
}