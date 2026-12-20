/**
 * Workbench 数据域：风险视图与行情重试（B3-4-2a 从 useWorkbenchData 拆出）。
 * 风险概览的 source 必须与当前模式一致；不一致就当不可用，不拿另一边数字补位。
 */
import { computed, ref, type ComputedRef } from 'vue'
import {
  getLocalPaperSummaryTyped,
  getLocalRiskOverview,
  getLocalTraderPosition,
  type LocalPaperSummary,
  type LocalRiskOverview,
} from '@/api/modules/local'
import {
  positionRisk,
  riskOverviewView,
  riskFallbackReasonText,
  type PositionRisk,
  type RiskOverviewView,
} from '@/utils/personal-workbench'
import { workbenchErrorText } from '@/utils/workbench-error'

const RISK_QUOTE_RETRY_MS = 10_000
const RISK_QUOTE_RETRY_MAX = 8

export function useWorkbenchRisk(ctx: {
  isLive: ComputedRef<boolean>
  isCurrent: (generation: number) => boolean
}) {
  /** 原样保留风险接口，资金概览与 hero 共用 paper_account（现金/市值/今日浮动） */
  const riskOverviewRaw = ref<LocalRiskOverview | null>(null)
  const riskFallbackReason = ref('')
  /** 行情缺现价时的自动重试状态：retrying=还在补行情，exhausted=本轮重试用完 */
  const riskRetryState = ref<'idle' | 'retrying' | 'exhausted'>('idle')
  /** 风险概览的 source 必须与当前模式一致；不一致就当不可用，不拿另一边的数字补位 */
  const liveRiskReady = ref(false)

  // ---- 风险视图 ----
  const risk = ref<PositionRisk>({ source: 'none', count: 0, maxWeightPct: null, note: '尚未读取持仓' })
  const riskView = ref<RiskOverviewView | null>(null)

  let riskRetryTimer: ReturnType<typeof setTimeout> | null = null
  let riskRetryCount = 0

  /**
   * 持仓风险：三项出自服务端同一份持仓快照，但 source 必须与当前模式一致。
   * 后端在交易端离线时会回退到 paper；实盘视图下这种回退只能算「不可用」，
   * 不能拿模拟数字冒充券商快照。接口整体挂掉时退回前端估算，同样只读当前模式。
   */
  async function loadRisk(generation: number) {
    riskView.value = null
    riskOverviewRaw.value = null
    liveRiskReady.value = false
    riskFallbackReason.value = ''

    try {
      const raw = await getLocalRiskOverview()
      if (!ctx.isCurrent(generation)) return
      riskOverviewRaw.value = raw
      const source = String(raw?.source ?? 'none')
      const expected = ctx.isLive.value ? 'live' : 'paper'
      if (source !== expected) {
        riskFallbackReason.value = riskFallbackReasonText(source, ctx.isLive.value, raw?.live_error)
        return
      }
      riskView.value = riskOverviewView(raw)
      liveRiskReady.value = ctx.isLive.value
      return
    } catch (e) {
      if (!ctx.isCurrent(generation)) return
      riskFallbackReason.value = `指标接口不可用（${workbenchErrorText(e)}），以下为前端估算`
    }

    if (ctx.isLive.value) {
      let liveRaw: { ok?: boolean; data?: unknown } | null = null
      let liveErrorText = ''
      try {
        liveRaw = await getLocalTraderPosition()
      } catch (e) {
        liveErrorText = workbenchErrorText(e)
      }
      if (!ctx.isCurrent(generation)) return
      risk.value = positionRisk(liveRaw, null, liveErrorText)
      if (risk.value.source !== 'live') {
        risk.value = { source: 'none', count: 0, maxWeightPct: null, note: liveErrorText || '券商未返回实盘持仓' }
      }
    } else {
      let paper: LocalPaperSummary | null = null
      try {
        paper = await getLocalPaperSummaryTyped()
      } catch {
        // 模拟盘读不到就明确显示不可用，不去读券商持仓补位
      }
      if (!ctx.isCurrent(generation)) return
      risk.value = positionRisk(null, paper)
    }
    risk.value.note = `${riskFallbackReason.value}；${risk.value.note}`
  }

  function clearRiskRetry() {
    if (riskRetryTimer) {
      clearTimeout(riskRetryTimer)
      riskRetryTimer = null
    }
    riskRetryCount = 0
  }

  /**
   * 行情冷启动/策略批量扫描时，持仓报价可能先失败一次，后端会记住「行情不可用」60 秒。
   * 这里在缺现价时自动重试，恢复后把总资产补上；手动刷新会重置重试计数。
   */
  function scheduleRiskQuoteRetry(generation: number) {
    if (!ctx.isCurrent(generation)) return
    const paper = riskOverviewRaw.value?.paper_account
    if (ctx.isLive.value || !paper || paper.quote_complete) {
      riskRetryState.value = 'idle'
      return
    }
    if (riskRetryCount >= RISK_QUOTE_RETRY_MAX) {
      riskRetryState.value = 'exhausted'
      return
    }
    if (riskRetryTimer) return
    riskRetryState.value = 'retrying'
    riskRetryTimer = setTimeout(async () => {
      riskRetryTimer = null
      riskRetryCount += 1
      await loadRisk(generation)
      if (!ctx.isCurrent(generation)) return
      scheduleRiskQuoteRetry(generation)
    }, RISK_QUOTE_RETRY_MS)
  }

  /** 新版引擎的模拟总资产（现金 + 现价市值）；没有 paper_account 的旧引擎返回 undefined */
  const paperMarketTotal = computed<number | null | undefined>(() => {
    const paper = riskOverviewRaw.value?.paper_account
    if (!paper) return undefined
    const total = paper.total_asset
    return typeof total === 'number' && Number.isFinite(total) ? total : null
  })

  const maxWeightText = computed(() => {
    const fromView = riskView.value?.metrics?.find((m) => m.label.includes('集中度'))
    if (fromView) return fromView.value
    return risk.value.maxWeightPct === null ? '—' : `${risk.value.maxWeightPct.toFixed(1)}%`
  })

  const liveRiskView = computed(() => (liveRiskReady.value ? riskView.value : null))
  const liveRiskEmpty = computed(
    () => riskFallbackReason.value || '券商未返回实盘持仓，风险指标不可用（不显示模拟盘数据）'
  )

  return {
    riskOverviewRaw,
    riskFallbackReason,
    riskRetryState,
    liveRiskReady,
    risk,
    riskView,
    loadRisk,
    clearRiskRetry,
    scheduleRiskQuoteRetry,
    paperMarketTotal,
    maxWeightText,
    liveRiskView,
    liveRiskEmpty,
  }
}