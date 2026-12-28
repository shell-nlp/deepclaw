'use client'

import { useCallback, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { REASONING_LABELS, type ChatModelOptions, type ReasoningChoice } from '../utils/reasoning'
import styles from './ChatModelPicker.module.css'
import { useDropdownPanel } from './useDropdownPanel'
import type { DropdownPanelPosition } from './useDropdownPanel'

interface Props {
  models: ChatModelOptions
  modelId: string
  choice: ReasoningChoice
  onModelChange: (id: string) => void
  onChoiceChange: (choice: ReasoningChoice) => void
}

/** 显示模型和推理等级，支持滑动选择推理等级。Args: props 为当前配置与选择回调。 */
export function ChatModelPicker({ models, modelId, choice, onModelChange, onChoiceChange }: Props) {
  const [modelListOpen, setModelListOpen] = useState(false)
  const selectedId = modelId || models.default_id
  const selected = models.items.find(model => model.id === selectedId)
  const levels = selected?.reasoning_efforts ?? []
  const labels: Record<ReasoningChoice, string> = { off: '关闭', on: '开启', ...REASONING_LABELS }
  const stops: ReasoningChoice[] = levels.length > 0 ? ['off', ...levels] : ['off', 'on']
  const activeChoice: ReasoningChoice = stops.includes(choice) ? choice : stops[0]
  const activeIndex = Math.max(0, stops.indexOf(activeChoice))
  const ratio = stops.length > 1 ? activeIndex / (stops.length - 1) : 0
  const stopPosition = (value: number) => `calc(${(value * 100).toFixed(4)}% + ${(13 - 26 * value).toFixed(2)}px)`
  const resolve_position = useCallback((bounds: DOMRect): DropdownPanelPosition => {
    const width = Math.min(320, window.innerWidth - 16)
    const left = Math.max(8, Math.min(bounds.left, window.innerWidth - width - 8))
    const spaceBelow = window.innerHeight - bounds.bottom - 16
    const spaceAbove = bounds.top - 16
    const openDown = spaceBelow >= 240 || spaceBelow >= spaceAbove
    return openDown
      ? { top: bounds.bottom + 8, left, width, maxHeight: Math.max(0, spaceBelow), openDown: true }
      : { top: bounds.top - 8, left, width, maxHeight: Math.max(0, spaceAbove), openDown: false }
  }, [])
  const {
    panel_id,
    trigger_ref,
    panel_ref,
    position,
    open,
    open_panel,
    close_panel,
  } = useDropdownPanel(resolve_position, { focus_selector: 'input[type="range"]' })

  useEffect(() => {
    if (!open) setModelListOpen(false)
  }, [open])

  return <>
    <button
      className={styles.trigger}
      type="button"
      ref={trigger_ref}
      aria-label="模型与推理设置"
      aria-expanded={open}
      aria-controls={open ? panel_id : undefined}
      onClick={(event) => {
        if (open) {
          setModelListOpen(false)
          close_panel()
        } else {
          open_panel(event.currentTarget)
        }
      }}
    >
      <span className={styles.modelName}>{selected?.name ?? '默认模型'}</span>
      <span className={styles.triggerEffort}>{labels[choice]}</span>
      <span aria-hidden="true" className={styles.chevron} />
    </button>
    {position && createPortal(
      <div
        role="group"
        aria-label="模型与推理设置"
        className={`${styles.panel} ${position.openDown ? styles.panelDown : styles.panelUp}`}
        id={panel_id}
        ref={panel_ref}
        style={{ top: position.top, left: position.left, width: position.width, maxHeight: position.maxHeight }}
      >
        <div className={styles.levelLabel} aria-live="polite">{labels[activeChoice]}</div>
        {models.items.length > 0 ? (
          <button
            type="button"
            className={styles.modelRow}
            title="切换模型"
            aria-expanded={modelListOpen}
            onClick={() => setModelListOpen(value => !value)}
          >
            <span className={styles.modelRowName}>{selected?.name ?? '默认模型'}</span>
            <span
              aria-hidden="true"
              className={`${styles.modelChevron} ${modelListOpen ? styles.modelChevronOpen : ''}`}
            />
          </button>
        ) : (
          <div className={styles.modelRowStatic}>默认模型</div>
        )}
        {modelListOpen && (
          <div className={styles.models} role="radiogroup" aria-label="模型">
            {models.items.map(model => (
              <button
                key={model.id}
                type="button"
                role="radio"
                aria-checked={model.id === selectedId}
                className={styles.model}
                onClick={() => {
                  onModelChange(model.id === models.default_id ? '' : model.id)
                  setModelListOpen(false)
                }}
              >
                <span className={styles.mark} aria-hidden="true">{model.id === selectedId ? '✓' : ''}</span>
                <span className={styles.modelName}>{model.name}</span>
                {model.id === models.default_id && <small>默认</small>}
              </button>
            ))}
          </div>
        )}
        <div className={styles.sliderWrap}>
          <div className={styles.sliderTrack}>
            <div className={styles.sliderFill} style={{ width: stopPosition(ratio) }} />
            {stops.map((stop, index) => (
              <span
                key={stop}
                aria-hidden="true"
                className={`${styles.sliderDot} ${index <= activeIndex ? styles.sliderDotActive : ''}`}
                style={{ left: stopPosition(stops.length > 1 ? index / (stops.length - 1) : 0) }}
              />
            ))}
          </div>
          <input
            type="range"
            className={styles.sliderInput}
            min={0}
            max={Math.max(0, stops.length - 1)}
            step={1}
            value={activeIndex}
            aria-label="推理等级"
            aria-valuetext={labels[activeChoice]}
            onChange={(event) => {
              const next = stops[Number(event.target.value)]
              if (next) onChoiceChange(next)
            }}
          />
        </div>
      </div>,
      document.body,
    )}
  </>
}
