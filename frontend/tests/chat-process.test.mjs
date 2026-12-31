import test from 'node:test'
import assert from 'node:assert/strict'
import { registerHooks, createRequire } from 'node:module'
import { readFileSync, existsSync, writeFileSync } from 'node:fs'
import ts from 'typescript'

// 加载实际 TS/TSX 组件，验证数据恢复和渲染结果。
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith('.') && context.parentURL?.includes('/components/')) {
      const base = new URL(specifier, context.parentURL)
      for (const suffix of ['.ts', '.tsx', '/index.ts']) {
        const candidate = new URL(base.href + suffix)
        if (existsSync(candidate)) return { url: candidate.href, shortCircuit: true }
      }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.css')) {
      const keys = [...readFileSync(new URL(url), 'utf8').matchAll(/\.([a-zA-Z_][\w-]*)/g)].map((match) => match[1])
      return {
        format: 'module', shortCircuit: true,
        source: `export default ${JSON.stringify(Object.fromEntries(keys.map((key) => [key, key])))}`,
      }
    }
    if (/\.tsx?$/.test(url)) return {
      format: 'module', shortCircuit: true,
      source: ts.transpileModule(readFileSync(new URL(url), 'utf8'), {
        compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
      }).outputText,
    }
    return nextLoad(url, context)
  },
})
const { toHistoryMessages, mergeAssistantProcessSnapshot, recordToolDecisions, resumeAssistantMessage, createThreadRuntime, mergeAsyncSubagentNotices, filterSnapshotSubagentNotices } = await import('../components/chat/utils/chatRuntime.ts')
const { normalizeChatFileLink } = await import('../components/chat/utils/chatFiles.ts')
const { useChatRuntime } = await import('../components/chat/hooks/useChatRuntime.ts')
const { getAssistantMessageItems, getAnswerContentBlockIds } = await import('../components/chat/utils/assistantMessage.ts')
const { ProcessSummary } = await import('../components/chat/cards/ProcessSummary.tsx')
const { ToolCard } = await import('../components/chat/cards/ToolCard.tsx')
const { InterruptPanel } = await import('../components/chat/interrupt/InterruptPanel.tsx')
const { InterruptArgFields } = await import('../components/chat/interrupt/InterruptArgFields.tsx')
const { ChannelJobList } = await import('../components/chat/management/ChannelJobPanel.tsx')
const { DevicePicker } = await import('../components/chat/shared/DevicePicker.tsx')
const {
  SlashCommandMenu,
  availableSkillsForRuntimeMode,
  filterSlashCommands,
  filterSlashMenuItems,
  replaceSlashQuery,
  extractSelectedSkillNames,
  splitLeadingSkillTokens,
  withLeadingSkillTokens,
} = await import('../components/chat/shared/SlashCommandMenu.tsx')
const { ComposerSkillChip } = await import('../components/chat/shared/ComposerSkillChip.tsx')
const { MarkdownMessage } = await import('../components/chat/cards/AssistantMessageBody.tsx')
const { UserMessageBody } = await import('../components/chat/cards/UserMessageBody.tsx')
const { MessageActions } = await import('../components/chat/cards/MessageActions.tsx')
const { ContextCompressionNotice, formatCompressionTokens } = await import('../components/chat/cards/ContextCompressionNotice.tsx')
const { get_tool_presentation, summarize_tool_run, build_process_groups } = await import('../components/chat/utils/toolPresentation.ts')
const { getContextCompression } = await import('../components/chat/utils/agui.ts')
const { getRouteHash, parseRouteHash } = await import('../components/chat/utils/index.ts')
const { AsyncSubagentDock } = await import('../components/chat/cards/AsyncSubagentDock.tsx')
const { AgentConfigView } = await import('../components/chat/management/AgentConfigView.tsx')
const { SsoSettingsView } = await import('../components/chat/management/SsoSettingsView.tsx')
const { AuthBootScreen } = await import('../components/chat/shared/AuthBootScreen.tsx')
const { DeviceDetail } = await import('../components/chat/management/devices/DeviceDetail.tsx')
const { DeviceDownload } = await import('../components/chat/management/devices/DeviceDownload.tsx')
const { DeviceConnectionPanel } = await import('../components/chat/management/devices/DeviceConnectionPanel.tsx')
const { DeviceCopyField } = await import('../components/chat/management/devices/DeviceCopyField.tsx')
const { DeviceTaskList } = await import('../components/chat/management/devices/DeviceTaskList.tsx')
const { enabledDeviceTools } = await import('../../desktop/src/shared/deviceTools.ts')
const { RbacManagementView } = await import('../components/chat/management/RbacManagementView.tsx')
const { isDecisionAllowedForAllActions, updateValueAtPath } = await import('../components/chat/interrupt/utils.ts')
const require = createRequire(import.meta.url)
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')

const snapshot = [
  { id: 'u1', role: 'user', content: '查询天气' },
  { id: 'r1', role: 'reasoning', content: '先查询天气' },
  { id: 'a1', role: 'assistant', content: '', toolCalls: [
    { id: 't1', type: 'function', function: { name: 'weather', arguments: '{"city":"北京"}' } },
  ] },
  { id: 'o1', role: 'tool', toolCallId: 't1', content: '晴天' },
  { id: 'a2', role: 'assistant', content: '北京晴天' },
]
const placeholder = () => ({ id: 'local', role: 'ai', content: '', startedAt: 1000 })

test('模型改写的文件链接会恢复为站内下载地址', () => {
  const fileId = 'd44d88798fee4fc097b365a6421007cb'
  const tools = [{
    toolCall: { id: 'file-1', name: 'write_file', args: {} },
    toolOutput: [{
      tool_call_id: 'file-1',
      content: JSON.stringify({
        file_id: fileId,
        name: '李白古诗选集.md',
        download_url: `/api/files/${fileId}/download`,
      }),
    }],
  }]

  assert.equal(
    normalizeChatFileLink(`${fileId}/download`, tools),
    `/api/files/${fileId}/download`,
  )
  assert.equal(
    normalizeChatFileLink(`http://localhost:8081/${fileId}/download`, tools),
    `/api/files/${fileId}/download`,
  )
})

test('本机连接信息常驻，配对码独立展示，过期后只能重新生成', () => {
  const render = props => renderToStaticMarkup(React.createElement(DeviceConnectionPanel, { remaining: 0, onCollapse() {}, ...props }))
  const initial = render({})
  assert.match(initial, /服务器地址/)
  assert.match(initial, /复制服务器地址/)
  assert.match(initial, /点击「连接新设备」生成配对码/)
  const pairing = render({ code: 'pairing-once', remaining: 200 })
  assert.match(pairing, /value="pairing-once"/)
  assert.match(pairing, /复制配对码/)
  assert.match(pairing, /200 秒后失效/)
  assert.match(pairing, /收起配对码/)
  const expired = render({ code: 'pairing-once' })
  assert.match(expired, /配对码已过期/)
  assert.doesNotMatch(expired, /value="pairing-once"/)
  assert.match(expired, /disabled="" aria-label="复制配对码"/)
  const field = renderToStaticMarkup(React.createElement(DeviceCopyField, { label: '服务器地址', value: 'https://claw.example.org:8443' }))
  assert.match(field, /value="https:\/\/claw.example.org:8443"/)
  assert.match(field, /readOnly=""/)
  assert.doesNotMatch(field, /disabled=""/)
})

test('安装包发布后提供真实附件链接，未发布或加载失败时展示原因与重试', () => {
  const render = installer => renderToStaticMarkup(React.createElement(DeviceDownload, { installer, onRetry() {} }))
  const available = render({ status: 'available', sizeBytes: 121480938 })
  assert.match(available, /href="\/api\/devices\/installer\/windows-x64"/)
  assert.match(available, /download="DeepClaw-Setup-x64.exe"/)
  assert.match(available, /Windows x64 · 115.9 MB/)
  for (const status of ['loading', 'error', 'unavailable']) {
    const markup = render({ status })
    assert.doesNotMatch(markup, /href=/)
    assert.match(markup, /disabled=""/)
    if (status !== 'loading') assert.match(markup, /重新检查/)
  }
  assert.match(render({ status: 'unavailable' }), /请联系管理员/)
  assert.match(render({ status: 'error' }), /请检查网络后重试/)
  const linux = render({ status: 'available', sizeBytes: 0, linuxAvailable: true, linuxSizeBytes: 10485760 })
  assert.match(linux, /href="\/api\/devices\/installer\/linux-x64"/)
  assert.match(linux, /download="DeepClaw-linux-x64.AppImage"/)
  assert.match(linux, /Linux x64 · 10\.0 MB/)
})

test('智能体管理拥有独立路由和权限提示', () => {
  assert.equal(getRouteHash('agent-config'), '#/agent-config')
  assert.equal(parseRouteHash('#/agent-config').viewMode, 'agent-config')

  const markup = renderToStaticMarkup(React.createElement(AgentConfigView, {
    request_json: async () => ({}),
    can_manage: false,
  }))
  assert.match(markup, /智能体管理/)
  assert.match(markup, /当前账号没有智能体管理的权限/)
})

