import type { DesktopBridge, DesktopState } from '../../shared/protocol'
import { DEVICE_TOOL_DETAILS, DEVICE_TOOL_NAMES, DEVICE_TOOL_PRESETS, type DeviceToolName, enabledDeviceTools, toolPresetName } from '../../shared/deviceTools'
import { Toggle } from './Controls'

type Act = (action: (bridge: DesktopBridge) => Promise<void>) => Promise<boolean>

/** 展示并保存七项本机工具权限，以及轻量和全量预设。
 * Args:
 *   state: 当前桌面端状态。
 *   busy: 是否正在提交其他本机操作。
 *   act: 统一的桥接调用函数。
 */
export function ToolPermissions({ state, busy, act }: { state: DesktopState; busy: boolean; act: Act }) {
  const enabled = enabledDeviceTools(state.policy)
  const enabledSet = new Set(enabled)
  const preset = toolPresetName(enabled)

  /** 提交工具权限数组，后端以工具名数组保存本轮策略。
   * Args:
   *   tools: 需要开启的工具名数组。
   */
  function saveTools(tools: DeviceToolName[]) {
    void act(bridge => bridge.policy({ tools: [...tools] }))
  }

  return <section className="tool-permissions-panel" id="tool-permissions">
    <div className="section-heading"><div><h3>工具权限</h3><p>逐项选择智能体可以使用的本机能力。默认推荐全量，关闭的工具不会被注入到本轮对话。</p></div><span className="tool-preset-current">当前：{preset === 'full' ? '全量' : preset === 'light' ? '轻量' : '自定义'}</span></div>
    <div className="tool-presets" role="group" aria-label="工具权限预设"><button className="secondary" data-active={preset === 'light'} disabled={busy} onClick={() => saveTools(DEVICE_TOOL_PRESETS.light)}>轻量 4 个</button><button className="primary" data-active={preset === 'full'} disabled={busy} onClick={() => saveTools(DEVICE_TOOL_PRESETS.full)}>全量 7 个</button></div>
    <div className="tool-preset-help"><strong>怎么选择？</strong><span>轻量适合日常编码、小项目，模型可选择的工具更简单；全量适合大代码库、需要稳定搜索 / 查找 / 目录浏览的场景，也能让只读权限边界更清晰。默认推荐全量。</span></div>
    <div className="tool-list">{DEVICE_TOOL_NAMES.map(tool => { const detail = DEVICE_TOOL_DETAILS[tool]; const checked = enabledSet.has(tool); return <div className="tool-row" key={tool}><div className="tool-copy"><strong>{detail.name}</strong><code>{`device_${tool}`}</code><p>{detail.description}</p></div><Toggle label={`启用${detail.name}`} checked={checked} disabled={busy} onChange={() => saveTools(checked ? enabled.filter(item => item !== tool) : [...enabled, tool])}/></div> })}</div>
  </section>
}
