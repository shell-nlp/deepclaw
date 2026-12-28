import {
  AUTH_CONFIG_API_PATH,
  AUTH_LOGIN_API_PATH,
  AUTH_LOGOUT_API_PATH,
  AUTH_ME_API_PATH,
  AUTH_REGISTER_API_PATH,
  AUTH_REMEMBER_LOGIN_STORAGE_KEY,
  AUTH_TOKEN_STORAGE_KEY,
} from './constants.ts'
import type { AuthLoginResponse, AuthUserSummary } from './types.ts'
import { fetchJson, getApiUrl } from './index.ts'

export const GUEST_USER_ID = 'guest'

export type ActorRole = string
export interface ActorPermission { path: string; action: string }

export interface ActorState {
  isGuest: boolean
  userId: string
  username: string | null
  displayName?: string | null
  email: string | null
  role: ActorRole
  permissions?: ActorPermission[]
}

export interface ActorPayload {
  is_guest?: boolean
  user_id?: string | null
  username?: string | null
  display_name?: string | null
  email?: string | null
  role?: string | null
  permissions?: ActorPermission[]
}

export interface ActorCapabilities {
  canViewChat: boolean
  canUseChat: boolean
  canViewSchedules: boolean
  canManageSchedules: boolean
  canReadChatFiles: boolean
  canWriteChatFiles: boolean
  canUseMcp: boolean
  canManageMcp: boolean
  canManageAgentConfig: boolean
  canViewKnowledge: boolean
  canManageKnowledge: boolean
  canManageSkills: boolean
  canManageSharedSkills: boolean
  canManageUsers: boolean
  canViewRoles: boolean
  canManageRoles: boolean
  canViewModels: boolean
  canManageModels: boolean
  canManageChannelBindingsGlobally: boolean
  canViewUsageOverview: boolean
  canViewAccountUsage: boolean
  canViewFeedback: boolean
  canManageFeedback: boolean
  canViewLogs: boolean
  canManageSso: boolean
  requiresLoginMessage: string
}

export interface RememberedLogin {
  username: string
}

export function buildAuthorizationHeaders(token: string | null | undefined): HeadersInit {
  const normalized = token?.trim()
  if (!normalized) {
    return {}
  }
  return {
    Authorization: `Bearer ${normalized}`,
  }
}

export function normalizeActorPayload(payload: ActorPayload | null | undefined): ActorState {
  if (!payload || payload.is_guest !== false || !payload.user_id) {
    return {
      isGuest: true,
      userId: GUEST_USER_ID,
      username: null,
      email: null,
      role: 'guest',
      permissions: [],
    }
  }

  const role = payload.role?.trim() || 'user'
  const actor: ActorState = {
    isGuest: false,
    userId: payload.user_id,
    username: payload.username ?? null,
    displayName: payload.display_name?.trim() || null,
    email: payload.email ?? null,
    role,
  }
  if (Array.isArray(payload.permissions)) {
    actor.permissions = payload.permissions
  }
  return actor
}

export function normalizeUserToActor(user: AuthUserSummary): ActorState {
  return normalizeActorPayload({
    is_guest: false,
    user_id: user.user_id,
    username: user.username,
    display_name: user.display_name,
    email: user.email,
    role: user.role,
    permissions: user.permissions,
  })
}

export function getActorCapabilities(actor: ActorState): ActorCapabilities {
  const grants = actor.permissions
  const allowed = (path: string, action: string) => actor.role === 'admin' || Boolean(grants?.some((item) => {
    if (item.action !== action) return false
    return item.path === path || (item.path.endsWith('/*') && path.startsWith(item.path.slice(0, -1)))
  }))
  const hasPermissions = Boolean(grants)
  return {
    canViewChat: actor.isGuest || allowed('/api/agui/threads', 'read'),
    canUseChat: actor.isGuest || (allowed('/api/agui/runs', 'read') && allowed('/api/agui/runs', 'write')),
    canViewSchedules: allowed('/api/schedules', 'read'),
    canManageSchedules: allowed('/api/schedules', 'write'),
    canReadChatFiles: allowed('/api/files', 'read'),
    canWriteChatFiles: allowed('/api/files', 'write'),
    canUseMcp: allowed('/agent/tools/mcp', 'use'),
    canManageMcp: allowed('/agent/tools/mcp', 'manage'),
    canManageAgentConfig: allowed('/api/agent/config', 'manage'),
    canViewKnowledge: actor.isGuest || !hasPermissions || allowed('/api/rag/knowledge-bases/list', 'read'),
    canManageKnowledge: actor.isGuest || !hasPermissions || allowed('/api/rag/knowledge-bases/list', 'write'),
    canManageSkills: actor.isGuest || !hasPermissions || allowed('/api/agent/skills/list', 'write'),
    canManageSharedSkills: actor.role === 'admin',
    canManageUsers: allowed('/api/auth/users/list', 'read') && allowed('/api/auth/users/create', 'write'),
    canViewRoles: allowed('/api/auth/rbac/catalog/roles', 'read'),
    canManageRoles: allowed('/api/auth/rbac/catalog/roles', 'write'),
    canViewModels: allowed('/api/models/catalog', 'read'),
    canManageModels: allowed('/api/models', 'write'),
    canManageChannelBindingsGlobally: allowed('/api/auth/users/list', 'write'),
    canViewUsageOverview: allowed('/api/system/usage/overview', 'read'),
    canViewAccountUsage: allowed('/api/system/usage/accounts', 'read'),
    canViewFeedback: allowed('/api/system/chat-feedback', 'read'),
    canManageFeedback: allowed('/api/system/chat-feedback/delete', 'write'),
    canViewLogs: allowed('/api/system/logs', 'read'),
    canManageSso: allowed('/api/auth/sso/config', 'write'),
    requiresLoginMessage: '登录后可使用此功能。',
  }
}

