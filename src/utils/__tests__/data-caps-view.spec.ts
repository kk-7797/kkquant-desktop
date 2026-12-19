import { describe, expect, it } from 'vitest'
import type {
  CapabilityItem,
  CapabilityProviderCell,
  DataCapabilitiesResponse,
  DataStoreSummary
} from '@/api/modules/data-capability'
import { capabilityGroups, capabilityHint, capabilityTone, dataStoreTone } from '../data-caps-view'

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
    id: 'bar.daily',
    label: '日线',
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

function caps(overrides: Partial<DataCapabilitiesResponse> = {}): DataCapabilitiesResponse {
  return {
    ok: true,
    generatedAt: '2026-12-19T00:00:00',
    summary: { total: 3, ok: 3, degraded: 0, missing: 0, planned: 0 },
    capabilities: [cap({ providers: [provider()] })],
    providers: [],
    runs: [],
    lastProbe: null,
    probeError: '',
    ...overrides
  }
}

describe('capabilityGroups 分组', () => {
  it('按 planned 拆成可落地 / 后续规划', () => {
    const groups = capabilityGroups([cap({ id: 'a', planned: false }), cap({ id: 'b', planned: true })])
    expect(groups.ready.map((c) => c.id)).toEqual(['a'])
    expect(groups.planned.map((c) => c.id)).toEqual(['b'])
  })
})

describe('capabilityHint 探测提示', () => {
  it('无矩阵 → 空串', () => {
    expect(capabilityHint(null)).toBe('')
    expect(capabilityHint(undefined)).toBe('')
  })

  it('存在 absent → 提示先启动 kkdate', () => {
    const res = caps({ capabilities: [cap({ providers: [provider({ status: 'absent' })] })] })
    expect(capabilityHint(res)).toContain('kkdate 未启动')
  })

  it('absent 优先于 auth / unsupported', () => {
    const res = caps({
      capabilities: [
        cap({ providers: [provider({ status: 'absent' }), provider({ id: 'p2', status: 'auth' })] })
      ]
    })
    expect(capabilityHint(res)).toContain('未启动')
    expect(capabilityHint(res)).not.toContain('账号体系')
  })

  it('auth → 提示检查网关配置', () => {
    const res = caps({ capabilities: [cap({ providers: [provider({ status: 'auth' })] })] })
    expect(capabilityHint(res)).toContain('账号体系')
  })

  it('unsupported → 说明不回退 FQGate', () => {
    const res = caps({ capabilities: [cap({ providers: [provider({ status: 'unsupported' })] })] })
    expect(capabilityHint(res)).toContain('不再回退 FQGate')
  })

  it('来源状态都正常 → 空串', () => {
    expect(capabilityHint(caps())).toBe('')
  })
})

describe('capabilityTone 汇总色调', () => {
  it('无摘要 → muted', () => {
    expect(capabilityTone(undefined, null)).toBe('muted')
  })

  it('未探测且无结论 → muted', () => {
    const summary = { total: 3, ok: 0, degraded: 0, missing: 3, planned: 0 }
    expect(capabilityTone(summary, null)).toBe('muted')
  })

  it('全部可用 → ok', () => {
    const summary = { total: 3, ok: 3, degraded: 0, missing: 0, planned: 0 }
    expect(capabilityTone(summary, { id: 'r1', startedAt: '', finishedAt: '', providerId: '', total: 3, ok: 3, failed: 0 })).toBe('ok')
  })

  it('部分可用 → warn', () => {
    const summary = { total: 3, ok: 1, degraded: 0, missing: 2, planned: 0 }
    expect(capabilityTone(summary, null)).toBe('warn')
  })

  it('全失败 → error', () => {
    const summary = { total: 3, ok: 0, degraded: 0, missing: 3, planned: 0 }
    expect(capabilityTone(summary, { id: 'r1', startedAt: '', finishedAt: '', providerId: '', total: 3, ok: 0, failed: 3 })).toBe('error')
  })
})

describe('dataStoreTone 本地仓色调', () => {
  it('读取失败 → error', () => {
    expect(dataStoreTone('网络超时', undefined)).toBe('error')
  })

  it('无摘要 → muted', () => {
    expect(dataStoreTone('', undefined)).toBe('muted')
  })

  it('有缓存标的 → ok', () => {
    const summary: DataStoreSummary = { symbols: 12, bars: 320, startDate: null, endDate: null, lastIngested: null, adjust: 'qfq' }
    expect(dataStoreTone('', summary)).toBe('ok')
  })

  it('空仓 → warn', () => {
    const summary: DataStoreSummary = { symbols: 0, bars: 0, startDate: null, endDate: null, lastIngested: null, adjust: 'qfq' }
    expect(dataStoreTone('', summary)).toBe('warn')
  })
})
