'use client'

import { useEffect, useId, useRef, useState } from 'react'

import type { ToolData } from '../utils/types'
import {
  get_tool_presentation,
  should_expand_tool_run,
  summarize_tool_run,
} from '../utils/toolPresentation'
import { ToolCard } from './ToolCard'
import { ToolIcon } from './ToolIcon'
import styles from './ToolProcess.module.css'

interface ToolRunCardProps {
  tools: ToolData[]
  durations?: Record<string, number | undefined>
  is_processing: boolean
}

/**
 * 将连续工具调用渲染成可展开的运行组，展示实时摘要与失败提醒。
 *
 * Args:
 *   tools: 当前连续工具调用列表。
 *   durations: 按 toolCallId 索引的浏览器端耗时。
 *   is_processing: 当前助手消息是否仍在处理中。
 */
export function ToolRunCard({ tools, durations, is_processing }: ToolRunCardProps) {
  const summary = summarize_tool_run(tools, is_processing)
  const default_open = should_expand_tool_run(tools) || summary.failure_count > 0
  const [open, set_open] = useState(default_open)
  const was_attention = useRef(default_open || summary.has_attention)
  const body_id = useId()
  const first_tool = tools[0]
  const icon = first_tool ? get_tool_presentation(first_tool).icon : 'wrench'
  const title = summary.label || '工具调用'

  useEffect(() => {
    if (summary.has_attention && !was_attention.current) {
      set_open(true)
    }
    was_attention.current = summary.has_attention
  }, [summary.has_attention])

  if (tools.length === 0) return null
  if (tools.length === 1) {
    const only_tool = tools[0]
    return (
      <ToolCard
        toolData={only_tool}
        duration={durations?.[only_tool.toolCall.id]}
      />
    )
  }

  return (
    <section className={styles.toolRun} data-tone={summary.tone}>
      <button
        type='button'
        className={styles.toolRunHeader}
        aria-expanded={open}
        aria-controls={body_id}
        onClick={() => set_open((current) => !current)}
      >
        <span className={styles.toolRunIcon} data-tone={summary.tone} aria-hidden='true'>
          <ToolIcon name={icon} />
        </span>
        <span className={styles.toolRunTitle} title={title}>{title}</span>
        {summary.failure_count > 0 ? (
          <span className={styles.toolRunMeta} data-tone='danger'>
            失败 {summary.failure_count}
          </span>
        ) : summary.attention_count > 0 ? (
          <span className={styles.toolRunMeta} data-tone='warning'>
            需关注 {summary.attention_count}
          </span>
        ) : null}
        <svg
          className={styles.toolRunChevron}
          data-open={open}
          aria-hidden='true'
          viewBox='0 0 16 16'
          fill='none'
          stroke='currentColor'
          strokeWidth='1.5'
          strokeLinecap='round'
          strokeLinejoin='round'
        >
          <path d='m6 3.8 3.7 4.2L6 12.2' />
        </svg>
      </button>
      <div id={body_id} className={styles.toolRunBody} hidden={!open}>
        {tools.map((tool) => (
          <ToolCard
            key={tool.toolCall.id}
            toolData={tool}
            duration={durations?.[tool.toolCall.id]}
          />
        ))}
      </div>
    </section>
  )
}