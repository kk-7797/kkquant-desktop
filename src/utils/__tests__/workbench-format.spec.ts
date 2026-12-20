import { describe, expect, it } from 'vitest'
import {
  fmtMoney,
  signClass,
  shortTime,
  snapshotTimeLabel,
  runPhaseText,
  strAt,
  numAt,
  numOrNull,
} from '../workbench-format'

describe('fmtMoney 金额展示口径', () => {
  it('有限数按千分位 + 两位小数展示，前缀 ¥', () => {
    expect(fmtMoney(1234.5)).toBe('¥ 1,234.50')
    expect(fmtMoney(0)).toBe('¥ 0.00')
  })

  it('null / undefined / NaN / Infinity 一律占位 —，不补 0', () => {
    for (const v of [null, undefined, NaN, Infinity, -Infinity]) {
      expect(fmtMoney(v)).toBe('—')
    }
  })
})

describe('signClass 方向类', () => {
  it('正 up / 负 down / 0 flat', () => {
    expect(signClass(12)).toBe('up')
    expect(signClass(-3.4)).toBe('down')
    expect(signClass(0)).toBe('flat')
  })

  it('缺值与非有限数 → muted', () => {
    for (const v of [null, undefined, NaN, Infinity]) {
      expect(signClass(v)).toBe('muted')
    }
  })
})

describe('shortTime 抽取时分', () => {
  it('空值 → —', () => {
    expect(shortTime(null)).toBe('—')
    expect(shortTime(undefined)).toBe('—')
    expect(shortTime('')).toBe('—')
  })

  it('带 T 的 ISO 抽 HH:mm；纯 HH:mm 原样返回', () => {
    expect(shortTime('2026-12-19T14:32:05')).toBe('14:32')
    expect(shortTime('14:32')).toBe('14:32')
  })

  it('匹配不到时分则返回原始串', () => {
    expect(shortTime('昨天')).toBe('昨天')
  })
})

describe('snapshotTimeLabel 快照时间标签', () => {
  it('空值 → —', () => {
    expect(snapshotTimeLabel(null)).toBe('—')
    expect(snapshotTimeLabel(undefined)).toBe('—')
    expect(snapshotTimeLabel('')).toBe('—')
  })

  it('可解析时间返回 HH:mm（本地时区）', () => {
    const out = snapshotTimeLabel('2026-12-20T14:32:05Z')
    expect(out).toMatch(/^\d{2}:\d{2}$/)
  })

  it('坏串解析失败原样返回，不输出 Invalid Date', () => {
    expect(snapshotTimeLabel('昨天')).toBe('昨天')
  })
})

describe('runPhaseText 运行阶段文案', () => {
  it('waiting_open 优先判等开盘', () => {
    expect(runPhaseText({ phase: 'waiting_open', status: 'running' })).toBe('等开盘')
  })

  it('按 status 映射运行中 / 异常 / 已停止', () => {
    expect(runPhaseText({ phase: 'trading', status: 'running' })).toBe('运行中')
    expect(runPhaseText({ phase: 'trading', status: 'error' })).toBe('异常')
    expect(runPhaseText({ phase: 'stopped', status: 'stopped' })).toBe('已停止')
  })
})

describe('strAt 多键取字符串', () => {
  it('按候选键取首个非空字符串，跳过空串与纯空白', () => {
    expect(strAt({ code: '', stockCode: '600519' }, 'symbol', 'code', 'stockCode')).toBe('600519')
  })

  it('全部为空 → 空串', () => {
    expect(strAt({ a: null, b: undefined }, 'a', 'b')).toBe('')
  })
})

describe('numAt 多键取有限数', () => {
  it('取首个有限数，跳过 NaN 字符串', () => {
    expect(numAt({ qty: 'x', quantity: '10' }, 'qty', 'quantity')).toBe(10)
  })

  it('都取不到 → null', () => {
    expect(numAt({ a: 'x' }, 'a', 'b')).toBeNull()
  })
})

describe('numOrNull 未知值转有限数', () => {
  it('数字原样返回，数字字符串转换', () => {
    expect(numOrNull(8)).toBe(8)
    expect(numOrNull('8.5')).toBe(8.5)
  })

  it('非有限 / 空值 → null', () => {
    expect(numOrNull('x')).toBeNull()
    expect(numOrNull(null)).toBeNull()
    expect(numOrNull(undefined)).toBeNull()
    expect(numOrNull(NaN)).toBeNull()
  })
})
