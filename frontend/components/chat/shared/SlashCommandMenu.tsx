import styles from '../../ChatInterface.module.css'
import { filterSlashMenuItems } from '../utils/slashMenu'
import type { SlashMenuItem } from '../utils/slashMenu'
import type { SkillRecord } from '../utils/types'

export {
  SLASH_COMMANDS,
  availableSkillsForRuntimeMode,
  extractSelectedSkillNames,
  filterSlashCommands,
  filterSlashMenuItems,
  getSlashCommandQuery,
  replaceSlashQuery,
  splitLeadingSkillTokens,
  withLeadingSkillTokens,
} from '../utils/slashMenu'
export type {
  SlashCommand,
  SlashCommandId,
  SlashMenuItem,
} from '../utils/slashMenu'

/**
 * 渲染单个斜杠菜单选项。
 *
 * Args:
 *   item: 命令或技能菜单项。
 *   index: 当前项在完整菜单中的下标。
 *   activeIndex: 当前键盘选中项下标。
 *   isProcessing: 是否正在生成回答。
 *   onActiveIndexChange: 选中项变化回调。
 *   onSelect: 选择回调。
 */
function SlashMenuOption({
  item,
  index,
  activeIndex,
  isProcessing,
  onActiveIndexChange,
  onSelect,
}: {
  item: SlashMenuItem
  index: number
  activeIndex: number
  isProcessing: boolean
  onActiveIndexChange: (index: number) => void
  onSelect: (item: SlashMenuItem) => void
}) {
  const command = item.kind === 'command' ? item.command : null
  const skill = item.kind === 'skill' ? item.skill : null
  const disabled = Boolean(command?.id === 'compact' && isProcessing)
  return (
    <button
      type="button"
      role="option"
      aria-selected={index === activeIndex}
      className={styles.slashCommandItem}
      data-active={index === activeIndex}
      disabled={disabled}
      onMouseEnter={() => onActiveIndexChange(index)}
      onMouseDown={(event) => event.preventDefault()}
      onClick={() => onSelect(item)}
    >
      <span className={styles.slashCommandNameRow}>
        <span className={styles.slashCommandName}>
          {command ? command.name : `/${skill?.skill_name}`}
        </span>
        {skill ? <span className={styles.slashCommandKind}>技能</span> : null}
      </span>
      <span className={styles.slashCommandDescription}>
        {command ? command.description : skill?.description || '调用该技能'}
      </span>
    </button>
  )
}

/**
 * 渲染输入框上方的斜杠命令与技能菜单。
 *
 * Args:
 *   inputValue: 当前输入框文本。
 *   activeIndex: 当前键盘选中项下标。
 *   isProcessing: 是否正在生成回答。
 *   skills: 当前用户可见的技能列表。
 *   canCompact: 是否展示上下文压缩命令。
 *   onActiveIndexChange: 选中项变化回调。
 *   onSelect: 选择命令或技能回调。
 */
export function SlashCommandMenu({
  inputValue,
  activeIndex,
  isProcessing,
  skills = [],
  canCompact = true,
  onActiveIndexChange,
  onSelect,
}: {
  inputValue: string
  activeIndex: number
  isProcessing: boolean
  skills?: readonly SkillRecord[]
  canCompact?: boolean
  onActiveIndexChange: (index: number) => void
  onSelect: (item: SlashMenuItem) => void
}) {
  const items = filterSlashMenuItems(inputValue, skills, canCompact)
  if (!items.length) return null
  const commands = items.filter(
    (item): item is Extract<SlashMenuItem, { kind: 'command' }> => item.kind === 'command',
  )
  const skill_items = items.filter(
    (item): item is Extract<SlashMenuItem, { kind: 'skill' }> => item.kind === 'skill',
  )

  return (
    <div id="slash-command-menu" className={styles.slashCommandMenu} role="listbox" aria-label="命令与技能">
      {commands.length > 0 ? <div className={styles.slashCommandTitle}>命令</div> : null}
      {commands.map((item, index) => (
        <SlashMenuOption
          key={`command-${item.command.id}`}
          item={item}
          index={index}
          activeIndex={activeIndex}
          isProcessing={isProcessing}
          onActiveIndexChange={onActiveIndexChange}
          onSelect={onSelect}
        />
      ))}
      {skill_items.length > 0 ? <div className={styles.slashCommandTitle}>技能</div> : null}
      {skill_items.map((item, index) => {
        const item_index = commands.length + index
        return (
          <SlashMenuOption
            key={`skill-${item.skill.scope}-${item.skill.skill_name}-${index}`}
            item={item}
            index={item_index}
            activeIndex={activeIndex}
            isProcessing={isProcessing}
            onActiveIndexChange={onActiveIndexChange}
            onSelect={onSelect}
          />
        )
      })}
    </div>
  )
}
