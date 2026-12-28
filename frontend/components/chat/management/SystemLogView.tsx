'use client'

import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type { RequestJson } from '@/components/chat/management/schedules'
import { Select } from '../shared/Select'
import styles from './SystemLogView.module.css'
import { ProcessLogConsole } from './ProcessLogConsole'

type LogEntry = {
  id: string
  trace_id: string | null
  created_at: string
  level: string
  source: string
  business_module: string
  message: string
  details: Record<string, unknown>
}

type LogPage = { items: LogEntry[]; next_offset: number | null; scan_limited?: boolean }

const initial_filters = { hours: '24', level: '', business_module: '', source: '', trace_id: '', keyword: '' }
const date_format = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
})
const source_labels: Record<string, string> = { api: 'API 请求', backend: '后端运行', frontend: '浏览器' }
const business_module_labels: Record<string, string> = {
  chat: '问答',
  files: '文件与分发',
  schedules: '自动化任务',
  mcp: 'MCP 管理',
  agent_config: '智能体管理',
  models: '模型管理',
  system: '系统管理',
  channels: '渠道',
  devices: '设备',
  frontend: '前端异常',
  other: '其他',
}
const level_labels: Record<string, string> = { INFO: '信息', WARNING: '告警', ERROR: '错误', CRITICAL: '严重' }

function request_brief(details: Record<string, unknown>): string {
  const request = isRecord(details.request) ? details.request : {}
  const candidates = [request.json, details.query, details.path_params]
  for (const value of candidates) {
    if (value === undefined || value === null) continue
    if (isRecord(value) && Object.keys(value).length === 0) continue
    const text = typeof value === 'string' ? value : JSON.stringify(value)
    if (text && text !== '{}') return text.length > 88 ? text.slice(0, 85) + '...' : text
  }
  if (typeof request.content_type === 'string' && typeof request.bytes === 'number') {
    return `${request.content_type} · ${request.bytes} bytes`
  }
  return '无参数'
}

