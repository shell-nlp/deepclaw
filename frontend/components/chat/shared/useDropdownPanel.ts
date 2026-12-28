'use client'

import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent, RefObject } from 'react'

export type DropdownPanelPosition = {
  top: number
  left: number
  width: number
  maxHeight: number
  openDown: boolean
}

type DropdownPanelOptions = {
  focus_selector?: string
  focus_panel?: boolean
}

type DropdownPanelController = {
  panel_id: string
  trigger_ref: RefObject<HTMLButtonElement | null>
  panel_ref: RefObject<HTMLDivElement | null>
  position: DropdownPanelPosition | null
  open: boolean
  open_panel: (trigger?: HTMLElement | null) => void
  close_panel: (restore_focus?: boolean) => void
  handle_panel_key_down: (event: KeyboardEvent<HTMLDivElement>) => void
}

/**
 * 管理 Portal 下拉面板的位置、关闭与键盘导航。
 *
 * Args:
 *   resolve_position: 根据触发按钮边界计算面板位置，需用 useCallback 保持稳定。
 *   options: 面板打开后的聚焦策略，默认聚焦当前选中项。
 */
export function useDropdownPanel(
  resolve_position: (bounds: DOMRect) => DropdownPanelPosition,
  options: DropdownPanelOptions = {}
): DropdownPanelController {
  const { focus_selector, focus_panel } = options
  const panel_id = useId()
  const trigger_ref = useRef<HTMLButtonElement>(null)
  const panel_ref = useRef<HTMLDivElement>(null)
  const [position, set_position] = useState<DropdownPanelPosition | null>(null)
  const open = position !== null

  const close_panel = useCallback((restore_focus?: boolean) => {
    set_position(null)
    if (restore_focus) trigger_ref.current?.focus()
  }, [])

  const open_panel = useCallback(
    (trigger?: HTMLElement | null) => {
      const bounds = trigger?.getBoundingClientRect() ?? trigger_ref.current?.getBoundingClientRect()
      if (bounds) set_position(resolve_position(bounds))
    },
    [resolve_position]
  )

  useEffect(() => {
    if (!open) return

    if (focus_panel) {
      panel_ref.current?.focus({ preventScroll: true })
    } else {
      const focus_target = panel_ref.current?.querySelector<HTMLElement>(
        focus_selector ?? '[role="option"][aria-selected="true"]:not(:disabled)'
      )
      focus_target?.focus({ preventScroll: true })
    }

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

    const dismiss_on_escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape') return
      set_position(null)
      trigger_ref.current?.focus()
    }

    const reposition = () => {
      const bounds = trigger_ref.current?.getBoundingClientRect()
      if (bounds) set_position(resolve_position(bounds))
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
  }, [open, resolve_position, focus_selector, focus_panel])

  const handle_panel_key_down = useCallback((event: KeyboardEvent<HTMLDivElement>) => {
    const option_elements = Array.from(
      panel_ref.current?.querySelectorAll<HTMLButtonElement>('[role="option"]:not(:disabled)') ?? []
    )
    if (!option_elements.length) return
    const current_index = option_elements.indexOf(document.activeElement as HTMLButtonElement)
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const delta = event.key === 'ArrowDown' ? 1 : -1
      const next_index =
        (Math.max(0, current_index) + delta + option_elements.length) % option_elements.length
      option_elements[next_index]?.focus()
    } else if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault()
      option_elements[event.key === 'Home' ? 0 : option_elements.length - 1]?.focus()
    }
  }, [])

  return {
    panel_id,
    trigger_ref,
    panel_ref,
    position,
    open,
    open_panel,
    close_panel,
    handle_panel_key_down,
  }
}
