import { describe, expect, it } from 'vitest'
import { GLOSSARY, getTerm } from '@/data/glossary'

/** 生命周期关键术语：简易视图必须能解释清楚 */
const LIFECYCLE_TERMS = [
  'backtest',
  'max_drawdown',
  'sharpe',
  'win_rate',
  'paper_trading',
  'live_trading',
  'trade_signal',
  'order',
  'fill',
  'risk_gate',
  'force_close',
  'pending_settlement',
  'fail_closed'
]

describe('术语气泡词典', () => {
  it('生命周期关键术语全部有白话解释', () => {
    for (const key of LIFECYCLE_TERMS) {
      const term = getTerm(key)
      expect(term, `缺少术语：${key}`).toBeTruthy()
      expect(term?.label.trim().length).toBeGreaterThan(0)
      expect(term?.definition.trim().length).toBeGreaterThan(6)
    }
  })

  it('不残留占位文案', () => {
    for (const [key, term] of Object.entries(GLOSSARY)) {
      expect(term.definition, `术语 ${key} 仍是占位`).not.toMatch(/TODO|待补充|xxx/i)
    }
  })

  it('既有术语口径未被改窄', () => {
    expect(GLOSSARY.max_drawdown.definition).toContain('跌幅')
    expect(GLOSSARY.sharpe.definition).toContain('波动')
    expect(GLOSSARY.win_rate.definition).toContain('比例')
  })
})