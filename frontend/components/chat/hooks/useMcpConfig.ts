'use client'

import { useCallback, useEffect, useState } from 'react'

import { DEFAULT_MCP_CONFIG_TEMPLATE } from '../utils/constants'
import { parseMcpConfig } from '../utils'
import type { ViewMode } from '../utils/types'

type McpRequest = <T>(path: string, init?: RequestInit) => Promise<T>
type GlobalMcpState = {
  enabled: boolean
  configuration: Record<string, unknown>
  revision: number
}

/**
 * 管理管理员配置的全局 MCP 草稿、开关和服务操作。
 *
 * Args:
 *   viewMode: 当前页面视图，用于离开 MCP 页时清理提示。
 *   isKnowledgeMode: 当前是否处于知识库问答模式。
 *   requestJson: 携带登录凭据的接口请求函数。
 *   canManage: 当前账号是否具备 MCP 管理权限。
 *   isGuest: 当前是否尚未登录。
 */
export function useMcpConfig(
  viewMode: ViewMode,
  isKnowledgeMode: boolean,
  requestJson: McpRequest,
  canManage: boolean,
  isGuest: boolean,
) {
  const [mcpConfigDraft, setMcpConfigDraft] = useState('')
  const [savedMcpConfigText, setSavedMcpConfigText] = useState('')
  const [mcpConfig, setMcpConfig] = useState<Record<string, unknown> | null>(null)
  const [mcpEnabled, setMcpEnabled] = useState(false)
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [mcpNotice, setMcpNotice] = useState('')
  const [mcpError, setMcpError] = useState('')

  useEffect(() => {
    if (!mcpNotice) return
    const timeout = window.setTimeout(() => setMcpNotice(''), 4000)
    return () => window.clearTimeout(timeout)
  }, [mcpNotice])

  useEffect(() => {
    if (viewMode !== 'mcp') setMcpNotice('')
  }, [viewMode])

  const apply_remote_state = useCallback((state: GlobalMcpState) => {
    const configuration = state.configuration?.mcpServers
      ? state.configuration
      : { mcpServers: {} }
    const formatted = JSON.stringify(configuration, null, 2)
    setSavedMcpConfigText(formatted)
    setMcpConfigDraft(formatted)
    setMcpConfig(configuration)
    setMcpEnabled(state.enabled)
    setRevision(state.revision)
  }, [])

  const load_global_config = useCallback(async () => {
    if (isGuest || !canManage) {
      setMcpConfig(null)
      setSavedMcpConfigText('')
      setMcpConfigDraft('')
      setMcpEnabled(false)
      setRevision(0)
      return
    }
    setLoading(true)
    setMcpError('')
    try {
      const state = await requestJson<GlobalMcpState>('/api/mcp/config')
      apply_remote_state(state)
      const has_servers = Boolean((state.configuration?.mcpServers as Record<string, unknown> | undefined) &&
        Object.keys(state.configuration.mcpServers as Record<string, unknown>).length)
      const legacy = localStorage.getItem('rag_mcp_config') || ''
      localStorage.removeItem('rag_mcp_config')
      localStorage.removeItem('rag_mcp_enabled')
      if (!has_servers && legacy && parseMcpConfig(legacy).config) {
        setMcpConfigDraft(legacy)
        setMcpNotice('检测到旧浏览器配置，请核对后保存为全局配置。')
      }
    } catch (error) {
      if ((error as { status?: number }).status !== 401) {
        setMcpError(error instanceof Error ? error.message : '读取全局 MCP 配置失败。')
      }
    } finally {
      setLoading(false)
    }
  }, [apply_remote_state, canManage, isGuest, requestJson])

  useEffect(() => {
    void load_global_config()
  }, [load_global_config])

  const mcpDraftParseResult = parseMcpConfig(mcpConfigDraft)
  const savedMcpParseResult = parseMcpConfig(savedMcpConfigText)
  const mcpConfigDirty = mcpConfigDraft !== savedMcpConfigText
  const activeServerCount = savedMcpParseResult.serverSummaries.filter((server) => server.enabled).length

  const save_remote = useCallback(async (
    configuration: Record<string, unknown>,
    enabled: boolean,
    success_notice: string,
  ) => {
    setSaving(true)
    setMcpError('')
    try {
      const state = await requestJson<GlobalMcpState>('/api/mcp/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ configuration, enabled, expected_revision: revision }),
      })
      apply_remote_state(state)
      setMcpNotice(success_notice)
      localStorage.removeItem('rag_mcp_config')
      localStorage.removeItem('rag_mcp_enabled')
      return true
    } catch (error) {
      if ((error as { status?: number }).status === 409) {
        await load_global_config()
        setMcpNotice('')
        setMcpError('MCP 配置已被其他管理员修改，已刷新为最新配置。')
      } else {
        setMcpNotice('')
        setMcpError(error instanceof Error ? error.message : '保存全局 MCP 配置失败。')
      }
      return false
    } finally {
      setSaving(false)
    }
  }, [apply_remote_state, load_global_config, requestJson, revision])

  const saveMcpConfig = async (raw = mcpConfigDraft) => {
    const trimmed = raw.trim()
    if (!trimmed) {
      return save_remote({ mcpServers: {} }, mcpEnabled, '全局 MCP 配置已清空。')
    }
    const parsed = parseMcpConfig(trimmed)
    if (!parsed.config || parsed.error) {
      setMcpNotice('')
      setMcpError(parsed.error || 'MCP 配置无效，无法保存。')
      return false
    }
    return save_remote(parsed.config, mcpEnabled, `已保存 ${parsed.serverSummaries.length} 个全局 MCP 服务。`)
  }

  /** 合并并保存单个全局服务。Args: originalName 为原服务名，name 为新名称，server 为连接配置。 */
  const saveMcpServer = async (originalName: string | null, name: string, server: Record<string, unknown>) => {
    const config = savedMcpParseResult.config
    const entries = Object.entries(config?.mcpServers ?? {})
    if (entries.some(([key]) => key === name && key !== originalName)) {
      setMcpError('该服务名称已存在，请使用其他名称。')
      return false
    }
    const servers = entries.map(([key, value]) => key === originalName ? [name, server] : [key, value])
    if (originalName === null) servers.push([name, server])
    return save_remote({ ...config, mcpServers: Object.fromEntries(servers) }, mcpEnabled, '全局 MCP 服务已保存。')
  }

  /** 更新全局服务开关。Args: name 为服务名称。 */
  const toggleMcpServer = async (name: string) => {
    const config = savedMcpParseResult.config
    const servers = config?.mcpServers as Record<string, Record<string, unknown>> | undefined
    if (!servers || !Object.prototype.hasOwnProperty.call(servers, name)) return
    const server = { ...servers[name] }
    if (server.disabled === true) delete server.disabled
    else server.disabled = true
    const next = { ...config, mcpServers: { ...servers, [name]: server } }
    await save_remote(next, mcpEnabled, server.disabled ? '已停用全局服务，下次发送消息时生效。' : '已启用全局服务，下次发送消息时生效。')
  }

  const formatMcpConfig = () => {
    const trimmed = mcpConfigDraft.trim()
    if (!trimmed) {
      setMcpNotice('')
      setMcpError('当前 MCP 草稿为空，没有可格式化的内容。')
      return
    }
    const parsed = parseMcpConfig(trimmed)
    if (!parsed.config || parsed.error) {
      setMcpNotice('')
      setMcpError(parsed.error || 'MCP 配置无效，无法格式化。')
      return
    }
    setMcpConfigDraft(JSON.stringify(parsed.config, null, 2))
    setMcpNotice('MCP 草稿已格式化，尚未保存到全局配置。')
    setMcpError('')
  }

  const toggleMcpEnabled = async () => {
    await save_remote(mcpConfig ?? { mcpServers: {} }, !mcpEnabled,
      !mcpEnabled ? '全局 MCP 已启用，下次发送消息时生效。' : '全局 MCP 已停用。')
  }

  const loadMcpExample = () => {
    setMcpConfigDraft(DEFAULT_MCP_CONFIG_TEMPLATE)
    setMcpNotice('已填入 MCP 示例配置，请按你的服务地址修改后保存。')
    setMcpError('')
  }

  const clearMcpConfig = () => {
    setMcpConfigDraft('')
    setMcpNotice('已清空 MCP 草稿，点击“保存配置”后会同步清空全局配置。')
    setMcpError('')
  }

  const mcpStatusLabel = mcpEnabled
    ? isKnowledgeMode
      ? '已启用，但当前 RAG 不使用'
      : `已启用 ${activeServerCount} 个服务`
    : savedMcpParseResult.serverSummaries.length > 0
      ? `已配置 ${savedMcpParseResult.serverSummaries.length} 个服务`
      : '未配置'

  return {
    mcpConfigDraft,
    setMcpConfigDraft,
    savedMcpConfigText,
    mcpConfig,
    mcpEnabled,
    mcpNotice,
    mcpError,
    mcpDraftParseResult,
    savedMcpParseResult,
    mcpConfigDirty,
    loading,
    saving,
    saveMcpConfig,
    saveMcpServer,
    formatMcpConfig,
    toggleMcpEnabled,
    toggleMcpServer,
    loadMcpExample,
    clearMcpConfig,
    mcpStatusLabel,
  }
}
