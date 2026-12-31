import { DEFAULT_AGUI_API_PATH } from './constants'
import { getTokenUsageFromMessage } from './agui'
import { stringifyToolContent } from './index'
import type {
  AssistantMessageItem,
  AsyncSubagentNotice,
  ChatError,
  ChatErrorKind,
  ChatStatus,
  InterruptData,
  KnowledgeBase,
  Message,
  ReasoningBlock,
  RequestMode,
  ToolData,
} from './types'

import { historyChatImages } from './chatImages.ts'

export type AssistantStreamKind = 'reasoning' | 'content' | 'tool' | 'interrupt' | null

export type ThreadRuntime = {
  threadId: string
  agentId: string | null
  messages: Message[]
  basePath: string
  runId: string | null
  runInput: Record<string, unknown> | null
  lastEventId: string | null
  status: ChatStatus
  processing: boolean
  showInterrupt: boolean
  interruptData: InterruptData | null
  toolCallDurations: Record<string, number>
  assistantMessageId: string | null
  processedToolCallIds: string[]
  lastAssistantStreamEvent: AssistantStreamKind
  reasoningStartTime: number | null
  toolCallStartTimes: Record<string, number>
  toolCallArgs: Record<string, string>
  reasoningBlockCounter: number
  contentBlockCounter: number
  requestMode: RequestMode
  requestKnowledgeBase: KnowledgeBase | null
  requestMcpConfig: Record<string, unknown> | null
  abortController: AbortController | null
}

export function createThreadRuntime(threadId: string): ThreadRuntime {
  return {
    threadId,
    agentId: null,
    messages: [],
    basePath: DEFAULT_AGUI_API_PATH,
    runId: null,
    runInput: null,
    lastEventId: null,
    status: 'ready',
    processing: false,
    showInterrupt: false,
    interruptData: null,
    toolCallDurations: {},
    assistantMessageId: null,
    processedToolCallIds: [],
    lastAssistantStreamEvent: null,
    reasoningStartTime: null,
    toolCallStartTimes: {},
    toolCallArgs: {},
    reasoningBlockCounter: 0,
    contentBlockCounter: 0,
    requestMode: 'agent',
    requestKnowledgeBase: null,
    requestMcpConfig: null,
    abortController: null,
  }
}

export function isActiveRunStatus(status: string): boolean {
  return status === 'queued' || status === 'running' || status === 'cancelling'
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  )
}

export class ChatRequestError extends Error {
  readonly chatError: ChatError

  constructor(chatError: ChatError) {
    super(chatError.message)
    this.name = 'ChatRequestError'
    this.chatError = chatError
  }
}

function getChatErrorTitle(kind: ChatErrorKind): string {
  if (kind === 'http') return '请求失败'
  if (kind === 'run') return 'Agent 运行失败'
  if (kind === 'stream') return '事件流中断'
  if (kind === 'resume') return '恢复失败'
  return '请求失败'
}

export function createChatError(
  kind: ChatErrorKind,
  message: string,
  options: {
    status?: number
    detail?: string
    retryable?: boolean
  } = {}
): ChatError {
  return {
    kind,
    title: getChatErrorTitle(kind),
    message: message || '未知错误',
    status: options.status,
    detail: options.detail,
    retryable: options.retryable ?? true,
  }
}

async function readResponseErrorDetail(response: Response): Promise<string> {
  try {
    const text = await response.text()
    if (!text) return ''
    try {
      const parsed = JSON.parse(text) as unknown
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        const detail = (parsed as Record<string, unknown>).detail
        if (typeof detail === 'string') return detail
      }
    } catch {
      return text
    }
    return text
  } catch {
    return ''
  }
}

export async function createHttpChatError(
  response: Response,
  kind: Extract<ChatErrorKind, 'http' | 'stream' | 'resume'>
): Promise<ChatError> {
  const detail = await readResponseErrorDetail(response)
  return createChatError(
    kind,
    detail || `HTTP ${response.status}`,
    {
      status: response.status,
      detail: detail || undefined,
      retryable:
        response.status >= 500 ||
        response.status === 408 ||
        response.status === 429,
    }
  )
}

export function toChatError(error: unknown, fallbackKind: ChatErrorKind = 'unknown'): ChatError {
  if (error instanceof ChatRequestError) return error.chatError
  if (error instanceof Error) {
    return createChatError(fallbackKind, error.message || '未知错误')
  }
  return createChatError(fallbackKind, '未知错误')
}

function getHistoryMessageContent(content: unknown): string {
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''

  return content
    .map((item) => {
      if (typeof item === 'string') return item
      if (
        item &&
        typeof item === 'object' &&
        (!('type' in item) || item.type === 'text' || item.type === 'output_text') &&
        'text' in item &&
        typeof item.text === 'string'
      ) {
        return item.text
      }
      return ''
    })
    .join('')
}

/**
 * 提取消息中的思考文本，兼容元数据和结构化内容块。
 *
 * Args:
 *   message: 后端历史消息或 AG-UI 消息。
 */
