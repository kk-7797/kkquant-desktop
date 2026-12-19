<!-- 持仓风险卡（B3-4-1 1d）：只读呈现风险三指标；指标口径与估算回退仍由工作台 `riskView` / `risk` 持有，本组件只渲染。
     收益类指标（今日盈亏）走 A 股赚红亏绿的 FinanceTone，状态类指标走 Tone；不可用/估算回退分支原样保留。 -->
<template>
  <section class="wb-card">
    <header class="wb-card-head">
      <span class="wb-card-title">持仓风险</span>
      <span class="wb-card-hint">本机持仓</span>
    </header>

    <!-- 三项指标由 quant-desk `/api/risk/overview` 用同一份持仓快照算，前端只负责展示口径；
         今日盈亏在行情不可用时显示「不可用」，不补 0。 -->
    <div v-if="view" class="wb-metrics">
      <div v-for="m in view.metrics" :key="m.label" class="wb-metric">
        <span class="wb-metric-value" :class="'tone-' + m.tone">{{ m.value }}</span>
        <span class="wb-metric-label">{{ m.label }}</span>
      </div>
    </div>
    <div v-else class="wb-metrics">
      <div class="wb-metric">
        <span class="wb-metric-value">{{ fallback.source === 'none' ? '不可用' : fallback.count }}</span>
        <span class="wb-metric-label">持仓只数</span>
      </div>
      <div class="wb-metric">
        <span class="wb-metric-value">{{ fallback.maxWeightPct === null ? '—' : fallback.maxWeightPct + '%' }}</span>
        <span class="wb-metric-label">最大单只占比</span>
      </div>
      <div class="wb-metric">
        <!-- none 是「读不到」，不是「没有」：写成「无」等于告诉用户持仓被清零了 -->
        <span class="wb-metric-value">{{ fallback.source === 'paper' ? '模拟盘' : '不可用' }}</span>
        <span class="wb-metric-label">数据来源</span>
      </div>
    </div>
    <p class="wb-note">
      {{ view ? view.note : fallback.note }}
    </p>
    <p
      v-if="view && view.metrics.some((m) => m.hint)"
      class="wb-note wb-note--hints"
    >
      <span
        v-for="m in view.metrics"
        :key="m.label"
      >{{ m.label }}：{{ m.hint }}</span>
    </p>
  </section>
</template>

<script setup lang="ts">
import type { PositionRisk, RiskOverviewView } from '@/utils/personal-workbench'

defineProps<{
  /** 风险概览视图模型；null 时退回前端估算的本机持仓口径 */
  view: RiskOverviewView | null
  /** 估算回退口径（持仓只数 / 最大单只占比 / 数据来源 / 备注） */
  fallback: PositionRisk
}>()
</script>

<style scoped lang="scss">
.wb-card {
  display: flex;
  flex-direction: column;
  min-height: 210px;
  padding: 14px 16px 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  box-shadow: var(--kk-shadow-sm);
}

.wb-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.wb-card-title {
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.wb-card-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.wb-metrics {
  display: flex;
  gap: 22px;
  padding: 6px 0 2px;
}

.wb-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.wb-metric-value {
  font-size: var(--kk-font-size-2xl);
  font-weight: 600;
  color: var(--kk-text-primary);

  /* 不可用/未配置要明显区别于真实数值：降到正文色，避免被当成结论 */
  &.tone-warn { color: var(--el-color-warning); }
  &.tone-error { color: var(--el-color-danger); }
  &.tone-muted { color: var(--kk-text-muted); font-size: var(--kk-font-size-lg); font-weight: 500; }

  /* 收益语义色：A 股「赚红亏绿」，与上面的状态色是两套口径，亏损不能落成 danger 红 */
  &.tone-up { color: var(--kk-finance-up); }
  &.tone-down { color: var(--kk-finance-down); }
  &.tone-flat { color: var(--kk-text-primary); }
  &.up { color: var(--kk-finance-up); }
  &.down { color: var(--kk-finance-down); }
  &.flat { color: var(--kk-text-primary); }
  &.muted { color: var(--kk-text-muted); font-size: var(--kk-font-size-lg); font-weight: 500; }
}

.wb-metric-label {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.wb-note {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.wb-note--hints {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 6px;
  font-size: var(--kk-font-size-xs);
}
</style>
