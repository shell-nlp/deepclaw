import styles from '../../ChatInterface.module.css'

export type SlashCommandId = 'compact' | 'new'

export interface SlashCommand {
  id: SlashCommandId
  name: string
  description: string
}

export const SLASH_COMMANDS: SlashCommand[] = [
  { id: 'compact', name: '/compact', description: '压缩对话上下文' },
  { id: 'new', name: '/new', description: '开启新聊天' },
]

/**
 * 从输入框内容中提取斜杠命令查询词。
 *
 * Args:
 *   input: 当前输入框文本。
 */
export function getSlashCommandQuery(input: string): string | null {
  const value = input.trimStart()
  if (!value.startsWith('/') || /\s/.test(value)) return null
  return value.slice(1).toLowerCase()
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
 * 渲染输入框上方的斜杠命令菜单。
 *
 * Args:
 *   inputValue: 当前输入框文本。
 *   activeIndex: 当前键盘选中项下标。
 *   isProcessing: 是否正在生成回答。
 *   onActiveIndexChange: 选中项变化回调。
 *   onSelect: 执行命令回调。
 */
export function SlashCommandMenu({
  inputValue,
  activeIndex,
  isProcessing,
  canCompact = true,
  onActiveIndexChange,
  onSelect,
}: {
  inputValue: string
  activeIndex: number
  isProcessing: boolean
  canCompact?: boolean
  onActiveIndexChange: (index: number) => void
  onSelect: (command: SlashCommand) => void
}) {
  const commands = filterSlashCommands(inputValue).filter((command) => command.id !== 'compact' || canCompact)
  if (!commands.length) return null

  return (
    <div id="slash-command-menu" className={styles.slashCommandMenu} role="listbox" aria-label="命令">
      <div className={styles.slashCommandTitle}>命令</div>
      {commands.map((command, index) => {
        const disabled = command.id === 'compact' && isProcessing
        return (
          <button
            key={command.id}
            type="button"
            role="option"
            aria-selected={index === activeIndex}
            className={styles.slashCommandItem}
            data-active={index === activeIndex}
            disabled={disabled}
            onMouseEnter={() => onActiveIndexChange(index)}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onSelect(command)}
          >
            <span className={styles.slashCommandName}>{command.name}</span>
            <span className={styles.slashCommandDescription}>{command.description}</span>
          </button>
        )
      })}
    </div>
  )
}