export function SystemLogView({ request_json }: { request_json: RequestJson }) {
  const [draft, set_draft] = useState(initial_filters)
  const [search, set_search] = useState({ filters: initial_filters, offset: 0 })
  const [page, set_page] = useState<LogPage | null>(null)
  const [error, set_error] = useState('')
  const [loading, set_loading] = useState(true)
  const [selected_id, set_selected_id] = useState<string | null>(null)
  const [copied_id, set_copied_id] = useState<string | null>(null)
  const [notice, set_notice] = useState('')
  const [mode, set_mode] = useState<'structured' | 'raw'>('structured')

  useEffect(() => {
    if (mode !== 'structured') return
    const controller = new AbortController()
    const query = new URLSearchParams({ offset: String(search.offset) })
    for (const [key, value] of Object.entries(search.filters)) {
      if (!value.trim()) continue
      if (key === 'source' && value.startsWith('category:')) query.set('category', value.slice(9))
      else query.set(key, key === 'trace_id' ? value.trim().toLowerCase() : value.trim())
    }
    set_loading(true)
    set_error('')
    set_selected_id(null)
    set_copied_id(null)
    set_notice('')
    void request_json<LogPage>('/api/system/logs?' + query, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) set_page(result) })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) set_error(reason instanceof Error ? reason.message : '无法读取系统日志。')
      })
      .finally(() => { if (!controller.signal.aborted) set_loading(false) })
    return () => controller.abort()
  }, [mode, search, request_json])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    set_search({ filters: draft, offset: 0 })
  }

  function follow_trace(trace_id: string) {
    const filters = { ...search.filters, level: '', business_module: '', source: '', keyword: '', trace_id }
    set_draft(filters)
    set_search({ filters, offset: 0 })
  }

  async function copy_trace(trace_id: string) {
    try {
      await navigator.clipboard.writeText(trace_id)
      set_copied_id(trace_id)
      set_notice('已复制 Trace ID。')
    } catch {
      set_notice('无法自动复制，请选中 Trace ID 后手动复制。')
    }
  }

  return <section className={styles.page} aria-labelledby="system-log-title">
    <header className={styles.header}>
      <div><h1 id="system-log-title">日志管理</h1><p>结构化检索业务日志，或切换到原始模式查看 App 进程全部输出。</p></div>
      <div className={styles.headerActions}>
        <div className={styles.modeSwitch} role="group" aria-label="日志展示方式">
          <button type="button" aria-pressed={mode === 'structured'} onClick={() => set_mode('structured')}>结构化日志</button>
          <button type="button" aria-pressed={mode === 'raw'} onClick={() => set_mode('raw')}>原始进程日志</button>
        </div>
        {mode === 'structured' && <button type="button" className={styles.secondary} disabled={loading}
          onClick={() => set_search({ ...search })}>刷新</button>}
      </div>
    </header>
    {mode === 'raw' ? <ProcessLogConsole request_json={request_json} /> : <>
    <form className={styles.filters} onSubmit={submit}>
      <label>时间范围<Select value={draft.hours} options={[
        { value: '1', label: '最近 1 小时' },
        { value: '24', label: '最近 24 小时' },
        { value: '168', label: '最近 7 天' },
        { value: '720', label: '最近 30 天' },
        { value: '2160', label: '最近 90 天' },
      ]} onChange={(value) => set_draft({ ...draft, hours: value })} /></label>
      <label>级别<Select value={draft.level} options={[
        { value: '', label: '全部级别' },
        { value: 'ERROR', label: '错误' },
        { value: 'WARNING', label: '告警' },
        { value: 'CRITICAL', label: '严重' },
        { value: 'INFO', label: '信息' },
      ]} onChange={(value) => set_draft({ ...draft, level: value })} /></label>
      <label>业务模块<Select value={draft.business_module} options={[
        { value: '', label: '全部模块' },
        ...Object.entries(business_module_labels).map(([value, label]) => ({ value, label })),
      ]} onChange={(value) => set_draft({ ...draft, business_module: value })} /></label>
      <label>日志范围<Select value={draft.source} options={[{ value: '', label: '全部日志' }]} groups={[
        {
          label: '类别',
          options: [
            { value: 'category:app', label: '系统运行' },
            { value: 'category:error', label: '异常日志' },
            { value: 'category:access', label: 'HTTP 请求' },
            { value: 'category:agent', label: '智能体执行' },
          ],
        },
        {
          label: '来源',
          options: [
            { value: 'api', label: 'API 请求' },
            { value: 'backend', label: '后端运行' },
            { value: 'frontend', label: '浏览器' },
          ],
        },
      ]} onChange={(value) => set_draft({ ...draft, source: value })} /></label>
      <label>Trace ID<input value={draft.trace_id} placeholder="32 位链路编号" spellCheck={false}
        pattern="[0-9a-fA-F]{32}" maxLength={32}
        onChange={(event) => set_draft({ ...draft, trace_id: event.target.value })} /></label>
      <label>关键词<input value={draft.keyword} placeholder="接口路径或日志消息" maxLength={120}
        onChange={(event) => set_draft({ ...draft, keyword: event.target.value })} /></label>
      <div className={styles.filterActions}>
        <button type="submit" className={styles.primary}>查询</button>
        <button type="button" className={styles.secondary} onClick={() => {
          set_draft(initial_filters)
          set_search({ filters: initial_filters, offset: 0 })
        }}>重置</button>
      </div>
    </form>
    {!loading && !error && page?.scan_limited && <p className={styles.scanNotice} role="status">
      已达到单次扫描上限，当前结果可能不完整。可缩短时间范围后重试。
    </p>}
    <div className={styles.results} aria-busy={loading}>
      {error ? <p role="alert" className={styles.stateError}>{error}</p> :
        loading ? <p role="status" className={styles.state}>正在查询日志…</p> :
        !page?.items.length ? <p className={styles.state}>当前条件下没有日志。可调整时间范围或级别后重试。</p> :
        <table className={styles.table}>
          <thead><tr><th>发生时间</th><th>级别</th><th>业务模块</th><th>事件</th><th>请求参数</th><th>耗时</th><th>详情</th></tr></thead>
          {page.items.map((log) => <tbody key={log.id}>
            <tr>
              <td><time dateTime={log.created_at} title={log.created_at}>{date_format.format(new Date(log.created_at))}</time></td>
              <td><span className={styles.level} data-level={log.level}>{level_labels[log.level] ?? log.level}</span></td>
              <td><span className={styles.businessModule} data-module={log.business_module}>
                {business_module_labels[log.business_module] ?? log.business_module}
              </span><small className={styles.sourceLabel}>{source_labels[log.source] ?? log.source}</small></td>
              <td className={styles.message}>{log.message}</td>
              <td className={styles.requestBrief} title={request_brief(log.details)}>{request_brief(log.details)}</td>
              <td className={styles.duration}>{typeof log.details.duration_ms === 'number' ? log.details.duration_ms + ' ms' : '—'}</td>
              <td><button type="button" className={styles.textButton} aria-expanded={selected_id === log.id}
                aria-controls={'log-detail-' + log.id} onClick={() => {
                  set_selected_id(selected_id === log.id ? null : log.id)
                  set_notice('')
                }}>{selected_id === log.id ? '收起' : '查看'}</button></td>
            </tr>
            {selected_id === log.id && <tr className={styles.detailRow} id={'log-detail-' + log.id}><td colSpan={7}>
              <LogDetail log={log} copied={copied_id === log.trace_id && copied_id !== null}
                notice={notice} on_copy={copy_trace} on_trace={follow_trace} />
            </td></tr>}
          </tbody>)}
        </table>}
    </div>
    {!loading && !error && page && (search.offset > 0 || page.next_offset !== null) && <nav className={styles.pagination} aria-label="日志分页">
      <button type="button" className={styles.secondary} disabled={search.offset === 0}
        onClick={() => set_search({ ...search, offset: Math.max(0, search.offset - 40) })}>上一页</button>
      <span>第 {Math.floor(search.offset / 40) + 1} 页</span>
      <button type="button" className={styles.secondary} disabled={page.next_offset === null}
        onClick={() => { if (page.next_offset !== null) set_search({ ...search, offset: page.next_offset }) }}>下一页</button>
    </nav>}
    </>}
  </section>
}

