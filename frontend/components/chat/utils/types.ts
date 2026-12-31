import type { ChatImage } from './chatImages'

export interface ContextCompressionResult {
  compacted: boolean
  before_tokens: number
  after_tokens: number
}

export interface ContextCompressionState {
  status: 'running' | 'completed' | 'failed' | 'unchanged'
  beforeTokens?: number
  afterTokens?: number
}

export interface AsyncSubagentNotice {
  taskId: string
  agentName: string
  status: string
  toolName?: string
  runId?: string
  title?: string
  summary?: string
}

export interface Message {
  images?: ChatImage[]
  id: string
  role: 'user' | 'ai' | 'subagent'
  content: string
  subagentNotice?: AsyncSubagentNotice
  createdAt?: number
  startedAt?: number
  finishedAt?: number
  duration?: number
  thinkingRequest?: 'pending' | 'completed'
  error?: ChatError
  reasoningContent?: string
  reasoningBlocks?: ReasoningBlock[]
  contentBlocks?: ReasoningBlock[]
  messageItems?: AssistantMessageItem[]
  toolData?: ToolData[]
  recommendedQuestions?: string[]
  tokenUsage?: TokenUsage
  contextCompression?: ContextCompressionState
}

/** 回答反馈类型：点赞或点踩。 */
export type MessageRating = 'like' | 'dislike'

export interface ThreadFeedbackItem {
  answer_index: number
  rating: MessageRating
}

export interface ThreadFeedbackResponse {
  thread_id: string
  items: ThreadFeedbackItem[]
}

export type ChatErrorKind = 'http' | 'run' | 'stream' | 'resume' | 'unknown'

export interface ChatError {
  kind: ChatErrorKind
  title: string
  message: string
  status?: number
  detail?: string
  retryable: boolean
}

export type AgentRuntimeMode = 'standard' | 'deep'
export type AgentBackendType = 'local_shell' | 'store' | 'opensandbox' | 'cube_sandbox'

export interface AgentGlobalConfig {
  backend_type: AgentBackendType
  runtime_mode: AgentRuntimeMode
  revision: number
}

export interface ChatHistorySession {
  session_id: string
  agent_id: string
  runtime_mode: AgentRuntimeMode
  updated_at: string | null
  title: string | null
}

export interface ThreadSummary {
  threadId: string
  agentId: string
  runtimeMode: AgentRuntimeMode
  title: string | null
  createdAt: number
  updatedAt: number
}

export interface ThreadListResponse {
  items: ThreadSummary[]
  total: number
}

export interface ThreadRunSnapshot {
  runId: string
  threadId: string
  agentId: string
  status: string
  lastEventId: string | null
  eventCount: number
  createdAt: number | null
  updatedAt: number | null
  error: string | null
}

export interface ThreadRunListResponse {
  threadId: string
  items: ThreadRunSnapshot[]
  total: number
}

export interface AgentSummary {
  id: string
  name: string
  description: string
  default: boolean
  capabilities: string[]
  runtimeModes: AgentRuntimeMode[]
}

export interface AgentListResponse {
  items: AgentSummary[]
  total: number
}

export interface ChatModeOption {
  id: string
  label: string
  description?: string
  isKnowledge: boolean
  runtimeModes: AgentRuntimeMode[]
}

export interface ReasoningBlock {
  id: string
  content: string
  startedAt?: number
  duration?: number
}

export interface TokenUsage {
  inputTokens: number
  outputTokens: number
  totalTokens: number
}

export type AssistantMessageItem =
  | {
      id: string
      type: 'reasoning'
      reasoningBlockId: string
    }
  | {
      id: string
      type: 'tool'
      toolCallId: string
    }
  | {
      id: string
      type: 'content'
      contentBlockId: string
    }

export type ToolStatus = 'preparing' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface ToolData {
  startedAt?: number
  duration?: number
  status?: ToolStatus
  error?: string
  progress?: {
    value: number
    total?: number
    message?: string
  }
  approvalStatus?: 'pending' | 'approved' | 'rejected' | 'edited'
  toolCall: {
    id: string
    name: string
    tool_display_name?: string
    args: Record<string, unknown>
  }
  toolOutput?: Array<{
    tool_call_id: string
    content: string
    kind?: 'decision'
  }>
}

