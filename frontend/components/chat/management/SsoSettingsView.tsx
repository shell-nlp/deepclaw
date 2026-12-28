'use client'

import { useCallback, useEffect, useState } from 'react'

import type { RequestJson } from '@/components/chat/management/schedules'
import { Select } from '../shared/Select'
import styles from './SsoSettingsView.module.css'

type SsoProvider = {
  code: string
  display_name: string
  enabled: boolean
  issuer: string
  client_id: string
  client_secret_set: boolean
  client_secret_masked: string
  scopes: string
  token_auth_method: string
  subject_claim: string
  email_claim: string
  name_claim: string
  username_claim: string
  role_claim: string
  role_map: Record<string, string>
  default_role: string
}

type SsoConfigResponse = {
  enabled: boolean
  items: SsoProvider[]
}

type FormState = {
  code: string
  display_name: string
  enabled: boolean
  issuer: string
  client_id: string
  client_secret: string
  scopes: string
  token_auth_method: string
  subject_claim: string
  email_claim: string
  name_claim: string
  username_claim: string
  role_claim: string
  role_map_text: string
  default_role: string
}

const EMPTY_FORM: FormState = {
  code: '',
  display_name: '',
  enabled: true,
  issuer: '',
  client_id: '',
  client_secret: '',
  scopes: 'openid profile email',
  token_auth_method: 'client_secret_basic',
  subject_claim: 'sub',
  email_claim: 'email',
  name_claim: 'name',
  username_claim: 'preferred_username',
  role_claim: '',
  role_map_text: '{}',
  default_role: '',
}

function to_form(item: SsoProvider): FormState {
  return {
    code: item.code,
    display_name: item.display_name,
    enabled: item.enabled,
    issuer: item.issuer,
    client_id: item.client_id,
    client_secret: '',
    scopes: item.scopes,
    token_auth_method: item.token_auth_method,
    subject_claim: item.subject_claim,
    email_claim: item.email_claim,
    name_claim: item.name_claim,
    username_claim: item.username_claim,
    role_claim: item.role_claim,
    role_map_text: JSON.stringify(item.role_map || {}, null, 2),
    default_role: item.default_role,
  }
}

const FIELD_TIPS = {
  code: '唯一标识，用于生成登录地址 /api/auth/sso/{编码}/start；保存后不可修改。',
  displayName: '登录页按钮上的文字，例如「飞书登录」。',
  issuer: '身份提供方根地址。只填这一项即可自动发现授权、令牌和公钥端点。飞书填 https://open.feishu.cn；Keycloak 填 https://域名/realms/你的realm。',
  clientId: 'IdP 应用配置里生成的客户端 ID，相当于 Deepclaw 在 IdP 的应用账号。',
  clientSecret: '与 Client ID 配套的密钥。保存后只显示末四位；编辑时留空表示不修改。',
  scopes: '申请的授权范围，通常保持 openid profile email；需要读取用户组时再追加 IdP 要求的 scope。',
  authMethod: '换令牌时客户端凭据放在哪：Keycloak 默认 client_secret_basic；飞书、钉钉、Azure AD 常用 client_secret_post。选错会在令牌端点返回 401。',
  defaultRole: '该提供方用户首次建号时的角色；留空使用全局 SSO_DEFAULT_ROLE（默认 user）。',
  subjectClaim: 'IdP 返回的用户唯一 ID 字段。标准是 sub；钉钉常用 unionid，企业微信用 userid。',
  emailClaim: '邮箱字段名，标准是 email。仅作资料展示，不参与登录。',
  nameClaim: '显示名字段名，标准是 name。',
  usernameClaim: '建议用户名字段名，标准是 preferred_username；缺失时用邮箱前缀或用户标识生成。',
  roleClaim: '从哪个字段读取角色或用户组，例如 groups、roles；留空表示不做映射，只用默认角色。',
  roleMap: 'IdP 角色值到 Deepclaw 角色的对照表，例如 {"deepclaw-admin": "admin"}；claim 是数组时命中任意一个即生效。',
  callback: '必须原样登记到 IdP 的回调白名单，否则报 redirect_uri mismatch。先复制这里，再粘贴到 IdP。',
  visible: '勾选后登录页会显示该按钮；想先配好但不暴露时取消勾选。',
} as const

