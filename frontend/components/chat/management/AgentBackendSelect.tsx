'use client'

import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import styles from './AgentBackendSelect.module.css'

export type AgentBackendSelectOption<T extends string> = {
  value: T
  label: string
  summary: string
}

type PanelPosition = {
  top: number
  left: number
  width: number
  maxHeight: number
  openDown: boolean
}

type Props<T extends string> = {
  options: AgentBackendSelectOption<T>[]
  value: T
  disabled?: boolean
  ariaLabel?: string
  onChange: (value: T) => void
}

/**
 * 计算下拉面板相对视口的位置。
 *
 * Args:
 *   bounds: 触发按钮的屏幕边界。
 *   option_count: 选项数量，用于估算面板高度。
 */
function resolve_panel_position(bounds: DOMRect, option_count: number): PanelPosition {
  const viewport_margin = 12
  const available_width = Math.max(0, window.innerWidth - viewport_margin * 2)
  const width = Math.min(Math.max(bounds.width, 240), available_width)
  const left = Math.max(viewport_margin, Math.min(bounds.left, window.innerWidth - width - viewport_margin))
  const estimated_height = option_count * 62 + 12
  const space_below = window.innerHeight - bounds.bottom - viewport_margin
  const space_above = bounds.top - viewport_margin
  const open_down = space_below >= estimated_height || space_below >= space_above

  return open_down
    ? {
        top: bounds.bottom + 8,
        left,
        width,
        maxHeight: Math.max(120, space_below),
        openDown: true,
      }
    : {
        top: bounds.top - 8,
        left,
        width,
        maxHeight: Math.max(120, space_above),
        openDown: false,
      }
}

/**
 * 渲染带说明文字的圆角下拉选择器。
 *
 * Args:
 *   options: 可选项列表。
 *   value: 当前选中值。
 *   disabled: 是否禁用选择。
 *   ariaLabel: 无障碍标签。
 *   onChange: 选中项变化回调。
 */
export function AgentBackendSelect<T extends string>({
  options,
  value,
  disabled,
  ariaLabel,
  onChange,
}: Props<T>) {
  const panel_id = useId()
  const trigger_ref = useRef<HTMLButtonElement>(null)
  const panel_ref = useRef<HTMLDivElement>(null)
  const [position, set_position] = useState<PanelPosition | null>(null)
  const open = position !== null
  const selected = options.find((option) => option.value === value) ?? options[0]

  useEffect(() => {
    if (!open) return

    const selected_option = panel_ref.current?.querySelector<HTMLButtonElement>(
      '[role="option"][aria-selected="true"]'
    )
    selected_option?.focus({ preventScroll: true })

    const dismiss_outside = (event: PointerEvent) => {
      const target = event.target
      if (
        target instanceof Node &&
        !panel_ref.current?.contains(target) &&
        !trigger_ref.current?.contains(target)
      ) {
        set_position(null)
      }
    }

    const dismiss_on_escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      set_position(null)
      trigger_ref.current?.focus()
    }

    const reposition = () => {
      const bounds = trigger_ref.current?.getBoundingClientRect()
      if (bounds) set_position(resolve_panel_position(bounds, options.length))
    }

    document.addEventListener('pointerdown', dismiss_outside)
    document.addEventListener('keydown', dismiss_on_escape)
    window.addEventListener('resize', reposition)
    window.addEventListener('scroll', reposition, true)
    return () => {
      document.removeEventListener('pointerdown', dismiss_outside)
      document.removeEventListener('keydown', dismiss_on_escape)
      window.removeEventListener('resize', reposition)
      window.removeEventListener('scroll', reposition, true)
    }
  }, [open, options.length])

  return (
    <>
      <button
        type="button"
        ref={trigger_ref}
        className={styles.trigger}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? panel_id : undefined}
        onClick={(event) => {
          if (open) {
            set_position(null)
            return
          }
          set_position(resolve_panel_position(event.currentTarget.getBoundingClientRect(), options.length))
        }}
      >
        <span className={styles.triggerText}>
          <strong>{selected?.label}</strong>
          {selected?.summary ? <small>{selected.summary}</small> : null}
        </span>
        <span aria-hidden="true" className={`${styles.chevron} ${open ? styles.chevronOpen : ''}`} />
      </button>

      {position &&
        createPortal(
          <div
            ref={panel_ref}
            id={panel_id}
            role="listbox"
            aria-label={ariaLabel}
            className={`${styles.panel} ${position.openDown ? styles.panelDown : styles.panelUp}`}
            style={{
              top: position.top,
              left: position.left,
              width: position.width,
              maxHeight: position.maxHeight,
            }}
            onKeyDown={(event) => {
              const option_elements = Array.from(
                panel_ref.current?.querySelectorAll<HTMLButtonElement>('[role="option"]') ?? []
              )
              const current_index = option_elements.indexOf(
                document.activeElement as HTMLButtonElement
              )
              if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault()
                const delta = event.key === 'ArrowDown' ? 1 : -1
                const next_index =
                  (Math.max(0, current_index) + delta + option_elements.length) %
                  option_elements.length
                option_elements[next_index]?.focus()
              } else if (event.key === 'Home' || event.key === 'End') {
                event.preventDefault()
                option_elements[event.key === 'Home' ? 0 : option_elements.length - 1]?.focus()
              }
            }}
          >
            {options.map((option) => (
              <button
                key={option.value}
                type="button"
                role="option"
                aria-selected={option.value === value}
                className={styles.option}
                onClick={() => {
                  onChange(option.value)
                  set_position(null)
                  trigger_ref.current?.focus()
                }}
              >
                <span className={styles.optionText}>
                  <strong>{option.label}</strong>
                  <small>{option.summary}</small>
                </span>
                <span aria-hidden="true" className={styles.check}>
                  {option.value === value ? '✓' : ''}
                </span>
              </button>
            ))}
          </div>,
          document.body
        )}
    </>
  )
}
