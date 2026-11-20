/**
 * 云端必须收费（2026-11-17 口径）：免费档只保证本机完整流程，云端算力一律付费订阅。
 * 断言的是"能力矩阵 + 本地权益判据"，因为这两处是所有云端入口的共同闸门；
 * 每个页面各自再写一套 if，就一定会漏。
 */
import { describe, it, expect, beforeEach } from 'vitest'
import {
  ONLINE_FREE_LOCKED_CAPABILITIES,
  STANDALONE_LOCKED_CAPABILITIES,
  ONLINE_FREE_LOCKED_TIP
} from '@/config/capabilities'
import {
  CLOUD_PAID_MESSAGE,
  hasCloudSubscription,
  setCloudSubscription
} from '@/config/entitlements'

beforeEach(() => {
  localStorage.clear()
})

describe('在线模式免费档：云端能力全部付费', () => {
  it('云端运行 / 云端回测 / 托管 / 手机启停云端策略四项都在锁定列表里，且都标记 paid', () => {
    const keys = ONLINE_FREE_LOCKED_CAPABILITIES.map((c) => c.key)
    expect(keys).toEqual(['cloud_run', 'cloud_backtest', 'cloud_hosting', 'remote_cloud_control'])
    for (const c of ONLINE_FREE_LOCKED_CAPABILITIES) {
      expect(c.paid, `${c.key} 必须标记为付费能力`).toBe(true)
      expect(c.reason).toContain('订阅')
    }
  })

  it('免费档不再提"云端回测额度"，并明确本机完整流程免费', () => {
    expect(ONLINE_FREE_LOCKED_TIP).toContain('本机完整流程')
    expect(ONLINE_FREE_LOCKED_TIP).toContain('订阅')
    expect(ONLINE_FREE_LOCKED_TIP).not.toContain('额度')
  })

  it('单机模式的云端两项同样按付费能力标注', () => {
    const cloud = STANDALONE_LOCKED_CAPABILITIES.filter((c) =>
      ['cloud_run', 'cloud_backtest'].includes(c.key)
    )
    expect(cloud).toHaveLength(2)
    for (const c of cloud) expect(c.paid).toBe(true)
  })
})

describe('本地权益判据：默认没有云端权益', () => {
  it('未写入订阅记录时一律判为未订阅', () => {
    expect(hasCloudSubscription()).toBe(false)
  })

  it('写过套餐且未过期才判为已订阅', () => {
    setCloudSubscription({ planId: 'cloud-pro', expiresAt: '2999-01-01T00:00:00Z' })
    expect(hasCloudSubscription()).toBe(true)
  })

  it('过期的套餐视为未订阅（不能让过期权益白用云端算力）', () => {
    setCloudSubscription({ planId: 'cloud-pro', expiresAt: '2000-01-01T00:00:00Z' })
    expect(hasCloudSubscription()).toBe(false)
  })

  it('收费提示统一一句，且说清未订阅时的替代路径', () => {
    expect(CLOUD_PAID_MESSAGE).toContain('订阅')
    expect(CLOUD_PAID_MESSAGE).toContain('本机')
  })
})
