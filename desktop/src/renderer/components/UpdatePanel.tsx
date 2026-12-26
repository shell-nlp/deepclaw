import { useEffect, useState } from 'react'
import type { DesktopUpdateState } from '../../shared/protocol'
import './UpdatePanel.css'

/** 展示版本检查、分步下载、安装确认和下载进度。
 * Args:
 *   无。
 */
export function UpdatePanel() {
  const [state, setState] = useState<DesktopUpdateState | null>(null)
  const [error, setError] = useState('')
  const bridge = window.deepclaw
  useEffect(() => {
    if (!bridge?.updateState || !bridge.subscribeUpdate) return
    let active = true
    bridge.updateState().then(value => { if (active) setState(value) }).catch(() => { if (active) setError('版本信息加载失败，请重新打开助手。') })
    const unsubscribe = bridge.subscribeUpdate(value => { if (active) { setState(value); setError('') } })
    return () => { active = false; unsubscribe() }
  }, [bridge])

  /** 调用固定更新操作，错误保留在更新面板。
   * Args:
   *   action: 检查、下载或安装。
   */
  async function act(action: 'check' | 'download' | 'install') {
    if (!bridge) return
    setError('')
    try {
      if (action === 'check') await bridge.checkUpdate()
      else if (action === 'download') await bridge.downloadUpdate()
      else await bridge.installUpdate()
    } catch {
      setError(action === 'check' ? '检查更新失败，请确认更新服务可访问后重试。' : action === 'download' ? '更新下载失败，已下载内容不会安装，请重新检查后重试。' : '安装未能启动，请重新打开助手并在确认下载完成后重试。')
    }
  }

  if (!state && !error) return null
  const busy = !!state && ['checking', 'downloading', 'installing'].includes(state.status)
  const ready = state?.status === 'ready'
  const available = state?.status === 'available'
  const phase = state?.status === 'checking' ? '正在连接更新服务' : state?.status === 'downloading' ? '正在下载并校验' : ready ? '等待安装确认' : state?.status === 'installing' ? '正在安装' : available ? '发现新版本' : ''
  return <section className="update-panel" data-available={available || ready} aria-label="助手版本更新">
    <div className="update-heading"><div><h3>{state?.latestVersion && available ? `新版本 ${state.latestVersion} 已发布` : state?.latestVersion && ready ? `新版本 ${state.latestVersion} 已下载` : '助手更新'}</h3><p role="status">{error || state?.message}</p></div><span className="update-version">{phase && <small>{phase}</small>}{state ? `当前版本 ${state.currentVersion}` : ''}</span></div>
    {state?.status === 'downloading' && <div className="update-progress"><progress max="100" value={state.percent || 0} aria-label="安装包下载进度"/><span>{state.percent || 0}%</span></div>}
    <div className="update-actions">
      <span>{available ? '点击后只下载更新，下载完成再由你确认安装。' : ready ? '下载和校验已完成，点击后自动关闭助手并安装。' : '每分钟检查一次；未经点击，不下载、不安装。'}</span>
      {available ? <button className="primary" onClick={() => void act('download')}>下载更新</button>
        : ready ? <><span className="update-install-warning">点击后会关闭助手并自动安装。</span><button className="primary" disabled={busy} onClick={() => void act('install')}>安装并重启</button></>
        : <button className="secondary" disabled={!!busy || state?.status === 'unsupported'} onClick={() => void act('check')}>{state?.status === 'checking' ? '检查中…' : state?.status === 'downloading' ? '正在下载…' : state?.status === 'installing' ? '正在安装…' : '检查更新'}</button>}
    </div>
  </section>
}
