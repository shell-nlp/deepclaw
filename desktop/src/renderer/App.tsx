import { useEffect, useState } from 'react'
import type { DesktopUpdateState } from '../shared/protocol'
import { useDesktop } from './useDesktop'
import { DeviceIcon } from './components/Controls'
import { AccessPanel, RootsPanel } from './components/AccessPanel'
import { PairingPanel } from './components/PairingPanel'
import { TaskList } from './components/TaskList'
import { ToolPermissions } from './components/ToolPermissions'
import { UpdatePanel } from './components/UpdatePanel'

/** 把桥接错误统一为可展示文本。
 * Args:
 *   value: 可能来自桥接或状态对象的错误值。
 */
function userFacingError(value: unknown): string {
  const text = typeof value === 'string' ? value.trim() : ''
  if (!text || text === 'undefined' || text === 'null') return ''
  return text
}

/** 滚动到桌面端控制台的指定区域。
 * Args:
 *   sectionId: 目标 section 的 HTML id。
 */
function scrollToSection(sectionId: string) {
  document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

/** 编排本机控制台，业务操作通过受限桥接执行。
 * Args:
 *   无。
 */
export function App() {
  const { state, error, busy, act } = useDesktop()
  const [confirmUnpair, setConfirmUnpair] = useState(false)
  const [updateState, setUpdateState] = useState<DesktopUpdateState | null>(null)
  const [activeSection, setActiveSection] = useState('connection-access')
  const bridge = window.deepclaw
  const approvals = state?.tasks.filter(task => task.status === 'awaiting_approval' && ['write', 'edit', 'shell', 'write_file', 'run_command'].includes(task.operation)).length || 0
  const message = userFacingError(error || state?.error)

  useEffect(() => {
    if (!bridge?.updateState || !bridge.subscribeUpdate) return
    let active = true
    void bridge.updateState().then(value => { if (active) setUpdateState(value) }).catch(() => {
      if (active) setUpdateState({ currentVersion: '未知', status: 'error', message: '版本信息读取失败，请重新打开助手。' })
    })
    const unsubscribe = bridge.subscribeUpdate(value => { if (active) setUpdateState(value) })
    return () => { active = false; unsubscribe() }
  }, [bridge])

  useEffect(() => {
    setActiveSection(state?.paired ? 'connection-access' : 'pairing-panel')
  }, [state?.paired])

  /** 解绑成功后关闭确认区，失败时保留上下文供重试。
   * Args:
   *   无。
   */
  async function unpair() {
    if (await act(bridge => bridge.unpair())) setConfirmUnpair(false)
  }

  const navigation = state?.paired
    ? [['connection-access', '连接与访问'], ['tool-permissions', '工具权限'], ['execution-records', '执行记录'], ['version-updates', '版本与更新']]
    : [['pairing-panel', '连接工作台']]

  /** 滚动到对应功能区并更新侧栏选中态。
   * Args:
   *   section_id: 目标区域标识。
   */
  function navigate(section_id: string) {
    setActiveSection(section_id)
    scrollToSection(section_id)
  }

  return <div className="desktop-shell">
    <aside className="rail">
      <div className="brand"><span className="brand-symbol">D</span><strong>DeepClaw</strong></div>
      <span className="rail-caption">本机助手</span>
      <nav className="rail-nav" aria-label="控制台导航">
        {navigation.map(([sectionId, label]) => <button className={activeSection === sectionId ? 'rail-nav-item active' : 'rail-nav-item'} key={sectionId} onClick={() => navigate(sectionId)}><DeviceIcon kind={sectionId === 'tool-permissions' ? 'shield' : 'device'}/><span>{label}</span></button>)}
      </nav>
      <div className="rail-bottom"><span className="privacy-dot"/><p>本机访问<br/><small>控制权始终在你手中</small></p><span className="rail-version">{updateState?.currentVersion ? `v${updateState.currentVersion}` : '版本读取中…'}</span></div>
    </aside>
    <main>
      <header className="page-header"><div><h1>设备与访问</h1><p>让智能体在你的允许下，为你处理本机工作。</p></div><span className="connection" data-online={state?.connected} title={state?.connected ? '工作台与助手连接正常' : state?.paired ? '助手会自动重试连接，长时间无响应时可重新打开助手或重新配对' : '尚未绑定工作台'}><i/>{state?.connected ? '已连接工作台' : state?.paired ? '等待连接' : '尚未配对'}</span></header>
      {message && <div className="error-banner" role="alert">{message}</div>}
      {state?.paired && !state.connected && <div className="connection-help" role="status"><strong>正在等待工作台恢复连接</strong><span>助手会自动重试。若长时间无响应，请重新打开助手；仍失败时再解绑并重新配对。</span></div>}
      {!state ? <p className="loading">{error ? '请使用 DeepClaw 桌面客户端连接本机能力。' : '正在读取本机状态…'}</p> : !state.paired ? <PairingPanel name={state.name} busy={busy} act={act}/> : <>
        <div className="device-identity"><DeviceIcon/><div><strong>{state.name}</strong><span>{state.server}</span></div><button className="text-button" onClick={() => setConfirmUnpair(!confirmUnpair)}>解绑设备</button></div>
        {!!approvals && <div className="approval-notice" role="status"><span><strong>{approvals} 项操作等待你确认</strong><small>先核对摘要和完整参数，再决定是否允许。</small></span><button className="secondary" onClick={() => scrollToSection('execution-records')}>查看操作</button></div>}
        {confirmUnpair && <div className="unpair-confirm" role="alertdialog" aria-label="确认解绑设备"><p>解绑会关闭本机访问并移除本机凭据。再次使用需要重新配对；也可在网页撤销服务端凭据。</p><button className="secondary" disabled={busy} onClick={() => void unpair()}>确认解绑</button><button className="text-button" disabled={busy} onClick={() => setConfirmUnpair(false)}>取消</button></div>}
        <div id="connection-access" className="section-anchor"><AccessPanel state={state} busy={busy} act={act}/><RootsPanel state={state} busy={busy} act={act}/></div>
        <ToolPermissions state={state} busy={busy} act={act}/>
        <TaskList tasks={state.tasks} busy={busy} act={act}/>
        <UpdatePanel state={updateState}/>
      </>}
      <footer>关闭窗口后助手保留在托盘。退出、断线或重启后，本机访问自动关闭。</footer>
    </main>
  </div>
}
