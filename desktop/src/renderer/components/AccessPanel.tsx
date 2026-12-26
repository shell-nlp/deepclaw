import { useState } from 'react'
import type { DesktopState, DesktopBridge } from '../../shared/protocol'
import { DeviceIcon, SettingRow, Toggle } from './Controls'
import { ApprovalModePicker } from './ApprovalModePicker'
type Act = (action: (bridge: DesktopBridge) => Promise<void>) => Promise<boolean>

/** 编排本机总开关和分项权限；Args: state 本机快照, busy 提交状态, act 本机操作入口。 */
export function AccessPanel({ state, busy, act }: { state: DesktopState; busy: boolean; act: Act }) {
  const { policy } = state
  return <section className="access-panel" data-enabled={policy.enabled}>
    <div className="access-head"><div className="shield"><DeviceIcon kind="shield"/></div><span className="access-badge" role="status">{policy.enabled ? '本机访问已开启' : '本机访问已关闭'}</span></div>
    <div className="access-main"><div><h2>{policy.enabled ? '智能体可以处理本机任务' : '你的电脑，由你掌控'}</h2><p>{policy.enabled ? '只能使用下方已开启的能力和授权目录。关闭本机访问后，将立即停止接收新任务。' : '开启后，智能体才能看到这台设备并使用已授权的能力。'}</p></div><Toggle label="允许本机访问" checked={policy.enabled} disabled={busy || !state.connected || !policy.roots.length} onChange={() => void act(bridge => bridge.policy({ enabled: !policy.enabled }))}/></div>
    {!policy.roots.length && <p className="access-help">先在下方添加一个授权目录，再开启本机访问。</p>}
    <ApprovalModePicker value={policy.approvalMode} disabled={busy} enabled={policy.enabled} onChange={approvalMode => void act(bridge => bridge.policy({ approvalMode }))}/>
    <div className="permissions">
      <SettingRow title="读取与搜索" control={<span className="permission-note">授权目录内</span>}>允许浏览目录、读取文件、搜索内容和查找文件。</SettingRow>
      <SettingRow title="修改文件" control={<Toggle label="允许修改文件" checked={policy.capabilities.includes('files.write')} disabled={busy} onChange={() => void act(bridge => bridge.policy({ allowWrite: !policy.capabilities.includes('files.write') }))}/>}>{policy.approvalMode === 'auto' ? '开启后，在授权目录内自动写入和精确编辑，无需逐次确认。' : '每次写入或精确编辑前，都需要你在本机确认。'}</SettingRow>
      <SettingRow title="运行命令" control={<Toggle label="允许运行命令" checked={policy.capabilities.includes('command.run')} disabled={busy} onChange={() => void act(bridge => bridge.policy({ allowCommand: !policy.capabilities.includes('command.run') }))}/>}>{policy.approvalMode === 'auto' ? '开启后自动执行 Bash 或 PowerShell，不再逐次询问。命令拥有当前账户权限。' : '执行前展示完整命令、Shell 和工作目录，由你确认。'}</SettingRow>
    </div>
  </section>
}

/** 管理通过原生对话框选择的目录；Args: state 本机快照, busy 提交状态, act 本机操作入口。 */
export function RootsPanel({ state, busy, act }: { state: DesktopState; busy: boolean; act: Act }) {
  const [pendingRoot, setPendingRoot] = useState<string | null>(null)

  /** 添加授权目录。
   * Args:
   *   无。
   */
  async function addRoot() {
    await act(bridge => bridge.addRoot())
  }

  /** 移除目录前先确认，成功后才清空待确认状态。
   * Args:
   *   root: 待移除目录。
   */
  async function removeRoot(root: string) {
    if (await act(bridge => bridge.removeRoot(root))) setPendingRoot(null)
  }

  return <section className="roots-panel"><div className="section-heading"><div><h3>授权目录</h3><p>文件工具只能访问这里的内容。变更授权会停止旧任务。</p></div><button className="secondary" disabled={busy} onClick={() => void act(bridge => bridge.addRoot())}>添加目录</button></div>
    {state.policy.roots.length ? <ul className="roots">{state.policy.roots.map(root => <li key={root}><DeviceIcon kind="folder"/><span title={root}>{root}</span><button className="text-button" disabled={busy} onClick={() => setPendingRoot(root)} aria-label={`移除目录 ${root}`}>移除</button></li>)}</ul> : <div className="empty-roots"><DeviceIcon kind="folder"/><span>选择一个工作目录，开始授权</span><button className="secondary" disabled={busy} onClick={() => void addRoot()}>添加第一个目录</button></div>}
    {pendingRoot && <div className="root-remove-confirm" role="alertdialog" aria-label="确认移除授权目录"><div><strong>移除这个授权目录？</strong><p title={pendingRoot}>{pendingRoot}</p><small>移除后，使用该目录的排队和运行中任务会停止；需要重新添加才能再次访问。</small></div><div><button className="secondary" disabled={busy} onClick={() => setPendingRoot(null)}>取消</button><button className="danger-button" disabled={busy} onClick={() => void removeRoot(pendingRoot)}>确认移除</button></div></div>}
  </section>
}
