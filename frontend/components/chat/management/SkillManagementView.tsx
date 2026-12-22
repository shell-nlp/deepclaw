'use client'

import { useState, type ChangeEvent, type Ref } from 'react'

import styles from '../../ChatInterface.module.css'
import type { SkillRecord, SkillScope } from '../utils/types'
import { formatDateTime } from '../utils'

interface SkillManagementViewProps {
  skills: SkillRecord[]
  total: number
  uploadingSkills: boolean
  loadingSkills: boolean
  skillNotice: string
  skillError: string
  canManageSkills: boolean
  canManageSharedSkills: boolean
  disabledMessage: string
  uploadInputRef: Ref<HTMLInputElement>
  onOpenUploadDialog: () => void
  onUploadSkills: (event: ChangeEvent<HTMLInputElement>, scope: SkillScope) => void | Promise<void>
  onDeleteSkill: (skillName: string, scope: SkillScope) => void | Promise<void>
  onToggleSkill: (skillName: string, scope: SkillScope, enabled: boolean) => void | Promise<void>
}

export function SkillManagementView({
  skills,
  total,
  uploadingSkills,
  loadingSkills,
  skillNotice,
  skillError,
  canManageSkills,
  canManageSharedSkills,
  disabledMessage,
  uploadInputRef,
  onOpenUploadDialog,
  onUploadSkills,
  onDeleteSkill,
  onToggleSkill,
}: SkillManagementViewProps) {
  const [search, setSearch] = useState('')
  const [expandedSkill, setExpandedSkill] = useState<string | null>(null)
  const [uploadScope, setUploadScope] = useState<SkillScope>('user')
  const visibleSkills = skills.filter((skill) =>
    `${skill.skill_name} ${skill.description} ${skill.scope === 'shared' ? '共用' : '我的'}`
      .toLocaleLowerCase()
      .includes(search.trim().toLocaleLowerCase())
  )

  return (
    <div className={`${styles.managementWorkspace} ${styles.extensionWorkspace}`}>
      <header className={styles.extensionHeading}>
        <div>
          <span className={styles.extensionEyebrow}>EXTENSIONS / SKILLS</span>
          <h2>技能管理</h2>
          <p>个人技能开关只影响当前账号；共用技能由管理员维护，开关会影响所有用户。</p>
        </div>
        <div className={styles.extensionHeadingActions}>
          <span className={styles.extensionCount}>{total} 个技能</span>
          {canManageSharedSkills && (
            <label className={styles.extensionScopeSelect}>
              <span>上传到</span>
              <select
                value={uploadScope}
                onChange={(event) => setUploadScope(event.target.value as SkillScope)}
                aria-label="选择上传技能的范围"
              >
                <option value="user">个人技能</option>
                <option value="shared">共用技能</option>
              </select>
            </label>
          )}
          <button
            className={styles.extensionPrimaryButton}
            disabled={!canManageSkills || uploadingSkills}
            onClick={onOpenUploadDialog}
          >
            <span aria-hidden="true">＋</span> {uploadingSkills ? '上传中…' : '上传技能'}
          </button>
          <input
            ref={uploadInputRef}
            className={styles.hiddenUpload}
            type="file"
            accept=".zip,application/zip"
            onChange={(event) => void onUploadSkills(event, uploadScope)}
          />
        </div>
      </header>

      {(!canManageSkills || skillNotice || skillError) && (
        <div role={skillError ? 'alert' : 'status'} className={skillError ? styles.managementError : styles.managementNotice}>
          {skillError || (!canManageSkills ? disabledMessage : skillNotice)}
        </div>
      )}

      <div className={styles.extensionSectionHeading}>
        <div>
          <div className={styles.extensionSectionLabel}>已安装的技能 <span>{total}</span></div>
          <p>技能包为 ZIP 格式，根目录需包含 SKILL.md。</p>
        </div>
        <label className={styles.extensionSearch}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>
          <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索技能" aria-label="搜索技能" />
        </label>
      </div>

      <div className={styles.extensionList} aria-busy={loadingSkills}>
        {visibleSkills.length === 0 ? (
          <div className={styles.extensionEmpty}>
            <strong>{loadingSkills ? '正在加载技能…' : search ? '没有匹配的技能' : '还没有可用技能'}</strong>
            <span>{search ? '试试其他名称或描述。' : '上传包含 SKILL.md 的 ZIP 包即可安装。'}</span>
          </div>
        ) : visibleSkills.map((skill) => {
          const skillKey = `${skill.scope}:${skill.skill_name}`
          const expanded = expandedSkill === skillKey
          const canDelete = canManageSkills && (skill.scope !== 'shared' || canManageSharedSkills)
          const canToggle = canManageSkills && (skill.scope !== 'shared' || canManageSharedSkills)
          return (
            <div className={styles.extensionListEntry} key={skillKey}>
              <div className={styles.extensionListRow}>
                <button
                  className={styles.extensionSkillExpand}
                  onClick={() => setExpandedSkill(expanded ? null : skillKey)}
                  aria-expanded={expanded}
                  aria-label={`${expanded ? '收起' : '展开'} ${skill.skill_name} 详情`}
                >
                  <span className={`${styles.extensionChevron} ${expanded ? styles.extensionChevronOpen : ''}`} aria-hidden="true">⌄</span>
                  <span className={styles.extensionSkillIcon} aria-hidden="true">{skill.skill_name.slice(0, 1).toUpperCase()}</span>
                  <span className={styles.extensionRowMain}>
                    <strong>{skill.skill_name}</strong>
                    <small>{skill.description || '暂无技能描述'}</small>
                  </span>
                </button>
                <span className={`${styles.extensionScopeBadge} ${skill.scope === 'shared' ? styles.extensionScopeShared : styles.extensionScopeUser}`}>
                  {skill.scope === 'shared' ? '共用' : '我的'}
                </span>
                <span className={styles.extensionTransport}>{skill.file_count} 个文件</span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={skill.enabled}
                  aria-label={`${skill.enabled ? '停用' : '启用'} ${skill.skill_name}`}
                  title={skill.scope === 'shared' && !canManageSharedSkills
                    ? '共用技能仅管理员可启停'
                    : skill.scope === 'shared'
                      ? `${skill.enabled ? '已启用，点击停用' : '已停用，点击启用'}（影响所有用户）`
                      : skill.enabled ? '已启用，点击停用' : '已停用，点击启用'}
                  className={`${styles.extensionSwitch} ${skill.enabled ? styles.extensionSwitchOn : ''}`}
                  disabled={!canToggle}
                  onClick={() => void onToggleSkill(skill.skill_name, skill.scope, !skill.enabled)}
                ><span /></button>
                <button
                  className={styles.extensionDeleteButton}
                  disabled={!canDelete}
                  title={skill.scope === 'shared' && !canManageSharedSkills ? '共用技能仅管理员可删除' : `删除 ${skill.skill_name}`}
                  onClick={() => void onDeleteSkill(skill.skill_name, skill.scope)}
                >删除</button>
              </div>
              {expanded && (
                <div className={styles.extensionRowDetail}>
                  <div><span>技能来源</span><strong>{skill.scope === 'shared' ? '共用技能（管理员维护）' : '个人技能'}</strong></div>
                  <div><span>存放目录</span><code title={skill.path}>{skill.path}</code></div>
                  <div><span>创建时间</span><strong>{formatDateTime(skill.created_at)}</strong></div>
                  <div><span>最近更新</span><strong>{formatDateTime(skill.updated_at)}</strong></div>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
