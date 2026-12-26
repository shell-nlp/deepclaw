import { useState } from 'react'
import type { ClientDevice } from '../../hooks/useDevices'
import styles from './Devices.module.css'

const DEVICE_TOOLS = [
  { name: 'read', label: '读取文件', description: '查看指定文件内容。' },
  { name: 'write', label: '写入文件', description: '创建或覆盖指定文件。' },
  { name: 'edit', label: '精确编辑', description: '按唯一文本精确修改文件。' },
  { name: 'shell', label: '运行命令', description: '在本机执行命令。' },
  { name: 'grep', label: '搜索内容', description: '在文件中搜索匹配内容。' },
  { name: 'find', label: '查找文件', description: '按名称或路径查找文件。' },
  { name: 'ls', label: '浏览目录', description: '查看目录中的文件和子目录。' },
] as const

const LEGACY_CAPABILITY_TOOLS: Record<string, readonly string[]> = {
  'files.read': ['read', 'grep', 'find', 'ls'],
  'files.write': ['write', 'edit'],
  'command.run': ['shell'],
}

/** 展示本机授权状态和可用工具；网页不提供开启本机权限的入口。
 *
 * Args:
 *   device: 当前设备及其能力配置。
 *   busy: 是否正在提交设备操作。
 *   onRevoke: 执行解绑并撤销设备凭据的回调。
 */
export function DeviceDetail({ device, busy, onRevoke }: { device: ClientDevice; busy: boolean; onRevoke: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const offline = !device.online
  const configuredTools = new Set(
    device.capabilities.flatMap((capability) => LEGACY_CAPABILITY_TOOLS[capability] ?? [capability]),
  )
  const confirmRevokeAction = <>
    <button className={styles.dangerButton} disabled={busy} onClick={onRevoke}>确认解绑</button>
    <button className={styles.textButton} onClick={() => setConfirming(false)}>取消</button>
  </>
  const topRevokeAction = confirming ? confirmRevokeAction : <button className={styles.dangerButton} disabled={busy} onClick={() => setConfirming(true)}>解绑设备</button>
  const bottomRevokeAction = confirming ? confirmRevokeAction : <button className={styles.textButton} disabled={busy} onClick={() => setConfirming(true)}>解绑设备</button>

  return <section className={styles.detail}>
    <div className={styles.deviceHeading}>
      <div>
        <h2>{device.name}</h2>
        <p>{device.platform === 'win32' ? 'Windows' : device.platform === 'darwin' ? 'macOS' : device.platform}</p>
      </div>
      <div className={styles.deviceHeadingActions}>
        <span className={styles.status} data-enabled={device.enabled}>{device.enabled ? '允许访问' : device.online ? '访问已关闭' : '设备离线'}</span>
        {topRevokeAction}
      </div>
    </div>
    <div className={styles.accessStatement}>
      <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="m16 3 11 4v9c0 7-11 13-11 13S5 23 5 16V7z"/><path d="m11 15 4 4 6-8"/></svg>
      <div>
        <strong>{offline ? '设备当前离线' : device.enabled ? '在你的授权范围内工作' : '本机访问由这台电脑控制'}</strong>
        <p>{offline ? '请启动这台电脑上的 DeepClaw 本机助手并保持运行；网页无法远程开启或恢复设备。' : device.enabled ? '智能体仅能使用以下已配置能力。是否逐次确认，由本机助手的「操作审批」设置决定。' : '请在这台电脑的 DeepClaw 本机助手中打开访问开关。网页无法代为开启。'}</p>
      </div>
    </div>
    <div className={styles.toolsSection}>
      <div className={styles.toolsHeading}>
        <h3>可用工具</h3>
        {offline ? <p>设备离线，以下显示上次上报的工具配置，当前不可调用</p> : !device.enabled && <p>本机访问已关闭，以下已配置工具暂不可调用</p>}
      </div>
      <div className={styles.toolsGrid}>
        {DEVICE_TOOLS.map((tool) => {
          const configured = configuredTools.has(tool.name)
          const status = configured ? (offline ? '已配置，设备离线' : device.enabled ? '已配置，可用' : '已配置，暂不可调用') : '未配置'
          return <div className={styles.toolItem} key={tool.name}>
            <div className={styles.toolInfo}>
              <strong>{tool.label} <code>{tool.name}</code></strong>
              <span>{tool.description}</span>
            </div>
            <span className={styles.toolStatus} data-available={configured && device.enabled}>{status}</span>
          </div>
        })}
      </div>
    </div>
    <div className={styles.rootSection}><h3>授权目录</h3>{device.roots.length ? device.roots.map(root => <p key={root} title={root}>{root}</p>) : <p>尚未选择目录，请在本机助手中添加。</p>}</div>
    <div className={styles.revoke}><span>解绑会撤销设备凭据，并请求停止未完成任务。</span>{bottomRevokeAction}</div>
  </section>
}
