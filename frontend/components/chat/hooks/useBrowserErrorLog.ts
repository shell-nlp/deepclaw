'use client'

import { useEffect } from 'react'

import { getApiUrl } from '../utils'

/**
 * 上报浏览器运行错误的类别和位置。
 *
 * Args:
 *   enabled: 是否已登录（未登录时不发起请求）。
 *   with_auth_headers: 构造带认证头的 fetch 头。
 */
export function useBrowserErrorLog(
  enabled: boolean,
  with_auth_headers: () => HeadersInit
): void {
  useEffect(() => {
    if (!enabled) return
    let lastReport = 0

    function report(event: ErrorEvent | PromiseRejectionEvent) {
      if (Date.now() - lastReport < 5000) return
      lastReport = Date.now()
      const payload =
        event instanceof ErrorEvent
          ? {
              kind: 'script_error',
              script: event.filename?.match(/\/_next\/static\/(?:[^/]+\/)*([\w.-]{1,100}\.js)$/)?.[1],
              line: event.lineno,
              column: event.colno,
            }
          : { kind: 'unhandled_rejection' }
      const headers = new Headers(with_auth_headers())
      headers.set('Content-Type', 'application/json')
      void fetch(getApiUrl('/api/system/client-errors'), {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
        keepalive: true,
      }).catch(() => undefined)
    }

    window.addEventListener('error', report)
    window.addEventListener('unhandledrejection', report)
    return () => {
      window.removeEventListener('error', report)
      window.removeEventListener('unhandledrejection', report)
    }
  }, [enabled, with_auth_headers])
}
