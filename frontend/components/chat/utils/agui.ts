import type { AgentRuntimeMode, ContextCompressionState, TokenUsage } from './types'

export type AgUiEvent = {
  type: string
  [key: string]: unknown
}

export type AgUiInterrupt = {
  interrupt_id?: string
  action_requests?: Array<{
    name: string
    description?: string
    args?: Record<string, unknown>
    arguments?: Record<string, unknown>
  }>
  review_configs?: Array<{
    action_name: string
    allowed_decisions: Array<'approve' | 'edit' | 'reject' | 'respond'>
    args_schema?: Record<string, unknown>
  }>
  [key: string]: unknown
}

export type McpProgressEvent = {
  toolCallId: string
  progress: number
  total?: number
  message?: string
}

export type AgUiResumeEntry = {
  interruptId: string
  status: 'resolved' | 'cancelled'
  payload?: unknown
}

type ChatContent = string | Array<{ type: 'text'; text: string } |
  { type: 'image'; source: { type: 'data'; mimeType: string; value: string } }>

export type AgUiRunInput = {
  agentId: string
  threadId: string
  runId: string
  state: Record<string, unknown>
  model_id?: string
  reasoning_effort?: string
  runtime_mode?: AgentRuntimeMode
  messages: Array<{ id: string; role: 'user'; content: ChatContent }>
  tools: unknown[]
  context: unknown[]
  forwardedProps: Record<string, unknown>
  resume?: AgUiResumeEntry[]
}

export type AgUiSseFrame = {
  id?: string
  event: AgUiEvent
}

export function createAgUiRunInput(input: {
  agentId: string
  threadId: string
  runId: string
  messageId: string
  query: string
  modelId?: string
  reasoningEffort?: string
  runtimeMode?: AgentRuntimeMode
  images?: ReadonlyArray<{ url: string }>
  state: Record<string, unknown>
  forwardedProps?: Record<string, unknown>
}): AgUiRunInput {
  const content: ChatContent = input.images?.length ? [
    { type: 'text', text: input.query },
    ...input.images.map(({ url }) => {
      const [header, value] = url.split(',', 2)
      return { type: 'image' as const, source: { type: 'data' as const, mimeType: header.slice(5, -7), value } }
    }),
  ] : input.query
  return {
    agentId: input.agentId,
    threadId: input.threadId,
    runId: input.runId,
    state: input.state,
    ...(input.modelId ? { model_id: input.modelId } : {}),
    ...(input.reasoningEffort ? { reasoning_effort: input.reasoningEffort } : {}),
    ...(input.runtimeMode ? { runtime_mode: input.runtimeMode } : {}),
    messages: [{ id: input.messageId, role: 'user', content }],
    tools: [],
    context: [],
    forwardedProps: input.forwardedProps ?? {},
  }
}

export function parseAgUiSseFrame(frame: string): AgUiSseFrame | null {
  let id: string | undefined
  const dataLines: string[] = []

  for (const rawLine of frame.replace(/\r\n/g, '\n').split('\n')) {
    const line = rawLine.trimEnd()
    if (line.startsWith('id:')) {
      id = line.slice(3).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart())
    }
  }

  if (dataLines.length === 0) return null
  const raw = dataLines.join('\n')
  if (!raw || raw === '[DONE]') return null

  try {
    const event = JSON.parse(raw) as AgUiEvent
    if (!event || typeof event.type !== 'string') return null
    return { id, event }
  } catch {
    return null
  }
}

export function getAgUiInterrupt(event: AgUiEvent): AgUiInterrupt | null {
  if (event.type !== 'CUSTOM' || event.name !== 'on_interrupt') return null
  return normalizeInterruptValue(parseAgUiValue(event.value))
}

