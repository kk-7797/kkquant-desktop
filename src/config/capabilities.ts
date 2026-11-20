/**
 * 能力矩阵：某个会话模式下必须「灰显」的入口（T23 的升级版）。
 *
 * 为什么是一张清单而不是各页面自己写 v-if：
 *  - 验收要的是"入口还在、但按不下去、旁边写清为什么"，不是"入口消失"；
 *    入口直接消失会被当成没做（用户以为只是没找到），也不利于解释"切到在线模式能得到什么"。
 *  - 各页面各写一份，早晚漂移；清单只此一份，界面与测试都读它。
 *  - 同名能力在不同模式下的原因不同（单机模式是"没有账号"，在线免费档是"没有订阅"），
 *    所以按**模式**给清单，而不是给一份全局清单。
 *
 * 矩阵口径（与 §14.2 裁决 + 2026-11-17「云端必须收费」口径一致）：
 *  - 单机模式：社区 / 市场 / 支付 / 提现 / 云端运行 / 云端回测 全部灰显；
 *    本机的「策略开发 → 回测 → 策略运行（模拟）→ 策略监控 → 复盘 → 告警 → 导出」
 *    是完整流程，免费可用。实盘走本机引擎直连 FQGate / guling-trader 通道，
 *    但属于高风险能力，需打赏解锁后才能启动；风控强平同理。
 *    启动与下单在引擎侧 fail-closed（通道未就绪 / 未解锁一律拒绝），不再依赖登录态
 *  - 在线模式：登录后本机全流程仍免费；**云端算力（云端运行 / 云端回测）、云端托管
 *    都属于付费订阅**——免费档不送云端额度，只保证本机跑得通
 */
import type { SessionMode } from '@/stores/user'
import { DISABLE_ALL_LOCKS } from '@/config/locks'

export interface LockedCapability {
  /** 稳定标识，测试与后续权限映射用，不要改 */
  key: string
  name: string
  /** 为什么这个模式下用不了——写在入口旁边，别只说"不可用" */
  reason: string
  /** 需要什么才能解锁（升级路径） */
  unlock: string
  /** 是否属于付费订阅能力（云端算力一律 true）：界面据此把角标写成「需订阅」而不是「需在线」 */
  paid?: boolean
}

/** 单机模式：依赖账号身份、云端算力的入口一律灰显；实盘走本机通道（fqgate/guling）不再灰显 */
export const STANDALONE_LOCKED_CAPABILITIES: LockedCapability[] = [
  { key: 'community', name: '社区 · 复盘广场', reason: '发帖与私信需要账号身份', unlock: '切到在线模式并登录' },
  { key: 'market', name: '策略市场', reason: '购买与授权需要账号身份', unlock: '切到在线模式并登录' },
  { key: 'payment', name: '支付 · 充值', reason: '涉及资金，需实名账号', unlock: '切到在线模式并登录' },
  { key: 'withdraw', name: '提现', reason: '涉及资金，需实名账号', unlock: '切到在线模式并登录' },
  {
    key: 'cloud_run',
    name: '云端运行',
    paid: true,
    reason: '单机模式没有云端存储，策略只在本机；云端运行是付费订阅能力，且要先转存到云端',
    unlock: '切到在线模式 → 转存到云端 → 订阅云端算力'
  },
  {
    key: 'cloud_backtest',
    name: '云端回测',
    paid: true,
    reason: '云端算力按订阅提供，单机模式不计费也不提供；本机回测同等可跑',
    unlock: '切到在线模式并订阅云端算力'
  }
]

/** 在线模式免费档：本机全流程免费；云端算力/托管/远程都是付费订阅（2026-11-17 口径） */
export const ONLINE_FREE_LOCKED_CAPABILITIES: LockedCapability[] = [
  {
    key: 'cloud_run',
    name: '云端运行',
    paid: true,
    reason: '云端运行按订阅收费；免费档可在本机运行这条策略，结果同样完整',
    unlock: '订阅云端算力'
  },
  {
    key: 'cloud_backtest',
    name: '云端回测',
    paid: true,
    reason: '云端回测按订阅收费；免费档用本机回测，参数与结果口径一致',
    unlock: '订阅云端算力'
  },
  {
    key: 'cloud_hosting',
    name: '云端常驻托管（关机也跑）',
    paid: true,
    reason: '免费档不提供云端托管（订阅能力），策略只在本机运行（关机即停）',
    unlock: '升级订阅'
  },
  {
    key: 'remote_cloud_control',
    name: '手机启停云端策略',
    paid: true,
    reason: '手机启停云端策略属订阅能力；免费档手机可看状态，启停需升级订阅',
    unlock: '升级订阅'
  }
]

/** 当前模式的灰显清单（界面与测试统一入口；测试版关锁后为空表） */
export function lockedCapabilities(mode: SessionMode): LockedCapability[] {
  if (DISABLE_ALL_LOCKS) return []
  return mode === 'STANDALONE' ? STANDALONE_LOCKED_CAPABILITIES : ONLINE_FREE_LOCKED_CAPABILITIES
}

export const STANDALONE_LOCKED_TIP =
  '单机模式的本机完整流程（策略开发 → 回测 → 策略运行（模拟）→ 策略监控 → 模拟盘 → 复盘 → 告警 → 导出）免费可用；' +
  '实盘与风控强平属于高风险能力，可自由开启（建议先用模拟盘验证策略）；' +
  '上方灰显项要么需要账号身份（社区 / 市场 / 支付 / 提现），要么是付费云端能力（云端运行 / 云端回测 / 托管）。'

/**
 * 导航层灰显：单机模式下哪些**活动入口**要灰掉，以及为什么。
 *
 * 与上面的能力清单分开的原因：`STANDALONE_LOCKED_CAPABILITIES` 是产品口径（
 * 社区/市场/支付/实盘/云端运行/云端回测），个人端导航里并没有这些分区；
 * 导航上「深度分析」的云端部分（AI 团队、云端研报）在单机模式下必然 401，
 * 所以它得灰显并说明原因，不能点进去再报错。
 *
 * key 用活动 id（`config/activities.ts` 的 PERSONAL_ACTIVITY_CONFIGS.id）。
 */
export const STANDALONE_LOCKED_ACTIVITIES: Record<string, { name: string; reason: string }> = {
  research: {
    name: '深度分析',
    reason: 'AI 团队与云端研报需要账号身份；单机模式只在本机做诊断与回测',
  }
}

/** 对应的路由前缀（守卫用：深链/手敲也不放行到这些页） */
export const STANDALONE_LOCKED_PATHS: Array<{ prefix: string; capKey: string }> = [
  { prefix: '/agent/analysis', capKey: 'research' }
]

/**
 * 导航灰显清单（PersonalNav 读这个，别直接读常量）：
 * 测试版 `DISABLE_ALL_LOCKS` 打开时返回空表 —— 入口全部可点、不再画「需在线」角标。
 */
export function navLockedActivities(
  mode: SessionMode
): Record<string, { name: string; reason: string }> {
  if (DISABLE_ALL_LOCKS) return {}
  return mode === 'STANDALONE' ? STANDALONE_LOCKED_ACTIVITIES : {}
}

/** 测试版关锁：导航灰显表清空（改回 false 即恢复原口径） */


export const ONLINE_FREE_LOCKED_TIP =
  '在线模式免费档：本机完整流程（策略开发 → 回测 → 模拟盘 → 复盘）全部免费；云端运行、云端回测、关机托管、手机启停云端策略都需要订阅。'
