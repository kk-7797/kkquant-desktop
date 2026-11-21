/**
 * 产品口径（2026-11-21 裁决）：KK 桌面客户端**不设能力锁、不收费**。
 * 断言落在"能力矩阵 + 权益判据 + 文案"三处，因为它们是所有云端入口与灰显的共同闸门；
 * 每个页面各自再写一套 if，就一定会漏。
 */
import { describe, it, expect, beforeEach } from 'vitest'
import {
  ONLINE_FREE_LOCKED_CAPABILITIES,
  STANDALONE_LOCKED_CAPABILITIES,
  ONLINE_FREE_LOCKED_TIP,
  STANDALONE_LOCKED_TIP,
  lockedCapabilities,
  navLockedActivities
} from '@/config/capabilities'
import { DISABLE_ALL_LOCKS, CLIENT_IS_FREE } from '@/config/locks'
import {
  CLOUD_PAID_MESSAGE,
  hasCloudSubscription,
  setCloudSubscription
} from '@/config/entitlements'

beforeEach(() => {
  localStorage.clear()
})

describe('客户端不设锁、不收费', () => {
  it('在线模式没有任何收费灰显项', () => {
    expect(ONLINE_FREE_LOCKED_CAPABILITIES).toEqual([])
  })

  it('关锁开关恒为 true，能力清单与导航灰显都返回空表', () => {
    expect(DISABLE_ALL_LOCKS).toBe(true)
    expect(CLIENT_IS_FREE).toBe(true)
    expect(lockedCapabilities('ONLINE')).toEqual([])
    expect(lockedCapabilities('STANDALONE')).toEqual([])
    expect(navLockedActivities('STANDALONE')).toEqual({})
    expect(navLockedActivities('ONLINE')).toEqual({})
  })

  it('单机模式的灰显只剩客观条件：账号身份与"策略还没转存"，没有支付/充值/提现', () => {
    const keys = STANDALONE_LOCKED_CAPABILITIES.map((c) => c.key)
    expect(keys).toEqual(['community', 'market', 'cloud_run', 'cloud_backtest'])
    for (const c of STANDALONE_LOCKED_CAPABILITIES) {
      expect(c.paid, `${c.key} 不能再标成付费能力`).not.toBe(true)
      expect(c.reason).not.toContain('订阅')
      expect(c.unlock).not.toContain('订阅')
    }
  })

  it('两段说明都不再提订阅，且都说清云端能力已开放', () => {
    for (const tip of [ONLINE_FREE_LOCKED_TIP, STANDALONE_LOCKED_TIP]) {
      expect(tip).not.toContain('订阅')
      expect(tip).toContain('免费开放')
    }
    expect(ONLINE_FREE_LOCKED_TIP).toContain('不设锁')
  })
})

describe('云端权益判据：客户端一律视为已开放', () => {
  it('没有任何订阅记录也判为可用', () => {
    expect(hasCloudSubscription()).toBe(true)
  })

  it('本地残留一条过期套餐也不回收权限（客户端已不收费）', () => {
    setCloudSubscription({ planId: 'cloud-pro', expiresAt: '2000-01-01T00:00:00Z' })
    expect(hasCloudSubscription()).toBe(true)
  })

  it('兜底文案讲清"不是钱的问题"', () => {
    expect(CLOUD_PAID_MESSAGE).toContain('不收费')
    expect(CLOUD_PAID_MESSAGE).toContain('不是订阅问题')
  })
})
