'use client'

import { useCallback, useEffect, useState } from 'react'

import type { RequestJson } from '../management/schedules'
import { CHAT_FEEDBACK_API_PATH } from '../utils/constants'
import type { MessageRating, ThreadFeedbackResponse } from '../utils/types'

interface UseMessageFeedbackOptions {
  enabled: boolean
  threadId: string
  requestJson: RequestJson
}

interface SubmitFeedbackInput {
  answerIndex: number
  rating: MessageRating
  question: string
  answer: string
  messageId: string
}

/**
 * 维护当前会话内每条回答的点赞、点踩状态。
 *
 * 进入会话时按 thread_id 拉取已提交的反馈用于恢复按钮选中态；
 * 再次点击同一评级视为取消，写回后端失败时回滚界面状态。
 *
 * Args:
 *   options.enabled: 当前账号是否可以使用聊天评价能力。
 *   options.threadId: 当前会话 ID，同时作为反馈归属的线程。
 *   options.requestJson: 带认证头的 JSON 请求函数。
 */
export function useMessageFeedback({
  enabled,
  threadId,
  requestJson,
}: UseMessageFeedbackOptions) {
  const [ratings, setRatings] = useState<Record<number, MessageRating>>({})

  useEffect(() => {
    setRatings({})
    if (!enabled || !threadId) return

    let cancelled = false
    void (async () => {
      try {
        const response = await requestJson<ThreadFeedbackResponse>(
          `${CHAT_FEEDBACK_API_PATH}?thread_id=${encodeURIComponent(threadId)}`
        )
        if (cancelled) return
        const restored: Record<number, MessageRating> = {}
        for (const item of response.items ?? []) {
          restored[item.answer_index] = item.rating
        }
        setRatings(restored)
      } catch {
        // 恢复失败不影响聊天本身，点击时仍会重新提交。
      }
    })()

    return () => {
      cancelled = true
    }
  }, [enabled, requestJson, threadId])

  /**
   * 提交或取消一条回答的反馈。
   *
   * Args:
   *   input: 目标回答序号、评级与用于后台查看的问题、回答文本。
   */
  const submit = useCallback(
    async (input: SubmitFeedbackInput) => {
      const previous = ratings[input.answerIndex]
      const nextRating = previous === input.rating ? null : input.rating
      setRatings((current) => {
        const next = { ...current }
        if (nextRating) next[input.answerIndex] = nextRating
        else delete next[input.answerIndex]
        return next
      })
      try {
        await requestJson(CHAT_FEEDBACK_API_PATH, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            thread_id: threadId,
            answer_index: input.answerIndex,
            rating: nextRating,
            question: input.question,
            answer: input.answer,
            message_id: input.messageId,
          }),
        })
      } catch {
        setRatings((current) => {
          const next = { ...current }
          if (previous) next[input.answerIndex] = previous
          else delete next[input.answerIndex]
          return next
        })
      }
    },
    [ratings, requestJson, threadId]
  )


  /**
   * 清除指定回答的本地评价状态。
   *
   * Args:
   *   answerIndex: 回答在当前会话中的序号。
   */
  const reset = useCallback((answerIndex: number) => {
    setRatings((current) => {
      const next = { ...current }
      delete next[answerIndex]
      return next
    })
  }, [])

  return { ratings, submit, reset }
}
