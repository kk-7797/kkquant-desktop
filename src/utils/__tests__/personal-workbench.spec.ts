import { describe, expect, it } from 'vitest'
import {
  adviceCardView,
  advicePeriodText,
  adviceStatsLine,
  channelStatusText,
  clockText,
  marketStatusText,
  positionRisk,
  rejectReasonLabel,
  riskFallbackReasonText,
  riskOverviewView,
  strategyStatusText,
  trustStatusText,
} from '../personal-workbench'
import type {
  LocalAdvice,
  LocalAdviceStats,
  LocalHealth,
  LocalRiskOverview,
  LocalTrust,
} from '@/api/modules/local'

function health(partial: Partial<LocalHealth> = {}): LocalHealth {
  return {
    ok: true,
    market: { online: false, error: 'kkdate 不可达' },
    trader: { online: false, sessions: [] },
    ...partial,
  } as LocalHealth
}

describe('marketStatusText', () => {
  it('引擎未连接时明确说引擎未连接', () => {
    const r = marketStatusText(null, '本机量化引擎（quant-desk）未连接')
    expect(r.label).toBe('本机引擎未连接')
    expect(r.tone).toBe('error')
    expect(r.tip).toContain('quant-desk')
  })

  it('冷启动宽限期内说"启动中"，不给故障结论', () => {
    const r = marketStatusText(null, 'ECONNREFUSED', true)
    expect(r.label).toBe('引擎启动中…')
    expect(r.tone).toBe('warn')
    expect(r.tip).toContain('10–30 秒')
  })

  it('在线模式引擎未常驻时算「待启动」，不报红色故障', () => {
    const r = marketStatusText(null, 'Failed to fetch', false, true)
    expect(r.label).toBe('本机引擎待启动')
    expect(r.tone).toBe('muted')
    expect(r.tip).toContain('按需启动')
    // 不能把原始网络错误原文甩给用户
    expect(r.tip).not.toContain('Failed to fetch')
  })

  it('在线模式「待启动」优先于冷启动宽限文案（避免常驻引擎缺失被当成启动中）', () => {
    const r = marketStatusText(null, '', true, true)
    expect(r.label).toBe('本机引擎待启动')
    expect(r.tone).toBe('muted')
  })

  it('行情不可用时只说"不可用"，不出现任何数字', () => {
    const r = marketStatusText(health())
    expect(r.label).toBe('行情不可用')
    expect(r.tip).toContain('kkdate')
    expect(r.label).not.toMatch(/\d/)
    expect(r.tip).not.toMatch(/\d/)
  })

  it('行情可用时给 ok', () => {
    const r = marketStatusText(health({ market: { online: true } }))
    expect(r.label).toBe('行情可用')
    expect(r.tone).toBe('ok')
  })
})

describe('channelStatusText', () => {
  it('无受控端时说明下单会被拒绝', () => {
    const r = channelStatusText(health())
    expect(r.label).toBe('KKTrade 未就绪')
    expect(r.tip).toContain('下单会被拒绝')
  })

  it('kktrade 通道与账户就绪时显示已连接', () => {
    const r = channelStatusText(health({ trader: { online: true, channel_healthy: true, account_ready: true } }))
    expect(r.label).toContain('已连接')
    expect(r.tone).toBe('ok')
  })
})

describe('trustStatusText', () => {
  const base: LocalTrust = {
    current_level: 'L2',
    target_level: 'L3',
    dry_run: true,
    days_elapsed: 0,
    days_needed: 14,
    win_rate: 0,
    win_rate_needed: 55,
    samples: 3,
    samples_needed: 20,
    incidents: 0,
    can_upgrade: false,
    blockers: ['运行时长 0 天，需 ≥ 14 天', '样本 3 条，需 ≥ 20 条'],
  }

  it('未满足升级时把缺口原样带到 tip', () => {
    const r = trustStatusText(base)
    expect(r.label).toBe('L2 → L3')
    expect(r.tip).toContain('需 ≥ 14 天')
    expect(r.tone).toBe('muted')
  })

  it('满足时给 ok', () => {
    const r = trustStatusText({ ...base, can_upgrade: true })
    expect(r.tone).toBe('ok')
  })
})

