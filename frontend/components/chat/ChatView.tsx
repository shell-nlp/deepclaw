'use client'

import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode, type Ref } from 'react'

import styles from '../ChatInterface.module.css'
import file_icon from './shared/FileFormatIcon.module.css'
import { InterruptPanel } from './interrupt/InterruptPanel'
import type { InterruptEditedAction } from './interrupt/utils'
import {
  AsyncSubagentDock,
  type AsyncSubagentItem,
} from './cards/AsyncSubagentDock'
import { AssistantMessageBody } from './cards/AssistantMessageBody'
import { ContextCompressionNotice } from './cards/ContextCompressionNotice'
import { MessageActions } from './cards/MessageActions'
import { ComposerSkillChip } from './shared/ComposerSkillChip'
import {
  SlashCommandMenu,
  availableSkillsForRuntimeMode,
  filterSlashMenuItems,
  replaceSlashQuery,
  splitLeadingSkillTokens,
  withLeadingSkillTokens,
  type SlashCommand,
  type SlashMenuItem,
} from './shared/SlashCommandMenu'
import { UserMessageBody } from './cards/UserMessageBody'
import { useMessageFeedback } from './hooks/useMessageFeedback'
import { splitChatAttachments } from './utils/chatFiles'
import { ChatModelPicker } from './shared/ChatModelPicker'
import type { ChatModelOptions, ReasoningChoice } from './utils/reasoning'
import { DevicePicker } from './shared/DevicePicker'
import { CHAT_IMAGE_TYPES, readChatImage, type ChatImage } from './utils/chatImages'
import { CHAT_FILE_TYPES, uploadChatFile, type ChatFile } from './utils/chatFiles'
import type { RequestJson } from './management/schedules'
import type { ClientDevice } from './hooks/useDevices'
import {
  KnowledgeBasePicker,
} from './shared/KnowledgeBasePicker'
import type {
  AgentRuntimeMode,
  ChatStatus,
  ContextCompressionState,
  InterruptData,
  KnowledgeBase,
  Message,
  SkillRecord,
} from './utils/types'

function formatMessageTime(msg: Message): string {
  const timestamp = msg.createdAt ?? msg.startedAt
  return new Date(timestamp ?? Date.now()).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
  })
}

interface ComposerToggleProps {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
}

/**
 * 渲染输入框底部的能力开关胶囊。
 *
 * Args:
 *   label: 开关文案。
 *   checked: 开关是否开启。
 *   onChange: 开关状态变更回调。
 */
function ComposerToggle({ label, checked, onChange }: ComposerToggleProps) {
  return (
    <label className={styles.toggle}>
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      <svg aria-hidden="true" className={styles.toggleIcon} fill="none" viewBox="0 0 24 24"
        stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.7">
        <circle cx="12" cy="12" r="8" />
        <path d="M4.3 12h15.4" />
        <path d="M12 4c2.3 2.6 2.3 13.4 0 16-2.3-2.6-2.3-13.4 0-16z" />
      </svg>
      <span className={styles.toggleLabel}>{label}</span>
    </label>
  )
}

