import { Fragment, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import { Select } from '../shared/Select'
import styles from './Schedules.module.css'
import {
  displayScheduleCycle,
  displayScheduleTime,
  OUTPUT_LABELS,
  SCHEDULES_PATH,
  scheduleState,
  scheduleStateLabel,
} from './schedules'
import type { RequestJson, ScheduleRun, ScheduledTask } from './schedules'
import { getApiUrl } from '../utils'

type RunPage = { items: ScheduleRun[]; unread: number }

export type ScheduleGlyphName =
  | 'plus'
  | 'close'
  | 'clock'
  | 'alert'
  | 'lock'
  | 'info'
  | 'history'
  | 'play'
  | 'pause'
  | 'edit'
  | 'trash'
  | 'search'
  | 'refresh'
  | 'download'
  | 'chevron'

const GLYPH_PATHS: Record<ScheduleGlyphName, ReactNode> = {
  plus: <path d="M12 5.5v13M5.5 12h13" />,
  close: <path d="m6.5 6.5 11 11M17.5 6.5l-11 11" />,
  clock: <><circle cx="12" cy="12" r="8.2" /><path d="M12 7.6V12l3 1.9" /></>,
  alert: <><path d="M12 4.6 20.4 19H3.6z" /><path d="M12 10v4.2" /><circle cx="12" cy="16.5" r=".6" fill="currentColor" stroke="none" /></>,
  lock: <><rect x="5.2" y="10.4" width="13.6" height="9.2" rx="2" /><path d="M8.6 10.4V8.1a3.4 3.4 0 0 1 6.8 0v2.3" /></>,
  info: <><circle cx="12" cy="12" r="8.2" /><path d="M12 11.2v5" /><circle cx="12" cy="8" r=".6" fill="currentColor" stroke="none" /></>,
  history: <><path d="M4.6 12a7.4 7.4 0 1 0 2.2-5.3L4.6 8.6" /><path d="M4.6 4.6v4h4" /><path d="M12 8.6v3.6l2.6 1.6" /></>,
  play: <path d="M8.8 6.2 17.8 12l-9 5.8z" />,
  pause: <path d="M9 6.2v11.6M15 6.2v11.6" />,
  edit: <><path d="m5 16.6-.8 3.2 3.2-.8L18.6 7.8a2 2 0 0 0-2.8-2.8z" /><path d="m14.4 6.4 3.2 3.2" /></>,
  trash: <><path d="M5 7h14M9.5 7V5.6h5V7M7 7l.8 12h8.4L17 7" /><path d="M10.5 10.6v5M13.5 10.6v5" /></>,
  search: <><circle cx="11" cy="11" r="5.9" /><path d="m15.5 15.5 4 4" /></>,
  refresh: <><path d="M19 12a7 7 0 0 1-12.2 4.7M5 12a7 7 0 0 1 12.2-4.7" /><path d="M17.6 3.9v3.6H14M6.4 20.1v-3.6H10" /></>,
  download: <><path d="M12 4.6v9.8" /><path d="m8 10.6 4 4 4-4" /><path d="M5 18.6h14" /></>,
  chevron: <path d="m7 10 5 5 5-5" />,
}

/**
 * 渲染定时任务界面使用的线性图标。
 *
 * Args:
 *   name: 图标名称。
 *   className: 附加样式类名。
 */
export function ScheduleGlyph({ name, className }: { name: ScheduleGlyphName; className?: string }) {
  return (
    <svg
      aria-hidden="true"
      className={className ? `${styles.glyph} ${className}` : styles.glyph}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {GLYPH_PATHS[name]}
    </svg>
  )
}

const STATUS_LABELS: Record<ScheduleRun['status'], string> = {
  running: '执行中',
  succeeded: '成功',
  failed: '失败',
}

/**
 * 合并两组执行记录，优先保留新记录并更新同 id 记录。
 *
 * Args:
 *   fresh: 新读取的记录。
 *   existing: 已加载的记录。
 */
function merge_runs(fresh: ScheduleRun[], existing: ScheduleRun[]): ScheduleRun[] {
  const ids = new Set(fresh.map((run) => run.id))
  return [...fresh, ...existing.filter((run) => !ids.has(run.id))]
}

/**
 * 在右侧抽屉展示任务详情或完整执行历史。
 *
 * Args:
 *   job: 当前任务。
 *   mode: 展示详情或历史。
 *   request_json: 已鉴权的请求函数。
 *   with_auth_headers: 附加当前账号认证头。
 *   can_manage: 是否可操作任务。
 *   on_edit: 打开任务编辑表单。
 *   on_close: 关闭抽屉。
 */
export function ScheduleTaskDrawer({ job, mode, request_json, with_auth_headers, can_manage, on_edit, on_close }: {
  job: ScheduledTask
  mode: 'detail' | 'history'
  request_json: RequestJson
  with_auth_headers: () => HeadersInit
  can_manage: boolean
  on_edit: () => void
  on_close: () => void
}) {
  const dialog_ref = useRef<HTMLDialogElement>(null)
  const polling_ref = useRef(false)
  const [runs, set_runs] = useState<ScheduleRun[]>([])
  const [has_more, set_has_more] = useState(false)
  const [loading, set_loading] = useState(mode === 'history')
  const [loading_more, set_loading_more] = useState(false)
  const [action_busy, set_action_busy] = useState(false)
  const [refresh_key, set_refresh_key] = useState(0)
  const [error, set_error] = useState('')
  const [notice, set_notice] = useState('')
  const [query, set_query] = useState('')
  const [status_filter, set_status_filter] = useState<'all' | ScheduleRun['status']>('all')
  const [expanded_run_id, set_expanded_run_id] = useState<string | null>(null)
  const settings = job.settings
  const state = scheduleState(settings, job.next_at)
  const state_label = scheduleStateLabel(state)
  const has_running = runs.some((run) => run.status === 'running')

  useEffect(() => {
    dialog_ref.current?.showModal()
  }, [])

  useEffect(() => {
    if (mode !== 'history') return
    const controller = new AbortController()
    set_loading(true)
    set_error('')
    set_notice('')
    void request_json<RunPage>(SCHEDULES_PATH + '/' + job.id + '/runs', { signal: controller.signal })
      .then(({ items }) => {
        if (controller.signal.aborted) return
        set_runs((current) => merge_runs(items, current))
        set_has_more(items.length === 50)
      })
      .catch((cause) => {
        if (!controller.signal.aborted) set_error(cause instanceof Error ? cause.message : '执行历史加载失败。')
      })
      .finally(() => {
        if (!controller.signal.aborted) set_loading(false)
      })
    return () => controller.abort()
  }, [job.id, mode, refresh_key, request_json])

  useEffect(() => {
    if (mode !== 'history' || !has_running) return
    const controller = new AbortController()
    const timer = window.setInterval(() => {
      if (polling_ref.current) return
      polling_ref.current = true
      void request_json<RunPage>(SCHEDULES_PATH + '/' + job.id + '/runs', { signal: controller.signal })
        .then(({ items }) => {
          if (!controller.signal.aborted) set_runs((current) => merge_runs(items, current))
        })
        .catch(() => {})
        .finally(() => { polling_ref.current = false })
    }, 1500)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      polling_ref.current = false
    }
  }, [has_running, job.id, mode, request_json])

  /** 重新读取执行历史首页。Args: 无。 */
  function refresh_history() {
    set_refresh_key((current) => current + 1)
  }

  /** 加载更早的执行记录。Args: 无。 */
  async function load_more() {
    const last = runs.at(-1)
    if (!last || loading_more) return
    set_loading_more(true)
    set_error('')
    try {
      const { items } = await request_json<RunPage>(
        SCHEDULES_PATH + '/' + job.id + '/runs?before=' + encodeURIComponent(last.id),
      )
      set_runs((current) => {
        const ids = new Set(current.map((run) => run.id))
        return [...current, ...items.filter((run) => !ids.has(run.id))]
      })
      set_has_more(items.length === 50)
    } catch (cause) {
      set_error(cause instanceof Error ? cause.message : '执行历史加载失败。')
    } finally {
      set_loading_more(false)
    }
  }

  /** 立即执行一次任务，用于验证当前任务配置。Args: 无。 */
  async function run_now() {
    if (action_busy || has_running) return
    set_action_busy(true)
    set_error('')
    set_notice('正在启动测试执行…')
    try {
      const run = await request_json<ScheduleRun>(SCHEDULES_PATH + '/' + job.id + '/run', { method: 'POST' })
      set_runs((current) => [run, ...current.filter((item) => item.id !== run.id)])
      set_notice('测试执行已开始，完成后会自动刷新记录。')
    } catch (cause) {
      set_notice('')
      set_error(cause instanceof Error ? cause.message : '立即执行失败。')
    } finally {
      set_action_busy(false)
    }
  }

  /**
   * 请求并保存带鉴权的执行结果文件。
   *
   * Args:
   *   run: 包含文件名的执行记录。
   */
  async function download(run: ScheduleRun) {
    if (!run.filename) return
    set_error('')
    try {
      const response = await fetch(getApiUrl(SCHEDULES_PATH + '/notifications/' + run.id + '/file'), {
        headers: with_auth_headers(),
      })
      if (!response.ok) throw new Error('下载失败')
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = run.filename
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
    } catch {
      set_error('文件下载失败。')
    }
  }

  const normalized_query = query.trim().toLowerCase()
  const filtered_runs = runs.filter((run) => {
    if (status_filter !== 'all' && run.status !== status_filter) return false
    if (!normalized_query) return true
    return (
      displayScheduleTime(run.scheduled_at).toLowerCase().includes(normalized_query) ||
      (run.message ?? '').toLowerCase().includes(normalized_query)
    )
  })

  return (
    <dialog ref={dialog_ref} className={styles.taskDrawer} onClose={on_close}
      onClick={(event) => { if (event.target === dialog_ref.current) dialog_ref.current?.close() }}
      aria-labelledby="schedule-drawer-title">
      <header className={styles.taskDrawerHeader}>
        <h2 id="schedule-drawer-title">{mode === 'detail' ? '任务详情' : settings.name}</h2>
        <button type="button" className={styles.drawerClose} onClick={() => dialog_ref.current?.close()} aria-label="关闭">
          <ScheduleGlyph name="close" />
        </button>
      </header>

      {mode === 'detail' ? (
        <div className={styles.drawerBody}>
          <div className={styles.detailHead}>
            <h3>{settings.name}</h3>
            <span className={styles.taskStatus} data-status={state}>
              <span className={styles.statusDot} aria-hidden="true" />
              {state_label}
            </span>
          </div>
          <dl className={styles.detailFacts}>
            <div><dt>执行周期</dt><dd>{displayScheduleCycle(settings)}</dd></div>
            <div><dt>输出格式</dt><dd>{OUTPUT_LABELS[settings.output]}</dd></div>
            <div><dt>下次执行</dt><dd>{job.next_at ? displayScheduleTime(job.next_at) : state_label}</dd></div>
            <div><dt>内容来源</dt><dd>{settings.mode === 'generate' ? '执行时由模型生成' : '使用填写的内容'}</dd></div>
            <div>
              <dt>历史执行</dt>
              <dd>
                已执行 <span className={styles.factNumber}>{job.history?.total ?? 0}</span> 次
                {' · '}成功 <span className={styles.factNumber}>{job.history?.succeeded ?? 0}</span> 次
              </dd>
            </div>
            <div><dt>最近执行</dt><dd>{job.history ? displayScheduleTime(job.history.last_scheduled_at) : '尚未执行'}</dd></div>
          </dl>
          <section className={styles.detailContent} aria-labelledby="schedule-content-title">
            <h4 id="schedule-content-title">{settings.mode === 'generate' ? '生成要求' : '内容正文'}</h4>
            <p className={styles.drawerText}>{settings.content}</p>
          </section>
        </div>
      ) : (
        <>
          <div className={styles.taskHistoryToolbar}>
            <div className={styles.historyContext}>
              <span className={styles.taskStatus} data-status={state}>
                <span className={styles.statusDot} aria-hidden="true" />
                {state_label}
              </span>
              <span className={styles.historyCycle}>{displayScheduleCycle(settings)}</span>
            </div>
            {can_manage && <div className={styles.taskHistoryActions}>
              <button type="button" className={styles.secondaryButton} onClick={on_edit}>
                <ScheduleGlyph name="edit" />修改任务
              </button>
              <button type="button" className={styles.primaryButton} disabled={action_busy || has_running} onClick={() => void run_now()}>
                <ScheduleGlyph name="play" />{action_busy || has_running ? '执行中…' : '立即执行'}
              </button>
            </div>}
          </div>

          <div className={styles.taskHistoryBody}>
            <div className={styles.taskHistoryHeading}>
              <div className={styles.panelTitle}>
                <h3>执行历史</h3>
                {runs.length > 0 && <span className={styles.panelCount}>{runs.length}</span>}
              </div>
              <button type="button" className={styles.secondaryButton} disabled={loading || loading_more} onClick={refresh_history}>
                <ScheduleGlyph name="refresh" />刷新
              </button>
            </div>
            <div className={styles.taskHistoryFilters}>
              <div className={styles.searchField}>
                <ScheduleGlyph name="search" className={styles.searchIcon} />
                <input type="text" value={query} onChange={(event) => set_query(event.target.value)} placeholder="搜索执行时间或执行说明" aria-label="搜索执行时间或执行说明" />
              </div>
              <div className={styles.selectField}>
                <Select
                  value={status_filter}
                  options={[
                    { value: 'all', label: '全部状态' },
                    { value: 'running', label: '执行中' },
                    { value: 'succeeded', label: '成功' },
                    { value: 'failed', label: '失败' },
                  ]}
                  onChange={(value) => set_status_filter(value as typeof status_filter)}
                  ariaLabel="筛选执行状态"
                />
              </div>
            </div>
            {notice && <div className={styles.noticeBanner} role="status">
              <ScheduleGlyph name="info" className={styles.noticeIcon} />
              <span>{notice}</span>
            </div>}
            {error && <div className={styles.alertInline} role="alert">
              <ScheduleGlyph name="alert" className={styles.alertIcon} />
              <span>{error}</span>
            </div>}
            {loading && runs.length === 0 && (
              <div className={styles.historySkeleton} role="status" aria-label="正在加载执行历史">
                {[0, 1, 2, 3].map((row) => (
                  <div key={row} className={styles.historySkeletonRow} aria-hidden="true">
                    <span className={styles.skeletonBar} style={{ width: 138, height: 12 }} />
                    <span className={styles.skeletonBar} style={{ width: 52, height: 20, borderRadius: 999 }} />
                    <span className={styles.skeletonBar} style={{ width: 36, height: 12 }} />
                  </div>
                ))}
                <span className={styles.srOnly}>正在加载执行历史…</span>
              </div>
            )}
            {!error && !loading && !filtered_runs.length ? (
              <div className={styles.historyEmpty}>
                <span className={styles.historyEmptyIcon}>
                  <ScheduleGlyph name={runs.length ? 'search' : 'clock'} />
                </span>
                <p className={styles.historyEmptyTitle}>{runs.length ? '没有符合条件的执行记录' : '还没有执行记录'}</p>
                <p className={styles.historyEmptyText}>
                  {runs.length ? '调整搜索关键词或状态筛选后再试。' : '按计划执行或点击「立即执行」后，记录会显示在这里。'}
                </p>
                {runs.length > 0 && (
                  <button type="button" className={styles.secondaryButton} onClick={() => { set_query(''); set_status_filter('all') }}>
                    清除筛选
                  </button>
                )}
              </div>
            ) : null}
            {filtered_runs.length > 0 && (
              <div className={styles.taskHistoryTableWrap}>
                <table className={styles.taskHistoryTable}>
                  <thead><tr><th>执行时间</th><th>状态</th><th>操作</th></tr></thead>
                  <tbody>
                    {filtered_runs.map((run) => {
                      const expanded = expanded_run_id === run.id
                      return (
                        <Fragment key={run.id}>
                          <tr className={styles.runRow} data-expanded={expanded ? '' : undefined}>
                            <td className={styles.runTime}>
                              <time dateTime={run.scheduled_at}>{displayScheduleTime(run.scheduled_at)}</time>
                            </td>
                            <td className={styles.runState}>
                              <span className={styles.runStatus} data-status={run.status}>
                                <span className={styles.statusDot} aria-hidden="true" />
                                {STATUS_LABELS[run.status]}
                              </span>
                            </td>
                            <td className={styles.runAction}>
                              <button type="button" className={styles.detailToggle} aria-expanded={expanded}
                                onClick={() => set_expanded_run_id(expanded ? null : run.id)}>
                                {expanded ? '收起' : '详情'}
                                <ScheduleGlyph name="chevron" className={styles.chevron} />
                              </button>
                            </td>
                          </tr>
                          {expanded && (
                            <tr className={styles.runDetailRow}>
                              <td colSpan={3}>
                                <div className={styles.runDetail}>
                                  <p className={styles.runMessage}>
                                    {run.message || (run.status === 'running' ? '任务正在执行，完成后会在这里显示执行说明。' : '暂无执行说明')}
                                  </p>
                                  <div className={styles.runDetailFacts}>
                                    <div><span>计划时间</span><time dateTime={run.scheduled_at}>{displayScheduleTime(run.scheduled_at)}</time></div>
                                    {run.finished_at && <div><span>结束时间</span><time dateTime={run.finished_at}>{displayScheduleTime(run.finished_at)}</time></div>}
                                  </div>
                                  {run.filename && (
                                    <button type="button" className={styles.downloadButton} onClick={() => void download(run)}>
                                      <ScheduleGlyph name="download" />下载 {run.filename}
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {has_more && !loading && (
              <div className={styles.loadMoreRow}>
                <button type="button" className={styles.secondaryButton} disabled={loading_more} onClick={() => void load_more()}>
                  {loading_more ? '正在加载…' : '加载更早记录'}
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </dialog>
  )
}
