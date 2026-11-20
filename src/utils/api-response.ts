/**
 * 后端响应解包工具
 *
 * 项目 API 使用裸 axios 实例（@/api/base），响应体为后端统一包装 R<T>：
 *   { code, msg, data: T } 或 { code, msg, data: { data: T } } 两种形态。
 * 本工具安全解包业务数据，避免调用方重复编写 `(res as any)?.data?.data ?? ...`。
 */
export function unwrapApi<T>(res: unknown): T {
  const body = res as { data?: unknown } | null
  const data = body?.data
  if (data && typeof data === 'object') {
    const inner = data as { data?: unknown }
    if (inner.data && typeof inner.data === 'object') return inner.data as T
    return data as T
  }
  return res as T
}
