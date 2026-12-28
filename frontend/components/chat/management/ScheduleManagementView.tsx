import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createPortal } from 'react-dom'

import { Select } from '../shared/Select'
import styles from './Schedules.module.css'
import {
  displayScheduleCycle,
  displayScheduleTime,
  localDateTime,
  OUTPUT_LABELS,
  scheduleState,
  scheduleStateLabel,
  SCHEDULES_PATH,
} from './schedules'
import type { RequestJson, ScheduleRun, ScheduleSettings, ScheduledTask } from './schedules'
import { ScheduleGlyph, ScheduleTaskDrawer } from './ScheduleTaskDrawer'

/**
 * 创建新任务表单的默认值。
 *
 * Args:
 *   无。
 */
function newSettings(): ScheduleSettings {
  return {
    name: '', content: '', cron: null, run_at: '', interval_seconds: null,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai',
    mode: 'literal', output: 'notification', enabled: true,
  }
}

/**
 * 管理当前账号的定时任务。
 *
 * Args:
 *   requestJson: 已鉴权的 JSON 请求。
 *   withAuthHeaders: 附加当前账号认证头，用于文件下载。
 *   isGuest: 是否为游客。
 *   canView: 是否可查看任务。
 *   canManage: 是否可管理任务。
 *   onLogin: 打开登录页。
 */