export function getHistoryReasoningContent(message: Record<string, unknown>): string {
  const additionalKwargs = message.additional_kwargs
  const responseMetadata = message.response_metadata
  const candidates = [
    message.reasoning_content,
    message.reasoning,
    additionalKwargs && typeof additionalKwargs === 'object'
      ? (additionalKwargs as Record<string, unknown>).reasoning_content
      : undefined,
    responseMetadata && typeof responseMetadata === 'object'
      ? (responseMetadata as Record<string, unknown>).reasoning_content
      : undefined,
  ]

  for (const candidate of candidates) {
    const content = getHistoryMessageContent(candidate)
    if (content) return content
  }
  if (!Array.isArray(message.content)) return ''
  return message.content.map((item) => {
    if (!item || typeof item !== 'object') return ''
    const block = item as Record<string, unknown>
    if (block.type === 'thinking') return String(block.thinking || '')
    if (block.type === 'reasoning_content') {
      const value = block.reasoning_content
      return value && typeof value === 'object'
        ? String((value as Record<string, unknown>).text || '') : ''
    }
    if (block.type !== 'reasoning') return ''
    return typeof block.reasoning === 'string'
      ? block.reasoning : Array.isArray(block.summary) ? block.summary.map((part) =>
        part && typeof part === 'object' && typeof part.text === 'string' ? part.text : ''
      ).join('') : ''
  }).join('')
}

function getHistoryToolData(message: Record<string, unknown>): ToolData[] {
  const calls = message.tool_calls ?? message.toolCalls
  if (!Array.isArray(calls)) return []

  return calls.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const raw = item as Record<string, unknown>
    const toolCall = raw.function && typeof raw.function === 'object'
      ? { ...raw, ...(raw.function as Record<string, unknown>), args: (raw.function as Record<string, unknown>).arguments }
      : raw
    if (typeof toolCall.id !== 'string' || typeof toolCall.name !== 'string') {
      return []
    }
    const args: Record<string, unknown> = {}
    if (toolCall.args && typeof toolCall.args === 'object' && !Array.isArray(toolCall.args)) {
      Object.assign(args, toolCall.args)
    } else if (typeof toolCall.args === 'string') {
      try {
        const parsedArgs = JSON.parse(toolCall.args) as unknown
        if (parsedArgs && typeof parsedArgs === 'object' && !Array.isArray(parsedArgs)) {
          Object.assign(args, parsedArgs)
        }
      } catch {
      }
    }
    return [
      {
        toolCall: {
          id: toolCall.id,
          name: toolCall.name,
          args,
        },
        toolOutput: [],
      },
    ]
  })
}

function createHistoryAssistantMessage(
  id: string,
  createdAt?: number
): Message {
  return {
    id,
    role: 'ai',
    content: '',
    createdAt,
    messageItems: [],
    toolData: [],
  }
}

function parseCreatedAt(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value > 1_000_000_000_000 ? value : value * 1000
  }
  if (typeof value === 'string') {
    const parsed = Date.parse(value)
    if (!Number.isNaN(parsed)) return parsed
  }
  return undefined
}

function resolveMessageCreatedAt(
  messageCreatedAt: unknown,
  messageId: string,
  index: number
): number | undefined {
  // 新版后端把逐条消息时间存成 messageId -> ISO 时间 的映射；
  // 旧数据是按下标对齐的数组，这里同时兼容两种形态。
  if (Array.isArray(messageCreatedAt)) {
    return parseCreatedAt(messageCreatedAt[index])
  }
  if (messageCreatedAt && typeof messageCreatedAt === 'object') {
    return parseCreatedAt(
      (messageCreatedAt as Record<string, unknown>)[messageId]
    )
  }
  return undefined
}

const TERMINAL_ASYNC_SUBAGENT_STATUSES = new Set([
  'success',
  'error',
  'timeout',
  'cancelled',
])

type AsyncSubagentStartCall = {
  toolCallId: string
  toolName: string
  title?: string
  agentName: string
}

type BackgroundTaskPayload = {
  taskId: string
  agentName?: string
  toolName?: string
  title?: string
}

/**
 * 把消息内容统一转换为纯文本。
 *
 * Args:
 *   value: 字符串、内容块数组或单块对象。
 */
function messageContentText(value: unknown): string {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) {
    return value.map((item) => {
      if (typeof item === 'string') return item
      if (item && typeof item === 'object') {
        const record = item as Record<string, unknown>
        return typeof record.text === 'string' ? record.text : ''
      }
      return ''
    }).join('\n')
  }
  if (value && typeof value === 'object') {
    const record = value as Record<string, unknown>
    if (typeof record.text === 'string') return record.text
  }
  return ''
}

/**
 * 去掉通知正文中的标签并压缩空白。
 *
 * Args:
 *   text: 原始通知片段。
 */
function plainNotificationText(text: string): string {
  return text
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, '&')
    .replace(/\s+/g, ' ')
    .trim()
}

