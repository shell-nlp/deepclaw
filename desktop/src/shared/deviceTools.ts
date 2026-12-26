import type { DeviceToolName, Policy } from './protocol'
export type { DeviceToolName } from './protocol'

export const DEVICE_TOOL_NAMES = ['read', 'write', 'edit', 'shell', 'grep', 'find', 'ls'] as const
export const DEVICE_TOOL_PRESETS = {
  light: ['read', 'write', 'edit', 'shell'] as DeviceToolName[],
  full: [...DEVICE_TOOL_NAMES] as DeviceToolName[],
} as const

export const DEVICE_TOOL_DETAILS: Record<DeviceToolName, { name: string; description: string }> = {
  read: { name: '读取文件', description: '读取授权目录中的文件内容，适合查看代码、配置和文档。' },
  write: { name: '写入文件', description: '在授权目录中创建或覆盖文件，适合生成代码和配置。' },
  edit: { name: '精确编辑', description: '按唯一的旧文本和新文本修改文件，适合小范围、可核对的代码变更。' },
  shell: { name: '执行命令', description: '运行 Bash 或 PowerShell 命令，适合构建、测试和开发工具操作。' },
  grep: { name: '搜索内容', description: '在文件中按关键词或正则表达式搜索，适合定位引用和错误。' },
  find: { name: '查找文件', description: '按名称或模式查找文件，适合在大型项目中快速定位目标。' },
  ls: { name: '浏览目录', description: '列出目录结构，帮助模型了解项目布局并选择正确路径。' },
}

/** 根据当前策略计算工具开关，兼容旧的粗粒度能力字段。
 * Args:
 *   policy: 桌面端返回的本机访问策略。
 */
export function enabledDeviceTools(policy: Policy): DeviceToolName[] {
  const capabilities = policy.capabilities as string[]
  const enabled = new Set<DeviceToolName>()
  for (const tool of DEVICE_TOOL_NAMES) if (capabilities.includes(tool)) enabled.add(tool)
  if (capabilities.includes('files.read')) {
    enabled.add('read')
    enabled.add('grep')
    enabled.add('find')
    enabled.add('ls')
  }
  if (capabilities.includes('files.write')) {
    enabled.add('write')
    enabled.add('edit')
  }
  if (capabilities.includes('command.run')) enabled.add('shell')
  return DEVICE_TOOL_NAMES.filter(tool => enabled.has(tool))
}

/** 判断当前工具组合是否等于轻量或全量预设。
 * Args:
 *   tools: 当前启用的工具列表。
 */
export function toolPresetName(tools: DeviceToolName[]): 'light' | 'full' | 'custom' {
  const normalized = DEVICE_TOOL_NAMES.filter(tool => tools.includes(tool))
  if (normalized.length === DEVICE_TOOL_PRESETS.full.length) return 'full'
  if (normalized.length === DEVICE_TOOL_PRESETS.light.length && normalized.every(tool => DEVICE_TOOL_PRESETS.light.includes(tool))) return 'light'
  return 'custom'
}