test('登录校验完成前不渲染工作台壳层', () => {
  const markup = renderToStaticMarkup(React.createElement(AuthBootScreen))
  assert.match(markup, /正在检查登录状态/)
  assert.doesNotMatch(markup, /欢迎使用 DeepClaw/)
  assert.doesNotMatch(markup, /请先登录/)

  const source = readFileSync(
    new URL('../components/chat/ChatInterface.tsx', import.meta.url),
    'utf8'
  )
  assert.match(source, /if \(!authReady\)/)
})

test('单点登录首次加载不会闪现总开关未开启提示', () => {
  const markup = renderToStaticMarkup(React.createElement(SsoSettingsView, {
    request_json: async () => ({ enabled: true, items: [] }),
    can_manage: true,
  }))
  assert.match(markup, /正在读取配置/)
  assert.doesNotMatch(markup, /总开关未打开/)
})

test('聊天界面不再渲染运行模式选择器', () => {
  const source = readFileSync(
    new URL('../components/chat/ChatView.tsx', import.meta.url),
    'utf8'
  )
  assert.doesNotMatch(source, /RuntimeModePicker/)
  assert.doesNotMatch(source, /runtimeModes/)
})

test('斜杠命令支持压缩和新聊天', () => {
  assert.deepEqual(filterSlashCommands('/').map((command) => command.name), [
    '/compact',
    '/new',
  ])
  assert.deepEqual(filterSlashCommands('/c').map((command) => command.name), [
    '/compact',
    '/new',
  ])
  assert.deepEqual(filterSlashCommands('/new').map((command) => command.name), [
    '/new',
    '/compact',
  ])
  assert.deepEqual(filterSlashCommands('/unknown').map((command) => command.name), [
    '/compact',
    '/new',
  ])

  const markup = renderToStaticMarkup(React.createElement(SlashCommandMenu, {
    inputValue: '/c',
    activeIndex: 0,
    isProcessing: false,
    onActiveIndexChange() {},
    onSelect() {},
  }))
  assert.match(markup, /压缩对话上下文/)
  assert.match(markup, /开启新聊天/)
})

test('斜杠菜单同时展示命令与已启用技能，并输出结构化技能名称', () => {
  const skills = [
    {
      skill_name: 'report',
      scope: 'user',
      path: 'skills/report',
      description: '生成报告',
      file_count: 1,
      enabled: true,
      created_at: '',
      updated_at: '',
    },
    {
      skill_name: 'draft',
      scope: 'shared',
      path: 'skills/draft',
      description: '起草文档',
      file_count: 1,
      enabled: true,
      created_at: '',
      updated_at: '',
    },
    {
      skill_name: 'archived',
      scope: 'shared',
      path: 'skills/archived',
      description: '停用技能',
      file_count: 1,
      enabled: false,
      created_at: '',
      updated_at: '',
    },
  ]

  assert.deepEqual(
    filterSlashMenuItems('/', skills).map((item) => item.kind === 'command' ? item.command.name : `/${item.skill.skill_name}`),
    ['/compact', '/new', '/draft', '/report'],
  )
  assert.deepEqual(availableSkillsForRuntimeMode('standard', skills), [])
  assert.deepEqual(availableSkillsForRuntimeMode('deep', skills), skills)
  assert.deepEqual(
    filterSlashMenuItems('请写 /rep', skills).map((item) => item.kind),
    ['skill'],
  )
  assert.deepEqual(
    filterSlashMenuItems('请写 /rep', skills).filter((item) => item.kind === 'skill').map((item) => item.skill.skill_name),
    ['report'],
  )
  assert.equal(replaceSlashQuery('请写 /rep', '/report '), '请写 /report ')
  assert.deepEqual(
    extractSelectedSkillNames('请写 /report，然后 /draft /archived /unknown /report', skills),
    ['report', 'draft'],
  )
  assert.deepEqual(extractSelectedSkillNames('请写报告', skills), [])
  assert.deepEqual(splitLeadingSkillTokens('/report /draft 请写 /rep', skills), {
    names: ['report', 'draft'],
    body: '请写 /rep',
  })
  assert.deepEqual(splitLeadingSkillTokens('/archived 请写', skills), {
    names: [],
    body: '/archived 请写',
  })
  assert.equal(
    withLeadingSkillTokens(['report', 'draft'], '请写'),
    '/report /draft 请写',
  )
  const chip = renderToStaticMarkup(React.createElement(ComposerSkillChip, {
    name: 'report',
    onRemove() {},
  }))
  assert.match(chip, /移除技能 report/)
  assert.match(chip, />report</)

  const markup = renderToStaticMarkup(React.createElement(SlashCommandMenu, {
    inputValue: '/rep',
    activeIndex: 0,
    isProcessing: false,
    skills,
    onActiveIndexChange() {},
    onSelect() {},
  }))
  assert.match(markup, /命令/)
  assert.match(markup, /技能/)
  assert.match(markup, /\/report/)
  assert.match(markup, /生成报告/)
  assert.doesNotMatch(markup, /\/archived/)
})

test('回答正文中的技能命令渲染为标签', () => {
  const markup = renderToStaticMarkup(React.createElement(MarkdownMessage, {
    content: '/news 是一个**新闻速览**技能\n\n使用 `/news` 查询，也支持 `/news 科技和财经`，路径 /api/files/x 保持不变。',
    slashCommands: ['news'],
  }))
  assert.equal((markup.match(/inlineSlashCommand/g) ?? []).length, 3)
  assert.match(markup, /data-slash-command="news"/)
  assert.match(markup, />news</)
  assert.match(markup, /科技和财经/)
  assert.doesNotMatch(markup, />\/news</)
  assert.doesNotMatch(markup, /<code>\/news/)
  assert.match(markup, /新闻速览/)
  assert.doesNotMatch(markup, /data-slash-command="api"/)
})

test('用户消息中的技能命令渲染为标签', () => {
  const markup = renderToStaticMarkup(React.createElement(UserMessageBody, {
    message: { id: 'u1', content: '/news 这个技能是什么' },
    skills: [{ skill_name: 'news' }],
  }))
  assert.match(markup, /data-slash-command="news"/)
  assert.match(markup, />news</)
  assert.match(markup, /这个技能是什么/)
  assert.doesNotMatch(markup, />\/news</)
})

test('上下文压缩事件和完成提示正常渲染', () => {
  const running = getContextCompression({
    type: 'CUSTOM',
    name: 'context_compression',
    value: { status: 'running', before_tokens: 811700 },
  })
  assert.deepEqual(running, { status: 'running', beforeTokens: 811700, afterTokens: undefined })

  const completed = getContextCompression({
    type: 'CUSTOM',
    name: 'context_compression',
    value: JSON.stringify({ status: 'completed', before_tokens: 811700, after_tokens: 30500 }),
  })
  assert.deepEqual(completed, { status: 'completed', beforeTokens: 811700, afterTokens: 30500 })
  assert.equal(formatCompressionTokens(811700), '811.7k')
  assert.equal(formatCompressionTokens(30500), '30.5k')

  const runningMarkup = renderToStaticMarkup(React.createElement(ContextCompressionNotice, { state: running }))
  assert.match(runningMarkup, /正在压缩上下文…/)

  const markup = renderToStaticMarkup(React.createElement(ContextCompressionNotice, { state: completed }))
  assert.match(markup, /上下文已压缩/)
  assert.match(markup, /811\.7k → 30\.5k token/)
})

test('最新回答展示重新生成按钮和悬停提示', () => {
  const enabled = renderToStaticMarkup(React.createElement(MessageActions, {
    text: '回答',
    canRegenerate: true,
    onRegenerate() {},
  }))
  assert.match(enabled, /title="重新生成"/)
  assert.match(enabled, /aria-label="重新生成"/)
  assert.match(enabled, /M15\.6 7\.1A6 6 0 1 0 16 11/)

  const disabled = renderToStaticMarkup(React.createElement(MessageActions, {
    text: '回答',
  }))
  assert.doesNotMatch(disabled, /title="重新生成"/)
})

