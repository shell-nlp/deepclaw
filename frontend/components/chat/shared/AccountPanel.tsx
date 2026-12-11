'use client'

import { useEffect, useRef } from 'react'

import { useRouter } from 'next/navigation'

import styles from '../../ChatInterface.module.css'
import type { ActorState } from '../utils/auth'

interface AccountPanelProps {
  actor: ActorState
  open: boolean
  onOpenChange: (open: boolean) => void
  onLogout: () => void | Promise<void>
}

function getAccountLabel(actor: ActorState): string {
  if (actor.isGuest) return '游客'
  return actor.displayName || actor.username || actor.email || actor.userId
}

function getAccountSubLabel(actor: ActorState): string {
  if (actor.isGuest) return '游客模式，可直接体验'
  return actor.role === 'admin' ? '管理员账号' : '普通用户'
}

function getLoginHref(): string {
  if (typeof window === 'undefined') {
    return '/login'
  }

  const next = `${window.location.pathname}${window.location.hash || '#/chat'}`
  return `/login?next=${encodeURIComponent(next)}`
}

export function AccountPanel({
  actor,
  open,
  onOpenChange,
  onLogout,
}: AccountPanelProps) {
  const router = useRouter()
  const accountLabel = getAccountLabel(actor)
  const shellRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!open || actor.isGuest) return

    const handlePointerDown = (event: PointerEvent) => {
      if (!shellRef.current?.contains(event.target as Node)) {
        onOpenChange(false)
      }
    }

    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onOpenChange(false)
      }
    }

    window.addEventListener('pointerdown', handlePointerDown)
    window.addEventListener('keydown', handleEscape)
    return () => {
      window.removeEventListener('pointerdown', handlePointerDown)
      window.removeEventListener('keydown', handleEscape)
    }
  }, [actor.isGuest, onOpenChange, open])

  const handleEntryClick = () => {
    if (actor.isGuest) {
      router.push(getLoginHref())
      return
    }

    onOpenChange(!open)
  }

  return (
    <div className={styles.accountPanelShell} ref={shellRef}>
      <button type="button" className={styles.accountEntry} onClick={handleEntryClick}>
        <span className={styles.accountAvatar}>
          {Array.from(accountLabel)[0]?.toUpperCase()}
        </span>
        <span className={styles.accountMeta}>
          <strong title={accountLabel}>{accountLabel}</strong>
          <span className={actor.isGuest ? styles.accountGuestMeta : undefined}>
            {getAccountSubLabel(actor)}
          </span>
        </span>
      </button>

      {open && !actor.isGuest ? (
        <div className={styles.accountMenu}>
          <div className={styles.managementHeader}>
            <div>
              <h3>账号中心</h3>
              <p className={styles.accountHint}>当前会话已绑定此账号，知识库和聊天数据会按账号隔离。</p>
            </div>
            <span className={styles.accountRoleBadge}>
              {actor.role === 'admin' ? '管理员' : '普通用户'}
            </span>
          </div>

          <div className={styles.accountInfo}>
            <div>
              <span>用户名</span>
              <strong>{actor.username || '-'}</strong>
            </div>
            <div>
              <span>邮箱</span>
              <strong>{actor.email || '-'}</strong>
            </div>
          </div>

          <div className={styles.accountMenuActions}>
            <button
              type="button"
              className={styles.managementMinorButton}
              onClick={() => onOpenChange(false)}
            >
              关闭
            </button>
            <button
              type="button"
              className={styles.managementDangerMinorButton}
              onClick={() => void onLogout()}
            >
              退出登录
            </button>
          </div>
        </div>
      ) : null}
    </div>
  )
}
