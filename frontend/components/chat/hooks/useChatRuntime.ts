'use client'

import { KeyboardEvent, useCallback, useEffect, useRef } from 'react'
import type { Dispatch, MutableRefObject, SetStateAction } from 'react'

import {
  createAgUiRunInput,
  getAgUiAssistantSnapshotText,
  getContextCompression,
  getAgUiInterrupt,
  getAgUiInterruptOutcome,
  getLatestAssistantTokenUsage,
  getMcpProgress,
  get_tool_execution_finished,
  getRecommendedQuestions,
  parseAgUiSseFrame,
  type AgUiEvent,
  type AgUiInterrupt,
  type AgUiSseFrame,
} from '../utils/agui'
import {
  AGUI_BACKGROUND_TASKS_API_PATH,
  AGUI_THREAD_RUNS_API_PATH,
  AGUI_THREAD_STATE_API_PATH,
  KNOWLEDGE_AGENT_ID,
} from '../utils/constants'
import { generateMessageId, getApiUrl, stringifyToolContent } from '../utils'
import { redirectToLogin } from '../utils/auth'
import { CHAT_ATTACHMENTS_HEADING } from '../utils/chatFiles'
import {
  availableSkillsForRuntimeMode,
  extractSelectedSkillNames,
} from '../utils/slashMenu'
import {
  ChatRequestError,
  appendContentToken,
  appendReasoningToken,
  buildSubagentNoticeFromToolResult,
  createChatError,
  createHttpChatError,
  createThreadRuntime,
  ensureToolItem,
  extractAsyncSubagentNotices,
  filterSnapshotSubagentNotices,
  mergeAssistantProcessSnapshot,
  mergeAsyncSubagentNotices,
  recordToolDecisions,
  resumeAssistantMessage,
  isAbortError,
  isActiveRunStatus,
  toHistoryMessages,
  type AssistantStreamKind,
  type ResumeDecision,
  type ThreadRuntime,
} from '../utils/chatRuntime'
import type {
  AgentSummary,
  AsyncSubagentNotice,
  ChannelManagementPage,
  ChatHistorySession,
  ChatStatus,
  InterruptData,
  KnowledgeBase,
  KnowledgePage,
  Message,
  RequestMode,
  ThreadRunListResponse,
  ViewMode,
} from '../utils/types'

/**
 * 从 AG-UI 工具事件中读取工具名称。
 *
 * Args:
 *   event: 当前工具事件。
 *   fallback: 事件未携带名称时使用的占位值。
 */