test('设备选择默认不启用，网页仅展示授权并引导本机开启', () => {
  const device = { id: 'device-a', name: '办公电脑', online: true, enabled: false, platform: 'win32', roots: ['D:\\工作'], capabilities: ['files.read'] }
  assert.equal(renderToStaticMarkup(React.createElement(DevicePicker, { devices: [], value: '', onChange() {} })), '')
  const picker = renderToStaticMarkup(React.createElement(DevicePicker, { devices: [{ ...device, enabled: true }], value: '', onChange() {} }))
  assert.match(picker, /aria-haspopup="listbox"/)
  assert.match(picker, /不使用客户端设备/)
  const detail = renderToStaticMarkup(React.createElement(DeviceDetail, { device, busy: false, onRevoke() {} }))
  assert.match(detail, /\u89e3\u7ed1\u8bbe\u5907/)
  for (const toolName of ['\u8bfb\u53d6\u6587\u4ef6', '\u5199\u5165\u6587\u4ef6', '\u7cbe\u786e\u7f16\u8f91', '\u8fd0\u884c\u547d\u4ee4', '\u641c\u7d22\u5185\u5bb9', '\u67e5\u627e\u6587\u4ef6', '\u6d4f\u89c8\u76ee\u5f55']) {
    assert.match(detail, new RegExp(toolName))
  }
  assert.match(detail, /\u672c\u673a\u8bbf\u95ee\u5df2\u5173\u95ed\uff0c\u4ee5\u4e0b\u5df2\u914d\u7f6e\u5de5\u5177\u6682\u4e0d\u53ef\u8c03\u7528/)
  assert.match(detail, /网页无法代为开启/)
  assert.doesNotMatch(detail, /role="switch"|已授权/)
  assert.match(detail, /D:\\工作/)
  const offline = renderToStaticMarkup(React.createElement(DeviceDetail, { device: { ...device, online: false }, busy: false, onRevoke() {} }))
  assert.match(offline, /设备当前离线/)
  assert.match(offline, /上次上报的工具配置/)
  assert.match(offline, /已配置，设备离线/)
})

test('桌面工具权限兼容全量、轻量和新旧能力混合', () => {
  const policy = capabilities => ({ enabled: true, revision: 1, roots: [], approvalMode: 'confirm', capabilities })
  assert.deepEqual(enabledDeviceTools(policy(['read','write','edit','shell','grep','find','ls'])), ['read','write','edit','shell','grep','find','ls'])
  assert.deepEqual(enabledDeviceTools(policy(['read','write','edit','shell'])), ['read','write','edit','shell'])
  assert.deepEqual(enabledDeviceTools(policy(['files.read','files.write','command.run'])), ['read','write','edit','shell','grep','find','ls'])
  assert.deepEqual(enabledDeviceTools(policy(['read','files.write'])), ['read','write','edit'])
})

test('设备执行记录展示七个 device_ 工具对应的中文操作名', () => {
  const operations = {
    read: '读取文件', write: '写入文件', edit: '精确编辑', shell: '运行命令', grep: '搜索内容', find: '查找文件', ls: '浏览目录',
  }
  const tasks = Object.keys(operations).map((operation, index) => ({
    id: String(index), device_id: 'device-a', operation, arguments: { path: 'D:\\工作' }, status: 'succeeded', output: '', result: null, cancel_requested: false, created_at: index,
  }))
  const html = renderToStaticMarkup(React.createElement(DeviceTaskList, { tasks, busy: '', onCancel() {} }))
  for (const label of Object.values(operations)) assert.match(html, new RegExp(label))
})

test('渠道任务区分执行和投递状态，只对已有结果提供补发', () => {
  const html = renderToStaticMarkup(React.createElement(ChannelJobList, {
    jobs: [
      { id: 'a', channel: 'feishu', binding_id: 1, message_id: 'm1', execution_status: 'completed', delivery_status: 'failed', error: '发送失败' },
      { id: 'b', channel: 'weixin_clawbot', binding_id: 2, message_id: 'm2', execution_status: 'uncertain', delivery_status: 'pending', error: '需要人工核对' },
    ], error: '', busy: null, act: async () => {},
  }))
  assert.equal((html.match(/重试投递/g) || []).length, 1)
  assert.match(html, /需要核对/)
  assert.match(html, /结束异常任务/)
  assert.doesNotMatch(html, /重新运行|重新执行工具/)
})

test('审批面板展示参数、操作层级和受限权限，并保留嵌套编辑能力', () => {
  const data = {
    interrupt_id: 'i1',
    action_requests: [{ name: 'get_weather', description: '工具执行等待批准', args: { location: '南阳' } }],
    review_configs: [{ action_name: 'get_weather', allowed_decisions: ['approve', 'reject'] }],
  }
  const html = renderToStaticMarkup(React.createElement(InterruptPanel, {
    showInterrupt: true, interruptData: data, onInterruptAction() {}, onAskUserResponse() {},
  }))
  assert.match(html, /确认后继续/)
  assert.match(html, /等待确认/)
  assert.match(html, /南阳/)
  assert.match(html, /批准执行/)
  assert.doesNotMatch(html, /工具执行等待批准/)
  assert.match(html, /disabled=""[^>]*>编辑参数/)
  assert.equal(isDecisionAllowedForAllActions(data, 'edit'), false)
  const args = { filters: [{ city: '南阳', count: 2 }] }
  const updated = updateValueAtPath(args, ['filters', 0, 'city'], '北京')
  assert.equal(updated.filters[0].city, '北京')
  assert.equal(args.filters[0].city, '南阳')
  const editable = renderToStaticMarkup(React.createElement(InterruptArgFields, {
    value: args, path: [], disabled: false, onChange() {},
  }))
  assert.match(editable, /type="number"/)
  assert.match(editable, /value="南阳"/)
  const hidden = renderToStaticMarkup(React.createElement(InterruptPanel, {
    showInterrupt: false, interruptData: data, onInterruptAction() {}, onAskUserResponse() {},
  }))
  assert.equal(hidden, '')
  if (process.env.DEEPCLAW_APPROVAL_PREVIEW) {
    data.review_configs[0].allowed_decisions.push('edit')
    const preview = renderToStaticMarkup(React.createElement(InterruptPanel, {
      showInterrupt: true, interruptData: data, onInterruptAction() {}, onAskUserResponse() {},
    }))
    const css = readFileSync(new URL('../components/chat/interrupt/InterruptPanel.module.css', import.meta.url), 'utf8')
    writeFileSync(process.env.DEEPCLAW_APPROVAL_PREVIEW, `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>body{margin:0;padding:60px 24px;background:#f7f9fb;font-family:"Segoe UI","Microsoft YaHei",sans-serif}main{max-width:880px;margin:auto}*{box-sizing:border-box}${css}</style><main>${preview}</main></html>`)
  }
})

test('人工提问保留选项和自定义回答能力', () => {
  const html = renderToStaticMarkup(React.createElement(InterruptPanel, {
    showInterrupt: true,
    interruptData: { action_requests: [{ name: 'ask_user', args: {
      question: '选择查询范围', options: [{ label: '今天', description: '仅查询今天' }], custom: true,
    } }] },
    onInterruptAction() {}, onAskUserResponse() {},
  }))
  assert.match(html, /选择查询范围/)
  assert.match(html, /仅查询今天/)
  assert.match(html, /输入自己的答案/)
})

/**
 * 用真实 Hook 和模拟 SSE 验证人工审批恢复链路。
 *
 * Args:
 *   无。
 */
function createResumeHarness() {
  const runtime = createThreadRuntime('thread')
  runtime.runId = 'run'
  const state = { processing: false, status: 'ready', retry: null }
  const message = {
    ...placeholder(), duration: 500,
    content: '正在查询。',
    contentBlocks: [{ id: 'local_content_1', content: '正在查询。' }],
    reasoningContent: '需要天气工具。',
    reasoningBlocks: [{ id: 'local_reasoning_1', content: '需要天气工具。' }],
    messageItems: [
      { id: 'r1', type: 'reasoning', reasoningBlockId: 'local_reasoning_1' },
      { id: 'c1', type: 'content', contentBlockId: 'local_content_1' },
      { id: 't1', type: 'tool', toolCallId: 't1' },
    ],
    toolData: [{ toolCall: { id: 't1', name: 'get_weather', args: { location: '南阳' } }, approvalStatus: 'pending' }],
  }
  const noop = () => {}
  const deps = new Proxy({
    messages: [{ id: 'u1', role: 'user', content: '南阳天气' }, message],
    interruptData: { interrupt_id: 'interrupt-1', action_requests: [{ name: 'get_weather' }] },
    aguiApiPath: '/api/agui/runs',
    activeThreadIdRef: { current: 'thread' },
    streamGenerationRef: { current: 0 },
    messagesRef: { current: [] },
    currentAssistantMessageIdRef: { current: 'local' },
    currentRunIdRef: { current: 'run' },
    currentRunInputRef: { current: { messages: [{ id: 'u1', role: 'user', content: '南阳天气' }] } },
    requestModeRef: { current: 'agent' },
    requestKnowledgeBaseRef: { current: null },
    lastAssistantStreamEventRef: { current: null },
    reasoningBlockCounterRef: { current: 1 },
    contentBlockCounterRef: { current: 1 },
    reasoningStartTimeRef: { current: null },
    toolCallStartTimesRef: { current: {} },
    toolCallArgsRef: { current: {} },
    processedToolCallIdsRef: { current: new Set() },
    lastEventIdRef: { current: null },
    abortControllerRef: { current: null },
    getThreadRuntime: () => runtime,
    withAuthHeaders: (headers) => headers,
    setIsProcessing: (value) => { state.processing = value },
    setStatus: (value) => { state.status = value },
    requestJson: async () => ({ messages: [] }),
    loadHistorySessions: async () => {},
    upsertHistorySession: () => {},
    registerRetryAction: (_, action) => { state.retry = action },
    applyAssistantError: (_, error) => {
      deps.updateAssistantMessage((current) => ({ ...current, error: error.chatError }))
    },
    updateAssistantMessage: (update) => {
      deps.messagesRef.current = deps.messagesRef.current.map((current) => current.id === 'local' ? update(current) : current)
    },
    setMessagesAndRef: (update) => {
      deps.messagesRef.current = typeof update === 'function' ? update(deps.messagesRef.current) : update
    },
    addMessage: (next) => { deps.messagesRef.current.push(next) },
  }, { get: (target, key) => key in target ? target[key] : noop })
  deps.messagesRef.current = deps.messages
  let actions
  function Harness() {
    actions = useChatRuntime(deps)
    return null
  }
  renderToStaticMarkup(React.createElement(Harness))
  return { actions, deps, state, runtime }
}

