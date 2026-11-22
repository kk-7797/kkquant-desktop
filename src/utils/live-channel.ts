/**
 * 实盘口径当前通道解析（2026-11-22）。
 *
 * 为什么需要它：实盘的资金、持仓、策略卡以前直接写死 `'fqgate'`，
 * 于是引擎其实支持 fqgate + guling 两条实盘通道（`LIVE_CHANNELS`），
 * 界面上却只能看到 FQGate 的账户；FQGate 没登录时整页显示"通道不可用"，
 * 用户读成"只有 FQGate 能实盘"。
 *
 * 口径：正在跑的实盘 run 用哪条通道，实盘视图就展示哪条通道的只读快照；
 * 都没有实盘 run 时回落到最近一条实盘 run；仍然没有才用 fqgate。
 */
import type { LocalRun } from '@/api/modules/local'

export const DEFAULT_LIVE_CHANNEL = 'fqgate'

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
