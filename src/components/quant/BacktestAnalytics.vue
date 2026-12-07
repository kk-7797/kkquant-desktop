<script setup lang="ts">
import { computed } from 'vue'
import MonthlyHeatmap from './MonthlyHeatmap.vue'
import CostProfitChart from './CostProfitChart.vue'
import CostBreakdownPanel from './CostBreakdownPanel.vue'
import {
  buildCostStats,
  buildMonthlyReturns,
  normalizeCostStats,
  type CostStats,
  type EquityLike,
  type FillLike,
} from '@/utils/backtestAnalytics'

const props = withDefaults(
  defineProps<{
    equity: EquityLike[]
    fills?: FillLike[]
    initialCash?: number | null
    finalValue?: number | null
    /** 后端已算好的 cost_stats（snake_case）；没有就用 equity+fills 现算 */
    rawCostStats?: Record<string, unknown> | CostStats | null
    commissionRate?: number | null
    /** 桌面端默认只看最近 8 年，网页端看全部 */
    maxYears?: number
  }>(),
  { fills: () => [], initialCash: null, finalValue: null, rawCostStats: null, commissionRate: null, maxYears: 0 }
)

const monthly = computed(() => buildMonthlyReturns(props.equity ?? []))

const cost = computed<CostStats | null>(() => {
  const raw = props.rawCostStats as Record<string, unknown> | null
  if (raw && typeof raw === 'object' && 'by_year' in raw) {
    const normalized = normalizeCostStats(raw)
    if (normalized) return normalized
  }
  if (raw && typeof raw === 'object' && 'byYear' in raw) return raw as unknown as CostStats
  return buildCostStats({
    equity: props.equity ?? [],
    fills: props.fills ?? [],
    initialCash: props.initialCash,
    finalValue: props.finalValue,
    commissionRate: props.commissionRate,
  })
})

const hasBreakdown = computed(() =>
  (cost.value?.breakdown ?? []).some((b) => b.amount > 0)
)
</script>

<template>
  <div class="backtest-analytics">
    <MonthlyHeatmap :rows="monthly" :max-years="maxYears" />

    <div v-if="cost" class="cost-grid" :class="{ single: !hasBreakdown }">
      <CostProfitChart :stats="cost" />
      <CostBreakdownPanel v-if="hasBreakdown" :stats="cost" />
      <div v-else class="cost-fallback">
        <span class="fb-title">费用结构暂不可拆</span>
        <span class="fb-desc">
          这次结果没有逐笔成交明细（或只有个别成交），佣金 / 印花税 / 滑点无法分项；
          净利与毛利仍按净值计算，费用合计按回测设置的手续费率估算。
        </span>
      </div>
    </div>
    <div v-else class="analytics-empty">净值数据不足，无法计算成本与年度收益</div>
  </div>
</template>

<style scoped>
.backtest-analytics {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.cost-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}
.cost-grid.single {
  grid-template-columns: minmax(0, 1fr);
}
.cost-fallback {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px;
  border: 1px dashed var(--kk-border-subtle, rgba(255, 255, 255, 0.12));
  border-radius: var(--kk-radius-card-sm);
  align-self: stretch;
}
.fb-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-secondary);
}
.fb-desc {
  font-size: var(--kk-font-size-sm);
  line-height: 1.7;
  color: var(--kk-text-muted);
}
.analytics-empty {
  padding: 28px 0;
  text-align: center;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
@media (max-width: 1100px) {
  .cost-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
