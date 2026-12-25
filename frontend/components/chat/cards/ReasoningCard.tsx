import styles from '../../ChatInterface.module.css'
import type { ReasoningBlock } from '../utils/types'
import { formatDuration } from '../utils'

interface ReasoningCardProps {
  block: ReasoningBlock
  duration?: number
}

/**
 * 默认折叠思考正文，并在标题上显示浏览器记录的耗时。
 *
 * Args:
 *   block: 思考分段。
 *   duration: 当前实时耗时，结束后使用分段保存值。
 */
export function ReasoningCard({ block, duration = block.duration }: ReasoningCardProps) {

  return (
    <details className={styles.reasoningContainer}>
      <summary className={styles.reasoningHeader}>
        <span className={styles.reasoningPill}>
          <svg
            className={styles.reasoningIcon}
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="1" />
            <path d="M20.2 20.2c2.04-2.03.02-7.36-4.5-11.9-4.54-4.52-9.87-6.54-11.9-4.5-2.04 2.03-.02 7.36 4.5 11.9 4.54 4.52 9.87 6.54 11.9 4.5Z" />
            <path d="M15.7 15.7c4.52-4.54 6.54-9.87 4.5-11.9-2.03-2.04-7.36-.02-11.9 4.5-4.52 4.54-6.54 9.87-4.5 11.9 2.03 2.04 7.36.02 11.9-4.5Z" />
          </svg>
          <span className={styles.reasoningLabel}>思考</span>
          {duration !== undefined && (
            <span className={styles.reasoningDuration}>{formatDuration(duration)}</span>
          )}
        </span>
        <svg
          className={styles.reasoningChevron}
          width="17"
          height="17"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <polyline points="9 6 15 12 9 18" />
        </svg>
      </summary>
      <div className={styles.reasoningContent}>{block.content}</div>
    </details>
  )
}
