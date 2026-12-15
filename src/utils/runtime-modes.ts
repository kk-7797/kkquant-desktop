/**
 * 能力面板的「运行时投递」口径。
 *
 * 「能取数」不等于「策略能用」，也不等于「哪个模式都能用」：
 * - 回测一次跑完整段历史；
 * - 模拟/实盘每个 tick 重放历史后只执行最新一根 bar。
 *
 * 板块成分只在后两者开放（公开源只有当日成分快照，回测拿它就是用今天的名单穿越），
 * 所以面板要把三档分开说，而不是一句「可用/不可用」。
 */

export type RuntimeMode = 'backtest' | 'sim' | 'live'

export interface RuntimeDeliveryLike {
  runtimeModes?: RuntimeMode[]
  runtimeDelivered?: boolean
}

const ALL_MODES: RuntimeMode[] = ['backtest', 'sim', 'live']
const MODE_LABELS: Record<RuntimeMode, string> = {
  backtest: '回测',
  sim: '模拟',
  live: '实盘',
}

/** 归一化投递模式：老载荷只有布尔值，按「全投递 / 全不投递」解释。 */
export function deliveryModes(cap: RuntimeDeliveryLike): RuntimeMode[] {
  if (Array.isArray(cap.runtimeModes)) {
    return ALL_MODES.filter((m) => cap.runtimeModes!.includes(m))
  }
  if (cap.runtimeDelivered === false) return []
  return [...ALL_MODES]
}

/** 行内徽标：全模式可用时不打扰；只在需要提醒的地方出现。返回 null 表示不显示。 */
export function deliveryBadge(cap: RuntimeDeliveryLike): { text: string; tone: string } | null {
  const modes = deliveryModes(cap)
  if (modes.includes('backtest')) return null
  if (modes.length > 0) return { text: '仅模拟实盘可用', tone: 'muted' }
  return { text: '运行时未投递', tone: 'muted' }
}

/** 悬停里「运行时」一行的说明：说清能声明在哪、会在哪被拦。 */
export function deliveryText(cap: RuntimeDeliveryLike): string {
  const modes = deliveryModes(cap)
  if (modes.length === 0) return '未投递：策略不能声明为必需'
  if (modes.includes('backtest')) {
    const extra = modes.filter((m) => m !== 'backtest').map((m) => MODE_LABELS[m])
    return extra.length ? `回测 + ${extra.join('/')}` : '回测'
  }
  return `仅${modes.map((m) => MODE_LABELS[m]).join('/')}：回测声明会被门禁拦下`
}

/** 一句话汇总，用于能力详情或导出。 */
export function deliverySummary(cap: RuntimeDeliveryLike): string {
  const modes = deliveryModes(cap)
  return modes.length ? modes.map((m) => MODE_LABELS[m]).join(' / ') : '无'
}