test('真实审批恢复链路不追加用户消息或等待气泡，并保持内容块唯一', async () => {
  const originalFetch = globalThis.fetch
  const originalWindow = globalThis.window
  globalThis.window = { location: { origin: 'http://localhost' } }
  try {
    for (const decision of ['approve', 'reject']) {
      const harness = createResumeHarness()
      let posted
      globalThis.fetch = async (url, init) => {
        if (url.endsWith('/resume')) {
          posted = JSON.parse(init.body)
          return Response.json({ runId: 'run' })
        }
        const events = [
          { type: 'TOOL_CALL_RESULT', toolCallId: 't1', content: decision === 'approve' ? '晴天' : '用户已拒绝执行。' },
          { type: 'REASONING_MESSAGE_CONTENT', delta: '整理结果。' },
          { type: 'REASONING_MESSAGE_END' },
          { type: 'TEXT_MESSAGE_CONTENT', delta: '已处理。' },
          { type: 'RUN_FINISHED' },
        ]
        return new Response(events.map((event, index) => `id: run:${index + 1}\ndata: ${JSON.stringify(event)}\n\n`).join(''))
      }
      await harness.actions.handleInterruptAction(decision)
      const messages = harness.deps.messagesRef.current
      assert.equal(messages.length, 2)
      assert.equal(messages.filter((message) => message.role === 'user').length, 1)
      assert.equal(posted.resume[0].interruptId, 'interrupt-1')
      assert.equal(posted.resume[0].payload.decisions[0].type, decision)
      const assistant = messages[1]
      assert.equal(assistant.content, '正在查询。已处理。')
      assert.equal(assistant.toolData[0].toolOutput.length, 2)
      assert.equal(new Set(assistant.contentBlocks.map((block) => block.id)).size, 2)
      assert.equal(new Set(assistant.reasoningBlocks.map((block) => block.id)).size, 2)
      assert.equal(harness.state.processing, false)
      assert.equal(harness.state.status, 'ready')
      assert.equal(harness.runtime.processing, false)
    }
  } finally {
    globalThis.fetch = originalFetch
    globalThis.window = originalWindow
  }
})

test('审批恢复失败结束等待，重试复用原 interrupt 和决定', async () => {
  const originalFetch = globalThis.fetch
  const originalWindow = globalThis.window
  globalThis.window = { location: { origin: 'http://localhost' } }
  try {
    const harness = createResumeHarness()
    const requests = []
    globalThis.fetch = async (_, init) => {
      requests.push(JSON.parse(init.body).resume)
      return Response.json({ detail: '服务暂不可用' }, { status: 503 })
    }
    await harness.actions.handleInterruptAction('reject')
    assert.equal(harness.state.processing, false)
    assert.equal(harness.state.status, 'error')
    assert.equal(harness.deps.messagesRef.current[1].error.kind, 'resume')
    await harness.state.retry()
    assert.deepEqual(requests[1], requests[0])
    assert.equal(harness.deps.messagesRef.current.length, 2)
    assert.equal(harness.deps.messagesRef.current[1].toolData[0].toolOutput.length, 1)
  } finally {
    globalThis.fetch = originalFetch
    globalThis.window = originalWindow
  }
})

test('浏览器时钟记录恢复工具与思考耗时，重复事件不能重置计时', async () => {
  const originalFetch = globalThis.fetch
  const originalWindow = globalThis.window
  const originalNow = Date.now
  let now = 100000
  Date.now = () => now
  globalThis.window = { location: { origin: 'http://localhost' } }
  try {
    const harness = createResumeHarness()
    const steps = [
      [101000, { type: 'TOOL_CALL_START', toolCallId: 't1', toolCallName: 'get_weather' }],
      [103000, { type: 'TOOL_CALL_START', toolCallId: 't1', toolCallName: 'get_weather' }],
      [104000, { type: 'TOOL_CALL_END', toolCallId: 't1' }],
      [105000, { type: 'CUSTOM', name: 'deepclaw_tool_execution_started', value: { tool_call_id: 't1' } }],
      [106000, { type: 'CUSTOM', name: 'deepclaw_tool_execution_started', value: { tool_call_id: 't1' } }],
      [107000, { type: 'TOOL_CALL_RESULT', toolCallId: 't1', content: '晴天', duration: 999999 }],
      [109000, { type: 'TOOL_CALL_RESULT', toolCallId: 't1', content: '晴天' }],
      [110000, { type: 'REASONING_MESSAGE_CONTENT', delta: '整理' }],
      [112000, { type: 'REASONING_MESSAGE_CONTENT', delta: '结果' }],
      [115000, { type: 'REASONING_MESSAGE_END' }],
      [116000, { type: 'RUN_FINISHED' }],
    ]
    globalThis.fetch = async (url) => {
      if (url.endsWith('/resume')) return Response.json({ runId: 'run' })
      let index = 0
      return new Response(new ReadableStream({
        pull(controller) {
          if (index === steps.length) return controller.close()
          const [time, event] = steps[index++]
          now = time
          controller.enqueue(new TextEncoder().encode(`id: run:${index}\ndata: ${JSON.stringify(event)}\n\n`))
        },
      }, { highWaterMark: 0 }))
    }
    await harness.actions.handleInterruptAction('approve')
    const assistant = harness.deps.messagesRef.current[1]
    assert.equal(assistant.toolData[0].startedAt, 105000)
    assert.equal(assistant.toolData[0].duration, 2000)
    assert.equal(assistant.reasoningBlocks.at(-1).startedAt, 110000)
    assert.equal(assistant.reasoningBlocks.at(-1).duration, 5000)
    assert.equal(assistant.duration, 16500)
    assert.equal(assistant.toolData[0].toolOutput.length, 2)
  } finally {
    globalThis.fetch = originalFetch
    globalThis.window = originalWindow
    Date.now = originalNow
  }
})

test('MCP 进度更新对应工具卡片并在完成前展示服务端状态', async () => {
  const originalFetch = globalThis.fetch
  const originalWindow = globalThis.window
  globalThis.window = { location: { origin: 'http://localhost' } }
  try {
    const harness = createResumeHarness()
    globalThis.fetch = async (url) => {
      if (url.endsWith('/resume')) return Response.json({ runId: 'run' })
      const events = [
        { type: 'TOOL_CALL_START', toolCallId: 't1', toolCallName: 'slow_calculation' },
        {
          type: 'CUSTOM', name: 'mcp_progress', value: {
            tool_call_id: 't1', progress: 2, total: 5, message: '计算中 2/5',
          },
        },
        { type: 'RUN_FINISHED' },
      ]
      return new Response(events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(''))
    }

    await harness.actions.handleInterruptAction('approve')

    const progress = harness.deps.messagesRef.current[1].toolData[0].progress
    assert.deepEqual(progress, { value: 2, total: 5, message: '计算中 2/5' })
    const html = renderToStaticMarkup(React.createElement(ToolCard, {
      toolData: harness.deps.messagesRef.current[1].toolData[0],
    }))
    assert.match(html, /计算中 2\/5/)
    assert.match(html, /aria-valuenow="2"/)
    assert.match(html, /aria-valuemax="5"/)
    assert.match(html, />40%<\/span>/)
  } finally {
    globalThis.fetch = originalFetch
    globalThis.window = originalWindow
  }
})

test('没有实际工具开始事件时，批准和拒绝都不推算工具耗时', async () => {
  const originalFetch = globalThis.fetch
  const originalWindow = globalThis.window
  const originalNow = Date.now
  globalThis.window = { location: { origin: 'http://localhost' } }
  try {
    for (const decision of ['approve', 'reject']) {
      let now = 50000
      Date.now = () => now
      const harness = createResumeHarness()
      globalThis.fetch = async (url) => {
        if (url.endsWith('/resume')) return Response.json({ runId: 'run' })
        now = 53000
        return new Response([
          { type: 'TOOL_CALL_RESULT', toolCallId: 't1', content: '结果' },
          { type: 'RUN_FINISHED' },
        ].map((event) => `data: ${JSON.stringify(event)}\n\n`).join(''))
      }
      await harness.actions.handleInterruptAction(decision)
      assert.equal(harness.deps.messagesRef.current[1].toolData[0].duration, undefined)
    }
  } finally {
    globalThis.fetch = originalFetch
    globalThis.window = originalWindow
    Date.now = originalNow
  }
})

