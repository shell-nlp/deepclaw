'use client'

import { useState } from 'react'

import type { ToolData } from '../utils/types'
import {
  get_tool_presentation,
  type ToolPresentation,
} from '../utils/toolPresentation'
import styles from './ToolProcess.module.css'

const OUTPUT_DISPLAY_LIMIT = 8000
const DIFF_DISPLAY_LINE_LIMIT = 400

interface ToolResultViewProps {
  tool_data: ToolData
  presentation?: ToolPresentation
}

/**
 * 截取错误文本作为轻量提示，避免把完整日志塞进状态条。
 *
 * Args:
 *   value: 原始文本。
 *   max_length: 最大字符数。
 */
function clip_error_text(value: string, max_length = 480): string {
  const normalized = value.replace(/\s+/g, ' ').trim()
  if (normalized.length <= max_length) return normalized
  return `${normalized.slice(0, max_length - 1)}…`
}

/**
 * 将 diff 文本拆分为可着色的行。
 *
 * Args:
 *   diff_text: 原始 unified diff 文本。
 */
function build_diff_lines(diff_text: string): Array<{ kind: 'meta' | 'add' | 'remove' | 'context'; text: string }> {
  return diff_text
    .split(/\r?\n/)
    .slice(0, DIFF_DISPLAY_LINE_LIMIT)
    .map((line) => {
      if (/^(?:diff --git|index |--- |\+\+\+ |@@)/.test(line)) return { kind: 'meta' as const, text: line }
      if (line.startsWith('+')) return { kind: 'add' as const, text: line }
      if (line.startsWith('-')) return { kind: 'remove' as const, text: line }
      return { kind: 'context' as const, text: line }
    })
}

/**
 * 从结构化文件结果中提取用于展示的键值对。
 *
 * Args:
 *   parsed: 已解析的 JSON 结果对象。
 */
function build_file_fields(parsed: Record<string, unknown>): Array<{ label: string; value: string }> {
  const fields: Array<{ label: string; value: string }> = []
  if (typeof parsed.name === 'string' && parsed.name.trim()) fields.push({ label: '文件', value: parsed.name })
  if (typeof parsed.extension === 'string' && parsed.extension.trim()) fields.push({ label: '格式', value: parsed.extension.replace(/^\./, '').toUpperCase() })
  if (typeof parsed.size === 'number' && Number.isFinite(parsed.size)) {
    const size = parsed.size < 1024
      ? `${Math.round(parsed.size)} B`
      : parsed.size < 1024 * 1024
        ? `${(parsed.size / 1024).toFixed(1)} KB`
        : `${(parsed.size / 1024 / 1024).toFixed(1)} MB`
    fields.push({ label: '大小', value: size })
  }
  if (typeof parsed.total_lines === 'number') fields.push({ label: '总行数', value: String(parsed.total_lines) })
  if (typeof parsed.next_start_line === 'number') fields.push({ label: '继续读取', value: `第 ${parsed.next_start_line} 行` })
  if (typeof parsed.page_count === 'number') fields.push({ label: '页数', value: String(parsed.page_count) })
  if (typeof parsed.sheet === 'string' && parsed.sheet.trim()) fields.push({ label: '工作表', value: parsed.sheet })
  if (Array.isArray(parsed.sheets) && parsed.sheets.length > 0) fields.push({ label: '工作表数', value: String(parsed.sheets.length) })
  return fields.slice(0, 6)
}

/**
 * 以受控方式渲染工具输出文本，并在本地提供复制与展开全文能力。
 *
 * Args:
 *   label: 输出区域标题。
 *   output: 工具输出文本。
 *   tone: 视觉色调。
 */
