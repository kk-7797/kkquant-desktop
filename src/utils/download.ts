/**
 * 文件下载工具函数
 */
import type { AxiosResponse } from 'axios'

/**
 * 处理 blob 响应并触发浏览器下载
 * @param data blob 数据
 * @param filename 默认文件名（如果响应头中没有则使用此名称）
 */
export function downloadBlob(data: Blob | BlobPart[], filename?: string): void {
  const blob = data instanceof Blob ? data : new Blob(data)
  const objectUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename || `export_${Date.now()}.xlsx`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  setTimeout(() => URL.revokeObjectURL(objectUrl), 10000)
}

/**
 * 从响应头中提取文件名
 */
export function getFilenameFromResponse(response: AxiosResponse | { headers?: Record<string, string> }): string | undefined {
  const headers = (response?.headers || {}) as Record<string, string>
  const disposition = headers['content-disposition'] || headers['Content-Disposition']
  if (disposition) {
    const match = disposition.match(/filename\*?=(?:UTF-8'')?([^;]+)/i)
    if (match) {
      return decodeURIComponent(match[1].replace(/['"]/g, ''))
    }
  }
  return undefined
}
