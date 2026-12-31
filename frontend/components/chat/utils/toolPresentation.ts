import type { AssistantMessageItem, ToolData } from './types'

export type ToolCategory =
  | 'read'
  | 'search'
  | 'list'
  | 'command'
  | 'file_change'
  | 'web_search'
  | 'mcp'
  | 'subagent'
  | 'plan'
  | 'knowledge'
  | 'chart'
  | 'other'

export type ToolIconName =
  | 'read'
  | 'search'
  | 'folder'
  | 'terminal'
  | 'pencil'
  | 'globe'
  | 'plug'
  | 'bot'
  | 'list'
  | 'book'
  | 'chart'
  | 'file'
  | 'wrench'

export type ToolResultKind =
  | 'command'
  | 'diff'
  | 'chart'
  | 'file_read'
  | 'file_write'
  | 'file_search'
  | 'file_list'
  | 'knowledge'
  | 'web_search'
  | 'mcp'
  | 'subagent'
  | 'plan'
  | 'text'
  | 'empty'

export type ToolDisplayStatus =
  | 'preparing'
  | 'awaiting_approval'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'cancelled'
  | 'rejected'

export type ToolTone = 'neutral' | 'active' | 'success' | 'warning' | 'danger'

export interface ToolStatusInfo {
  status: ToolDisplayStatus
  label: string
  tone: ToolTone
  spinning: boolean
}

export interface ToolResultInfo {
  kind: ToolResultKind
  summary: string | null
  chart_url: string | null
  diff_text: string | null
  parsed: Record<string, unknown> | null
  output: string
  has_output: boolean
  truncated: boolean
}

export interface ToolPresentation {
  category: ToolCategory
  icon: ToolIconName
  label: string
  target: string
  title: string
  status: ToolStatusInfo
  result: ToolResultInfo
}

export interface ToolRunSummary {
  label: string
  live: boolean
  tone: ToolTone
  has_attention: boolean
  failure_count: number
  attention_count: number
}

export type ProcessGroup =
  | { id: string; kind: 'reasoning'; reasoning_block_id: string }
  | { id: string; kind: 'tool_run'; tools: ToolData[] }

/**
 * 将字符串截断到指定长度，避免过程卡片标题无限拉长。
 *
 * Args:
 *   value: 原始字符串。
 *   max_length: 最大保留字符数。
 */
function clip_text(value: string, max_length = 88): string {
  const normalized = value.replace(/\s+/g, ' ').trim()
  if (normalized.length <= max_length) return normalized
  return `${normalized.slice(0, Math.max(0, max_length - 1))}…`
}

/**
 * 将未知对象收敛为普通记录。
 *
 * Args:
 *   value: 待检查的未知值。
 */
function as_record(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  return value as Record<string, unknown>
}

/**
 * 获取当前工具调用的原始名称。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
function get_tool_name(tool_data: ToolData): string {
  return tool_data.toolCall?.name || 'tool'
}

/**
 * 解析 MCP 工具的 server 和 tool 身份。
 *
 * Args:
 *   tool_name: 工具原始名称。
 */
export function parse_mcp_identity(tool_name: string): { server: string; tool: string } | null {
  const parts = tool_name.trim().split('__')
  if (parts.length < 3 || parts[0] !== 'mcp' || !parts[1] || !parts[2]) return null
  return { server: parts[1], tool: parts.slice(2).join('__') }
}

/**
 * 将数字格式化为紧凑的字节显示文本。
 *
 * Args:
 *   value: 文件大小，单位字节。
 */
