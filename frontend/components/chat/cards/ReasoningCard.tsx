import styles from './ProcessSummary.module.css'
import type { ReasoningBlock } from '../utils/types'
import { formatDuration } from '../utils'

interface ReasoningCardProps {
  block: ReasoningBlock
  duration?: number
  is_processing?: boolean
}

/**
 * 默认折叠思考正文，以紧凑行展示预览和浏览器记录的耗时。
 *
 * Args:
 *   block: 思考分段。
 *   duration: 当前实时耗时，结束后使用分段保存值。
 *   is_processing: 当前助手消息是否仍在处理中。
 */
export function ReasoningCard({ block, duration = block.duration }: ReasoningCardProps) {
  const preview = block.content.replace(/\s+/g, ' ').trim().slice(0, 96)
  return (
    <details className={styles.reasoningContainer}>
      <summary className={styles.reasoningHeader}>
        <span className={styles.reasoningIconWrap} aria-hidden='true'>
          <svg
            className={styles.reasoningIcon}
            width='16'
            height='16'
            viewBox='0 0 24 24'
            fill='none'
            stroke='currentColor'
            strokeWidth='1.6'
            strokeLinecap='round'
            strokeLinejoin='round'
          >
            <circle cx='12' cy='12' r='1' />
            <path d='M20.2 20.2c2.04-2.03.02-7.36-4.5-11.9-4.54-4.52-9.87-6.54-11.9-4.5-2.04 2.03-.02 7.36 4.5 11.9 4.54 4.52 9.87 6.54 11.9 4.5Z' />
            <path d='M15.7 15.7c4.52-4.54 6.54-9.87 4.5-11.9-2.03-2.04-7.36-.02-11.9 4.5-4.52 4.54-6.54 9.87-4.5 11.9 2.03 2.04 7.36.02 11.9-4.5Z' />
          </svg>
        </span>
        <span className={styles.reasoningLabel}>思考</span>
        {preview ? <span className={styles.reasoningPreview} title={preview}>{preview}</span> : null}
        {duration !== undefined ? (
          <span className={styles.reasoningDuration}>{formatDuration(duration)}</span>
        ) : null}
        <svg
          className={styles.reasoningChevron}
          width='14'
          height='14'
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
      </summary>
      <div className={styles.reasoningContent}>{block.content}</div>
    </details>
  )
}