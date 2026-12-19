import { describe, expect, it } from 'vitest'
import type { CapabilityItem, CapabilityProviderCell, CapabilityStatus } from '@/api/modules/data-capability'
import {
  capTone,
  capSource,
  capLastOk,
  capError,
  capCompliance,
  capFieldsText,
  capHistoryText
} from '../capability-format'

function provider(overrides: Partial<CapabilityProviderCell> = {}): CapabilityProviderCell {
  return {
    id: 'p1',
    label: '本机行情网关',
    status: 'ok',
    statusLabel: '正常',
    stale: false,
    lastProbeAt: null,
    lastOkAt: null,
    latencyMs: null,
    errorClass: '',
    errorMessage: '',
    ...overrides
  }
}

function cap(overrides: Partial<CapabilityItem> = {}): CapabilityItem {
  return {
    id: 'fundamental.report',
    label: '财报摘要',
    description: '',
    grain: [],
    fields: [],
    frequency: '1d',
    historyDepthDays: 0,
    adjustSupported: [],
    pitRequired: false,
    latencyClass: 'eod',
    license: 'third_party',
    phase: 'P0',
    planned: false,
    derived: false,
    status: 'ok',
    statusLabel: '正常',
    providers: [],
    ...overrides
  }
}

describe('capTone 状态色调', () => {
  it('ok → ok，degraded → warn', () => {
    expect(capTone('ok')).toBe('ok')
    expect(capTone('degraded')).toBe('warn')
  })

  it('unknown / planned / unconfigured → muted', () => {
    for (const s of ['unknown', 'planned', 'unconfigured']) {
      expect(capTone(s)).toBe('muted')
    }
  })

  it('其余状态（absent/error/timeout/empty/auth/unsupported）→ error', () => {
    for (const s of ['absent', 'error', 'timeout', 'empty', 'auth', 'unsupported'] as CapabilityStatus[]) {
      expect(capTone(s)).toBe('error')
    }
  })
})

describe('capSource 来源名', () => {
  it('规划中能力 → 未接入', () => {
    expect(capSource(cap({ planned: true }))).toBe('未接入')
  })

  it('无来源 → 无来源', () => {
    expect(capSource(cap({ providers: [] }))).toBe('无来源')
  })

  it('来源自身规划中 → 名称（规划中）', () => {
    expect(capSource(cap({ providers: [provider({ status: 'planned', statusLabel: '规划中' })] }))).toBe(
      '本机行情网关（规划中）'
    )
  })

  it('来源状态与能力状态标签一致 → 只给名称，不重复拼状态', () => {
    expect(capSource(cap({ providers: [provider()] }))).toBe('本机行情网关')
  })

  it('不一致 → 名称 · 来源状态标签', () => {
    const c = cap({ status: 'error', statusLabel: '异常', providers: [provider({ status: 'ok', statusLabel: '正常' })] })
    expect(capSource(c)).toBe('本机行情网关 · 正常')
  })
})

describe('capLastOk 最近成功时间', () => {
  it('优先取状态 ok 且带 lastOkAt 的来源', () => {
    const c = cap({
      providers: [
        provider({ status: 'degraded', lastOkAt: '2026-12-18T09:10:00' }),
        provider({ id: 'p2', status: 'ok', label: '备用源', lastOkAt: '2026-12-19T08:30:00' })
      ]
    })
    expect(capLastOk(c)).toBe('2026-12-19 08:30')
  })

  it('没有 ok 来源时退回任意带 lastOkAt 的来源', () => {
    const c = cap({ providers: [provider({ status: 'timeout', lastOkAt: '2026-12-17T22:05:11' })] })
    expect(capLastOk(c)).toBe('2026-12-17 22:05')
  })

  it('无成功记录 → 空串', () => {
    expect(capLastOk(cap({ providers: [provider()] }))).toBe('')
  })
})

describe('capError / capCompliance', () => {
  it('capError 取第一个带 errorMessage 的来源，没有则空串', () => {
    expect(capError(cap({ providers: [provider({ errorMessage: '' })] }))).toBe('')
    expect(capError(cap({ providers: [provider({ errorMessage: '网关 500' })] }))).toBe('网关 500')
  })

  it('capCompliance 取第一个带 compliance 的来源，没有则空串', () => {
    expect(capCompliance(cap({ providers: [provider()] }))).toBe('')
    expect(
      capCompliance(cap({ providers: [provider({ compliance: '仅供本机自用，不得再分发' })] }))
    ).toBe('仅供本机自用，不得再分发')
  })
})

describe('capFieldsText / capHistoryText', () => {
  it('字段用 / 连接，空数组占位 —', () => {
    expect(capFieldsText(cap({ fields: ['close', 'pe'] }))).toBe('close / pe')
    expect(capFieldsText(cap({ fields: [] }))).toBe('—')
  })

  it('历史深度：0 仅当日；满 365 天折算年；其余按天', () => {
    expect(capHistoryText(cap({ historyDepthDays: 0 }))).toBe('仅当日')
    expect(capHistoryText(cap({ historyDepthDays: 365 }))).toBe('约 1 年')
    expect(capHistoryText(cap({ historyDepthDays: 400 }))).toBe('约 1 年')
    expect(capHistoryText(cap({ historyDepthDays: 200 }))).toBe('200 天')
  })
})