export interface StreamEvent {
  event: 'token' | 'tool_calls' | 'tool_output' | '__interrupt__' | 'custom'
  data: {
    id?: string
    token?: string
    reasoning_token?: string
    tool_calls?: Array<{
      id: string
      name: string
      args: Record<string, unknown>
    }>
    tool_output?: Array<{
      tool_call_id: string
      content: unknown
    }>
    __interrupt__?: {
      action_requests: Array<{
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
    }
    recommended_questions?: string[]
  } | null
}

export interface KnowledgeBase {
  knowledge_base_id: string
  user_id: string
  name: string
  description: string
  passage_index: string
  document_count: number
  chunk_count: number
  created_at: string
  updated_at: string
}

export interface KnowledgeDocument {
  document_id: string
  knowledge_base_id: string
  user_id: string
  file_name: string
  display_name: string
  content_type: string
  file_size: number
  chunk_count: number
  storage_path: string
  created_at: string
  updated_at: string
}

export interface UploadResult {
  tasks: KnowledgeUploadTask[]
  errors: Array<{ file_name: string; error: string }>
}

export interface KnowledgeUploadTask {
  reused?: boolean
  task_id: string
  knowledge_base_id: string
  user_id: string
  file_name: string
  file_size: number
  status: 'queued' | 'parsing' | 'indexing' | 'succeeded' | 'failed'
  error: string
  document_id: string
  created_at: string
  updated_at: string
}

export interface PaginatedKnowledgeBaseResponse {
  items: KnowledgeBase[]
  total: number
  page: number
  page_size: number
}

export interface PaginatedKnowledgeDocumentResponse {
  items: KnowledgeDocument[]
  total: number
  page: number
  page_size: number
}

export interface BulkDeleteKnowledgeBaseResponse {
  deleted_ids: string[]
  failed: Record<string, string>
}

export interface BulkDeleteDocumentResponse {
  deleted_ids: string[]
  failed: Record<string, string>
  knowledge_base?: KnowledgeBase | null
}

export type ViewMode = 'chat' | 'knowledge' | 'mcp' | 'agent-config' | 'skills' | 'channels' | 'devices' | 'models' | 'schedules' | 'usage-overview' | 'chat-feedback' | 'system-logs' | 'sso-settings'
export type ChannelManagementPage = 'weixin' | 'feishu' | 'wecom'
export type KnowledgePage =
  | 'libraries'
  | 'files'
  | 'library-detail'
  | 'document-detail'
  | 'users'
  | 'roles'
export type RequestMode = 'agent' | 'rag'
export type ChatStatus = 'ready' | 'connecting' | 'error'
export interface InterruptData {
  interrupt_id?: string
  action_requests: Array<{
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
}

export interface KnowledgeChunk {
  chunk_id: string
  document_id: string
  segment_id?: number | string | null
  content: string
  metadata: Record<string, unknown>
}

export interface KnowledgeDocumentDetailResponse {
  knowledge_base: KnowledgeBase
  document: KnowledgeDocument
  chunks: KnowledgeChunk[]
  total_chunks: number
  page: number
  page_size: number
}

export interface McpServerSummary {
  name: string
  transport: string
  endpoint: string
  enabled: boolean
}

export interface McpToolMetadata {
  name: string
  description: string
  input_schema: Record<string, unknown>
}

export type SkillScope = 'user' | 'shared'

export interface SkillRecord {
  skill_name: string
  scope: SkillScope
  path: string
  description: string
  file_count: number
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface SkillListResponse {
  items: SkillRecord[]
  total: number
}

export interface SkillUploadResponse {
  skill: SkillRecord
  extracted_files: number
}

export interface SkillDeleteResponse {
  skill_name: string
  scope?: SkillScope
  deleted_path: string
}

export interface AuthUserSummary {
  display_name?: string | null
  username: string
  email: string | null
  role: string
  permissions?: Array<{ path: string; action: string }>
  is_active: boolean
  user_id: string
  created_at?: string | null
  updated_at?: string | null
  /** 是否为配置中指定的默认管理员账号（bootstrap 管理员）。 */
  is_default_admin?: boolean
}

export interface AuthLoginResponse {
  token: string
  user: AuthUserSummary
}

export interface AuthUserListResponse {
  items: AuthUserSummary[]
  total: number
}

export interface RbacPolicyItem {
  subject: string
  path: string
  action: string
}

export interface RoleCatalogRecord {
  id: string
  name: string
  description: string
  builtin: boolean
  user_count: number
  permissions: Array<{ path: string; action: string }>
}

export interface RoleCatalogResponse {
  roles: RoleCatalogRecord[]
}

export interface PermissionDefinition {
  group: string
  code: string
  name: string
  description: string
  rules: Array<{ path: string; action: 'read' | 'write' }>
}

export interface PermissionCatalogResponse {
  permissions: PermissionDefinition[]
}

export interface RbacRoleItem {
  child: string
  parent: string
}

export interface RbacPolicyListResponse {
  policies: RbacPolicyItem[]
  roles: RbacRoleItem[]
}
export interface ChannelBindingRecord {
  id: number
  channel: string
  owner_user_id: string
  manager_user_id: string
  status: string
  display_name: string | null
  credentials: Record<string, unknown>
  config: Record<string, unknown>
  runtime_state: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface ChannelBindingListResponse {
  items: ChannelBindingRecord[]
  total: number
}

export interface WeixinClawBotQrcodeStatusResponse {
  status?: string | null
  bot_token?: string | null
  baseurl?: string | null
  base_url?: string | null
  qrcode?: string | null
  qrcode_url?: string | null
  raw?: Record<string, unknown>
}

