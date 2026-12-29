'use client'

import { marked, type Renderer } from 'marked'

import {
  DEFAULT_CHANNEL_PAGE,
  DEFAULT_KNOWLEDGE_PAGE,
} from './constants.ts'
import type {
  ChannelManagementPage,
  InterruptData,
  KnowledgePage,
  McpServerSummary,
  ToolData,
  ViewMode,
} from './types.ts'

export function getApiBaseUrl(): string {
  if (typeof window === 'undefined') return ''
  return window.location.origin
}

export function getApiUrl(path: string): string {
  return `${getApiBaseUrl()}${path}`
}

export function normalizeKnowledgePage(value?: string): KnowledgePage {
  switch (value) {
    case 'library-detail':
    case 'files':
    case 'document-detail':
    case 'users':
    case 'roles':
      return value
    default:
      return 'libraries'
  }
}

export function getRouteHash(
  viewMode: ViewMode,
  knowledgePage: KnowledgePage = DEFAULT_KNOWLEDGE_PAGE,
  channelPage: ChannelManagementPage = DEFAULT_CHANNEL_PAGE
): string {
  if (viewMode === 'chat') return '#/chat'
  if (viewMode === 'mcp') return '#/mcp'
  if (viewMode === 'agent-config') return '#/agent-config'
  if (viewMode === 'skills') return '#/skills'
  if (viewMode === 'devices') return '#/devices'
  if (viewMode === 'schedules') return '#/schedules'
  if (viewMode === 'models') return '#/models'
  if (viewMode === 'channels') return `#/channels/${channelPage}`
  if (viewMode === 'usage-overview') return '#/usage-overview'
  if (viewMode === 'chat-feedback') return '#/chat-feedback'
  if (viewMode === 'system-logs') return '#/system-logs'
  if (viewMode === 'sso-settings') return '#/sso-settings'
  return `#/knowledge/${knowledgePage}`
}

