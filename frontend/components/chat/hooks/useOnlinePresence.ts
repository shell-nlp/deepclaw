'use client'

import { useEffect } from 'react'

import { getApiUrl } from '../utils'

const HEARTBEAT_INTERVAL_MS = 45_000
const PRESENCE_PATH = '/api/system/usage/heartbeat'
const SESSION_STORAGE_PREFIX = 'deepclaw_presence_session:'
const UNMOUNT_OFFLINE_DELAY_MS = 250
const pendingOfflineTimers = new Map<string, number>()

type UseOnlinePresenceOptions = {
  user_id: string
  enabled: boolean
  with_auth_headers: (headers?: HeadersInit) => HeadersInit
}

function getPresenceSessionId(userId: string): string {
  const key = `${SESSION_STORAGE_PREFIX}${userId}`
  const existing = window.sessionStorage.getItem(key)
  if (existing) return existing

  const generated =
    globalThis.crypto?.randomUUID?.() ||
    `presence_${Date.now()}_${Math.random().toString(36).slice(2, 14)}`
  window.sessionStorage.setItem(key, generated)
  return generated
}

/**
 * 登录用户在页面可见时维持在线心跳，并在页面隐藏或关闭时主动下线。
 *
 * Args:
 *   options.user_id: 当前登录用户 ID。
 *   options.enabled: 是否启用在线心跳。
 *   options.with_auth_headers: 为心跳请求附加认证头。
 */
export function useOnlinePresence({
  user_id,
  enabled,
  with_auth_headers,
}: UseOnlinePresenceOptions): void {
  useEffect(() => {
    if (!enabled || !user_id || typeof window === 'undefined') return

    const session_id = getPresenceSessionId(user_id)
    let timer: number | undefined
    const pending = pendingOfflineTimers.get(session_id)
    if (pending !== undefined) {
      window.clearTimeout(pending)
      pendingOfflineTimers.delete(session_id)
    }

    async function sendPresence(active: boolean, keepalive = false): Promise<void> {
      try {
        await fetch(getApiUrl(PRESENCE_PATH), {
          method: 'POST',
          headers: with_auth_headers({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ session_id, active }),
          keepalive,
        })
      } catch {
        // 心跳失败由下一次续期或 2 分钟超时兜底。
      }
    }

    function startTimer(): void {
      window.clearInterval(timer)
      timer = window.setInterval(() => void sendPresence(true), HEARTBEAT_INTERVAL_MS)
    }

    function handleVisibility(): void {
      if (document.visibilityState === 'visible') {
        void sendPresence(true)
        startTimer()
        return
      }
      window.clearInterval(timer)
      timer = undefined
      void sendPresence(false, true)
    }

    function handlePageHide(): void {
      window.clearInterval(timer)
      timer = undefined
      void sendPresence(false, true)
    }

    if (document.visibilityState === 'visible') {
      void sendPresence(true)
      startTimer()
    }
    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('pagehide', handlePageHide)

    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', handleVisibility)
      window.removeEventListener('pagehide', handlePageHide)
      const offlineTimer = window.setTimeout(() => {
        pendingOfflineTimers.delete(session_id)
        void sendPresence(false, true)
      }, UNMOUNT_OFFLINE_DELAY_MS)
      pendingOfflineTimers.set(session_id, offlineTimer)
    }
  }, [enabled, user_id, with_auth_headers])
}
