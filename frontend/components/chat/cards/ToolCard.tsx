'use client'

import { useEffect, useId, useRef, useState } from 'react'

import { formatDuration } from '../utils'
import type { ToolData } from '../utils/types'
import {
  get_tool_presentation,
  should_expand_tool,
} from '../utils/toolPresentation'
import { ToolIcon } from './ToolIcon'
import { ToolResultView } from './ToolResultView'
import styles from './ToolProcess.module.css'

interface ToolCardProps {
  toolData: ToolData
  duration?: number
}

/**
 * 渲染单次工具调用的紧凑行、状态、进度和可展开详情。
 *
 * Args:
 *   toolData: 当前工具调用数据。
 *   duration: 基于浏览器端时间计算的耗时。
 */
export function ToolCard({ toolData, duration }: ToolCardProps) {
  const presentation = get_tool_presentation(toolData)
  const status = presentation.status
  const default_open = should_expand_tool(toolData)
  const [expanded, set_expanded] = useState(default_open)
  const auto_open_key = useRef(status.status)
  const detail_id = useId()
  const has_result = presentation.result.has_output
  const progress = has_result ? undefined : toolData.progress
  const progress_total = progress?.total !== undefined && progress.total > 0
    ? progress.total
    : undefined
  const progress_value = progress_total !== undefined && progress
    ? Math.min(Math.max(progress.value, 0), progress_total)
    : undefined
  const progress_percent = progress_value !== undefined && progress_total !== undefined
    ? Math.round((progress_value / progress_total) * 100)
    : undefined
  const target = presentation.target

  useEffect(() => {
    const should_open = status.status === 'failed'
      || status.status === 'rejected'
      || status.status === 'awaiting_approval'
    if (should_open && auto_open_key.current !== status.status) {
      auto_open_key.current = status.status
      set_expanded(true)
    }
  }, [status.status])

  return (
    <div className={styles.toolRow} data-tool-status={status.status}>
      <button
        type='button'
        className={styles.toolRowHeader}
        aria-expanded={expanded}
        aria-controls={expanded ? detail_id : undefined}
        onClick={() => set_expanded((current) => !current)}
      >
        <span className={styles.toolRowIcon} data-tone={status.tone} aria-hidden='true'>
          <ToolIcon name={presentation.icon} />
        </span>
        <span className={styles.toolRowMain}>
          <span className={styles.toolName}>{presentation.label}</span>
          {target ? <span className={styles.toolTarget} title={target}>{target}</span> : null}
        </span>
        <span className={styles.toolStatusBadge} data-tone={status.tone} title={status.label}>
          <span className={styles.toolStatusDot} data-spinning={status.spinning} aria-hidden='true' />
          {status.label}
        </span>
        {duration !== undefined ? (
          <span className={styles.toolDuration}>{formatDuration(duration)}</span>
        ) : null}
        <svg
          className={styles.toolChevron}
          data-open={expanded}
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
      {progress ? (
        <div className={styles.toolProgress} aria-live='polite'>
          <div className={styles.toolProgressMeta}>
            <span className={styles.toolProgressMessage}>
              {progress.message || status.label}
            </span>
            {progress_percent !== undefined ? (
              <span className={styles.toolProgressPercent}>{progress_percent}%</span>
            ) : null}
          </div>
          <div
            className={styles.toolProgressTrack}
            role='progressbar'
            aria-label={progress.message || '工具执行进度'}
            aria-valuemin={progress_value !== undefined ? 0 : undefined}
            aria-valuenow={progress_value}
            aria-valuemax={progress_total}
            aria-valuetext={progress.message || undefined}
          >
            <span
              className={progress_percent === undefined
                ? styles.toolProgressIndeterminate
                : styles.toolProgressValue}
              style={progress_percent === undefined ? undefined : { width: `${progress_percent}%` }}
            />
          </div>
        </div>
      ) : null}
      {expanded ? (
        <div id={detail_id} className={styles.toolRowDetails}>
          <ToolResultView tool_data={toolData} presentation={presentation} />
        </div>
      ) : null}
    </div>
  )
}