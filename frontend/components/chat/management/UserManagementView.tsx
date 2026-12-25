'use client'

import { useCallback, useEffect, useState } from 'react'

import styles from '../../ChatInterface.module.css'
import type { ActorState } from '../utils/auth'
import type { AuthUserSummary, RoleCatalogRecord, RoleCatalogResponse } from '../utils/types'
import { RBAC_ROLE_CATALOG_API_PATH } from '../utils/constants'
import { evaluatePasswordPolicy } from '../utils/passwordPolicy'

interface UserManagementViewProps {
  actor: ActorState
  users: AuthUserSummary[]
  loading: boolean
  notice: string
  error: string
  onOpenAuth: () => void
  onLoadUsers: (search: string) => void | Promise<void>
  onCreateUser: (input: { username: string; password: string; role: string; display_name?: string }) => Promise<{ ok: boolean; error?: string }>
  onUpdateUserRole: (userId: string, role: string) => void | Promise<void>
  requestJson: <T>(path: string, init?: RequestInit) => Promise<T>
  canManageUsers?: boolean
  onUpdateUserStatus: (userId: string, isActive: boolean) => void | Promise<void>
  onUpdateUserProfile: (
    userId: string,
    input: { username?: string; email?: string; display_name?: string }
  ) => Promise<boolean>
  onDeleteUser: (userId: string) => void | Promise<void>
  onResetUserPassword: (userId: string, password: string) => void | Promise<void>
  currentUserId?: string
}

/**
 * 管理员用户管理工作区，集中展示账号列表并通过弹窗承载创建操作。
 * 保留用户管理的全部业务回调，视图层只负责表单状态和交互编排。
 */
