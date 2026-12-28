'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'

import type { RequestJson } from './schedules'
import { AGENT_CONFIG_API_PATH } from '../utils/constants'
import type {
  AgentBackendType,
  AgentGlobalConfig,
  AgentRuntimeMode,
} from '../utils/types'
import styles from './AgentConfigView.module.css'

type BackendOption = {
  value: AgentBackendType
  label: string
  summary: string
  detail: string
}

const RUNTIME_MODES: Array<{
  value: AgentRuntimeMode
  label: string
  summary: string
  detail: string
}> = [
  {
    value: 'standard',
    label: '轻量',
    summary: '更快进入回答',
    detail: '使用标准智能体与常用工具，适合普通问答、检索和轻量工具调用。',
  },
  {
    value: 'deep',
    label: '深度',
    summary: '完整任务能力',
    detail: '包含轻量模式能力，并启用文件系统、技能、计划和任务工具，适合复杂、多步骤工作。',
  },
]

const BACKEND_OPTIONS: BackendOption[] = [
  {
    value: 'local_shell',
    label: '本机 Shell',
    summary: '直接使用服务所在机器的当前账号执行',
    detail: '适合可信的单机部署与开发环境。命令拥有后端进程账号的本机权限，不是安全沙箱。',
  },
  {
    value: 'store',
    label: 'Store 虚拟文件系统',
    summary: '使用 LangGraph Store 保存用户文件与技能',
    detail: '适合托管式多用户运行。文件读写落在用户命名空间，不提供真实 Shell 命令执行。',
  },
  {
    value: 'opensandbox',
    label: 'OpenSandbox',
    summary: '为运行提供独立容器环境',
    detail: '适合需要隔离命令执行的多用户部署；需预先准备 OpenSandbox 服务与镜像。',
  },
  {
    value: 'cube_sandbox',
    label: 'CubeSandbox',
    summary: '使用 E2B 兼容接口创建独立 MicroVM',
    detail: '适合需要更强隔离的部署；需配置可访问的 CubeSandbox 服务、模板和对应运行依赖。',
  },
]

/**
 * 渲染全局智能体管理页面。
 *
 * Args:
 *   request_json: 带当前登录凭据的统一请求函数。
 *   can_manage: 当前账号是否具有配置权限。
 *   on_saved: 保存成功后同步聊天页默认配置的回调。
 */