/**
 * 从后台任务通知正文中提取结果摘要。
 *
 * Args:
 *   value: LangChain 或 AG-UI 消息内容。
 */
function extractAsyncSubagentSummary(value: unknown): string | undefined {
  const raw = messageContentText(value)
  const match = raw.match(/<result>([\s\S]*?)<\/result>/i)
  if (!match) return undefined
  const text = plainNotificationText(match[1]).replace(/^["'“”]+|["'“”]+$/g, '').trim()
  if (!text) return undefined
  return text.length > 160 ? text.slice(0, 160).trimEnd() + '…' : text
}

/**
 * 解析工具调用参数，兼容 JSON 字符串。
 *
 * Args:
 *   value: 工具参数原始值。
 */
function parseToolArguments(value: unknown): Record<string, unknown> {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    return value as Record<string, unknown>
  }
  if (typeof value !== 'string') return {}
  try {
    const parsed = JSON.parse(value) as unknown
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>
    }
  } catch {
  }
  return {}
}

/**
 * 根据工具名和参数生成后台任务展示标题。
 *
 * Args:
 *   toolName: 工具名称。
 *   args: 工具参数。
 */
function backgroundTaskTitle(toolName: string, args: Record<string, unknown>): string | undefined {
  if (toolName === 'task') {
    return typeof args.description === 'string' && args.description.trim()
      ? args.description.trim()
      : undefined
  }
  for (const key of ['description', 'query', 'prompt', 'path', 'file_path', 'name', 'command', 'sql']) {
    const value = args[key]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return undefined
}

/**
 * 从工具结果中解析后台任务启动载荷。
 *
 * Args:
 *   value: 工具结果内容或结构化的任务载荷。
 */
function parseBackgroundTaskPayload(value: unknown): BackgroundTaskPayload | null {
  let record: Record<string, unknown> | null = null
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    record = value as Record<string, unknown>
  } else {
    const text = messageContentText(value)
    try {
      const parsed = JSON.parse(text) as unknown
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        record = parsed as Record<string, unknown>
      }
    } catch {
      // 兼容旧版 Launched ... task_id: xxx 文本。
    }
  }
  if (record) {
    const taskId = record.task_id ?? record.taskId
    const isBackgroundHandle = record.execution_mode === 'async' || record.status === 'started'
    if (isBackgroundHandle && typeof taskId === 'string' && taskId.trim()) {
      return {
        taskId: taskId.trim(),
        ...(typeof record.agent_name === 'string' && record.agent_name ? { agentName: record.agent_name } : {}),
        ...(typeof record.tool_name === 'string' && record.tool_name ? { toolName: record.tool_name } : {}),
        ...(typeof record.title === 'string' && record.title ? { title: record.title } : {}),
      }
    }
  }
  const text = messageContentText(value)
  const match = text.match(/task_id:\s*["']?([A-Za-z0-9_-]+)/i)
    ?? text.match(/"task_id"\s*:\s*"([^"]+)"/i)
  if (!match?.[1] || !/async/i.test(text)) return null
  return { taskId: match[1] }
}

/**
 * 从助手消息的工具调用中读取异步工具和任务委托。
 *
 * Args:
 *   record: 消息记录。
 */
function extractSubagentStartCalls(record: Record<string, unknown>): AsyncSubagentStartCall[] {
  const calls = record.tool_calls ?? record.toolCalls
  if (!Array.isArray(calls)) return []
  return calls.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const raw = item as Record<string, unknown>
    const fn = raw.function && typeof raw.function === 'object'
      ? raw.function as Record<string, unknown>
      : raw
    const name = typeof fn.name === 'string' ? fn.name : ''
    if (!name) return []
    const args = parseToolArguments(fn.arguments ?? fn.args)
    const explicitMode = typeof args.execution_mode === 'string'
      ? args.execution_mode.trim().toLowerCase()
      : ''
    const legacyAsync = name.includes('start_async_task')
    const isTask = name === 'task'
    // 同步 task 作为普通工具卡片渲染，不进入异步子代理任务浮层。
    if (isTask && explicitMode === 'sync') return []
    const isAsync = legacyAsync || explicitMode === 'async' || isTask
    if (!isAsync) return []
    const toolCallId = typeof raw.id === 'string'
      ? raw.id
      : typeof fn.id === 'string'
        ? fn.id
        : ''
    if (!toolCallId) return []
    const subagentType = typeof args.subagent_type === 'string' ? args.subagent_type.trim() : ''
    const title = backgroundTaskTitle(name, args)
    return [{
      toolCallId,
      toolName: name,
      ...(title ? { title } : {}),
      agentName: isTask ? (subagentType || 'general-purpose') : (legacyAsync ? 'background_worker' : name),
    }]
  })
}

/**
 * 从工具结果中提取后台任务 task_id。
 *
 * Args:
 *   record: 工具消息记录。
 */