test('执行中的思考和工具显示实时耗时，人工等待和历史缺失计时不展示伪造值', () => {
  const originalNow = Date.now
  Date.now = () => 10000
  try {
    const msg = {
      ...placeholder(),
      reasoningBlocks: [{ id: 'r', content: '思考内容', startedAt: 5000 }],
      toolData: [{ toolCall: { id: 't', name: 'weather', args: {} }, startedAt: 7000 }],
    }
    const render = (message, isProcessing) => renderToStaticMarkup(React.createElement(ProcessSummary, {
      msg: message, reasoningBlocks: message.reasoningBlocks, isProcessing,
      toolCallDurations: { t: 88888 },
    }))
    const html = render(msg, true)
    assert.match(html, /reasoningDuration[^>]*>5s</)
    assert.match(html, /toolDuration[^>]*>3s</)
    const pending = render({ ...msg, toolData: [{ ...msg.toolData[0], approvalStatus: 'pending' }] }, true)
    assert.doesNotMatch(pending, /toolDuration/)
    const history = render({ ...msg, startedAt: undefined,
      reasoningBlocks: [{ id: 'r', content: '思考内容' }],
      toolData: [{ toolCall: msg.toolData[0].toolCall }],
    }, false)
    assert.doesNotMatch(history, /reasoningDuration|toolDuration|总耗时/)
  } finally {
    Date.now = originalNow
  }
})

test('批准和拒绝写入工具输出，恢复沿用原 assistant 且不复制审批决定', () => {
  for (const decision of [{ type: 'approve' }, { type: 'reject', message: '用户已拒绝执行。' }]) {
    const message = {
      ...placeholder(), duration: 500,
      toolData: [{ toolCall: { id: 't1', name: 'get_weather', args: { location: '南阳' } } }],
    }
    const actions = [{ name: 'get_weather' }]
    const decided = recordToolDecisions(message, actions, [decision])
    const repeated = recordToolDecisions(decided, actions, [decision])
    assert.equal(repeated.toolData[0].toolOutput.length, 1)
    assert.equal(repeated.toolData[0].toolOutput[0].kind, 'decision')
    assert.match(repeated.toolData[0].toolOutput[0].content, decision.type === 'approve' ? /批准/ : /拒绝/)
    const resumed = resumeAssistantMessage(repeated, 5000)
    assert.equal(resumed.id, message.id)
    assert.equal(resumed.role, 'ai')
    assert.equal(resumed.startedAt, 4500)
    assert.equal(resumed.duration, undefined)
    assert.equal(message.toolData[0].toolOutput, undefined)
    const html = renderToStaticMarkup(React.createElement(ToolCard, { toolData: resumed.toolData[0] }))
    assert.doesNotMatch(html, /工具执行成功/)
    assert.match(html, decision.type === 'approve' ? /等待执行/ : /已拒绝/)
  }
})

test('同名工具只更新本次待审批调用，参数编辑和执行结果都保留', () => {
  const message = {
    ...placeholder(),
    toolData: [
      { toolCall: { id: 'old', name: 'weather', args: {} }, toolOutput: [{ tool_call_id: 'old', content: '旧结果' }] },
      { toolCall: { id: 't1', name: 'weather', args: {} }, approvalStatus: 'pending' },
    ],
  }
  const edited = recordToolDecisions(message, [{ name: 'weather' }], [
    { type: 'edit', edited_action: { name: 'weather', args: { city: '北京' } } },
  ])
  assert.deepEqual(edited.toolData[1].toolCall.args, { city: '北京' })
  assert.equal(edited.toolData[0], message.toolData[0])
  const completed = mergeAssistantProcessSnapshot(edited, snapshot, 'u1')
  assert.equal(completed.toolData[1].toolOutput.length, 2)
  assert.equal(completed.toolData[1].toolOutput[1].content, '晴天')
  const repeated = mergeAssistantProcessSnapshot(completed, snapshot, 'u1')
  assert.equal(repeated.toolData[1].toolOutput.length, 2)
})

test('快照恢复本轮思考、工具参数和结果，重复快照不重复展示', () => {
  const message = mergeAssistantProcessSnapshot(placeholder(), snapshot, 'u1')
  assert.equal(message.reasoningContent, '先查询天气')
  assert.deepEqual(message.toolData[0].toolCall.args, { city: '北京' })
  assert.equal(message.toolData[0].toolOutput[0].content, '晴天')
  assert.equal(message.id, 'local')
  assert.equal(message.startedAt, 1000)
  assert.equal(message.duration, undefined)
  const repeated = mergeAssistantProcessSnapshot(message, snapshot, 'u1')
  assert.equal(repeated.reasoningBlocks.length, 1)
  assert.equal(repeated.toolData.length, 1)
  assert.equal(repeated.messageItems.length, 2)
})

test('起始快照不会串入上一轮思考和工具', () => {
  const message = placeholder()
  assert.equal(mergeAssistantProcessSnapshot(message, snapshot, 'u2'), message)
  assert.equal(mergeAssistantProcessSnapshot(message, snapshot, undefined), message)
})

test('快照补齐丢失的思考尾段并保留已有耗时', () => {
  const streamed = {
    ...placeholder(), reasoningContent: '先查询',
    reasoningBlocks: [{ id: 'r', content: '先查询', duration: 50 }],
    messageItems: [{ id: 'ri', type: 'reasoning', reasoningBlockId: 'r' }],
  }
  const completed = mergeAssistantProcessSnapshot(streamed, snapshot, 'u1')
  assert.equal(completed.reasoningContent, '先查询天气')
  assert.equal(completed.reasoningBlocks[0].content, '先查询天气')
  assert.equal(completed.reasoningBlocks[0].duration, 50)
  assert.equal(completed.reasoningBlocks.length, 1)
})

test('结束快照保留流式过程和浏览器耗时', () => {
  const streamed = { ...mergeAssistantProcessSnapshot(placeholder(), snapshot, 'u1'), duration: 300 }
  streamed.reasoningBlocks[0].duration = 50
  streamed.toolData[0].duration = 100
  const completed = mergeAssistantProcessSnapshot(streamed, snapshot, 'u1')
  assert.equal(completed.duration, 300)
  assert.equal(completed.reasoningBlocks[0].duration, 50)
  assert.equal(completed.toolData[0].duration, 100)
})

test('历史工具结果在没有前置调用消息时仍保留工具名称', () => {
  const messages = toHistoryMessages([
    { id: 'u1', type: 'human', content: '生成文件' },
    {
      id: 't1', type: 'tool', name: 'write_file', tool_call_id: 'call-1',
      content: JSON.stringify({ file_id: 'f1', name: '报告.md' }),
    },
  ])

  assert.equal(messages[1].toolData[0].toolCall.name, 'write_file')
})

test('历史结构化思考能恢复，且不混入回答正文', () => {
  const messages = toHistoryMessages([
    { id: 'u1', type: 'human', content: '你好' },
    { id: 'a1', type: 'ai', content: [
      { type: 'thinking', thinking: '思考一' },
      { type: 'reasoning', reasoning: '思考二' },
      { type: 'reasoning', summary: [{ type: 'summary_text', text: '思考三' }] },
      { type: 'text', text: '你好！' },
    ] },
  ])
  assert.equal(messages[1].reasoningContent, '思考一思考二思考三')
  assert.equal(messages[1].content, '你好！')
})

test('工具之间的中间正文在下一步开始时隐藏，只保留最终结果', () => {
  const message = {
    id: 'a1',
    content: '',
    contentBlocks: [
      { id: 'c1', content: '先读取文件' },
      { id: 'c2', content: '再生成图表' },
      { id: 'c3', content: '最终结果' },
    ],
    messageItems: [
      { id: 'content_item_c1', type: 'content', contentBlockId: 'c1' },
      { id: 'tool_item_t1', type: 'tool', toolCallId: 't1' },
      { id: 'content_item_c2', type: 'content', contentBlockId: 'c2' },
      { id: 'tool_item_t2', type: 'tool', toolCallId: 't2' },
      { id: 'content_item_c3', type: 'content', contentBlockId: 'c3' },
    ],
    toolData: [
      { toolCall: { id: 't1', name: 'read_chat_file', args: {} }, toolOutput: [] },
      { toolCall: { id: 't2', name: 'generate_chart', args: {} }, toolOutput: [] },
    ],
  }

  assert.deepEqual([...getAnswerContentBlockIds(message)], ['c3'])

  const beforeAnyTool = {
    ...message,
    contentBlocks: [{ id: 'c1', content: '先读取文件' }],
    messageItems: [{ id: 'content_item_c1', type: 'content', contentBlockId: 'c1' }],
    toolData: [],
  }
  assert.deepEqual([...getAnswerContentBlockIds(beforeAnyTool)], ['c1'])
})

