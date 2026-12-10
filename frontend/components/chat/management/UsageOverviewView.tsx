'use client'

import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import type { RequestJson } from '@/components/chat/management/schedules'
import { AccountUsageTable } from './AccountUsageTable'
import styles from './UsageOverviewView.module.css'

type UsageOverview = {
  online_users: number
  total_usage: number
  daily_usage: number
  monthly_usage: number
  online_window_seconds: number
  timezone: string
  generated_at: string
}

const number_formatter = new Intl.NumberFormat('zh-CN')
const generated_at_formatter = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

export function UsageOverviewView({ request_json, can_view_accounts }: {
  request_json: RequestJson
  can_view_accounts: boolean
}) {
  const [overview, set_overview] = useState<UsageOverview | null>(null)
  const [loading, set_loading] = useState(true)
  const [refreshing, set_refreshing] = useState(false)
  const [error, set_error] = useState('')
  const [refresh_version, set_refresh_version] = useState(0)
  const overview_ref = useRef<UsageOverview | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    async function load_overview(silent: boolean) {
      if (!silent) set_loading(true)
      try {
        const result = await request_json<UsageOverview>('/api/system/usage/overview', {
          signal: controller.signal,
        })
        if (controller.signal.aborted) return
        overview_ref.current = result
        set_overview(result)
        set_error('')
      } catch (reason) {
        if (controller.signal.aborted) return
        set_error(reason instanceof Error ? reason.message : '无法读取使用统计。')
      } finally {
        if (!controller.signal.aborted) {
          set_loading(false)
          set_refreshing(false)
        }
      }
    }

    void load_overview(overview_ref.current === null)
    const timer = window.setInterval(() => void load_overview(true), 30_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [refresh_version, request_json])

  function refresh() {
    set_refreshing(true)
    set_refresh_version((current) => current + 1)
  }

  const online_window_minutes = Math.ceil((overview?.online_window_seconds ?? 120) / 60)
  return <section className={styles.page} data-system-usage-overview>
    <header className={styles.header}>
      <div>
        <span className={styles.eyebrow}>使用统计</span>
        <h1>使用概览</h1>
        <p>掌握当前活跃账号和问答使用情况。</p>
      </div>
      <button type="button" className={styles.refresh} onClick={refresh} disabled={loading || refreshing}>
        <RefreshIcon />{refreshing ? '刷新中' : '刷新'}
      </button>
    </header>

    {error && <div className={styles.error} role="alert">
      <span>{error}</span>
      <button type="button" onClick={refresh}>重新加载</button>
    </div>}

    <div className={styles.metrics} aria-busy={loading}>
      <MetricCard tone="online" label="当前在线" value={overview?.online_users}
        unit="人" description={`最近 ${online_window_minutes} 分钟持续发送在线心跳的账号`} loading={loading}>
        <OnlineIcon />
      </MetricCard>
      <MetricCard tone="today" label="今日使用量" value={overview?.daily_usage}
        unit="次" description="上海时区今日发送的问答" loading={loading}>
        <TodayIcon />
      </MetricCard>
      <MetricCard tone="month" label="本月使用量" value={overview?.monthly_usage}
        unit="次" description="上海时区本月发送的问答" loading={loading}>
        <MonthIcon />
      </MetricCard>
      <MetricCard tone="total" label="累计使用量" value={overview?.total_usage}
        unit="次" description="系统记录的累计问答次数" loading={loading}>
        <TotalIcon />
      </MetricCard>
    </div>

    {can_view_accounts && <AccountUsageTable request_json={request_json} />}

    <section className={styles.notes} aria-label="统计口径">
      <h2>统计口径</h2>
      <p>用户每发送一次问题计为一次使用，正在生成、生成失败和已完成的问答都会计入。</p>
      <p>在线用户按浏览器标签页心跳去重，页面可见时每 45 秒续期，超过 2 分钟没有续期或页面隐藏后不再计入。</p>
      {overview && <time dateTime={overview.generated_at}>最近更新 {generated_at_formatter.format(new Date(overview.generated_at))}</time>}
    </section>
  </section>
}

type MetricCardProps = {
  tone: 'online' | 'today' | 'month' | 'total'
  label: string
  value?: number
  unit: string
  description: string
  loading: boolean
  children: ReactNode
}

function MetricCard({ tone, label, value, unit, description, loading, children }: MetricCardProps) {
  return <article className={styles.metric} data-tone={tone}>
    <div className={styles.metricTop}>
      <span className={styles.icon} aria-hidden="true">{children}</span>
      <span className={styles.label}>{label}</span>
    </div>
    <div className={styles.value}>{loading && value === undefined ? '—' : number_formatter.format(value ?? 0)}
      <small>{unit}</small></div>
    <p>{description}</p>
  </article>
}

function OnlineIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
    <circle cx="9" cy="8" r="3"/><path d="M3.8 19c.8-3.2 2.6-4.8 5.2-4.8s4.4 1.6 5.2 4.8"/>
    <path d="M16 8.2a2.4 2.4 0 0 1 0 4.6M17.4 14.8c1.6.6 2.6 2 3 4.2"/>
  </svg>
}

function TodayIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
    <rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M8 3v4m8-4v4M3.5 9.5h17"/>
    <path d="M8 14h3m-3 3h6"/>
  </svg>
}

function MonthIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
    <path d="M4 19V9m7 10V5m7 14v-6"/><path d="M2.5 19.5h19"/>
  </svg>
}

function TotalIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
    <path d="m3 8 9-5 9 5-9 5-9-5Z"/><path d="m3 13 9 5 9-5M3 18l9 5 9-5"/>
  </svg>
}

function RefreshIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
    <path d="M19 8a7.5 7.5 0 1 0 .4 7.5"/><path d="M19 3v5h-5"/>
  </svg>
}
