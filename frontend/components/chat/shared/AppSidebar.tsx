import type { MouseEvent } from 'react'

import styles from '../../ChatInterface.module.css'
import type { ActorState } from '../utils/auth'
import { DEFAULT_KNOWLEDGE_PAGE } from '../utils/constants'
import type {
  ChannelManagementPage,
  ChatHistorySession,
  KnowledgePage,
  ViewMode,
} from '../utils/types'
import { formatDateTime } from '../utils'
import { AccountPanel } from './AccountPanel'
import { SidebarChevron, SidebarIcon } from './BrandIcons'

interface AppSidebarProps {
  sidebarCollapsed: boolean
  onToggleSidebar: () => void
  viewMode: ViewMode
  knowledgePage: KnowledgePage
  channelPage: ChannelManagementPage
  onNavigate: (
    view: ViewMode,
    knowledgePage?: KnowledgePage,
    channelPage?: ChannelManagementPage
  ) => void
  historyExpanded: boolean
  canViewChat: boolean
  canUseChat: boolean
  onToggleHistory: () => void
  historyLoading: boolean
  historyError: string
  historySessions: ChatHistorySession[]
  sessionId: string
  historyLoadingSessionId: string | null
  runningThreadIds: string[]
  onOpenHistorySession: (sessionId: string) => void | Promise<void>
  onDeleteHistorySession: (
    sessionId: string,
    event: MouseEvent<HTMLButtonElement>
  ) => void | Promise<void>
  channelNavExpanded: boolean
  onChannelsNavClick: () => void
  systemNavExpanded: boolean
  onSystemNavClick: () => void
  actor: ActorState
  canManageUsers?: boolean
  canManageRoles?: boolean
  canManageMcp?: boolean
  canManageAgentConfig?: boolean
  canViewUsageOverview?: boolean
  canViewFeedback?: boolean
  canViewLogs?: boolean
  canManageSso?: boolean
  accountMenuOpen: boolean
  onAccountMenuOpenChange: (open: boolean) => void
  onLogout: () => void
}

/**
 * 渲染应用左侧导航、聊天历史和账号区域。
 *
 * Args:
 *   sidebarCollapsed: 侧边栏是否折叠。
 *   onToggleSidebar: 切换侧边栏折叠状态。
 *   viewMode: 当前页面。
 *   knowledgePage: 当前知识库子页面。
 *   channelPage: 当前渠道子页面。
 *   onNavigate: 页面导航回调。
 *   historyExpanded: 聊天历史是否展开。
 *   onToggleHistory: 切换聊天历史展开状态。
 *   historyLoading: 聊天历史是否加载中。
 *   historyError: 聊天历史错误。
 *   historySessions: 聊天历史列表。
 *   sessionId: 当前会话 ID。
 *   historyLoadingSessionId: 正在加载的历史会话 ID。
 *   runningThreadIds: 后台运行中的线程 ID。
 *   onOpenHistorySession: 打开历史会话。
 *   onDeleteHistorySession: 删除历史会话。
 *   channelNavExpanded: 渠道子菜单是否展开。
 *   onChannelsNavClick: 渠道导航点击回调。
 *   actor: 当前登录主体。
 *   accountMenuOpen: 账号菜单是否展开。
 *   onAccountMenuOpenChange: 账号菜单展开状态变更。
 *   onLogout: 退出登录。
 */