test('已有正文展示项时仍补齐缺失的过程展示项', () => {
  const message = mergeAssistantProcessSnapshot(placeholder(), snapshot, 'u1')
  message.content = '北京晴天'
  message.messageItems = [{ id: 'c', type: 'content', contentBlockId: 'local_content_legacy' }]
  const items = getAssistantMessageItems(message)
  assert.equal(items.filter((item) => item.type === 'reasoning').length, 1)
  assert.equal(items.filter((item) => item.type === 'tool').length, 1)
  assert.equal(items.filter((item) => item.type === 'content').length, 1)
})

test('真实思考和工具默认折叠并在结束后保留，纯等待不提供查看入口', () => {
  const message = mergeAssistantProcessSnapshot(placeholder(), snapshot, 'u1')
  for (const isProcessing of [true, false]) {
    const html = renderToStaticMarkup(React.createElement(ProcessSummary, {
      msg: { ...message, duration: isProcessing ? undefined : 300 },
      reasoningBlocks: message.reasoningBlocks, isProcessing,
    }))
    assert.match(html, /<details class="processSummary">/)
    assert.match(html, /<summary[^>]*>[\s\S]*查看[\s\S]*<\/summary>/)
    assert.match(html, /<details class="reasoningContainer"><summary class="reasoningHeader">[\s\S]*?<\/summary><div class="reasoningContent">先查询天气/)
    assert.match(html, /weather/)
  }
  const html = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg: { ...placeholder(), duration: 300 }, reasoningBlocks: [], isProcessing: false,
  }))
  assert.equal(html, '')
  const historyHtml = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg: { id: 'history', role: 'ai', content: '你好' }, reasoningBlocks: [], isProcessing: false,
  }))
  assert.equal(historyHtml, '')
  const waitingHtml = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg: placeholder(), reasoningBlocks: [], isProcessing: true,
  }))
  assert.match(waitingHtml, /正在处理中/)
  assert.doesNotMatch(waitingHtml, /查看|<summary|processSummaryDetails/)

  const firstTurn = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg: { ...placeholder(), content: '你好', duration: 300, thinkingRequest: 'completed' },
    reasoningBlocks: [], isProcessing: false,
  }))
  assert.match(firstTurn, /<details class="processSummary">/)
  assert.match(firstTurn, /执行过程/)
  assert.match(firstTurn, /本次未返回思考内容，也没有调用工具/)
})


test('角色页按服务端权限目录渲染，只读与可管理状态区分按钮', () => {
  const baseProps = {
    catalog: [
      { id: 'admin', name: '管理员', description: '平台内置管理员', builtin: true, user_count: 1, permissions: [] },
      { id: 'reviewer', name: '内容审核', description: '负责审核知识内容', builtin: false, user_count: 2, permissions: [{ path: '/api/rag/*', action: 'read' }] },
    ],
    permissionDefinitions: [
      { group: '知识库', code: 'knowledge.view', name: '查看知识库', description: '查看知识库与文档。', rules: [{ path: '/api/rag/*', action: 'read' }] },
      { group: '知识库', code: 'knowledge.manage', name: '管理知识库', description: '上传与删除知识内容。', rules: [{ path: '/api/rag/*', action: 'write' }] },
    ],
    loading: false, busy: false, notice: '', error: '',
    onCreateRole: async () => true, onSaveRole: async () => true,
    onDeleteRole: async () => true, onSavePermissions: async () => true,
  }
  const denied = renderToStaticMarkup(React.createElement(RbacManagementView, { ...baseProps, canView: false, canManage: false }))
  assert.match(denied, /没有查看角色的权限/)

  const readOnly = renderToStaticMarkup(React.createElement(RbacManagementView, { ...baseProps, canView: true, canManage: false }))
  assert.match(readOnly, /角色清单/)
  assert.match(readOnly, /内容审核/)
  assert.match(readOnly, /知识库/)
  assert.doesNotMatch(readOnly, /新建角色/)

  const manager = renderToStaticMarkup(React.createElement(RbacManagementView, { ...baseProps, canView: true, canManage: true }))
  assert.match(manager, /新建角色/)
  assert.match(manager, /内置角色/)

  const editable = renderToStaticMarkup(React.createElement(RbacManagementView, {
    ...baseProps, canView: true, canManage: true, catalog: [baseProps.catalog[1]],
  }))
  assert.match(editable, /保存修改/)
  assert.match(editable, /删除角色/)
  assert.match(editable, /知识库/)
})


test('异步子代理通知转换为任务卡片并锁存终态', () => {
  const history = toHistoryMessages([
    { id: 'u1', role: 'user', content: '查询进度' },
    {
      id: 'n1',
      type: 'human',
      content: '<task-notification>done</task-notification>',
      additional_kwargs: {
        lc_source: 'async_subagent',
        lc_data: {
          task_id: 'task-1',
          agent_name: 'researcher',
          status: 'success',
          run_id: 'run-1',
        },
      },
    },
    { id: 'a1', role: 'assistant', content: '已完成' },
  ])
  assert.deepEqual(history.map((item) => item.role), ['user', 'subagent', 'ai'])
  assert.equal(history[1].subagentNotice.taskId, 'task-1')
  assert.equal(history[1].subagentNotice.status, 'success')

  const merged = mergeAsyncSubagentNotices(history, [{
    id: 'n2',
    role: 'subagent',
    content: '',
    subagentNotice: {
      taskId: 'task-1',
      agentName: 'researcher',
      status: 'running',
    },
  }])
  assert.equal(merged.filter((item) => item.role === 'subagent').length, 1)
  assert.equal(merged[1].subagentNotice.status, 'success')

  const withSecondTask = mergeAsyncSubagentNotices(merged, [{
    id: 'n3',
    role: 'subagent',
    content: '',
    subagentNotice: {
      taskId: 'task-2',
      agentName: 'coder',
      status: 'running',
    },
  }])
  assert.equal(withSecondTask.filter((item) => item.role === 'subagent').length, 2)
})

test('快照中的异步子代理通知不打断助手内容合并', () => {
  const current = {
    id: 'assistant-live',
    role: 'ai',
    content: '',
    messageItems: [],
    toolData: [],
  }
  const merged = mergeAssistantProcessSnapshot(current, [
    { id: 'u1', role: 'user', content: '继续' },
    {
      id: 'n1',
      type: 'human',
      content: 'notice',
      additional_kwargs: {
        lc_source: 'async_subagent',
        lc_data: {
          task_id: 'task-1',
          agent_name: 'researcher',
          status: 'success',
        },
      },
    },
    {
      id: 'a1',
      type: 'ai',
      content: '后台结果已经返回。',
      tool_calls: [{ id: 'tool-1', name: 'search', args: { query: 'x' } }],
    },
  ], 'u1')
  assert.equal(merged.toolData?.length, 1)
  assert.equal(merged.toolData?.[0]?.toolCall.name, 'search')
})


test('启动工具与完成通知聚合为同一条子代理任务', () => {
  const history = toHistoryMessages([
    { id: 'u1', role: 'user', content: '检查未提交改动' },
    {
      id: 'a1',
      role: 'assistant',
      content: '',
      toolCalls: [{
        id: 'call-1',
        type: 'function',
        function: {
          name: 'start_async_task',
          arguments: JSON.stringify({
            description: '检查未提交改动',
            subagent_type: 'reviewer',
          }),
        },
      }],
    },
    {
      id: 't1',
      role: 'tool',
      tool_call_id: 'call-1',
      content: 'Launched async subagent. task_id: task-abc',
    },
    {
      id: 'n1',
      type: 'human',
      content: [{
        type: 'text',
        text: '<task-notification>\n<result>\n发现 1 个问题\n</result>\n</task-notification>\n',
      }],
      additional_kwargs: {
        lc_source: 'async_subagent',
        lc_data: {
          task_id: 'task-abc',
          agent_name: 'reviewer',
          status: 'success',
          run_id: 'run-1',
        },
      },
    },
  ])
  const subagents = history.filter((item) => item.role === 'subagent')
  assert.equal(subagents.length, 1)
  assert.equal(subagents[0].subagentNotice.taskId, 'task-abc')
  assert.equal(subagents[0].subagentNotice.title, '检查未提交改动')
  assert.equal(subagents[0].subagentNotice.status, 'success')
  assert.equal(subagents[0].subagentNotice.summary, '发现 1 个问题')
})

