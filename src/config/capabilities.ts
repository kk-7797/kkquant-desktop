/**
 * 能力矩阵：某个会话模式下**客观不可用**的入口（客户端不设锁、不收费）。
 *
 * 2026-11-21 产品裁决：客户端不按订阅/套餐/兑换码锁功能，也不收费。
 * 因此这张表里只剩"客观条件不满足"的入口，措辞不再提订阅与价格：
 *  - 单机模式：社区 / 市场 / 支付 / 提现需要账号身份；云端运行 / 云端回测需要
 *    在线模式并把策略转存到云端（单机模式的策略云端根本没有副本）。
 *  - 在线模式：没有任何收费灰显项——云端运行 / 云端回测 / 托管 / 手机直控
 *    全部开放，`ONLINE_FREE_LOCKED_CAPABILITIES` 为空。
 *
 * 为什么还要这张清单：验收要求"入口还在、但按不下去、旁边写清为什么"，
 * 入口直接消失会被当成没做，也不利于解释"切到在线模式能得到什么"。
 * 清单集中一处，界面与测试都读它，避免各页各写一份 v-if 早晚漂移。
 *
 * 注意：当前 `DISABLE_ALL_LOCKS = true`（同上裁决），`lockedCapabilities()` 返回空表，
 * 清单只作为口径文档与测试依据；要恢复分档时改 `config/locks.ts` 一处即可生效。
 */
import type { SessionMode } from '@/stores/user'
import { DISABLE_ALL_LOCKS } from '@/config/locks'

export interface LockedCapability {
  /** 稳定标识，测试与后续权限映射用，不要改 */
  key: string
  name: string
  /** 为什么这个模式下用不了——写在入口旁边，别只说"不可用" */
  reason: string
  /** 需要什么才能解锁（客观条件，不是购买路径） */
  unlock: string
  /** 历史字段（曾用于"付费能力"角标）。客户端不收费，现无任何条目为 true */
  paid?: boolean
}

/** 单机模式：依赖账号身份、云端算力的入口不可用；实盘走本机通道，不算灰显。
 *  不列「支付 / 充值 / 提现」：客户端不收费，客户端里没有要付的钱，画出这些入口只会误导。 */
export const STANDALONE_LOCKED_CAPABILITIES: LockedCapability[] = [
  { key: 'community', name: '社区 · 复盘广场', reason: '发帖与私信需要账号身份', unlock: '切到在线模式并登录' },
  { key: 'market', name: '策略市场', reason: '授权他人策略需要账号身份', unlock: '切到在线模式并登录' },
  {
    key: 'cloud_run',
    name: '云端运行',
    paid: false,
    reason: '单机模式没有云端存储，策略只在本机；云端运行需要先把策略转存到云端',
    unlock: '切到在线模式 → 转存到云端 → 直接云端运行（客户端不收费）'
  },
  {
    key: 'cloud_backtest',
    name: '云端回测',
    paid: false,
    reason: '云端回测跑的是云端那份代码；单机模式的策略还没转存，云端没有副本',
    unlock: '切到在线模式 → 转存到云端 → 直接云端回测（客户端不收费）'
  }
]

/** 在线模式：没有任何收费灰显项（2026-11-21 裁决）——清单恒为空 */
export const ONLINE_FREE_LOCKED_CAPABILITIES: LockedCapability[] = []

/** 当前模式的灰显清单（界面与测试统一入口；测试版关锁后为空表） */
export function lockedCapabilities(mode: SessionMode): LockedCapability[] {
  if (DISABLE_ALL_LOCKS) return []
  return mode === 'STANDALONE' ? STANDALONE_LOCKED_CAPABILITIES : ONLINE_FREE_LOCKED_CAPABILITIES
}

export const STANDALONE_LOCKED_TIP =
  '单机模式的本机完整流程（策略开发 → 回测 → 策略运行（模拟/实盘）→ 策略监控 → 模拟盘 → 复盘 → 告警 → 导出）全部免费开放；' +
  '上方灰显项不是收费限制，而是客观条件：社区 / 市场需要账号身份，' +
  '云端运行 / 云端回测需要先切到在线模式并把策略转存到云端。'

/**
 * 导航层灰显：单机模式下哪些**活动入口**要灰掉，以及为什么。
 *
 * 与上面的能力清单分开的原因：`STANDALONE_LOCKED_CAPABILITIES` 是产品口径（
 * 社区/市场/支付/云端运行），个人端导航里并没有这些分区；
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
 * 在线登录硬门槛（与 DISABLE_ALL_LOCKS 无关）：这些页面依赖账号身份 + 云端授权，
 * 单机模式 / token 失效时连页面都不能进。与"收费灰显"是两回事，不受测试版关锁影响。
 */
export const ONLINE_ONLY_PATH_PREFIXES = ['/quant/strategy-market'] as const

export function isOnlineOnlyPath(path: string): boolean {
  if (!path) return false
  const pure = path.split('?')[0].split('#')[0]
  return ONLINE_ONLY_PATH_PREFIXES.some(
    (prefix) => pure === prefix || pure.startsWith(`${prefix}/`)
  )
}

/**
 * 导航灰显清单（PersonalNav 读这个，别直接读常量）：
 * `DISABLE_ALL_LOCKS` 打开时返回空表 —— 入口全部可点、不再画「需在线」角标。
 */
export function navLockedActivities(
  mode: SessionMode
): Record<string, { name: string; reason: string }> {
  if (DISABLE_ALL_LOCKS) return {}
  return mode === 'STANDALONE' ? STANDALONE_LOCKED_ACTIVITIES : {}
}

export const ONLINE_FREE_LOCKED_TIP =
  '在线模式：客户端不设锁、不收费——本机完整流程（策略开发 → 回测 → 策略运行 → 模拟盘 → 复盘）与云端运行、云端回测、关机托管、手机启停云端策略全部免费开放。'
