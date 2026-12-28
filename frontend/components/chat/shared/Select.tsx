'use client'

import { useCallback } from 'react'
import { createPortal } from 'react-dom'

import { useDropdownPanel } from './useDropdownPanel'
import type { DropdownPanelPosition } from './useDropdownPanel'
import styles from './Select.module.css'

export type SelectOption<T extends string = string> = {
  value: T
  label: string
  description?: string
  disabled?: boolean
}

export type SelectGroup<T extends string = string> = {
  label: string
  options: SelectOption<T>[]
}

type Props<T extends string> = {
  value: T
  options?: SelectOption<T>[]
  groups?: SelectGroup<T>[]
  disabled?: boolean
  id?: string
  ariaLabel?: string
  title?: string
  className?: string
  showSelectedDescription?: boolean
  onChange: (value: T) => void
}

/**
 * 计算通用下拉面板相对视口的位置。
 *
 * Args:
 *   bounds: 触发按钮的屏幕边界。
 *   option_count: 选项总数。
 *   group_count: 分组标题数量。
 *   has_description: 选项是否包含说明文字。
 */
function resolve_panel_position(
  bounds: DOMRect,
  option_count: number,
  group_count: number,
  has_description: boolean
): DropdownPanelPosition {
  const viewport_margin = 12
  const available_width = Math.max(0, window.innerWidth - viewport_margin * 2)
  const width = Math.min(Math.max(bounds.width, 180), available_width)
  const left = Math.max(viewport_margin, Math.min(bounds.left, window.innerWidth - width - viewport_margin))
  const estimated_height =
    option_count * (has_description ? 62 : 40) + group_count * 28 + 12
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
 * 渲染统一风格的圆角下拉选择器，支持选项说明与分组。
 *
 * Args:
 *   value: 当前选中值。
 *   options: 无分组的选项列表。
 *   groups: 分组选项列表。
 *   disabled: 是否禁用选择。
 *   id: 触发按钮元素 ID，供表单标签关联。
 *   ariaLabel: 无障碍标签。
 *   title: 触发按钮悬停提示。
 *   className: 追加到触发按钮的样式类名。
 *   showSelectedDescription: 是否在触发按钮中显示选中项说明。
 *   onChange: 选中值变化回调。
 */
export function Select<T extends string>({
  value,
  options,
  groups,
  disabled,
  id,
  ariaLabel,
  title,
  className,
  showSelectedDescription,
  onChange,
}: Props<T>) {
  const flat_options = [
    ...(options ?? []),
    ...(groups ?? []).flatMap((group) => group.options),
  ]
  const selected = flat_options.find((option) => option.value === value)
  const has_description = flat_options.some((option) => Boolean(option.description))
  const resolve_position = useCallback(
    (bounds: DOMRect) =>
      resolve_panel_position(bounds, flat_options.length, groups?.length ?? 0, has_description),
    [flat_options.length, groups?.length, has_description]
  )
  const {
    panel_id,
    trigger_ref,
    panel_ref,
    position,
    open,
    open_panel,
    close_panel,
    handle_panel_key_down,
  } = useDropdownPanel(resolve_position)

  const portal_container =
    trigger_ref.current?.closest('dialog[open]') ??
    (typeof document === 'undefined' ? null : document.body)

  const render_option = (option: SelectOption<T>) => (
    <button
      key={option.value}
      type="button"
      role="option"
      aria-selected={option.value === value}
      disabled={option.disabled}
      className={styles.option}
      onClick={() => {
        onChange(option.value)
        close_panel(true)
      }}
    >
      <span className={styles.optionText}>
        <span>{option.label}</span>
        {option.description ? <small>{option.description}</small> : null}
      </span>
      <span aria-hidden="true" className={styles.check}>
        {option.value === value ? '✓' : ''}
      </span>
    </button>
  )

  return (
    <>
      <button
        type="button"
        id={id}
        ref={trigger_ref}
        data-select-trigger="true"
        className={`${styles.trigger}${className ? ` ${className}` : ''}`}
        disabled={disabled}
        title={title}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? panel_id : undefined}
        onClick={(event) => {
          if (open) {
            close_panel()
            return
          }
          open_panel(event.currentTarget)
        }}
      >
        <span className={styles.triggerText}>
          {showSelectedDescription && selected?.description ? (
            <>
              <strong>{selected.label}</strong>
              <small>{selected.description}</small>
            </>
          ) : (
            <span>{selected?.label ?? value}</span>
          )}
        </span>
        <span aria-hidden="true" className={`${styles.chevron} ${open ? styles.chevronOpen : ''}`} />
      </button>

      {position &&
        portal_container &&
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
            onKeyDown={handle_panel_key_down}
          >
            {options?.map(render_option)}
            {groups?.map((group) => (
              <div key={group.label} role="group" aria-label={group.label}>
                <div className={styles.groupLabel}>{group.label}</div>
                {group.options.map(render_option)}
              </div>
            ))}
          </div>,
          portal_container
        )}
    </>
  )
}
