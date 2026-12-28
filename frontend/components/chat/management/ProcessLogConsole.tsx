'use client'

import { useCallback, useEffect, useRef, useState } from 'react'

import type { RequestJson } from '@/components/chat/management/schedules'
import { Select } from '../shared/Select'
import styles from './SystemLogView.module.css'

type Segment = { segment: string; label: string; size: number; modified_at: string }
type Meta = { available: boolean; segments: Segment[] }
type Line = { offset: number; text: string }
type Page = {
  segment: string
  file_size: number
  modified_at: string | null
  lines: Line[]
  next_before: number | null
  next_after: number | null
  has_more: boolean
  reset: boolean
}

const MAX_VISIBLE_LINES = 5000

function error_text(reason: unknown): string {
  return reason instanceof Error ? reason.message : '无法读取原始进程日志。'
}

export function ProcessLogConsole({ request_json }: { request_json: RequestJson }) {
  const [segments, set_segments] = useState<Segment[]>([])
  const [segment, set_segment] = useState('current')
  const [limit, set_limit] = useState(300)
  const [lines, set_lines] = useState<Line[]>([])
  const [before, set_before] = useState<number | null>(null)
  const [after, set_after] = useState<number | null>(null)
  const [has_more, set_has_more] = useState(false)
  const [follow, set_follow] = useState(false)
  const [loading, set_loading] = useState(true)
  const [loading_older, set_loading_older] = useState(false)
  const [available, set_available] = useState<boolean | null>(null)
  const [error, set_error] = useState('')
  const [notice, set_notice] = useState('')
  const consoleRef = useRef<HTMLPreElement | null>(null)
  const afterRef = useRef<number | null>(null)
  const segmentRef = useRef('current')

  segmentRef.current = segment
  afterRef.current = after

  const load_latest = useCallback(async () => {
    set_loading(true)
    set_error('')
    set_notice('')
    try {
      const query = new URLSearchParams({ segment, limit: String(limit) })
      const page = await request_json<Page>('/api/system/process-logs?' + query)
      set_lines(page.lines)
      set_before(page.next_before)
      set_after(page.next_after)
      afterRef.current = page.next_after
      set_has_more(page.has_more)
    } catch (reason) {
      set_error(error_text(reason))
    } finally {
      set_loading(false)
    }
  }, [limit, request_json, segment])

  useEffect(() => {
    const controller = new AbortController()
    void request_json<Meta>('/api/system/process-logs/meta', { signal: controller.signal })
      .then((meta) => {
        if (controller.signal.aborted) return
        set_segments(meta.segments)
        set_available(meta.available)
        if (meta.segments.length && !meta.segments.some((item) => item.segment === segmentRef.current)) {
          set_segment(meta.segments[0].segment)
        }
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          set_available(false)
          set_error(error_text(reason))
        }
      })
    return () => controller.abort()
  }, [request_json])

  useEffect(() => {
    // 没有 console.log 时不再请求列表，避免把空状态渲染成 404 错误。
    if (available !== true) {
      set_loading(false)
      return
    }
    void load_latest()
  }, [available, load_latest])

  useEffect(() => {
    if (!follow) return
    let active = true
    let timer = 0
    const poll = async () => {
      const cursor = afterRef.current
      if (cursor === null) return
      try {
        const query = new URLSearchParams({
          segment: segmentRef.current,
          after: String(cursor),
          limit: String(limit),
        })
        const page = await request_json<Page>('/api/system/process-logs/live?' + query)
        if (!active) return
        if (page.reset) {
          await load_latest()
          return
        }
        if (page.lines.length) {
          set_lines((previous) => [...previous, ...page.lines].slice(-MAX_VISIBLE_LINES))
        }
        set_after(page.next_after)
        afterRef.current = page.next_after
      } catch (reason) {
        if (active) set_error(error_text(reason))
      } finally {
        if (active) timer = window.setTimeout(poll, 1000)
      }
    }
    timer = window.setTimeout(poll, 1000)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [follow, limit, load_latest, request_json])

  useEffect(() => {
    if (!follow || !consoleRef.current) return
    consoleRef.current.scrollTop = consoleRef.current.scrollHeight
  }, [follow, lines])

  async function load_older() {
    if (before === null || loading_older) return
    set_loading_older(true)
    set_error('')
    try {
      const query = new URLSearchParams({ segment, before: String(before), limit: String(limit) })
      const page = await request_json<Page>('/api/system/process-logs?' + query)
      set_lines((previous) => {
        const merged = [...page.lines, ...previous]
        if (merged.length > MAX_VISIBLE_LINES) {
          set_notice(`当前窗口最多保留 ${MAX_VISIBLE_LINES} 行，已移除较新的部分内容。`)
          return merged.slice(0, MAX_VISIBLE_LINES)
        }
        return merged
      })
      set_before(page.next_before)
      set_has_more(page.has_more)
    } catch (reason) {
      set_error(error_text(reason))
    } finally {
      set_loading_older(false)
    }
  }

  return <div className={styles.rawPanel}>
    <div className={styles.rawToolbar}>
      <label>日志文件<Select
        value={segment}
        options={segments.length === 0
          ? [{ value: 'current', label: '未找到控制台日志' }]
          : segments.map((item) => ({ value: item.segment, label: item.label }))}
        onChange={set_segment}
      /></label>
      <label>显示行数<Select
        value={String(limit)}
        disabled={available !== true}
        options={[
          { value: '200', label: '200 行' },
          { value: '500', label: '500 行' },
          { value: '1000', label: '1000 行' },
        ]}
        onChange={(value) => set_limit(Number(value))}
      /></label>
      <label className={styles.followToggle}><input type="checkbox" checked={follow} disabled={available !== true}
        onChange={(event) => set_follow(event.target.checked)} />实时跟随</label>
      <button type="button" className={styles.secondary} disabled={loading || available !== true}
        onClick={() => void load_latest()}>刷新</button>
      <button type="button" className={styles.secondary} disabled={!has_more || loading_older}
        onClick={() => void load_older()}>{loading_older ? '加载中…' : '加载更早'}</button>
    </div>
    <p className={styles.rawWarning}>原始日志用于故障排查，可能包含请求地址、模型返回或业务数据。页面按窗口读取，不会自动加载整个文件。</p>
    {error && <p className={styles.stateError} role="alert">{error}</p>}
    {notice && <p className={styles.scanNotice} role="status">{notice}</p>}
    <pre className={styles.rawConsole} ref={consoleRef} aria-label="App 进程原始日志">
      {available === false
        ? `当前部署未生成进程控制台日志文件。\n\n原始日志需要把 App 进程的 stdout 重定向到 ${'console.log'} 才能查看；\n本地直接运行 python -m deepclaw.main 时输出在你的终端里，不会落到该文件。`
        : loading ? '正在读取原始进程日志…' : lines.length ? lines.map((line) => line.text).join('\n') : '暂无可显示的原始进程日志。'}
    </pre>
  </div>
}
