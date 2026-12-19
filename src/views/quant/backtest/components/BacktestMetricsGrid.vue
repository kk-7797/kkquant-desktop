<template>
  <div v-if="hasAny" class="metrics-grid">
    <div class="metric-card">
      <div class="metric-label">累计收益率</div>
      <div class="metric-value" :style="{ color: pnlColor(canonical?.totalReturnPct) }">
        <PlaceholderText :value="pctText(canonical?.totalReturnPct)" kind="metric" reason="净值区间不足或缺少行情时算不出来" />
      </div>
    </div>
    <div class="metric-card">
      <div class="metric-label">年化收益率</div>
      <div class="metric-value" :style="{ color: pnlColor(canonical?.annualReturnPct) }">
        <PlaceholderText :value="pctText(canonical?.annualReturnPct)" kind="metric" reason="区间太短时无法折算成年化" />
      </div>
    </div>
    <div class="metric-card">
      <div class="metric-label">基准收益</div>
      <div class="metric-value" :style="{ color: pnlColor(canonical?.benchmarkReturnPct) }">
        <PlaceholderText :value="pctText(canonical?.benchmarkReturnPct)" kind="metric" reason="未配置基准或基准行情缺失" />
      </div>
    </div>
    <div class="metric-card">
      <div class="metric-label">超额收益</div>
      <div class="metric-value" :style="{ color: pnlColor(canonical?.excessReturnPct) }">
        <PlaceholderText :value="pctText(canonical?.excessReturnPct)" kind="metric" reason="缺少策略或基准收益，算不出超额" />
      </div>
    </div>
    <div class="metric-card">
      <div class="metric-label">夏普比率</div>
      <div class="metric-value"><PlaceholderText :value="numText(canonical?.sharpeRatio)" kind="metric" reason="净值无波动时夏普无定义" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">最大回撤</div>
      <div class="metric-value" style="color:var(--finance-down)">
        <PlaceholderText :value="pctText(canonical?.maxDrawdownPct)" kind="metric" />
      </div>
    </div>
    <div class="metric-card">
      <div class="metric-label">胜率</div>
      <div class="metric-value"><PlaceholderText :value="pctText(canonical?.winRatePct, 1)" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">总交易次数</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('totalTrades') ?? canonical?.tradeCount, 0)" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">盈亏比</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('profitFactor'))" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">卡尔马比率</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('calmarRatio') ?? canonical?.calmarRatio)" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">索提诺比率</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('sortinoRatio') ?? rawNum('sortino'))" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">信息比率</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('informationRatio'))" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">年化波动率</div>
      <div class="metric-value"><PlaceholderText :value="pctText(canonical?.annualVolatilityPct)" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">单笔盈亏比</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('payoffRatio'))" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">月度胜率</div>
      <div class="metric-value"><PlaceholderText :value="pctText(canonical?.monthlyWinRatePct, 1)" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">平均持仓天数</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('avgHoldingDays'), 1)" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">稳定性</div>
      <div class="metric-value"><PlaceholderText :value="numText(rawNum('stabilityRatio'))" kind="metric" /></div>
    </div>
    <div class="metric-card">
      <div class="metric-label">最大回撤区间</div>
      <div class="metric-value metric-value--compact">
        {{ formatTs(raw?.maxDrawdownStartTs) }} ~ {{ formatTs(raw?.maxDrawdownEndTs) }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * BacktestMetricsGrid —— 回测绩效指标卡集合（B2-2）。
 * 启动回测抽屉右栏与详情弹窗「绩效总览」两处复用，消除重复 markup；
 * 统一口径由 `canonical`（fromCloudBacktestMetrics 折算后的百分数字段）提供，
 * 未纳入 canonical 的原始字段（索提诺/信息比率/持仓天数等）从 `raw` 透传读取。
 */
import { computed } from 'vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'
import type { BacktestMetrics } from '@/utils/backtestMetrics'

const props = withDefaults(defineProps<{
  canonical?: BacktestMetrics | null
  raw?: Record<string, unknown> | null
}>(), { canonical: null, raw: null })

function num(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function pctText(v: number | null | undefined, digits = 2): string | null {
  return typeof v === 'number' && Number.isFinite(v) ? `${v.toFixed(digits)}%` : null
}

function numText(v: number | null | undefined, digits = 2): string | null {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : null
}

function pnlColor(v: number | null | undefined): string | undefined {
  if (typeof v !== 'number' || !Number.isFinite(v)) return undefined
  return v >= 0 ? 'var(--finance-up)' : 'var(--finance-down)'
}

function formatTs(ts: unknown): string {
  const n = Number(ts)
  if (!ts || !Number.isFinite(n)) return '-'
  const sec = n > 10_000_000_000 ? Math.floor(n / 1000) : Math.floor(n)
  const d = new Date(sec * 1000)
  if (isNaN(d.getTime())) return '-'
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${mm}-${dd}`
}

const rawNum = (k: string) => num(props.raw?.[k])

const hasAny = computed(() => {
  const c = props.canonical
  if (c && [c.totalReturnPct, c.annualReturnPct, c.benchmarkReturnPct, c.excessReturnPct, c.sharpeRatio, c.maxDrawdownPct, c.winRatePct].some(v => v !== null)) return true
  return props.raw != null && Object.keys(props.raw).length > 0
})
</script>

<style scoped>
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}

.metric-card {
  background: linear-gradient(135deg, var(--kk-bg-content) 0%, var(--kk-brand-bg) 100%);
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--kk-radius-sm);
  padding: 14px 16px 12px;
  transition: box-shadow 0.2s;
}

.metric-card:hover { box-shadow: 0 2px 12px var(--kk-a-x4d6bfe-120); }

.metric-label { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); margin-bottom: 6px; font-weight: 400; }
.metric-value { font-size: var(--kk-font-size-2xl); font-weight: 700; color: var(--el-text-color-primary); line-height: 1; font-variant-numeric: tabular-nums; }
.metric-value--compact { font-size: var(--kk-font-size-body); }
</style>