export function parseRouteHash(hash: string): {
  viewMode: ViewMode
  knowledgePage: KnowledgePage
  channelPage: ChannelManagementPage
} {
  const normalized = hash.replace(/^#/, '').replace(/^\/+/, '')
  const parts = normalized.split('/').filter(Boolean)

  if (parts[0] === 'agent-config') {
    return {
      viewMode: 'agent-config',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'models') {
    return { viewMode: 'models', knowledgePage: DEFAULT_KNOWLEDGE_PAGE, channelPage: DEFAULT_CHANNEL_PAGE }
  }

  if (parts[0] === 'devices') {
    return { viewMode: 'devices', knowledgePage: DEFAULT_KNOWLEDGE_PAGE, channelPage: DEFAULT_CHANNEL_PAGE }
  }
  if (parts[0] === 'schedules') {
    return { viewMode: 'schedules', knowledgePage: DEFAULT_KNOWLEDGE_PAGE, channelPage: DEFAULT_CHANNEL_PAGE }
  }

  if (parts[0] === 'mcp') {
    return {
      viewMode: 'mcp',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'skills') {
    return {
      viewMode: 'skills',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'channels') {
    return {
      viewMode: 'channels',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage:
        parts[1] === 'feishu' || parts[1] === 'wecom'
          ? parts[1]
          : DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'usage-overview') {
    return {
      viewMode: 'usage-overview',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'chat-feedback') {
    return {
      viewMode: 'chat-feedback',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'system-logs') {
    return {
      viewMode: 'system-logs',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'sso-settings') {
    return {
      viewMode: 'sso-settings',
      knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  if (parts[0] === 'knowledge') {
    return {
      viewMode: 'knowledge',
      knowledgePage: normalizeKnowledgePage(parts[1]),
      channelPage: DEFAULT_CHANNEL_PAGE,
    }
  }

  return {
    viewMode: 'chat',
    knowledgePage: DEFAULT_KNOWLEDGE_PAGE,
    channelPage: DEFAULT_CHANNEL_PAGE,
  }
}

export function generateSessionId(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

export function generateMessageId(): string {
  return `msg_${Date.now()}_${Math.random().toString(36).slice(2, 9)}`
}

export function createClearedChatState(): {
  sessionId: string
  showInterrupt: false
  interruptData: InterruptData | null
} {
  return {
    sessionId: generateSessionId(),
    showInterrupt: false,
    interruptData: null,
  }
}

export function formatDateTime(value: string): string {
  try {
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(value))
  } catch {
    return value
  }
}

export function getPageTotal(total: number, pageSize: number): number {
  return Math.max(1, Math.ceil(total / pageSize))
}

export async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    let message = `HTTP ${response.status}`
    try {
      const payload = await response.json()
      if (payload?.detail) {
        message = Array.isArray(payload.detail)
          ? payload.detail
              .map((item: { msg?: string } | null) => (item?.msg || String(item)).replace(/^Value error,\s*/, ''))
              .join('；')
          : String(payload.detail).replace(/^Value error,\s*/, '')
      }
    } catch {
      // ignore parse error
    }
    const error = new Error(message)
    ;(error as Error & { status?: number }).status = response.status
    throw error
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function getToolIcon(toolName: string): string {
  const iconMap: Record<string, string> = {
    search: 'S',
    calculator: 'M',
    calc: 'M',
    math: 'M',
    weather: 'W',
    time: 'T',
    date: 'D',
    file: 'F',
    read: 'R',
    write: 'W',
    edit: 'E',
    api: 'A',
    http: 'A',
    request: 'A',
    fetch: 'A',
    python: 'P',
    code: 'C',
    exec: 'C',
    run: 'R',
    bash: 'B',
    git: 'G',
    translate: 'TR',
    analyze: 'AN',
    browser: 'BR',
  }
  const lower = toolName.toLowerCase()
  for (const [key, icon] of Object.entries(iconMap)) {
    if (lower.includes(key)) return icon
  }
  return 'TL'
}

export function escapeHtml(text: string): string {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

/**
 * 解析工具展示名称；task 按执行模式区分为异步子智能体或子智能体。
 *
 * Args:
 *   toolData: 当前工具调用数据。
 */
export function getToolDisplayName(toolData: ToolData): string {
  const toolCall = toolData.toolCall
  if (toolCall?.tool_display_name) return toolCall.tool_display_name
  const name = toolCall?.name || 'tool'
  if (name === 'task') {
    const mode = typeof toolCall?.args?.execution_mode === 'string'
      ? toolCall.args.execution_mode.trim().toLowerCase()
      : ''
    return mode === 'sync' ? '子智能体' : '异步子智能体'
  }
  if (name.includes('start_async_task')) return '异步子智能体'
  return name
}

export function getToolPreview(toolData: ToolData): string {
  const args = toolData.toolCall?.args
  if (!args || typeof args !== 'object') return ''
  const keys = Object.keys(args)
  if (keys.length === 0) return ''

  if (toolData.toolCall?.name === 'task' && typeof args.description === 'string') {
    return args.description.slice(0, 80)
  }
  if ('command' in args) return String(args.command).slice(0, 80)
  if ('path' in args) return String(args.path).slice(0, 80)
  if ('file_path' in args) return String(args.file_path).slice(0, 80)
  if ('pattern' in args) return String(args.pattern).slice(0, 80)
  if ('query' in args) return String(args.query).slice(0, 80)

  const firstKey = keys[0]
  const val = args[firstKey]
  if (typeof val === 'object' && val !== null) {
    try {
      return JSON.stringify(val).slice(0, 80)
    } catch {
      return String(val).slice(0, 80)
    }
  }
  return String(val).slice(0, 80)
}

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`
  const totalSeconds = Math.floor(ms / 1000)
  if (totalSeconds < 60) return `${totalSeconds}s`
  const totalMinutes = Math.floor(totalSeconds / 60)
  const remainingSeconds = totalSeconds % 60
  if (totalMinutes < 60) {
    return remainingSeconds > 0 ? `${totalMinutes}m ${remainingSeconds}s` : `${totalMinutes}m`
  }
  const hours = Math.floor(totalMinutes / 60)
  const remainingMinutes = totalMinutes % 60
  return remainingMinutes > 0 ? `${hours}h ${remainingMinutes}m` : `${hours}h`
}

export function parseMarkdown(text: string, renderer?: Renderer): string {
  try {
    return marked.parse(text, { async: false, renderer }) as string
  } catch {
    return escapeHtml(text)
  }
}

/**
 * 用工具实际返回的地址校正模型改写过的图表 Markdown 链接。
 *
 * Args:
 *   text: 模型生成的 Markdown 文本。
 *   toolData: 当前助手消息关联的工具调用及其输出。
 *
 * Returns:
 *   校正后的 Markdown 文本；找不到对应工具地址时保留原文。
 */
export function normalizeChartMarkdown(
  text: string,
  toolData?: ToolData[]
): string {
  const canonicalUrls = new Map<string, string>()
  for (const tool of toolData || []) {
    for (const output of tool.toolOutput || []) {
      const matches = output.content.matchAll(
        /!?\[[^\]]*\]\(\s*<?([^\s)>]+)>?\s*\)/g
      )
      for (const match of matches) {
        const url = match[1].replace(/[，。；！？、,.;!?]+$/g, '')
        const normalizedUrl = url.replace(/[\uFF0C\u3002\uFF1B\uFF01\uFF1F\u3001,.;!?]+$/g, '')
        const fileName = normalizedUrl.match(/\/charts\/([^/?#)<>\s]+\.png)/i)?.[1]
        if (fileName) canonicalUrls.set(fileName, getBrowserChartUrl(normalizedUrl))
      }
    }
  }
  return text.replace(
    /(!?)\[([^\]]*)\]\(\s*<?([^\s)>]+)>?\s*\)/g,
    (markdown, imageMarker: string, altText: string, rawUrl: string) => {
      const url = rawUrl.replace(/[，。；！？、,.;!?]+$/g, '')
      const normalizedUrl = url.replace(/[\uFF0C\u3002\uFF1B\uFF01\uFF1F\u3001,.;!?]+$/g, '')
      const fileName = normalizedUrl.match(/\/charts\/([^/?#)<>\s]+\.png)/i)?.[1]
      const canonicalUrl = fileName ? canonicalUrls.get(fileName) : undefined
      const browserUrl = fileName ? getBrowserChartUrl(normalizedUrl) : undefined
      const chartUrl = canonicalUrl || browserUrl
      return chartUrl ? `${imageMarker}[${altText}](${chartUrl})` : markdown
    }
  )
}

/**
 * 将图表地址切换到当前浏览器访问的域名，同时保留后端代理路径。
 *
 * Args:
 *   url: 工具返回的图表 URL。
 *
 * Returns:
 *   使用当前前端 origin 的图表 URL；无法解析或非浏览器环境下返回原地址。
 */
function getBrowserChartUrl(url: string): string {
  if (typeof window === 'undefined') return url
  try {
    const parsed = new URL(url, window.location.origin)
    return `${window.location.origin}${parsed.pathname}${parsed.search}${parsed.hash}`
  } catch {
    return url
  }
}

export function stringifyToolContent(content: unknown): string {
  if (typeof content === 'string') {
    try {
      const parsed = JSON.parse(content) as unknown
      if (typeof parsed === 'object' && parsed !== null) {
        return JSON.stringify(parsed, null, 2)
      }
    } catch {
      return content
    }
    return content
  }
  if (content == null) return ''
  try {
    return JSON.stringify(content, null, 2)
  } catch {
    return String(content)
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function normalizeMcpTransport(value: string): string {
  const normalized = value.trim().toLowerCase()
  if (
    normalized === 'streamablehttp' ||
    normalized === 'streamable-http' ||
    normalized === 'streamable_http' ||
    normalized === 'http'
  ) {
    return 'streamable-http'
  }
  if (normalized === 'sse') return 'sse'
  if (normalized === 'stdio') return 'stdio'
  return value
}

function normalizeMcpServerConfig(
  serverConfig: Record<string, unknown>
): Record<string, unknown> {
  const normalizedConfig: Record<string, unknown> = { ...serverConfig }
  const transport =
    typeof serverConfig.type === 'string'
      ? serverConfig.type
      : typeof serverConfig.transport === 'string'
        ? serverConfig.transport
        : null

  if (transport) {
    normalizedConfig.type = normalizeMcpTransport(transport)
  }

  delete normalizedConfig.transport
  return normalizedConfig
}

function getMcpServerRoot(
  parsed: Record<string, unknown>
): { serverRoot: Record<string, unknown> | null; error: string } {
  if (isRecord(parsed.mcpServers)) {
    return {
      serverRoot: parsed.mcpServers,
      error: '',
    }
  }

  if (isRecord(parsed.mcpServer)) {
    return {
      serverRoot: parsed.mcpServer,
      error: '',
    }
  }

  if (typeof parsed.mcpServer === 'string') {
    try {
      const innerParsed = JSON.parse(parsed.mcpServer)
      if (!isRecord(innerParsed)) {
        return {
          serverRoot: null,
          error: '`mcpServer` 解析后必须是 JSON 对象。',
        }
      }
      return {
        serverRoot: innerParsed,
        error: '',
      }
    } catch {
      return {
        serverRoot: null,
        error: '`mcpServer` 不是合法 JSON 字符串，请先修正后再保存。',
      }
    }
  }

  return {
    serverRoot: null,
    error: 'MCP 配置必须包含 `mcpServers` 对象，或兼容的 `mcpServer` 配置。',
  }
}

export function parseMcpConfig(raw: string): {
  config: Record<string, unknown> | null
  serverSummaries: McpServerSummary[]
  error: string
} {
  const trimmed = raw.trim()
  if (!trimmed) {
    return {
      config: null,
      serverSummaries: [],
      error: '',
    }
  }

  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch {
    return {
      config: null,
      serverSummaries: [],
      error: 'MCP 配置不是合法 JSON，请先修正后再保存。',
    }
  }

  if (!isRecord(parsed)) {
    return {
      config: null,
      serverSummaries: [],
      error: 'MCP 配置根节点必须是 JSON 对象。',
    }
  }

  const { serverRoot, error } = getMcpServerRoot(parsed)
  if (!serverRoot) {
    return {
      config: null,
      serverSummaries: [],
      error,
    }
  }

  const serverEntries = Object.entries(serverRoot).filter(([, value]) => isRecord(value))
  if (serverEntries.length === 0) {
    return {
      config: null,
      serverSummaries: [],
      error: '`mcpServers` 或 `mcpServer` 至少需要配置一个服务。',
    }
  }

  const normalizedServerEntries = serverEntries.map(([name, value]) => [
    name,
    normalizeMcpServerConfig(value as Record<string, unknown>),
  ] as const)

  const serverSummaries = normalizedServerEntries.map(([name, serverConfig]) => {
    const transport =
      typeof serverConfig.type === 'string'
        ? serverConfig.type
        : typeof serverConfig.url === 'string'
          ? 'streamable-http'
          : typeof serverConfig.command === 'string'
            ? 'stdio'
            : 'unknown'

    let endpoint = '未填写连接信息'
    if (typeof serverConfig.url === 'string' && serverConfig.url.trim()) {
      endpoint = serverConfig.url
    } else if (
      typeof serverConfig.command === 'string' &&
      serverConfig.command.trim()
    ) {
      const args = Array.isArray(serverConfig.args)
        ? serverConfig.args.map((item: unknown) => String(item)).join(' ')
        : ''
      endpoint = `${serverConfig.command}${args ? ` ${args}` : ''}`
    }

    return {
      name,
      transport,
      endpoint,
      enabled: serverConfig.disabled !== true,
    }
  })

  return {
    config: {
      ...parsed,
      mcpServers: Object.fromEntries(normalizedServerEntries),
    },
    serverSummaries,
    error: '',
  }
}