function getToolCallName(event: AgUiEvent, fallback = 'tool') {
  for (const key of ['toolCallName', 'toolName', 'name'] as const) {
    const value = event[key]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return fallback
}

type RegenerateRequest = {
  assistantMessageId: string
  userMessageId: string
  query: string
  images: import('../utils/chatImages').ChatImage[]
}

type UseChatRuntimeDeps = {
  messages: Message[]
  inputValue: string
  draftImages: import('../utils/chatImages').ChatImage[]
  draftFiles: import('../utils/chatFiles').ChatFile[]
  clearDraftImages: () => void
  selectedModelId: string
  reasoningEffort: string
  runtimeMode: import('../utils/types').AgentRuntimeMode
  onRuntimeModeResolved: (mode: import('../utils/types').AgentRuntimeMode) => void
  setInputValue: Dispatch<SetStateAction<string>>
  sessionId: string
  setSessionId: Dispatch<SetStateAction<string>>
  status: ChatStatus
  setStatus: Dispatch<SetStateAction<ChatStatus>>
  isProcessing: boolean
  setIsProcessing: Dispatch<SetStateAction<boolean>>
  runningThreadIds: string[]
  setRunningThreadIds: Dispatch<SetStateAction<string[]>>
  internetSearch: boolean
  deepThinking: boolean
  skills: import('../utils/types').SkillRecord[]
  selectedDeviceId?: string
  showInterrupt: boolean
  setShowInterrupt: Dispatch<SetStateAction<boolean>>
  interruptData: InterruptData | null
  setInterruptData: Dispatch<SetStateAction<InterruptData | null>>
  toolCallDurations: Record<string, number>
  setToolCallDurations: Dispatch<SetStateAction<Record<string, number>>>
  availableAgents: AgentSummary[]
  aguiApiPath: string
  abortControllerRef: MutableRefObject<AbortController | null>
  activeThreadIdRef: MutableRefObject<string>
  threadRuntimesRef: MutableRefObject<Map<string, ThreadRuntime>>
  messagesRef: MutableRefObject<Message[]>
  streamGenerationRef: MutableRefObject<number>
  switchToThreadRef: MutableRefObject<(threadId: string) => Promise<void>>
  currentRunIdRef: MutableRefObject<string | null>
  currentRunInputRef: MutableRefObject<Record<string, unknown> | null>
  lastEventIdRef: MutableRefObject<string | null>
  toolCallArgsRef: MutableRefObject<Record<string, string>>
  currentAssistantMessageIdRef: MutableRefObject<string | null>
  processedToolCallIdsRef: MutableRefObject<Set<string>>
  lastAssistantStreamEventRef: MutableRefObject<AssistantStreamKind>
  reasoningStartTimeRef: MutableRefObject<number | null>
  toolCallStartTimesRef: MutableRefObject<Record<string, number>>
  reasoningBlockCounterRef: MutableRefObject<number>
  contentBlockCounterRef: MutableRefObject<number>
  requestModeRef: MutableRefObject<RequestMode>
  requestKnowledgeBaseRef: MutableRefObject<KnowledgeBase | null>
  retryActionsRef: MutableRefObject<Map<string, () => void | Promise<void>>>
  setMessagesAndRef: (
    updater: Message[] | ((prev: Message[]) => Message[])
  ) => void
  setThreadRunning: (threadId: string, running: boolean) => void
  getThreadRuntime: (threadId: string) => ThreadRuntime
  syncRuntimeToRefs: (runtime: ThreadRuntime) => void
  syncRuntimeToView: (runtime: ThreadRuntime) => void
  persistActiveRuntime: () => ThreadRuntime | null
  resetActiveChatView: (sessionId: string) => void
  scrollToBottom: () => void
  addMessage: (message: Message) => void
  ensureAssistantMessage: () => string
  updateAssistantMessage: (updater: (message: Message) => Message) => void
  applyAssistantError: (messageId: string | null, error: unknown) => void
  registerRetryAction: (
    messageId: string,
    action: () => void | Promise<void>
  ) => void
  requestJson: <T>(path: string, init?: RequestInit) => Promise<T>
  withAuthHeaders: (headers?: HeadersInit) => HeadersInit
  navigateTo: (
    viewMode: ViewMode,
    knowledgePage?: KnowledgePage,
    channelPage?: ChannelManagementPage,
    replace?: boolean
  ) => void
  knowledgeEnabled: boolean
  knowledgeIndexNames: string[]
  primaryKnowledgeBase: KnowledgeBase | null
  activeChatModeId: string
  setManagementError: (value: string) => void
  textareaRef: MutableRefObject<HTMLTextAreaElement | null>
  loadHistorySessions: () => Promise<void>
  upsertHistorySession: (session: ChatHistorySession) => void
}

export function useChatRuntime(deps: UseChatRuntimeDeps) {
  const {
    messages,
    inputValue,
    setInputValue,
    draftImages,
    draftFiles,
    clearDraftImages,
    selectedModelId,
    reasoningEffort,
    runtimeMode,
    onRuntimeModeResolved,
    sessionId,
    setSessionId,
    status,
    setStatus,
    isProcessing,
    setIsProcessing,
    runningThreadIds,
    setRunningThreadIds,
    internetSearch,
    deepThinking,
    skills,
    selectedDeviceId,
    showInterrupt,
    setShowInterrupt,
    interruptData,
    setInterruptData,
    toolCallDurations,
    setToolCallDurations,
    availableAgents,
    aguiApiPath,
    abortControllerRef,
    activeThreadIdRef,
    threadRuntimesRef,
    messagesRef,
    streamGenerationRef,
    switchToThreadRef,
    currentRunIdRef,
    currentRunInputRef,
    lastEventIdRef,
    toolCallArgsRef,
    currentAssistantMessageIdRef,
    processedToolCallIdsRef,
    lastAssistantStreamEventRef,
    reasoningStartTimeRef,
    toolCallStartTimesRef,
    reasoningBlockCounterRef,
    contentBlockCounterRef,
    requestModeRef,
    requestKnowledgeBaseRef,
    retryActionsRef,
    setMessagesAndRef,
    setThreadRunning,
    getThreadRuntime,
    syncRuntimeToRefs,
    syncRuntimeToView,
    persistActiveRuntime,
    resetActiveChatView,
    scrollToBottom,
    addMessage,
    ensureAssistantMessage,
    updateAssistantMessage,
    applyAssistantError,
    registerRetryAction,
    requestJson,
    withAuthHeaders,
    navigateTo,
    knowledgeEnabled,
    knowledgeIndexNames,
    primaryKnowledgeBase,
    activeChatModeId,
    setManagementError,
    textareaRef,
    loadHistorySessions,
    upsertHistorySession,
  } = deps

  const finishReasoningBlock = useCallback(() => {
    if (reasoningStartTimeRef.current === null) return

    const duration = Math.max(0, Date.now() - reasoningStartTimeRef.current)
    updateAssistantMessage((message) => {
      const reasoningBlocks = message.reasoningBlocks
      if (!reasoningBlocks?.length) return message

      return {
        ...message,
        reasoningBlocks: reasoningBlocks.map((block, index) =>
          index === reasoningBlocks.length - 1 && block.startedAt !== undefined && block.duration === undefined
            ? { ...block, duration } : block
        ),
      }
    })
    reasoningStartTimeRef.current = null
  }, [updateAssistantMessage])

  const finishAssistantDuration = useCallback(() => {
    const finishedAt = Date.now()
    updateAssistantMessage((message) => {
      if (message.duration !== undefined || message.startedAt === undefined) {
        return message
      }
      return {
        ...message,
        duration: Math.max(0, finishedAt - message.startedAt),
      }
    })
  }, [updateAssistantMessage])

  const applyAgUiInterrupt = useCallback(
    (interrupt: AgUiInterrupt) => {
      if (lastAssistantStreamEventRef.current === 'reasoning') {
        finishReasoningBlock()
      }
      const nextInterruptData: InterruptData = {
        interrupt_id: interrupt.interrupt_id,
        action_requests: interrupt.action_requests ?? [],
        review_configs: interrupt.review_configs,
      }
      finishAssistantDuration()
      const pendingToolIds = new Set(messagesRef.current
        .find((message) => message.id === currentAssistantMessageIdRef.current)?.toolData
        ?.filter((tool) => nextInterruptData.action_requests.some((action) => action.name === tool.toolCall.name)
          && !tool.toolOutput?.some((output) => output.kind !== 'decision'))
        .map((tool) => tool.toolCall.id))
      pendingToolIds.forEach((toolCallId) => { delete toolCallStartTimesRef.current[toolCallId] })
      updateAssistantMessage((message) => ({
        ...message,
        toolData: (message.toolData || []).map((tool) => {
          if (!pendingToolIds.has(tool.toolCall.id)) return tool
          return { ...tool, startedAt: undefined, duration: undefined, approvalStatus: 'pending' }
        }),
      }))
      setInterruptData(nextInterruptData)
      setShowInterrupt(true)
      const activeThreadId = activeThreadIdRef.current
      if (activeThreadId) {
        const runtime = getThreadRuntime(activeThreadId)
        runtime.showInterrupt = true
        runtime.interruptData = nextInterruptData
      }
      setIsProcessing(false)
      setStatus('ready')
      lastAssistantStreamEventRef.current = 'interrupt'
    },
    [
      finishReasoningBlock,
      finishAssistantDuration,
      getThreadRuntime,
      updateAssistantMessage,
    ]
  )

  const handleAgUiEvent = useCallback(
    (event: AgUiEvent): 'interrupt' | 'finished' | null => {
      const eventType = event.type

      if (eventType === 'TEXT_MESSAGE_CONTENT' || eventType === 'TEXT_MESSAGE_CHUNK') {
        const delta =
          typeof event.delta === 'string'
            ? event.delta
            : typeof event.content === 'string'
              ? event.content
              : ''
        if (!delta) return null
        if (lastAssistantStreamEventRef.current === 'reasoning') {
          finishReasoningBlock()
        }
        const shouldAppendToLastBlock =
          lastAssistantStreamEventRef.current === 'content'
        updateAssistantMessage((message) => {
          const { contentBlocks, messageItems } = appendContentToken(
            message.contentBlocks,
            message.messageItems,
            delta,
            shouldAppendToLastBlock,
            () => {
              contentBlockCounterRef.current += 1
              return `${message.id}_content_${contentBlockCounterRef.current}`
            }
          )
          return {
            ...message,
            content: `${message.content}${delta}`,
            contentBlocks,
            messageItems,
          }
        })
        lastAssistantStreamEventRef.current = 'content'
        return null
      }

      if (
        eventType === 'THINKING_TEXT_MESSAGE_CONTENT' ||
        eventType === 'REASONING_MESSAGE_CONTENT' ||
        eventType === 'REASONING_MESSAGE_CHUNK'
      ) {
        const delta = typeof event.delta === 'string' ? event.delta
          : typeof event.content === 'string' ? event.content : ''
        if (!delta) return null
        const shouldStartNewBlock =
          lastAssistantStreamEventRef.current !== 'reasoning'
        if (shouldStartNewBlock) {
          reasoningStartTimeRef.current ??= Date.now()
        }
        const reasoningStartedAt = reasoningStartTimeRef.current
        updateAssistantMessage((message) => {
          const { reasoningBlocks, messageItems } = appendReasoningToken(
            message.reasoningBlocks,
            message.messageItems,
            delta,
            shouldStartNewBlock,
            () => {
              reasoningBlockCounterRef.current += 1
              return `${message.id}_reasoning_${reasoningBlockCounterRef.current}`
            },
            message.reasoningContent
          )
          return {
            ...message,
            reasoningBlocks: reasoningBlocks.map((block, index) =>
              index === reasoningBlocks.length - 1 && block.startedAt === undefined
                ? { ...block, startedAt: reasoningStartedAt ?? undefined } : block
            ),
            messageItems,
            reasoningContent: `${message.reasoningContent || ''}${delta}`,
          }
        })
        lastAssistantStreamEventRef.current = 'reasoning'
        return null
      }

      if (eventType === 'STATE_SNAPSHOT' || eventType === 'MESSAGES_SNAPSHOT') {
        const snapshot = event.snapshot as Record<string, unknown> | undefined
        const snapshotMessages = eventType === 'STATE_SNAPSHOT' ? snapshot?.messages : event.messages
        const userMessageId = (currentRunInputRef.current?.messages as Array<{ id: string }> | undefined)?.[0]?.id
        const notices = extractAsyncSubagentNotices(snapshotMessages)
        if (notices.length > 0) {
          setMessagesAndRef((prev) => {
            const relevant = filterSnapshotSubagentNotices(prev, notices)
            return relevant.length > 0 ? mergeAsyncSubagentNotices(prev, relevant) : prev
          })
        }
        updateAssistantMessage((message) => mergeAssistantProcessSnapshot(
          message, snapshotMessages, userMessageId
        ))
        if (eventType === 'STATE_SNAPSHOT') return null
      }

      if (eventType === 'MESSAGES_SNAPSHOT') {
        const snapshotText = getAgUiAssistantSnapshotText(event)
        if (!snapshotText) return null
        updateAssistantMessage((message) => {
          if (message.content === snapshotText) return message
          if (message.content && !snapshotText.startsWith(message.content)) {
            return message
          }
          const missing = snapshotText.slice(message.content.length)
          if (!missing) return message
          const { contentBlocks, messageItems } = appendContentToken(
            message.contentBlocks,
            message.messageItems,
            missing,
            message.content.length > 0,
            () => {
              contentBlockCounterRef.current += 1
              return `${message.id}_content_${contentBlockCounterRef.current}`
            }
          )
          return {
            ...message,
            content: snapshotText,
            contentBlocks,
            messageItems,
          }
        })
        lastAssistantStreamEventRef.current = 'content'
        return null
      }

      if (eventType === 'TOOL_CALL_START') {
        const toolCallId = String(event.toolCallId || '')
        const toolName = getToolCallName(event)
        if (!toolCallId) return null
        if (lastAssistantStreamEventRef.current === 'reasoning') {
          finishReasoningBlock()
        }
        const existingTool = messagesRef.current.find((message) => message.id === currentAssistantMessageIdRef.current)
          ?.toolData?.find((tool) => tool.toolCall.id === toolCallId)
        if (existingTool?.toolOutput?.some((output) => output.kind !== 'decision')) return null
        updateAssistantMessage((message) => {
          const tools = [...(message.toolData || [])]
          if (!tools.some((tool) => tool.toolCall.id === toolCallId)) {
            tools.push({
              toolCall: { id: toolCallId, name: toolName, args: {} },
              toolOutput: [],
              status: 'preparing',
              startedAt: toolCallStartTimesRef.current[toolCallId],
            })
          }
          return {
            ...message,
            toolData: tools,
            messageItems: ensureToolItem(message.messageItems || [], toolCallId),
          }
        })
        lastAssistantStreamEventRef.current = 'tool'
        return null
      }

      if (eventType === 'TOOL_CALL_ARGS') {
        const toolCallId = String(event.toolCallId || '')
        const delta = typeof event.delta === 'string' ? event.delta : ''
        if (!toolCallId || !delta) return null
        const raw = `${toolCallArgsRef.current[toolCallId] || ''}${delta}`
        toolCallArgsRef.current[toolCallId] = raw
        let parsed: Record<string, unknown> = {}
        try {
          const value = JSON.parse(raw) as unknown
          if (value && typeof value === 'object' && !Array.isArray(value)) {
            parsed = value as Record<string, unknown>
          }
        } catch {
          // 工具参数仍是流式 JSON 片段，等待后续 delta 补齐。
        }
        if (Object.keys(parsed).length > 0) {
          updateAssistantMessage((message) => ({
            ...message,
            toolData: (message.toolData || []).map((tool) =>
              tool.toolCall.id === toolCallId
                ? { ...tool, toolCall: { ...tool.toolCall, args: parsed } }
                : tool
            ),
          }))
        }
        return null
      }

      if (eventType === 'TOOL_CALL_RESULT') {
        const toolCallId = String(event.toolCallId || '')
        if (!toolCallId) return null
        if (processedToolCallIdsRef.current.has(toolCallId)) return null
        const currentAssistant = messagesRef.current.find(
          (message) => message.id === currentAssistantMessageIdRef.current
        )
        const currentTool = currentAssistant?.toolData?.find(
          (tool) => tool.toolCall.id === toolCallId
        )
        const toolArgs = currentTool?.toolCall.args || {}
        const toolName = currentTool?.toolCall.name || ''
        const fallbackAgentName = typeof toolArgs.subagent_type === 'string'
          ? toolArgs.subagent_type
          : toolName
        const fallbackTitle = typeof toolArgs.description === 'string'
          ? toolArgs.description
          : typeof toolArgs.query === 'string'
            ? toolArgs.query
            : undefined
        const isSyncTask = toolName === 'task' && toolArgs.execution_mode === 'sync'
        // 以工具结果载荷为准：后台任务句柄（status=started / execution_mode=async）
        // 到达即生成任务通知；不依赖本帧是否已经拿到 TOOL_CALL_START 的参数。
        const resultNotice = isSyncTask
          ? null
          : buildSubagentNoticeFromToolResult(
            toolName,
            event.content,
            fallbackAgentName,
            fallbackTitle
          )
        if (resultNotice) {
          setMessagesAndRef((prev) => mergeAsyncSubagentNotices(prev, [{
            id: 'async_subagent_' + resultNotice.taskId,
            role: 'subagent',
            content: '',
            subagentNotice: resultNotice,
          }]))
        }
        const now = Date.now()
        const startTime = toolCallStartTimesRef.current[toolCallId]
        const toolDuration = startTime !== undefined ? Math.max(0, now - startTime) : undefined
        if (toolDuration !== undefined) {
          setToolCallDurations((prev) => ({
            ...prev,
            [toolCallId]: toolDuration,
          }))
          delete toolCallStartTimesRef.current[toolCallId]
        }
        processedToolCallIdsRef.current.add(toolCallId)
        const normalizedOutput = {
          tool_call_id: toolCallId,
          content: stringifyToolContent(event.content),
        }
        updateAssistantMessage((message) => {
          const tools = [...(message.toolData || [])]
          const existingToolIndex = tools.findIndex(
            (tool) => tool.toolCall.id === toolCallId
          )
          if (existingToolIndex >= 0) {
            const existingTool = tools[existingToolIndex]
            if (
              existingTool.toolOutput?.some(
                (output) => output.content === normalizedOutput.content
              )
            ) {
              if (toolDuration === undefined) return message
              tools[existingToolIndex] = { ...existingTool, duration: toolDuration }
              return { ...message, toolData: tools }
            }
            tools[existingToolIndex] = {
              ...existingTool,
              status: existingTool.status === 'failed' || existingTool.status === 'cancelled'
                ? existingTool.status
                : 'succeeded',
              duration: toolDuration ?? existingTool.duration,
              toolOutput: [
                ...(existingTool.toolOutput || []),
                normalizedOutput,
              ],
            }
          } else {
            tools.push({
              toolCall: {
                id: toolCallId,
                name: getToolCallName(event),
                args: {},
              },
              status: 'succeeded',
              duration: toolDuration,
              toolOutput: [normalizedOutput],
            })
          }
          return {
            ...message,
            toolData: tools,
            messageItems: ensureToolItem(message.messageItems || [], toolCallId),
          }
        })
        lastAssistantStreamEventRef.current = 'tool'
        return null
      }

      if (eventType === 'CUSTOM') {
        const contextCompression = getContextCompression(event)
        if (contextCompression) {
          updateAssistantMessage((message) => ({
            ...message,
            contextCompression,
          }))
          return null
        }
        if (event.name === 'deepclaw_tool_execution_started') {
          const value = event.value as { tool_call_id?: unknown } | undefined
          const toolCallId = value?.tool_call_id
          if (typeof toolCallId !== 'string' || !toolCallId || processedToolCallIdsRef.current.has(toolCallId)) return null
          const startedAt = toolCallStartTimesRef.current[toolCallId] ??= Date.now()
          updateAssistantMessage((message) => ({
            ...message,
            toolData: message.toolData?.map((tool) => tool.toolCall.id === toolCallId
              ? { ...tool, startedAt, status: 'running' }
              : tool),
          }))
          return null
        }
        const finishedTool = get_tool_execution_finished(event)
        if (finishedTool) {
          updateAssistantMessage((message) => ({
            ...message,
            toolData: message.toolData?.map((tool) => tool.toolCall.id === finishedTool.tool_call_id
              ? {
                  ...tool,
                  status: finishedTool.status,
                  ...(finishedTool.error ? { error: finishedTool.error } : {}),
                }
              : tool),
          }))
          return null
        }
        const mcpProgress = getMcpProgress(event)
        if (mcpProgress) {
          updateAssistantMessage((message) => {
            const tools = [...(message.toolData || [])]
            const index = tools.findIndex(
              (tool) => tool.toolCall.id === mcpProgress.toolCallId
            )
            const progress = {
              value: mcpProgress.progress,
              total: mcpProgress.total,
              message: mcpProgress.message,
            }
            if (index >= 0) {
              tools[index] = { ...tools[index], progress, status: 'running' }
            } else {
              tools.push({
                toolCall: {
                  id: mcpProgress.toolCallId,
                  name: 'tool',
                  args: {},
                },
                toolOutput: [],
                status: 'running',
                progress,
              })
            }
            return {
              ...message,
              toolData: tools,
              messageItems: ensureToolItem(
                message.messageItems || [],
                mcpProgress.toolCallId
              ),
            }
          })
          lastAssistantStreamEventRef.current = 'tool'
          return null
        }

        const interrupt = getAgUiInterrupt(event)
        if (interrupt) {
          applyAgUiInterrupt(interrupt)
          return 'interrupt'
        }

        const recommendedQuestions = getRecommendedQuestions(event)
        const assistantMessageId = currentAssistantMessageIdRef.current
        if (recommendedQuestions.length > 0 && assistantMessageId) {
          setMessagesAndRef((prev) =>
            prev.map((message) =>
              message.role === 'ai'
                ? {
                    ...message,
                    recommendedQuestions:
                      message.id === assistantMessageId
                        ? recommendedQuestions
                        : undefined,
                  }
                : message
            )
          )
        }
        return null
      }

      if (eventType === 'REASONING_MESSAGE_END' || eventType === 'REASONING_END' || eventType === 'THINKING_TEXT_MESSAGE_END') {
        finishReasoningBlock()
        lastAssistantStreamEventRef.current = null
        return null
      }

      if (eventType === 'RUN_ERROR') {
        finishReasoningBlock()
        finishAssistantDuration()
        throw new ChatRequestError(
          createChatError(
            'run',
            String(event.message || 'Agent run failed')
          )
        )
      }

      if (eventType === 'RUN_FINISHED') {
        finishReasoningBlock()
        const interrupt = getAgUiInterruptOutcome(event)
        if (interrupt) {
          applyAgUiInterrupt(interrupt)
          return 'interrupt'
        }
        finishAssistantDuration()
        updateAssistantMessage((message) =>
          message.thinkingRequest === 'pending'
            ? { ...message, thinkingRequest: 'completed' }
            : message
        )
        return 'finished'
      }

      return null
    },
    [
      applyAgUiInterrupt,
      finishReasoningBlock,
      finishAssistantDuration,
      setMessagesAndRef,
      updateAssistantMessage,
    ]
  )

  const isCurrentStream = useCallback(
    (threadId: string, generation: number) =>
      activeThreadIdRef.current === threadId &&
      streamGenerationRef.current === generation,
    []
  )

  const refreshAssistantSnapshot = useCallback(
    async (threadId: string, assistantMessageId: string) => {
      if (!threadId || !assistantMessageId) return
      const userMessageId = (currentRunInputRef.current?.messages as Array<{ id: string }> | undefined)?.[0]?.id
      try {
        const response = await requestJson<{ messages?: unknown }>(
          AGUI_THREAD_STATE_API_PATH(threadId)
        )
        const usage = getLatestAssistantTokenUsage(response.messages)
        setMessagesAndRef((prev) =>
          prev.map((message) =>
            message.id === assistantMessageId
              ? { ...mergeAssistantProcessSnapshot(
                  message, response.messages, userMessageId
                ), ...(usage ? { tokenUsage: usage } : {}) }
              : message
          )
        )
      } catch {
        // 快照补齐失败不能影响已经完成的回答和已有流式过程。
      }
    },
    [requestJson, setMessagesAndRef]
  )

  const readEventStream = useCallback(
    async (response: Response, threadId: string, generation: number) => {
      const reader = response.body?.getReader()
      if (!reader) throw new Error('No response body')

      const decoder = new TextDecoder()
      let buffer = ''
      let interrupted = false
      let completed = false
      let stale = false
      let finishedAssistantMessageId = ''

      let pendingText: AgUiSseFrame | undefined
      let renderTimer: ReturnType<typeof setTimeout> | undefined

      /**
       * 应用流式事件并更新重放游标。
       *
       * Args:
       *   frame: 已解析的事件帧。
       */
      const applyFrame = (frame: AgUiSseFrame) => {
        const runtime = getThreadRuntime(threadId)
        const handledEvent = handleAgUiEvent(frame.event)
        if (frame.id) {
          lastEventIdRef.current = frame.id
          runtime.lastEventId = frame.id
        }
        if (handledEvent === 'interrupt') {
          interrupted = true
          runtime.processing = false
          runtime.status = 'ready'
          runtime.messages = messagesRef.current
          setThreadRunning(threadId, false)
        }
        if (handledEvent === 'finished') {
          completed = true
          finishedAssistantMessageId =
            currentAssistantMessageIdRef.current || ''
          runtime.processing = false
          runtime.status = 'ready'
          runtime.messages = messagesRef.current
          setThreadRunning(threadId, false)
          setIsProcessing(false)
          setStatus('ready')
        }
      }

      /** 提交缓冲的正文；切换会话后交由重放继续。 */
      const flushText = () => {
        clearTimeout(renderTimer)
        renderTimer = undefined
        const frame = pendingText
        pendingText = undefined
        if (frame && isCurrentStream(threadId, generation)) applyFrame(frame)
      }

      /**
       * 合并连续正文，保留其他事件与正文的先后顺序。
       *
       * Args:
       *   chunk: 上次未完帧与本次读取的数据。
       */
      const processChunk = (chunk: string) => {
        const parts = chunk.replace(/\r\n/g, '\n').split('\n\n')
        buffer = parts.pop() || ''
        for (const part of parts) {
          if (!isCurrentStream(threadId, generation)) {
            stale = true
            return
          }
          const frame = parseAgUiSseFrame(part)
          if (!frame) continue
          const { type, delta, content } = frame.event
          const text = typeof delta === 'string' ? delta : content
          const isText = type === 'TEXT_MESSAGE_CONTENT' || type === 'TEXT_MESSAGE_CHUNK'
          if (isText && typeof text === 'string' && lastAssistantStreamEventRef.current === 'content') {
            pendingText = {
              id: frame.id ?? pendingText?.id,
              event: { ...frame.event, delta: (pendingText?.event.delta ?? '') + text },
            }
            renderTimer ??= setTimeout(flushText, 32)
          } else {
            flushText()
            applyFrame(frame)
          }
        }
      }

      try {
        while (isCurrentStream(threadId, generation)) {
          const { done, value } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          processChunk(buffer)
          if (completed || stale) break
        }
        stale ||= !isCurrentStream(threadId, generation)
        if (!stale && !completed) {
          buffer += decoder.decode()
          if (buffer.trim()) processChunk(buffer + '\n\n')
        }
      } finally {
        flushText()
        if (completed || stale) await reader.cancel()
      }

      if (completed && !stale && finishedAssistantMessageId) {
        await refreshAssistantSnapshot(threadId, finishedAssistantMessageId)
      }

      return { interrupted, completed, stale }
    },
    [
      getThreadRuntime,
      handleAgUiEvent,
      isCurrentStream,
      refreshAssistantSnapshot,
      setThreadRunning,
    ]
  )

  const handleUnauthorizedResponse = useCallback((response: Response) => {
    if (response.status !== 401) return
    redirectToLogin()
  }, [])

  const subscribeAgUiEvents = useCallback(
    async (
      basePath: string,
      runId: string,
      threadId: string,
      generation: number,
      signal?: AbortSignal
    ) => {
      if (!runId) throw new Error('Run ID missing')
      for (let attempt = 0; attempt < 3; attempt += 1) {
        if (!isCurrentStream(threadId, generation)) {
          return { interrupted: false, completed: false, stale: true }
        }
        const response = await fetch(
          getApiUrl(`${basePath}/${encodeURIComponent(runId)}/events`),
          {
            headers: withAuthHeaders({
              Accept: 'text/event-stream',
              ...(lastEventIdRef.current
                ? { 'Last-Event-ID': lastEventIdRef.current }
                : {}),
            }),
            signal,
          }
        )
        if (!response.ok) {
          handleUnauthorizedResponse(response)
          throw new ChatRequestError(
            await createHttpChatError(response, 'stream')
          )
        }
        const result = await readEventStream(response, threadId, generation)
        if (result.stale || result.completed || result.interrupted) return result
        await new Promise((resolve) => setTimeout(resolve, 300 * (attempt + 1)))
      }
      throw new ChatRequestError(
        createChatError('stream', 'AG-UI 事件流中断，重放次数已用尽')
      )
    },
    [handleUnauthorizedResponse, isCurrentStream, readEventStream, withAuthHeaders]
  )

  const startAgUiRun = useCallback(
    async (
      basePath: string,
      runInput: Record<string, unknown>,
      threadId: string,
      generation: number,
      signal?: AbortSignal
    ) => {
      const createResponse = await fetch(getApiUrl(basePath), {
        method: 'POST',
        headers: withAuthHeaders({
          'Content-Type': 'application/json',
          Accept: 'application/json',
        }),
        body: JSON.stringify(runInput),
        signal,
      })
      if (!createResponse.ok) {
        handleUnauthorizedResponse(createResponse)
        throw new ChatRequestError(
          await createHttpChatError(createResponse, 'http')
        )
      }
      const snapshot = (await createResponse.json()) as { runId?: string }
      const runId = snapshot.runId
      if (!runId) throw new Error('Run ID missing')

      const runtime = getThreadRuntime(threadId)
      runtime.runId = runId
      runtime.basePath = basePath
      runtime.runInput = runInput
      runtime.lastEventId = null
      runtime.processing = true
      runtime.status = 'connecting'
      setThreadRunning(threadId, true)
      void loadHistorySessions()

      if (!isCurrentStream(threadId, generation)) {
        return { interrupted: false, completed: false, stale: true }
      }

      currentRunIdRef.current = runId
      lastEventIdRef.current = null
      return subscribeAgUiEvents(basePath, runId, threadId, generation, signal)
    },
    [
      getThreadRuntime,
      handleUnauthorizedResponse,
      isCurrentStream,
      loadHistorySessions,
      setThreadRunning,
      subscribeAgUiEvents,
      withAuthHeaders,
    ]
  )

  const resumeAgUiRun = useCallback(
    async (
      basePath: string,
      runInput: Record<string, unknown>,
      threadId: string,
      generation: number,
      signal?: AbortSignal
    ) => {
      const runId = currentRunIdRef.current
      if (!runId) throw new Error('当前没有可恢复的 Run')
      const resumeResponse = await fetch(
        getApiUrl(`${basePath}/${encodeURIComponent(runId)}/resume`),
        {
          method: 'POST',
          headers: withAuthHeaders({
            'Content-Type': 'application/json',
            Accept: 'application/json',
          }),
          body: JSON.stringify(runInput),
          signal,
        }
      )
      if (!resumeResponse.ok) {
        handleUnauthorizedResponse(resumeResponse)
        throw new ChatRequestError(
          await createHttpChatError(resumeResponse, 'resume')
        )
      }
      setThreadRunning(threadId, true)
      return subscribeAgUiEvents(basePath, runId, threadId, generation, signal)
    },
    [
      handleUnauthorizedResponse,
      setThreadRunning,
      subscribeAgUiEvents,
      updateAssistantMessage,
      withAuthHeaders,
    ]
  )

  const resumeThreadStream = useCallback(
    async (runtime: ThreadRuntime) => {
      if (!runtime.runId || !runtime.processing) return

      const controller = new AbortController()
      runtime.abortController = controller
      abortControllerRef.current = controller
      const generation = streamGenerationRef.current

      const refreshTerminalState = async (): Promise<boolean> => {
        if (!runtime.runId) return false
        try {
          const snapshot = await requestJson<{ status?: string }>(
            `${runtime.basePath}/${encodeURIComponent(runtime.runId)}`
          )
          if (!snapshot.status || isActiveRunStatus(snapshot.status)) {
            return false
          }
          runtime.processing = false
          runtime.status = snapshot.status === 'error' ? 'error' : 'ready'
          if (activeThreadIdRef.current === runtime.threadId) {
            setIsProcessing(false)
            setStatus(runtime.status)
          }
          setThreadRunning(runtime.threadId, false)
          return true
        } catch {
          return false
        }
      }

      try {
        const result = await subscribeAgUiEvents(
          runtime.basePath,
          runtime.runId,
          runtime.threadId,
          generation,
          controller.signal
        )
        if (result.stale) return
        if (!result.completed && !result.interrupted) {
          if (await refreshTerminalState()) return
          runtime.processing = false
          runtime.status = 'error'
          if (activeThreadIdRef.current === runtime.threadId) {
            setIsProcessing(false)
            setStatus('error')
          }
          setThreadRunning(runtime.threadId, false)
        }
      } catch (error) {
        if (!isAbortError(error)) {
          if (await refreshTerminalState()) return
          runtime.processing = false
          runtime.status = 'error'
          if (activeThreadIdRef.current === runtime.threadId) {
            setIsProcessing(false)
            setStatus('error')
          }
          setThreadRunning(runtime.threadId, false)
        }
      } finally {
        if (runtime.abortController === controller) {
          runtime.abortController = null
        }
      }
    },
    [requestJson, setThreadRunning, subscribeAgUiEvents]
  )

  const switchToThread = useCallback(
    async (targetThreadId: string) => {
      if (targetThreadId === activeThreadIdRef.current) return

      const previousRuntime = persistActiveRuntime()
      streamGenerationRef.current += 1
      previousRuntime?.abortController?.abort()
      if (previousRuntime) {
        previousRuntime.abortController = null
      }
      abortControllerRef.current = null

      const existingRuntime = threadRuntimesRef.current.get(targetThreadId)
      if (existingRuntime) {
        if (existingRuntime.processing && !existingRuntime.runId) {
          existingRuntime.processing = false
          existingRuntime.status = 'ready'
        }
        syncRuntimeToView(existingRuntime)
        setThreadRunning(targetThreadId, existingRuntime.processing)
        if (existingRuntime.processing && existingRuntime.runId) {
          void resumeThreadStream(existingRuntime)
        }
        return
      }

      const runtime = createThreadRuntime(targetThreadId)
      runtime.basePath = aguiApiPath
      threadRuntimesRef.current.set(targetThreadId, runtime)
      syncRuntimeToView(runtime)
      setThreadRunning(targetThreadId, false)

      let stateMessages: unknown = []
      let messageCreatedAt: unknown = undefined
      try {
        const response = await requestJson<{
          messages?: unknown
          message_created_at?: unknown
          runtime_mode?: import('../utils/types').AgentRuntimeMode
        }>(AGUI_THREAD_STATE_API_PATH(targetThreadId))
        stateMessages = response.messages
        messageCreatedAt = response.message_created_at
        if (response.runtime_mode) onRuntimeModeResolved(response.runtime_mode)
      } catch (error) {
        if (!(error instanceof Error) || !error.message.includes('404')) {
          throw error
        }
      }
      const runsResponse = await requestJson<ThreadRunListResponse>(
        AGUI_THREAD_RUNS_API_PATH(targetThreadId)
      )
      const latestRun = runsResponse.items[0]
      const historyCreatedAt =
        latestRun?.updatedAt != null ? latestRun.updatedAt * 1000 : undefined
      runtime.messages = toHistoryMessages(
        stateMessages,
        messageCreatedAt,
        historyCreatedAt
      )
      if (activeThreadIdRef.current === targetThreadId) {
        messagesRef.current = runtime.messages
        setMessagesAndRef(runtime.messages)
      }
      if (latestRun) {
        runtime.agentId = latestRun.agentId
      }
      if (!latestRun || !isActiveRunStatus(latestRun.status)) return

      runtime.runId = latestRun.runId
      runtime.lastEventId = latestRun.lastEventId
      runtime.processing = true
      runtime.status = 'connecting'
      if (activeThreadIdRef.current !== targetThreadId) {
        setThreadRunning(targetThreadId, true)
        return
      }
      if (activeThreadIdRef.current === targetThreadId) {
        syncRuntimeToView(runtime)
      }
      setThreadRunning(targetThreadId, true)
      void resumeThreadStream(runtime)
    },
    [
      aguiApiPath,
      onRuntimeModeResolved,
      persistActiveRuntime,
      requestJson,
      resumeThreadStream,
      setMessagesAndRef,
      setThreadRunning,
      syncRuntimeToView,
    ]
  )

  const hasRunningSubagents = messages.some((message) =>
    message.role === 'subagent'
    && message.subagentNotice
    && !message.subagentNotice.taskId.startsWith('sync:')
    && ['pending', 'running', 'waiting'].includes(message.subagentNotice.status)
  )

  useEffect(() => {
    if (!hasRunningSubagents || !sessionId) return
    let disposed = false
    const poll = async () => {
      try {
        const response = await requestJson<{
          items?: Array<{
            task_id?: unknown
            agent_name?: unknown
            tool_name?: unknown
            title?: unknown
            summary?: unknown
            status?: unknown
            run_id?: unknown
            created_at?: unknown
          }>
        }>(AGUI_BACKGROUND_TASKS_API_PATH(sessionId))
        if (disposed || !Array.isArray(response.items)) return
        const trackedTaskIds = new Set(
          messagesRef.current.flatMap((message) => (
            message.role === 'subagent' && message.subagentNotice
              ? [message.subagentNotice.taskId]
              : []
          ))
        )
        const notices: Message[] = response.items.flatMap((item) => {
          if (!item || typeof item.task_id !== 'string' || !item.task_id) return []
          const status = typeof item.status === 'string' ? item.status : 'unknown'
          if (!trackedTaskIds.has(item.task_id) && !['pending', 'running', 'waiting'].includes(status)) {
            return []
          }
          const notice: AsyncSubagentNotice = {
            taskId: item.task_id,
            agentName: typeof item.agent_name === 'string' ? item.agent_name : 'background_worker',
            status,
            ...(typeof item.tool_name === 'string' && item.tool_name ? { toolName: item.tool_name } : {}),
            ...(typeof item.title === 'string' && item.title ? { title: item.title } : {}),
            ...(typeof item.summary === 'string' && item.summary ? { summary: item.summary } : {}),
            ...(typeof item.run_id === 'string' && item.run_id ? { runId: item.run_id } : {}),
          }
          return [{
            id: 'async_subagent_' + item.task_id,
            role: 'subagent' as const,
            content: '',
            subagentNotice: notice,
          }]
        })
        if (notices.length > 0 && !disposed) {
          setMessagesAndRef((prev) => mergeAsyncSubagentNotices(prev, notices))
        }
      } catch {
        // 状态轮询失败不打断聊天，下一轮继续。
      }
    }
    void poll()
    const timer = window.setInterval(() => {
      void poll()
    }, 2000)
    return () => {
      disposed = true
      window.clearInterval(timer)
    }
  }, [hasRunningSubagents, requestJson, sessionId, setMessagesAndRef])

  useEffect(() => {
    switchToThreadRef.current = switchToThread
  }, [switchToThread])

  const sendMessage = async (
    recommendedQuestion?: string,
    retry?: { images: typeof draftImages; files: typeof draftFiles; modelId: string; effort: string },
    regenerate?: RegenerateRequest,
  ) => {
    const images = regenerate?.images ?? retry?.images ?? (recommendedQuestion === undefined ? draftImages : [])
    const files = regenerate ? [] : retry?.files ?? (recommendedQuestion === undefined ? draftFiles : [])
    const modelId = retry?.modelId ?? selectedModelId
    const effort = retry?.effort ?? reasoningEffort
    const query = (regenerate?.query ?? recommendedQuestion ?? inputValue).trim() || (files.length ? '请查看这些附件。' : images.length ? '请描述这些图片。' : '')
    if (!query || isProcessing || !sessionId) return
    const messageText = regenerate ? query : files.length ? [
      query,
      CHAT_ATTACHMENTS_HEADING,
      ...files.map((file) => {
        const label = file.name
          .replace(/[\\\[\]`*_]/g, '\\$&')
          .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        return `- [${label}](${file.download_url})`
      }),
    ].join('\n\n') : query
    const threadId = sessionId
    const generation = streamGenerationRef.current + 1
    streamGenerationRef.current = generation
    const runtime = getThreadRuntime(threadId)

    const selectedAgentId = runtime.agentId ?? activeChatModeId
    const requestMode: RequestMode = selectedAgentId === KNOWLEDGE_AGENT_ID ? 'rag' : 'agent'
    const knowledgeActive = knowledgeEnabled || requestMode === 'rag'
    if (
      availableAgents.length > 0 &&
      !availableAgents.some((agent) => agent.id === selectedAgentId)
    ) {
      setManagementError(`智能体 ${selectedAgentId} 当前不可用。`)
      return
    }
    if (knowledgeActive && knowledgeIndexNames.length === 0) {
      setManagementError('启用知识库检索后，必须先选择至少一个知识库。')
      navigateTo('knowledge', 'libraries')
      return
    }
    setMessagesAndRef((prev) =>
      prev.map((message) =>
        message.recommendedQuestions
          ? { ...message, recommendedQuestions: undefined }
          : message
      )
    )
    const userMessageId = regenerate ? regenerate.userMessageId : generateMessageId()
    const userMessageCreatedAt = Date.now()
    if (!regenerate) {
      setMessagesAndRef((prev) => prev.filter(
        (message) =>
          message.role !== 'subagent'
          || !message.subagentNotice
          || !['success', 'error', 'timeout', 'cancelled'].includes(message.subagentNotice.status)
      ))
      addMessage({
        id: userMessageId,
        role: 'user',
        content: messageText,
        ...(images.length ? { images } : {}),
        createdAt: userMessageCreatedAt,
      })
      setInputValue('')
      if (recommendedQuestion === undefined) clearDraftImages()
    }

    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto'
    }

    setIsProcessing(true)
    setStatus('connecting')
    setToolCallDurations({})
    setThreadRunning(threadId, true)
    upsertHistorySession({
      session_id: threadId,
      agent_id: selectedAgentId,
      runtime_mode: runtimeMode,
      updated_at: new Date().toISOString(),
      title: query.slice(0, 240),
    })
    runtime.processing = true
    runtime.status = 'connecting'
    runtime.basePath = aguiApiPath
    runtime.agentId = selectedAgentId

    const assistantMessageId = generateMessageId()
    currentAssistantMessageIdRef.current = assistantMessageId
    processedToolCallIdsRef.current.clear()
    lastAssistantStreamEventRef.current = null
    reasoningStartTimeRef.current = null
    toolCallStartTimesRef.current = {}
    toolCallArgsRef.current = {}
    reasoningBlockCounterRef.current = 0
    contentBlockCounterRef.current = 0
    requestModeRef.current = requestMode
    requestKnowledgeBaseRef.current = primaryKnowledgeBase
    const assistantMessage: Message = {
      id: assistantMessageId,
      role: 'ai',
      content: '',
      createdAt: Date.now(),
      toolData: [],
      startedAt: Date.now(),
      thinkingRequest: (deepThinking || effort) ? 'pending' : undefined,
    }
    if (regenerate) {
      setMessagesAndRef((prev) => {
        const userIndex = prev.findIndex(
          (message) => message.id === regenerate.userMessageId
        )
        const kept = userIndex >= 0
          ? prev.slice(0, userIndex + 1)
          : prev.filter((message) => message.id !== regenerate.assistantMessageId)
        const cleaned = kept.filter(
          (message) =>
            message.role !== 'subagent'
            || !message.subagentNotice
            || !['success', 'error', 'timeout', 'cancelled'].includes(message.subagentNotice.status)
        )
        return [...cleaned, assistantMessage]
      })
    } else {
      addMessage(assistantMessage)
    }
    runtime.messages = messagesRef.current
    runtime.assistantMessageId = assistantMessageId
    runtime.requestMode = requestMode
    runtime.requestKnowledgeBase = primaryKnowledgeBase

    abortControllerRef.current = new AbortController()
    runtime.abortController = abortControllerRef.current

    try {
      const state: Record<string, unknown> = {
        internet_search: internetSearch,
        deep_thinking: deepThinking,
        device_id: selectedDeviceId || null,
        // 显式写入空值，覆盖线程里上次持久化的知识库状态，确保关闭时模型看不到检索工具。
        knowledge_enabled: knowledgeActive,
        index_names: knowledgeActive ? knowledgeIndexNames : [],
        selected_skills: extractSelectedSkillNames(
          query,
          availableSkillsForRuntimeMode(runtimeMode, skills),
        ),
      }
      const runInput = createAgUiRunInput({
        agentId: selectedAgentId,
        threadId,
        runId: generateMessageId(),
        messageId: userMessageId,
        query: messageText,
        images,
        modelId,
        reasoningEffort: effort,
        runtimeMode,
        state,
        ...(regenerate
          ? { forwardedProps: { regenerate_user_message_id: regenerate.userMessageId } }
          : {}),
      })
      currentRunInputRef.current = runInput as unknown as Record<string, unknown>
      runtime.runInput = currentRunInputRef.current
      await startAgUiRun(
        runtime.basePath,
        currentRunInputRef.current,
        threadId,
        generation,
        abortControllerRef.current.signal
      )
      if (isCurrentStream(threadId, generation)) {
        setStatus('ready')
      }
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        runtime.processing = false
        runtime.status = 'error'
        setThreadRunning(threadId, false)
        if (isCurrentStream(threadId, generation)) {
          setStatus('error')
          applyAssistantError(assistantMessageId, error)
          registerRetryAction(assistantMessageId, async () => {
            if (regenerate) {
              setMessagesAndRef((prev) =>
                prev.filter((message) => message.id !== assistantMessageId)
              )
              await sendMessage(regenerate.query, { images, files: [], modelId, effort }, regenerate)
              return
            }
            setMessagesAndRef((prev) =>
              prev.filter(
                (message) =>
                  message.id !== userMessageId &&
                  message.id !== assistantMessageId
              )
            )
            await sendMessage(query, { images, files, modelId, effort })
          })
        }
      }
    } finally {
      if (isCurrentStream(threadId, generation)) {
        finishReasoningBlock()
        setIsProcessing(false)
        runtime.processing = false
        runtime.status = 'ready'
        runtime.messages = messagesRef.current
        runtime.lastEventId = lastEventIdRef.current
        runtime.abortController = null
        abortControllerRef.current = null
      }
      void loadHistorySessions()
    }
  }


  /**
   * 重新生成当前最新回答。
   *
   * Args:
   *   assistantMessageId: 需要替换的最新回答消息 ID。
   */
  const regenerateMessage = async (assistantMessageId: string) => {
    if (isProcessing) return
    const currentMessages = messagesRef.current
    const assistantIndex = currentMessages.findIndex(
      (message) => message.id === assistantMessageId && message.role === 'ai'
    )
    if (assistantIndex < 0) return
    const latestAssistantIndex = currentMessages.findLastIndex(
      (message) => message.role === 'ai'
    )
    if (latestAssistantIndex !== assistantIndex) return

    const sourceUser = [...currentMessages.slice(0, assistantIndex)]
      .reverse()
      .find((message) => message.role === 'user')
    if (!sourceUser) return
    const query = sourceUser.content.trim()
    const images = sourceUser.images ?? []
    if (!query && images.length === 0) return

    await sendMessage(
      query,
      { images, files: [], modelId: selectedModelId, effort: reasoningEffort },
      { assistantMessageId, userMessageId: sourceUser.id, query, images },
    )
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void sendMessage()
    }
  }

  /**
   * 发送用户点击的推荐问题。
   *
   * Args:
   * - question: 推荐问题文本。
   */
  const askRecommendedQuestion = (question: string) => {
    if (isProcessing) return

    setInputValue(question)
    void sendMessage(question)
  }

  const abortRequest = () => {
    const runId = currentRunIdRef.current
    const basePath = aguiApiPath
    const threadId = activeThreadIdRef.current
    abortControllerRef.current?.abort()
    abortControllerRef.current = null
    if (threadId) {
      const runtime = getThreadRuntime(threadId)
      runtime.processing = false
      runtime.status = 'ready'
      runtime.abortController = null
      setThreadRunning(threadId, false)
    }
    if (runId) {
      void fetch(getApiUrl(`${basePath}/${encodeURIComponent(runId)}/cancel`), {
        method: 'POST',
        headers: withAuthHeaders(),
      })
    }
  }

  const handleInterruptAction = async (
    decision: 'approve' | 'reject' | 'edit',
    editedActions?: Array<{ name: string; args: Record<string, unknown> }>,
  ) => {
    if (!interruptData || !('action_requests' in interruptData)) return

    const requestMode = requestModeRef.current
    const requestKnowledgeBase = requestKnowledgeBaseRef.current
    const threadId = activeThreadIdRef.current
    const generation = streamGenerationRef.current + 1
    streamGenerationRef.current = generation
    const runtime = getThreadRuntime(threadId)
    if (requestMode === 'rag' && !requestKnowledgeBase) {
      setManagementError('当前中断来自知识库问答，但未找到对应知识库，请重新发起请求。')
      setShowInterrupt(false)
      setInterruptData(null)
      return
    }

    setShowInterrupt(false)
    runtime.showInterrupt = false
    updateAssistantMessage((message) => resumeAssistantMessage(message, Date.now()))
    setIsProcessing(true)
    setStatus('connecting')
    setThreadRunning(threadId, true)
    runtime.processing = true
    runtime.status = 'connecting'
    lastAssistantStreamEventRef.current = null
    abortControllerRef.current = new AbortController()
    runtime.abortController = abortControllerRef.current
    let receivedInterrupt = false

    try {
      const decisions: ResumeDecision[] = (interruptData.action_requests || []).map(
        (action, index) => {
          if (decision === 'edit' && editedActions?.[index]) {
            return {
              type: 'edit',
              edited_action: editedActions[index],
            }
          }
          if (decision === 'reject') {
            return {
              type: 'reject',
              message: `用户拒绝执行工具 ${action.name}。`,
            }
          }
          return { type: 'approve' }
        }
      )

      const baseInput = currentRunInputRef.current
      if (!baseInput) throw new Error('当前没有可恢复的 Run')
      const interruptId = interruptData.interrupt_id
      if (!interruptId) throw new Error('当前中断缺少 interruptId，无法恢复')
      updateAssistantMessage((message) => recordToolDecisions(
        message, interruptData.action_requests, decisions
      ))
      const forwardedProps = {
        ...(baseInput.forwardedProps as Record<string, unknown> | undefined),
      }
      delete forwardedProps.command
      const runInput = {
        ...baseInput,
        forwardedProps,
        resume: [
          {
            interruptId,
            status: 'resolved',
            payload: { decisions },
          },
        ],
      }
      currentRunInputRef.current = runInput
      runtime.runInput = runInput
      const streamResult = await resumeAgUiRun(
        aguiApiPath,
        runInput,
        threadId,
        generation,
        abortControllerRef.current.signal
      )
      receivedInterrupt = streamResult.interrupted
      if (isCurrentStream(threadId, generation)) {
        setStatus('ready')
      }
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        runtime.processing = false
        runtime.status = 'error'
        setThreadRunning(threadId, false)
        if (isCurrentStream(threadId, generation)) {
          setStatus('error')
          const assistantMessageId = currentAssistantMessageIdRef.current
          applyAssistantError(assistantMessageId, error)
          if (assistantMessageId) {
            registerRetryAction(assistantMessageId, () =>
              handleInterruptAction(decision, editedActions)
            )
          }
        }
      }
    } finally {
      if (isCurrentStream(threadId, generation)) {
        finishReasoningBlock()
        setIsProcessing(false)
        runtime.processing = false
        if (runtime.status !== 'error') runtime.status = 'ready'
        setThreadRunning(threadId, false)
        runtime.messages = messagesRef.current
        runtime.lastEventId = lastEventIdRef.current
        runtime.abortController = null
        abortControllerRef.current = null
        if (!receivedInterrupt) {
          setInterruptData(null)
          runtime.interruptData = null
        }
      }
    }
  }

  const handleAskUserResponse = async (answer: string) => {
    if (
      !interruptData ||
      interruptData.action_requests.length !== 1 ||
      interruptData.action_requests[0].name !== 'ask_user'
    ) {
      return
    }

    const requestMode = requestModeRef.current
    const requestKnowledgeBase = requestKnowledgeBaseRef.current
    const threadId = activeThreadIdRef.current
    const generation = streamGenerationRef.current + 1
    streamGenerationRef.current = generation
    const runtime = getThreadRuntime(threadId)
    if (requestMode === 'rag' && !requestKnowledgeBase) {
      setManagementError('当前中断来自知识库问答，但未找到对应知识库，请重新发起请求。')
      setShowInterrupt(false)
      setInterruptData(null)
      return
    }

    setShowInterrupt(false)
    runtime.showInterrupt = false
    updateAssistantMessage((message) => resumeAssistantMessage(message, Date.now()))
    setIsProcessing(true)
    setStatus('connecting')
    setThreadRunning(threadId, true)
    runtime.processing = true
    runtime.status = 'connecting'
    lastAssistantStreamEventRef.current = null
    abortControllerRef.current = new AbortController()
    runtime.abortController = abortControllerRef.current
    let receivedInterrupt = false

    try {
      const baseInput = currentRunInputRef.current
      if (!baseInput) throw new Error('当前没有可恢复的 Run')
      const interruptId = interruptData.interrupt_id
      if (!interruptId) throw new Error('当前中断缺少 interruptId，无法恢复')
      updateAssistantMessage((message) => recordToolDecisions(
        message, interruptData.action_requests, [{ type: 'respond', message: answer }]
      ))
      const forwardedProps = {
        ...(baseInput.forwardedProps as Record<string, unknown> | undefined),
      }
      delete forwardedProps.command
      const runInput = {
        ...baseInput,
        forwardedProps,
        resume: [
          {
            interruptId,
            status: 'resolved',
            payload: {
              decisions: [{ type: 'respond', message: answer }],
            },
          },
        ],
      }
      currentRunInputRef.current = runInput
      runtime.runInput = runInput
      const streamResult = await resumeAgUiRun(
        aguiApiPath,
        runInput,
        threadId,
        generation,
        abortControllerRef.current.signal
      )
      receivedInterrupt = streamResult.interrupted
      if (isCurrentStream(threadId, generation)) {
        setStatus('ready')
      }
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        runtime.processing = false
        runtime.status = 'error'
        setThreadRunning(threadId, false)
        if (isCurrentStream(threadId, generation)) {
          setStatus('error')
          const assistantMessageId = currentAssistantMessageIdRef.current
          applyAssistantError(assistantMessageId, error)
          if (assistantMessageId) {
            registerRetryAction(assistantMessageId, () =>
              handleAskUserResponse(answer)
            )
          }
        }
      }
    } finally {
      if (isCurrentStream(threadId, generation)) {
        finishReasoningBlock()
        setIsProcessing(false)
        runtime.processing = false
        if (runtime.status !== 'error') runtime.status = 'ready'
        setThreadRunning(threadId, false)
        runtime.messages = messagesRef.current
        runtime.lastEventId = lastEventIdRef.current
        runtime.abortController = null
        abortControllerRef.current = null
        if (!receivedInterrupt) {
          setInterruptData(null)
          runtime.interruptData = null
        }
      }
      void loadHistorySessions()
    }
  }



  return {
    sendMessage,
    regenerateMessage,
    handleKeyDown,
    askRecommendedQuestion,
    abortRequest,
    handleInterruptAction,
    handleAskUserResponse,
    switchToThread,
  }
}