export function getAgUiInterruptOutcome(event: AgUiEvent): AgUiInterrupt | null {
  if (event.type !== 'RUN_FINISHED') return null
  const outcome = asRecord(event.outcome)
  if (!outcome || outcome.type !== 'interrupt') return null
  const interrupts = Array.isArray(outcome.interrupts) ? outcome.interrupts : []

  for (const rawInterrupt of interrupts) {
    const interrupt = asRecord(rawInterrupt)
    if (!interrupt) continue
    const metadata = asRecord(interrupt.metadata)
    const langgraph = asRecord(metadata?.langgraph)
    const rawValue = parseAgUiValue(langgraph?.raw ?? interrupt.message)
    const normalized = normalizeInterruptValue(rawValue)
    if (!normalized) continue
    return {
      ...normalized,
      interrupt_id:
        typeof interrupt.id === 'string' ? interrupt.id : undefined,
    }
  }

  return null
}

function normalizeInterruptValue(value: unknown): AgUiInterrupt | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const record = value as Record<string, unknown>
  if (Array.isArray(record.action_requests)) {
    return record as AgUiInterrupt
  }

  if (typeof record.question === 'string') {
    return {
      action_requests: [
        {
          name: 'ask_user',
          description: record.question,
          args: record,
        },
      ],
      review_configs: [
        {
          action_name: 'ask_user',
          allowed_decisions: ['respond'],
        },
      ],
    }
  }

  return null
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  return value as Record<string, unknown>
}

function parseAgUiValue(value: unknown): unknown {
  if (typeof value !== 'string') return value
  try {
    return JSON.parse(value) as unknown
  } catch {
    return null
  }
}

/**
 * 解析后端发送的上下文压缩事件。
 *
 * Args:
 *   event: 当前 AG-UI 事件。
 */
export function getContextCompression(event: AgUiEvent): ContextCompressionState | null {
  if (event.type !== 'CUSTOM' || event.name !== 'context_compression') return null
  const value = asRecord(parseAgUiValue(event.value))
  if (!value) return null

  const status = value.status
  if (status !== 'running' && status !== 'completed' && status !== 'failed') return null
  const normalizeTokens = (candidate: unknown) =>
    typeof candidate === 'number' && Number.isFinite(candidate) && candidate >= 0
      ? Math.round(candidate)
      : undefined

  return {
    status,
    beforeTokens: normalizeTokens(value.before_tokens),
    afterTokens: normalizeTokens(value.after_tokens),
  }
}

export function getMcpProgress(event: AgUiEvent): McpProgressEvent | null {
  if (event.type !== 'CUSTOM' || event.name !== 'mcp_progress') return null
  const value = asRecord(parseAgUiValue(event.value))
  if (!value) return null

  const toolCallId = value.tool_call_id
  const progress = value.progress
  const total = value.total
  const message = value.message
  if (typeof toolCallId !== 'string' || !toolCallId.trim()) return null
  if (typeof progress !== 'number' || !Number.isFinite(progress)) return null
  if (total !== undefined && (typeof total !== 'number' || !Number.isFinite(total))) {
    return null
  }
  if (message !== undefined && typeof message !== 'string') return null

  return {
    toolCallId,
    progress,
    total,
    message: message?.trim() || undefined,
  }
}

export type ToolExecutionFinishedEvent = {
  tool_call_id: string
  status: 'succeeded' | 'failed' | 'cancelled'
  error?: string
}

/**
 * 解析后端发送的工具执行结束自定义事件。
 *
 * Args:
 *   event: 当前 AG-UI 事件。
 */
export function get_tool_execution_finished(event: AgUiEvent): ToolExecutionFinishedEvent | null {
  if (event.type !== 'CUSTOM' || event.name !== 'deepclaw_tool_execution_finished') return null
  const value = asRecord(parseAgUiValue(event.value))
  if (!value) return null
  const tool_call_id = value.tool_call_id
  const raw_status = typeof value.status === 'string' ? value.status.trim().toLowerCase() : ''
  if (typeof tool_call_id !== 'string' || !tool_call_id.trim()) return null
  let status: ToolExecutionFinishedEvent['status']
  if (raw_status === 'success' || raw_status === 'succeeded' || raw_status === 'completed') status = 'succeeded'
  else if (raw_status === 'error' || raw_status === 'failed') status = 'failed'
  else if (raw_status === 'cancelled' || raw_status === 'canceled' || raw_status === 'interrupted') status = 'cancelled'
  else return null
  const error = typeof value.error === 'string' ? value.error.trim() : typeof value.message === 'string' ? value.message.trim() : ''
  return {
    tool_call_id,
    status,
    ...(error ? { error } : {}),
  }
}

