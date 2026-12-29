import styles from '../../ChatInterface.module.css'

/**
 * 渲染登录状态确认期间的全屏启动占位页。
 *
 * Args:
 *   无。
 */
export function AuthBootScreen() {
  return (
    <div className={styles.authBootScreen} role="status" aria-live="polite">
      <div className={styles.authBootBrand}>
        <img src="/logo-mark.png" alt="" aria-hidden="true" />
        <strong>DeepClaw</strong>
      </div>
      <p>正在检查登录状态...</p>
    </div>
  )
}
