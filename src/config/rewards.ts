/**
 * 单机打赏解锁：实盘 / 风控强平。
 *
 * 真正的门禁在引擎侧（兑换码校验 + sqlite 落库），这里只负责：
 *  - 统一的展示文案；
 *  - 调接口读/兑换；
 *  - 引擎暂时不可达时用本机缓存做界面兜底（启动实盘仍以引擎返回为准）。
 */
import {
  getLocalRewardStatus,
  redeemLocalReward,
  type RewardFeature,
  type RewardStatus
} from '@/api/modules/local'
import { secureStorage } from '@/utils/storage'
import { DISABLE_ALL_LOCKS, TEST_UNLOCK_CODE } from '@/config/locks'

const STORAGE_KEY = 'reward_unlocks'

export interface RewardFeatureMeta {
  key: RewardFeature
  name: string
  /** 为什么需要打赏 */
  reason: string
  /** 打赏后能做什么 */
  benefit: string
}

export const REWARD_FEATURE_META: Record<RewardFeature, RewardFeatureMeta> = {
  live_trading: {
    key: 'live_trading',
    name: '实盘交易',
    reason: '实盘会向真实通道发送委托，属于高风险能力，需打赏后开通',
    benefit: '解锁后可在策略运行页启动实盘运行（FQGate / guling-trader 通道）'
  },
  risk_control: {
    key: 'risk_control',
    name: '风控强平',
    reason: '系统级兜底平仓会在亏损时自动卖出持仓，需打赏后开通',
    benefit: '解锁后可启用自动风控规则，并手动一键强平'
  }
}

type UnlockMap = Record<string, boolean>

function persist(status: RewardStatus): void {
  secureStorage.setJSON(STORAGE_KEY, status.unlocked || {})
}

function cached(): RewardStatus {
  const unlocked = secureStorage.getJSON<UnlockMap>(STORAGE_KEY) || {}
  return {
    features: (Object.keys(REWARD_FEATURE_META) as RewardFeature[]).map((key) => ({
      key,
      name: REWARD_FEATURE_META[key].name,
      unlocked: Boolean(unlocked[key]),
      unlockedAt: ''
    })),
    unlocked: {
      live_trading: Boolean(unlocked.live_trading),
      risk_control: Boolean(unlocked.risk_control)
    }
  }
}

/** 测试版关锁：所有功能都按"已解锁"返回（见 config/locks.ts） */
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

/**
 * 关锁时把**引擎侧**也打通：用内置全量兑换码换一次（引擎校验 + sqlite 落库）。
 * 不做成"跳过校验"是有意的——引擎 fail-closed 是安全边界，兑换码是它认可的合法通道，
 * 这样界面上能直接开实盘/强平，引擎也不会一边显示解锁一边继续拒绝。
 */
let engineUnlockAttempt: Promise<void> | null = null
function ensureEngineUnlocked(): void {
  if (!DISABLE_ALL_LOCKS || engineUnlockAttempt) return
  try {
    engineUnlockAttempt = redeemLocalReward(TEST_UNLOCK_CODE)
      .then((result) => persist(result.status))
      .catch(() => {
        // 引擎还没起来时先记着，下次读状态再试；界面不等它
        engineUnlockAttempt = null
      })
  } catch {
    // 接口模块被裁剪/被替换（单测）时不能让首屏崩，回到"下次再试"
    engineUnlockAttempt = null
  }
}

/** 本机缓存是否已解锁（仅用于首屏不闪烁；启动动作以引擎为准） */
export function cachedRewardUnlocked(feature: RewardFeature): boolean {
  if (DISABLE_ALL_LOCKS) return true
  return Boolean(cached().unlocked[feature])
}

/** 读解锁状态：引擎优先，读不到时返回本机缓存 */
export async function fetchRewardStatus(): Promise<RewardStatus> {
  if (DISABLE_ALL_LOCKS) {
    // 顺带把引擎侧 fail-closed 打通（内置全量码）；失败不影响界面
    ensureEngineUnlocked()
    return unlockedAll()
  }
  try {
    const status = await getLocalRewardStatus()
    persist(status)
    return status
  } catch {
    return cached()
  }
}

/** 兑换码：引擎校验成功后刷新本机缓存 */
export async function redeemRewardCode(code: string): Promise<RewardStatus> {
  const result = await redeemLocalReward(code.trim())
  persist(result.status)
  return result.status
}