function extractSubagentTaskFromToolResult(record: Record<string, unknown>): { toolCallId: string } & BackgroundTaskPayload | null {
  const toolCallId = record.tool_call_id ?? record.toolCallId
  if (typeof toolCallId !== 'string') return null
  const payload = parseBackgroundTaskPayload(record.content)
  if (!payload) return null
  return { toolCallId, ...payload }
}

/**
 * 判断新状态能否覆盖当前异步子代理状态。
 *
 * Args:
 *   current: 当前状态。
 *   next: 新状态。
 */
function canReplaceAsyncSubagentNotice(current: string, next: string): boolean {
  if (!TERMINAL_ASYNC_SUBAGENT_STATUSES.has(current)) return true
  return current === next
}

/**
 * 合并同一任务的异步子代理通知字段，保留标题、摘要和关联 ID。
 *
 * Args:
 *   current: 已有通知。
 *   incoming: 新通知。
 */
function mergeAsyncSubagentNotice(
  current: AsyncSubagentNotice | undefined,
  incoming: AsyncSubagentNotice
): AsyncSubagentNotice {
  if (!current) return incoming
  if (!canReplaceAsyncSubagentNotice(current.status, incoming.status)) return current
  return {
    ...current,
    ...incoming,
    agentName: incoming.agentName || current.agentName,
    ...(incoming.toolName || current.toolName ? { toolName: incoming.toolName || current.toolName } : {}),
    ...(incoming.title || current.title ? { title: incoming.title || current.title } : {}),
    ...(incoming.summary || current.summary ? { summary: incoming.summary || current.summary } : {}),
    ...(incoming.runId || current.runId ? { runId: incoming.runId || current.runId } : {}),
  }
}

/**
 * 解析后台任务通知数据为前端任务通知。
 *
 * Args:
 *   value: 原始通知数据。
 */
function parseAsyncSubagentNotice(value: unknown): AsyncSubagentNotice | null {
  if (!value || typeof value !== 'object') return null
  const record = value as Record<string, unknown>
  const taskId = typeof record.task_id === 'string'
    ? record.task_id
    : typeof record.taskId === 'string'
      ? record.taskId
      : ''
  if (!taskId) return null
  const agentName = typeof record.agent_name === 'string'
    ? record.agent_name
    : typeof record.agentName === 'string'
      ? record.agentName
      : 'background_worker'
  const rawStatus = typeof record.status === 'string' ? record.status : 'unknown'
  const status = rawStatus === 'interrupted' ? 'cancelled' : rawStatus
  const toolName = typeof record.tool_name === 'string'
    ? record.tool_name
    : typeof record.toolName === 'string'
      ? record.toolName
      : undefined
  const runId = typeof record.run_id === 'string'
    ? record.run_id
    : typeof record.runId === 'string'
      ? record.runId
      : undefined
  const title = typeof record.title === 'string' && record.title ? record.title : undefined
  const summary = typeof record.summary === 'string' && record.summary ? record.summary : undefined
  return {
    taskId,
    agentName,
    status,
    ...(toolName ? { toolName } : {}),
    ...(runId ? { runId } : {}),
    ...(title ? { title } : {}),
    ...(summary ? { summary } : {}),
  }
}

/**
 * 从 LangChain/AG-UI 消息中提取后台任务通知。
 *
 * Args:
 *   record: 原始消息记录。
 */
export function getAsyncSubagentNotice(record: Record<string, unknown>): AsyncSubagentNotice | null {
  const isNoticeSource = (source: unknown): boolean =>
    source === 'async_subagent' || source === 'background_task'
  const metadata = record.metadata
  if (metadata && typeof metadata === 'object') {
    const meta = metadata as Record<string, unknown>
    if (isNoticeSource(meta.source)) {
      const notice = parseAsyncSubagentNotice(meta.data)
      if (notice) return notice
    }
  }
  const additional = record.additional_kwargs
  if (additional && typeof additional === 'object') {
    const extra = additional as Record<string, unknown>
    if (isNoticeSource(extra.lc_source)) {
      const notice = parseAsyncSubagentNotice(extra.lc_data)
      if (notice) return notice
    }
    if (extra.deepagents_notification) {
      const notice = parseAsyncSubagentNotice(extra.deepagents_notification)
      if (notice) return notice
    }
  }
  return null
}

/**
 * 扫描消息列表，关联异步工具启动结果与后台通知。
 *
 * Args:
 *   stateMessages: AG-UI 或 LangGraph 状态消息数组。
 */
