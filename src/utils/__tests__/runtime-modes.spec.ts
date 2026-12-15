import { describe, expect, it } from 'vitest'
import { deliveryBadge, deliveryModes, deliverySummary, deliveryText } from '../runtime-modes'

describe('deliveryModes', () => {
  it('按三档归一化顺序输出', () => {
    expect(deliveryModes({ runtimeModes: ['live', 'backtest', 'sim'] })).toEqual([
      'backtest',
      'sim',
      'live',
    ])
  })

  it('板块成分只在模拟/实盘投递', () => {
    expect(deliveryModes({ runtimeModes: ['sim', 'live'] })).toEqual(['sim', 'live'])
  })

  it('老载荷只有布尔值时按全投递/全不投递解释', () => {
    expect(deliveryModes({ runtimeDelivered: true })).toEqual(['backtest', 'sim', 'live'])
    expect(deliveryModes({ runtimeDelivered: false })).toEqual([])
    expect(deliveryModes({})).toEqual(['backtest', 'sim', 'live'])
  })

  it('空数组就是没投递，不退化成全投递', () => {
    expect(deliveryModes({ runtimeModes: [] })).toEqual([])
  })
})

describe('deliveryBadge', () => {
  it('全模式可用时不显示徽标', () => {
    expect(deliveryBadge({ runtimeModes: ['backtest', 'sim', 'live'] })).toBeNull()
  })

  it('只投模拟/实盘时提示回测不可用', () => {
    expect(deliveryBadge({ runtimeModes: ['sim', 'live'] })?.text).toBe('仅模拟实盘可用')
  })

  it('完全未投递时提示未投递', () => {
    expect(deliveryBadge({ runtimeModes: [] })?.text).toBe('运行时未投递')
  })
})

describe('deliveryText', () => {
  it('全模式写成回测 + 模拟/实盘', () => {
    expect(deliveryText({ runtimeModes: ['backtest', 'sim', 'live'] })).toBe('回测 + 模拟/实盘')
  })

  it('只有回测时不带多余后缀', () => {
    expect(deliveryText({ runtimeModes: ['backtest'] })).toBe('回测')
  })

  it('只有模拟/实盘时说明回测会被拦', () => {
    expect(deliveryText({ runtimeModes: ['sim', 'live'] })).toBe(
      '仅模拟/实盘：回测声明会被门禁拦下',
    )
  })

  it('未投递时说明不能声明为必需', () => {
    expect(deliveryText({ runtimeModes: [] })).toBe('未投递：策略不能声明为必需')
  })
})

describe('deliverySummary', () => {
  it('汇总成单行', () => {
    expect(deliverySummary({ runtimeModes: ['sim', 'live'] })).toBe('模拟 / 实盘')
    expect(deliverySummary({ runtimeModes: [] })).toBe('无')
  })
})