function ToolOutputBlock({ label, output, tone }: { label: string; output: string; tone: 'normal' | 'error' }) {
  const [show_all, set_show_all] = useState(false)
  const [copied, set_copied] = useState(false)
  const is_long = output.length > OUTPUT_DISPLAY_LIMIT
  const visible_output = is_long && !show_all ? `${output.slice(0, OUTPUT_DISPLAY_LIMIT)}\n…` : output

  /**
   * 复制当前工具输出到剪贴板。
   *
   * Args:
   *   无。
   */
  const copy_output = () => {
    if (typeof navigator === 'undefined' || !navigator.clipboard) return
    void navigator.clipboard.writeText(output).then(() => {
      set_copied(true)
      window.setTimeout(() => set_copied(false), 1600)
    })
  }

  return (
    <div className={styles.toolOutputBlock} data-tone={tone}>
      <div className={styles.toolOutputHeader}>
        <span>{label}</span>
        <span className={styles.toolOutputActions}>
          {is_long ? (
            <button type='button' className={styles.toolOutputButton} onClick={() => set_show_all((value) => !value)}>
              {show_all ? '收起' : '展开全文'}
            </button>
          ) : null}
          <button type='button' className={styles.toolOutputButton} onClick={copy_output}>
            {copied ? '已复制' : '复制'}
          </button>
        </span>
      </div>
      <pre className={styles.toolOutputCode}>{visible_output}</pre>
    </div>
  )
}

/**
 * 渲染统一的工具结果区域，并根据结果类型展示专用摘要。
 *
 * Args:
 *   tool_data: 当前工具调用数据。
 *   presentation: 可选的预计算展示信息。
 */
export function ToolResultView({ tool_data, presentation }: ToolResultViewProps) {
  const info = presentation ?? get_tool_presentation(tool_data)
  const result = info.result
  const output = result.output.trim()
  const status = info.status.status
  const is_failure = status === 'failed' || status === 'rejected' || status === 'cancelled'
  const file_fields = result.parsed ? build_file_fields(result.parsed) : []
  const diff_lines = result.kind === 'diff' && result.diff_text ? build_diff_lines(result.diff_text) : []
  const args_text = tool_data.toolCall?.args && Object.keys(tool_data.toolCall.args).length > 0
    ? JSON.stringify(tool_data.toolCall.args, null, 2)
    : ''

  return (
    <div className={styles.toolResultBlock}>
      {is_failure && (output || tool_data.error) ? (
        <div className={styles.toolErrorNotice} role='status'>
          {clip_error_text(tool_data.error || output || info.status.label)}
        </div>
      ) : null}
      {!is_failure && result.summary && result.kind !== 'command' && result.kind !== 'diff' && file_fields.length === 0 ? (
        <span className={styles.toolResultSummary}>{result.summary}</span>
      ) : null}
      {result.kind === 'chart' && result.chart_url ? (
        <div className={styles.toolChartPreview}>
          <img src={result.chart_url} alt='图表预览' loading='lazy' />
        </div>
      ) : null}
      {file_fields.length > 0 ? (
        <div className={styles.toolKvGrid}>
          {file_fields.map((field) => (
            <div key={field.label} className={styles.toolKvItem}>
              <span className={styles.toolKvLabel}>{field.label}</span>
              <span className={styles.toolKvValue} title={field.value}>{field.value}</span>
            </div>
          ))}
        </div>
      ) : null}
      {diff_lines.length > 0 ? (
        <pre className={styles.toolDiff}>
          {diff_lines.map((line, index) => (
            <span key={index} className={styles.diffLine} data-kind={line.kind}>{line.text || ' '}</span>
          ))}
        </pre>
      ) : null}
      {output && !is_failure && result.kind !== 'diff' ? (
        <ToolOutputBlock label={info.category === 'mcp' ? 'MCP 输出' : '输出'} output={output} tone='normal' />
      ) : null}
      {args_text ? (
        <details className={styles.toolRawDetails}>
          <summary>原始参数</summary>
          <pre className={styles.toolOutputCode}>{args_text}</pre>
        </details>
      ) : null}
    </div>
  )
}