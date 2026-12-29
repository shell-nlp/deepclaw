import styles from '../../ChatInterface.module.css'

/**
 * 渲染输入框内的已选技能标签。
 *
 * Args:
 *   name: 技能名称。
 *   onRemove: 移除该技能的回调。
 */
export function ComposerSkillChip({
  name,
  onRemove,
}: {
  name: string
  onRemove: () => void
}) {
  return (
    <button
      type="button"
      className={`${styles.skillChip} ${styles.composerSkillChip}`}
      aria-label={`移除技能 ${name}`}
      title={`点击移除技能 ${name}`}
      onMouseDown={(event) => event.preventDefault()}
      onClick={onRemove}
    >
      <svg
        className={styles.skillChipIcon}
        aria-hidden="true"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.8"
      >
        <path d="M12 3 4.5 7.5v9L12 21l7.5-4.5v-9L12 3Z" />
        <path d="M4.5 7.5 12 12l7.5-4.5M12 12v9" />
      </svg>
      <span className={styles.skillChipName}>{name}</span>
    </button>
  )
}
