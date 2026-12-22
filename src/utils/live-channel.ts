/**
 * 实盘口径当前通道解析（2.0.1）。
 *
 * 2.0.1 起实盘只走 KKTrade 本机网关，但内部通道 key 统一为 `kktrade`
 * （历史运行记录/接口参数兼容）。这里只解析"正在跑的那条"，不改变 key。
 *
 * 口径：正在跑的实盘 run 用哪条通道，实盘视图就展示哪条通道的只读快照；
 * 都没有实盘 run 时回落到最近一条实盘 run；仍然没有才用 kktrade。
 */
import type { LocalRun } from '@/api/modules/local'

export const DEFAULT_LIVE_CHANNEL = 'kktrade'

export function resolveLiveChannel(
  runs: LocalRun[] | null | undefined,
  fallback: string = DEFAULT_LIVE_CHANNEL
): string {
  const list = runs ?? []
  const running = list.find((r) => r.mode === 'live' && r.channel && r.status === 'running')
  const hit = running ?? list.find((r) => r.mode === 'live' && r.channel)
  const code = String(hit?.channel || '').trim().toLowerCase()
  return code || fallback
}
