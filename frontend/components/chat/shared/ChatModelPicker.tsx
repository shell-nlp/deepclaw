'use client'

import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { REASONING_LABELS, type ChatModelOptions, type ReasoningChoice } from '../utils/reasoning'
import styles from './ChatModelPicker.module.css'

interface Props {
  models: ChatModelOptions
  modelId: string
  choice: ReasoningChoice
  onModelChange: (id: string) => void
  onChoiceChange: (choice: ReasoningChoice) => void
}

/** 显示模型和推理等级，支持滑动选择推理等级。Args: props 为当前配置与选择回调。 */
export function ChatModelPicker({ models, modelId, choice, onModelChange, onChoiceChange }: Props) {
  const panelId = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const [anchor, setAnchor] = useState<{ top: number; left: number; maxHeight: number; openDown: boolean } | null>(null)
  const [modelListOpen, setModelListOpen] = useState(false)
  const open = anchor !== null
  const selectedId = modelId || models.default_id
  const selected = models.items.find(model => model.id === selectedId)
  const levels = selected?.reasoning_efforts ?? []
  const labels: Record<ReasoningChoice, string> = { off: '关闭', on: '开启', ...REASONING_LABELS }
  const stops: ReasoningChoice[] = levels.length > 0 ? ['off', ...levels] : ['off', 'on']
  const activeChoice: ReasoningChoice = stops.includes(choice) ? choice : stops[0]
  const activeIndex = Math.max(0, stops.indexOf(activeChoice))
  const ratio = stops.length > 1 ? activeIndex / (stops.length - 1) : 0
  const stopPosition = (value: number) => `calc(${(value * 100).toFixed(4)}% + ${(13 - 26 * value).toFixed(2)}px)`
  const anchorFor = (bounds: DOMRect) => {
    const width = Math.min(320, window.innerWidth - 16)
    const left = Math.max(8, Math.min(bounds.left, window.innerWidth - width - 8))
    const spaceBelow = window.innerHeight - bounds.bottom - 16
    const spaceAbove = bounds.top - 16
    const openDown = spaceBelow >= 240 || spaceBelow >= spaceAbove
    return openDown
      ? { top: bounds.bottom + 8, left, maxHeight: Math.max(0, spaceBelow), openDown: true }
      : { top: bounds.top - 8, left, maxHeight: Math.max(0, spaceAbove), openDown: false }
  }

  useEffect(() => {
    if (!open) return
    panel.current?.querySelector<HTMLElement>('input[type="range"]')?.focus({ preventScroll: true })
    const dismissOutside = (event: PointerEvent) => {
      const target = event.target
      if (target instanceof Node && !panel.current?.contains(target) && !trigger.current?.contains(target)) {
        setAnchor(null)
        setModelListOpen(false)
      }
    }
    const dismissOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setAnchor(null)
      setModelListOpen(false)
      trigger.current?.focus()
    }
    const reposition = () => {
      const bounds = trigger.current?.getBoundingClientRect()
      if (bounds) setAnchor(anchorFor(bounds))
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
  }, [open])

  return <>
    <button
      className={styles.trigger}
      type="button"
      ref={trigger}
      aria-label="模型与推理设置"
      aria-expanded={open}
      aria-controls={open ? panelId : undefined}
      onClick={(event) => {
        const bounds = event.currentTarget.getBoundingClientRect()
        if (open) {
          setModelListOpen(false)
          setAnchor(null)
        } else {
          setAnchor(anchorFor(bounds))
        }
      }}
    >
      <span className={styles.modelName}>{selected?.name ?? '默认模型'}</span>
      <span className={styles.triggerEffort}>{labels[choice]}</span>
      <span aria-hidden="true" className={styles.chevron} />
    </button>
    {anchor && createPortal(
      <div
        role="group"
        aria-label="模型与推理设置"
        className={`${styles.panel} ${anchor.openDown ? styles.panelDown : styles.panelUp}`}
        id={panelId}
        ref={panel}
        style={{ top: anchor.top, left: anchor.left, maxHeight: anchor.maxHeight }}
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
