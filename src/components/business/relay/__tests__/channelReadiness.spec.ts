import { describe, expect, it } from 'vitest'
import {
  buildChannelItems, channelChecklistTitle, channelCodeOf, isChannelReady,
} from '../channelReadiness'
import type { RelayConfigStatus } from '@/api/modules/quant'
import type { TradeChannelItem, TradeChannelsResult } from '@/api/modules/broker'

/** 全部满足的 guling 中继快照 */
const relayOk = {
  apiKeyConfigured: true,
  apiKeySource: 'sys_config',
  deviceIdConfigured: true,
  deviceIdSource: 'sys_config',
  deviceIdMasked: 'abc…xyz',
  autoSyncEnabled: true,
  adminReachable: true,
  adminLatencyMs: 12,
  message: null,
  devicesConnected: 2,
  wsConnections: 2,
  reloadCount: 3,
  lastReloadAt: '2026-11-16T10:00:00',
} as unknown as RelayConfigStatus

function fqgateItem(patch: Partial<TradeChannelItem> = {}, codes: string[] = [], blockers: string[] = []): TradeChannelItem {
  return {
    spec: { code: 'kktrade', name: 'KKTrade 本机交易网关' },
    enablement: { ready: codes.length === 0, blockers, blocker_codes: codes },
    pregate: { status: codes.includes('pregate_blocked') ? 'blocked' : 'ready' },
    contract_gate_ready: true,
    contract_gate_enforced: true,
    ...patch,
  } as unknown as TradeChannelItem
}

const metaOk = { unreachable: false, javaEnabled: true } as unknown as TradeChannelsResult

describe('channelCodeOf / title', () => {
  it('注册名映射到 quant-desk code', () => {
    expect(channelCodeOf('relay')).toBe('guling')
    expect(channelCodeOf('quantdesk-kktrade')).toBe('kktrade')
    expect(channelCodeOf(undefined)).toBe('guling')
  })

  it('清单标题按通道切换', () => {
    expect(channelChecklistTitle('relay')).toContain('guling 中继')
    expect(channelChecklistTitle('quantdesk-kktrade')).toContain('KKTrade')
    expect(channelChecklistTitle('demo')).toContain('演示撮合')
  })
})

describe('guling 中继：沿用原 5 项口径', () => {
  it('全部满足 → 5 项且可启动', () => {
    const items = buildChannelItems({ channel: 'relay', relayStatus: relayOk })
    expect(items).toHaveLength(5)
    expect(items.every(i => i.status === 'ok')).toBe(true)
    expect(isChannelReady(items)).toBe(true)
  })

  it('设备离线 → 不可启动', () => {
    const items = buildChannelItems({
      channel: 'relay',
      relayStatus: { ...relayOk, devicesConnected: 0 } as unknown as RelayConfigStatus,
    })
    expect(items.find(i => i.key === 'dOnline')?.status).toBe('error')
    expect(isChannelReady(items)).toBe(false)
  })

  it('自动同步关闭只是警告，不阻断启动', () => {
    const items = buildChannelItems({
      channel: 'relay',
      relayStatus: { ...relayOk, autoSyncEnabled: false } as unknown as RelayConfigStatus,
    })
    expect(items.find(i => i.key === 'auto')?.status).toBe('warn')
    expect(isChannelReady(items)).toBe(true)
  })
})

describe('KKTrade 本机交易网关：走通道/引擎/令牌/PreGate/allow_live/合约闸门', () => {
  it('全部满足 → 6 项且可启动', () => {
    const items = buildChannelItems({
      channel: 'quantdesk-kktrade',
      relayStatus: null,
      channelAvailable: true,
      channelRegistered: true,
      channelItem: fqgateItem(),
      meta: metaOk,
    })
    expect(items).toHaveLength(6)
    expect(isChannelReady(items)).toBe(true)
  })

  it('令牌缺失 → 不可启动', () => {
    const items = buildChannelItems({
      channel: 'quantdesk-kktrade',
      relayStatus: null,
      channelAvailable: true,
      channelRegistered: true,
      channelItem: fqgateItem({}, ['token_missing'], ['缺少 QD 通道令牌']),
      meta: metaOk,
    })
    expect(items.find(i => i.key === 'token')?.status).toBe('error')
    expect(isChannelReady(items)).toBe(false)
  })

  it('仅 allow_live 关闭 → 可启动（预演不发包）', () => {
    const items = buildChannelItems({
      channel: 'quantdesk-kktrade',
      relayStatus: null,
      channelAvailable: true,
      channelRegistered: true,
      channelItem: fqgateItem({}, ['allow_live_off'], ['allow_live 未开启']),
      meta: metaOk,
    })
    expect(items.find(i => i.key === 'live')?.status).toBe('warn')
    expect(isChannelReady(items)).toBe(true)
  })

  it('引擎 unreachable → 不可启动', () => {
    const items = buildChannelItems({
      channel: 'quantdesk-kktrade',
      relayStatus: null,
      channelAvailable: true,
      channelRegistered: true,
      channelItem: null,
      meta: { unreachable: true, javaEnabled: true } as unknown as TradeChannelsResult,
    })
    expect(items.find(i => i.key === 'engine')?.status).toBe('error')
    expect(isChannelReady(items)).toBe(false)
  })

  it('通道不可用 → 不可启动', () => {
    const items = buildChannelItems({
      channel: 'quantdesk-kktrade',
      relayStatus: null,
      channelAvailable: false,
      channelRegistered: true,
      channelItem: fqgateItem(),
      meta: metaOk,
    })
    expect(items.find(i => i.key === 'reg')?.status).toBe('error')
    expect(isChannelReady(items)).toBe(false)
  })
})

describe('其它直连与 demo', () => {
  it('futu 未注册凭证 → 警告但未阻塞；未注册 → 阻塞', () => {
    const warnItems = buildChannelItems({ channel: 'futu', relayStatus: null, channelRegistered: true, channelAvailable: true })
    expect(warnItems.find(i => i.key === 'cred')?.status).toBe('warn')
    expect(isChannelReady(warnItems)).toBe(true)

    const blocked = buildChannelItems({ channel: 'futu', relayStatus: null, channelRegistered: false })
    expect(blocked.find(i => i.key === 'reg')?.status).toBe('error')
    expect(isChannelReady(blocked)).toBe(false)
  })

    it('demo 无需通道校验，恒可启动', () => {
    const items = buildChannelItems({ channel: 'demo', relayStatus: null })
    expect(items).toHaveLength(1)
    expect(isChannelReady(items)).toBe(true)
  })
})

