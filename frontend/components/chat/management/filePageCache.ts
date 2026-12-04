import type { ChatFile } from '../utils/chatFiles'

export type FilePage = { files: ChatFile[]; next_offset: number | null }

const FILE_PAGE_CACHE_TTL_MS = 2 * 60 * 1000
const file_page_cache = new Map<string, { page: FilePage; expires_at: number }>()

/**
 * 生成账号、区域和偏移对应的文件页缓存键。
 *
 * Args:
 *   owner_id: 当前账号 ID。
 *   favorites: 是否读取收藏区。
 *   offset: 当前分页偏移。
 */
function filePageCacheKey(owner_id: string, favorites: boolean, offset: number) {
  return `${owner_id}:${favorites ? 1 : 0}:${offset}`
}

/**
 * 读取短期文件页缓存。
 *
 * Args:
 *   owner_id: 当前账号 ID。
 *   favorites: 是否读取收藏区。
 *   offset: 当前分页偏移。
 */
export function getCachedFilePage(owner_id: string, favorites: boolean, offset: number) {
  const key = filePageCacheKey(owner_id, favorites, offset)
  const cached = file_page_cache.get(key)
  if (!cached || cached.expires_at <= Date.now()) {
    file_page_cache.delete(key)
    return null
  }
  return cached.page
}

/**
 * 更新短期文件页缓存。
 *
 * Args:
 *   owner_id: 当前账号 ID。
 *   favorites: 是否读取收藏区。
 *   offset: 当前分页偏移。
 *   page: 服务端确认的文件页。
 */
export function setCachedFilePage(owner_id: string, favorites: boolean, offset: number, page: FilePage) {
  file_page_cache.set(filePageCacheKey(owner_id, favorites, offset), {
    page,
    expires_at: Date.now() + FILE_PAGE_CACHE_TTL_MS,
  })
}

/**
 * 清除当前账号的全部文件页缓存。
 *
 * Args:
 *   owner_id: 当前账号 ID。
 */
export function invalidateFilePageCache(owner_id: string) {
  const prefix = `${owner_id}:`
  for (const key of Array.from(file_page_cache.keys())) {
    if (key.startsWith(prefix)) file_page_cache.delete(key)
  }
}