interface ChatViewProps {
  notifications?: ReactNode
  devices?: ClientDevice[]
  selectedDeviceId?: string
  onDeviceChange?: (id: string) => void
  messages: Message[]
  status: ChatStatus
  isProcessing: boolean
  sessionId: string
  runtimeMode: AgentRuntimeMode
  knowledgeEnabled: boolean
  knowledgeBaseOptions: KnowledgeBase[]
  selectedKnowledgeBaseIds: string[]
  knowledgePickerOpen: boolean
  loadingKnowledgeBaseOptions: boolean
  skills?: SkillRecord[]
  showInterrupt: boolean
  interruptData: InterruptData | null
  inputValue: string
  draftImages: ChatImage[]
  draftFiles: ChatFile[]
  onDraftFilesChange: (files: ChatFile[]) => void
  fileDraftKey: string
  canAttachFiles: boolean
  canReadFiles: boolean
  requestJson: RequestJson
  withAuthHeaders: () => HeadersInit
  onDraftImagesChange: (images: ChatImage[]) => void
  chatModels: ChatModelOptions
  reasoningChoice: ReasoningChoice
  onReasoningChoiceChange: (choice: ReasoningChoice) => void
  selectedModelId: string
  onModelChange: (id: string) => void
  chatDisabled: boolean
  canUseChat: boolean
  internetSearch: boolean
  currentAssistantMessageId: string | null
  chatContainerRef: Ref<HTMLDivElement>
  onChatScroll: () => void
  showScrollToBottom?: boolean
  onJumpToBottom?: () => void
  textareaRef: Ref<HTMLTextAreaElement>
  toolCallDurations?: Record<string, number>
  onClearChat: () => void
  onInterruptAction: (
    decision: 'approve' | 'reject' | 'edit',
    editedActions?: InterruptEditedAction[]
  ) => void | Promise<void>
  onAskUserResponse: (answer: string) => void | Promise<void>
  onInputChange: (value: string) => void
  onKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => void
  onKnowledgePickerOpenChange: (open: boolean) => void
  onKnowledgeSelectionChange: (ids: string[]) => void
  onKnowledgeEnabledChange: (enabled: boolean) => void
  onInternetSearchChange: (checked: boolean) => void
  onNavigateToKnowledge: () => void
  onNavigateToFiles: () => void
  onAbortRequest: () => void
  onSendMessage: () => void | Promise<void>
  onCompactContext: () => Promise<ContextCompressionState>
  onRegenerateMessage: (messageId: string) => void | Promise<void>
  onRecommendedQuestion: (question: string) => void | Promise<void>
  onRetryMessage: (messageId: string) => void | Promise<void>
}

