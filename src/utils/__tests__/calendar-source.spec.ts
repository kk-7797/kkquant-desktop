import { describe, expect, it } from 'vitest'

import { calendarSourceLabel, calendarSyncOutcome } from '../calendar-source'

const snapshot = (patch: Record<string, unknown> = {}) => ({
  days: 242,
  firstDay: '2025-12-15',
  lastDay: '2026-12-14',
  updatedAt: '2026-12-15T12:26:27',
  source: 'index.kline:SH.000001',
  ...patch
})

describe('calendarSourceLabel', () => {
  it('没同步过时写 —，不编来源', () => {
    expect(calendarSourceLabel(null)).toBe('—')
    expect(
      calendarSourceLabel({
        snapshot: snapshot({ days: 0, firstDay: null, lastDay: null, source: null }),
        sourceKind: null
      })
    ).toBe('—')
  })

  it('反推的快照要说人话，并带上原始 source', () => {
    const label = calendarSourceLabel({ snapshot: snapshot(), sourceKind: 'index' })
    expect(label).toContain('上证指数日线反推')
    expect(label).toContain('index.kline:SH.000001')
  })

  it('网关来源标明是本地网关日历', () => {
    expect(
      calendarSourceLabel({
        snapshot: snapshot({ source: 'fqgate' }),
        sourceKind: 'gateway'
      })
    ).toContain('本地网关日历')
  })

  it('混源时列出各自天数，不假装是单源', () => {
    const label = calendarSourceLabel({
      snapshot: snapshot({
        source: 'index.kline:SH.000001',
        sources: [
          { source: 'index.kline:SH.000001', days: 200 },
          { source: 'fqgate', days: 42 }
        ]
      }),
      sourceKind: 'mixed'
    })
    expect(label).toContain('混源')
    expect(label).toContain('200 天')
    expect(label).toContain('42 天')
  })

  it('后端没给 sourceKind 时按 sources 自己推', () => {
    // 老版本接口只有 source 字段：单源照样能识别
    expect(calendarSourceLabel({ snapshot: snapshot() })).toContain('上证指数日线反推')
    const mixed = calendarSourceLabel({
      snapshot: snapshot({
        sources: [
          { source: 'fqgate', days: 3 },
          { source: 'index.kline:SH.000001', days: 5 }
        ]
      })
    })
    expect(mixed).toContain('混源')
  })
})

describe('calendarSyncOutcome', () => {
  it('反推成功也算成功，但提示里写明来源与网关那边的原因', () => {
    const out = calendarSyncOutcome({
      ok: true,
      start: '2025-12-15',
      end: '2027-02-13',
      written: 242,
      derived: true,
      priorError: '网关日历不可用（KKDateUnavailable：交易日历）',
      error: null
    })
    expect(out.tone).toBe('success')
    expect(out.text).toContain('242 天')
    expect(out.text).toContain('上证指数日线反推')
    expect(out.text).toContain('KKDateUnavailable')
  })

  it('网关日历成功时不提反推', () => {
    const out = calendarSyncOutcome({
      ok: true,
      start: '2026-01-01',
      end: '2026-01-31',
      written: 20,
      error: null
    })
    expect(out.tone).toBe('success')
    expect(out.text).not.toContain('反推')
  })

  it('顺带导出的节假日要说改了几条、判到哪天', () => {
    const out = calendarSyncOutcome({
      ok: true,
      start: '2025-12-15',
      end: '2027-02-13',
      written: 242,
      error: null,
      holidays: { ok: true, written: 11, added: 11, removed: 0, judgedUntil: '2026-12-14' }
    })
    expect(out.tone).toBe('success')
    expect(out.text).toContain('节假日文件 +11 / −0 天')
    expect(out.text).toContain('2026-12-14')
  })

  it('节假日没写成也要说原因，不静默跳过', () => {
    const out = calendarSyncOutcome({
      ok: true,
      start: '2026-01-01',
      end: '2026-01-31',
      written: 20,
      error: null,
      holidays: { ok: false, reason: '日历没覆盖整个区间，节假日文件保持不变' }
    })
    expect(out.tone).toBe('success')
    expect(out.text).toContain('节假日文件未改动')
    expect(out.text).toContain('没覆盖整个区间')
  })

  it('后端没给节假日字段时不硬编一句话', () => {
    const out = calendarSyncOutcome({
      ok: true,
      start: '2026-01-01',
      end: '2026-01-31',
      written: 20,
      error: null
    })
    expect(out.text).not.toContain('节假日文件')
  })

  it('两条来源都失败时原样给出后端原因', () => {
    const out = calendarSyncOutcome({
      ok: false,
      start: '2026-01-01',
      end: '2026-01-31',
      written: 0,
      error: '网关日历不可用（…）；指数日线也取不到（…），保持现有快照不变'
    })
    expect(out.tone).toBe('warning')
    expect(out.text).toContain('保持现有快照不变')
  })

  it('没有 sync 字段时给一句可执行的提示', () => {
    expect(calendarSyncOutcome(null).text).toContain('保持现有快照不变')
  })
})
