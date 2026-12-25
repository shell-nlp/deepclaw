'use client'

import type { DeviceInstallerState } from '../../hooks/useDeviceInstaller'
import { getApiUrl } from '../../utils'
import styles from './Devices.module.css'

/** 展示真实下载链接、平台信息与发布异常；Args: installer 发布状态, onRetry 重新查询, compact 是否使用页头紧凑按钮文案。 */
export function DeviceDownload({ installer, onRetry, compact = false }: { installer: DeviceInstallerState; onRetry: () => void; compact?: boolean }) {
  const state = installer.status === 'available' ? installer : null
  const available = state !== null
  const windowsSize = state?.sizeBytes ?? 0
  const linuxSize = state?.linuxAvailable === true ? (state.linuxSizeBytes ?? 0) : 0
  const windowsAvailable = windowsSize > 0
  const linuxAvailable = linuxSize > 0
  const sizes = [
    windowsAvailable ? `Windows x64 · ${(windowsSize / 1024 / 1024).toFixed(1)} MB` : '',
    linuxAvailable ? `Linux x64 · ${(linuxSize / 1024 / 1024).toFixed(1)} MB` : '',
  ].filter(Boolean).join(' · ')
  const windowsLabel = compact ? 'Windows' : '下载 Windows 本机助手'
  const linuxLabel = compact ? 'Linux' : '下载 Linux 本机助手'
  return <div className={styles.download}>
    {windowsAvailable && <a className={styles.downloadButton} href={getApiUrl('/api/devices/installer/windows-x64')} download="DeepClaw-Setup-x64.exe"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M10 2v10m-4-4 4 4 4-4M3 12v5h14v-5"/></svg>{windowsLabel}</a>}
    {linuxAvailable && <a className={styles.downloadButton} href={getApiUrl('/api/devices/installer/linux-x64')} download="DeepClaw-linux-x64.AppImage"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M10 2v10m-4-4 4 4 4-4M3 12v5h14v-5"/></svg>{linuxLabel}</a>}
    {!available && <button className={styles.downloadButton} disabled>{installer.status === 'loading' ? '正在获取安装包…' : '安装包暂不可用'}</button>}
    <small role="status">{available ? sizes : installer.status === 'loading' ? '正在检查此服务器的发布状态' : installer.status === 'unavailable' ? '此服务器尚未发布安装包，请联系管理员。' : '无法获取安装包，请检查网络后重试。'}</small>
    {(installer.status === 'unavailable' || installer.status === 'error') && <button className={styles.textButton} onClick={onRetry}>重新检查</button>}
  </div>
}
