/**
 * 数据能力行的动作判定：先钉住 2026-12-14 那次踩坑——公共源 absent 被通用分支
 * 抢成了「一键启动行情软件」，点下去什么也不会发生。
 */
import { describe, expect, it } from 'vitest'
import type { CapabilityItem, CapabilityStatus } from '@/api/modules/data-capability'
import {
  CAP_ACTION_LABELS,
  PUBLIC_RESEARCH_PROVIDER,
  capDetailText,
  resolveCapAction
} from '@/utils/capability-action'

function cap(
  id: string,
  status: CapabilityStatus,
  overrides: Partial<CapabilityItem> = {}
): CapabilityItem {
  return {
    id,
    label: id,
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
    status,
    statusLabel: status,
    providers: [],
    ...overrides
  }
}

function publicCap(
  status: CapabilityStatus,
  overrides: Partial<CapabilityItem> = {}
): CapabilityItem {
  return cap('fundamental.report', status, {
    providers: [
      {
        id: PUBLIC_RESEARCH_PROVIDER,
        label: '公共研究源',
        status,
        statusLabel: status,
        stale: false,
        lastProbeAt: null,
        lastOkAt: null,
        latencyMs: null,
        errorClass: '',
        errorMessage: ''
      }
    ],
    ...overrides
  })
}

describe('resolveCapAction：公共研究源', () => {
  it('关着 → 开启', () => {
    expect(resolveCapAction(publicCap('unconfigured'))).toBe('enable_public_research')
  })

  it.each(['absent', 'timeout', 'error', 'degraded'] as CapabilityStatus[])(
    '%s → 重新探测，而不是启动行情软件',
    (status) => {
      expect(resolveCapAction(publicCap(status))).toBe('reprobe_public_research')
    }
  )

  it('已经取到数 → 不给按钮', () => {
    expect(resolveCapAction(publicCap('ok'))).toBeNull()
    expect(resolveCapAction(publicCap('empty'))).toBeNull()
  })

  it('开启/重探都指向公共源，跟行情网关无关', () => {
    expect(CAP_ACTION_LABELS.enable_public_research).toBe('开启公共研究源')
    expect(CAP_ACTION_LABELS.reprobe_public_research).toBe('重新探测')
  })
})

describe('resolveCapAction：通用分支', () => {
  it('规划中的能力一律不给动作', () => {
    expect(resolveCapAction(cap('sector.member', 'planned', { planned: true }))).toBeNull()
  })

  it('非公共源的 absent → 一键启动行情软件', () => {
    expect(resolveCapAction(cap('quote.snapshot', 'absent'))).toBe('start_market')
  })

  it('auth → 检查配置', () => {
    expect(resolveCapAction(cap('tick.trade', 'auth'))).toBe('check_config')
  })

  it.each([
    ['limit.pool', 'derive_limit_pool'],
    ['profile.security', 'derive_profile'],
    ['adj.factor', 'derive_adj_factor']
  ] as const)('empty + %s → %s', (id, expected) => {
    expect(resolveCapAction(cap(id, 'empty'))).toBe(expected)
  })

  it('empty 的其他能力不给派生动作', () => {
    expect(resolveCapAction(cap('bar.daily', 'empty'))).toBeNull()
  })

  it('unsupported 且可导入 → 导入文件', () => {
    expect(resolveCapAction(cap('sector.member', 'unsupported'))).toBe('import_file')
  })

  it('unsupported 但不可导入 → 不给动作', () => {
    expect(resolveCapAction(cap('l2.order', 'unsupported'))).toBeNull()
  })
})

describe('capDetailText', () => {
  it('取第一个带 detail 的来源说明', () => {
    const item = publicCap('unconfigured', {
      providers: [
        { ...publicCap('unconfigured').providers[0], detail: '' },
        { ...publicCap('unconfigured').providers[0], id: 'file_import', detail: '去 设置 打开' }
      ]
    })
    expect(capDetailText(item)).toBe('去 设置 打开')
  })

  it('没有 detail 时给空串，模板不会渲染空行', () => {
    expect(capDetailText(cap('bar.daily', 'ok'))).toBe('')
  })
})