export function ScheduleManagementView({ requestJson, withAuthHeaders, isGuest, canView, canManage, onLogin }: {
  requestJson: RequestJson
  withAuthHeaders: () => HeadersInit
  isGuest: boolean
  canView: boolean
  canManage: boolean
  onLogin: () => void
}) {
  const [jobs, setJobs] = useState<ScheduledTask[]>([])
  const [loaded, setLoaded] = useState(false)
  const [draft, setDraft] = useState<ScheduleSettings | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<ScheduledTask | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [open_menu_id, set_open_menu_id] = useState<string | null>(null)
  const [menu_position, set_menu_position] = useState<{ top?: number; bottom?: number; right: number; maxHeight: number }>({
    right: 12, maxHeight: 260,
  })
  const [inspection, setInspection] = useState<{ id: string; mode: 'detail' | 'history' } | null>(null)
  const inspected_job = jobs.find((job) => job.id === inspection?.id)
  const menu_trigger_ref = useRef<HTMLButtonElement>(null)
  const form_ref = useRef<HTMLFormElement>(null)
  const confirm_ref = useRef<HTMLElement>(null)
  const editor_open = draft !== null
  const enabled_count = jobs.filter((job) => job.settings.enabled).length

  useEffect(() => {
    if (!editor_open) return
    form_ref.current?.scrollIntoView({ block: 'nearest' })
  }, [editor_open, editing])

  useEffect(() => {
    if (!deleting) return
    confirm_ref.current?.scrollIntoView({ block: 'nearest' })
  }, [deleting])

  useEffect(() => {
    if (!canView) return
    const controller = new AbortController()
    const load = () => requestJson<ScheduledTask[]>(SCHEDULES_PATH, { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) {
          setJobs(result)
          setLoaded(true)
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setError('定时任务加载失败。')
      })
    void load()
    const timer = window.setInterval(() => void load(), 15_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [canView, requestJson])

  useEffect(() => {
    if (!open_menu_id) return
    const close_menu = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null
      if (target?.closest('[data-role-menu]')) return
      set_open_menu_id(null)
    }
    const close_on_scroll = () => set_open_menu_id(null)
    const on_key = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      set_open_menu_id(null)
      menu_trigger_ref.current?.focus()
    }
    document.addEventListener('pointerdown', close_menu)
    document.addEventListener('keydown', on_key)
    window.addEventListener('scroll', close_on_scroll, true)
    window.addEventListener('resize', close_on_scroll)
    return () => {
      document.removeEventListener('pointerdown', close_menu)
      document.removeEventListener('keydown', on_key)
      window.removeEventListener('scroll', close_on_scroll, true)
      window.removeEventListener('resize', close_on_scroll)
    }
  }, [open_menu_id])

  /**
   * 按触发按钮位置定位操作菜单，空间不足时向上展开并限制高度。
   *
   * Args:
   *   job_id: 当前展开菜单的任务 ID。
   *   trigger: 被点击的「···」按钮。
   */
  function open_menu(job_id: string, trigger: HTMLButtonElement) {
    const rect = trigger.getBoundingClientRect()
    const gap = 6
    const margin = 12
    const available_below = window.innerHeight - rect.bottom - gap - margin
    const available_above = rect.top - gap - margin
    const open_up = available_below < 240 && available_above > available_below
    const max_height = Math.min(320, Math.max(150, open_up ? available_above : available_below))
    set_menu_position({
      top: open_up ? undefined : rect.bottom + gap,
      bottom: open_up ? window.innerHeight - rect.top + gap : undefined,
      right: Math.max(margin, window.innerWidth - rect.right),
      maxHeight: max_height,
    })
    set_open_menu_id(job_id)
  }

  /**
   * 打开新建或编辑表单。
   *
   * Args:
   *   job: 已保存的任务，新建时省略。
   */
  function openEditor(job?: ScheduledTask) {
    setError('')
    setDeleting(null)
    set_open_menu_id(null)
    setEditing(job?.id ?? null)
    setDraft(job?.settings ?? newSettings())
  }

  /**
   * 保存任务表单。
   *
   * Args:
   *   event: 表单提交事件。
   */
  async function save(event: FormEvent) {
    event.preventDefault()
    if (!draft || busy) return
    setBusy(true)
    setError('')
    try {
      const saved = await requestJson<ScheduledTask>(editing ? SCHEDULES_PATH + '/' + editing : SCHEDULES_PATH, {
        method: editing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(draft),
      })
      setJobs((items) => [
        { ...saved, history: items.find((item) => item.id === saved.id)?.history },
        ...items.filter((item) => item.id !== saved.id),
      ])
      setLoaded(true)
      setDraft(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '保存任务失败。')
    } finally {
      setBusy(false)
    }
  }

  /**
   * 删除经过确认的任务。
   *
   * Args:
   *   无。
   */
  async function remove() {
    if (!deleting || busy) return
    setBusy(true)
    setError('')
    try {
      const removed_id = deleting.id
      await requestJson(SCHEDULES_PATH + '/' + removed_id, { method: 'DELETE' })
      setJobs((items) => items.filter((item) => item.id !== removed_id))
      setInspection((current) => current?.id === removed_id ? null : current)
      setDeleting(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '删除任务失败。')
    } finally {
      setBusy(false)
    }
  }

  /**
   * 从任务列表直接暂停或启动任务。
   *
   * Args:
   *   job: 要切换状态的任务。
   */
  async function toggleEnabled(job: ScheduledTask) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const updated = await requestJson<ScheduledTask>(SCHEDULES_PATH + '/' + job.id + '/enabled', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !job.settings.enabled }),
      })
      setJobs((items) => items.map((item) => item.id === updated.id ? { ...updated, history: item.history } : item))
      if (editing === updated.id) {
        setDraft((current) => current && { ...current, enabled: updated.settings.enabled })
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '更新任务状态失败。')
    } finally {
      setBusy(false)
    }
  }

  /**
   * 立即执行任务，成功后打开执行历史查看新记录。
   *
   * Args:
   *   job: 要立即执行的任务。
   */
  async function runNow(job: ScheduledTask) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await requestJson<ScheduleRun>(SCHEDULES_PATH + '/' + job.id + '/run', { method: 'POST' })
      setInspection({ id: job.id, mode: 'history' })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '立即执行失败。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={styles.page} aria-labelledby="schedule-heading">
      <header className={styles.pageHeader}>
        <div className={styles.headerCopy}>
          <h1 id="schedule-heading">定时任务</h1>
          <p>安排一次或周期执行，完成后在通知中查看结果。</p>
        </div>
        <div className={styles.headerActions}>
          {canManage && (
            <button type="button" className={styles.primaryButton} disabled={busy} onClick={() => openEditor()}>
              <ScheduleGlyph name="plus" />新建任务
            </button>
          )}
        </div>
      </header>

      {error && (
        <div className={styles.alert} role="alert">
          <ScheduleGlyph name="alert" className={styles.alertIcon} />
          <span>{error}</span>
        </div>
      )}

      {isGuest ? (
        <div className={styles.emptyState}>
          <span className={styles.emptyIcon}><ScheduleGlyph name="clock" /></span>
          <h2>登录后管理定时任务</h2>
          <p>登录后可创建周期任务、查看执行记录，并在通知中接收结果。</p>
          <button type="button" className={styles.primaryButton} onClick={onLogin}>登录</button>
        </div>
      ) : <>
        {canManage && draft && (
          <form ref={form_ref} className={styles.editor} onSubmit={save}>
            <header className={styles.editorHead}>
              <div>
                <h2>{editing ? '编辑任务' : '新建任务'}</h2>
                <p>{editing ? '调整执行计划、输出格式与任务内容。' : '设定执行计划与输出内容，保存后按计划自动执行。'}</p>
              </div>
              <button type="button" className={styles.iconButton} disabled={busy} onClick={() => setDraft(null)} aria-label="关闭表单">
                <ScheduleGlyph name="close" />
              </button>
            </header>
            <fieldset disabled={busy}>
              <div className={styles.formGrid}>
                <label className={styles.full}>
                  任务名称
                  <input required maxLength={120} value={draft.name} placeholder="例如：每日运营汇总"
                    onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
                </label>
                <label>
                  执行频率
                  <Select
                    value={draft.interval_seconds !== null ? 'interval' : draft.cron !== null ? 'cron' : 'once'}
                    options={[
                      { value: 'once', label: '仅执行一次' },
                      { value: 'interval', label: '按固定间隔执行' },
                      { value: 'cron', label: '按 Cron 周期执行' },
                    ]}
                    onChange={(value) => setDraft({
                      ...draft,
                      cron: value === 'cron' ? '0 9 * * *' : null,
                      run_at: value === 'once' ? '' : null,
                      interval_seconds: value === 'interval' ? 10 : null,
                    })}
                  />
                </label>
                {draft.interval_seconds !== null ?
                  <label>间隔（秒）
                    <input required type="number" min="1" step="1" inputMode="numeric"
                      value={draft.interval_seconds || ''}
                      onChange={(e) => setDraft({ ...draft, interval_seconds: Number(e.target.value) })} />
                  </label> :
                  draft.cron === null ?
                  <label>执行时间（本地时间）
                    <input required type="datetime-local" step="1"
                      value={draft.run_at ? localDateTime(draft.run_at) : ''}
                      onChange={(e) => setDraft({ ...draft, run_at: e.target.value ? new Date(e.target.value).toISOString() : '' })} />
                  </label> :
                  <>
                    <label>Cron 表达式
                      <input className={styles.monoInput} required maxLength={120} value={draft.cron} aria-describedby="schedule-cron-hint"
                        placeholder="0 9 * * *"
                        onChange={(e) => setDraft({ ...draft, cron: e.target.value })} />
                      <small id="schedule-cron-hint">五段为分、时、日、月、周。六段在最前面加秒。</small>
                    </label>
                    <label>时区
                      <input required maxLength={80} placeholder="Asia/Shanghai" value={draft.timezone}
                        onChange={(e) => setDraft({ ...draft, timezone: e.target.value })} />
                    </label>
                  </>
                }
                <label>输出格式
                  <Select
                    value={draft.output}
                    options={Object.entries(OUTPUT_LABELS).map(([value, label]) => ({
                      value: value as ScheduleSettings['output'],
                      label,
                    }))}
                    onChange={(value) => setDraft({ ...draft, output: value })}
                  />
                </label>
                <label>内容来源
                  <Select
                    value={draft.mode}
                    options={[
                      { value: 'literal', label: '使用填写的内容' },
                      { value: 'generate', label: '执行时由模型生成' },
                    ]}
                    onChange={(value) => setDraft({ ...draft, mode: value })}
                  />
                </label>
                <label className={styles.full}>
                  {draft.mode === 'generate' ? '生成要求' : '内容正文'}
                  <textarea required rows={4} maxLength={16000} value={draft.content}
                    placeholder={draft.mode === 'generate' ? '描述需要模型生成的内容与要求' : '填写任务执行时输出的正文内容'}
                    onChange={(e) => setDraft({ ...draft, content: e.target.value })} />
                </label>
              </div>
              <div className={styles.editorFoot}>
                <label className={styles.checkbox}>
                  <input type="checkbox" checked={draft.enabled} onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })} />
                  启用任务
                </label>
                <div className={styles.formActions}>
                  <button type="button" className={styles.secondaryButton} onClick={() => setDraft(null)}>取消</button>
                  <button type="submit" className={styles.primaryButton}>{busy ? '保存中…' : '保存任务'}</button>
                </div>
              </div>
            </fieldset>
          </form>
        )}

        {deleting && (
          <section ref={confirm_ref} className={styles.confirmPanel} aria-label="删除确认">
            <span className={styles.confirmIcon}><ScheduleGlyph name="trash" /></span>
            <div className={styles.confirmCopy}>
              <h2>删除「{deleting.settings.name}」？</h2>
              <p>删除后不再按计划执行，已生成的结果仍可在通知中查看。</p>
            </div>
            <div className={styles.confirmActions}>
              <button type="button" className={styles.secondaryButton} disabled={busy} onClick={() => setDeleting(null)}>取消</button>
              <button type="button" className={styles.dangerButton} disabled={busy} onClick={() => void remove()}>
                {busy ? '删除中…' : '删除任务'}
              </button>
            </div>
          </section>
        )}

        {!canView && (
          <div className={styles.emptyState}>
            <span className={styles.emptyIcon}><ScheduleGlyph name="lock" /></span>
            <h2>没有查看权限</h2>
            <p>当前账号没有查看定时任务的权限。</p>
          </div>
        )}

        {canView && !loaded && !error && (
          <div className={styles.skeletonPanel} role="status" aria-label="正在加载任务">
            <div className={styles.panelHead}>
              <span className={styles.skeletonBar} style={{ width: 88, height: 14 }} />
              <span className={styles.skeletonBar} style={{ width: 96, height: 10 }} />
            </div>
            {[0, 1, 2].map((row) => (
              <div key={row} className={styles.skeletonRow} aria-hidden="true">
                <div className={styles.skeletonMain}>
                  <span className={styles.skeletonBar} style={{ width: row === 0 ? '34%' : row === 1 ? '48%' : '28%', height: 14 }} />
                  <span className={styles.skeletonBar} style={{ width: row === 0 ? '62%' : row === 1 ? '54%' : '70%', height: 10 }} />
                </div>
                <div className={styles.skeletonNext}>
                  <span className={styles.skeletonBar} style={{ width: 44, height: 10 }} />
                  <span className={styles.skeletonBar} style={{ width: 112, height: 12 }} />
                </div>
                <span className={styles.skeletonBar} style={{ width: 28, height: 28, borderRadius: 8 }} />
              </div>
            ))}
            <span className={styles.srOnly}>正在加载任务…</span>
          </div>
        )}

        {canView && loaded && jobs.length === 0 && !draft && (
          <div className={styles.emptyState}>
            <span className={styles.emptyIcon}><ScheduleGlyph name="clock" /></span>
            <h2>还没有定时任务</h2>
            <p>创建一个任务，让汇总、提醒或文件按计划自动执行。</p>
            {canManage && (
              <button type="button" className={styles.primaryButton} onClick={() => openEditor()}>
                <ScheduleGlyph name="plus" />新建任务
              </button>
            )}
          </div>
        )}

        {canView && loaded && jobs.length > 0 && (
          <section className={styles.taskPanel} aria-label="定时任务列表">
            <div className={styles.panelHead}>
              <div className={styles.panelTitle}>
                <h2>任务列表</h2>
                <span className={styles.panelCount}>{jobs.length}</span>
              </div>
              <span className={styles.panelHint}>
                已启用 {enabled_count} · 已暂停 {jobs.length - enabled_count}
              </span>
            </div>
            <ul className={styles.taskList}>
              {jobs.map((job) => {
                const { settings, history, next_at } = job
                const state = scheduleState(settings, next_at)
                const state_label = scheduleStateLabel(state)
                const menu_open = open_menu_id === job.id
                return (
                  <li key={job.id} className={styles.task}>
                    <div className={styles.taskPrimary}>
                      <div className={styles.taskTitleRow}>
                        <button type="button" className={styles.taskName} onClick={() => setInspection({ id: job.id, mode: 'detail' })}>
                          {settings.name}
                        </button>
                        <span className={styles.taskStatus} data-status={state}>
                          <span className={styles.statusDot} aria-hidden="true" />
                          {state_label}
                        </span>
                      </div>
                      <p className={styles.taskMeta}>
                        <span>{displayScheduleCycle(settings)}</span>
                        <span className={styles.metaSep} aria-hidden="true">·</span>
                        <span>{OUTPUT_LABELS[settings.output]}</span>
                        {history && <>
                          <span className={styles.metaSep} aria-hidden="true">·</span>
                          <span>已执行 <b>{history.total}</b> 次</span>
                          <span className={styles.metaSep} aria-hidden="true">·</span>
                          <span>成功 <b>{history.succeeded}</b> 次</span>
                        </>}
                      </p>
                    </div>
                    <span className={styles.taskNext}>
                      {next_at ? <>
                        <small className={styles.nextLabel}>下次执行</small>
                        <time className={styles.nextTime} dateTime={next_at}>{displayScheduleTime(next_at)}</time>
                      </> : history ? <>
                        <small className={styles.nextLabel}>最近执行</small>
                        <time className={styles.nextTimeMuted} dateTime={history.last_scheduled_at}>{displayScheduleTime(history.last_scheduled_at)}</time>
                      </> : <>
                        <small className={styles.nextLabel}>下次执行</small>
                        <span className={styles.nextEmpty}>尚未执行</span>
                      </>}
                    </span>
                    <div className={styles.taskMenu} data-role-menu>
                      <button type="button" className={styles.taskMenuTrigger} aria-haspopup="menu" aria-expanded={menu_open}
                        ref={menu_open ? menu_trigger_ref : undefined}
                        aria-label={`${settings.name} 的更多操作`}
                        onClick={(event) => {
                          if (menu_open) {
                            set_open_menu_id(null)
                          } else {
                            open_menu(job.id, event.currentTarget)
                          }
                        }}>···</button>
                      {menu_open && createPortal(
                        <div className={styles.taskMenuList} role="menu" aria-label={`${settings.name} 的操作`}
                          data-role-menu
                          style={{
                            top: menu_position.top,
                            bottom: menu_position.bottom,
                            right: menu_position.right,
                            maxHeight: menu_position.maxHeight,
                          }}>
                          <button type="button" role="menuitem" className={styles.taskMenuItem}
                            onClick={() => { set_open_menu_id(null); setInspection({ id: job.id, mode: 'detail' }) }}>
                            <ScheduleGlyph name="info" />查看详情
                          </button>
                          <button type="button" role="menuitem" className={styles.taskMenuItem}
                            onClick={() => { set_open_menu_id(null); setInspection({ id: job.id, mode: 'history' }) }}>
                            <ScheduleGlyph name="history" />执行历史
                          </button>
                          {canManage && <button type="button" role="menuitem" className={styles.taskMenuItem} disabled={busy}
                            onClick={() => { set_open_menu_id(null); void runNow(job) }}>
                            <ScheduleGlyph name="play" />立即执行
                          </button>}
                          {canManage && (!settings.enabled || next_at) && <button type="button" role="menuitem" className={styles.taskMenuItem} disabled={busy}
                            onClick={() => { set_open_menu_id(null); void toggleEnabled(job) }}>
                            <ScheduleGlyph name={settings.enabled ? 'pause' : 'play'} />{settings.enabled ? '暂停' : '启动'}
                          </button>}
                          {canManage && <button type="button" role="menuitem" className={styles.taskMenuItem}
                            onClick={() => { set_open_menu_id(null); openEditor(job) }}>
                            <ScheduleGlyph name="edit" />修改
                          </button>}
                          {canManage && <hr className={styles.taskMenuDivider} role="separator" />}
                          {canManage && <button type="button" role="menuitem" className={`${styles.taskMenuItem} ${styles.taskMenuDanger}`}
                            onClick={() => { set_open_menu_id(null); setDraft(null); setDeleting(job); setError('') }}>
                            <ScheduleGlyph name="trash" />删除
                          </button>}
                        </div>,
                        document.body,
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
          </section>
        )}

        {canView && inspection && inspected_job && <ScheduleTaskDrawer
          key={inspection.id + ':' + inspection.mode}
          job={inspected_job}
          mode={inspection.mode}
          request_json={requestJson}
          with_auth_headers={withAuthHeaders}
          can_manage={canManage}
          on_edit={() => { setInspection(null); openEditor(inspected_job) }}
          on_close={() => setInspection(null)} />}
      </>}
    </section>
  )
}