function collectAsyncSubagentNotices(stateMessages: unknown): {
  noticesByIndex: Map<number, AsyncSubagentNotice>
  latest: AsyncSubagentNotice[]
} {
  const noticesByIndex = new Map<number, AsyncSubagentNotice>()
  const latestByTask = new Map<string, AsyncSubagentNotice>()
  const order: string[] = []
  const pendingStarts = new Map<string, AsyncSubagentStartCall>()
  if (!Array.isArray(stateMessages)) return { noticesByIndex, latest: [] }

  const put = (index: number, incoming: AsyncSubagentNotice): void => {
    const next = mergeAsyncSubagentNotice(latestByTask.get(incoming.taskId), incoming)
    latestByTask.set(next.taskId, next)
    noticesByIndex.set(index, next)
    if (!order.includes(next.taskId)) order.push(next.taskId)
  }

  stateMessages.forEach((item, index) => {
    if (!item || typeof item !== 'object') return
    const record = item as Record<string, unknown>
    for (const call of extractSubagentStartCalls(record)) {
      pendingStarts.set(call.toolCallId, call)
    }
    const toolResult = extractSubagentTaskFromToolResult(record)
    const start = toolResult ? pendingStarts.get(toolResult.toolCallId) : undefined
    if (toolResult && start) {
      put(index, {
        taskId: toolResult.taskId,
        agentName: toolResult.agentName || start.agentName || 'background_worker',
        toolName: toolResult.toolName || start.toolName,
        status: 'running',
        ...(toolResult.title || start.title ? { title: toolResult.title || start.title } : {}),
      })
    }
    const notice = getAsyncSubagentNotice(record)
    if (notice) {
      const current = latestByTask.get(notice.taskId)
      const summary = extractAsyncSubagentSummary(record.content)
      put(index, {
        ...notice,
        ...(current?.title ? { title: current.title } : {}),
        ...(summary ? { summary } : {}),
      })
    }
  })
  return {
    noticesByIndex,
    latest: order
      .map((taskId) => latestByTask.get(taskId))
      .filter((item): item is AsyncSubagentNotice => Boolean(item)),
  }
}

/**
 * 创建前端异步子代理任务消息。
 *
 * Args:
 *   notice: 任务通知数据。
 *   id: 消息 ID。
 *   createdAt: 可选创建时间。
 */
function createAsyncSubagentMessage(
  notice: AsyncSubagentNotice,
  id: string,
  createdAt?: number
): Message {
  return {
    id,
    role: 'subagent',
    content: '',
    subagentNotice: notice,
    createdAt,
  }
}

/**
 * 把任务通知写入历史消息列表，并按 taskId 去重。
 *
 * Args:
 *   historyMessages: 已有历史消息列表。
 *   notice: 新的任务通知。
 *   id: 候选消息 ID。
 *   createdAt: 候选创建时间。
 */
function upsertAsyncSubagentHistoryMessage(
  historyMessages: Message[],
  notice: AsyncSubagentNotice,
  id: string,
  createdAt?: number
): void {
  const existingIndex = historyMessages.findIndex(
    (item) => item.role === 'subagent' && item.subagentNotice?.taskId === notice.taskId
  )
  if (existingIndex < 0) {
    historyMessages.push(createAsyncSubagentMessage(notice, id, createdAt))
    return
  }
  const current = historyMessages[existingIndex]
  const nextNotice = mergeAsyncSubagentNotice(current.subagentNotice, notice)
  if (nextNotice !== current.subagentNotice) {
    historyMessages[existingIndex] = {
      ...current,
      subagentNotice: nextNotice,
      createdAt: current.createdAt ?? createdAt,
    }
  }
}


/**
 * 从工具结果构建子代理或后台工具任务通知。
 *
 * Args:
 *   toolName: 工具名称。
 *   content: 工具结果内容。
 *   fallbackAgentName: 可选子代理名称回退值。
 *   fallbackTitle: 可选任务标题回退值。
 */
export function buildSubagentNoticeFromToolResult(
  toolName: string,
  content: unknown,
  fallbackAgentName?: string,
  fallbackTitle?: string
): AsyncSubagentNotice | null {
  const payload = parseBackgroundTaskPayload(content)
  if (payload) {
    return {
      taskId: payload.taskId,
      agentName: payload.agentName || fallbackAgentName || (toolName === 'task' ? 'general-purpose' : toolName || 'background_worker'),
      toolName: payload.toolName || toolName,
      status: 'running',
      ...(payload.title || fallbackTitle ? { title: payload.title || fallbackTitle } : {}),
    }
  }

  return null
}
export function extractAsyncSubagentNotices(stateMessages: unknown): Message[] {
  const { latest } = collectAsyncSubagentNotices(stateMessages)
  return latest.map((notice) => createAsyncSubagentMessage(
    notice,
    'async_subagent_' + notice.taskId
  ))
}

/**
 * 合并异步子代理通知并按 taskId 去重，终态不被迟到状态覆盖。
 *
 * Args:
 *   messages: 当前消息列表。
 *   notices: 新提取的通知消息。
 */
