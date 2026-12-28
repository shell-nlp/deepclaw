import styles from '../../ChatInterface.module.css'
import type { ContextCompressionState } from '../utils/types'

/**
 * 将原始 Token 数格式化为紧凑展示文本。
 *
 * Args:
 *   value: 待格式化的 Token 数。
 */
export function formatCompressionTokens(value?: number): string {
  if (value === undefined || !Number.isFinite(value) || value < 0) return ''
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1).replace(/\.0$/, '')}m`
  }
  if (value >= 1_000) {
    return `${(value / 1_000).toFixed(1).replace(/\.0$/, '')}k`
  }
  return String(Math.round(value))
}

/**
 * 展示上下文压缩的进行中、完成或失败状态。
 *
 * Args:
 *   state: 当前回答关联的上下文压缩状态。
 */
export function ContextCompressionNotice({ state }: { state: ContextCompressionState }) {
  const before = formatCompressionTokens(state.beforeTokens)
  const after = formatCompressionTokens(state.afterTokens)
  const text = state.status === 'running'
    ? '正在压缩上下文…'
    : state.status === 'failed'
      ? '上下文整理失败'
      : state.status === 'unchanged'
        ? '当前上下文无需压缩'
        : before && after
          ? `上下文已压缩 · ${before} → ${after} token`
          : '上下文已压缩'

  return (
    <div className={styles.contextCompressionNotice} data-status={state.status} role="status" aria-live="polite">
      <span className={styles.contextCompressionRule} aria-hidden="true" />
      <span className={styles.contextCompressionLabel}>
        <svg className={styles.contextCompressionIcon} viewBox="0 0 20 20" fill="none" stroke="currentColor"
          strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M7.6 4.6H4.2v3.2M12.4 15.4h3.4v-3.2" />
          <path d="m4.2 7.8 3.1-3.1M15.8 12.2l-3.1 3.1" />
          <path d="M8.2 10h3.6" />
        </svg>
        <span>{text}</span>
      </span>
      <span className={styles.contextCompressionRule} aria-hidden="true" />
    </div>
  )
}