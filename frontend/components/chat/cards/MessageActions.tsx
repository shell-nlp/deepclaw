'use client'

import { useEffect, useRef, useState } from 'react'

import styles from '../../ChatInterface.module.css'
import type { MessageRating } from '../utils/types'

interface MessageActionsProps {
  text: string
  rating?: MessageRating | null
  canRate?: boolean
  canRegenerate?: boolean
  onRate?: (rating: MessageRating) => void
  onRegenerate?: () => void
}

/**
 * 把文本写入剪贴板，非安全上下文时回退到隐藏输入框方案。
 *
 * Args:
 *   text: 待复制的文本。
 */
async function writeClipboardText(text: string) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text)
    return
  }
  const input = document.createElement('textarea')
  input.value = text
  input.style.position = 'fixed'
  input.style.opacity = '0'
  document.body.appendChild(input)
  input.select()
  const succeeded = document.execCommand('copy')
  document.body.removeChild(input)
  if (!succeeded) throw new Error('复制失败')
}

/**
 * 渲染消息操作按钮：复制，以及回答的点赞、点踩。
 *
 * Args:
 *   text: 复制按钮写入剪贴板的正文。
 *   rating: 当前回答已提交的评级，未提交为 null。
 *   canRate: 是否展示并允许点赞、点踩。
 *   canRegenerate: 是否展示重新生成按钮。
 *   onRate: 点击点赞或点踩的回调。
 *   onRegenerate: 点击重新生成的回调。
 */
export function MessageActions({
  text,
  rating = null,
  canRate = false,
  canRegenerate = false,
  onRate,
  onRegenerate,
}: MessageActionsProps) {
  const [copied, setCopied] = useState(false)
  const copyTimer = useRef<number | null>(null)

  useEffect(() => () => {
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
  }, [])

  const handleCopy = async () => {
    try {
      await writeClipboardText(text)
      setCopied(true)
      if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
      copyTimer.current = window.setTimeout(() => setCopied(false), 1600)
    } catch {
      // 复制失败时保持原按钮状态，避免误导用户。
    }
  }

  return (
    <>
      <button
        type="button"
        className={styles.messageActionButton}
        title={copied ? '已复制' : '复制'}
        aria-label={copied ? '已复制' : '复制内容'}
        onClick={() => void handleCopy()}
      >
        {copied ? <CheckIcon /> : <CopyIcon />}
      </button>
      {canRegenerate ? (
        <button
          type="button"
          className={styles.messageActionButton}
          title="重新生成"
          aria-label="重新生成"
          onClick={onRegenerate}
        >
          <RegenerateIcon />
        </button>
      ) : null}
      {canRate ? (
        <>
          <button
            type="button"
            className={styles.messageActionButton}
            title="有帮助"
            aria-label="点赞"
            aria-pressed={rating === 'like'}
            data-active={rating === 'like'}
            onClick={() => onRate?.('like')}
          >
            <ThumbUpIcon />
          </button>
          <button
            type="button"
            className={styles.messageActionButton}
            title="没帮助"
            aria-label="点踩"
            aria-pressed={rating === 'dislike'}
            data-active={rating === 'dislike'}
            onClick={() => onRate?.('dislike')}
          >
            <ThumbDownIcon />
          </button>
        </>
      ) : null}
    </>
  )
}

function CopyIcon() {
  return <svg className={styles.messageActionIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="9" y="9" width="11" height="11" rx="2.6" />
    <path d="M15.2 5.6A2.6 2.6 0 0 0 12.6 3H6.6A2.6 2.6 0 0 0 4 5.6v5.8A2.6 2.6 0 0 0 6.6 14" />
  </svg>
}

/**
 * 渲染重新生成图标。
 *
 * Args:
 *   无。
 */
function RegenerateIcon() {
  return <svg className={styles.messageActionIcon} viewBox="0 0 20 20" fill="none" stroke="currentColor"
    strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M15.6 7.1A6 6 0 1 0 16 11" />
    <path d="M16 3.8v3.9h-3.9" />
  </svg>
}

function CheckIcon() {
  return <svg className={styles.messageActionIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m5 12.5 4.5 4.5L19 7.5" />
  </svg>
}

function ThumbUpIcon() {
  return <svg className={styles.messageActionIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.3a2 2 0 0 0 2-1.7l1.4-9a2 2 0 0 0-2-2.3H14z" />
    <path d="M7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3" />
  </svg>
}

function ThumbDownIcon() {
  return <svg className={styles.messageActionIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.7a2 2 0 0 0-2 1.7l-1.4 9a2 2 0 0 0 2 2.3H10z" />
    <path d="M17 2h2.9a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H17" />
  </svg>
}