export function AgentConfigView({
  request_json,
  can_manage,
  on_saved,
}: {
  request_json: RequestJson
  can_manage: boolean
  on_saved?: (config: AgentGlobalConfig) => void
}) {
  const [saved_config, set_saved_config] = useState<AgentGlobalConfig | null>(null)
  const [backend_type, set_backend_type] = useState<AgentBackendType>('local_shell')
  const [runtime_mode, set_runtime_mode] = useState<AgentRuntimeMode>('standard')
  const [loading, set_loading] = useState(true)
  const [saving, set_saving] = useState(false)
  const [error, set_error] = useState('')
  const [notice, set_notice] = useState('')

  const load_config = useCallback(async () => {
    if (!can_manage) {
      set_loading(false)
      return
    }
    set_loading(true)
    set_error('')
    try {
      const config = await request_json<AgentGlobalConfig>(AGENT_CONFIG_API_PATH)
      set_saved_config(config)
      set_backend_type(config.backend_type)
      set_runtime_mode(config.runtime_mode)
    } catch (load_error) {
      set_error(load_error instanceof Error ? load_error.message : '加载智能体管理设置失败。')
    } finally {
      set_loading(false)
    }
  }, [can_manage, request_json])

  useEffect(() => {
    void load_config()
  }, [load_config])

  const selected_backend = useMemo(
    () => BACKEND_OPTIONS.find((option) => option.value === backend_type) ?? BACKEND_OPTIONS[0],
    [backend_type]
  )
  const dirty = Boolean(
    saved_config &&
      (saved_config.backend_type !== backend_type || saved_config.runtime_mode !== runtime_mode)
  )

  const save_config = async () => {
    if (!saved_config || saving || !dirty) return
    set_saving(true)
    set_error('')
    set_notice('')
    try {
      const config = await request_json<AgentGlobalConfig>(AGENT_CONFIG_API_PATH, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          backend_type,
          runtime_mode,
          expected_revision: saved_config.revision,
        }),
      })
      set_saved_config(config)
      set_backend_type(config.backend_type)
      set_runtime_mode(config.runtime_mode)
      set_notice('配置已保存，新的智能体会话将使用这组设置。')
      on_saved?.(config)
    } catch (save_error) {
      set_error(save_error instanceof Error ? save_error.message : '保存智能体管理设置失败。')
    } finally {
      set_saving(false)
    }
  }

  if (!can_manage) {
    return (
      <section className={styles.page}>
        <div className={styles.permissionState}>
          <h2>智能体管理</h2>
          <p>当前账号没有智能体管理的权限，请联系管理员开通。</p>
        </div>
      </section>
    )
  }

  if (loading) {
    return (
      <section className={styles.page} aria-busy="true">
        <div className={styles.skeletonHeader} />
        <div className={styles.skeletonPanel} />
      </section>
    )
  }

  return (
    <section className={styles.page}>
      <header className={styles.header}>
        <div>
          <h2>智能体管理</h2>
          <p>统一管理智能体执行后端和新对话默认使用的轻量或深度能力。</p>
        </div>
        <div className={styles.currentState} aria-label="当前配置摘要">
          <span>{runtime_mode === 'deep' ? '深度模式' : '轻量模式'}</span>
          <span>{selected_backend.label}</span>
        </div>
      </header>

      {error ? <div className={styles.error} role="alert">{error}</div> : null}
      {notice ? <div className={styles.notice} role="status">{notice}</div> : null}

      <div className={styles.layout}>
        <main className={styles.panel}>
          <section className={styles.section}>
            <div className={styles.sectionHeading}>
              <div>
                <h3>运行模式</h3>
                <p>控制新对话加载哪一套智能体能力。已有对话仍保持创建时的模式。</p>
              </div>
            </div>
            <div className={styles.modeOptions} role="radiogroup" aria-label="默认运行模式">
              {RUNTIME_MODES.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  role="radio"
                  aria-checked={runtime_mode === option.value}
                  className={
                    runtime_mode === option.value
                      ? styles.modeOptionActive
                      : styles.modeOption
                  }
                  onClick={() => {
                    set_runtime_mode(option.value)
                    set_notice('')
                  }}
                >
                  <span className={styles.modeTitle}>
                    <strong>{option.label}</strong>
                    <small>{option.summary}</small>
                  </span>
                  <span className={styles.modeDetail}>{option.detail}</span>
                </button>
              ))}
            </div>
          </section>

          <section className={styles.section}>
            <div className={styles.sectionHeading}>
              <div>
                <h3>执行后端</h3>
                <p>决定文件系统和命令在哪种环境中运行，对应环境变量 BACKEND_TYPE。</p>
              </div>
            </div>
            <label className={styles.field} htmlFor="agent-backend-type">
              <span>后端类型</span>
              <select
                id="agent-backend-type"
                value={backend_type}
                onChange={(event) => {
                  set_backend_type(event.target.value as AgentBackendType)
                  set_notice('')
                }}
              >
                {BACKEND_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <div className={styles.backendDetail}>
              <strong>{selected_backend.label}</strong>
              <p>{selected_backend.detail}</p>
              <code>{selected_backend.value}</code>
            </div>
          </section>

          <footer className={styles.footer}>
            <span className={dirty ? styles.dirty : styles.savedState}>
              {dirty ? '有未保存的更改' : `当前版本 v${saved_config?.revision ?? 1}`}
            </span>
            <button
              type="button"
              className={styles.saveButton}
              disabled={!dirty || saving}
              onClick={() => void save_config()}
            >
              {saving ? '保存中…' : '保存配置'}
            </button>
          </footer>
        </main>

        <aside className={styles.rulesPanel} aria-label="配置生效规则">
          <h3>生效规则</h3>
          <ol>
            <li>
              <strong>新对话立即使用配置</strong>
              <span>保存后新建的会话会采用当前运行模式与执行后端。</span>
            </li>
            <li>
              <strong>已有对话不切换模式</strong>
              <span>历史会话继续使用创建时固定的轻量或深度模式，避免上下文与工具状态错位。</span>
            </li>
            <li>
              <strong>运行中的任务不中断</strong>
              <span>保存不会终止正在执行的任务；后续启动的智能体运行读取新配置。</span>
            </li>
          </ol>
          <p className={styles.initialHint}>
            首次启用数据库配置时，会沿用部署环境中的 BACKEND_TYPE 和 AGENT_RUNTIME_MODE 作为初始值。
          </p>
        </aside>
      </div>
    </section>
  )
}