'use client'

import { useCallback, useMemo } from 'react'
import { createPortal } from 'react-dom'

import type { ClientDevice } from '../hooks/useDevices'
import styles from './DevicePicker.module.css'
import { useDropdownPanel } from './useDropdownPanel'
import type { DropdownPanelPosition } from './useDropdownPanel'

interface Props {
  devices: ClientDevice[]
  value: string
  disabled?: boolean
  onChange: (id: string) => void
}

/**
 * 计算设备下拉面板在视口中的位置。
 * Args:
 *   bounds: 设备选择按钮的屏幕边界。
 *   option_labels: 下拉层内全部选项文字。
 */
function resolvePanelPosition(bounds: DOMRect, option_labels: string[]): DropdownPanelPosition {
  const available_width = Math.max(0, window.innerWidth - 16)
  const trigger_width = Math.min(bounds.width, available_width)
  const canvas_context = document.createElement('canvas').getContext('2d')
  if (canvas_context) {
    const font_family = window.getComputedStyle(document.body).fontFamily
    canvas_context.font = `570 12.5px ${font_family}`
  }
  const widest_label_width = Math.max(
    0,
    ...option_labels.map(label => canvas_context?.measureText(label).width ?? label.length * 12.5),
  )
  const width = Math.min(trigger_width, Math.max(158, Math.ceil(widest_label_width) + 58))
  const left = Math.max(8, Math.min(bounds.left, window.innerWidth - width - 8))
  const spaceBelow = window.innerHeight - bounds.bottom - 16
  const spaceAbove = bounds.top - 16
  const openDown = spaceBelow >= 180 || spaceBelow >= spaceAbove

  return openDown
    ? { top: bounds.bottom + 8, left, width, maxHeight: Math.max(96, spaceBelow), openDown: true }
    : { top: bounds.top - 8, left, width, maxHeight: Math.max(96, spaceAbove), openDown: false }
}

/** 允许选择在线且已开启的设备；未选择时不向本轮提供本机工具。Args: devices 可用设备, value 当前设备标识, disabled 是否禁用, onChange 选择回调。 */
export function DevicePicker({ devices, value, disabled, onChange }: Props) {
  const options = useMemo(() => [
    { value: '', label: '不使用客户端设备' },
    ...devices.map(device => ({ value: device.id, label: device.name })),
  ], [devices])
  const option_labels = useMemo(() => options.map(option => option.label), [options])
  const selected = options.find(option => option.value === value) ?? options[0]
  const resolve_position = useCallback(
    (bounds: DOMRect) => resolvePanelPosition(bounds, option_labels),
    [option_labels],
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

  if (!devices.length) return null

  return (
    <>
      <button
        type="button"
        ref={trigger_ref}
        className={styles.picker}
        disabled={disabled}
        aria-label="本轮使用的客户端设备"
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
        <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6">
          <rect x="3" y="4" width="18" height="13" rx="2" />
          <path d="M8 21h8m-4-4v4" />
        </svg>
        <span className={styles.value}>{selected.label}</span>
        <span aria-hidden="true" className={`${styles.chevron} ${open ? styles.chevronOpen : ''}`} />
      </button>

      {position && createPortal(
        <div
          ref={panel_ref}
          id={panel_id}
          role="listbox"
          aria-label="选择本轮使用的客户端设备"
          className={`${styles.panel} ${position.openDown ? styles.panelDown : styles.panelUp}`}
          style={{ top: position.top, left: position.left, width: position.width, maxHeight: position.maxHeight }}
          onKeyDown={handle_panel_key_down}
        >
          {options.map(option => (
            <button
              key={option.value || 'none'}
              type="button"
              role="option"
              aria-selected={option.value === value}
              className={styles.option}
              onClick={() => {
                onChange(option.value)
                close_panel(true)
              }}
            >
              <span className={styles.optionLabel}>{option.label}</span>
              <span aria-hidden="true" className={styles.check}>{option.value === value ? '✓' : ''}</span>
            </button>
          ))}
        </div>,
        document.body,
      )}
    </>
  )
}
