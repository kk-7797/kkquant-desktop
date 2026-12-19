import { describe, expect, it } from 'vitest'
import type { DataQualityEvent } from '@/api/modules/data-capability'
import { qualityText, qualityEventText, gapReasonText } from '../data-quality-text'

function event(kind: string, detail: Record<string, unknown> = {}): DataQualityEvent {
  return {
    id: 'e1',
    capability: 'fundamental.report',
    source: 'gateway',
    symbol: '600000',
    asOf: '',
    kind,
    detail,
    createdAt: ''
  }
}

describe('qualityText 事件类型文案', () => {
  it('登记类型翻成中文', () => {
    expect(qualityText('degraded')).toBe('降级使用本地缓存')
    expect(qualityText('inconsistent')).toBe('本地与网关抽样不一致')
    expect(qualityText('gap')).toBe('区间交易日缺失')
    expect(qualityText('sync_failed')).toBe('预暖失败')
    expect(qualityText('history_shortfall')).toBe('缓存覆盖不足')
  })

  it('未登记类型原样回传，不伪装成已知问题', () => {
    expect(qualityText('unknown_kind')).toBe('unknown_kind')
  })
})

describe('qualityEventText 事件文案', () => {
  it('非 gap 事件直接给类型文案', () => {
    expect(qualityEventText(event('degraded'))).toBe('降级使用本地缓存')
  })

  it('gap 且 missing>0 时带上缺 N 个交易日', () => {
    expect(qualityEventText(event('gap', { missing: 3 }))).toBe('区间交易日缺失 · 缺 3 个交易日')
  })

  it('gap 但 missing 为 0 / 缺失时只给类型文案', () => {
    expect(qualityEventText(event('gap', { missing: 0 }))).toBe('区间交易日缺失')
    expect(qualityEventText(event('gap'))).toBe('区间交易日缺失')
  })
})

describe('gapReasonText 缺口原因归一', () => {
  it('三类已知前缀翻成中文', () => {
    expect(gapReasonText('calendar_gap:missing=3')).toBe('交易日历缺口')
    expect(gapReasonText('history_shortfall')).toBe('缓存历史不足')
    expect(gapReasonText('gateway_unavailable')).toBe('网关不可用')
  })

  it('未知原因原样回传，空串兜底覆盖缺口', () => {
    expect(gapReasonText('other:reason')).toBe('other:reason')
    expect(gapReasonText('')).toBe('覆盖缺口')
  })
})