export function AppSidebar({
  sidebarCollapsed,
  onToggleSidebar,
  viewMode,
  knowledgePage,
  channelPage,
  onNavigate,
  historyExpanded,
  canViewChat,
  canUseChat,
  onToggleHistory,
  historyLoading,
  historyError,
  historySessions,
  sessionId,
  historyLoadingSessionId,
  runningThreadIds,
  onOpenHistorySession,
  onDeleteHistorySession,
  channelNavExpanded,
  onChannelsNavClick,
  systemNavExpanded,
  onSystemNavClick,
  actor,
  canManageUsers = actor.role === 'admin',
  canManageRoles = actor.role === 'admin',
  canManageMcp = actor.role === 'admin',
  canManageAgentConfig = actor.role === 'admin',
  canViewUsageOverview = actor.role === 'admin',
  canViewFeedback = actor.role === 'admin',
  canViewLogs = actor.role === 'admin',
  canManageSso = actor.role === 'admin',
  accountMenuOpen,
  onAccountMenuOpenChange,
  onLogout,
}: AppSidebarProps) {
const knowledgeActive = viewMode === 'knowledge' && knowledgePage !== 'users' && knowledgePage !== 'roles'
const systemActive =
  (viewMode === 'knowledge' &&
    (knowledgePage === 'users' || knowledgePage === 'roles')) ||
  viewMode === 'usage-overview' ||
  viewMode === 'chat-feedback' ||
  viewMode === 'system-logs' ||
  viewMode === 'sso-settings'
const hasSystemNavItems =
  canManageUsers || canManageRoles || canViewUsageOverview || canViewFeedback || canViewLogs || canManageSso

  return (
    <aside
      className={`${styles.sidebarNav} ${
        sidebarCollapsed ? styles.sidebarNavCollapsed : ''
      }`}
    >
      <div className={styles.sidebarPanel}>
        <div className={styles.sidebarBrand}>
          <div className={styles.logoArea}>
            <span className={styles.logoIcon}>
              <img
                className={styles.logoMark}
                src="/logo-mark.png"
                alt=""
                aria-hidden="true"
              />
            </span>
            <div className={styles.sidebarBrandDetails}>
              <img
                className={styles.brandWordmark}
                src="/logo.png"
                alt="DeepClaw"
              />
            </div>
          </div>
          <button
            className={styles.sidebarCollapseButton}
            onClick={onToggleSidebar}
            aria-label={sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'}
            aria-expanded={!sidebarCollapsed}
            title={sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'}
          >
            <SidebarChevron className={styles.sidebarCollapseIcon} />
          </button>
        </div>
        <nav className={styles.sidebarNavList} aria-label="主导航">
          <p className={styles.sidebarSectionLabel}>工作台</p>
          <button
            className={`${styles.sidebarButton} ${
              viewMode === 'chat' ? styles.sidebarButtonActive : ''
            }`}
            onClick={() => onNavigate('chat')}
            title="聊天"
            aria-current={viewMode === 'chat' ? 'page' : undefined}
          >
            <SidebarIcon name="chat" />
            <span className={styles.sidebarButtonLabel}>聊天</span>
          </button>
          <button
            className={`${styles.sidebarButton} ${knowledgeActive ? styles.sidebarButtonActive : ''}`}
            onClick={() => onNavigate('knowledge', 'libraries')}
            title="知识库"
            aria-current={knowledgeActive ? 'page' : undefined}
          >
            <SidebarIcon name="knowledge" />
            <span className={styles.sidebarButtonLabel}>知识库</span>
          </button>
          {viewMode === 'chat' && canViewChat ? (
            <section className={styles.chatHistory} aria-label="聊天历史">
              <div className={styles.chatHistoryHeader}>
                <button
                  type="button"
                  className={styles.chatHistoryToggleButton}
                  onClick={onToggleHistory}
                  aria-expanded={historyExpanded}
                >
                  <span className={styles.chatHistoryTitle}>
                    <SidebarIcon name="history" />
                    <span>聊天历史</span>
                  </span>
                  <SidebarChevron
                    className={
                      historyExpanded
                        ? styles.chatHistoryToggleIconExpanded
                        : styles.chatHistoryToggleIcon
                    }
                  />
                </button>
              </div>
              {historyExpanded && historyLoading ? (
                <div className={styles.chatHistoryStatus} role="status">
                  正在加载…
                </div>
              ) : null}
              {historyExpanded && historyError ? (
                <div className={styles.chatHistoryError} role="alert">
                  {historyError}
                </div>
              ) : null}
              {historyExpanded &&
              !historyLoading &&
              !historyError &&
              historySessions.length === 0 ? (
                <div className={styles.chatHistoryStatus}>暂无历史会话</div>
              ) : null}
              {historyExpanded && historySessions.length > 0 ? (
                <div className={styles.chatHistoryList}>
                  {historySessions.map((historySession) => {
                    const isActive = historySession.session_id === sessionId
                    const isLoading =
                      historyLoadingSessionId === historySession.session_id
                    const isRunning = runningThreadIds.includes(
                      historySession.session_id
                    )
                    const sessionTitle =
                      historySession.title || '未命名对话'
                    return (
                      <div
                        key={historySession.session_id}
                        className={`${styles.chatHistoryItem} ${
                          isActive ? styles.chatHistoryItemActive : ''
                        }`}
                      >
                        <button
                          type="button"
                          className={styles.chatHistoryOpenButton}
                          onClick={() =>
                            void onOpenHistorySession(historySession.session_id)
                          }
                          disabled={isLoading}
                          aria-current={isActive ? 'page' : undefined}
                        >
                          <span className={styles.chatHistoryItemContent}>
                            <span className={styles.chatHistorySessionTitle}>
                              {sessionTitle}
                            </span>
                            <span className={styles.chatHistoryTime}>
                              {isRunning
                                ? isActive
                                  ? '运行中 · '
                                  : '后台运行中 · '
                                : ''}
                              {historySession.updated_at
                                ? formatDateTime(historySession.updated_at)
                                : '时间未知'}
                            </span>
                          </span>
                        </button>
                        {canUseChat && <button
                          type="button"
                          className={styles.chatHistoryDeleteButton}
                          onClick={(event) =>
                            void onDeleteHistorySession(
                              historySession.session_id,
                              event
                            )
                          }
                          disabled={isLoading || isRunning}
                          aria-label={`删除会话 ${sessionTitle}`}
                        >
                          删除
                        </button>}
                      </div>
                    )
                  })}
                </div>
              ) : null}
            </section>
          ) : null}
          <p className={styles.sidebarSectionLabel}>能力与连接</p>
          <button className={`${styles.sidebarButton} ${viewMode === 'schedules' ? styles.sidebarButtonActive : ''}`}
            onClick={() => onNavigate('schedules')} title="定时任务" aria-current={viewMode === 'schedules' ? 'page' : undefined}>
            <SidebarIcon name="schedules" />
            <span className={styles.sidebarButtonLabel}>定时任务</span>
          </button>
          <button
            className={`${styles.sidebarButton} ${viewMode === 'devices' ? styles.sidebarButtonActive : ''}`}
            onClick={() => onNavigate('devices')}
            title="我的设备"
            aria-current={viewMode === 'devices' ? 'page' : undefined}
          >
            <SidebarIcon name="devices" />
            <span className={styles.sidebarButtonLabel}>我的设备</span>
          </button>
          {canManageAgentConfig ? (
            <button
              className={`${styles.sidebarButton} ${
                viewMode === 'agent-config' ? styles.sidebarButtonActive : ''
              }`}
              onClick={() => onNavigate('agent-config')}
              title="智能体管理"
              aria-current={viewMode === 'agent-config' ? 'page' : undefined}
            >
              <SidebarIcon name="agent" />
              <span className={styles.sidebarButtonLabel}>智能体管理</span>
            </button>
          ) : null}
          <button
            className={`${styles.sidebarButton} ${
              viewMode === 'skills' ? styles.sidebarButtonActive : ''
            }`}
            onClick={() => onNavigate('skills')}
            title="技能管理"
            aria-current={viewMode === 'skills' ? 'page' : undefined}
          >
            <SidebarIcon name="skills" />
            <span className={styles.sidebarButtonLabel}>技能管理</span>
          </button>
          {canManageMcp && (
            <button
              className={`${styles.sidebarButton} ${
                viewMode === 'mcp' ? styles.sidebarButtonActive : ''
              }`}
              onClick={() => onNavigate('mcp')}
              title="MCP 管理"
              aria-current={viewMode === 'mcp' ? 'page' : undefined}
            >
              <SidebarIcon name="mcp" />
              <span className={styles.sidebarButtonLabel}>MCP 管理</span>
            </button>
          )}
          <button
            className={`${styles.sidebarButton} ${
              viewMode === 'models' ? styles.sidebarButtonActive : ''
            }`}
            onClick={() => onNavigate('models')}
            title="模型管理"
            aria-current={viewMode === 'models' ? 'page' : undefined}
          >
            <SidebarIcon name="models" />
            <span className={styles.sidebarButtonLabel}>模型管理</span>
          </button>
          <button
            className={`${styles.sidebarButton} ${
              viewMode === 'channels' ? styles.sidebarButtonActive : ''
            }`}
            onClick={onChannelsNavClick}
            title="渠道管理"
            aria-current={viewMode === 'channels' ? 'page' : undefined}
            aria-expanded={channelNavExpanded}
          >
            <SidebarIcon name="channels" />
            <span className={styles.sidebarButtonLabel}>渠道管理</span>
            <span
              className={
                channelNavExpanded
                  ? styles.sidebarChevronExpanded
                  : styles.sidebarChevron
              }
              aria-hidden="true"
            >
              <SidebarChevron className={styles.sidebarChevronIcon} />
            </span>
          </button>
          {channelNavExpanded ? (
            <div className={styles.channelSubnav}>
              <button
                className={`${styles.channelSubnavItem} ${
                  viewMode === 'channels' && channelPage === 'weixin'
                    ? styles.channelSubnavItemActive
                    : ''
                }`}
                onClick={() =>
                  onNavigate('channels', DEFAULT_KNOWLEDGE_PAGE, 'weixin')
                }
                aria-current={
                  viewMode === 'channels' && channelPage === 'weixin'
                    ? 'page'
                    : undefined
                }
              >
                <span className={styles.channelSubnavLabel}>微信绑定</span>
                <span className={styles.channelSubnavMeta}>扫码与状态</span>
              </button>
              <button
                className={`${styles.channelSubnavItem} ${
                  viewMode === 'channels' && channelPage === 'feishu'
                    ? styles.channelSubnavItemActive
                    : ''
                }`}
                onClick={() =>
                  onNavigate('channels', DEFAULT_KNOWLEDGE_PAGE, 'feishu')
                }
                aria-current={
                  viewMode === 'channels' && channelPage === 'feishu'
                    ? 'page'
                    : undefined
                }
              >
                <span className={styles.channelSubnavLabel}>飞书绑定</span>
                <span className={styles.channelSubnavMeta}>配置与状态</span>
              </button>
              <button
                className={`${styles.channelSubnavItem} ${
                  viewMode === 'channels' && channelPage === 'wecom'
                    ? styles.channelSubnavItemActive
                    : ''
                }`}
                onClick={() =>
                  onNavigate('channels', DEFAULT_KNOWLEDGE_PAGE, 'wecom')
                }
                aria-current={
                  viewMode === 'channels' && channelPage === 'wecom'
                    ? 'page'
                    : undefined
                }
              >
                <span className={styles.channelSubnavLabel}>企业微信绑定</span>
                <span className={styles.channelSubnavMeta}>配置与状态</span>
              </button>
            </div>
          ) : null}
          {hasSystemNavItems ? (
            <>
              <button
                className={`${styles.sidebarButton} ${systemActive ? styles.sidebarButtonActive : ''}`}
                onClick={() => {
                  if (
                    viewMode !== 'usage-overview' &&
                    viewMode !== 'chat-feedback' &&
                    viewMode !== 'system-logs' &&
                    (viewMode !== 'knowledge' ||
                      (knowledgePage !== 'users' && knowledgePage !== 'roles'))
                  ) {
                    // 有使用概览权限时优先落在此入口。
                    if (canViewUsageOverview) onNavigate('usage-overview')
                    else if (canManageUsers) onNavigate('knowledge', 'users')
                    else onSystemNavClick()
                  } else {
                    onSystemNavClick()
                  }
                }}
                title="系统管理"
                aria-current={systemActive ? 'page' : undefined}
                aria-expanded={systemNavExpanded}
              >
                <SidebarIcon name="users" />
                <span className={styles.sidebarButtonLabel}>系统管理</span>
                <span
                  className={
                    systemNavExpanded
                      ? styles.sidebarChevronExpanded
                      : styles.sidebarChevron
                  }
                  aria-hidden="true"
                >
                  <SidebarChevron className={styles.sidebarChevronIcon} />
                </span>
              </button>
              {systemNavExpanded ? (
                <div className={styles.channelSubnav}>
                  {canViewUsageOverview ? (
                    <button
                      className={`${styles.channelSubnavItem} ${
                        viewMode === 'usage-overview'
                          ? styles.channelSubnavItemActive
                          : ''
                      }`}
                      onClick={() => onNavigate('usage-overview')}
                      aria-current={
                        viewMode === 'usage-overview' ? 'page' : undefined
                      }
                    >
                      <span className={styles.channelSubnavLabel}>使用概览</span>
                      <span className={styles.channelSubnavMeta}>活跃账号与问答量</span>
                    </button>
                  ) : null}
                  {canViewFeedback ? (
                    <button
                      className={`${styles.channelSubnavItem} ${
                        viewMode === 'chat-feedback'
                          ? styles.channelSubnavItemActive
                          : ''
                      }`}
                      onClick={() => onNavigate('chat-feedback')}
                      aria-current={
                        viewMode === 'chat-feedback' ? 'page' : undefined
                      }
                    >
                      <span className={styles.channelSubnavLabel}>反馈管理</span>
                      <span className={styles.channelSubnavMeta}>点赞与点踩记录</span>
                    </button>
                  ) : null}
                  {canViewLogs ? (
                    <button
                      className={`${styles.channelSubnavItem} ${
                        viewMode === 'system-logs'
                          ? styles.channelSubnavItemActive
                          : ''
                      }`}
                      onClick={() => onNavigate('system-logs')}
                      aria-current={
                        viewMode === 'system-logs' ? 'page' : undefined
                      }
                    >
                      <span className={styles.channelSubnavLabel}>日志管理</span>
                      <span className={styles.channelSubnavMeta}>检索系统运行日志</span>
                    </button>
                  ) : null}
                  {canManageSso ? (
                    <button
                      className={`${styles.channelSubnavItem} ${
                        viewMode === 'sso-settings'
                          ? styles.channelSubnavItemActive
                          : ''
                      }`}
                      onClick={() => onNavigate('sso-settings')}
                      aria-current={
                        viewMode === 'sso-settings' ? 'page' : undefined
                      }
                    >
                      <span className={styles.channelSubnavLabel}>单点登录</span>
                      <span className={styles.channelSubnavMeta}>OIDC 配置</span>
                    </button>
                  ) : null}
                  {canManageUsers ? (
                    <button
                      className={`${styles.channelSubnavItem} ${
                        viewMode === 'knowledge' && knowledgePage === 'users'
                          ? styles.channelSubnavItemActive
                          : ''
                      }`}
                      onClick={() => onNavigate('knowledge', 'users')}
                      aria-current={
                        viewMode === 'knowledge' && knowledgePage === 'users'
                          ? 'page'
                          : undefined
                      }
                    >
                      <span className={styles.channelSubnavLabel}>用户管理</span>
                      <span className={styles.channelSubnavMeta}>账号与状态</span>
                    </button>
                  ) : null}
                  {canManageRoles ? (
                    <button
                      className={`${styles.channelSubnavItem} ${
                        viewMode === 'knowledge' && knowledgePage === 'roles'
                          ? styles.channelSubnavItemActive
                          : ''
                      }`}
                      onClick={() => onNavigate('knowledge', 'roles')}
                      aria-current={
                        viewMode === 'knowledge' && knowledgePage === 'roles'
                          ? 'page'
                          : undefined
                      }
                    >
                      <span className={styles.channelSubnavLabel}>角色管理</span>
                      <span className={styles.channelSubnavMeta}>权限配置</span>
                    </button>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : null}
        </nav>
      </div>
      <div className={styles.sidebarAccount}>
        <AccountPanel
          actor={actor}
          open={accountMenuOpen}
          onOpenChange={onAccountMenuOpenChange}
          onLogout={onLogout}
        />
      </div>
    </aside>
  )
}