export function mergeAsyncSubagentNotices(
  messages: Message[],
  notices: Message[],
  now: number = Date.now()
): Message[] {
  if (notices.length === 0) return messages
  const merged = [...messages]
  for (const incoming of notices) {
    const notice = incoming.subagentNotice
    if (!notice) continue
    const index = merged.findIndex(
      (item) => item.role === 'subagent' && item.subagentNotice?.taskId === notice.taskId
    )
    if (index < 0) {
      const isRunning = !TERMINAL_ASYNC_SUBAGENT_STATUSES.has(notice.status)
      const startedAt = incoming.startedAt ?? (isRunning ? now : undefined)
      const finishedAt = incoming.finishedAt
      merged.push({
        ...incoming,
        ...(startedAt !== undefined ? { startedAt } : {}),
        ...(finishedAt !== undefined ? { finishedAt } : {}),
      })
      continue
    }
    const current = merged[index]
    const nextNotice = mergeAsyncSubagentNotice(current.subagentNotice, notice)
    let next = current
    if (nextNotice !== current.subagentNotice) {
      next = { ...next, subagentNotice: nextNotice }
    }
    if (
      next.startedAt === undefined
      && !TERMINAL_ASYNC_SUBAGENT_STATUSES.has(nextNotice.status)
    ) {
      next = { ...next, startedAt: incoming.startedAt ?? now }
    }
    if (
      next.finishedAt === undefined
      && next.startedAt !== undefined
      && TERMINAL_ASYNC_SUBAGENT_STATUSES.has(nextNotice.status)
    ) {
      next = { ...next, finishedAt: now }
    }
    if (next !== current) merged[index] = next
  }
  return merged
}

/**
 * 过滤状态快照中不应重新叠加的任务通知。
 *
 * 快照会携带线程里历史已完成任务的旧通知，这些任务不属于本轮当前任务列表时
 * 必须丢弃，否则每次快照都会把已完成任务重新加回底部胶囊。
 *
 * Args:
 *   previous: 当前前端消息列表。
 *   notices: 从状态快照提取出的通知消息。
 */
export function filterSnapshotSubagentNotices(
  previous: Message[],
  notices: Message[]
): Message[] {
  if (notices.length === 0) return []
  const trackedTaskIds = new Set(
    previous.flatMap((message) => (
      message.role === 'subagent' && message.subagentNotice
        ? [message.subagentNotice.taskId]
        : []
    ))
  )
  return notices.filter((notice) => {
    const taskNotice = notice.subagentNotice
    if (!taskNotice) return false
    if (trackedTaskIds.has(taskNotice.taskId)) return true
    return ['pending', 'running', 'waiting'].includes(taskNotice.status)
  })
}

export function toHistoryMessages(
  stateMessages: unknown,
  messageCreatedAt?: unknown,
  fallbackCreatedAt?: number
): Message[] {
  if (!Array.isArray(stateMessages)) return []

  const historyMessages: Message[] = []
  const toolOwnerMessages = new Map<string, Message>()
  const { noticesByIndex } = collectAsyncSubagentNotices(stateMessages)
  let activeAssistant: Message | null = null

  stateMessages.forEach((item, index) => {
    if (!item || typeof item !== 'object') return
    const message = item as Record<string, unknown>
    const messageId =
      typeof message.id === 'string' ? message.id : `history_message_${index}`
    const content = getHistoryMessageContent(message.content)
    const itemCreatedAt = resolveMessageCreatedAt(
      messageCreatedAt,
      messageId,
      index
    )
    const createdAt = itemCreatedAt ?? fallbackCreatedAt
    const role = message.type || message.role
    const subagentNotice = noticesByIndex.get(index)
    if (subagentNotice) {
      const rawId = typeof message.id === 'string' && message.id ? message.id : ''
      upsertAsyncSubagentHistoryMessage(
        historyMessages,
        subagentNotice,
        rawId || 'async_subagent_' + subagentNotice.taskId,
        createdAt
      )
      if (role === 'human' || role === 'user') {
        activeAssistant = null
        toolOwnerMessages.clear()
        return
      }
    }
    if (role === 'human' || role === 'user') {
      historyMessages.push({
        id: messageId,
        role: 'user',
        content,
        ...(Array.isArray(message.content) ? { images: historyChatImages(message.content) } : {}),
        createdAt,
      })
      activeAssistant = null
      toolOwnerMessages.clear()
      return
    }

    if (role === 'ai' || role === 'assistant' || role === 'reasoning') {
      if (!activeAssistant) {
        activeAssistant = createHistoryAssistantMessage(
          `${messageId}_assistant`,
          createdAt
        )
        historyMessages.push(activeAssistant)
      }
      const reasoningContent = role === 'reasoning'
        ? getHistoryMessageContent(message.content) : getHistoryReasoningContent(message)
      const toolData = getHistoryToolData(message)
      const tokenUsage = getTokenUsageFromMessage(message)
      const assistant = activeAssistant

      if (reasoningContent) {
        const block = { id: `${messageId}_reasoning`, content: reasoningContent }
        assistant.reasoningContent = `${assistant.reasoningContent || ''}${reasoningContent}`
        assistant.reasoningBlocks = [...(assistant.reasoningBlocks || []), block]
        assistant.messageItems?.push({
          id: `reasoning_item_${block.id}`,
          type: 'reasoning',
          reasoningBlockId: block.id,
        })
      }
      if (content && role !== 'reasoning') {
        const block = { id: `${messageId}_content`, content }
        assistant.content = `${assistant.content}${content}`
        assistant.contentBlocks = [...(assistant.contentBlocks || []), block]
        assistant.messageItems?.push({
          id: `content_item_${block.id}`,
          type: 'content',
          contentBlockId: block.id,
        })
      }
      toolData.forEach((tool) => {
        assistant.toolData?.push(tool)
        assistant.messageItems?.push({
          id: `tool_item_${tool.toolCall.id}`,
          type: 'tool',
          toolCallId: tool.toolCall.id,
        })
        toolOwnerMessages.set(tool.toolCall.id, assistant)
      })
      if (tokenUsage) {
        assistant.tokenUsage = tokenUsage
      }
      return
    }

    const toolCallId = message.tool_call_id ?? message.toolCallId
    if (role !== 'tool' || typeof toolCallId !== 'string') return
    let assistant = toolOwnerMessages.get(toolCallId) || activeAssistant
    if (!assistant) {
      assistant = createHistoryAssistantMessage(
        `${messageId}_assistant`,
        createdAt
      )
      historyMessages.push(assistant)
      toolOwnerMessages.set(toolCallId, assistant)
      activeAssistant = assistant
    }
    const toolName = typeof message.name === 'string' && message.name.trim()
      ? message.name.trim()
      : 'tool'
    const toolOutput = { tool_call_id: toolCallId, content: stringifyToolContent(message.content) }
    const tool = assistant.toolData?.find((item) => item.toolCall.id === toolCallId)
    if (!tool) {
      const newTool = {
        toolCall: { id: toolCallId, name: toolName, args: {} },
        toolOutput: [toolOutput],
      }
      assistant.toolData?.push(newTool)
      assistant.messageItems?.push({
        id: `tool_item_${toolCallId}`,
        type: 'tool',
        toolCallId,
      })
      toolOwnerMessages.set(toolCallId, assistant)
      return
    }
    tool.toolOutput = [...(tool.toolOutput || []), toolOutput]
  })

  return historyMessages
}