test('子代理状态浮层按运行中和已完成显示 Orca 风格条目', () => {
  const requestJson = async () => ({})
  const runningHtml = renderToStaticMarkup(React.createElement(AsyncSubagentDock, {
    initialExpanded: true,
    threadId: 'thread-1',
    requestJson,
    items: [{
      id: 'task-1',
      createdAt: Date.now(),
      notice: {
        taskId: 'task-1',
        agentName: 'reviewer',
        toolName: 'task',
        status: 'running',
        title: '检查未提交改动',
      },
    }],
  }))
  assert.match(runningHtml, /子智能体 · 1 个运行中/)
  assert.match(runningHtml, /检查未提交改动/)
  assert.match(runningHtml, /工作中/)
  assert.match(runningHtml, />子智能体</)
  assert.match(runningHtml, /reviewer/)
  assert.match(runningHtml, />停止<\/button>/)


  const completedHtml = renderToStaticMarkup(React.createElement(AsyncSubagentDock, {
    initialExpanded: true,
    threadId: 'thread-1',
    requestJson,
    items: [{
      id: 'task-1',
      notice: {
        taskId: 'task-1',
        agentName: 'reviewer',
        toolName: 'task',
        status: 'success',
        title: '检查未提交改动',
        summary: '发现 1 个问题',
      },
    }],
  }))
  assert.match(completedHtml, /子智能体 · 1 个已完成/)
  assert.match(completedHtml, /发现 1 个问题/)
  assert.match(completedHtml, />子智能体</)
  assert.doesNotMatch(completedHtml, /停止<\/button>/)
})


test('异步 task 工具卡片进入执行过程列表，同时保留底部子智能体胶囊', () => {
  const history = toHistoryMessages([
    { id: 'u1', role: 'user', content: '后台检查工作区' },
    {
      id: 'a1',
      role: 'assistant',
      content: '',
      toolCalls: [{
        id: 'task-bg-1',
        type: 'function',
        function: {
          name: 'task',
          arguments: JSON.stringify({
            description: '后台检查工作区结构',
            subagent_type: 'general-purpose',
            execution_mode: 'async',
          }),
        },
      }],
    },
    {
      id: 't1',
      role: 'tool',
      tool_call_id: 'task-bg-1',
      content: JSON.stringify({
        status: 'started',
        task_id: 'bg-1',
        tool_name: 'task',
        agent_name: 'general-purpose',
        title: '后台检查工作区结构',
        execution_mode: 'async',
      }),
    },
  ])
  const assistant = history.find((item) => item.role === 'ai')
  const html = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg: assistant,
    reasoningBlocks: [],
    isProcessing: false,
  }))
  assert.match(html, /异步子智能体/)
  assert.match(html, /后台检查工作区结构/)
  assert.match(html, /1 个工具调用/)

  const subagentItems = history
    .filter((item) => item.role === 'subagent' && item.subagentNotice)
    .map((item) => ({ id: item.id, notice: item.subagentNotice }))
  const dockHtml = renderToStaticMarkup(React.createElement(AsyncSubagentDock, {
    initialExpanded: true,
    items: subagentItems,
  }))
  assert.match(dockHtml, /子智能体 · 1 个运行中/)
  assert.match(dockHtml, />子智能体</)
  assert.doesNotMatch(dockHtml, /general-purpose/)
})


test('同步 task 作为普通工具卡片渲染，不进入异步子代理浮层', () => {
  for (const args of [
    { description: '检查工作区结构', subagent_type: 'general-purpose' },
    { description: '检查工作区结构', subagent_type: 'general-purpose', execution_mode: 'sync' },
  ]) {
    const history = toHistoryMessages([
      { id: 'u1', role: 'user', content: '调用一个子智能体' },
      {
        id: 'a1',
        role: 'assistant',
        content: '',
        toolCalls: [{
          id: 'task-call-1',
          type: 'function',
          function: {
            name: 'task',
            arguments: JSON.stringify(args),
          },
        }],
      },
      {
        id: 't1',
        role: 'tool',
        tool_call_id: 'task-call-1',
        content: '工作区共 47 个文件，其中 Markdown 23 个。',
      },
    ])
    const subagents = history.filter((item) => item.role === 'subagent')
    assert.equal(subagents.length, 0)
    const assistant = history.find((item) => item.role === 'ai')
    assert.equal(assistant?.toolData?.[0]?.toolCall.name, 'task')
    assert.match(assistant?.toolData?.[0]?.toolOutput?.[0]?.content || '', /47 个文件/)

    const html = renderToStaticMarkup(React.createElement(ProcessSummary, {
      msg: assistant,
      reasoningBlocks: [],
      isProcessing: false,
    }))
    assert.match(html, /子智能体/)
    assert.match(html, /检查工作区结构/)
    assert.doesNotMatch(html, /工作中|1 个运行中/)
  }
})


test('task 默认异步启动与 background_task 通知聚合同一条任务', () => {
  const history = toHistoryMessages([
    { id: 'u1', role: 'user', content: '后台检查工作区' },
    {
      id: 'a1',
      role: 'assistant',
      content: '',
      toolCalls: [{
        id: 'task-bg-1',
        type: 'function',
        function: {
          name: 'task',
          arguments: JSON.stringify({
            description: '检查工作区结构',
            subagent_type: 'general-purpose',
          }),
        },
      }],
    },
    {
      id: 't1',
      role: 'tool',
      tool_call_id: 'task-bg-1',
      content: JSON.stringify({
        status: 'started',
        task_id: 'bg-1',
        tool_name: 'task',
        agent_name: 'general-purpose',
        title: '检查工作区结构',
      }),
    },
    {
      id: 'n1',
      type: 'human',
      content: '<background-task-notification><result>工作区共 47 个文件</result></background-task-notification>',
      metadata: {
        source: 'background_task',
        data: {
          task_id: 'bg-1',
          agent_name: 'general-purpose',
          tool_name: 'task',
          status: 'success',
          title: '检查工作区结构',
          summary: '工作区共 47 个文件',
        },
      },
    },
  ])
  const subagents = history.filter((item) => item.role === 'subagent')
  assert.equal(subagents.length, 1)
  assert.equal(subagents[0].subagentNotice.taskId, 'bg-1')
  assert.equal(subagents[0].subagentNotice.agentName, 'general-purpose')
  assert.equal(subagents[0].subagentNotice.toolName, 'task')
  assert.equal(subagents[0].subagentNotice.title, '检查工作区结构')
  assert.equal(subagents[0].subagentNotice.status, 'success')
  assert.match(subagents[0].subagentNotice.summary, /47 个文件/)
})

test('普通工具 execution_mode=async 也进入后台任务浮层', () => {
  const history = toHistoryMessages([
    { id: 'u1', role: 'user', content: '查一下资料' },
    {
      id: 'a1',
      role: 'assistant',
      content: '',
      toolCalls: [{
        id: 'slow-1',
        type: 'function',
        function: {
          name: 'slow_tool',
          arguments: JSON.stringify({ x: 1, execution_mode: 'async' }),
        },
      }],
    },
    {
      id: 't1',
      role: 'tool',
      tool_call_id: 'slow-1',
      content: JSON.stringify({
        status: 'started',
        task_id: 'bg-2',
        tool_name: 'slow_tool',
        agent_name: 'slow_tool',
        title: '查一下资料',
      }),
    },
    {
      id: 'n1',
      type: 'human',
      content: '<background-task-notification><result>资料已整理</result></background-task-notification>',
      additional_kwargs: {
        lc_source: 'background_task',
        lc_data: {
          task_id: 'bg-2',
          agent_name: 'slow_tool',
          tool_name: 'slow_tool',
          status: 'success',
          title: '查一下资料',
          summary: '资料已整理',
        },
      },
    },
  ])
  const subagents = history.filter((item) => item.role === 'subagent')
  assert.equal(subagents.length, 1)
  assert.equal(subagents[0].subagentNotice.taskId, 'bg-2')
  assert.equal(subagents[0].subagentNotice.toolName, 'slow_tool')
  assert.equal(subagents[0].subagentNotice.title, '查一下资料')
  assert.equal(subagents[0].subagentNotice.status, 'success')
  assert.equal(subagents[0].subagentNotice.summary, '资料已整理')


})