function formatAccountTime(value?: string | null): string {
  if (!value) return '未知'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '未知'
  return date.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function UserManagementView({
  actor,
  users,
  loading,
  notice,
  error,
  onOpenAuth,
  onLoadUsers,
  requestJson,
  canManageUsers = actor.role === 'admin',
  onCreateUser,
  onUpdateUserRole,
  onUpdateUserStatus,
  onUpdateUserProfile,
  onDeleteUser,
  onResetUserPassword,
  currentUserId,
}: UserManagementViewProps) {
  const [search, setSearch] = useState('')
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('user')
  const [roleOptions, setRoleOptions] = useState<RoleCatalogRecord[]>([])
  const [isCreateOpen, setIsCreateOpen] = useState(false)
  const [createError, setCreateError] = useState('')
  const [editingUser, setEditingUser] = useState<AuthUserSummary | null>(null)
  const [editUsername, setEditUsername] = useState('')
  const [editDisplayName, setEditDisplayName] = useState('')
  const [editEmail, setEditEmail] = useState('')
  const [editRole, setEditRole] = useState('user')
  const [resetPassword, setResetPassword] = useState('')
  const [resetPasswordError, setResetPasswordError] = useState('')
  const [resetPasswordNotice, setResetPasswordNotice] = useState('')
  const [openRoleUserId, setOpenRoleUserId] = useState('')

  useEffect(() => {
    if (!openRoleUserId) return
    const handlePointerDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null
      if (target?.closest('[data-role-menu]')) return
      setOpenRoleUserId('')
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpenRoleUserId('')
    }
    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [openRoleUserId])

  useEffect(() => {
    if (!actor.isGuest && canManageUsers) void onLoadUsers('')
  }, [actor.isGuest, canManageUsers, onLoadUsers])

  const loadRoles = useCallback(async () => {
    if (actor.isGuest || !canManageUsers) return
    try {
      const response = await requestJson<RoleCatalogResponse>(RBAC_ROLE_CATALOG_API_PATH)
      setRoleOptions(response.roles)
    } catch {
      setRoleOptions([])
    }
  }, [actor.isGuest, canManageUsers, requestJson])

  useEffect(() => { void loadRoles() }, [loadRoles])

  if (actor.isGuest) {
    return (
      <div className={styles.managementPage}>
        <div className={styles.managementTopbar}>
          <div className={styles.managementRouteInfo}>
            <span className={styles.managementBreadcrumb}>系统 / 用户管理</span><h2>用户管理</h2>
            <p>登录后可进入账号中心；只有管理员可以管理用户。</p>
          </div>
        </div>
        <div className={styles.managementPageGrid}>
          <section className={styles.managementCard}>
            <div className={styles.managementHeader}><h3>当前身份</h3><span className={styles.accountRoleBadge}>未登录</span></div>
            <p className={styles.managementDescription}>请先登录后使用用户管理；只有管理员账号可以查看和维护用户。</p>
            <div className={styles.managementToolbar}><button type="button" className={styles.managementButton} onClick={onOpenAuth}>前往登录页</button></div>
          </section>
        </div>
      </div>
    )
  }

  if (!canManageUsers) {
    return (
      <div className={styles.managementPage}>
        <div className={styles.managementTopbar}><div className={styles.managementRouteInfo}>
          <span className={styles.managementBreadcrumb}>系统 / 用户管理</span><h2>用户管理</h2><p>当前账号已登录，但该页面仅对管理员开放。</p>
        </div></div>
        <div className={styles.managementPageGrid}><section className={styles.managementCard}>
          <div className={styles.managementHeader}><h3>当前账号</h3><span className={styles.accountRoleBadge}>普通用户</span></div>
          <div className={styles.managementMetaPanel}><span>显示名: {actor.displayName || actor.username || '-'}</span><span>用户名: {actor.username || '-'}</span><span>邮箱: {actor.email || '-'}</span><span>用户 ID: {actor.userId}</span></div>
          <p className={styles.managementDescription}>你可以继续使用聊天、知识库和技能功能；用户账号管理仅管理员可见。</p>
        </section></div>
      </div>
    )
  }

  const passwordPolicy = evaluatePasswordPolicy(password, username.trim())

  const openCreateModal = () => {
    setCreateError('')
    setIsCreateOpen(true)
  }

  const closeCreateModal = () => {
    setCreateError('')
    setIsCreateOpen(false)
  }

  const openEditUser = (user: AuthUserSummary) => {
    setEditingUser(user)
    setEditUsername(user.username || '')
    setEditDisplayName(user.display_name || '')
    setEditEmail(user.email || '')
    setEditRole(user.role)
    setResetPassword('')
    setResetPasswordError('')
    setResetPasswordNotice('')
  }

  const closeEditUser = () => {
    setEditingUser(null)
    setResetPassword('')
    setResetPasswordError('')
    setResetPasswordNotice('')
  }

  const handleSaveEditingUser = async () => {
    if (!editingUser) return
    const saved = await onUpdateUserProfile(editingUser.user_id, {
      username: editUsername.trim(),
      email: editEmail.trim(),
      display_name: editDisplayName.trim(),
    })
    if (!saved) return
    if (editingUser.user_id !== currentUserId && editingUser.role !== editRole) {
      await onUpdateUserRole(editingUser.user_id, editRole)
    }
    closeEditUser()
  }

  const handleResetEditingUserPassword = async () => {
    if (!editingUser) return
    const policy = evaluatePasswordPolicy(resetPassword, editingUser.username || '')
    if (policy.error) {
      setResetPasswordNotice('')
      setResetPasswordError(policy.error)
      return
    }
    setResetPasswordError('')
    await onResetUserPassword(editingUser.user_id, resetPassword)
    setResetPassword('')
    setResetPasswordNotice('密码已重置，新密码立即可用。')
  }

  const handleCreateUser = async () => {
    if (!username.trim()) {
      setCreateError('请输入用户名。')
      return
    }
    if (passwordPolicy.error) {
      setCreateError(passwordPolicy.error)
      return
    }
    const result = await onCreateUser({ username, password, role, display_name: displayName.trim() })
    if (!result.ok) {
      setCreateError(result.error || '创建用户失败。')
      return
    }
    setUsername(''); setDisplayName(''); setPassword(''); setRole('user'); setCreateError(''); setIsCreateOpen(false)
  }

  return (
    <div className={styles.managementPage}>
      <div className={styles.managementNoticeRow}>
        {notice ? <div className={styles.managementNotice}>{notice}</div> : null}
        {error ? <div className={styles.managementError}>{error}</div> : null}
      </div>
      <div className={styles.managementTopbar}>
        <div className={styles.managementRouteInfo}><span className={styles.managementBreadcrumb}>系统 / 用户管理</span><h2>用户管理</h2><p>集中管理系统账号、角色与访问状态。</p></div>
        <div className={styles.managementTopbarMeta}><span className={styles.managementMeta}>管理员工作区</span></div>
      </div>
      <div className={styles.userManagementWorkspace}>
        <section className={styles.managementCard}>
          <div className={styles.managementHeader}>
            <div><h3>用户列表</h3><p className={styles.managementHelperText}>查看账号状态并快速调整权限。</p></div>
            <span className={styles.managementMeta}>{loading ? '加载中...' : '共 ' + users.length + ' 个账号'}</span>
          </div>
          <div className={styles.userManagementToolbar}>
            <div className={styles.managementSearchGroup}>
              <input className={styles.managementInput} value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void onLoadUsers(search.trim()) }} placeholder="按用户名或邮箱搜索" aria-label="搜索用户" />
              <button type="button" className={styles.managementMinorButton} onClick={() => void onLoadUsers(search.trim())}>搜索</button>
            </div>
            <button type="button" className={styles.managementButton} onClick={openCreateModal}>创建用户</button>
          </div>
          <div className={styles.managementDataList}>
            {users.length === 0 ? <div className={styles.managementEmpty}>当前没有匹配的用户。</div> : <>
              <div className={styles.userTableHead} aria-hidden="true"><span>账号</span><span>角色</span><span>状态</span><span>操作</span></div>
              {users.map((user) => (
                <div key={user.user_id} className={styles.managementDataRow}>
                  <div className={styles.managementDataPrimary}>
                    <div className={styles.managementDataTitle}>
                      <strong>{user.display_name || user.username}</strong>
                      {user.is_default_admin ? <span className={styles.userDefaultBadge}>默认</span> : null}
                    </div>
                    <span className={styles.managementDataDescription}>{user.username ? `账号 ${user.username}` : ''} · 创建 {formatAccountTime(user.created_at)}</span>
                  </div>
                  <div className={styles.userRoleCell} data-role-menu>
                    <button
                      type="button"
                      className={styles.userRoleTrigger}
                      aria-haspopup="listbox"
                      aria-expanded={openRoleUserId === user.user_id}
                      disabled={user.user_id === currentUserId}
                      title={user.user_id === currentUserId ? '不能修改当前登录账号的角色' : undefined}
                      onClick={() => setOpenRoleUserId(openRoleUserId === user.user_id ? '' : user.user_id)}
                    >
                      <span>{roleOptions.find((item) => item.id === user.role)?.name || user.role}</span>
                      <span className={styles.userRoleCaret} aria-hidden="true" />
                    </button>
                    {openRoleUserId === user.user_id ? (
                      <div className={styles.userRoleMenu} role="listbox" aria-label={`设置 ${user.username} 的角色`}>
                        {roleOptions.map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            role="option"
                            aria-selected={item.id === user.role}
                            className={`${styles.userRoleOption} ${item.id === user.role ? styles.userRoleOptionActive : ''}`}
                            onClick={() => { setOpenRoleUserId(''); void onUpdateUserRole(user.user_id, item.id) }}
                          >
                            {item.name}
                          </button>
                        ))}
                        {!roleOptions.some((item) => item.id === user.role) ? (
                          <button type="button" role="option" aria-selected className={`${styles.userRoleOption} ${styles.userRoleOptionActive}`} onClick={() => setOpenRoleUserId('')}>{user.role}</button>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                  <div className={styles.managementDataMetrics}><span className={user.is_active ? styles.userStatusActive : styles.userStatusInactive}><span aria-hidden="true" className={styles.userStatusDot} />{user.is_active ? '启用中' : '已停用'}</span></div>
                  <div className={styles.managementDataActions}>
                    <button type="button" className={styles.managementMinorButton} onClick={() => openEditUser(user)} aria-label={`编辑 ${user.username} 的资料`}>编辑</button>
                    <button type="button" className={styles.managementMinorButton} disabled={user.user_id === currentUserId} title={user.user_id === currentUserId ? '不能停用当前登录账号' : undefined} onClick={() => void onUpdateUserStatus(user.user_id, !user.is_active)}>{user.is_active ? '停用' : '启用'}</button>
                    <button type="button" className={styles.managementDangerMinorButton} disabled={user.user_id === currentUserId} title={user.user_id === currentUserId ? '不能删除当前登录账号' : undefined} onClick={() => { if (window.confirm('确定删除账号 ' + user.username + ' 吗？该操作不可恢复。')) void onDeleteUser(user.user_id) }} aria-label={`删除用户 ${user.username}`}>删除</button>
                  </div>
                </div>
              ))}
            </>}
          </div>
        </section>
      </div>
      {isCreateOpen ? (
        <div className={styles.managementModalOverlay} role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) closeCreateModal() }}>
          <section className={styles.managementModal} role="dialog" aria-modal="true" aria-labelledby="create-user-title">
            <div className={styles.managementHeader}><div><span className={styles.managementBreadcrumb}>账号设置</span><h3 id="create-user-title">创建用户</h3></div><button type="button" className={styles.managementModalClose} onClick={closeCreateModal} aria-label="关闭创建用户窗口">关闭</button></div>
            <p className={styles.managementHelperText}>为新成员设置登录信息和访问角色，创建后可在列表中继续调整。</p>
            <div className={styles.managementForm}>
              <label className={styles.managementField}>用户名<input className={styles.managementInput} type="text" value={username} onChange={(event) => { setUsername(event.target.value); if (createError) setCreateError('') }} placeholder="登录时使用的用户名" autoFocus /></label>
              <label className={styles.managementField}>显示名<input className={styles.managementInput} type="text" value={displayName} onChange={(event) => setDisplayName(event.target.value)} maxLength={64} placeholder="可选，留空时显示用户名" /></label>
              <label className={styles.managementField}>初始密码<input className={styles.managementInput} type="password" value={password} onChange={(event) => { setPassword(event.target.value); if (createError) setCreateError('') }} placeholder="至少 12 位，包含三类字符" aria-describedby="create-user-password-rules" aria-invalid={passwordPolicy.error && password.length > 0 ? true : undefined} /></label>
              <div className={styles.managementPasswordPanel} id="create-user-password-rules" aria-live="polite">
                <span className={styles.managementPasswordTitle}>密码要求</span>
                <div className={styles.managementPasswordCategories}>
                  {passwordPolicy.categories.map((category) => (
                    <span key={category.key} className={`${styles.managementPasswordCategory} ${category.passed ? styles.managementPasswordCategoryMet : ''}`}>
                      {category.passed ? '✓ ' : ''}{category.label}
                    </span>
                  ))}
                </div>
                <ul className={styles.managementPasswordRules}>
                  {passwordPolicy.rules.map((rule) => (
                    <li key={rule.key} className={`${styles.managementPasswordRule} ${rule.passed ? styles.managementPasswordRuleMet : ''}`}>
                      <span className={styles.managementPasswordRuleIcon} aria-hidden="true">{rule.passed ? '✓' : '○'}</span>
                      <span>{rule.label}</span>
                      <span className={styles.managementPasswordRuleStatus}>{rule.passed ? '已满足' : '未满足'}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <label className={styles.managementField}>角色<select className={styles.managementInput} value={role} onChange={(event) => setRole(event.target.value)}>{roleOptions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}{!roleOptions.length && <><option value="user">普通用户</option><option value="admin">管理员</option></>}</select></label>
              {createError ? <div className={styles.managementError} role="alert">{createError}</div> : null}
              <div className={styles.managementToolbar}><button type="button" className={styles.managementMinorButton} onClick={closeCreateModal}>取消</button><button type="button" className={styles.managementButton} onClick={() => void handleCreateUser()}>创建用户</button></div>
            </div>
          </section>
        </div>
      ) : null}
      {editingUser ? (
        <div className={styles.managementModalOverlay} role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) closeEditUser() }}>
          <section className={styles.managementModal} role="dialog" aria-modal="true" aria-labelledby="edit-user-title">
            <div className={styles.managementHeader}><div><span className={styles.managementBreadcrumb}>账号设置</span><h3 id="edit-user-title">编辑用户</h3></div><button type="button" className={styles.managementModalClose} onClick={closeEditUser} aria-label="关闭编辑用户窗口">关闭</button></div>
            <p className={styles.managementHelperText}>修改账号资料与访问角色，或为该账号重置登录密码。</p>
            <div className={styles.managementForm}>
              <label className={styles.managementField}>用户名<input className={styles.managementInput} type="text" value={editUsername} onChange={(event) => setEditUsername(event.target.value)} autoFocus /></label>
              <label className={styles.managementField}>显示名<input className={styles.managementInput} type="text" value={editDisplayName} onChange={(event) => setEditDisplayName(event.target.value)} maxLength={64} placeholder="可选，留空时显示用户名" /></label>
              <label className={styles.managementField}>邮箱<input className={styles.managementInput} type="email" value={editEmail} onChange={(event) => setEditEmail(event.target.value)} placeholder="留空表示不填写" /></label>
              <label className={styles.managementField}>角色<select className={styles.managementInput} value={editRole} onChange={(event) => setEditRole(event.target.value)} disabled={editingUser.user_id === currentUserId}>
                {roleOptions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                {!roleOptions.some((item) => item.id === editRole) && <option value={editRole}>{editRole}</option>}
              </select></label>
              {editingUser.user_id === currentUserId ? <p className={styles.managementHelperText}>不能修改当前登录账号的角色。</p> : null}
              <div className={styles.managementFormSection}>
                <span className={styles.managementFormSectionTitle}>重置密码</span>
                <div className={styles.managementInlineActions}>
                  <input className={styles.managementInput} type="password" value={resetPassword} onChange={(event) => { setResetPassword(event.target.value); if (resetPasswordError) setResetPasswordError(''); if (resetPasswordNotice) setResetPasswordNotice('') }} placeholder="新密码，至少 12 位且包含三类字符" aria-label="新密码" />
                  <button type="button" className={styles.managementMinorButton} disabled={!resetPassword.trim()} onClick={() => void handleResetEditingUserPassword()}>重置密码</button>
                </div>
                {resetPasswordError ? <div className={styles.managementError} role="alert">{resetPasswordError}</div> : null}
                {resetPasswordNotice ? <div className={styles.managementNotice} role="status">{resetPasswordNotice}</div> : null}
              </div>
              <div className={styles.managementToolbar}><button type="button" className={styles.managementMinorButton} onClick={closeEditUser}>取消</button><button type="button" className={styles.managementButton} onClick={() => void handleSaveEditingUser()}>保存修改</button></div>
            </div>
          </section>
        </div>
      ) : null}
    </div>
  )
}
