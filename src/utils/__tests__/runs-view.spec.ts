import { describe, expect, it } from 'vitest'
import {
  accountLabel,
  channelText,
  crossSymbolsOf,
  eventTagOf,
  eventText,
  hasLiveRunning,
  isCrossSectionOf,
  liveFundsText,
  modeMeta,
  moneyText,
  roundMoney,
  runPhaseText,
  safeDetail,
  statusMeta,
  strategyDataNoteText,
  strategySymbolOf,
  symbolText,
  visibleRunsOf,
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
    expect(channelText({ mode: 'live', channel: 'kktrade' })).toBe('KKTrade 本机网关')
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

  it('visibleRunsOf：空过滤全部，sim/live 按 mode 精确匹配', () => {
    const rows = [{ mode: 'live' }, { mode: 'sim' }, { mode: 'sim' }]
    expect(visibleRunsOf(rows, '')).toHaveLength(3)
    expect(visibleRunsOf(rows, 'live')).toEqual([{ mode: 'live' }])
    expect(visibleRunsOf(rows, 'sim')).toEqual([{ mode: 'sim' }, { mode: 'sim' }])
  })

  it('事件标签色：已知类型查表，未知回退 info', () => {
    expect(eventTagOf('signal')).toBe('success')
    expect(eventTagOf('error')).toBe('danger')
    expect(eventTagOf('order')).toBe('warning')
    expect(eventTagOf('info')).toBe('info')
    expect(eventTagOf('unknown')).toBe('info')
  })

  it('事件文案：信号/错误/启动/选股/停止/跳过/默认分支', () => {
    expect(
      eventText(
        { kind: 'signal', side: 'buy', qty: 100, price: 12.34, detail: '{"signalDate":"2026-12-19"}' },
        { mode: 'sim' }
      )
    ).toBe('买入 100 股 @ 12.34（信号日 2026-12-19）')
    expect(
      eventText({ kind: 'error', side: '', qty: 0, price: 0, detail: '{"reason":"通道未就绪"}' }, {})
    ).toBe('通道未就绪')
    expect(eventText({ kind: 'error', side: '', qty: 0, price: 0, detail: 'bad' }, {})).toBe('bad')
    expect(eventText({ kind: 'error', side: '', qty: 0, price: 0, detail: '' }, {})).toBe('未知错误')
    expect(
      eventText(
        { kind: 'info', side: '', qty: 0, price: 0, detail: '{"event":"started","mode":"sim","symbolsSource":"auto"}' },
        { mode: 'sim' }
      )
    ).toBe('运行启动（模拟 · 本地模拟盘 · 自动选股）')
    expect(
      eventText(
        { kind: 'info', side: '', qty: 0, price: 0, detail: '{"event":"auto_universe","selected":["600000","000001"]}' },
        {}
      )
    ).toBe('自动选股完成：选中 2 只')
    expect(
      eventText({ kind: 'info', side: '', qty: 0, price: 0, detail: '{"event":"stopped"}' }, {})
    ).toBe('运行停止')
    expect(
      eventText(
        { kind: 'info', side: '', qty: 0, price: 0, detail: '{"event":"tick_skipped","items":[{"symbol":"600000","reason":"停牌"}]}' },
        {}
      )
    ).toBe('本次跳过（600000）：停牌')
    expect(eventText({ kind: 'info', side: '', qty: 0, price: 0, detail: 'hello' }, {})).toBe('hello')
  })

  it('运行情况文本：等待开盘/盯盘前缀、tick 次数与最近时间、停止回退', () => {
    expect(
      runPhaseText({ status: 'running', phase: 'waiting_open', nextOpenAt: '2026-12-21 09:30:00', tickCount: 3, lastTickAt: '' })
    ).toBe('等待开盘 09:30 · 已执行 3 次 tick')
    expect(
      runPhaseText({ status: 'running', phase: 'trading', tickCount: 5, lastTickAt: '2026-12-20 14:30:01' })
    ).toBe('盯盘中 · 已执行 5 次 tick · 最近 14:30:01')
    expect(
      runPhaseText({ status: 'running', phase: 'waiting_open', nextOpenAt: '', tickCount: 0 })
    ).toBe('等待开盘 09:30 · 已执行 0 次 tick')
    expect(runPhaseText({ status: 'stopped', stoppedAt: '2026-12-20 15:00:00' })).toBe('停止于 2026-12-20 15:00:00')
    expect(runPhaseText({ status: 'stopped' })).toBe('停止于 —')
  })

  it('横截面判断：crossSection 为真，缺失/假值回退 false', () => {
    expect(isCrossSectionOf({ crossSection: true })).toBe(true)
    expect(isCrossSectionOf({ crossSection: false })).toBe(false)
    expect(isCrossSectionOf(null)).toBe(false)
    expect(isCrossSectionOf(undefined)).toBe(false)
  })

  it('数据契约摘要：必需/可选/推断与历史根数拼接，无需求回退空串', () => {
    expect(strategyDataNoteText({ required: ['bar.daily'] })).toBe('数据需求：日线')
    expect(strategyDataNoteText({ required: ['bar.daily'], optional: ['bar.minute'] })).toBe(
      '数据需求：日线；可选：分钟线'
    )
    expect(
      strategyDataNoteText({ required: ['bar.daily'], inferred: true, historyBars: 30 })
    ).toBe('数据需求：日线（按存量策略推断 · 至少 30 根日线）')
    expect(strategyDataNoteText({})).toBe('')
    expect(strategyDataNoteText(null)).toBe('')
    expect(strategyDataNoteText(undefined)).toBe('')
    expect(strategyDataNoteText({ required: 'nope', optional: 123 })).toBe('')
  })
})