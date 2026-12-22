/**
 * 前端口令强度提示，规则与后端 deepclaw/web_backend/auth/password_policy.py 保持一致，
 * 用于在用户输入时实时反馈是否满足要求；最终仍以后端校验为准。
 */

export const PASSWORD_MIN_LENGTH = 12
export const PASSWORD_MAX_LENGTH = 128

const COMMON_TERMS = [
  'admin',
  'administrator',
  'business',
  'changeme',
  'deepclaw',
  'letmein',
  'password',
  'qwerty',
  'talkweb',
  'welcome',
]

const SEQUENTIAL_RUNS = [
  '0123456789',
  '9876543210',
  'abcdefghijklmnopqrstuvwxyz',
  'zyxwvutsrqponmlkjihgfedcba',
]

const LEET_TRANSLATION: Record<string, string> = {
  '@': 'a',
  '$': 's',
  '0': 'o',
  '1': 'i',
  '3': 'e',
  '4': 'a',
  '5': 's',
  '7': 't',
}

export interface PasswordCategoryCheck {
  key: 'uppercase' | 'lowercase' | 'digit' | 'special'
  label: string
  passed: boolean
}

export interface PasswordRuleCheck {
  key: string
  label: string
  passed: boolean
}

export interface PasswordPolicyEvaluation {
  categories: PasswordCategoryCheck[]
  rules: PasswordRuleCheck[]
  error: string | null
}

function isAlphanumeric(character: string): boolean {
  return /[\p{L}\p{N}]/u.test(character)
}

function normalizeText(value: string): string {
  return value.normalize('NFKC').toLowerCase()
}

function normalizedWords(value: string): string {
  return Array.from(normalizeText(value))
    .filter((character) => isAlphanumeric(character))
    .join('')
}

function translateLeet(value: string): string {
  return Array.from(value)
    .map((character) => LEET_TRANSLATION[character] ?? character)
    .join('')
}

function hasSequentialRun(password: string): boolean {
  const lowered = normalizeText(password)
  return SEQUENTIAL_RUNS.some((sequence) => {
    for (let index = 0; index <= sequence.length - 6; index += 1) {
      if (lowered.includes(sequence.slice(index, index + 6))) return true
    }
    return false
  })
}

export function evaluatePasswordPolicy(password: string, username = ''): PasswordPolicyEvaluation {
  const hasInput = password.length > 0
  const hasLowercase = /\p{Ll}/u.test(password)
  const hasUppercase = /\p{Lu}/u.test(password)
  const hasDigit = /\p{Nd}/u.test(password)
  const hasSpecial = Array.from(password).some((character) => !isAlphanumeric(character))
  const classCount = [hasLowercase, hasUppercase, hasDigit, hasSpecial].filter(Boolean).length

  const normalized = normalizedWords(password)
  const leetNormalized = normalizedWords(translateLeet(password))
  const candidateTerms = new Set([
    normalized,
    normalized.replace(/(?:19|20)\d{2}$/, ''),
    leetNormalized.replace(/(?:19|20)\d{2}$/, ''),
  ])
  const containsCommonTerm = COMMON_TERMS.some((term) =>
    Array.from(candidateTerms).some((candidate) => candidate.includes(term))
  )
  const containsSequential = hasSequentialRun(password)
  const uniqueCount = new Set(Array.from(password)).size
  const normalizedUsername = normalizedWords(username)
  const containsUsername = normalizedUsername.length >= 3 && leetNormalized.includes(normalizedUsername)

  const categories: PasswordCategoryCheck[] = [
    { key: 'uppercase', label: '大写字母', passed: hasInput && hasUppercase },
    { key: 'lowercase', label: '小写字母', passed: hasInput && hasLowercase },
    { key: 'digit', label: '数字', passed: hasInput && hasDigit },
    { key: 'special', label: '特殊字符', passed: hasInput && hasSpecial },
  ]

  const rules: PasswordRuleCheck[] = [
    {
      key: 'length',
      label: `长度 ${PASSWORD_MIN_LENGTH}–${PASSWORD_MAX_LENGTH} 个字符`,
      passed: password.length >= PASSWORD_MIN_LENGTH && password.length <= PASSWORD_MAX_LENGTH,
    },
    {
      key: 'whitespace',
      label: '首尾不含空白字符',
      passed: hasInput && password === password.trim(),
    },
    {
      key: 'classes',
      label: '大写字母、小写字母、数字、特殊字符至少满足三类',
      passed: hasInput && classCount >= 3,
    },
    {
      key: 'common',
      label: '不包含常见弱口令或产品相关词',
      passed: hasInput && !containsCommonTerm,
    },
    {
      key: 'sequential',
      label: '不包含连续 6 位数字或字母',
      passed: hasInput && !containsSequential,
    },
    {
      key: 'variety',
      label: '不同字符不少于 6 个',
      passed: hasInput && uniqueCount >= 6,
    },
  ]

  if (normalizedUsername.length >= 3) {
    rules.push({
      key: 'username',
      label: '不包含账号名',
      passed: hasInput && !containsUsername,
    })
  }

  let error: string | null = null
  if (!password) {
    error = '密码不能为空。'
  } else if (password !== password.trim()) {
    error = '密码首尾不能包含空白字符。'
  } else if (password.length < PASSWORD_MIN_LENGTH) {
    error = `密码至少需要 ${PASSWORD_MIN_LENGTH} 个字符。`
  } else if (password.length > PASSWORD_MAX_LENGTH) {
    error = `密码不能超过 ${PASSWORD_MAX_LENGTH} 个字符。`
  } else if (classCount < 3) {
    error = '密码必须包含大写字母、小写字母、数字和特殊字符中的至少三类。'
  } else if (containsCommonTerm) {
    error = '密码包含常见弱口令或产品相关词，请更换。'
  } else if (containsSequential) {
    error = '密码不能包含连续数字或连续字母。'
  } else if (uniqueCount < 6) {
    error = '密码字符重复度过高，请增加字符变化。'
  } else if (containsUsername) {
    error = '密码不能包含账号名。'
  }

  return { categories, rules, error }
}
