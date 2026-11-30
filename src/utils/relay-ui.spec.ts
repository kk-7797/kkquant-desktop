import { describe, expect, it } from 'vitest'
import { toTimestamp, formatTime, statusTagType, boolTagType } from './relay-ui'

describe('toTimestamp 时间解析', () => {
  it('空值返回 0', () => {
    expect(toTimestamp(null)).toBe(0)
    expect(toTimestamp(undefined)).toBe(0)
    expect(toTimestamp('')).toBe(0)
  })

  it('数字秒与毫秒自动归一为秒', () => {
    expect(toTimestamp(1700000000)).toBe(1700000000)
    expect(toTimestamp(1700000000000)).toBe(1700000000)
  })

  it('兼容带空格的非 ISO 日期串（Safari/Firefox）', () => {
    const ts = toTimestamp('2026-11-30 10:00:00')
    expect(ts).toBeGreaterThan(0)
    expect(typeof ts).toBe('number')
  })

  it('ISO 字符串可解析', () => {
    expect(toTimestamp('2026-11-30T10:00:00')).toBeGreaterThan(0)
  })

  it('非法字符串返回 0', () => {
    expect(toTimestamp('not-a-date')).toBe(0)
  })
})

describe('formatTime', () => {
  it('空值显示占位 "-"', () => {
    expect(formatTime(null)).toBe('-')
    expect(formatTime('')).toBe('-')
  })

  it('有效时间返回非占位字符串', () => {
    expect(formatTime(1700000000)).not.toBe('-')
  })
})

describe('statusTagType 状态映射', () => {
  it('在线/已绑定/已应用 → success', () => {
    expect(statusTagType('ONLINE')).toBe('success')
    expect(statusTagType('bound')).toBe('success')
    expect(statusTagType('APPLIED')).toBe('success')
  })

  it('待处理/已创建 → warning', () => {
    expect(statusTagType('PENDING')).toBe('warning')
    expect(statusTagType('CREATED')).toBe('warning')
  })

  it('离线/已吊销/失败 → danger', () => {
    expect(statusTagType('OFFLINE')).toBe('danger')
    expect(statusTagType('REVOKED')).toBe('danger')
    expect(statusTagType('FAILED')).toBe('danger')
  })

  it('未知/未绑定/空 → info', () => {
    expect(statusTagType('UNBOUND')).toBe('info')
    expect(statusTagType(undefined)).toBe('info')
    expect(statusTagType('UNKNOWN')).toBe('info')
  })
})

describe('boolTagType 布尔映射', () => {
  it('true / 1 → success', () => {
    expect(boolTagType(true)).toBe('success')
    expect(boolTagType(1)).toBe('success')
  })

  it('false / 0 → danger', () => {
    expect(boolTagType(false)).toBe('danger')
    expect(boolTagType(0)).toBe('danger')
  })

  it('null / undefined / 其他 → info', () => {
    expect(boolTagType(null)).toBe('info')
    expect(boolTagType(undefined)).toBe('info')
  })
})