type ExceptionDetails = {
  type?: unknown
  message?: unknown
  stack?: unknown
  traceback?: unknown
  [key: string]: unknown
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function ExceptionDetailsView({ value }: { value: unknown }) {
  if (!isRecord(value)) {
    return <pre>{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</pre>
  }

  const exception = value as ExceptionDetails
  const { traceback, ...structured } = exception
  return <>
    {typeof traceback === 'string' && <pre className={styles.traceback}>{traceback}</pre>}
    {Object.keys(structured).length > 0 && <details className={styles.exceptionMeta}>
      <summary>结构化异常信息</summary>
      <pre>{JSON.stringify(structured, null, 2)}</pre>
    </details>}
  </>
}

function LogDetail({ log, copied, notice, on_copy, on_trace }: {
  log: LogEntry
  copied: boolean
  notice: string
  on_copy: (trace_id: string) => void
  on_trace: (trace_id: string) => void
}) {
  const { request, response, query, path_params, exception, ...metadata } = log.details
  const sections = [
    { name: '请求参数', value: request ? { query, path_params, body: request } : undefined },
    { name: '响应结果', value: response },
    { name: '运行信息', value: metadata },
  ]
  return <div className={styles.detail}>
    {log.trace_id && <div className={styles.trace}>
      <span>Trace ID</span><code>{log.trace_id}</code>
      <button type="button" className={styles.textButton} onClick={() => on_copy(log.trace_id!)}>{copied ? '已复制' : '复制'}</button>
      <button type="button" className={styles.textButton} onClick={() => on_trace(log.trace_id!)}>查看同链路</button>
      {notice && <span role="status">{notice}</span>}
    </div>}
    <div className={styles.detailGrid}>
      {exception !== undefined && <section className={styles.exceptionSection}>
        <h2>异常详情</h2>
        <ExceptionDetailsView value={exception} />
      </section>}
      {sections.filter((section) => section.value !== undefined).map(({ name, value }) => <section key={name}>
        <h2>{name}</h2><pre>{JSON.stringify(value, null, 2)}</pre>
      </section>)}
    </div>
  </div>
}
