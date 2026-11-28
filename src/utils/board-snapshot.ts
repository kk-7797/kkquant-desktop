/**
 * 看板快照（先出数、再校准）。
 *
 * 背景（2026-11-28 走查）：切模式 / 冷启后，工作台要等 4 个本机接口全落地才填数字，
 * 这期间整页显示「连接中…」，最坏情况空转 10 秒。做法是上一轮成功读到的数据存一份
 * 会话快照，下次进页面先把旧数渲出来，请求回来再覆盖；快照过期就不复用，宁可空着。
 */

export const BOARD_SNAPSHOT_KEY = 'kk-board-snapshot-v1'
/** 快照有效期：5 分钟内的数还能信，再旧就可能误导（现金、持仓都会变） */
export const BOARD_SNAPSHOT_TTL_MS = 5 * 60 * 1000

export interface BoardSnapshot<T> {
  at: number
  data: T
}

/** 解析快照：坏 JSON、缺时间戳、超过 TTL 一律当没有 */
export function parseBoardSnapshot<T>(raw: string | null | undefined,
                                      now: number = Date.now()): BoardSnapshot<T> | null {
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as Partial<BoardSnapshot<T>> | null
    if (!parsed || typeof parsed.at !== 'number' || !Number.isFinite(parsed.at)) return null
    if (now - parsed.at > BOARD_SNAPSHOT_TTL_MS) return null
    // 时钟回拨（系统时间被改早）也不算数
    if (parsed.at - now > 60_000) return null
    return { at: parsed.at, data: (parsed.data ?? null) as T }
  } catch {
    return null
  }
}

export function serializeBoardSnapshot<T>(data: T, now: number = Date.now()): string {
  return JSON.stringify({ at: now, data })
}

/** 「上次 14:32」里的时间；拿不到就返回空串，调用方据此不渲染提示 */
export function snapshotClock(at: number | null | undefined): string {
  if (!at) return ''
  const d = new Date(at)
  if (Number.isNaN(d.getTime())) return ''
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