test('状态快照不会把历史已完成任务重新叠加到当前任务列表', () => {
  const current = [
    {
      id: 'async_subagent_running',
      role: 'subagent',
      content: '',
      subagentNotice: { taskId: 'running', agentName: 'general-purpose', toolName: 'task', status: 'running' },
    },
    {
      id: 'async_subagent_done',
      role: 'subagent',
      content: '',
      subagentNotice: { taskId: 'done', agentName: 'general-purpose', toolName: 'task', status: 'success' },
    },
  ]
  const snapshotNotices = [
    current[0],
    current[1],
    {
      id: 'async_subagent_old',
      role: 'subagent',
      content: '',
      subagentNotice: { taskId: 'old', agentName: 'general-purpose', toolName: 'task', status: 'success' },
    },
    {
      id: 'async_subagent_new',
      role: 'subagent',
      content: '',
      subagentNotice: { taskId: 'new', agentName: 'general-purpose', toolName: 'task', status: 'pending' },
    },
  ]
  const filtered = filterSnapshotSubagentNotices(current, snapshotNotices)
  assert.deepEqual(filtered.map((item) => item.subagentNotice.taskId), ['running', 'done', 'new'])
  const merged = mergeAsyncSubagentNotices(current, filtered)
  assert.deepEqual(merged.map((item) => item.subagentNotice.taskId), ['running', 'done', 'new'])
})
test('工具展示注册表为 DeepClaw 领域工具生成业务名称、摘要和状态', () => {
  const retrieve = {
    toolCall: { id: 'k1', name: 'retrieve_context', args: { query: '收入' } },
    toolOutput: [{ tool_call_id: 'k1', content: '文档 0: 第一段\n文档 1: 第二段' }],
  }
  const retrievePresentation = get_tool_presentation(retrieve)
  assert.equal(retrievePresentation.category, 'knowledge')
  assert.equal(retrievePresentation.label, '检索知识库')
  assert.equal(retrievePresentation.result.kind, 'knowledge')
  assert.equal(retrievePresentation.result.summary, '2 条相关内容')
  assert.equal(retrievePresentation.status.status, 'succeeded')

  const chart = {
    toolCall: { id: 'c1', name: 'generate_chart', args: { title: '收入趋势' } },
    toolOutput: [{ tool_call_id: 'c1', content: '![](/api/charts/revenue.png)' }],
  }
  const chartPresentation = get_tool_presentation(chart)
  assert.equal(chartPresentation.category, 'chart')
  assert.equal(chartPresentation.result.kind, 'chart')
  assert.equal(chartPresentation.result.chart_url, '/api/charts/revenue.png')

  const file = {
    toolCall: { id: 'f1', name: 'write_chat_file', args: { name: '报告.xlsx' } },
    toolOutput: [{
      tool_call_id: 'f1',
      content: JSON.stringify({ name: '报告.xlsx', extension: '.xlsx', size: 2048, download_url: '/api/files/f1/download' }),
    }],
  }
  const filePresentation = get_tool_presentation(file)
  assert.equal(filePresentation.result.kind, 'file_write')
  assert.equal(filePresentation.result.summary, '报告.xlsx · 2.0 KB')

  const mcp = {
    toolCall: { id: 'm1', name: 'mcp__zentao__list_bugs', args: {} },
    status: 'running',
  }
  const mcpPresentation = get_tool_presentation(mcp)
  assert.equal(mcpPresentation.category, 'mcp')
  assert.equal(mcpPresentation.label, 'MCP · zentao / list_bugs')
  assert.equal(mcpPresentation.status.status, 'running')

  const failed = {
    toolCall: { id: 'x1', name: 'bash', args: { command: 'pytest' } },
    status: 'failed',
    error: '命令执行失败',
  }
  assert.equal(get_tool_presentation(failed).status.status, 'failed')
})

test('连续工具调用按运行组聚合，实时摘要区分读取和命令', () => {
  const read1 = {
    toolCall: { id: 'r1', name: 'read_chat_file', args: { file_id: 'a' } },
    toolOutput: [{ tool_call_id: 'r1', content: JSON.stringify({ name: 'a.md', total_lines: 10 }) }],
  }
  const read2 = {
    toolCall: { id: 'r2', name: 'read_chat_file', args: { file_id: 'b' } },
    toolOutput: [{ tool_call_id: 'r2', content: JSON.stringify({ name: 'b.md', total_lines: 20 }) }],
  }
  const command = {
    toolCall: { id: 'c1', name: 'bash', args: { command: 'pytest -q' } },
    status: 'running',
    startedAt: 1,
  }
  const summary = summarize_tool_run([read1, read2], false)
  assert.match(summary.label, /读取 2 个文件/)
  const liveSummary = summarize_tool_run([read1, command], true)
  assert.match(liveSummary.label, /读取 1 个文件/)
  assert.match(liveSummary.label, /正在运行 1 条命令/)

  const items = [
    { id: 'reasoning_item', type: 'reasoning', reasoningBlockId: 'reasoning' },
    { id: 'tool_item_r1', type: 'tool', toolCallId: 'r1' },
    { id: 'tool_item_r2', type: 'tool', toolCallId: 'r2' },
    { id: 'content_item', type: 'content', contentBlockId: 'content' },
    { id: 'tool_item_c1', type: 'tool', toolCallId: 'c1' },
  ]
  const groups = build_process_groups(items, new Map([
    ['r1', read1], ['r2', read2], ['c1', command],
  ]))
  assert.deepEqual(groups.map((group) => group.kind), ['reasoning', 'tool_run', 'tool_run'])
  assert.equal(groups[1].kind === 'tool_run' ? groups[1].tools.length : 0, 2)
  assert.equal(groups[2].kind === 'tool_run' ? groups[2].tools.length : 0, 1)
})

test('过程区渲染工具运行组摘要，失败工具默认展开错误提示', () => {
  const msg = {
    ...placeholder(),
    duration: 300,
    toolData: [
      {
        toolCall: { id: 'r1', name: 'read_chat_file', args: { file_id: 'a' } },
        toolOutput: [{ tool_call_id: 'r1', content: JSON.stringify({ name: 'a.md', total_lines: 10 }) }],
      },
      {
        toolCall: { id: 'r2', name: 'read_chat_file', args: { file_id: 'b' } },
        toolOutput: [{ tool_call_id: 'r2', content: JSON.stringify({ name: 'b.md', total_lines: 20 }) }],
      },
    ],
  }
  const html = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg, reasoningBlocks: [], isProcessing: false,
  }))
  assert.match(html, /读取 2 个文件/)
  assert.match(html, /读取聊天文件/)

  const failedHtml = renderToStaticMarkup(React.createElement(ToolCard, {
    toolData: {
      toolCall: { id: 'x1', name: 'bash', args: { command: 'pytest' } },
      status: 'failed',
      error: '命令执行失败',
      toolOutput: [{ tool_call_id: 'x1', content: '命令执行失败' }],
    },
  }))
  assert.match(failedHtml, /失败/)
  assert.match(failedHtml, /命令执行失败/)
})
test('工具执行结束自定义事件把运行状态写入工具卡并保留失败状态', async () => {
  const originalFetch = globalThis.fetch
  const originalWindow = globalThis.window
  globalThis.window = { location: { origin: 'http://localhost' } }
  try {
    const harness = createResumeHarness()
    globalThis.fetch = async (url) => {
      if (url.endsWith('/resume')) return Response.json({ runId: 'run' })
      const events = [
        { type: 'TOOL_CALL_START', toolCallId: 't1', toolCallName: 'bash' },
        { type: 'CUSTOM', name: 'deepclaw_tool_execution_finished', value: { tool_call_id: 't1', status: 'error' } },
        { type: 'TOOL_CALL_RESULT', toolCallId: 't1', content: '命令执行失败' },
        { type: 'RUN_FINISHED' },
      ]
      return new Response(events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(''))
    }
    await harness.actions.handleInterruptAction('approve')
    const tool = harness.deps.messagesRef.current[1].toolData[0]
    assert.equal(tool.status, 'failed')
    assert.equal(tool.toolOutput.at(-1).content, '命令执行失败')
  } finally {
    globalThis.fetch = originalFetch
    globalThis.window = originalWindow
  }
})
test('后台任务查询结果不会把 JSON 开头大括号显示成工具目标', () => {
  const presentation = get_tool_presentation({
    toolCall: { id: 'bg-check', name: 'check_background_task', args: { task_id: 'bg-1' } },
    toolOutput: [{
      tool_call_id: 'bg-check',
      content: JSON.stringify({
        task_id: 'bg-1',
        agent_name: 'general-purpose',
        tool_name: 'task',
        status: 'running',
        title: '在当前 Windows 环境测试命令',
      }),
    }],
  })
  assert.equal(presentation.label, '查询后台任务')
  assert.equal(presentation.result.summary, '运行中')
  assert.match(presentation.target, /在当前 Windows 环境测试命令/)
  assert.notEqual(presentation.target, '{')

  const unknown = get_tool_presentation({
    toolCall: { id: 'unknown-1', name: 'unknown_json_tool', args: {} },
    toolOutput: [{ tool_call_id: 'unknown-1', content: JSON.stringify({ value: 'ok' }) }],
  })
  assert.equal(unknown.target, '返回 1 个字段')
  assert.notEqual(unknown.target, '{')
})
test('单个工具调用不再额外渲染一层同名的 ToolRun 外层', () => {
  const message = {
    ...placeholder(),
    duration: 300,
    toolData: [{
      toolCall: { id: 'bg-check', name: 'check_background_task', args: { task_id: 'bg-1' } },
      duration: 10,
      toolOutput: [{
        tool_call_id: 'bg-check',
        content: JSON.stringify({
          task_id: 'bg-1',
          agent_name: 'general-purpose',
          tool_name: 'task',
          status: 'running',
          title: '在当前 Windows 环境测试命令',
        }),
      }],
    }],
  }
  const html = renderToStaticMarkup(React.createElement(ProcessSummary, {
    msg: message,
    reasoningBlocks: [],
    isProcessing: false,
  }))
  assert.doesNotMatch(html, /toolRunHeader/)
  assert.equal((html.match(/查询后台任务/g) ?? []).length, 1)
  assert.match(html, /在当前 Windows 环境测试命令/)
})