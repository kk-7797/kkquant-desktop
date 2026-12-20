/**
 * 工作台首屏「资金概览」纯派生逻辑（B3-4-2a 从 useWorkbenchData 下沉，行为不变）。
 *
 * 口径：
 * - 实盘：只读券商快照字段，缺值返回 null，界面显示「不可用」；
 * - 模拟：优先风险接口的 paper_account（现金 + 本次行情快照市值），
 *   旧引擎没有 paper_account 时才退回 hero 成本口径。
 */
import type {
  LocalChannelAccount,
  LocalPaperSummary,
  LocalRiskOverview,
} from '@/api/modules/local'
import type { AccountOverview } from '@/views/agent/components/AccountOverviewCard.vue'
import { fmtMoney, signClass } from './workbench-format'
import { pnlCoverageNote } from './pnl-coverage'

export interface AccountOverviewInput {
  isLive: boolean
  liveAccount: LocalChannelAccount | null
  liveLoading: boolean
  liveError: string
  liveSnapshotTime: string
  livePositionsCount: number
  heroEquity: number | null
  paperSummary: LocalPaperSummary | null
  riskOverviewRaw: LocalRiskOverview | null
  riskFallbackReason: string
  paperPositionCount: number
}

function liveFieldOf(account: LocalChannelAccount | null, key: 'totalAsset' | 'availableAmount' | 'marketValue' | 'dayProfit' | 'totalProfit'): number | null {
  const v = account?.account[key]
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

export function accountOverviewOf(input: AccountOverviewInput): AccountOverview {
  const {
    isLive,
    liveAccount,
    liveLoading,
    liveError,
    liveSnapshotTime,
    livePositionsCount,
    heroEquity,
    paperSummary,
    riskOverviewRaw,
    riskFallbackReason,
    paperPositionCount,
  } = input

  if (isLive) {
    const totalAsset = liveFieldOf(liveAccount, 'totalAsset')
    const cash = liveFieldOf(liveAccount, 'availableAmount')
    const marketValue = liveFieldOf(liveAccount, 'marketValue')
    const todayPnl = liveFieldOf(liveAccount, 'dayProfit')
    const totalPnl = liveFieldOf(liveAccount, 'totalProfit')
    const positionCount = liveAccount?.account ? livePositionsCount : null
    const partial = liveAccount?.account.partial
    const missing = (liveAccount?.account.missingFields || []).join('、')
    const notes: string[] = []
    if (liveLoading) notes.push('券商账户读取中…')
    else if (liveError) notes.push(liveError)
    else if (!liveAccount?.account) notes.push('未读到券商账户')
    else {
      notes.push(`券商只读快照 · 快照 ${liveSnapshotTime} · 本页不下单`)
      if (partial) notes.push(`快照字段不完整：${missing || '部分指标不可用'}`)
    }
    return {
      totalAsset,
      cash,
      marketValue,
      marketValueText: fmtMoney(marketValue),
      todayPnl,
      todayText: todayPnl === null ? '不可用' : fmtMoney(todayPnl),
      totalPnl,
      totalPnlText: fmtMoney(totalPnl),
      positionCount,
      positionCountText: positionCount === null ? '—' : String(positionCount),
      todayTone: signClass(todayPnl),
      totalPnlTone: signClass(totalPnl),
      note: notes.join('；'),
    }
  }

  const paper = riskOverviewRaw?.paper_account ?? null
  const summary = paperSummary
  const initialCash = paper?.initial_cash
    ?? (summary && Number.isFinite(Number(summary.initial_cash)) ? Number(summary.initial_cash) : null)
  const cash = paper?.cash
    ?? (summary && Number.isFinite(Number(summary.cash)) ? Number(summary.cash) : null)
  // 只有拿到完整行情快照才算市值/总资产；旧引擎没有 paper_account 时才退回 hero 成本口径
  const totalAsset = paper ? paper.total_asset : heroEquity
  const marketValue = paper?.market_value ?? null
  const todayPnl = paper?.today_pnl ?? riskOverviewRaw?.today_pnl?.value ?? null
  const totalPnl = paper
    ? paper.total_pnl
    : (totalAsset !== null && initialCash !== null ? totalAsset - initialCash : null)
  const positionCount = paper?.position_count ?? (summary ? paperPositionCount : null)

  const notes: string[] = []
  if (!summary && !paper) notes.push('模拟账户读取中…')
  else if (paper && !paper.quote_complete) {
    notes.push('部分持仓缺现价：持仓市值与总资产显示「不可用」，不按成本价冒充')
    if (paper.today_pnl !== null) notes.push('今日浮动只覆盖有现价的持仓')
  } else if (paper) {
    const pct = paper.today_pnl_pct
    notes.push(`本机模拟账本 · 初始资金 ${fmtMoney(initialCash)} · 按现价估值${pct === null ? '' : ` · 今日 ${pct.toFixed(2)}%`}`)
  } else {
    notes.push('本机模拟账本 · 本机引擎未返回市值口径，持仓市值暂不可用')
  }
  if (riskFallbackReason) notes.push(riskFallbackReason)
  // 今日盈亏剔了停牌/陈旧报价就要说：不显示，用户只会看到一个更小的数字
  const pnlCoverage = pnlCoverageNote(riskOverviewRaw?.today_pnl)
  if (pnlCoverage) notes.push(pnlCoverage)

  return {
    totalAsset,
    cash,
    marketValue,
    marketValueText: paper && !paper.quote_complete ? '不可用' : fmtMoney(marketValue),
    todayPnl,
    todayText: todayPnl === null ? '不可用' : fmtMoney(todayPnl),
    totalPnl,
    totalPnlText: fmtMoney(totalPnl),
    positionCount,
    positionCountText: positionCount === null ? '—' : String(positionCount),
    todayTone: signClass(todayPnl),
    totalPnlTone: signClass(totalPnl),
    note: notes.join('；'),
  }
}