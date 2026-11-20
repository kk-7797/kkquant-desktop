// 测试版「关锁」回归：config/locks.ts 的 DISABLE_ALL_LOCKS 打开时，
// 能力灰显、导航灰显、打赏解锁、云端订阅外的一切"锁"都应放行；
// 开关改回 false 时行为必须立刻回到产品口径（这里只钉住"关锁生效"这一侧，
// 另一侧由 capabilities/rewards 自身的常量测试覆盖）。
import { describe, it, expect, vi } from 'vitest'

vi.mock('@/utils/storage', () => {
  const mem = new Map<string, string>()
  return {
    secureStorage: {
      get: (k: string) => mem.get(k) ?? null,
      set: (k: string, v: string) => void mem.set(k, v),
      getJSON: (k: string) => {
        const raw = mem.get(k)
        return raw ? JSON.parse(raw) : null
      },
      setJSON: (k: string, v: unknown) => void mem.set(k, JSON.stringify(v)),
    },
  }
})

vi.mock('@/api/modules/local', () => ({
  getLocalRewardStatus: vi.fn(async () => ({
    features: [],
    unlocked: { live_trading: false, risk_control: false },
  })),
  redeemLocalReward: vi.fn(async (code: string) => ({
    ok: true,
    code,
    unlocked: ['live_trading', 'risk_control'],
    status: {
      features: [],
      unlocked: { live_trading: true, risk_control: true },
    },
  })),
}))

import { DISABLE_ALL_LOCKS, TEST_UNLOCK_CODE } from '@/config/locks'
import { lockedCapabilities, navLockedActivities } from '@/config/capabilities'
import { cachedRewardUnlocked, fetchRewardStatus } from '@/config/rewards'
import { redeemLocalReward } from '@/api/modules/local'

describe('测试版关锁', () => {
  // 注意：`ensureEngineUnlocked` 是模块级一次性动作（引擎只兑换一次就落库），
  // 所以这里不逐个用例清 mock，否则后面再断言"兑换被调用过"就会落空。

  it('开关是打开的（这是本版故意为之，正式发货前要改回 false）', () => {
    expect(DISABLE_ALL_LOCKS).toBe(true)
  })

  it('单机 / 在线两种模式的能力灰显清单都为空', () => {
    expect(lockedCapabilities('STANDALONE')).toHaveLength(0)
    expect(lockedCapabilities('ONLINE')).toHaveLength(0)
  })

  it('导航不再有「需在线」灰显项', () => {
    expect(navLockedActivities('STANDALONE')).toEqual({})
    expect(navLockedActivities('ONLINE')).toEqual({})
  })

  it('实盘 / 风控强平直接算已解锁', () => {
    expect(cachedRewardUnlocked('live_trading')).toBe(true)
    expect(cachedRewardUnlocked('risk_control')).toBe(true)
  })

  it('读解锁状态时顺带用内置全量码打通引擎侧，返回全解锁', async () => {
    const status = await fetchRewardStatus()
    expect(status.unlocked).toEqual({ live_trading: true, risk_control: true })
    expect(redeemLocalReward).toHaveBeenCalledWith(TEST_UNLOCK_CODE)
  })
})