function FieldLabel({ text, tip }: { text: string; tip: string }) {
  return (
    <span className={styles.fieldLabel}>
      {text}
      <span className={styles.help} tabIndex={0} role="note" aria-label={tip} data-tip={tip}>
        ?
      </span>
    </span>
  )
}

export function SsoSettingsView({ request_json, can_manage }: {
  request_json: RequestJson
  can_manage: boolean
}) {
  const [data, set_data] = useState<SsoConfigResponse | null>(null)
  const [loading, set_loading] = useState(true)
  const [saving, set_saving] = useState(false)
  const [error, set_error] = useState('')
  const [notice, set_notice] = useState('')
  const [editing, set_editing] = useState<string | null>(null)
  const [form, set_form] = useState<FormState>(EMPTY_FORM)
  const [callback_url, set_callback_url] = useState('')
  const [test_result, set_test_result] = useState<string[]>([])

  const load = useCallback(async () => {
    set_loading(true)
    set_error('')
    try {
      const result = await request_json<SsoConfigResponse>('/api/auth/sso/config')
      set_data(result)
    } catch (reason) {
      set_error(reason instanceof Error ? reason.message : '无法读取 SSO 配置。')
    } finally {
      set_loading(false)
    }
  }, [request_json])

  useEffect(() => {
    void load()
  }, [load])

  const open_editor = (item: SsoProvider) => {
    set_editing(item.code)
    set_form(to_form(item))
    set_notice('')
    set_error('')
    set_test_result([])
    void load_callback_url(item.code)
  }

  const open_new = () => {
    set_editing('')
    set_form(EMPTY_FORM)
    set_notice('')
    set_error('')
    set_test_result([])
    set_callback_url('')
  }

  async function load_callback_url(code: string) {
    if (!code) {
      set_callback_url('')
      return
    }
    try {
      const result = await request_json<{ code: string; callback_url: string }>(
        '/api/auth/sso/config/callback-url?code=' + encodeURIComponent(code)
      )
      set_callback_url(result.callback_url)
    } catch {
      set_callback_url('')
    }
  }

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    set_form((current) => ({ ...current, [key]: value }))
  }

  async function save() {
    set_saving(true)
    set_error('')
    set_notice('')
    try {
      let role_map: Record<string, string> = {}
      const raw_map = form.role_map_text.trim()
      if (raw_map) {
        const parsed = JSON.parse(raw_map)
        if (typeof parsed !== 'object' || Array.isArray(parsed)) {
          throw new Error('角色映射必须是 JSON 对象。')
        }
        role_map = parsed as Record<string, string>
      }
      const payload = {
        code: form.code.trim(),
        display_name: form.display_name.trim(),
        enabled: form.enabled,
        issuer: form.issuer.trim(),
        client_id: form.client_id.trim(),
        client_secret: form.client_secret,
        scopes: form.scopes,
        token_auth_method: form.token_auth_method,
        subject_claim: form.subject_claim.trim() || 'sub',
        email_claim: form.email_claim.trim() || 'email',
        name_claim: form.name_claim.trim() || 'name',
        username_claim: form.username_claim.trim() || 'preferred_username',
        role_claim: form.role_claim.trim(),
        role_map,
        default_role: form.default_role.trim(),
      }
      await request_json<SsoProvider>('/api/auth/sso/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      set_notice('已保存，配置立即生效。')
      set_editing(null)
      await load()
    } catch (reason) {
      set_error(reason instanceof Error ? reason.message : '保存失败。')
    } finally {
      set_saving(false)
    }
  }

  async function remove(code: string) {
    set_error('')
    set_notice('')
    try {
      await request_json('/api/auth/sso/config/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code }),
      })
      set_notice('已删除该登录方式。')
      if (editing === code) set_editing(null)
      await load()
    } catch (reason) {
      set_error(reason instanceof Error ? reason.message : '删除失败。')
    }
  }

  async function test_connection(code: string) {
    set_error('')
    set_notice('')
    set_test_result([])
    try {
      const result = await request_json<{
        authorization_endpoint: string
        token_endpoint: string
        jwks_uri: string
        userinfo_endpoint?: string | null
      }>('/api/auth/sso/config/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code }),
      })
      set_test_result([
        '授权端点：' + result.authorization_endpoint,
        '令牌端点：' + result.token_endpoint,
        '公钥地址：' + result.jwks_uri,
        result.userinfo_endpoint ? '用户信息：' + result.userinfo_endpoint : '',
      ].filter(Boolean))
      set_notice('连接成功，发现文档可用。')
    } catch (reason) {
      set_error(reason instanceof Error ? reason.message : '连接失败。')
    }
  }

  async function copy_callback() {
    if (!callback_url) return
    try {
      await navigator.clipboard.writeText(callback_url)
      set_notice('回调地址已复制。')
    } catch {
      set_error('无法自动复制，请手动选中复制。')
    }
  }

  /** 把角色映射整理为两空格缩进的 JSON；失焦时自动执行。 */
  function format_role_map() {
    const raw = form.role_map_text.trim()
    if (!raw) {
      update('role_map_text', '{}')
      return
    }
    let parsed: unknown
    try {
      parsed = JSON.parse(raw)
    } catch {
      set_error('角色映射不是合法 JSON，请检查括号与引号。')
      return
    }
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      set_error('角色映射必须是 JSON 对象，例如 {"deepclaw-admin": "admin"}。')
      return
    }
    set_error('')
    update('role_map_text', JSON.stringify(parsed, null, 2))
  }

  return <section className={styles.page} aria-labelledby="sso-title">
    <header className={styles.header}>
      <div>
        <h1 id="sso-title">单点登录</h1>
        <p>接入企业 OIDC 身份提供方；保存后立即生效，无需重启服务。</p>
      </div>
      <div className={styles.headerActions}>
        <button type="button" className={styles.secondary} onClick={() => void load()} disabled={loading}>
          刷新
        </button>
        {can_manage ? (
          <button type="button" className={styles.primary} onClick={open_new}>
            新增登录方式
          </button>
        ) : null}
      </div>
    </header>

    {data && !data.enabled ? (
      <p className={styles.hint}>
        总开关未打开。请先在环境变量中配置 <code>SSO_ENABLED=true</code> 与至少 32 字符的{' '}
        <code>SSO_STATE_SECRET</code>，重启后即可在这里维护提供方。
      </p>
    ) : null}

    {error ? <p className={styles.error} role="alert">{error}</p> : null}
    {notice ? <p className={styles.notice} role="status">{notice}</p> : null}

    <div className={styles.tableWrap}>
      {loading ? (
        <p className={styles.state}>正在读取配置…</p>
      ) : !data?.items.length ? (
        <p className={styles.state}>还没有配置登录方式。</p>
      ) : (
        <table className={styles.table}>
          <thead>
            <tr>
              <th>名称</th>
              <th>编码</th>
              <th>Issuer</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((item) => (
              <tr key={item.code}>
                <td>{item.display_name}</td>
                <td><code>{item.code}</code></td>
                <td className={styles.issuer}>{item.issuer}</td>
                <td>
                  <span className={styles.status} data-on={item.enabled}>{item.enabled ? '已启用' : '已停用'}</span>
                </td>
                <td className={styles.rowActions}>
                  <button type="button" className={styles.link} onClick={() => open_editor(item)}>
                    {can_manage ? '编辑' : '查看'}
                  </button>
                  {can_manage ? (
                    <>
                      <button type="button" className={styles.link} onClick={() => void test_connection(item.code)}>
                        测试
                      </button>
                      <button type="button" className={styles.linkDanger} onClick={() => void remove(item.code)}>
                        删除
                      </button>
                    </>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>

    {editing !== null ? (
      <section className={styles.editor} aria-label="登录方式配置">
        <header className={styles.editorHeader}>
          <h2>{editing ? '编辑登录方式' : '新增登录方式'}</h2>
          <button type="button" className={styles.link} onClick={() => set_editing(null)}>收起</button>
        </header>

        <div className={styles.grid}>
          <label className={styles.field}>
            <FieldLabel text="编码" tip={FIELD_TIPS.code} />
            <input value={form.code} disabled={Boolean(editing)} maxLength={32}
              placeholder="例如 feishu" onChange={(event) => update('code', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="显示名称" tip={FIELD_TIPS.displayName} />
            <input value={form.display_name} maxLength={64}
              placeholder="例如 飞书登录" onChange={(event) => update('display_name', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="Issuer" tip={FIELD_TIPS.issuer} />
            <input value={form.issuer} placeholder="https://open.feishu.cn"
              onChange={(event) => update('issuer', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="Client ID" tip={FIELD_TIPS.clientId} />
            <input value={form.client_id} onChange={(event) => update('client_id', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="Client Secret" tip={FIELD_TIPS.clientSecret} />
            <input type="password" value={form.client_secret}
              placeholder={editing ? '留空表示不修改' : '必填'}
              onChange={(event) => update('client_secret', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="Scopes" tip={FIELD_TIPS.scopes} />
            <input value={form.scopes} onChange={(event) => update('scopes', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="令牌认证方式" tip={FIELD_TIPS.authMethod} />
            <Select
              value={form.token_auth_method}
              options={[
                { value: 'client_secret_basic', label: 'client_secret_basic' },
                { value: 'client_secret_post', label: 'client_secret_post' },
              ]}
              onChange={(value) => update('token_auth_method', value)}
            />
          </label>
          <label className={styles.field}>
            <FieldLabel text="默认角色" tip={FIELD_TIPS.defaultRole} />
            <input value={form.default_role} placeholder="留空使用全局默认"
              onChange={(event) => update('default_role', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="用户标识 claim" tip={FIELD_TIPS.subjectClaim} />
            <input value={form.subject_claim} onChange={(event) => update('subject_claim', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="邮箱 claim" tip={FIELD_TIPS.emailClaim} />
            <input value={form.email_claim} onChange={(event) => update('email_claim', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="显示名 claim" tip={FIELD_TIPS.nameClaim} />
            <input value={form.name_claim} onChange={(event) => update('name_claim', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="用户名 claim" tip={FIELD_TIPS.usernameClaim} />
            <input value={form.username_claim} onChange={(event) => update('username_claim', event.target.value)} />
          </label>
          <label className={styles.field}>
            <FieldLabel text="角色 claim" tip={FIELD_TIPS.roleClaim} />
            <input value={form.role_claim} placeholder="例如 groups"
              onChange={(event) => update('role_claim', event.target.value)} />
          </label>
          <label className={styles.fieldWide}>
            <span className={styles.fieldLabelRow}>
              <FieldLabel text="角色映射（JSON）" tip={FIELD_TIPS.roleMap} />
              <button type="button" className={styles.link} onClick={format_role_map}>格式化</button>
            </span>
            <textarea rows={4} value={form.role_map_text} spellCheck={false}
              onChange={(event) => update('role_map_text', event.target.value)}
              onBlur={format_role_map} />
          </label>
          <label className={styles.fieldWide}>
            <FieldLabel text="回调地址（登记到 IdP）" tip={FIELD_TIPS.callback} />
            <span className={styles.callbackRow}>
              <input readOnly value={callback_url} placeholder="保存后显示" />
              <button type="button" className={styles.secondary} onClick={() => void copy_callback()}>
                复制
              </button>
            </span>
          </label>
        </div>

        {test_result.length ? (
          <ul className={styles.testResult}>
            {test_result.map((line) => <li key={line}>{line}</li>)}
          </ul>
        ) : null}

        <footer className={styles.editorFooter}>
          <label className={styles.toggle}>
            <input type="checkbox" checked={form.enabled}
              onChange={(event) => update('enabled', event.target.checked)} />
            在登录页展示
            <span className={styles.help} tabIndex={0} role="note"
              aria-label={FIELD_TIPS.visible} data-tip={FIELD_TIPS.visible}>?</span>
          </label>
          <div className={styles.editorActions}>
            {editing ? (
              <button type="button" className={styles.secondary} onClick={() => void test_connection(editing)}>
                测试连接
              </button>
            ) : null}
            <button type="button" className={styles.secondary} onClick={() => set_editing(null)}>
              取消
            </button>
            {can_manage ? (
              <button type="button" className={styles.primary} onClick={() => void save()} disabled={saving}>
                {saving ? '保存中…' : '保存'}
              </button>
            ) : null}
          </div>
        </footer>
      </section>
    ) : null}
  </section>
}