function format_bytes(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return null
  if (value < 1024) return `${Math.round(value)} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

/**
 * 读取工具最后一个真正的执行结果，忽略审批决定文本。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
function get_tool_output(tool_data: ToolData): string {
  const outputs = tool_data.toolOutput ?? []
  for (let index = outputs.length - 1; index >= 0; index -= 1) {
    const output = outputs[index]
    if (output.kind === 'decision') continue
    if (typeof output.content === 'string' && output.content.trim()) return output.content
  }
  return ''
}

/**
 * 尝试解析工具输出的 JSON 对象或数组。
 *
 * Args:
 *   output: 工具输出文本。
 */
function try_parse_output_json(output: string): unknown {
  const trimmed = output.trim()
  if (!trimmed || trimmed.length > 2_000_000) return null
  if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return null
  try {
    return JSON.parse(trimmed) as unknown
  } catch {
    return null
  }
}

/**
 * 从图表工具输出中提取 Markdown 图片地址。
 *
 * Args:
 *   output: 工具输出文本。
 */
function extract_chart_url(output: string): string | null {
  const match = /!\[[^\]]*\]\(\s*<?([^\s)>]+)>?\s*\)/.exec(output)
  const url = match?.[1]?.trim()
  if (!url) return null
  if (!/^(?:https?:\/\/|\/api\/charts\/|\/charts\/)/i.test(url)) return null
  return url
}

/**
 * 判断输出是否包含可渲染的 diff 文本。
 *
 * Args:
 *   output: 工具输出文本。
 */
function looks_like_diff(output: string): boolean {
  return output.includes('diff --git')
    || /^@@\s/m.test(output)
    || (/^\-\-\-\s/m.test(output) && /^\+\+\+\s/m.test(output))
}

/**
 * 根据工具类型和输出内容生成结果摘要。
 *
 * Args:
 *   tool_name: 工具原始名称。
 *   tool_data: 当前工具调用数据。
 *   output: 工具输出文本。
 */
function build_result_info(tool_name: string, tool_data: ToolData, output: string): ToolResultInfo {
  const base: ToolResultInfo = {
    kind: 'empty',
    summary: null,
    chart_url: null,
    diff_text: null,
    parsed: null,
    output,
    has_output: Boolean(output.trim()),
    truncated: false,
  }
  if (!output.trim()) return base

  const chart_url = extract_chart_url(output)
  if (tool_name === 'generate_chart' || chart_url) {
    return {
      ...base,
      kind: 'chart',
      summary: chart_url ? '已生成图表' : '图表工具未返回图片地址',
      chart_url,
    }
  }

  if (looks_like_diff(output)) {
    return {
      ...base,
      kind: 'diff',
      summary: '文件变更',
      diff_text: output,
    }
  }

  const parsed_value = try_parse_output_json(output)
  const parsed_object = as_record(parsed_value)
  const parsed = parsed_object ?? null
  if (parsed_object) {
    const matches = Array.isArray(parsed_object.matches) ? parsed_object.matches : null
    if (matches) {
      const suffix = parsed_object.search_complete === false ? '+' : ''
      return { ...base, kind: 'file_search', summary: `${matches.length}${suffix} 处匹配`, parsed }
    }
    const results = Array.isArray(parsed_object.results) ? parsed_object.results : null
    if (results) {
      return { ...base, kind: 'web_search', summary: `${results.length} 条搜索结果`, parsed }
    }
    const files = Array.isArray(parsed_object.files) ? parsed_object.files : null
    if (files) {
      return { ...base, kind: 'file_list', summary: `${files.length} 个文件`, parsed }
    }
    const items = Array.isArray(parsed_object.items) ? parsed_object.items : null
    if (items && tool_name === 'list_background_tasks') {
      return { ...base, kind: 'subagent', summary: `${items.length} 个后台任务`, parsed }
    }
    const sheets = Array.isArray(parsed_object.sheets) ? parsed_object.sheets : null
    if (sheets && tool_name === 'read_chat_file') {
      return { ...base, kind: 'file_read', summary: `${sheets.length} 个工作表`, parsed }
    }
    const name_value = typeof parsed_object.name === 'string' ? parsed_object.name : ''
    const size_value = typeof parsed_object.size === 'number' || typeof parsed_object.size === 'string'
      ? format_bytes(Number(parsed_object.size))
      : null
    const has_download = typeof parsed_object.download_url === 'string'
    if (name_value && (has_download || tool_name === 'write_chat_file')) {
      return {
        ...base,
        kind: 'file_write',
        summary: [name_value, size_value].filter(Boolean).join(' · ') || name_value,
        parsed,
      }
    }
    if (typeof parsed_object.total_lines === 'number') {
      const next_line = typeof parsed_object.next_start_line === 'number'
        ? ` · 可继续读取第 ${parsed_object.next_start_line} 行`
        : ''
      return {
        ...base,
        kind: 'file_read',
        summary: `共 ${parsed_object.total_lines} 行${next_line}`,
        parsed,
      }
    }
    if (typeof parsed_object.status === 'string' && parsed_object.status === 'started') {
      const title = typeof parsed_object.title === 'string' ? parsed_object.title : parsed_object.task_id
      return {
        ...base,
        kind: 'subagent',
        summary: title ? `已启动 · ${clip_text(String(title), 56)}` : '后台任务已启动',
        parsed,
      }
    }
    if (typeof parsed_object.task_id === 'string' && typeof parsed_object.status === 'string') {
      const status_labels: Record<string, string> = {
        pending: '排队中',
        running: '运行中',
        waiting: '等待输入',
        success: '已完成',
        completed: '已完成',
        error: '失败',
        failed: '失败',
        cancelled: '已取消',
        interrupted: '已中断',
      }
      return {
        ...base,
        kind: 'subagent',
        summary: status_labels[parsed_object.status] ?? parsed_object.status,
        parsed,
      }
    }
  }

  if (tool_name.startsWith('mcp__')) {
    if (Array.isArray(parsed_value)) {
      return { ...base, kind: 'mcp', summary: `${parsed_value.length} 项结果`, parsed: null }
    }
    if (parsed_object) {
      return { ...base, kind: 'mcp', summary: `返回 ${Object.keys(parsed_object).length} 个字段`, parsed }
    }
  }
  if (tool_name === 'retrieve_context') {
    const hit_count = (output.match(/(?:^|\n)\s*文档\s*\d+\s*[:：]/g) ?? []).length
    if (hit_count > 0) {
      return { ...base, kind: 'knowledge', summary: `${hit_count} 条相关内容`, parsed }
    }
    if (output.includes('未选择知识库')) {
      return { ...base, kind: 'knowledge', summary: '未选择知识库', parsed }
    }
    return { ...base, kind: 'knowledge', summary: '未命中相关内容', parsed }
  }

  if (tool_name === 'tavily_search') {
    if (Array.isArray(parsed_value)) {
      return { ...base, kind: 'web_search', summary: `${parsed_value.length} 条搜索结果`, parsed: null }
    }
  }

  if (tool_name.startsWith('mcp__')) {
    return { ...base, kind: 'mcp', summary: clip_text(output.split('\n')[0] ?? output, 72), parsed }
  }

  const fallback_summary = parsed_object
    ? Object.keys(parsed_object).length > 0
      ? `返回 ${Object.keys(parsed_object).length} 个字段`
      : null
    : Array.isArray(parsed_value)
      ? `${parsed_value.length} 项结果`
      : null
  return {
    ...base,
    kind: tool_name === 'bash' || tool_name === 'exec' ? 'command' : 'text',
    summary: fallback_summary ?? clip_text(output.split('\n')[0] ?? output, 72),
    parsed,
  }
}

/**
 * 判断工具是否已有真实执行结果。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
function has_tool_result(tool_data: ToolData): boolean {
  return Boolean(tool_data.toolOutput?.some((output) => output.kind !== 'decision'))
}

/**
 * 判断工具输出文本是否表达了明确的执行失败。
 *
 * Args:
 *   output: 工具输出文本。
 */
function looks_like_error_output(output: string): boolean {
  const trimmed = output.trim()
  return trimmed.startsWith('错误:')
    || trimmed.startsWith('错误：')
    || /^error[:：]/i.test(trimmed)
    || /执行失败[:：]/.test(trimmed)
}

/**
 * 根据工具生命周期字段推导稳定的展示状态。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
export function get_tool_status(tool_data: ToolData): ToolStatusInfo {
  const approval_status = tool_data.approvalStatus
  const has_result = has_tool_result(tool_data)
  const output = get_tool_output(tool_data)
  const explicit_status = tool_data.status
  if (explicit_status === 'failed') {
    return { status: 'failed', label: '失败', tone: 'danger', spinning: false }
  }
  if (explicit_status === 'cancelled') {
    return { status: 'cancelled', label: '已取消', tone: 'neutral', spinning: false }
  }
  if (approval_status === 'rejected') {
    return { status: 'rejected', label: '已拒绝', tone: 'danger', spinning: false }
  }
  if (approval_status === 'pending') {
    return { status: 'awaiting_approval', label: '等待审批', tone: 'warning', spinning: false }
  }
  if (explicit_status === 'succeeded' || has_result) {
    if (!explicit_status && looks_like_error_output(output)) {
      return { status: 'failed', label: '失败', tone: 'danger', spinning: false }
    }
    return { status: 'succeeded', label: '已完成', tone: 'success', spinning: false }
  }
  if (approval_status === 'approved' || approval_status === 'edited') {
    if (tool_data.startedAt !== undefined) {
      return { status: 'running', label: '执行中', tone: 'active', spinning: true }
    }
    return { status: 'preparing', label: '已批准，等待执行', tone: 'active', spinning: false }
  }
  if (tool_data.progress || tool_data.startedAt !== undefined || explicit_status === 'running') {
    return { status: 'running', label: '执行中', tone: 'active', spinning: true }
  }
  return { status: 'preparing', label: '准备中', tone: 'neutral', spinning: false }
}

/**
 * 将工具归入稳定的语义类别。
 *
 * Args:
 *   tool_name: 工具原始名称。
 *   args: 工具参数。
 */
function classify_tool(tool_name: string, args: Record<string, unknown>): {
  category: ToolCategory
  icon: ToolIconName
  label: string
  group_key: string
} {
  const name = tool_name.trim()
  const lower = name.toLowerCase()
  if (lower === 'retrieve_context') {
    return { category: 'knowledge', icon: 'book', label: '检索知识库', group_key: 'knowledge' }
  }
  if (lower === 'generate_chart') {
    return { category: 'chart', icon: 'chart', label: '生成图表', group_key: 'chart' }
  }
  if (lower === 'read_chat_file') {
    return { category: 'read', icon: 'file', label: '读取聊天文件', group_key: 'read' }
  }
  if (lower === 'list_chat_files') {
    return { category: 'list', icon: 'folder', label: '列出聊天文件', group_key: 'list' }
  }
  if (lower === 'grep_chat_file') {
    return { category: 'search', icon: 'search', label: '搜索聊天文件', group_key: 'search' }
  }
  if (lower === 'write_chat_file') {
    return { category: 'file_change', icon: 'file', label: '生成聊天文件', group_key: 'file_create' }
  }
  if (lower === 'check_background_task') {
    return { category: 'subagent', icon: 'list', label: '查询后台任务', group_key: 'background_task' }
  }
  if (lower === 'list_background_tasks') {
    return { category: 'subagent', icon: 'list', label: '列出后台任务', group_key: 'background_task' }
  }
  if (lower === 'cancel_background_task') {
    return { category: 'subagent', icon: 'list', label: '取消后台任务', group_key: 'background_task' }
  }
  if (lower === 'task' || lower.includes('start_async_task') || lower === 'subagent' || lower.includes('invoke_subagent')) {
    return { category: 'subagent', icon: 'bot', label: '子智能体', group_key: 'subagent' }
  }
  if (['todowrite', 'update_plan', 'update_steps'].includes(lower)) {
    return { category: 'plan', icon: 'list', label: '更新计划', group_key: 'plan' }
  }
  if (lower.startsWith('mcp__') || (typeof args.server === 'string' && typeof args.tool === 'string')) {
    return { category: 'mcp', icon: 'plug', label: '调用 MCP', group_key: 'mcp' }
  }
  if (['bash', 'exec', 'shell', 'terminal', 'run_command', 'command', 'local_shell'].includes(lower)
    || 'command' in args || 'cmd' in args) {
    return { category: 'command', icon: 'terminal', label: '运行命令', group_key: 'command' }
  }
  if (['edit', 'write', 'write_file', 'apply_patch', 'create_file', 'delete_file', 'move_file', 'replace_file'].includes(lower)) {
    return { category: 'file_change', icon: 'pencil', label: '修改文件', group_key: 'file_change' }
  }
  if (['read', 'read_file', 'view_file'].includes(lower)) {
    return { category: 'read', icon: 'read', label: '读取文件', group_key: 'read' }
  }
  if (['grep', 'glob', 'grep_search', 'search', 'find_by_name'].includes(lower)) {
    return { category: 'search', icon: 'search', label: '搜索内容', group_key: 'search' }
  }
  if (['list', 'list_dir', 'list_files'].includes(lower)) {
    return { category: 'list', icon: 'folder', label: '查看目录', group_key: 'list' }
  }
  if (['webfetch', 'web_fetch', 'web_search', 'websearch', 'search_web', 'tavily_search', 'read_url_content'].includes(lower)) {
    return { category: 'web_search', icon: 'globe', label: '联网搜索', group_key: 'web_search' }
  }
  return { category: 'other', icon: 'wrench', label: name, group_key: 'other' }
}

/**
 * 从工具参数中提取最适合放到标题行的一段目标文本。
 *
 * Args:
 *   tool_name: 工具原始名称。
 *   args: 工具参数。
 *   result: 工具结果摘要。
 */
function build_target(tool_name: string, args: Record<string, unknown>, result: ToolResultInfo): string {
  const parsed = result.parsed
  if (parsed) {
    for (const key of ['title', 'name', 'task_id']) {
      const value = parsed[key]
      if (typeof value === 'string' && value.trim()) return clip_text(value)
    }
  }
  const ordered_keys = tool_name === 'task'
    ? ['description', 'title', 'prompt', 'subagent_type']
    : ['command', 'cmd', 'file_name', 'name', 'path', 'file_path', 'pattern', 'query', 'url', 'description', 'task_id', 'file_id']
  for (const key of ordered_keys) {
    const value = args[key]
    if (typeof value === 'string' && value.trim()) return clip_text(value)
  }
  if (result.summary) return result.summary
  return ''
}

/**
 * 生成工具卡片需要的完整展示信息。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
export function get_tool_presentation(tool_data: ToolData): ToolPresentation {
  const tool_name = get_tool_name(tool_data)
  const args = tool_data.toolCall?.args && typeof tool_data.toolCall.args === 'object'
    ? tool_data.toolCall.args
    : {}
  const classified = classify_tool(tool_name, args)
  const output = get_tool_output(tool_data)
  const result = build_result_info(tool_name, tool_data, output)
  const mcp_identity = parse_mcp_identity(tool_name)
  let display_label = tool_data.toolCall?.tool_display_name || classified.label
  if (mcp_identity && !tool_data.toolCall?.tool_display_name) {
    display_label = `MCP · ${mcp_identity.server} / ${mcp_identity.tool}`
  }
  if (tool_name === 'task' && !tool_data.toolCall?.tool_display_name) {
    const mode = typeof args.execution_mode === 'string' ? args.execution_mode.toLowerCase() : ''
    display_label = mode === 'sync' ? '子智能体' : '异步子智能体'
  }
  const target = build_target(tool_name, args, result)
  const status = get_tool_status(tool_data)
  return {
    category: classified.category,
    icon: classified.icon,
    label: display_label,
    target,
    title: [display_label, target].filter(Boolean).join(' · '),
    status,
    result,
  }
}

/**
 * 生成过程区当前活动文案，不再在组件内硬编码具体工具名。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
export function get_tool_activity_label(tool_data: ToolData): string {
  const presentation = get_tool_presentation(tool_data)
  const status = presentation.status
  if (status.status === 'awaiting_approval') return '等待审批'
  if (status.status === 'rejected') return '工具已拒绝'
  if (status.status === 'failed') return `${presentation.label}失败`
  if (status.status === 'cancelled') return `${presentation.label}已取消`
  if (status.status === 'succeeded') {
    return presentation.category === 'other'
      ? `${presentation.label}已返回`
      : `${presentation.label}已返回`
  }
  if (status.status === 'preparing') {
    return status.label === '准备中' ? '正在准备工具参数' : status.label
  }
  if (presentation.category === 'other') return `正在执行 ${presentation.label}`
  return `正在${presentation.label}`
}

/**
 * 将工具类别转换成一组工具有声有色的摘要短语。
 *
 * Args:
 *   group_key: 工具归组键。
 *   count: 当前组中该键的数量。
 *   live: 是否正在执行。
 */
function phrase_for_group(group_key: string, count: number, live: boolean): string {
  if (group_key === 'read') return `${live ? '正在读取' : '读取'} ${count} 个文件`
  if (group_key === 'search') return `${live ? '正在搜索' : '搜索'} ${count} 次`
  if (group_key === 'list') return `${live ? '正在列出' : '列出'} ${count} 次`
  if (group_key === 'command') return `${live ? '正在运行' : '运行'} ${count} 条命令`
  if (group_key === 'file_change') return `${live ? '正在修改' : '修改'} ${count} 个文件`
  if (group_key === 'file_create') return `${live ? '正在生成' : '生成'} ${count} 个文件`
  if (group_key === 'web_search') return `${live ? '正在联网搜索' : '联网搜索'} ${count} 次`
  if (group_key === 'mcp') return `${live ? '正在调用' : '调用'} ${count} 次 MCP`
  if (group_key === 'subagent') return `${live ? '正在运行' : '运行'} ${count} 个子智能体`
  if (group_key === 'background_task') return `${live ? '正在处理' : '处理'} ${count} 个后台任务`
  if (group_key === 'plan') return `${live ? '正在更新' : '更新'} ${count} 次计划`
  if (group_key === 'knowledge') return `${live ? '正在检索' : '检索'} ${count} 次知识库`
  if (group_key === 'chart') return `${live ? '正在生成' : '生成'} ${count} 个图表`
  return `${live ? '正在调用' : '调用'} ${count} 个工具`
}

/**
 * 为连续工具调用生成折叠组的摘要。
 *
 * Args:
 *   tools: 当前连续工具调用列表。
 *   is_processing: 当前助手消息是否仍在处理中。
 */
export function summarize_tool_run(tools: ToolData[], is_processing: boolean): ToolRunSummary {
  if (tools.length === 0) {
    return {
      label: '',
      live: false,
      tone: 'neutral',
      has_attention: false,
      failure_count: 0,
      attention_count: 0,
    }
  }
  const presentations = tools.map((tool) => get_tool_presentation(tool))
  const statuses = presentations.map((presentation) => presentation.status.status)
  const failure_count = statuses.filter((status) => status === 'failed' || status === 'rejected').length
  const attention_count = statuses.filter((status) => (
    status === 'failed' || status === 'rejected' || status === 'awaiting_approval' || status === 'cancelled'
  )).length
  const has_running = statuses.some((status) => status === 'running' || status === 'preparing')
  const has_attention = attention_count > 0 || has_running
  let tone: ToolTone = 'neutral'
  if (failure_count > 0) tone = 'danger'
  else if (statuses.some((status) => status === 'awaiting_approval' || status === 'cancelled')) tone = 'warning'
  else if (has_running) tone = 'active'
  else if (statuses.every((status) => status === 'succeeded')) tone = 'success'

  if (tools.length === 1) {
    const presentation = presentations[0]
    const live = is_processing && (presentation.status.status === 'running' || presentation.status.status === 'preparing')
    return {
      label: live ? get_tool_activity_label(tools[0]) : presentation.title,
      live,
      tone,
      has_attention: has_attention || has_running,
      failure_count,
      attention_count,
    }
  }

  const grouped = new Map<string, { count: number; live: boolean }>()
  tools.forEach((tool, index) => {
    const presentation = presentations[index]
    const classified = classify_tool(get_tool_name(tool), tool.toolCall?.args ?? {})
    const key = classified.group_key
    const current = grouped.get(key) ?? { count: 0, live: false }
    current.count += 1
    current.live ||= presentation.status.status === 'running' || presentation.status.status === 'preparing'
    grouped.set(key, current)
  })

  const clauses = [...grouped.entries()].map(([key, value]) =>
    phrase_for_group(key, value.count, value.live && is_processing)
  )
  return {
    label: clauses.join('，'),
    live: is_processing && has_running,
    tone,
    has_attention: has_attention || has_running,
    failure_count,
    attention_count,
  }
}

/**
 * 按照 messageItems 顺序将连续工具调用聚合为过程组。
 *
 * Args:
 *   items: 已排序的助手过程展示项。
 *   tool_map: 按 toolCallId 索引的工具数据表。
 */
export function build_process_groups(
  items: AssistantMessageItem[],
  tool_map: Map<string, ToolData>,
): ProcessGroup[] {
  const groups: ProcessGroup[] = []
  let current_tools: ToolData[] = []
  let current_run_id = ''
  const flush_tools = () => {
    if (current_tools.length === 0) return
    groups.push({ id: current_run_id, kind: 'tool_run', tools: current_tools })
    current_tools = []
    current_run_id = ''
  }
  for (const item of items) {
    if (item.type === 'reasoning') {
      flush_tools()
      groups.push({ id: item.id, kind: 'reasoning', reasoning_block_id: item.reasoningBlockId })
      continue
    }
    if (item.type !== 'tool') {
      flush_tools()
      continue
    }
    const tool = tool_map.get(item.toolCallId)
    if (!tool) {
      flush_tools()
      continue
    }
    if (current_tools.length === 0) current_run_id = `tool_run_${item.id}`
    current_tools.push(tool)
  }
  flush_tools()
  return groups
}

/**
 * 判断某个工具是否应该默认展开详情。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 */
export function should_expand_tool(tool_data: ToolData): boolean {
  const presentation = get_tool_presentation(tool_data)
  const status = presentation.status.status
  if (status === 'failed' || status === 'rejected' || status === 'awaiting_approval') return true
  if (presentation.category === 'command' || presentation.category === 'file_change' || presentation.category === 'chart') {
    return true
  }
  return false
}

/**
 * 判断一个工具运行组是否应该默认展开。
 *
 * Args:
 *   tools: 当前连续工具调用列表。
 */
export function should_expand_tool_run(tools: ToolData[]): boolean {
  return tools.some((tool) => should_expand_tool(tool))
}