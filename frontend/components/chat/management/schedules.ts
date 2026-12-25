export const SCHEDULES_PATH = '/api/schedules'

export type RequestJson = <T>(path: string, init?: RequestInit) => Promise<T>

export type ScheduleSettings = {
  name: string
  content: string
  timezone: string
  cron: string | null
  interval_seconds: number | null
  run_at: string | null
  mode: 'literal' | 'generate'
  output: 'notification' | 'md' | 'docx'
  enabled: boolean
}

export type ScheduleHistory = {
  total: number
  succeeded: number
  last_scheduled_at: string
}

export type ScheduledTask = {
  id: string
  settings: ScheduleSettings
  next_at: string | null
  history?: ScheduleHistory | null
}

export const OUTPUT_LABELS = { notification: '文字提醒', md: 'Markdown 文件', docx: 'Word 文件' }

export type ScheduleState = 'enabled' | 'paused' | 'triggered'

/**
 * 根据启停状态和下次执行时间计算统一的任务状态。
 *
 * Args:
 *   settings: 当前任务设置。
 *   next_at: 后端计算的下次执行时间。
 */
export function scheduleState(settings: ScheduleSettings, next_at: string | null): ScheduleState {
  if (!settings.enabled) return 'paused'
  return next_at ? 'enabled' : 'triggered'
}

/** 返回任务状态的统一中文名称。Args: state 为计算后的任务状态。 */
export function scheduleStateLabel(state: ScheduleState): string {
  return state === 'enabled' ? '已启用' : state === 'paused' ? '已暂停' : '已触发'
}

/**
 * 格式化常见执行周期，复杂的 Cron 保留完整表达式。
 *
 * Args:
 *   settings: 定时任务的触发设置。
 */
export function displayScheduleCycle(settings: ScheduleSettings) {
  if (settings.interval_seconds !== null) return `每 ${settings.interval_seconds} 秒`
  if (!settings.cron) return settings.run_at ? `仅一次 · ${displayScheduleTime(settings.run_at)}` : '仅一次'
  const [minute, hour, day, month, weekday, seconds] = settings.cron.split(/\s+/)
  if (seconds === undefined && /^\d{1,2}$/.test(minute) && /^\d{1,2}$/.test(hour)
    && month === '*' && weekday === '*' && /^(\*|\d{1,2})$/.test(day)
    && settings.timezone === Intl.DateTimeFormat().resolvedOptions().timeZone) {
    const time = hour.padStart(2, '0') + ':' + minute.padStart(2, '0')
    return `${day === '*' ? '每天' : `每月${Number(day)}日`} · ${time}`
  }
  return settings.cron + ' · ' + settings.timezone
}

export type ScheduleRun = {
  id: string
  job_id: string
  name: string
  status: 'running' | 'succeeded' | 'failed'
  scheduled_at: string
  finished_at: string | null
  read_at: string | null
  message: string | null
  filename: string | null
}

export type ScheduleNotification = ScheduleRun & {
  status: 'succeeded' | 'failed'
  finished_at: string
}

/**
 * 按浏览器时区展示日期和时间。
 *
 * Args:
 *   value: 后端返回的 UTC 时间。
 */
export function displayScheduleTime(value: string) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

/**
 * 将 UTC 时间转换为 datetime-local 控件所需的本地时间。
 *
 * Args:
 *   value: 后端返回的 UTC 时间。
 */
export function localDateTime(value: string) {
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 19)
}
