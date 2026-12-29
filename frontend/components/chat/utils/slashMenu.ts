import type { SkillRecord } from './types'

export type SlashCommandId = 'compact' | 'new'

export interface SlashCommand {
  id: SlashCommandId
  name: string
  description: string
}

export type SlashMenuItem =
  | { kind: 'command'; command: SlashCommand }
  | { kind: 'skill'; skill: SkillRecord }

export const SLASH_COMMANDS: SlashCommand[] = [
  { id: 'compact', name: '/compact', description: '压缩对话上下文' },
  { id: 'new', name: '/new', description: '开启新聊天' },
]

const MAX_SELECTED_SKILLS = 8
const TRAILING_SLASH_QUERY = /(?:^|\s)\/([^\s/]*)$/
const LEADING_SLASH_ONLY = /^\/([^\s/]*)$/
const LEADING_OR_SPACED_SKILL_TOKEN =
  /(?:^|\s)\/([^\s/，。；：！？、,.!?;:)\]}"']+)/g

/**
 * 按运行模式返回当前可用的技能列表。
 *
 * Args:
 *   runtimeMode: 当前会话运行模式。
 *   skills: 当前用户可见的技能列表。
 */
export function availableSkillsForRuntimeMode(
  runtimeMode: string,
  skills: readonly SkillRecord[],
): SkillRecord[] {
  return runtimeMode === 'deep' ? [...skills] : []
}

/**
 * 从输入框末尾提取斜杠菜单查询词。
 *
 * Args:
 *   input: 当前输入框文本。
 */
export function getSlashCommandQuery(input: string): string | null {
  const match = TRAILING_SLASH_QUERY.exec(input)
  if (!match) return null
  return match[1].toLowerCase()
}

/**
 * 按输入内容筛选可用斜杠命令。
 *
 * Args:
 *   input: 当前输入框文本。
 */
export function filterSlashCommands(input: string): SlashCommand[] {
  const query = getSlashCommandQuery(input)
  if (query === null) return []
  if (!query) return SLASH_COMMANDS
  return [...SLASH_COMMANDS].sort((left, right) => {
    const left_match = left.name.slice(1).toLowerCase().startsWith(query)
    const right_match = right.name.slice(1).toLowerCase().startsWith(query)
    return Number(right_match) - Number(left_match)
  })
}

/**
 * 按输入内容筛选命令与已启用技能。
 *
 * Args:
 *   input: 当前输入框文本。
 *   skills: 当前用户可见的技能列表。
 *   canCompact: 是否展示上下文压缩命令。
 */
export function filterSlashMenuItems(
  input: string,
  skills: readonly SkillRecord[] = [],
  canCompact = true,
): SlashMenuItem[] {
  const query = getSlashCommandQuery(input)
  if (query === null) return []
  const commands = LEADING_SLASH_ONLY.test(input.trimStart())
    ? filterSlashCommands(input).filter(
        (command) => command.id !== 'compact' || canCompact,
      )
    : []
  const normalized_query = query.trim()
  const skill_items = skills
    .filter((skill) => skill.enabled)
    .filter((skill) => {
      if (!normalized_query) return true
      return (
        skill.skill_name.toLowerCase().includes(normalized_query) ||
        skill.description.toLowerCase().includes(normalized_query)
      )
    })
    .sort((left, right) => {
      const left_prefix = left.skill_name.toLowerCase().startsWith(normalized_query)
      const right_prefix = right.skill_name.toLowerCase().startsWith(normalized_query)
      if (left_prefix !== right_prefix) return Number(right_prefix) - Number(left_prefix)
      return left.skill_name.localeCompare(right.skill_name)
    })
  return [
    ...commands.map((command): SlashMenuItem => ({ kind: 'command', command })),
    ...skill_items.map((skill): SlashMenuItem => ({ kind: 'skill', skill })),
  ]
}

/**
 * 用菜单选项替换输入框末尾正在输入的斜杠查询。
 *
 * Args:
 *   input: 当前输入框文本。
 *   replacement: 替换后的文本，例如技能标记。
 */
export function replaceSlashQuery(input: string, replacement: string): string {
  const match = TRAILING_SLASH_QUERY.exec(input)
  if (!match) return replacement
  const slash_index = match.index + (match[0].startsWith('/') ? 0 : 1)
  return `${input.slice(0, slash_index)}${replacement}`
}

/**
 * 拆分输入框开头的技能标记与正文。
 *
 * Args:
 *   input: 输入框完整文本。
 *   skills: 当前用户可见的技能列表。
 */
export function splitLeadingSkillTokens(
  input: string,
  skills: readonly SkillRecord[],
): { names: string[]; body: string } {
  const available = new Set(
    skills.filter((skill) => skill.enabled).map((skill) => skill.skill_name),
  )
  const names: string[] = []
  let body = input
  while (body.startsWith('/')) {
    const match = /^\/([^\s/]+)(\s+|$)/.exec(body)
    if (!match || !available.has(match[1]) || names.includes(match[1])) break
    names.push(match[1])
    body = body.slice(match[0].length)
  }
  return { names, body }
}

/**
 * 将技能名称列表重新拼为输入框开头的技能标记。
 *
 * Args:
 *   names: 已选技能名称列表。
 *   body: 输入框正文。
 */
export function withLeadingSkillTokens(names: readonly string[], body: string): string {
  if (!names.length) return body
  return `${names.map((name) => `/${name} `).join('')}${body}`
}

/**
 * 从消息正文中提取已选中的结构化技能名称。
 *
 * Args:
 *   input: 本轮用户消息正文。
 *   skills: 当前用户可见的技能列表。
 */
export function extractSelectedSkillNames(
  input: string,
  skills: readonly SkillRecord[],
): string[] {
  const available = new Set(
    skills.filter((skill) => skill.enabled).map((skill) => skill.skill_name),
  )
  const selected: string[] = []
  for (const match of input.matchAll(LEADING_OR_SPACED_SKILL_TOKEN)) {
    const name = match[1]
    if (!available.has(name) || selected.includes(name)) continue
    selected.push(name)
    if (selected.length >= MAX_SELECTED_SKILLS) break
  }
  return selected
}
