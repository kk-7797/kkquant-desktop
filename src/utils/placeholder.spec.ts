import { describe, expect, it } from 'vitest'
import {
  PLACEHOLDER,
  engineStateText,
  marketPriceOrUnavailable,
  metricOrPlaceholder,
  resolvePlaceholderText,
  settlementOrPending
} from '@/utils/placeholder'

describe('指标占位', () => {
  it('null / undefined / NaN 显示「判不了」', () => {
    expect(metricOrPlaceholder(null)).toBe('—')
    expect(metricOrPlaceholder(undefined)).toBe('—')
    expect(metricOrPlaceholder(NaN)).toBe('—')
  })

  it('真实 0 不得被替换成占位语', () => {
    expect(metricOrPlaceholder(0)).toBe('0')
    expect(metricOrPlaceholder(0, (v) => `${v.toFixed(2)}%`)).toBe('0.00%')
  })

  it('可传入格式化函数', () => {
    expect(metricOrPlaceholder(1.234, (v) => v.toFixed(2))).toBe('1.23')
  })
})

describe('结算占位', () => {
  it('空值与 pending 都显示「待结算」', () => {
    expect(settlementOrPending(null)).toBe(PLACEHOLDER.pending)
    expect(settlementOrPending(undefined)).toBe(PLACEHOLDER.pending)
    expect(settlementOrPending('')).toBe(PLACEHOLDER.pending)
    expect(settlementOrPending('pending')).toBe(PLACEHOLDER.pending)
    expect(settlementOrPending('待结算')).toBe(PLACEHOLDER.pending)
  })

  it('已结算状态原样返回', () => {
    expect(settlementOrPending('settled')).toBe('settled')
    expect(settlementOrPending('已结算')).toBe('已结算')
  })
})

describe('行情价格占位', () => {
  it('行情不在线时任何价格都不返回', () => {
    expect(marketPriceOrUnavailable(false, 12.34)).toBe(PLACEHOLDER.unavailable)
    expect(marketPriceOrUnavailable(false, 0)).toBe(PLACEHOLDER.unavailable)
  })

  it('在线但无报价显示 --', () => {
    expect(marketPriceOrUnavailable(true, null)).toBe(PLACEHOLDER.missing)
    expect(marketPriceOrUnavailable(true, 12.34)).toBe('12.34')
  })
})

describe('引擎状态文案', () => {
  it('冷启动优先显示启动中', () => {
    expect(engineStateText({ warming: true })).toBe(PLACEHOLDER.starting)
  })

  it('引擎在线显示已连接，检测中显示连接中', () => {
    expect(engineStateText({ online: true })).toBe('已连接')
    expect(engineStateText({ detecting: true })).toBe(PLACEHOLDER.connecting)
    expect(engineStateText({})).toBe('未连接')
  })
})

describe('占位语文案', () => {
  it('白话占位语与短形态区分', () => {
    expect(PLACEHOLDER.unknown).toBe('判不了')
    expect(resolvePlaceholderText(null, 'unknown')).toBe('判不了')
    expect(resolvePlaceholderText(null, 'metric')).toBe('—')
  })
})

describe('组件解析', () => {
  it('缺值按 kind 渲染，0 正常渲染', () => {
    expect(resolvePlaceholderText(null, 'metric')).toBe(PLACEHOLDER.metric)
    expect(resolvePlaceholderText(undefined, 'pending')).toBe(PLACEHOLDER.pending)
    expect(resolvePlaceholderText(0, 'metric', '%')).toBe('0%')
    expect(resolvePlaceholderText('12.5', 'missing', ' 元')).toBe('12.5 元')
  })
})