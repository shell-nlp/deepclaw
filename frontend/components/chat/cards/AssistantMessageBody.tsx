import { memo, useState } from 'react'
import { Renderer } from 'marked'
import file_icon from '../shared/FileFormatIcon.module.css'
import styles from '../../ChatInterface.module.css'
import type { Message, SkillRecord, ToolData } from '../utils/types'
import { normalizeChartMarkdown, parseMarkdown } from '../utils'
import { getAssistantMessageItems, getAnswerContentBlockIds } from '../utils/assistantMessage'
import { ErrorCard } from './ErrorCard'
import { ProcessSummary } from './ProcessSummary'
import { buildAuthorizationHeaders, getStoredAuthToken } from '../utils/auth'
import { downloadChatFile, normalizeChatFileLink } from '../utils/chatFiles'

/**
 * 转义文档片段中的特殊字符。
 *
 * Args:
 *   text: 需要转义的文本。
 */
function escape_markup(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

/**
 * 为已鉴权的文件下载路径生成包含格式图标和原始文件名的 Markdown 链接。
 *
 * Args:
 *   tools: 当前消息的工具结果，提供下载地址和原始文件名。
 */
function file_link_renderer(tools?: ToolData[]) {
  const filenames = new Map<string, string>()
  for (const tool of tools ?? []) {
    for (const output of tool.toolOutput ?? []) {
      try {
        const file = JSON.parse(output.content)
        const path = typeof file?.download_url === 'string'
          ? normalizeChatFileLink(file.download_url, tools)
          : null
        if (path && typeof file.name === 'string' && file.name) {
          filenames.set(path, file.name)
        }
      } catch {
        // 工具失败时返回说明文字。
      }
    }
  }
  const renderer = new Renderer()
  renderer.link = function (token) {
    const { href, tokens, text } = token
    const normalizedHref = normalizeChatFileLink(href, tools)
    if (!normalizedHref) return Renderer.prototype.link.call(this, token)
    const filename = filenames.get(normalizedHref)
    const format = (filename ?? text).trim().match(/\.([a-z0-9]{1,5})$/i)?.[1].toUpperCase() ?? 'FILE'
    const label = filename
      ? filename.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
      : this.parser.parseInline(tokens)
    return `<a class="${styles.fileDownload}" href="${normalizedHref}"><span class="${file_icon.icon}" data-file-format="${format}" aria-hidden="true"></span><span>${label}</span></a>`
  }
  return renderer
}

/**
 * 汇总允许在消息正文中渲染为标签的命令与技能名称。
 *
 * Args:
 *   skills: 当前用户可见技能。
 */
export function getSlashCommandNames(skills: readonly SkillRecord[] = []): string[] {
  return Array.from(new Set(['new', 'compact', ...skills.map((skill) => skill.skill_name)]))
}

/**
 * 构建消息 Markdown 渲染器，支持文件链接校正与斜杠命令标签。
 *
 * Args:
 *   tools: 用来校正图表链接的工具结果。
 *   normalizeCharts: 是否校正助手生成的图表链接。
 *   slashCommands: 允许在正文中渲染为标签的命令或技能名称。
 */
function message_markdown_renderer(
  tools: ToolData[] | undefined,
  normalizeCharts: boolean,
  slashCommands: readonly string[],
): Renderer {
  const renderer = normalizeCharts ? file_link_renderer(tools) : new Renderer()
  const available = new Set(slashCommands)
  if (!available.size) return renderer

  const command_chip = (name: string) => {
    const label = escape_markup(name)
    return `<span class="${styles.skillChip} ${styles.inlineSlashCommand}" data-slash-command="${label}"><svg class="${styles.skillChipIcon}" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="M12 3 4.5 7.5v9L12 21l7.5-4.5v-9L12 3Z"></path><path d="M4.5 7.5 12 12l7.5-4.5M12 12v9"></path></svg><span class="${styles.skillChipName}">${label}</span></span>`
  }
  const slash_token_pattern =
    /(^|[\s(\[（【「『"'，。；：！？、])\/([A-Za-z0-9][A-Za-z0-9_-]*)(?=$|[\s)\]）】」』"'，。；：！？、.,:;!?])/g
  const base_text = renderer.text
  renderer.text = function (token) {
    const html = base_text.call(this, token)
    if ('tokens' in token && token.tokens) return html
    return html.replace(
      slash_token_pattern,
      (match, prefix: string, name: string) =>
        available.has(name) ? `${prefix}${command_chip(name)}` : match,
    )
  }
  const base_codespan = renderer.codespan
  renderer.codespan = function (token) {
    const match = token.text.trim().match(/^\/([A-Za-z0-9][A-Za-z0-9_-]*)(?=$|\s)([\s\S]*)$/)
    const name = match?.[1]
    if (name && available.has(name)) {
      const rest = match[2].trimStart()
      return rest ? `${command_chip(name)} ${escape_markup(rest)}` : command_chip(name)
    }
    return base_codespan.call(this, token)
  }
  return renderer
}

/** 渲染 Markdown 正文。其他消息更新时复用已渲染的正文。
 *
 * Args:
 *   content: Markdown 正文。
 *   tools: 用来校正图表链接的工具结果。
 *   normalizeCharts: 是否校正助手生成的图表链接。
 *   slashCommands: 允许在正文中渲染为标签的命令或技能名称。
 */
export const MarkdownMessage = memo(function MarkdownMessage({
  content,
  tools,
  normalizeCharts = false,
  slashCommands = [],
}: {
  content: string
  tools?: ToolData[]
  normalizeCharts?: boolean
  slashCommands?: readonly string[]
}) {
  const markdown = normalizeCharts ? normalizeChartMarkdown(content, tools) : content
  const renderer = normalizeCharts || slashCommands.length
    ? message_markdown_renderer(tools, normalizeCharts, slashCommands)
    : undefined
  const [downloadError, setDownloadError] = useState('')
  return (
    <>
      <div
        className={styles.messageContent}
        dangerouslySetInnerHTML={{ __html: parseMarkdown(markdown, renderer) }}
        onClick={(event) => {
          if (!(event.target instanceof Element)) return
          const path = event.target.closest('a')?.getAttribute('href')
          const normalizedPath = path ? normalizeChatFileLink(path, tools) : null
          if (!normalizedPath) return
          event.preventDefault()
          setDownloadError('')
          void downloadChatFile(normalizedPath, buildAuthorizationHeaders(getStoredAuthToken()))
            .catch((error: Error) => setDownloadError(error.message))
        }}
      />
      {downloadError && <p className={styles.composerImageError} role="alert">{downloadError}</p>}
    </>
  )
})

interface AssistantMessageBodyProps {
  msg: Message
  toolCallDurations?: Record<string, number>
  isProcessing: boolean
  showTokenUsage: boolean
  skills?: SkillRecord[]
  onRecommendedQuestion: (question: string) => void | Promise<void>
  onRetryMessage: (messageId: string) => void | Promise<void>
}

/**
 * 渲染单条 assistant 消息的推理、工具、正文和错误区域。
 *
 * Args:
 *   msg: 当前 assistant 消息。
 *   toolCallDurations: 基于浏览器时间计算的工具调用耗时。
 *   isProcessing: 当前消息是否仍在处理中。
 *   showTokenUsage: 是否展示 Token 用量，仅最新一条 assistant 消息为 true。
 *   skills: 当前用户可见技能，用于识别正文中的技能命令。
 *   onRecommendedQuestion: 推荐问题点击回调。
 *   onRetryMessage: 错误重试回调。
 */
export function AssistantMessageBody({
  msg,
  toolCallDurations,
  isProcessing,
  showTokenUsage,
  skills = [],
  onRecommendedQuestion,
  onRetryMessage,
}: AssistantMessageBodyProps) {
  const slash_commands = getSlashCommandNames(skills)
  const reasoningBlocks = msg.reasoningBlocks?.length
    ? msg.reasoningBlocks
    : msg.reasoningContent
      ? [{ id: `${msg.id}_reasoning_legacy`, content: msg.reasoningContent }]
      : []
  const contentBlocks = msg.contentBlocks?.length
    ? msg.contentBlocks
    : msg.content
      ? [{ id: `${msg.id}_content_legacy`, content: msg.content }]
      : []
  const assistantItems = getAssistantMessageItems(msg)
  const visibleContentIds = getAnswerContentBlockIds(msg)
  const visibleContentBlocks = contentBlocks.filter((block) =>
    visibleContentIds.has(block.id)
  )
  const tokenUsage = msg.tokenUsage

  return (
    <>
      <ProcessSummary
        msg={msg}
        reasoningBlocks={reasoningBlocks}
        toolCallDurations={toolCallDurations}
        isProcessing={isProcessing}
      />
      {visibleContentBlocks.map((block) => (
        <MarkdownMessage
          key={block.id}
          content={block.content}
          tools={msg.toolData}
          normalizeCharts
          slashCommands={slash_commands}
        />
      ))}
      {isProcessing && assistantItems.at(-1)?.type === 'content' && visibleContentBlocks.length > 0 && (
        <span className={styles.generationCursor} aria-hidden="true" />
      )}
      {!isProcessing && showTokenUsage && tokenUsage ? (
        <div
          className={styles.tokenUsage}
          aria-label="最新一次模型调用的 Token 用量"
          title="最新一次模型调用的 Token 用量；输入包含本次请求发送的全部上下文。"
        >
          <span className={styles.tokenUsageLabel}>本次 Token</span>
          <span className={styles.tokenUsageMetric}>
            <span>输入</span>
            <strong>{tokenUsage.inputTokens.toLocaleString('zh-CN')}</strong>
          </span>
          <span className={styles.tokenUsageDivider} aria-hidden="true">
            ·
          </span>
          <span className={styles.tokenUsageMetric}>
            <span>输出</span>
            <strong>{tokenUsage.outputTokens.toLocaleString('zh-CN')}</strong>
          </span>
        </div>
      ) : null}
      {msg.recommendedQuestions?.length ? (
        <div className={styles.recommendedQuestions}>
          <span className={styles.recommendedQuestionsTitle}>你可能还想问：</span>
          <div className={styles.recommendedQuestionsList}>
            {msg.recommendedQuestions.map((question) => (
              <button
                key={question}
                className={styles.recommendedQuestionButton}
                onClick={() => void onRecommendedQuestion(question)}
              >
                <span>{question}</span>
                <span aria-hidden="true">→</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}
      {msg.error ? (
        <ErrorCard
          error={msg.error}
          onRetry={() => onRetryMessage(msg.id)}
        />
      ) : null}
    </>
  )
}
