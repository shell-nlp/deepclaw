import test from 'node:test'
import assert from 'node:assert/strict'

import * as aguiPkg from '../components/chat/utils/agui.ts'

test('等待审批的快照不能把上一轮回答补进本轮', () => {
  assert.equal(aguiPkg.getAgUiAssistantSnapshotText({
    type: 'MESSAGES_SNAPSHOT', messages: [
      { role: 'user', content: '今天是周几' },
      { role: 'assistant', content: '今天星期四' },
      { role: 'user', content: '南阳天气怎么样' },
      { role: 'assistant', content: '', toolCalls: [{ id: 't1' }] },
    ],
  }), null)
})

test('agui parses serialized HITL interrupt payloads', () => {
  const interrupt = aguiPkg.getAgUiInterrupt({
    type: 'CUSTOM',
    name: 'on_interrupt',
    value: JSON.stringify({
      action_requests: [
        {
          name: 'ask_user',
          description: '请选择继续方式',
          args: { question: '请选择继续方式' },
        },
      ],
      review_configs: [
        {
          action_name: 'ask_user',
          allowed_decisions: ['respond'],
        },
      ],
    }),
  })

  assert.equal(interrupt?.action_requests?.[0]?.name, 'ask_user')
  assert.equal(interrupt?.review_configs?.[0]?.allowed_decisions[0], 'respond')
})

test('agui normalizes raw ask_user interrupt payloads', () => {
  const interrupt = aguiPkg.getAgUiInterrupt({
    type: 'CUSTOM',
    name: 'on_interrupt',
    value: JSON.stringify({
      question: '请选择颜色',
      options: [{ label: '蓝色', description: '冷静' }],
      custom: true,
    }),
  })

  assert.equal(interrupt?.action_requests?.[0]?.name, 'ask_user')
  assert.equal(interrupt?.action_requests?.[0]?.args?.question, '请选择颜色')
  assert.equal(interrupt?.review_configs?.[0]?.allowed_decisions[0], 'respond')
})

test('agui reads standard interrupt outcome and keeps interrupt id', () => {
  const interrupt = aguiPkg.getAgUiInterruptOutcome({
    type: 'RUN_FINISHED',
    outcome: {
      type: 'interrupt',
      interrupts: [
        {
          id: 'interrupt-1',
          reason: 'langgraph:interrupt',
          metadata: {
            langgraph: {
              raw: {
                question: '请选择颜色',
                options: [{ label: '蓝色', description: '冷静' }],
                custom: true,
              },
            },
          },
        },
      ],
    },
  })

  assert.equal(interrupt?.interrupt_id, 'interrupt-1')
  assert.equal(interrupt?.action_requests?.[0]?.name, 'ask_user')
  assert.equal(interrupt?.action_requests?.[0]?.args?.question, '请选择颜色')
})

test('agui ignores malformed interrupt values', () => {
  const interrupt = aguiPkg.getAgUiInterrupt({
    type: 'CUSTOM',
    name: 'on_interrupt',
    value: 'not-json',
  })

  assert.equal(interrupt, null)
})

test('agui parses MCP progress custom events and rejects malformed payloads', () => {
  assert.deepEqual(aguiPkg.getMcpProgress({
    type: 'CUSTOM',
    name: 'mcp_progress',
    value: {
      tool_call_id: 'tool-1',
      progress: 2,
      total: 5,
      message: '计算中 2/5',
    },
  }), {
    toolCallId: 'tool-1',
    progress: 2,
    total: 5,
    message: '计算中 2/5',
  })

  assert.equal(aguiPkg.getMcpProgress({
    type: 'CUSTOM',
    name: 'mcp_progress',
    value: { tool_call_id: '', progress: '2' },
  }), null)
})

test('agui reads token usage from LangChain message metadata', () => {
  const usage = aguiPkg.getTokenUsageFromMessage({
    type: 'ai',
    usage_metadata: {
      input_tokens: 120,
      output_tokens: 36,
      total_tokens: 156,
    },
  })

  assert.deepEqual(usage, {
    inputTokens: 120,
    outputTokens: 36,
    totalTokens: 156,
  })
})

test('agui reads token usage from the latest assistant message', () => {
  const usage = aguiPkg.getLatestAssistantTokenUsage([
    {
      type: 'human',
      content: 'first',
    },
    {
      type: 'ai',
      usage_metadata: {
        input_tokens: 10,
        output_tokens: 2,
        total_tokens: 12,
      },
    },
    {
      type: 'human',
      content: 'latest',
    },
    {
      type: 'ai',
      usage_metadata: {
        input_tokens: 20,
        output_tokens: 4,
        total_tokens: 24,
      },
    },
    {
      type: 'ai',
      usage_metadata: {
        input_tokens: 30,
        output_tokens: 6,
        total_tokens: 36,
      },
    },
  ])

  assert.deepEqual(usage, {
    inputTokens: 30,
    outputTokens: 6,
    totalTokens: 36,
  })
})

test('agui parses tool execution finished custom events', () => {
  assert.deepEqual(aguiPkg.get_tool_execution_finished({
    type: 'CUSTOM',
    name: 'deepclaw_tool_execution_finished',
    value: { tool_call_id: 'tool-1', status: 'success' },
  }), { tool_call_id: 'tool-1', status: 'succeeded' })

  assert.deepEqual(aguiPkg.get_tool_execution_finished({
    type: 'CUSTOM',
    name: 'deepclaw_tool_execution_finished',
    value: JSON.stringify({ tool_call_id: 'tool-2', status: 'error', message: '工具失败' }),
  }), { tool_call_id: 'tool-2', status: 'failed', error: '工具失败' })

  assert.equal(aguiPkg.get_tool_execution_finished({
    type: 'CUSTOM',
    name: 'deepclaw_tool_execution_finished',
    value: { tool_call_id: '', status: 'error' },
  }), null)
})