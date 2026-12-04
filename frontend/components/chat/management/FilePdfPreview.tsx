'use client'

import { useEffect, useState } from 'react'

import { readChatFileBytes } from '@/components/chat/utils/chatFiles'
import styles from '@/components/chat/management/FileKnowledgeView.module.css'

/**
 * 使用浏览器原生 PDF 查看器渲染带鉴权的 PDF 原件。
 *
 * Args:
 *   path: 已鉴权的 PDF 下载地址。
 *   withAuthHeaders: 获取当前账号的认证请求头。
 */
export function FilePdfPreview({ path, withAuthHeaders }: {
  path: string
  withAuthHeaders: () => HeadersInit
}) {
  const [object_url, set_object_url] = useState('')
  const [error, set_error] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    let next_url = ''
    set_error('')
    set_object_url('')
    void readChatFileBytes(path, withAuthHeaders(), controller.signal).then((bytes) => {
      if (controller.signal.aborted) return
      next_url = URL.createObjectURL(new Blob([bytes], { type: 'application/pdf' }))
      set_object_url(next_url)
    }).catch((reason: unknown) => {
      if (controller.signal.aborted) return
      const message = '无法读取文件，文件可能被清理或无权限查看'
      set_error(reason instanceof Error && reason.message === message ? message : 'PDF 预览加载失败。')
    })
    return () => {
      controller.abort()
      if (next_url) URL.revokeObjectURL(next_url)
    }
  }, [path, withAuthHeaders])

  if (error) return <p className={styles.error} role="alert">{error}</p>
  if (!object_url) return <p className={styles.empty} role="status">正在加载 PDF…</p>
  return <iframe
    className={styles.pdfFrame}
    src={object_url}
    title="PDF 原件预览"
  />
}
