/**
 * 云端运行对「转存 / 取消转存」的拦截（方案 §4 第 4 条）。
 *
 * 显式迁移必须发生在"这个策略没在云端跑"的时候：转存会覆盖云端代码，
 * 取消转存会把副本从本机数据域摘出去，两件事在云端运行中做都会写坏账。
 *
 * 判定只看**服务端租约**：本地缓存说没在跑，可能只是这台机器不知道。
 * 单机模式由调用方直接跳过（零出网，本来也不存在云端运行）。
 */

export interface CloudLeaseLike {
  active?: boolean
  holderKind?: string
  remainSeconds?: number
}

/**
 * 有云端有效租约时返回给用户看的一句话，否则返回空串。
 *
 * @param lease 服务端租约快照（null = 无租约）
 * @param actionLabel 接在"再…"后面的动作名，如"转存到云端"/"取消转存"
 */
export function cloudLeaseBlockReason(
  lease: CloudLeaseLike | null | undefined,
  actionLabel: string
): string {
  if (!lease?.active) return ''
  // 本机持有时不拦：同一策略在本机跑着，转存只是把代码传上去，不动运行权
  if (String(lease.holderKind || '').toUpperCase() !== 'CLOUD') return ''
  const remain = Number(lease.remainSeconds ?? 0)
  const tail = remain > 0 ? `租约还剩 ${remain}s` : '租约仍有效'
  return `该策略正在云端运行（${tail}）：先到网页端停止云端运行，再${actionLabel}`
}