export function isUnauthorizedErrorMessage(message: string): boolean {
  return message.includes('HTTP 401') || message.includes('登录状态已失效')
}

/**
 * 判断请求错误是否为 401，兼容带状态码与仅含文案两种来源。
 *
 * Args:
 *   error: 捕获到的异常。
 *
 * Returns:
 *   boolean: 未授权时返回 true。
 */
export function isUnauthorizedError(error: unknown): boolean {
  if (error instanceof Error) {
    const status = (error as Error & { status?: number }).status
    if (status === 401) return true
    return isUnauthorizedErrorMessage(error.message)
  }
  return false
}

export interface SsoProviderOption {
  code: string
  displayName: string
}

export interface AuthRuntimeConfig {
  allowRegistration: boolean
  ssoEnabled: boolean
  ssoProviders: SsoProviderOption[]
}

let authRuntimeConfigPromise: Promise<AuthRuntimeConfig> | null = null

/**
 * 获取后端公开的认证策略开关与 SSO 登录方式。
 *
 * Args:
 *   无。
 *
 * Returns:
 *   Promise<AuthRuntimeConfig>: 注册开关与 SSO 提供方。
 */
export function fetchAuthRuntimeConfig(): Promise<AuthRuntimeConfig> {
  if (!authRuntimeConfigPromise) {
    authRuntimeConfigPromise = fetchJson<{
      allow_registration?: boolean
      sso_enabled?: boolean
      sso_providers?: Array<{ code?: string; display_name?: string }>
    }>(getApiUrl(AUTH_CONFIG_API_PATH))
      .then((payload) => ({
        allowRegistration: payload.allow_registration !== false,
        ssoEnabled: payload.sso_enabled === true,
        ssoProviders: (payload.sso_providers || [])
          .filter((item) => Boolean(item?.code && item?.display_name))
          .map((item) => ({
            code: String(item.code),
            displayName: String(item.display_name),
          })),
      }))
      .catch(() => ({
        allowRegistration: true,
        ssoEnabled: false,
        ssoProviders: [],
      }))
  }
  return authRuntimeConfigPromise
}

/**
 * 跳转到登录页并携带返回地址；已在登录页时不重复跳转。
 *
 * Args:
 *   无。
 *
 * Returns:
 *   无。
 */
export function redirectToLogin(): void {
  if (typeof window === 'undefined') return
  if (window.location.pathname === '/login') return
  const next = `${window.location.pathname}${window.location.search}${
    window.location.hash || '#/chat'
  }`
  window.location.assign(`/login?next=${encodeURIComponent(next)}`)
}

const AUTH_ACTOR_SNAPSHOT_PREFIX = 'deepclaw_actor_snapshot:'
const AUTH_ACTOR_SNAPSHOT_TTL_MS = 60 * 1000

type StoredActorSnapshot = {
  actor: ActorState
  expires_at: number
}

/**
 * 返回指定令牌对应的短期身份快照键。
 *
 * Args:
 *   token: 当前认证令牌。
 */
function actorSnapshotKey(token: string) {
  const normalized = token.trim()
  return `${AUTH_ACTOR_SNAPSHOT_PREFIX}${normalized.length}:${normalized.slice(-24)}`
}

/**
 * 清理位于 sessionStorage 中的身份快照。
 *
 * Args:
 *   无。
 */
