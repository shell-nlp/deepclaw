import { useId } from 'react'

import styles from '../../ChatInterface.module.css'
import type { AgentRuntimeMode } from '../utils/types'

interface RuntimeModePickerProps {
  value: AgentRuntimeMode
  disabled?: boolean
  locked?: boolean
  onChange: (mode: AgentRuntimeMode) => void
}

/** 渲染 Thread 新建阶段的运行模式切换器。Args: value 当前模式, disabled 是否禁用, locked 是否已被现有会话锁定, onChange 切换回调。 */
export function RuntimeModePicker({
  value,
  disabled = false,
  locked = false,
  onChange,
}: RuntimeModePickerProps) {
  const tooltipId = useId()
  const currentLabel = value === 'deep' ? '深度' : '轻量'
  const tooltip = locked
    ? `当前会话已固定为${currentLabel}模式，开启新对话后可切换。深度模式包含文件系统、技能、计划和任务工具。`
    : null

  return (
    <div
      className={styles.runtimeModePickerWrap}
      tabIndex={locked ? 0 : undefined}
      aria-describedby={locked ? tooltipId : undefined}
    >
      <div className={styles.runtimeModePicker} role="radiogroup" aria-label="新会话运行模式">
        <button
          type="button"
          role="radio"
          aria-checked={value === 'standard'}
          className={value === 'standard' ? styles.runtimeModeOptionActive : styles.runtimeModeOption}
          disabled={disabled}
          title={locked ? undefined : '轻量模式：不加载 DeepAgent 文件系统，适合普通问答和轻量工具调用'}
          onClick={() => onChange('standard')}
        >
          轻量
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={value === 'deep'}
          className={value === 'deep' ? styles.runtimeModeOptionActive : styles.runtimeModeOption}
          disabled={disabled}
          title={locked ? undefined : '深度模式：包含文件系统、技能、计划和任务工具，适合复杂任务'}
          onClick={() => onChange('deep')}
        >
          深度
        </button>
      </div>
      {tooltip ? (
        <span id={tooltipId} role="tooltip" className={styles.runtimeModeTooltip}>
          {tooltip}
        </span>
      ) : null}
    </div>
  )
}