describe('adviceStatsLine', () => {
  const stats: LocalAdviceStats = {
    period: '7d',
    total: 0,
    accepted: 0,
    rejected: 0,
    executed: 0,
    expired: 0,
    settled: 0,
    win_rate: 0,
    avg_pnl_pct: 0,
    accept_rate: 0,
  }

  it('没有建议时不说"胜率 0%"', () => {
    expect(adviceStatsLine(stats)).toBe('近 7 天还没有建议记录')
  })

  it('统计口径写在文案里，不与台账「全部日期」混淆', () => {
    expect(advicePeriodText('7d')).toBe('近 7 天')
    expect(advicePeriodText('30d')).toBe('近 30 天')
    expect(advicePeriodText('all')).toBe('全部日期')
    expect(advicePeriodText('')).toBe('最近一段时间')
    const line = adviceStatsLine({ ...stats, total: 3, accepted: 1, accept_rate: 33.3 })
    expect(line.startsWith('近 7 天 3 条建议')).toBe(true)
    expect(adviceStatsLine({ ...stats, period: 'all', total: 12 })).toContain('全部日期 12 条建议')
  })

  it('有建议但无结算样本时明确说明，而不是给 0%', () => {
    const line = adviceStatsLine({ ...stats, total: 4, accepted: 2, accept_rate: 50 })
    expect(line).toContain('尚无结算样本')
    expect(line).not.toContain('胜率')
  })

  it('有结算样本时给出胜率与样本数', () => {
    const line = adviceStatsLine({ ...stats, total: 5, settled: 3, win_rate: 66.67 })
    expect(line).toContain('胜率 66.7%')
    expect(line).toContain('3 条已结算')
  })
})

describe('adviceCardView', () => {
  it('买卖方向与数量一眼可见', () => {
    const advice = {
      id: 'adv-1',
      symbol: '600519',
      side: 'buy',
      qty: 100,
      thesis: '突破新高',
      confidence: 'high',
      created_at: '2026-11-09T09:31:05',
    } as LocalAdvice
    const v = adviceCardView(advice)
    expect(v.title).toBe('买入 600519 100 股')
    expect(v.confidence).toBe('高置信')
    expect(v.time).toBe('11-09 09:31')
  })

  it('理由为空时明确提示追问，而不是显示空白', () => {
    const v = adviceCardView({ id: 'a', symbol: '000001', side: 'sell', qty: 10, thesis: '  ' } as LocalAdvice)
    expect(v.thesis).toContain('没有写明理由')
  })
})

describe('positionRisk', () => {
  it('券商持仓有市值字段时按市值算集中度', () => {
    const r = positionRisk(
      { ok: true, data: { positions: [
        { symbol: '600519', qty: 100, market_value: 170000 },
        { symbol: '000001', qty: 100, market_value: 30000 },
      ] } },
      null
    )
    expect(r.source).toBe('live')
    expect(r.count).toBe(2)
    expect(r.maxWeightPct).toBe(85)
    expect(r.note).toContain('市值')
  })

  it('只有价格+数量时也能算，并标明口径', () => {
    const r = positionRisk(
      { ok: true, data: [{ symbol: '600519', qty: 10, price: 1700 }, { symbol: '000001', qty: 10, price: 30 }] },
      null
    )
    expect(r.maxWeightPct).toBe(98.3)
  })

  it('读到持仓但缺市值/价格时不给数字', () => {
    const r = positionRisk({ ok: true, data: { positions: [{ symbol: '600519' }] } }, null)
    expect(r.maxWeightPct).toBeNull()
    expect(r.note).toContain('无法计算')
  })

  it('券商无持仓时回落到模拟盘并标注成本价', () => {
    const r = positionRisk({ ok: true, data: { positions: [] } }, {
      initial_cash: 100000,
      cash: 90000,
      positions: { '600519': { qty: 10, avg_cost: 1700, available: 10 } },
      trades: 1,
      trading_days: 1,
      started_at: '2026-11-09T09:00:00',
    })
    expect(r.source).toBe('paper')
    expect(r.note).toContain('成本价')
  })

  it('两边都没有持仓时不用 0% 冒充风险', () => {
    const r = positionRisk({ ok: false, data: null }, null, '券商未连接')
    expect(r.source).toBe('none')
    expect(r.maxWeightPct).toBeNull()
    expect(r.note).toBe('券商未连接')
  })
})

/** W1-4：服务端算好的三项指标，前端只负责文字与口径 */
function overview(partial: Partial<LocalRiskOverview> = {}): LocalRiskOverview {
  return {
    as_of: '2026-11-09T22:44:50',
    source: 'paper',
    position_count: 2,
    concentration: {
      max_symbol: '600519',
      max_weight_pct: 93.15,
      basis: 'cost',
      basis_note: '缺少部分现价，按成本价占比计算（非实时市值）',
      top: [],
    },
    today_pnl: { value: null, pct: null, covered: 0, total: 2, reason: '行情不可用，无法计算今日盈亏' },
    daily_quota: {
      dry_run: true,
      cap: null,
      used: 0,
      remaining: null,
      used_pct: null,
      orders: 0,
      note: '未配置日内上限（QD_RISK_DAILY_CAP 为空）',
    },
    quotes: { online: false, error: 'kkdate 不可达' },
    ...partial,
  }
}

