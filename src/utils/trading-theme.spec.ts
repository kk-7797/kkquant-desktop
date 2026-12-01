// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import {
  TRADING_MODE_ATTR,
  applyTradingModeTheme,
  readTradingModeTheme,
} from '@/utils/tradingTheme'

describe('tradingTheme 交易模式主题属性', () => {
  afterEach(() => {
    document.documentElement.removeAttribute(TRADING_MODE_ATTR)
    document.body?.removeAttribute(TRADING_MODE_ATTR)
  })

  it('未设置属性时读取按 SIM 兜底', () => {
    expect(readTradingModeTheme()).toBe('SIM')
  })

  it('apply LIVE 同时写到 html 与 body，读取为 LIVE', () => {
    applyTradingModeTheme('LIVE')
    expect(document.documentElement.getAttribute(TRADING_MODE_ATTR)).toBe('LIVE')
    expect(document.body?.getAttribute(TRADING_MODE_ATTR)).toBe('LIVE')
    expect(readTradingModeTheme()).toBe('LIVE')
  })

  it('apply SIM 后属性与读取均为 SIM', () => {
    applyTradingModeTheme('SIM')
    expect(document.documentElement.getAttribute(TRADING_MODE_ATTR)).toBe('SIM')
    expect(document.body?.getAttribute(TRADING_MODE_ATTR)).toBe('SIM')
    expect(readTradingModeTheme()).toBe('SIM')
  })

  it('html 上非 LIVE 取值一律回退 SIM', () => {
    document.documentElement.setAttribute(TRADING_MODE_ATTR, 'OTHER')
    expect(readTradingModeTheme()).toBe('SIM')
  })
})
