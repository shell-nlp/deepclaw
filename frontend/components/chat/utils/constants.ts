import type { ChannelManagementPage, KnowledgePage } from './types.ts'

export const DEFAULT_AGUI_API_PATH = '/api/agui/runs'
export const AGUI_AGENTS_API_PATH = '/api/agui/agents'
export const AGUI_THREADS_API_PATH = '/api/agui/threads'
export const AGUI_THREAD_RUNS_API_PATH = (threadId: string) =>
  `/api/agui/threads/${encodeURIComponent(threadId)}/runs`
export const AGUI_BACKGROUND_TASKS_API_PATH = (threadId: string) =>
  `/api/agui/background-tasks?thread_id=${encodeURIComponent(threadId)}`
export const AGUI_BACKGROUND_TASK_DETAIL_API_PATH = (threadId: string, taskId: string) =>
  `/api/agui/background-tasks/${encodeURIComponent(taskId)}?thread_id=${encodeURIComponent(threadId)}`
export const AGUI_BACKGROUND_TASK_CANCEL_API_PATH = (threadId: string, taskId: string) =>
  `/api/agui/background-tasks/${encodeURIComponent(taskId)}/cancel?thread_id=${encodeURIComponent(threadId)}`
export const AGUI_ASYNC_SUBAGENTS_API_PATH = (threadId: string) =>
  `/api/agui/async-subagents?thread_id=${encodeURIComponent(threadId)}`
export const AGUI_THREAD_STATE_API_PATH = (threadId: string) =>
  `/api/agui/threads/${encodeURIComponent(threadId)}/state`
export const AGUI_THREAD_COMPACT_API_PATH = (threadId: string) =>
  `/api/agui/threads/${encodeURIComponent(threadId)}/compact`
export const AGUI_THREAD_DELETE_API_PATH = (threadId: string) =>
  `/api/agui/threads/${encodeURIComponent(threadId)}`
export const RUNTIME_CONFIG_API_PATH = '/api/runtime-config'
export const AGENT_CONFIG_API_PATH = '/api/agent/config'
export const AUTH_LOGIN_API_PATH = '/api/auth/login'
export const AUTH_REGISTER_API_PATH = '/api/auth/register'
export const AUTH_LOGOUT_API_PATH = '/api/auth/logout'
export const AUTH_ME_API_PATH = '/api/auth/me'
export const AUTH_CONFIG_API_PATH = '/api/auth/config'
export const AUTH_USERS_CREATE_API_PATH = '/api/auth/users/create'
export const AUTH_USERS_LIST_API_PATH = '/api/auth/users/list'
export const AUTH_USERS_UPDATE_ROLE_API_PATH = '/api/auth/users/update-role'
export const AUTH_USERS_UPDATE_STATUS_API_PATH = '/api/auth/users/update-status'
export const AUTH_USERS_RESET_PASSWORD_API_PATH = '/api/auth/users/reset-password'
export const AUTH_USERS_UPDATE_PROFILE_API_PATH = '/api/auth/users/update'
export const AUTH_USERS_DELETE_API_PATH = '/api/auth/users/delete'
export const CHAT_FEEDBACK_API_PATH = '/api/chat/feedback'
export const CHAT_FEEDBACK_ADMIN_API_PATH = '/api/system/chat-feedback'
export const MODEL_CONFIG_API_PATH = '/api/models/config'
export const MODEL_CATALOG_API_PATH = '/api/models/catalog'
export const MODEL_API_PATH = '/api/models'

export const RBAC_POLICIES_API_PATH = '/api/auth/rbac/policies'
export const RBAC_POLICIES_CREATE_API_PATH = '/api/auth/rbac/policies'
export const RBAC_POLICIES_DELETE_API_PATH = '/api/auth/rbac/policies/delete'
export const RBAC_ROLES_API_PATH = '/api/auth/rbac/roles'
export const RBAC_ROLES_DELETE_API_PATH = '/api/auth/rbac/roles/delete'
export const RBAC_ROLE_CATALOG_API_PATH = '/api/auth/rbac/catalog/roles'
export const RBAC_PERMISSION_CATALOG_API_PATH = '/api/auth/rbac/catalog/permissions'
export const SKILL_LIST_API_PATH = '/api/agent/skills/list'
export const SKILL_UPLOAD_API_PATH = '/api/agent/skills/upload'
export const SKILL_DELETE_API_PATH = '/api/agent/skills/delete'
export const SKILL_TOGGLE_API_PATH = '/api/agent/skills/toggle'
export const CHANNEL_BINDINGS_API_PATH = '/api/channels/bindings'
export const FEISHU_BINDINGS_API_PATH = '/api/channels/feishu/bindings'
export const FEISHU_BINDING_API_PATH = (bindingId: number) =>
  `/api/channels/feishu/bindings/${bindingId}`
export const WECOM_BINDINGS_API_PATH = '/api/channels/wecom/bindings'
export const WECOM_BINDING_API_PATH = (bindingId: number) =>
  `/api/channels/wecom/bindings/${bindingId}`