function clearActorSnapshots() {
  if (typeof window === 'undefined') return
  const keys: string[] = []
  for (let index = 0; index < sessionStorage.length; index += 1) {
    const key = sessionStorage.key(index)
    if (key?.startsWith(AUTH_ACTOR_SNAPSHOT_PREFIX)) keys.push(key)
  }
  for (const key of keys) sessionStorage.removeItem(key)
}

/**
 * 保存登录校验得到的一分钟身份快照。
 *
 * Args:
 *   token: 当前认证令牌。
 *   actor: 已确认的账号与权限。
 */
export function storeActorSnapshot(token: string, actor: ActorState) {
  if (typeof window === 'undefined' || !token.trim()) return
  const snapshot: StoredActorSnapshot = {
    actor,
    expires_at: Date.now() + AUTH_ACTOR_SNAPSHOT_TTL_MS,
  }
  sessionStorage.setItem(actorSnapshotKey(token), JSON.stringify(snapshot))
}

/**
 * 读取当前令牌仍在有效期内的身份快照。
 *
 * Args:
 *   token: 当前认证令牌。
 */
export function getActorSnapshot(token: string): ActorState | null {
  if (typeof window === 'undefined' || !token.trim()) return null
  const key = actorSnapshotKey(token)
  const raw = sessionStorage.getItem(key)
  if (!raw) return null
  try {
    const snapshot = JSON.parse(raw) as Partial<StoredActorSnapshot>
    if (!snapshot.actor || typeof snapshot.expires_at !== 'number' || snapshot.expires_at <= Date.now()) {
      sessionStorage.removeItem(key)
      return null
    }
    return snapshot.actor
  } catch {
    sessionStorage.removeItem(key)
    return null
  }
}
export function getStoredAuthToken(): string {
  if (typeof window === 'undefined') return ''
  return localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) || ''
}

export function storeAuthToken(token: string): void {
  if (typeof window === 'undefined') return
  localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token)
}

export function clearStoredAuthToken(): void {
  if (typeof window === 'undefined') return
  localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
  clearActorSnapshots()
}

export function getRememberedLogin(): RememberedLogin | null {
  if (typeof window === 'undefined') return null
  const raw = localStorage.getItem(AUTH_REMEMBER_LOGIN_STORAGE_KEY)
  if (!raw) return null

  try {
    const parsed = JSON.parse(raw) as Partial<RememberedLogin> & { password?: unknown }
    const username =
      typeof parsed.username === 'string' ? parsed.username.trim().toLowerCase() : ''
    if (!username) {
      localStorage.removeItem(AUTH_REMEMBER_LOGIN_STORAGE_KEY)
      return null
    }
    // 兼容旧版本：读取到明文密码时立即删除，只保留账号名。
    if ('password' in parsed) {
      storeRememberedLogin({ username })
    }
    return { username }
  } catch {
    localStorage.removeItem(AUTH_REMEMBER_LOGIN_STORAGE_KEY)
    return null
  }
}

export function storeRememberedLogin(login: RememberedLogin): void {
  if (typeof window === 'undefined') return
  localStorage.setItem(
    AUTH_REMEMBER_LOGIN_STORAGE_KEY,
    JSON.stringify({
      username: login.username.trim().toLowerCase(),
    })
  )
}

export function clearRememberedLogin(): void {
  if (typeof window === 'undefined') return
  localStorage.removeItem(AUTH_REMEMBER_LOGIN_STORAGE_KEY)
}

export async function submitAuthRequest(
  mode: 'login' | 'register',
  username: string,
  password: string,
  email?: string
): Promise<AuthLoginResponse> {
  const payload: Record<string, string> = { username, password }
  const normalizedEmail = email?.trim()
  if (normalizedEmail) payload.email = normalizedEmail
  const response = await fetchJson<AuthLoginResponse>(
    getApiUrl(mode === "login" ? AUTH_LOGIN_API_PATH : AUTH_REGISTER_API_PATH),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  )
  storeActorSnapshot(response.token, normalizeUserToActor(response.user))
  return response
}

export async function fetchCurrentActor(token: string): Promise<ActorState> {
  const payload = await fetchJson<ActorPayload>(getApiUrl(AUTH_ME_API_PATH), {
    headers: buildAuthorizationHeaders(token),
  })
  const actor = normalizeActorPayload(payload)
  storeActorSnapshot(token, actor)
  return actor
}

export async function revokeAuthToken(token: string): Promise<void> {
  if (!token.trim()) return
  await fetchJson<void>(getApiUrl(AUTH_LOGOUT_API_PATH), {
    method: 'POST',
    headers: buildAuthorizationHeaders(token),
  })
}
