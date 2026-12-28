'use client'

import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import type { RequestJson } from '@/components/chat/management/schedules'
import { Select } from '../shared/Select'
import styles from './AccountUsageTable.module.css'

type AccountUsageItem = {
  user_id: string
  username: string | null
  display_name: string | null
  role: string
  is_active: boolean
  online: boolean
  daily_usage: number
  monthly_usage: number
  total_usage: number
  last_used_at: string | null
}

type AccountUsagePage = {
  items: AccountUsageItem[]
  total: number
  page: number
  page_size: number
}

type SortBy = 'total_usage' | 'daily_usage' | 'monthly_usage' | 'last_used_at'

const PAGE_SIZE = 20
const number_formatter = new Intl.NumberFormat('zh-CN')
const time_formatter = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

export function AccountUsageTable({ request_json }: { request_json: RequestJson }) {
  const [draft_search, set_draft_search] = useState('')
  const [search, set_search] = useState('')
  const [sort_by, set_sort_by] = useState<SortBy>('total_usage')
  const [page, set_page] = useState(1)
  const [data, set_data] = useState<AccountUsagePage | null>(null)
  const [loading, set_loading] = useState(true)
  const [error, set_error] = useState('')
  const [refresh_version, set_refresh_version] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    async function load_accounts(silent: boolean): Promise<void> {
      if (!silent) set_loading(true)
      const query = new URLSearchParams({
        search,
        page: String(page),
        page_size: String(PAGE_SIZE),
        sort_by,
      })
      try {
        const result = await request_json<AccountUsagePage>('/api/system/usage/accounts?' + query, {
          signal: controller.signal,
        })
        if (controller.signal.aborted) return
        const last_page = Math.max(1, Math.ceil(result.total / PAGE_SIZE))
        if (page > last_page) {
          set_page(last_page)
          return
        }
        set_data(result)
        set_error('')
      } catch (reason) {
        if (controller.signal.aborted) return
        set_error(reason instanceof Error ? reason.message : '无法读取账号使用量。')
      } finally {
        if (!controller.signal.aborted) set_loading(false)
      }
    }

    void load_accounts(false)
    const timer = window.setInterval(() => void load_accounts(true), 30_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [page, refresh_version, request_json, search, sort_by])

  function submit_search(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    const next_search = draft_search.trim()
    set_page(1)
    if (next_search === search) {
      set_refresh_version((current) => current + 1)
      return
    }
    set_search(next_search)
  }

  function change_sort(value: SortBy): void {
    set_sort_by(value)
    set_page(1)
  }

  const total_pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE))
  return <section className={styles.panel} aria-labelledby="account-usage-title">
    <header className={styles.header}>
      <div>
        <h2 id="account-usage-title">账号使用量</h2>
        <p>每个账号发送一次问题计一次，默认按累计使用量降序排列。</p>
      </div>
      <span className={styles.totalBadge}>共 {number_formatter.format(data?.total ?? 0)} 个账号</span>
    </header>

    <div className={styles.toolbar}>
      <form className={styles.searchForm} onSubmit={submit_search}>
        <label htmlFor="account-usage-search">搜索账号</label>
        <div className={styles.searchControl}>
          <input id="account-usage-search" value={draft_search} maxLength={64} placeholder="用户名或显示名"
            onChange={(event) => set_draft_search(event.target.value)} />
          <button type="submit">搜索</button>
        </div>
      </form>
      <label className={styles.sortSelect}>排序
        <Select
          value={sort_by}
          options={[
            { value: 'total_usage', label: '累计使用量降序' },
            { value: 'monthly_usage', label: '本月使用量降序' },
            { value: 'daily_usage', label: '今日使用量降序' },
            { value: 'last_used_at', label: '最近使用时间降序' },
          ]}
          onChange={(value) => change_sort(value as SortBy)}
        />
      </label>
      <button type="button" className={styles.refresh} onClick={() => set_refresh_version((current) => current + 1)}
        disabled={loading}>刷新</button>
    </div>

    {error && <p className={styles.error} role="alert">{error}</p>}
    <div className={styles.tableWrap} aria-busy={loading}>
      {error && !data ? null : loading && !data ? <p className={styles.state}>正在加载账号使用量…</p> : data && data.items.length === 0 ?
        <p className={styles.state}>没有匹配的账号。</p> :
        <table className={styles.table}>
          <thead><tr>
            <th>账号</th><th>状态</th><th>今日</th><th>本月</th><th>累计使用量</th><th>最近使用</th>
          </tr></thead>
          <tbody>{data?.items.map((item) => <AccountRow key={item.user_id} item={item} />)}</tbody>
        </table>}
    </div>

    <footer className={styles.footer}>
      <span>第 {page} / {total_pages} 页</span>
      <div>
        <button type="button" onClick={() => set_page((current) => Math.max(1, current - 1))}
          disabled={page <= 1 || loading}>上一页</button>
        <button type="button" onClick={() => set_page((current) => Math.min(total_pages, current + 1))}
          disabled={page >= total_pages || loading}>下一页</button>
      </div>
    </footer>
  </section>
}

function AccountRow({ item }: { item: AccountUsageItem }) {
  const display_name = item.display_name?.trim()
  const primary_name = display_name || item.username || item.user_id
  const role_label = item.role === 'admin' ? '管理员' : '普通用户'
  const status_label = !item.is_active ? '已停用' : item.online ? '在线' : '离线'
  return <tr data-active={item.is_active} data-online={item.online}>
    <td>
      <div className={styles.accountName}>{primary_name}</div>
      <div className={styles.accountMeta}>
        {display_name && item.username ? <span>@{item.username}</span> : <span>{role_label}</span>}
        {display_name && item.username && <span>{role_label}</span>}
      </div>
    </td>
    <td><span className={styles.status} data-status={!item.is_active ? 'disabled' : item.online ? 'online' : 'offline'}>
      <i />{status_label}
    </span></td>
    <td className={styles.count}>{number_formatter.format(item.daily_usage)}</td>
    <td className={styles.count}>{number_formatter.format(item.monthly_usage)}</td>
    <td className={styles.totalCount}>{number_formatter.format(item.total_usage)}<small>次</small></td>
    <td className={styles.lastUsed}>{item.last_used_at ?
      <time dateTime={item.last_used_at}>{time_formatter.format(new Date(item.last_used_at))}</time> : '暂无使用'}</td>
  </tr>
}