export const WEIXIN_BINDINGS_API_PATH = '/api/channels/weixin-clawbot/bindings'
export const WEIXIN_BINDING_QRCODE_API_PATH = (bindingId: number) =>
  `/api/channels/weixin-clawbot/bindings/${bindingId}/qrcode`
export const WEIXIN_BINDING_QRCODE_STATUS_API_PATH = (bindingId: number) =>
  `/api/channels/weixin-clawbot/bindings/${bindingId}/qrcode/status`
export const WEIXIN_BINDING_API_PATH = (bindingId: number) =>
  `/api/channels/weixin-clawbot/bindings/${bindingId}`
export const KB_LIST_API_PATH = '/api/rag/knowledge-bases/list'
export const KB_CREATE_API_PATH = '/api/rag/knowledge-bases/create'
export const KB_DETAIL_API_PATH = '/api/rag/knowledge-bases/detail'
export const KB_UPDATE_API_PATH = '/api/rag/knowledge-bases/update'
export const KB_DELETE_API_PATH = '/api/rag/knowledge-bases/delete'
export const KB_BULK_DELETE_API_PATH = '/api/rag/knowledge-bases/bulk-delete'
export const KB_DOCUMENT_LIST_API_PATH = '/api/rag/knowledge-bases/documents/list'
export const KB_DOCUMENT_DETAIL_API_PATH = '/api/rag/knowledge-bases/documents/detail'
export const KB_DOCUMENT_UPLOAD_API_PATH = '/api/rag/knowledge-bases/documents/upload'
export const KB_DOCUMENT_UPLOAD_TASKS_API_PATH = '/api/rag/knowledge-bases/documents/upload-tasks'
export const KB_DOCUMENT_UPLOAD_TASK_RETRY_API_PATH =
  '/api/rag/knowledge-bases/documents/upload-tasks/retry'
export const KB_DOCUMENT_UPLOAD_TASK_DELETE_API_PATH =
  '/api/rag/knowledge-bases/documents/upload-tasks/delete'
export const KB_DOCUMENT_CHUNK_UPDATE_API_PATH =
  '/api/rag/knowledge-bases/documents/chunks/update'
export const KB_DOCUMENT_UPDATE_API_PATH = '/api/rag/knowledge-bases/documents/update'
export const KB_DOCUMENT_DELETE_API_PATH = '/api/rag/knowledge-bases/documents/delete'
export const KB_DOCUMENT_BULK_DELETE_API_PATH =
  '/api/rag/knowledge-bases/documents/bulk-delete'

export const KNOWLEDGE_BASE_PAGE_SIZE = 8
export const KNOWLEDGE_BASE_OPTION_PAGE_SIZE = 100
export const DOCUMENT_PAGE_SIZE = 10
export const DOCUMENT_CHUNK_PAGE_SIZE = 8
export const DEFAULT_KNOWLEDGE_PAGE: KnowledgePage = 'libraries'
export const DEFAULT_CHANNEL_PAGE: ChannelManagementPage = 'weixin'
// 会话模式对应的智能体 ID：通用 Agent 与知识库问答。
export const GENERAL_AGENT_ID = 'agent'
export const KNOWLEDGE_AGENT_ID = 'rag'
// 智能体声明该能力时，代表它按知识库问答模式运行。
export const KNOWLEDGE_AGENT_CAPABILITY = 'knowledge_base'
export const AUTH_TOKEN_STORAGE_KEY = 'rag_auth_token'
export const AUTH_REMEMBER_LOGIN_STORAGE_KEY = 'rag_remember_login'
export const DEFAULT_MCP_CONFIG_TEMPLATE = `{
  "mcpServers": {
    "cdp-bridge": {
      "type": "streamableHttp",
      "url": "http://127.0.0.1:8000/mcp"
    },
    "weather-mcp": {
      "type": "streamableHttp",
      "url": "http://127.0.0.1:8001/mcp"
    },
    "local-file": {
      "type": "stdio",
      "command": "python",
      "args": [
        "server.py"
      ]
    }
  }
}`

export const MANAGEMENT_PAGE_TITLE_MAP: Record<KnowledgePage, string> = {
  libraries: '知识库',
  files: '文件知识库',
  'library-detail': '知识库详情',
  'document-detail': '知识详情',
  users: '用户管理',
  roles: '角色管理',
}

export const MANAGEMENT_PAGE_DESCRIPTION_MAP: Record<KnowledgePage, string> = {
  files: '查看上传的文档、聊天附件和模型生成的文件。',
  libraries: '先从知识库卡片中选择目标知识库，再进入它的详情页和知识明细。',
  'library-detail':
    '为当前知识库上传知识文件，管理已有知识，并进入知识详情页查看切片。',
  'document-detail': '查看当前知识文档的切片明细、原始信息和删除操作。',
  users: '单独管理用户身份，切换后会隔离知识库和对话数据。',
  roles: '维护角色继承与权限策略，管理员可在此调整资源的读写范围。',
}
