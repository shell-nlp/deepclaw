'use client'

import type { ChatModelOptions, ReasoningChoice, ReasoningEffort } from '../utils/reasoning'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  buildAuthorizationHeaders,
  fetchCurrentActor,
  getActorSnapshot,
  getStoredAuthToken,
  redirectToLogin,
} from '../utils/auth'
import {
  AGUI_AGENTS_API_PATH,
  AGUI_THREAD_COMPACT_API_PATH,
  DEFAULT_AGUI_API_PATH,
  GENERAL_AGENT_ID,
  KNOWLEDGE_AGENT_CAPABILITY,
  RUNTIME_CONFIG_API_PATH,
} from '../utils/constants'
import { generateMessageId, generateSessionId, getApiUrl } from '../utils'
import {
  createThreadRuntime,
  toChatError,
  type ThreadRuntime,
} from '../utils/chatRuntime'
import type {
  AgentGlobalConfig,
  AgentListResponse,
  AgentRuntimeMode,
  AgentSummary,
  ContextCompressionResult,
  ContextCompressionState,
  InterruptData,
  KnowledgeBase,
  Message,
  RequestMode,
} from '../utils/types'
import { useMcpConfig } from './useMcpConfig'
import { useSkills } from './useSkills'
import { useAuthSession } from './useAuthSession'
import { useKnowledgeManagement } from './useKnowledgeManagement'
import { useChatRuntime } from './useChatRuntime'
import { usePageRouting } from './usePageRouting'
import { useHistorySessions } from './useHistorySessions'
import { useDevices } from './useDevices'
import type { ChatImage } from '../utils/chatImages'
import type { ChatFile } from '../utils/chatFiles'

