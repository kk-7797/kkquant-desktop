/**
 * 能力解锁状态（2026-11-20 起取消兑换门槛）。
 *
 * 历史：单机模式曾用「打赏后发兑换码」解锁实盘 / 风控强平。用户要求取消全部兑换，
 * 因此这里恒定返回「已解锁」：界面不再出现兑换入口，引擎侧也不再 fail-closed。
 *
 * 保留同名导出是为了让各页面与测试的调用点不用大改；安全边界仍在通道侧
 * （通道未就绪拒绝启动、风控限额与强平前置校验），与"是否解锁"无关。
 */
import type { RewardFeature, RewardStatus } from '@/api/modules/local'

export interface RewardFeatureMeta {
  key: RewardFeature
  name: string
  /** 高风险说明（不再作为"为什么需要打赏"） */
  reason: string
  /** 开启后能做什么 */
  benefit: string
}

export const REWARD_FEATURE_META: Record<RewardFeature, RewardFeatureMeta> = {
  live_trading: {
    key: 'live_trading',
    name: '实盘交易',
    reason: '实盘会向真实通道发送委托，属于高风险能力；通道未就绪时引擎仍拒绝启动',
    benefit: '可在策略运行页启动实盘运行（FQGate / guling-trader 通道）'
  },
  risk_control: {
    key: 'risk_control',
    name: '风控强平',
    reason: '系统级兜底平仓会在亏损时自动卖出持仓，属于高风险能力',
    benefit: '可启用自动风控规则，并手动一键强平'
  }
}

function unlockedAll(): RewardStatus {
  return {
    features: (Object.keys(REWARD_FEATURE_META) as RewardFeature[]).map((key) => ({
      key,
      name: REWARD_FEATURE_META[key].name,
      unlocked: true,
      unlockedAt: ''
    })),
    unlocked: { live_trading: true, risk_control: true }
  }
}

/** 是否已解锁：恒定 true（兑换已取消） */
export function cachedRewardUnlocked(_feature?: RewardFeature): boolean {
  return true
}

/** 读解锁状态：恒定返回全部已解锁，不再请求引擎 */
export async function fetchRewardStatus(): Promise<RewardStatus> {
  return unlockedAll()
}