describe('riskOverviewView', () => {
  it('行情不可用时今日盈亏显示"不可用"，且不出现任何金额数字', () => {
    const v = riskOverviewView(overview())!
    const pnl = v.metrics.find((m) => m.label === '今日盈亏')!
    expect(pnl.value).toBe('不可用')
    expect(pnl.tone).toBe('muted')
    expect(pnl.value).not.toMatch(/\d/)
    expect(pnl.hint).toContain('行情不可用')
  })

  it('集中度带口径说明，成本价口径必须点名', () => {
    const v = riskOverviewView(overview())!
    const conc = v.metrics.find((m) => m.label === '集中度（最大单只）')!
    expect(conc.value).toBe('93.2%')
    expect(conc.hint).toContain('成本价')
    expect(conc.hint).toContain('600519')
  })

  it('集中度超过 50% 标 warn', () => {
    const v = riskOverviewView(overview())!
    expect(v.metrics[0].tone).toBe('warn')
  })

  it('日内额度未配置时不显示 0%', () => {
    const v = riskOverviewView(overview())!
    const quota = v.metrics.find((m) => m.label === '日内额度')!
    expect(quota.value).toBe('未配置')
    expect(quota.value).not.toContain('0%')
    expect(quota.hint).toContain('未配置日内上限')
  })

  it('有今日盈亏时给带符号金额与百分比', () => {
    const v = riskOverviewView(overview({
      today_pnl: { value: -1250.5, pct: -0.72, covered: 2, total: 2, reason: null },
    }))!
    const pnl = v.metrics.find((m) => m.label === '今日盈亏')!
    expect(pnl.value).toContain('-1,250.50')
    expect(pnl.value).toContain('-0.7%')
  })

  it('收益色按 A 股口径：亏绿（down）、赚红（up），亏损不落成 error', () => {
    const negative = riskOverviewView(overview({
      today_pnl: { value: -460, pct: -0.54, covered: 1, total: 1, reason: null },
    }))!.metrics.find((m) => m.label === '今日盈亏')!
    expect(negative.tone).toBe('down')

    const positive = riskOverviewView(overview({
      today_pnl: { value: 460, pct: 0.54, covered: 1, total: 1, reason: null },
    }))!.metrics.find((m) => m.label === '今日盈亏')!
    expect(positive.tone).toBe('up')

    const flat = riskOverviewView(overview({
      today_pnl: { value: 0, pct: 0, covered: 1, total: 1, reason: null },
    }))!.metrics.find((m) => m.label === '今日盈亏')!
    expect(flat.tone).toBe('flat')
  })

  it('大额用"万"压缩但保留符号', () => {
    const v = riskOverviewView(overview({
      today_pnl: { value: 12345.6, pct: 1.2, covered: 2, total: 2, reason: null },
    }))!
    expect(v.metrics.find((m) => m.label === '今日盈亏')!.value).toContain('+1.23 万')
  })

  it('实盘不可用回落模拟盘时，note 必须说明原因', () => {
    const v = riskOverviewView(overview({ live_error: '没有在线的 guling-trader 受控端' }))!
    expect(v.note).toContain('模拟盘')
    expect(v.note).toContain('没有在线的 guling-trader 受控端')
  })
})

describe('riskFallbackReasonText 口径不一致回退说明', () => {
  it('实盘缺券商快照：带 live_error，缺省给未返回持仓', () => {
    expect(riskFallbackReasonText('none', true, '没有在线的 guling-trader 受控端'))
      .toBe('券商快照不可用（没有在线的 guling-trader 受控端），实盘风险指标不可用')
    expect(riskFallbackReasonText('none', true))
      .toBe('券商快照不可用（券商未返回持仓），实盘风险指标不可用')
  })

  it('实盘拿到模拟口径：标注服务端返回模拟盘口径', () => {
    expect(riskFallbackReasonText('paper', true))
      .toBe('券商快照不可用（服务端返回模拟盘口径），实盘风险指标不可用')
  })

  it('模拟盘拿到其他口径：说明服务端返回的口径', () => {
    expect(riskFallbackReasonText('live', false))
      .toBe('当前只展示模拟盘，但服务端返回 live 口径，模拟风险指标不可用')
  })
})

describe('rejectReasonLabel', () => {
  it('三种用户原因给人话', () => {
    expect(rejectReasonLabel('too_expensive')).toBe('太贵')
    expect(rejectReasonLabel('disagree_logic')).toBe('不同意逻辑')
    expect(rejectReasonLabel('already_bought')).toBe('已自己买')
    expect(rejectReasonLabel('qty_adjusted')).toBe('改量作废')
  })

  it('老数据没有原因时明说未记录，不装成有', () => {
    expect(rejectReasonLabel(null)).toBe('未记录原因')
    expect(rejectReasonLabel(undefined)).toBe('未记录原因')
  })

  it('未知码原样透出，便于发现后端新增原因未同步', () => {
    expect(rejectReasonLabel('mystery')).toBe('mystery')
  })
})

describe('misc', () => {
  it('策略状态人话化，未知状态原样返回', () => {
    expect(strategyStatusText('simulating').text).toBe('模拟中')
    expect(strategyStatusText('weird').text).toBe('weird')
  })

  it('时钟固定两位', () => {
    expect(clockText(new Date(2026, 10, 9, 8, 5, 3))).toBe('08:05:03')
  })
})

