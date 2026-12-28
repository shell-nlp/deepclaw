import type React from 'react'

import styles from '../../ChatInterface.module.css'

export type SidebarIconName =
  | 'chat'
  | 'knowledge'
  | 'skills'
  | 'mcp'
  | 'agent'
  | 'channels'
  | 'users'
  | 'devices'
  | 'models'
  | 'schedules'
  | 'notifications'
  | 'history'

/**
 * 渲染侧边栏折叠与展开指示箭头。
 *
 * Args:
 *   className: 附加样式类名。
 */
export function SidebarChevron({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      fill="none"
      viewBox="0 0 24 24"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth="1.7"
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  )
}

/**
 * 渲染侧边栏导航图标。
 *
 * Args:
 *   name: 图标名称。
 */
export function SidebarIcon({ name }: { name: SidebarIconName }) {
  const paths: Record<SidebarIconName, React.ReactNode> = {
    history: (
      <>
        <path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3L4.5 8.8" />
        <path d="M4.5 4.5v4.3h4.3" />
        <path d="M12 8v4.2l2.8 1.8" />
      </>
    ),
    schedules: <><circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/></>,
    notifications: <path d="M5 17h14l-2-3v-3a5 5 0 0 0-10 0v3zm5 3h4"/>,
    devices: <><rect x="3.5" y="4" width="17" height="12" rx="1.5"/><path d="M8 20h8m-4-4v4"/></>,
    models: <><path d="M5 7.5 12 4l7 3.5-7 3.5z"/><path d="m5 12.5 7 3.5 7-3.5M5 17l7 3 7-3"/></>,
    chat: (
      <>
        <path d="M5.5 6.5h13v8.8h-8.1L7 18.8v-3.5H5.5z" />
        <path d="M8.8 10h6.4M8.8 12.8h4.2" />
      </>
    ),
    knowledge: (
      <>
        <path d="M5.5 5.8h5.1c1.1 0 2 .9 2 2v10.7c0-1.1-.9-2-2-2H5.5z" />
        <path d="M18.5 5.8h-5.1c-1.1 0-2 .9-2 2v10.7c0-1.1.9-2 2-2h5.1z" />
      </>
    ),
    skills: (
      <>
        <path d="m12 4.5 1.7 4.1 4.3 1.7-4.3 1.7-1.7 4.1-1.7-4.1-4.3-1.7 4.3-1.7z" />
        <path d="m18.2 15.7.7 1.7 1.7.7-1.7.7-.7 1.7-.7-1.7-1.7-.7 1.7-.7z" />
      </>
    ),
    agent: (
      <>
        <circle cx="12" cy="12" r="3.2" />
        <path d="M12 3.8v2.1M12 18.1v2.1M3.8 12h2.1M18.1 12h2.1M6.2 6.2l1.5 1.5M16.3 16.3l1.5 1.5M17.8 6.2l-1.5 1.5M7.7 16.3l-1.5 1.5" />
      </>
    ),
    mcp: (      <>
        <circle cx="6.5" cy="12" r="2" />
        <circle cx="17.5" cy="6.5" r="2" />
        <circle cx="17.5" cy="17.5" r="2" />
        <path d="m8.4 11.2 7.2-3.7M8.4 12.8l7.2 3.7" />
      </>
    ),
    channels: (
      <>
        <circle cx="12" cy="6" r="2.2" />
        <circle cx="6" cy="17" r="2.2" />
        <circle cx="18" cy="17" r="2.2" />
        <path d="m10.4 7.9-3 6.8M13.6 7.9l3 6.8M8.2 17h7.6" />
      </>
    ),
    users: (
      <>
        <circle cx="12" cy="8" r="3" />
        <path d="M5.8 19c.8-3.1 3-4.7 6.2-4.7s5.4 1.6 6.2 4.7" />
      </>
    ),
  }

  return (
    <svg
      aria-hidden="true"
      className={styles.sidebarButtonIcon}
      fill="none"
      viewBox="0 0 24 24"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth="1.7"
    >
      {paths[name]}
    </svg>
  )
}