/**
 * 用当前轮次的快照补齐过程，保留流式数据、消息标识和浏览器计时。
 *
 * Args:
 *   message: 正在展示的 assistant 消息。
 *   state_messages: 完整历史或 AG-UI 消息快照。
 *   user_message_id: 本轮用户消息 ID，防止起始快照串入上一轮。
 */
export function mergeAssistantProcessSnapshot(
  message: Message,
  state_messages: unknown,
  user_message_id: string | undefined
): Message {
  if (!user_message_id) return message
  const history = toHistoryMessages(state_messages)
  const user_index = history.findLastIndex((item) => item.role === 'user')
  if (user_index < 0 || history[user_index].id !== user_message_id) return message
  const snapshot = history.slice(user_index + 1).find((item) => item.role === 'ai')
  if (!snapshot) return message

  const next = { ...message, messageItems: [...(message.messageItems || [])] }
  const live_reasoning = message.reasoningContent || ''
  const snapshot_reasoning = snapshot.reasoningContent || ''
  if (snapshot_reasoning && !live_reasoning && !message.reasoningBlocks?.length) {
    next.reasoningContent = snapshot_reasoning
    next.reasoningBlocks = snapshot.reasoningBlocks
    next.messageItems.push(...(snapshot.messageItems || []).filter((item) => item.type === 'reasoning'))
  } else if (live_reasoning && snapshot_reasoning.startsWith(live_reasoning) && snapshot_reasoning.length > live_reasoning.length) {
    const blocks = message.reasoningBlocks || [{ id: `${message.id}_reasoning_legacy`, content: live_reasoning }]
    next.reasoningContent = snapshot_reasoning
    next.reasoningBlocks = blocks.map((block, index) => index === blocks.length - 1
      ? { ...block, content: block.content + snapshot_reasoning.slice(live_reasoning.length) }
      : block)
  }
  next.toolData = [...(message.toolData || [])]
  for (const tool of snapshot.toolData || []) {
    const index = next.toolData.findIndex((item) => item.toolCall.id === tool.toolCall.id)
    if (index < 0) {
      next.toolData.push(tool)
      next.messageItems = ensureToolItem(next.messageItems, tool.toolCall.id)
    } else {
      const live = next.toolData[index]
      next.toolData[index] = {
        ...tool, ...live,
        toolCall: { ...tool.toolCall, ...live.toolCall,
          name: live.toolCall.name === 'tool' ? tool.toolCall.name : live.toolCall.name,
          args: Object.keys(live.toolCall.args).length ? live.toolCall.args : tool.toolCall.args },
        toolOutput: live.toolOutput?.some((output) => output.kind !== 'decision')
          ? live.toolOutput
          : [...(live.toolOutput || []), ...(tool.toolOutput || [])],
      }
    }
  }
  return next
}

/**
 * 将人工审批决定记录在对应工具的输出中，保留同名工具的历史执行记录。
 *
 * Args:
 *   message: 当前 assistant 消息。
 *   actions: 本次待审批的工具请求。
 *   decisions: 按请求顺序排列的审批决定。
 */