export function useChatPageController() {
  const selectedKnowledgeBaseRef = useRef<KnowledgeBase | null>(null)
  const routing = usePageRouting(selectedKnowledgeBaseRef)
  const {
    viewMode,
    setViewMode,
    channelPage,
    channelNavExpanded,
    systemNavExpanded,
    sidebarCollapsed,
    knowledgePage,
    setKnowledgePage,
    navigateTo,
    handleChannelsNavClick,
    handleSystemNavClick,
    toggleSidebar,
    navigateToKnowledgeView,
  } = routing

  const [messages, setMessages] = useState<Message[]>([])
  const [inputValue, setInputValue] = useState('')
  const [imageDraft, setImageDraft] = useState<{ threadId: string; images: ChatImage[] } | null>(null)
  const [fileDraft, setFileDraft] = useState<{ key: string; files: ChatFile[] } | null>(null)
  const [selectedModelId, setSelectedModelId] = useState('')
  const [chatModels, setChatModels] = useState<ChatModelOptions>({ items: [], default_id: null })
  const [effortSelection, setEffortSelection] = useState<{ modelId: string | null; effort: ReasoningEffort | '' }>({ modelId: null, effort: '' })
  const currentModelId = selectedModelId || chatModels.default_id
  const currentModel = chatModels.items.find(model => model.id === currentModelId)
  const availableEfforts = currentModel?.reasoning_efforts
  const [deepThinking, setDeepThinking] = useState(true)
  const reasoningEffort: ReasoningEffort | '' = effortSelection.modelId === currentModelId && effortSelection.effort &&
    availableEfforts?.includes(effortSelection.effort) ? effortSelection.effort : ''
  const defaultEffort: ReasoningEffort | '' = availableEfforts?.length
    ? (availableEfforts.includes('medium') ? 'medium' : availableEfforts[Math.floor(availableEfforts.length / 2)])
    : ''
  const effectiveReasoningEffort: ReasoningEffort | '' = reasoningEffort || (deepThinking ? defaultEffort : '')
  const reasoningChoice: ReasoningChoice = effectiveReasoningEffort || (deepThinking ? 'on' : 'off')
  const [authReady, setAuthReady] = useState(false)
  const [sessionId, setSessionId] = useState('')
  const [runtimeMode, setRuntimeMode] = useState<AgentRuntimeMode>('standard')
  const [defaultRuntimeMode, setDefaultRuntimeMode] = useState<AgentRuntimeMode>('standard')
  const applyAgentConfig = useCallback((config: AgentGlobalConfig) => {
    setDefaultRuntimeMode(config.runtime_mode)
    if (messagesRef.current.length === 0) {
      setRuntimeMode(config.runtime_mode)
    }
  }, [])
  const draftImages = imageDraft?.threadId === sessionId ? imageDraft.images : []
  const [status, setStatus] = useState<'ready' | 'connecting' | 'error'>('ready')
  const [aguiApiPath, setAguiApiPath] = useState(DEFAULT_AGUI_API_PATH)
  const [availableAgents, setAvailableAgents] = useState<AgentSummary[]>([])
  const [isProcessing, setIsProcessing] = useState(false)
  const [runningThreadIds, setRunningThreadIds] = useState<string[]>([])
  const [showScrollToBottom, setShowScrollToBottom] = useState(false)
  const [internetSearch, setInternetSearch] = useState(false)
  const [showInterrupt, setShowInterrupt] = useState(false)
  const [interruptData, setInterruptData] = useState<InterruptData | null>(null)
  const [toolCallDurations, setToolCallDurations] = useState<Record<string, number>>({})
  const [managementError, setManagementError] = useState('')
  const [managementNotice, setManagementNotice] = useState('')
  const resetUserScopedStateRef = useRef<() => void>(() => {})
  const resetKnowledgeStateRef = useRef<() => void>(() => {})
  const {
    actor,
    setAuthToken,
    accountMenuOpen,
    setAccountMenuOpen,
    adminUsers,
    setAdminUsers,
    loadingAdminUsers,
    userAdminNotice,
    userAdminError,
    actorCapabilities,
    currentUserId,
    applyActorState,
    clearAuthState,
    withAuthHeaders,
    requestJson,
    loadAdminUsers,
    handleLogout,
    openLoginPage,
    createAdminUser,
    updateAdminUserRole,
    updateAdminUserStatus,
    updateAdminUserProfile,
    deleteAdminUser,
    resetAdminUserPassword,
  } = useAuthSession({
    onActorChange: () => resetUserScopedStateRef.current(),
    setManagementNotice,
  })

  const {
    mcpConfigDraft,
    setMcpConfigDraft,
    mcpEnabled,
    mcpNotice,
    mcpError,
    mcpDraftParseResult,
    savedMcpParseResult,
    mcpConfigDirty,
    loading: mcpLoading,
    saving: mcpSaving,
    saveMcpConfig,
    saveMcpServer,
    formatMcpConfig,
    toggleMcpEnabled,
    toggleMcpServer,
    loadMcpExample,
    clearMcpConfig,
  } = useMcpConfig(
    viewMode,
    requestJson,
    actorCapabilities.canManageMcp,
    actor.isGuest,
  )

  const deviceState = useDevices(requestJson, actor)
  useEffect(() => {
    if (viewMode !== 'chat') return
    const abort = new AbortController()
    void requestJson<typeof chatModels>('/api/agui/models', { signal: abort.signal }).then((models) => {
      if (abort.signal.aborted) return
      setChatModels(models)
      setSelectedModelId((id) => models.items.some((item) => item.id === id) ? id : '')
    }).catch(() => {})
    return () => abort.abort()
  }, [requestJson, viewMode])

  const chatContainerRef = useRef<HTMLDivElement>(null)
  const isChatAtBottomRef = useRef(true)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const abortControllerRef = useRef<AbortController | null>(null)
  const activeThreadIdRef = useRef('')
  const threadRuntimesRef = useRef<Map<string, ThreadRuntime>>(new Map())
  const messagesRef = useRef<Message[]>([])
  const streamGenerationRef = useRef(0)
  const switchToThreadRef = useRef<(threadId: string) => Promise<void>>(
    async () => undefined
  )
  const currentRunIdRef = useRef<string | null>(null)
  const currentRunInputRef = useRef<Record<string, unknown> | null>(null)
  const lastEventIdRef = useRef<string | null>(null)
  const toolCallArgsRef = useRef<Record<string, string>>({})
  const currentAssistantMessageIdRef = useRef<string | null>(null)
  const processedToolCallIdsRef = useRef<Set<string>>(new Set())
  const lastAssistantStreamEventRef = useRef<
    'reasoning' | 'content' | 'tool' | 'interrupt' | null
  >(null)
  const reasoningStartTimeRef = useRef<number | null>(null)
  const toolCallStartTimesRef = useRef<Record<string, number>>({})
  const reasoningBlockCounterRef = useRef(0)
  const contentBlockCounterRef = useRef(0)
  const requestModeRef = useRef<RequestMode>('agent')
  const requestKnowledgeBaseRef = useRef<KnowledgeBase | null>(null)
  const retryActionsRef = useRef<Map<string, () => void | Promise<void>>>(
    new Map()
  )

  const setMessagesAndRef = useCallback(
    (updater: Message[] | ((prev: Message[]) => Message[])) => {
      setMessages((prev) => {
        const next =
          typeof updater === 'function'
            ? (updater as (current: Message[]) => Message[])(prev)
            : updater
        messagesRef.current = next
        return next
      })
    },
    []
  )

  const setThreadRunning = useCallback((threadId: string, running: boolean) => {
    setRunningThreadIds((prev) => {
      if (running) {
        return prev.includes(threadId) ? prev : [...prev, threadId]
      }
      return prev.filter((item) => item !== threadId)
    })
  }, [])

  const getThreadRuntime = useCallback((threadId: string): ThreadRuntime => {
    const existing = threadRuntimesRef.current.get(threadId)
    if (existing) return existing
    const runtime = createThreadRuntime(threadId)
    threadRuntimesRef.current.set(threadId, runtime)
    return runtime
  }, [])

  const syncRuntimeToRefs = useCallback((runtime: ThreadRuntime) => {
    currentRunIdRef.current = runtime.runId
    currentRunInputRef.current = runtime.runInput
    lastEventIdRef.current = runtime.lastEventId
    currentAssistantMessageIdRef.current = runtime.assistantMessageId
    processedToolCallIdsRef.current = new Set(runtime.processedToolCallIds)
    lastAssistantStreamEventRef.current = runtime.lastAssistantStreamEvent
    reasoningStartTimeRef.current = runtime.reasoningStartTime
    toolCallStartTimesRef.current = { ...runtime.toolCallStartTimes }
    toolCallArgsRef.current = { ...runtime.toolCallArgs }
    reasoningBlockCounterRef.current = runtime.reasoningBlockCounter
    contentBlockCounterRef.current = runtime.contentBlockCounter
    requestModeRef.current = runtime.requestMode
    requestKnowledgeBaseRef.current = runtime.requestKnowledgeBase
    abortControllerRef.current = runtime.abortController
  }, [])

  const syncRuntimeToView = useCallback(
    (runtime: ThreadRuntime) => {
      activeThreadIdRef.current = runtime.threadId
      messagesRef.current = runtime.messages
      setSessionId(runtime.threadId)
      setMessagesAndRef(runtime.messages)
      setStatus(runtime.status)
      setIsProcessing(runtime.processing)
      setShowInterrupt(runtime.showInterrupt)
      setInterruptData(runtime.interruptData)
      setToolCallDurations(runtime.toolCallDurations)
      syncRuntimeToRefs(runtime)
      if (typeof window !== 'undefined') {
        localStorage.setItem('rag_chat_session_id', runtime.threadId)
      }
    },
    [setMessagesAndRef, syncRuntimeToRefs]
  )

  const persistActiveRuntime = useCallback((): ThreadRuntime | null => {
    const threadId = activeThreadIdRef.current
    if (!threadId) return null
    const runtime = getThreadRuntime(threadId)
    runtime.messages = messagesRef.current
    runtime.runId = currentRunIdRef.current
    runtime.runInput = currentRunInputRef.current
    runtime.lastEventId = lastEventIdRef.current
    runtime.showInterrupt = showInterrupt
    runtime.interruptData = interruptData
    runtime.toolCallDurations = toolCallDurations
    runtime.assistantMessageId = currentAssistantMessageIdRef.current
    runtime.processedToolCallIds = Array.from(processedToolCallIdsRef.current)
    runtime.lastAssistantStreamEvent = lastAssistantStreamEventRef.current
    runtime.reasoningStartTime = reasoningStartTimeRef.current
    runtime.toolCallStartTimes = { ...toolCallStartTimesRef.current }
    runtime.toolCallArgs = { ...toolCallArgsRef.current }
    runtime.reasoningBlockCounter = reasoningBlockCounterRef.current
    runtime.contentBlockCounter = contentBlockCounterRef.current
    runtime.requestMode = requestModeRef.current
    runtime.requestKnowledgeBase = requestKnowledgeBaseRef.current
    runtime.abortController = abortControllerRef.current
    return runtime
  }, [
    getThreadRuntime,
    interruptData,
    showInterrupt,
    toolCallDurations,
  ])

  const resetActiveChatView = useCallback(
    (nextSessionId: string) => {
      activeThreadIdRef.current = nextSessionId
      messagesRef.current = []
      setSessionId(nextSessionId)
      setMessagesAndRef([])
      setShowInterrupt(false)
      setInterruptData(null)
      setToolCallDurations({})
      setRuntimeMode(defaultRuntimeMode)
      setStatus('ready')
      setIsProcessing(false)
      currentRunIdRef.current = null
      currentRunInputRef.current = null
      lastEventIdRef.current = null
      currentAssistantMessageIdRef.current = null
      processedToolCallIdsRef.current.clear()
      lastAssistantStreamEventRef.current = null
      reasoningStartTimeRef.current = null
      toolCallStartTimesRef.current = {}
      toolCallArgsRef.current = {}
      reasoningBlockCounterRef.current = 0
      contentBlockCounterRef.current = 0
      requestModeRef.current = 'agent'
      requestKnowledgeBaseRef.current = null
      abortControllerRef.current = null
      isChatAtBottomRef.current = true
      setShowScrollToBottom(false)
      if (typeof window !== 'undefined') {
        localStorage.setItem('rag_chat_session_id', nextSessionId)
      }
    },
    [defaultRuntimeMode, setMessagesAndRef]
  )


  const scrollToBottom = useCallback(() => {
    if (chatContainerRef.current && isChatAtBottomRef.current) {
      chatContainerRef.current.scrollTop = chatContainerRef.current.scrollHeight
    }
  }, [])

  /**
   * 记录用户是否仍停留在聊天记录底部附近，以决定是否继续自动滚动。
   *
   * Args:
   * - 无。
   */
  const handleChatScroll = useCallback(() => {
    const container = chatContainerRef.current
    if (!container) return

    const distanceToBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight
    const atBottom = distanceToBottom <= 24
    isChatAtBottomRef.current = atBottom
    setShowScrollToBottom(!atBottom)
  }, [])

  /** 点击回到底部浮标时直接跳到最后一条消息，并恢复自动跟随。 */
  const jumpToChatBottom = useCallback(() => {
    const container = chatContainerRef.current
    if (!container) return
    isChatAtBottomRef.current = true
    container.scrollTop = container.scrollHeight
    setShowScrollToBottom(false)
  }, [])

  const clearChat = useCallback(() => {
    const previousRuntime = persistActiveRuntime()
    streamGenerationRef.current += 1
    previousRuntime?.abortController?.abort()
    if (previousRuntime) {
      previousRuntime.abortController = null
    }
    abortControllerRef.current = null

    const nextSessionId = generateSessionId()
    resetActiveChatView(nextSessionId)
    getThreadRuntime(nextSessionId)
    setThreadRunning(nextSessionId, false)
  }, [
    getThreadRuntime,
    persistActiveRuntime,
    resetActiveChatView,
    setThreadRunning,
  ])

  const resetAllRuntimesAndChat = useCallback(() => {
    streamGenerationRef.current += 1
    abortControllerRef.current?.abort()
    threadRuntimesRef.current.forEach((runtime) => runtime.abortController?.abort())
    threadRuntimesRef.current.clear()
    setRunningThreadIds([])
    const nextSessionId = generateSessionId()
    resetActiveChatView(nextSessionId)
    getThreadRuntime(nextSessionId)
  }, [getThreadRuntime, resetActiveChatView])

  const resetUserScopedState = useCallback(() => {
    resetKnowledgeStateRef.current()
    setAdminUsers([])
    resetAllRuntimesAndChat()
  }, [resetAllRuntimesAndChat])

  resetUserScopedStateRef.current = resetUserScopedState

  const {
    skills,
    loadingSkills,
    uploadingSkills,
    skillNotice,
    skillError,
    skillUploadInputRef,
    openSkillUploadDialog,
    handleUploadSkill,
    deleteSkill,
    toggleSkill,
  } = useSkills(requestJson)

  const addMessage = useCallback((message: Message) => {
    setMessagesAndRef((prev) => {
      const existing = prev.find((item) => item.id === message.id)
      if (existing) {
        return prev.map((item) =>
          item.id === message.id ? { ...item, ...message } : item
        )
      }
      return [...prev, message]
    })
  }, [setMessagesAndRef])

  const ensureAssistantMessage = useCallback(() => {
    let assistantMessageId = currentAssistantMessageIdRef.current
    if (!assistantMessageId) {
      assistantMessageId = generateMessageId()
      currentAssistantMessageIdRef.current = assistantMessageId
      addMessage({
        id: assistantMessageId,
        role: 'ai',
        content: '',
        createdAt: Date.now(),
        toolData: [],
        startedAt: Date.now(),
      })
    }
    return assistantMessageId
  }, [addMessage])

  const updateAssistantMessage = useCallback(
    (updater: (message: Message) => Message) => {
      const assistantMessageId = ensureAssistantMessage()
      setMessagesAndRef((prev) =>
        prev.map((item) => (item.id === assistantMessageId ? updater(item) : item))
      )
    },
    [ensureAssistantMessage, setMessagesAndRef]
  )

  const applyAssistantError = useCallback(
    (messageId: string | null, error: unknown) => {
      const targetId = messageId ?? currentAssistantMessageIdRef.current
      if (!targetId) return
      const chatError = toChatError(error)
      const finishedAt = Date.now()
      setMessagesAndRef((prev) =>
        prev.map((message) => {
          if (message.id !== targetId) return message
          return {
            ...message,
            error: chatError,
            duration:
              message.duration ??
              (message.startedAt !== undefined
                ? Math.max(0, finishedAt - message.startedAt)
                : undefined),
          }
        })
      )
    },
    [setMessagesAndRef]
  )

  const registerRetryAction = useCallback(
    (messageId: string, action: () => void | Promise<void>) => {
      retryActionsRef.current.set(messageId, action)
    },
    []
  )

  const handleRetryMessage = useCallback(
    async (messageId: string) => {
      const action = retryActionsRef.current.get(messageId)
      if (!action) return
      retryActionsRef.current.delete(messageId)
      setMessagesAndRef((prev) =>
        prev.map((message) =>
          message.id === messageId ? { ...message, error: undefined } : message
        )
      )
      await action()
    },
    [setMessagesAndRef]
  )

  useEffect(() => {
    if (typeof window === 'undefined') return

    const storedToken = getStoredAuthToken()
    if (!storedToken) {
      // 已取消游客模式：没有登录令牌时直接跳转登录页，不再请求业务接口
      redirectToLogin()
      return
    }

    const auth_headers = buildAuthorizationHeaders(storedToken)
    const freshSessionId = generateSessionId()
    localStorage.setItem('rag_chat_session_id', freshSessionId)
    activeThreadIdRef.current = freshSessionId
    messagesRef.current = []
    setSessionId(freshSessionId)
    getThreadRuntime(freshSessionId)
    // 按后端 runtime-config 获取统一 AG-UI 路径与可用智能体
    void fetch(getApiUrl(RUNTIME_CONFIG_API_PATH), { headers: auth_headers })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`runtime-config HTTP ${response.status}`)
        }
        return (await response.json()) as {
          agui_runs_path?: string
          agent_config?: AgentGlobalConfig
        }
      })
      .then((config) => {
        if (config.agui_runs_path) {
          setAguiApiPath(config.agui_runs_path)
        }
        if (config.agent_config) {
          applyAgentConfig(config.agent_config)
        }
      })
      .catch(() => {
        // 拉取失败时回退默认统一路径，避免阻塞聊天
        setAguiApiPath(DEFAULT_AGUI_API_PATH)
      })

    void fetch(getApiUrl(AGUI_AGENTS_API_PATH), { headers: auth_headers })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`agents HTTP ${response.status}`)
        }
        return (await response.json()) as AgentListResponse
      })
      .then((response) => setAvailableAgents(response.items))
      .catch(() => setAvailableAgents([]))

    setAuthToken(storedToken)
    const cachedActor = getActorSnapshot(storedToken)
    if (cachedActor) {
      applyActorState(cachedActor)
      setAuthReady(true)
      return
    }
    void fetchCurrentActor(storedToken)
      .then((nextActor) => {
        applyActorState(nextActor)
        setAuthReady(true)
      })
      .catch(() => {
        clearAuthState('登录状态已失效，请重新登录。')
        redirectToLogin()
      })
  }, [applyActorState, applyAgentConfig, clearAuthState, getThreadRuntime])

  useEffect(() => {
    messagesRef.current = messages
  }, [messages])





  /**
   * 切换侧边导航的展开状态，为聊天主区域腾出更多空间。
   *
   * Args:
   * - 无。
   */




  const history = useHistorySessions({
    requestJson,
    sessionId,
    runningThreadIds,
    switchToThreadRef,
    navigateTo,
    scrollToBottom,
    threadRuntimesRef,
    setThreadRunning,
    streamGenerationRef,
    abortControllerRef,
    resetActiveChatView,
    getThreadRuntime,
    onRuntimeModeChange: setRuntimeMode,
  })
  const {
    historySessions,
    upsertHistorySession,
    historyExpanded,
    setHistoryExpanded,
    historyLoading,
    historyLoadingSessionId,
    historyError,
    loadHistorySessions,
    openHistorySession,
    deleteHistorySession,
  } = history
  const knowledge = useKnowledgeManagement({
    requestJson,
    currentUserId,
    clearChat,
    navigateTo,
    setViewMode,
    setKnowledgePage,
    setManagementNotice,
    setManagementError,
    knowledgePage,
    channelPage,
    requestKnowledgeBaseRef,
  })
  const {
    selectedKnowledgeBaseIds,
    knowledgeBaseOptions,
    knowledgePickerOpen,
    loadingKnowledgeBaseOptions,
    knowledgeBases,
    knowledgeBaseTotal,
    knowledgeBasePage,
    setKnowledgeBasePage,
    knowledgeBaseSearchInput,
    setKnowledgeBaseSearchInput,
    setKnowledgeBaseSearch,
    selectedKnowledgeBaseId,
    selectedKnowledgeBase,
    checkedKnowledgeBaseIds,
    documents,
    uploadTasks,
    documentTotal,
    documentPage,
    setDocumentPage,
    documentSearchInput,
    setDocumentSearchInput,
    setDocumentSearch,
    checkedDocumentIds,
    selectedDocumentDetail,
    documentChunkPage,
    setDocumentChunkPage,
    loadingDocumentDetail,
    knowledgeBaseName,
    setKnowledgeBaseName,
    knowledgeBaseDescription,
    setKnowledgeBaseDescription,
    showCreateKnowledgeBaseModal,
    setShowCreateKnowledgeBaseModal,
    loadingDocuments,
    savingKnowledgeBase,
    uploadingDocuments,
    deletingBulk,
    uploadInputRef,
    handleKnowledgePickerOpenChange,
    handleKnowledgeSelectionChange,
    knowledgeEnabled,
    handleKnowledgeEnabledChange,
    knowledgeIndexNames,
    primaryKnowledgeBase,
    openKnowledgeBaseLibrary,
    openDocumentDetail,
    createKnowledgeBase,
    updateKnowledgeBase,
    deleteKnowledgeBase,
    bulkDeleteKnowledgeBases,
    openUploadDialog,
    handleUploadFiles,
    retryUploadTask,
    deleteUploadTask,
    updateDocumentChunk,
    renameDocument,
    deleteDocument,
    bulkDeleteDocuments,
    toggleKnowledgeBaseChecked,
    toggleDocumentChecked,
    knowledgeBasePageTotal,
    documentPageTotal,
    documentChunkPageTotal,
    visibleChunkTotal,
  } = knowledge
  selectedKnowledgeBaseRef.current = knowledge.selectedKnowledgeBase
  resetKnowledgeStateRef.current = knowledge.resetKnowledgeState
  const activeChatModeId = useMemo(() => {
    const generalAgent =
      availableAgents.find((agent) => agent.default) ??
      availableAgents.find(
        (agent) => !agent.capabilities.includes(KNOWLEDGE_AGENT_CAPABILITY)
      )
    return generalAgent?.id ?? GENERAL_AGENT_ID
  }, [availableAgents])
  useEffect(() => {
    const frame = requestAnimationFrame(scrollToBottom)
    return () => cancelAnimationFrame(frame)
  }, [messages, showInterrupt, interruptData, scrollToBottom])


  /**
   * 将当前思考块的耗时写入对应的消息块。
   *
   * Args:
   * - 无。
   */

  const runtime = useChatRuntime({
    messages,
    inputValue,
    draftImages,
    draftFiles: actorCapabilities.canReadChatFiles && fileDraft?.key === `${actor.userId}/${sessionId}` ? fileDraft.files : [],
    clearDraftImages: () => {
      setImageDraft(null)
      setFileDraft(null)
    },
    selectedModelId,
    reasoningEffort: effectiveReasoningEffort,
    runtimeMode,
    onRuntimeModeResolved: setRuntimeMode,
    setInputValue,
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
    selectedDeviceId: deviceState.selectedDeviceId,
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
  })
  const {
    sendMessage,
    regenerateMessage,
    handleKeyDown,
    askRecommendedQuestion,
    abortRequest,
    handleInterruptAction,
    handleAskUserResponse,
  } = runtime
  const chatDisabled = !actorCapabilities.canUseChat || (knowledgeEnabled && knowledgeIndexNames.length === 0)
  /**
   * 手动压缩当前 Thread 的上下文。
   *
   * Args:
   *   无。
   */
  const compactContext = useCallback(async (): Promise<ContextCompressionState> => {
    if (isProcessing || !sessionId) return { status: 'failed' }
    const params = new URLSearchParams()
    if (selectedModelId) params.set('modelId', selectedModelId)
    if (effectiveReasoningEffort) params.set('reasoningEffort', effectiveReasoningEffort)
    const query = params.size ? `?${params.toString()}` : ''
    try {
      const result = await requestJson<ContextCompressionResult>(
        `${AGUI_THREAD_COMPACT_API_PATH(sessionId)}${query}`,
        { method: 'POST' },
      )
      return {
        status: result.compacted ? 'completed' : 'unchanged',
        beforeTokens: result.before_tokens,
        afterTokens: result.after_tokens,
      }
    } catch {
      return { status: 'failed' }
    }
  }, [
    effectiveReasoningEffort,
    isProcessing,
    requestJson,
    selectedModelId,
    sessionId,
  ])

  return {
    authReady,
    deviceState,
    viewMode,
    channelPage,
    channelNavExpanded,
    systemNavExpanded,
    sidebarCollapsed,
    knowledgePage,
    messages,
    inputValue,
    setInputValue,
    draftImages,
    setDraftImages: (images: ChatImage[]) => setImageDraft({ threadId: sessionId, images }),
    draftFiles: actorCapabilities.canReadChatFiles && fileDraft?.key === `${actor.userId}/${sessionId}` ? fileDraft.files : [],
    setDraftFiles: (files: ChatFile[]) => setFileDraft({ key: `${actor.userId}/${sessionId}`, files }),
    chatModels,
    selectedModelId,
    reasoningChoice,
    setSelectedModelId,
    setReasoningChoice: (choice: ReasoningChoice) => {
      setDeepThinking(choice !== 'off')
      const effort = choice === 'on' || choice === 'off' ? '' : choice
      setEffortSelection({ modelId: currentModelId, effort })
    },
    sessionId,
    runtimeMode,
    onAgentConfigSaved: applyAgentConfig,
    historySessions,
    historyExpanded,
    setHistoryExpanded,
    historyLoading,
    historyLoadingSessionId,
    historyError,
    status,
    isProcessing,
    runningThreadIds,
    internetSearch,
    setInternetSearch,
    knowledgeEnabled,
    selectedKnowledgeBaseIds,
    knowledgeBaseOptions,
    knowledgePickerOpen,
    loadingKnowledgeBaseOptions,
    showInterrupt,
    interruptData,
    toolCallDurations,
    actor,
    accountMenuOpen,
    setAccountMenuOpen,
    adminUsers,
    loadingAdminUsers,
    userAdminNotice,
    userAdminError,
    knowledgeBases,
    knowledgeBaseTotal,
    knowledgeBasePage,
    setKnowledgeBasePage,
    knowledgeBaseSearchInput,
    setKnowledgeBaseSearchInput,
    setKnowledgeBaseSearch,
    selectedKnowledgeBaseId,
    selectedKnowledgeBase,
    checkedKnowledgeBaseIds,
    documents,
    uploadTasks,
    documentTotal,
    documentPage,
    setDocumentPage,
    documentSearchInput,
    setDocumentSearchInput,
    setDocumentSearch,
    checkedDocumentIds,
    selectedDocumentDetail,
    documentChunkPage,
    setDocumentChunkPage,
    loadingDocumentDetail,
    knowledgeBaseName,
    setKnowledgeBaseName,
    knowledgeBaseDescription,
    setKnowledgeBaseDescription,
    showCreateKnowledgeBaseModal,
    setShowCreateKnowledgeBaseModal,
    mcpConfigDraft,
    setMcpConfigDraft,
    mcpEnabled,
    mcpLoading,
    mcpSaving,
    mcpNotice,
    mcpError,
    skills,
    loadingSkills,
    uploadingSkills,
    skillNotice,
    skillError,
    managementError,
    managementNotice,
    loadingDocuments,
    savingKnowledgeBase,
    uploadingDocuments,
    deletingBulk,
    chatContainerRef,
    textareaRef,
    uploadInputRef,
    skillUploadInputRef,
    currentAssistantMessageIdRef,
    actorCapabilities,
    currentUserId,
    mcpDraftParseResult,
    savedMcpParseResult,
    mcpConfigDirty,
    handleChatScroll,
    showScrollToBottom,
    jumpToChatBottom,
    clearChat,
    compactContext,
    requestJson,
    handleRetryMessage,
    withAuthHeaders,
    navigateTo,
    openHistorySession,
    deleteHistorySession,
    handleChannelsNavClick,
    handleSystemNavClick,
    toggleSidebar,
    navigateToKnowledgeView,
    loadAdminUsers,
    handleKnowledgePickerOpenChange,
    handleKnowledgeSelectionChange,
    handleKnowledgeEnabledChange,
    saveMcpConfig,
    saveMcpServer,
    formatMcpConfig,
    toggleMcpEnabled,
    toggleMcpServer,
    loadMcpExample,
    clearMcpConfig,
    handleLogout,
    openLoginPage,
    createAdminUser,
    updateAdminUserRole,
    updateAdminUserStatus,
    updateAdminUserProfile,
    deleteAdminUser,
    resetAdminUserPassword,
    openSkillUploadDialog,
    handleUploadSkill,
    deleteSkill,
    toggleSkill,
    openKnowledgeBaseLibrary,
    openDocumentDetail,
    createKnowledgeBase,
    updateKnowledgeBase,
    deleteKnowledgeBase,
    bulkDeleteKnowledgeBases,
    openUploadDialog,
    handleUploadFiles,
    retryUploadTask,
    deleteUploadTask,
    updateDocumentChunk,
    renameDocument,
    deleteDocument,
    bulkDeleteDocuments,
    sendMessage,
    regenerateMessage,
    handleKeyDown,
    askRecommendedQuestion,
    abortRequest,
    handleInterruptAction,
    handleAskUserResponse,
    toggleKnowledgeBaseChecked,
    toggleDocumentChecked,
    knowledgeBasePageTotal,
    documentPageTotal,
    documentChunkPageTotal,
    visibleChunkTotal,
    chatDisabled,
  }
}