export function ChatView({
  notifications,
  devices = [],
  selectedDeviceId = '',
  onDeviceChange,
  messages,
  status,
  isProcessing,
  sessionId,
  runtimeMode,
  knowledgeEnabled,
  knowledgeBaseOptions,
  selectedKnowledgeBaseIds,
  knowledgePickerOpen,
  loadingKnowledgeBaseOptions,
  skills = [],
  showInterrupt,
  interruptData,
  inputValue,
  draftImages,
  draftFiles,
  onDraftFilesChange,
  fileDraftKey,
  canAttachFiles,
  canReadFiles,
  requestJson,
  withAuthHeaders,
  onDraftImagesChange,
  chatModels,
  reasoningChoice,
  onReasoningChoiceChange,
  selectedModelId,
  onModelChange,
  chatDisabled,
  canUseChat,
  internetSearch,
  currentAssistantMessageId,
  chatContainerRef,
  onChatScroll,
  showScrollToBottom = false,
  onJumpToBottom,
  textareaRef,
  toolCallDurations,
  onClearChat,
  onInterruptAction,
  onAskUserResponse,
  onInputChange,
  onKeyDown,
  onKnowledgePickerOpenChange,
  onKnowledgeSelectionChange,
  onKnowledgeEnabledChange,
  onInternetSearchChange,
  onNavigateToKnowledge,
  onNavigateToFiles,
  onAbortRequest,
  onSendMessage,
  onCompactContext,
  onRegenerateMessage,
  onRecommendedQuestion,
  onRetryMessage,
}: ChatViewProps) {
  const imageInput = useRef<HTMLInputElement>(null)
  const [readingImages, setReadingImages] = useState(false)
  const [imageError, setImageError] = useState('')
  const [uploadingFileKey, setUploadingFileKey] = useState<string | null>(null)
  const uploadingFiles = uploadingFileKey === fileDraftKey
  const currentFileDraftKey = useRef(fileDraftKey)
  currentFileDraftKey.current = fileDraftKey
  const busyWithAttachments = readingImages || uploadingFiles
  const [slashMenuDismissed, setSlashMenuDismissed] = useState(false)
  const [activeSlashCommandIndex, setActiveSlashCommandIndex] = useState(0)
  const [manualCompression, setManualCompression] = useState<ContextCompressionState | null>(null)
  const [manualCompressionBusy, setManualCompressionBusy] = useState(false)
  const manualCompressionTimer = useRef<number | null>(null)
  const deepRuntime = runtimeMode === 'deep'
  const activeSkills = availableSkillsForRuntimeMode(runtimeMode, skills)
  const slashItems = filterSlashMenuItems(inputValue, activeSkills, deepRuntime)
  const visibleSlashItems = slashMenuDismissed ? [] : slashItems
  const activeSlashItem = visibleSlashItems[
    Math.min(activeSlashCommandIndex, Math.max(0, visibleSlashItems.length - 1))
  ]
  const composerSkills = splitLeadingSkillTokens(inputValue, activeSkills)

  useEffect(() => () => {
    if (manualCompressionTimer.current !== null) {
      window.clearTimeout(manualCompressionTimer.current)
    }
  }, [])

  /**
   * 执行输入框中选中的斜杠命令。
   *
   * Args:
   *   command: 需要执行的斜杠命令。
   */
  const executeSlashCommand = async (command: SlashCommand) => {
    if (command.id === 'compact' && (isProcessing || manualCompressionBusy)) return
    onInputChange('')
    setSlashMenuDismissed(true)
    setActiveSlashCommandIndex(0)
    if (command.id === 'new') {
      setManualCompression(null)
      onClearChat()
      return
    }

    setManualCompression({ status: 'running' })
    setManualCompressionBusy(true)
    const result = await onCompactContext()
    setManualCompression(result)
    setManualCompressionBusy(false)
    if (manualCompressionTimer.current !== null) {
      window.clearTimeout(manualCompressionTimer.current)
    }
    manualCompressionTimer.current = window.setTimeout(() => {
      setManualCompression((current) => current?.status !== 'failed' ? null : current)
    }, 6000)
  }

  /**
   * 执行选中的斜杠命令或插入技能标记。
   *
   * Args:
   *   item: 菜单中选中的命令或技能项。
   */
  const selectSlashItem = (item: SlashMenuItem) => {
    if (item.kind === 'command') {
      void executeSlashCommand(item.command)
      return
    }
    const body = replaceSlashQuery(composerSkills.body, '')
    const names = composerSkills.names.includes(item.skill.skill_name)
      ? composerSkills.names
      : [...composerSkills.names, item.skill.skill_name]
    onInputChange(withLeadingSkillTokens(names, body))
    setSlashMenuDismissed(true)
    setActiveSlashCommandIndex(0)
  }


  /** 上传所选文档并在当前会话保留已成功的附件。Args: files 为本次选择的文档。 */
  const addFiles = async (files: File[]) => {
    if (!files.length || !canAttachFiles || uploadingFileKey !== null) return
    if (files.length + draftFiles.length > 4) {
      setImageError('每条消息最多添加 4 个文档。')
      return
    }
    setImageError('')
    setUploadingFileKey(fileDraftKey)
    const uploaded = [...draftFiles]
    const headers = withAuthHeaders()
    try {
      for (const file of files) {
        const attachment = await uploadChatFile(file, headers)
        const index = uploaded.findIndex((item) => item.file_id === attachment.file_id)
        if (index === -1) uploaded.push(attachment)
        else if (attachment.reused) uploaded[index] = attachment
        if (currentFileDraftKey.current !== fileDraftKey) break
        onDraftFilesChange([...uploaded])
      }
    } catch (error) {
      if (currentFileDraftKey.current === fileDraftKey) {
        setImageError(error instanceof Error ? error.message : '文件上传失败。')
      }
    } finally {
      setUploadingFileKey(null)
    }
  }

  /** 读取并预览本次选择的图片。Args: files 为本地文件选项。 */
  const addImages = async (files: File[]) => {
    if (!files.length || readingImages) return
    setImageError('')
    if (files.length + draftImages.length > 4) {
      setImageError('每条消息最多添加 4 张图片。')
      return
    }
    const existingBytes = draftImages.reduce((total, image) => {
      const encoded = image.url.slice(image.url.indexOf(',') + 1)
      return total + encoded.length * 3 / 4 - (encoded.endsWith('==') ? 2 : encoded.endsWith('=') ? 1 : 0)
    }, 0)
    if (files.reduce((total, file) => total + file.size, existingBytes) > 10 * 1024 * 1024) {
      setImageError('每条消息的图片合计最多 10 MB。')
      return
    }
    setReadingImages(true)
    try {
      onDraftImagesChange([...draftImages, ...await Promise.all(files.map(readChatImage))])
    } catch (error) {
      setImageError(error instanceof Error ? error.message : '图片读取失败。')
    } finally {
      setReadingImages(false)
    }
  }

  const latestAssistantMessageId = messages.reduce<string | null>(
    (latestId, message) =>
      message.role === 'ai' ? message.id : latestId,
    null
  )

  const visibleMessages = useMemo(
    () => messages.filter((message) => message.role !== 'subagent'),
    [messages]
  )
  const subagentItems = useMemo<AsyncSubagentItem[]>(
    () => messages.flatMap((message) => (
      message.role === 'subagent'
      && message.subagentNotice
      && !message.subagentNotice.taskId.startsWith('sync:')
        ? [{
          id: message.id,
          createdAt: message.createdAt,
          startedAt: message.startedAt,
          finishedAt: message.finishedAt,
          notice: message.subagentNotice,
        }]
        : []
    )),
    [messages]
  )

  const { ratings, submit, reset } = useMessageFeedback({
    enabled: canUseChat,
    threadId: sessionId,
    requestJson,
  })

  // 记录每条回答在会话内的序号与对应用户问题，供反馈恢复和后台查看使用。
  const assistantMeta = useMemo(() => {
    const meta = new Map<string, { index: number; question: string }>()
    let answerIndex = 0
    let question = ''
    for (const message of messages) {
      if (message.role === 'user') {
        question = splitChatAttachments(message.content).text.trim()
        continue
      }
      if (message.role === 'subagent') continue
      meta.set(message.id, { index: answerIndex, question })
      answerIndex += 1
    }
    return meta
  }, [messages])

  /** 渲染用户消息底部的发送时间与复制按钮。Args: message 为用户消息。 */
  const renderUserActions = (message: Message) => {
    const text = splitChatAttachments(message.content).text.trim()
    return (
      <div className={`${styles.messageActions} ${styles.messageActionsUser}`}>
        <span className={styles.time}>{formatMessageTime(message)}</span>
        {text ? <MessageActions text={text} /> : null}
      </div>
    )
  }

  /** 渲染回答底部的复制、点赞与点踩操作行。Args: message 为当前回答消息。 */
  const renderAssistantActions = (message: Message) => {
    const meta = assistantMeta.get(message.id)
    if (!meta || !message.content.trim()) return null
    if (isProcessing && message.id === currentAssistantMessageId) return null
    return (
      <div className={styles.messageActions}>
        <MessageActions
          text={message.content}
          rating={ratings[meta.index] ?? null}
          canRate={canUseChat}
          canRegenerate={canUseChat && !isProcessing && message.id === latestAssistantMessageId}
          onRegenerate={() => {
            reset(meta.index)
            void onRegenerateMessage(message.id)
          }}
          onRate={(rating) =>
            void submit({
              answerIndex: meta.index,
              rating,
              question: meta.question,
              answer: message.content,
              messageId: message.id,
            })
          }
        />
      </div>
    )
  }

  return (
    <>
      <div className={styles.chatTopActions}>
        <div className={styles.chatTopLeft}>
          {status !== 'ready' && (
            <span className={`${styles.chatStatusPill} ${styles[status]}`} role="status">
              <span className={`${styles.statusDot} ${styles[status]}`} />
              {status === 'connecting' ? '处理中' : '连接异常'}
            </span>
          )}
        </div>
        <div className={styles.chatTopRight}>
          <button type="button" className={styles.chatTopButton} onClick={onClearChat}>
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="1.8"
            >
              <path d="M12 5v14" />
              <path d="M5 12h14" />
            </svg>
            <span>新建对话</span>
          </button>
          {notifications}
        </div>
      </div>

      <div
        className={styles.chatContainer}
        ref={chatContainerRef}
        onScroll={onChatScroll}
      >
        {visibleMessages.length === 0 ? (
          <div className={styles.welcome}>
            <div className={styles.welcomeIcon}>DC</div>
            <h2>欢迎使用 DeepClaw</h2>
          </div>
        ) : (
          visibleMessages.map((msg) => (
            <div key={msg.id} className={`${styles.message} ${styles[msg.role]}`}>
              {msg.role === 'user' ? (
                <>
                  <div className={styles.messageHeader}>
                    <div className={styles.avatar}>U</div>
                    <span className={styles.author}>用户</span>
                    <span className={styles.time}>
                      {formatMessageTime(msg)}
                    </span>
                  </div>
                  <UserMessageBody message={msg} skills={activeSkills} />
                  {renderUserActions(msg)}
                </>
              ) : (
                <>
                  <div className={styles.messageHeader}>
                    <div className={`${styles.avatar} ${styles.ai}`}>AI</div>
                    <span className={styles.author}>AI 助手</span>
                    <span className={styles.time}>
                      {formatMessageTime(msg)}
                    </span>
                  </div>
                  {msg.contextCompression ? <ContextCompressionNotice state={msg.contextCompression} /> : null}
                  <AssistantMessageBody
                    msg={msg}
                    toolCallDurations={toolCallDurations}
                    isProcessing={isProcessing && msg.id === currentAssistantMessageId}
                    showTokenUsage={msg.id === latestAssistantMessageId}
                    skills={activeSkills}
                    onRecommendedQuestion={onRecommendedQuestion}
                    onRetryMessage={onRetryMessage}
                  />

                  {renderAssistantActions(msg)}
                </>
              )}
            </div>
          ))
        )}

        <InterruptPanel showInterrupt={showInterrupt} interruptData={interruptData} onInterruptAction={onInterruptAction} onAskUserResponse={onAskUserResponse} />

        {isProcessing && visibleMessages[visibleMessages.length - 1]?.role !== 'ai' && (
          <div className={`${styles.message} ${styles.ai}`}>
            <div className={styles.messageHeader}>
              <div className={`${styles.avatar} ${styles.ai}`}>AI</div>
              <span className={styles.author}>AI 助手</span>
            </div>
            <div className={styles.typingIndicator}>
              <span />
              <span />
              <span />
            </div>
          </div>
        )}
      </div>

      <div className={styles.inputArea}>
        {showScrollToBottom && visibleMessages.length > 0 && (
          <button
            type="button"
            className={styles.scrollToBottomBtn}
            onClick={onJumpToBottom}
            aria-label="回到底部"
            title="回到底部"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="2"
            >
              <path d="M12 5v14" />
              <path d="m6 13 6 6 6-6" />
            </svg>
          </button>
        )}
        {manualCompression ? (
          <div className={styles.manualCompressionNotice}>
            <ContextCompressionNotice state={manualCompression} />
          </div>
        ) : null}
        <AsyncSubagentDock items={subagentItems} threadId={sessionId} requestJson={requestJson} />
        <div className={styles.inputContainer}>
          <SlashCommandMenu
            inputValue={inputValue}
            activeIndex={Math.min(activeSlashCommandIndex, Math.max(0, visibleSlashItems.length - 1))}
            isProcessing={isProcessing || visibleMessages.length === 0 || manualCompressionBusy}
            skills={activeSkills}
            canCompact={deepRuntime}
            onActiveIndexChange={setActiveSlashCommandIndex}
            onSelect={selectSlashItem}
          />
          <input ref={imageInput} type="file" hidden multiple accept={canAttachFiles ? CHAT_IMAGE_TYPES + ',' + CHAT_FILE_TYPES : CHAT_IMAGE_TYPES}
            onChange={(event) => {
              const files = Array.from(event.currentTarget.files ?? [])
              void addImages(files.filter((file) => file.type.startsWith('image/')))
              void addFiles(files.filter((file) => !file.type.startsWith('image/')))
              event.currentTarget.value = ''
            }} />
          {draftImages.length > 0 && <div className={styles.composerImages}>
            {draftImages.map((image, index) => (
              <div key={index} className={styles.composerImage} title={image.name}>
                <img src={image.url} alt={image.name} />
                <button type="button" disabled={readingImages} aria-label={'移除 ' + image.name}
                  onClick={() => { setImageError(''); onDraftImagesChange(draftImages.filter((_, i) => i !== index)) }}>×</button>
              </div>
            ))}
          </div>}
          {(draftFiles.length > 0 || uploadingFiles) && <div className={styles.composerImages}>
            {draftFiles.map((file) => (
              <span key={file.file_id} className={styles.composerFile} title={file.name}>
                <span className={file_icon.icon} data-file-format={(file.extension || file.name).replace(/^\./, '').slice(0, 5).toUpperCase()} aria-hidden="true" />
                <span>{file.name}{file.reused && ' · 已复用'}</span>
                <button type="button" disabled={uploadingFiles} aria-label={'移除 ' + file.name}
                  onClick={() => onDraftFilesChange(draftFiles.filter((item) => item.file_id !== file.file_id))}>×</button>
              </span>
            ))}
            {uploadingFiles && <span className={styles.composerFile} role="status">正在上传文档…</span>}
          </div>}
          {imageError && <p className={styles.composerImageError} role="alert">{imageError}</p>}
          <div className={styles.composerInputRow}>
            {composerSkills.names.map((name) => (
              <ComposerSkillChip
                key={name}
                name={name}
                onRemove={() => {
                  onInputChange(
                    withLeadingSkillTokens(
                      composerSkills.names.filter((skill_name) => skill_name !== name),
                      composerSkills.body,
                    ),
                  )
                  setSlashMenuDismissed(false)
                }}
              />
            ))}
          <textarea
            ref={textareaRef}
            className={styles.input}
            value={composerSkills.body}
            aria-controls={visibleSlashItems.length ? 'slash-command-menu' : undefined}
            aria-expanded={visibleSlashItems.length > 0}
            aria-autocomplete="list"
            onBlur={() => window.setTimeout(() => setSlashMenuDismissed(true), 100)}
            onChange={(event) => {
              onInputChange(withLeadingSkillTokens(composerSkills.names, event.target.value))
              setSlashMenuDismissed(false)
              setActiveSlashCommandIndex(0)
            }}
            onKeyDown={(event) => {
              if (busyWithAttachments && event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                return
              }
              if (
                event.key === 'Backspace' &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing &&
                !composerSkills.body &&
                composerSkills.names.length > 0
              ) {
                event.preventDefault()
                onInputChange(withLeadingSkillTokens(composerSkills.names.slice(0, -1), ''))
                setSlashMenuDismissed(false)
                return
              }
              if (!event.nativeEvent.isComposing && visibleSlashItems.length > 0) {
                if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                  event.preventDefault()
                  const delta = event.key === 'ArrowDown' ? 1 : -1
                  const nextIndex = (
                    Math.min(activeSlashCommandIndex, visibleSlashItems.length - 1) +
                    delta +
                    visibleSlashItems.length
                  ) % visibleSlashItems.length
                  setActiveSlashCommandIndex(nextIndex)
                  return
                }
                if (event.key === 'Escape') {
                  event.preventDefault()
                  setSlashMenuDismissed(true)
                  return
                }
                if (event.key === 'Enter' && !event.shiftKey && activeSlashItem) {
                  event.preventDefault()
                  selectSlashItem(activeSlashItem)
                  return
                }
              }
              onKeyDown(event)
            }}
            onPaste={(event) => {
              const files = Array.from(event.clipboardData.files).filter((file) => file.type.startsWith('image/'))
              if (files.length) void addImages(files)
            }}
            placeholder={
              composerSkills.names.length > 0
                ? ''
                : !canUseChat
                  ? '当前账号没有发送消息的权限。'
                  : knowledgeEnabled && chatDisabled
                    ? '请选择知识库，或关闭知识库检索...'
                    : '给 DeepClaw 发送消息...'
            }
            rows={1}
          />
          </div>
          <div className={styles.composerFooter}>
            <div className={styles.toggles}>
              <button type="button" className={styles.composerAddImage} aria-label={canAttachFiles ? '添加图片或文档' : '上传图片'}
                title={canAttachFiles ? '添加图片或文档' : '上传图片'}
                disabled={busyWithAttachments || isProcessing} onClick={() => imageInput.current?.click()}>
                <span aria-hidden="true">+</span>
              </button>
              {onDeviceChange && <DevicePicker devices={devices} value={selectedDeviceId} disabled={isProcessing} onChange={onDeviceChange}/>}
              <KnowledgeBasePicker
                open={knowledgePickerOpen}
                enabled={knowledgeEnabled}
                options={knowledgeBaseOptions}
                selectedIds={selectedKnowledgeBaseIds}
                loading={loadingKnowledgeBaseOptions}
                disabled={status === 'connecting'}
                onEnabledChange={onKnowledgeEnabledChange}
                onOpenChange={onKnowledgePickerOpenChange}
                onSelectionChange={onKnowledgeSelectionChange}
                onNavigateToKnowledge={onNavigateToKnowledge}
                favoriteFiles={canReadFiles ? {
                  files: draftFiles,
                  onChange: onDraftFilesChange,
                  onNavigate: onNavigateToFiles,
                  requestJson,
                  disabled: busyWithAttachments || isProcessing,
                } : undefined}
              />
              <ComposerToggle
                label="联网"
                checked={internetSearch}
                onChange={onInternetSearchChange}
              />
            </div>
            <div className={styles.composerActions}>
              <ChatModelPicker models={chatModels} modelId={selectedModelId} choice={reasoningChoice}
                onModelChange={onModelChange} onChoiceChange={onReasoningChoiceChange} />
            {isProcessing ? (
              <button
                className={styles.abortBtn}
                onClick={onAbortRequest}
                aria-label="中断当前回答"
                title="中断"
              >
                <svg
                  aria-hidden="true"
                  className={styles.stopIcon}
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                >
                  <rect x="8.5" y="8.5" width="7" height="7" rx="1.8" fill="currentColor" />
                </svg>
              </button>
            ) : (
              <button
                className={styles.sendBtn}
                onClick={() => {
                  if (activeSlashItem && visibleSlashItems.length > 0) {
                    selectSlashItem(activeSlashItem)
                  } else {
                    void onSendMessage()
                  }
                }}
                disabled={busyWithAttachments || (!inputValue.trim() && !draftImages.length && !draftFiles.length) || chatDisabled}
                aria-label="发送消息"
                title="发送"
              >
                <svg
                  aria-hidden="true"
                  className={styles.sendIcon}
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="1.9"
                >
                  <path d="M12 19V5" />
                  <path d="m5.8 11.2 6.2-6.2 6.2 6.2" />
                </svg>
              </button>
            )}
            </div>
          </div>
        </div>
        <p className={styles.composerDisclaimer}>内容由 AI 生成，请仔细甄别</p>
      </div>
    </>
  )
}
