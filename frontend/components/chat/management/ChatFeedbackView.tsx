'use client'

import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'

import { Pagination } from '@/components/chat/shared/Pagination'
import type { RequestJson } from './schedules'
import styles from './ChatFeedbackView.module.css'

type FeedbackRating = 'like' | 'dislike'
type RatingFilter = 'all' | FeedbackRating

type FeedbackItem = {
  id: string
  user_id: string
  username: string | null
  display_name: string | null
  thread_id: string
  answer_index: number
  rating: FeedbackRating
  question: string
  answer: string
  created_at: string
  updated_at: string
}

type FeedbackPage = {
  items: FeedbackItem[]
  total: number
  page: number
  page_size: number
  like_count: number
  dislike_count: number
}

const PAGE_SIZE = 20
const CLAMP_CHAR_LIMIT = 120
const number_formatter = new Intl.NumberFormat('zh-CN')
const time_formatter = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

const rating_options: { value: RatingFilter; label: string }[] = [
  { value: 'all', label: '全部' },
  { value: 'like', label: '点赞' },
  { value: 'dislike', label: '点踩' },
]

function format_time(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : time_formatter.format(date)
}

export function ChatFeedbackView({ request_json, can_manage }: {
  request_json: RequestJson
  can_manage: boolean
}) {
  const [draft_search, set_draft_search] = useState('')
  const [search, set_search] = useState('')
  const [rating, set_rating] = useState<RatingFilter>('all')
  const [page, set_page] = useState(1)
  const [data, set_data] = useState<FeedbackPage | null>(null)
  const [loading, set_loading] = useState(true)
  const [error, set_error] = useState('')
  const [refresh_version, set_refresh_version] = useState(0)
  const [selected_ids, set_selected_ids] = useState<Set<string>>(() => new Set())
  const [deleting, set_deleting] = useState(false)

  useEffect(() => {
    const controller = new AbortController()

    async function load_feedback(): Promise<void> {
      set_loading(true)
      const query = new URLSearchParams({
        search,
        rating,
        page: String(page),
        page_size: String(PAGE_SIZE),
      })
      try {
        const result = await request_json<FeedbackPage>('/api/system/chat-feedback?' + query, {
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
        set_selected_ids(new Set())
      } catch (reason) {
        if (controller.signal.aborted) return
        set_error(reason instanceof Error ? reason.message : '无法读取反馈记录。')
      } finally {
        if (!controller.signal.aborted) set_loading(false)
      }
    }

    void load_feedback()
    return () => controller.abort()
  }, [page, rating, refresh_version, request_json, search])

  function refresh(): void {
    set_refresh_version((current) => current + 1)
  }

  function submit_search(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    const next_search = draft_search.trim()
    set_page(1)
    if (next_search === search) {
      refresh()
      return
    }
    set_search(next_search)
  }

  function change_rating(value: RatingFilter): void {
    set_rating(value)
    set_page(1)
  }

  function toggle_selected(id: string): void {
    set_selected_ids((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  async function delete_ids(ids: string[]): Promise<void> {
    if (ids.length === 0 || deleting) return
    set_deleting(true)
    try {
      await request_json<{ deleted_count: number }>('/api/system/chat-feedback/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids }),
      })
      set_selected_ids(new Set())
      set_error('')
      const remaining = (data?.items.length ?? 0) - ids.length
      if (remaining <= 0 && page > 1) set_page(page - 1)
      else refresh()
    } catch (reason) {
      set_error(reason instanceof Error ? reason.message : '删除反馈记录失败。')
    } finally {
      set_deleting(false)
    }
  }

  function delete_single(id: string): void {
    if (!window.confirm('确认删除这条反馈记录？删除后不可恢复。')) return
    void delete_ids([id])
  }

  function delete_selected(): void {
    const ids = Array.from(selected_ids)
    if (ids.length === 0) return
    if (!window.confirm(`确认删除选中的 ${ids.length} 条反馈记录？删除后不可恢复。`)) return
    void delete_ids(ids)
  }

  const items = data?.items ?? []
  const all_selected = items.length > 0 && items.every((item) => selected_ids.has(item.id))

  function toggle_all(): void {
    set_selected_ids(all_selected ? new Set() : new Set(items.map((item) => item.id)))
  }

  const page_total = Math.max(1, Math.ceil((data?.total ?? 0) / (data?.page_size || PAGE_SIZE)))
  return <section className={styles.page} data-system-chat-feedback aria-labelledby="chat-feedback-title">
    <header className={styles.header}>
      <div>
        <h1 id="chat-feedback-title">反馈管理</h1>
        <p>查看用户对聊天回答的点赞与点踩记录。</p>
      </div>
      <button type="button" className={styles.refresh} onClick={refresh} disabled={loading || deleting}
        data-spinning={loading}>
        <RefreshIcon />刷新
      </button>
    </header>

    {error && <div className={styles.error} role="alert">
      <span>{error}</span>
      <button type="button" onClick={refresh}>重试</button>
    </div>}

    <div className={styles.metrics} aria-busy={loading}>
      <MetricCard tone="like" label="点赞" value={data?.like_count} loading={loading && data === null}>
        <LikeIcon />
      </MetricCard>
      <MetricCard tone="dislike" label="点踩" value={data?.dislike_count} loading={loading && data === null}>
        <DislikeIcon />
      </MetricCard>
    </div>

    <div className={styles.toolbar}>
      <div className={styles.toolbarLeft}>
        {can_manage && <label className={styles.selectAll}>
          <input type="checkbox" className={styles.checkbox} checked={all_selected}
            disabled={items.length === 0 || deleting} onChange={toggle_all} />
          <span>全选本页{selected_ids.size > 0 ? `（已选 ${selected_ids.size} 条）` : ''}</span>
        </label>}
        <form className={styles.searchForm} onSubmit={submit_search} role="search">
          <input className={styles.searchInput} type="search" value={draft_search} maxLength={200}
            placeholder="搜索问题、回答或账号" aria-label="搜索反馈记录"
            onChange={(event) => set_draft_search(event.target.value)} />
          <button type="submit" className={styles.searchButton}>搜索</button>
        </form>
      </div>
      <div className={styles.toolbarSide}>
        <div className={styles.filters} role="group" aria-label="按评级筛选">
          {rating_options.map((option) => <button key={option.value} type="button"
            aria-pressed={rating === option.value}
            onClick={() => change_rating(option.value)}>{option.label}</button>)}
        </div>
        {can_manage && <button type="button" className={styles.batchDelete}
          disabled={selected_ids.size === 0 || deleting} onClick={delete_selected}>
          <TrashIcon />批量删除 ({selected_ids.size})
        </button>}
      </div>
    </div>

    <div className={styles.list} aria-busy={loading}>
      {loading && data === null
        ? <p className={styles.state}>正在加载…</p>
        : data && data.items.length === 0
          ? <div className={styles.empty}>
            <span className={styles.emptyIcon} aria-hidden="true"><EmptyIcon /></span>
            <h2>暂无反馈记录</h2>
            <p>用户对聊天回答点赞或点踩后，记录会出现在这里；也可以调整搜索关键词或筛选条件再试。</p>
          </div>
          : items.map((item) => <FeedbackCard key={item.id} item={item} can_manage={can_manage}
            selected={selected_ids.has(item.id)} deleting={deleting}
            on_toggle_select={toggle_selected} on_delete={delete_single} />)}
    </div>

    {data !== null && data.total > 0 && <Pagination page={page} pageTotal={page_total} total={data.total}
      onPrev={() => set_page((current) => Math.max(1, current - 1))}
      onNext={() => set_page((current) => Math.min(page_total, current + 1))} />}
  </section>
}

function MetricCard({ tone, label, value, loading, children }: {
  tone: FeedbackRating
  label: string
  value?: number
  loading: boolean
  children: ReactNode
}) {
  return <article className={styles.metric} data-tone={tone}>
    <div className={styles.metricTop}>
      <span className={styles.icon} aria-hidden="true">{children}</span>
      <span className={styles.label}>{label}</span>
    </div>
    <div className={styles.value}>{loading && value === undefined ? '—' : number_formatter.format(value ?? 0)}
      <small>条</small></div>
    <p>{tone === 'like' ? '全部账号累计点赞数' : '全部账号累计点踩数'}</p>
  </article>
}

function FeedbackCard({ item, can_manage, selected, deleting, on_toggle_select, on_delete }: {
  item: FeedbackItem
  can_manage: boolean
  selected: boolean
  deleting: boolean
  on_toggle_select: (id: string) => void
  on_delete: (id: string) => void
}) {
  const display_name = item.display_name?.trim() || ''
  const username = item.username?.trim() || ''
  const primary_name = display_name || username || item.user_id
  const secondary_name = display_name ? (username ? '@' + username : '') : (username ? item.user_id : '')
  return <article className={styles.card} data-selected={selected}>
    <header className={styles.cardHeader}>
      <div className={styles.authorBlock}>
        {can_manage && <input type="checkbox" className={styles.checkbox} checked={selected}
          disabled={deleting} aria-label={`选择 ${primary_name} 的这条反馈`}
          onChange={() => on_toggle_select(item.id)} />}
        <div className={styles.author}>
          <span className={styles.authorName}>{primary_name}</span>
          {secondary_name && <span className={styles.authorMeta}>{secondary_name}</span>}
        </div>
      </div>
      <div className={styles.cardMeta}>
        <time className={styles.time} dateTime={item.created_at}>{format_time(item.created_at)}</time>
        <span className={styles.rating} data-rating={item.rating}>
          {item.rating === 'like' ? <LikeIcon /> : <DislikeIcon />}
          {item.rating === 'like' ? '点赞' : '点踩'}
        </span>
        {can_manage && <button type="button" className={styles.deleteButton} disabled={deleting}
          title="删除这条反馈" aria-label="删除这条反馈" onClick={() => on_delete(item.id)}>
          <TrashIcon />
        </button>}
      </div>
    </header>
    <TextBlock label="问题" text={item.question} />
    <TextBlock label="回答" text={item.answer} />
    <footer className={styles.cardFooter}>
      <span className={styles.threadId} title={item.thread_id}>会话 {item.thread_id}</span>
      <span className={styles.answerIndex}>第 {item.answer_index + 1} 条回答</span>
    </footer>
  </article>
}

function TextBlock({ label, text }: { label: string; text: string }) {
  const [expanded, set_expanded] = useState(false)
  const content = text.trim() ? text : '（无内容）'
  const collapsible = text.split('\n').length > 3 || text.length > CLAMP_CHAR_LIMIT
  return <section className={styles.block}>
    <div className={styles.blockLabel}>{label}</div>
    <div className={styles.quote}>
      <p className={styles.quoteText} data-expanded={expanded}>{content}</p>
      {collapsible && <button type="button" className={styles.toggle} aria-expanded={expanded}
        onClick={() => set_expanded((current) => !current)}>{expanded ? '收起' : '展开全部'}</button>}
    </div>
  </section>
}

function LikeIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round">
    <path d="M7 10.5 11 3a2.2 2.2 0 0 1 2.2 2.2v3.3h5a2 2 0 0 1 2 2.4l-1.2 6A2 2 0 0 1 17 18.5H7"/>
    <path d="M7 10.5H3.5V20H7z"/>
  </svg>
}

function DislikeIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round">
    <path d="M17 13.5 13 21a2.2 2.2 0 0 1-2.2-2.2v-3.3h-5a2 2 0 0 1-2-2.4l1.2-6A2 2 0 0 1 7 5.5h10"/>
    <path d="M17 13.5h3.5V4H17z"/>
  </svg>
}

function EmptyIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"
    strokeLinecap="round" strokeLinejoin="round">
    <path d="M20.5 12.5a8 8 0 0 1-8 8H4l1.7-3.4A8 8 0 1 1 20.5 12.5Z"/>
    <path d="M8.5 11h7M8.5 14.5h4"/>
  </svg>
}

function TrashIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round">
    <path d="M4.5 6.5h15"/><path d="M9.5 6.5V4.2h5v2.3"/>
    <path d="M6.5 6.5 7.6 20h8.8l1.1-13.5"/><path d="M10.5 10.5v6M13.5 10.5v6"/>
  </svg>
}

function RefreshIcon() {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
    <path d="M19 8a7.5 7.5 0 1 0 .4 7.5"/><path d="M19 3v5h-5"/>
  </svg>
}