export function recordToolDecisions(
  message: Message,
  actions: InterruptData['action_requests'],
  decisions: ResumeDecision[]
): Message {
  const tools = [...(message.toolData || [])]
  const matched = new Set<number>()
  actions.forEach((action, action_index) => {
    const decision = decisions[action_index]
    if (!decision) return
    const index = tools.findLastIndex((tool, tool_index) =>
      !matched.has(tool_index) && tool.toolCall.name === action.name &&
      !tool.toolOutput?.some((output) => output.kind !== 'decision')
    )
    if (index < 0) return
    matched.add(index)
    const tool = tools[index]
    const status = decision.type === 'reject' ? 'rejected'
      : decision.type === 'edit' ? 'edited' : 'approved'
    const content = decision.type === 'reject' ? decision.message || '用户已拒绝执行。'
      : decision.type === 'edit' ? `用户已修改参数并批准执行：${JSON.stringify(decision.edited_action.args)}`
        : decision.type === 'respond' ? decision.message : '用户已批准执行。'
    tools[index] = {
      ...tool,
      approvalStatus: status,
      toolCall: decision.type === 'edit'
        ? { ...tool.toolCall, name: decision.edited_action.name, args: decision.edited_action.args }
        : tool.toolCall,
      toolOutput: [
        ...(tool.toolOutput || []).filter((output) => output.kind !== 'decision'),
        { tool_call_id: tool.toolCall.id, content, kind: 'decision' },
      ],
    }
  })
  return { ...message, toolData: tools }
}

/**
 * 恢复原 assistant 消息并继续浏览器计时，排除等待人工输入的时间。
 *
 * Args:
 *   message: 待恢复的 assistant 消息。
 *   now: 浏览器开始恢复请求的时间。
 */
export function resumeAssistantMessage(message: Message, now: number): Message {
  return {
    ...message,
    startedAt: now - (message.duration || 0),
    duration: undefined,
    error: undefined,
  }
}

export function appendReasoningToken(
  blocks: ReasoningBlock[] | undefined,
  items: AssistantMessageItem[] | undefined,
  token: string,
  startNewBlock: boolean,
  createBlockId: () => string,
  legacyContent?: string
): { reasoningBlocks: ReasoningBlock[]; messageItems: AssistantMessageItem[] } {
  const normalizedBlocks =
    blocks && blocks.length > 0
      ? blocks
      : legacyContent
        ? [{ id: createBlockId(), content: legacyContent }]
        : []
  const normalizedItems =
    items && items.length > 0
      ? items
      : normalizedBlocks.map((block) => ({
          id: `reasoning_item_${block.id}`,
          type: 'reasoning' as const,
          reasoningBlockId: block.id,
        }))

  if (startNewBlock || normalizedBlocks.length === 0) {
    const id = createBlockId()
    return {
      reasoningBlocks: [...normalizedBlocks, { id, content: token }],
      messageItems: [
        ...normalizedItems,
        {
          id: `reasoning_item_${id}`,
          type: 'reasoning',
          reasoningBlockId: id,
        },
      ],
    }
  }

  return {
    reasoningBlocks: normalizedBlocks.map((block, index) =>
      index === normalizedBlocks.length - 1
        ? { ...block, content: `${block.content}${token}` }
        : block
    ),
    messageItems: normalizedItems,
  }
}

export function appendContentToken(
  blocks: ReasoningBlock[] | undefined,
  items: AssistantMessageItem[] | undefined,
  token: string,
  appendToLastBlock: boolean,
  createBlockId: () => string
): { contentBlocks: ReasoningBlock[]; messageItems: AssistantMessageItem[] } {
  const normalizedBlocks = blocks || []
  const normalizedItems = items || []

  if (appendToLastBlock && normalizedBlocks.length > 0) {
    return {
      contentBlocks: normalizedBlocks.map((block, index) =>
        index === normalizedBlocks.length - 1
          ? { ...block, content: `${block.content}${token}` }
          : block
      ),
      messageItems: normalizedItems,
    }
  }

  const id = createBlockId()
  return {
    contentBlocks: [...normalizedBlocks, { id, content: token }],
    messageItems: [
      ...normalizedItems,
      {
        id: `content_item_${id}`,
        type: 'content',
        contentBlockId: id,
      },
    ],
  }
}

export function ensureToolItem(
  items: AssistantMessageItem[] | undefined,
  toolCallId: string
): AssistantMessageItem[] {
  const normalizedItems = items || []
  if (
    normalizedItems.some(
      (item) => item.type === 'tool' && item.toolCallId === toolCallId
    )
  ) {
    return normalizedItems
  }

  return [
    ...normalizedItems,
    {
      id: `tool_item_${toolCallId}`,
      type: 'tool',
      toolCallId,
    },
  ]
}

export type ResumeDecision =
  | { type: 'approve' }
  | { type: 'respond'; message: string }
  | { type: 'reject'; message: string }
  | {
      type: 'edit'
      edited_action: {
        name: string
        args: Record<string, unknown>
      }
}
