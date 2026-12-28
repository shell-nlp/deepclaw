'use client'

import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import type { ClientDevice } from '../hooks/useDevices'
import styles from './DevicePicker.module.css'

interface Props {
  devices: ClientDevice[]
  value: string
  disabled?: boolean
  onChange: (id: string) => void
}

interface PanelPosition {
  top: number
  left: number
  width: number
  maxHeight: number
  openDown: boolean
}

/**
 * 计算设备下拉面板在视口中的位置。
 * Args:
 *   bounds: 设备选择按钮的屏幕边界。
 *   option_labels: 下拉层内全部选项文字。
 */
function resolvePanelPosition(bounds: DOMRect, option_labels: string[]): PanelPosition {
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
  const panelId = useId()
  const triggerRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const [position, setPosition] = useState<PanelPosition | null>(null)
  const open = position !== null
  const options = useMemo(() => [
    { value: '', label: '不使用客户端设备' },
    ...devices.map(device => ({ value: device.id, label: device.name })),
  ], [devices])
  const option_labels = useMemo(() => options.map(option => option.label), [options])
  const selected = options.find(option => option.value === value) ?? options[0]

  useEffect(() => {
    if (!open) return

    const selectedOption = panelRef.current?.querySelector<HTMLButtonElement>('[role="option"][aria-selected="true"]')
    selectedOption?.focus({ preventScroll: true })

    const dismissOutside = (event: PointerEvent) => {
      const target = event.target
      if (target instanceof Node && !panelRef.current?.contains(target) && !triggerRef.current?.contains(target)) {
        setPosition(null)
      }
    }

    const dismissOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setPosition(null)
      triggerRef.current?.focus()
    }

    const reposition = () => {
      const bounds = triggerRef.current?.getBoundingClientRect()
      if (bounds) setPosition(resolvePanelPosition(bounds, option_labels))
    }

    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('keydown', dismissOnEscape)
    window.addEventListener('resize', reposition)
    window.addEventListener('scroll', reposition, true)
    return () => {
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('keydown', dismissOnEscape)
      window.removeEventListener('resize', reposition)
      window.removeEventListener('scroll', reposition, true)
    }
  }, [open, option_labels])

  if (!devices.length) return null

  return (
    <>
      <button
        type="button"
        ref={triggerRef}
        className={styles.picker}
        disabled={disabled}
        aria-label="本轮使用的客户端设备"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={(event) => {
          if (open) {
            setPosition(null)
            return
          }
          setPosition(resolvePanelPosition(event.currentTarget.getBoundingClientRect(), option_labels))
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
          ref={panelRef}
          id={panelId}
          role="listbox"
          aria-label="选择本轮使用的客户端设备"
          className={`${styles.panel} ${position.openDown ? styles.panelDown : styles.panelUp}`}
          style={{ top: position.top, left: position.left, width: position.width, maxHeight: position.maxHeight }}
          onKeyDown={(event) => {
            const optionElements = Array.from(panelRef.current?.querySelectorAll<HTMLButtonElement>('[role="option"]') ?? [])
            const currentIndex = optionElements.indexOf(document.activeElement as HTMLButtonElement)
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              event.preventDefault()
              const delta = event.key === 'ArrowDown' ? 1 : -1
              const nextIndex = (Math.max(0, currentIndex) + delta + optionElements.length) % optionElements.length
              optionElements[nextIndex]?.focus()
            } else if (event.key === 'Home' || event.key === 'End') {
              event.preventDefault()
              optionElements[event.key === 'Home' ? 0 : optionElements.length - 1]?.focus()
            }
          }}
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
                setPosition(null)
                triggerRef.current?.focus()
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
