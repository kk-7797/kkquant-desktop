import { describe, expect, it } from 'vitest'
import {
  accountLabel,
  channelText,
  crossSymbolsOf,
  hasLiveRunning,
  liveFundsText,
  modeMeta,
  moneyText,
  roundMoney,
  safeDetail,
  statusMeta,
  strategySymbolOf,
  symbolText,
} from '../runs-view'

describe('RunsView 纯展示口径', () => {
  it('模式与状态标签', () => {
    expect(modeMeta('live')).toEqual({ label: '实盘', tag: 'danger' })
    expect(modeMeta('sim')).toEqual({ label: '模拟', tag: 'success' })
    expect(statusMeta('running')).toEqual({ label: '运行中', tag: 'success' })
    expect(statusMeta('error')).toEqual({ label: '异常', tag: 'danger' })
    expect(statusMeta('stopped')).toEqual({ label: '已停止', tag: 'info' })
  })

  it('运行额度：0/缺失显示未分配，正数保留两位小数', () => {
    expect(moneyText(0)).toBe('未分配')
    expect(moneyText(undefined)).toBe('未分配')
    expect(moneyText(100000)).toBe('100,000.00')
    expect(moneyText(0.01)).toBe('0.01')
  })

  it('实盘资金与金额取整', () => {
    expect(liveFundsText(null)).toBe('—')
    expect(liveFundsText(undefined)).toBe('—')
    expect(liveFundsText(0.01)).toBe('0.01')
    expect(roundMoney(123.456)).toBe(123.46)
    expect(roundMoney(0.005)).toBe(0.01)
  })

  it('策略自带标：assumptions.symbol 优先，其次 params.symbol / code', () => {
    expect(strategySymbolOf({ params: { assumptions: { symbol: ' 600000 ' }, symbol: '000001' } })).toBe('600000')
    expect(strategySymbolOf({ params: { code: '000300' } })).toBe('000300')
    expect(strategySymbolOf(null)).toBe('')
  })

  it('横截面标的池至少 2 只才带出', () => {
    expect(crossSymbolsOf({ data_requirements: { crossSection: true, universe: { symbols: ['600000'] } } })).toBe('')
    expect(crossSymbolsOf({ data_requirements: { crossSection: true, universe: { symbols: ['600000', '000001'] } } })).toBe('600000,000001')
    expect(crossSymbolsOf({ data_requirements: { crossSection: false, universe: { symbols: ['600000', '000001'] } } })).toBe('')
  })

  it('标的文案：空标的按来源区分自动选股/策略自带', () => {
    expect(symbolText({ symbols: ['600000', '000001'] })).toBe('600000、000001')
    expect(symbolText({ symbols: [], symbolsSource: 'auto' })).toBe('自动选股')
    expect(symbolText({ symbols: [] })).toBe('策略自带')
  })

  it('通道文案：模拟盘本地账本，实盘取通道人话标签', () => {
    expect(channelText({ mode: 'sim' })).toBe('本地模拟盘')
    expect(channelText({ mode: 'live', channel: 'fqgate' })).toBe('KKTrade 本机网关')
    expect(channelText({ mode: 'live', channel: 'unknown-x' })).toBe('unknown-x')
  })

  it('safeDetail：合法 JSON 解析成对象，非法回退空对象', () => {
    expect(safeDetail('{"a":1}')).toEqual({ a: 1 })
    expect(safeDetail('not-json')).toEqual({})
  })

  it('账户展示名：未指定占位；找到账户优先名称，缺名退回序号，找不到回退 slot', () => {
    const accounts = [
      { slot: 1, name: '主账户' },
      { slot: 2, name: '' },
    ]
    expect(accountLabel(accounts, undefined)).toBe('未指定')
    expect(accountLabel(accounts, 1)).toBe('主账户（slot 1）')
    expect(accountLabel(accounts, 2)).toBe('账户 2（slot 2）')
    expect(accountLabel(accounts, 9)).toBe('slot 9')
  })

  it('hasLiveRunning：仅实盘且运行中才挂横幅', () => {
    expect(hasLiveRunning([{ mode: 'live', status: 'running' }])).toBe(true)
    expect(hasLiveRunning([{ mode: 'sim', status: 'running' }])).toBe(false)
    expect(hasLiveRunning([{ mode: 'live', status: 'stopped' }])).toBe(false)
  })
})