export function getRecommendedQuestions(event: AgUiEvent): string[] {
  if (event.type !== 'CUSTOM') return []
  const value = event.value
  const candidate =
    Array.isArray(value)
      ? value
      : value && typeof value === 'object' && 'recommended_questions' in value
        ? (value as Record<string, unknown>).recommended_questions
        : null
  if (!Array.isArray(candidate)) return []
  return candidate
    .filter((question): question is string => typeof question === 'string' && question.trim().length > 0)
    .map((question) => question.trim())
}

export function getAgUiAssistantSnapshotText(event: AgUiEvent): string | null {
  if (event.type !== 'MESSAGES_SNAPSHOT') return null
  const messages = event.messages
  if (!Array.isArray(messages)) return null
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index]
    if (!message || typeof message !== 'object') continue
    const record = message as Record<string, unknown>
    if (record.role === 'user' || record.role === 'human') break
    if (record.role !== 'assistant') continue
    const content = record.content
    if (typeof content === 'string' && content.length > 0) return content
    if (Array.isArray(content)) {
      const text = content
        .map((block) =>
          block && typeof block === 'object' && typeof (block as Record<string, unknown>).text === 'string'
            ? String((block as Record<string, unknown>).text)
            : ''
        )
        .join('')
      if (text.length > 0) return text
    }
  }
  return null
}

function readTokenCount(value: unknown): number {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return 0
}

function tokenUsageFromRecord(record: Record<string, unknown>): TokenUsage | null {
  const inputTokens =
    readTokenCount(record.input_tokens) ||
    readTokenCount(record.inputTokens) ||
    readTokenCount(record.prompt_tokens) ||
    readTokenCount(record.promptTokens)
  const outputTokens =
    readTokenCount(record.output_tokens) ||
    readTokenCount(record.outputTokens) ||
    readTokenCount(record.completion_tokens) ||
    readTokenCount(record.completionTokens)
  const totalTokens =
    readTokenCount(record.total_tokens) ||
    readTokenCount(record.totalTokens) ||
    inputTokens + outputTokens

  if (inputTokens <= 0 && outputTokens <= 0 && totalTokens <= 0) return null
  return { inputTokens, outputTokens, totalTokens }
}

export function getTokenUsageFromMessage(
  message: Record<string, unknown>
): TokenUsage | null {
  const directUsage = message.usage_metadata || message.usageMetadata
  if (directUsage && typeof directUsage === 'object' && !Array.isArray(directUsage)) {
    const usage = tokenUsageFromRecord(directUsage as Record<string, unknown>)
    if (usage) return usage
  }

  const responseMetadata = message.response_metadata
  if (
    responseMetadata &&
    typeof responseMetadata === 'object' &&
    !Array.isArray(responseMetadata)
  ) {
    const tokenUsage = (responseMetadata as Record<string, unknown>).token_usage
    if (tokenUsage && typeof tokenUsage === 'object' && !Array.isArray(tokenUsage)) {
      const usage = tokenUsageFromRecord(tokenUsage as Record<string, unknown>)
      if (usage) return usage
    }
  }

  return null
}

export function getLatestAssistantTokenUsage(
  messages: unknown
): TokenUsage | null {
  if (!Array.isArray(messages)) return null

  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index]
    if (!message || typeof message !== 'object' || Array.isArray(message)) continue
    const record = message as Record<string, unknown>
    const type = String(record.type || record.role || '').toLowerCase()
    if (type === 'human' || type === 'user') break
    if (type !== 'ai' && type !== 'assistant') continue
    return getTokenUsageFromMessage(record)
  }

  return null
}
