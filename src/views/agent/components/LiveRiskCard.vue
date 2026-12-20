<!-- 实盘持仓风险卡（B3-4-1f）：只读呈现券商快照口径的风险指标；
     指标口径与不可用回退仍由工作台 `liveRiskView` / `liveRiskEmpty` 持有，本组件只渲染，不发请求、不持有事件。 -->
<template>
  <section class="wb-card">
    <header class="wb-card-head">
      <span class="wb-card-title">实盘持仓风险</span>
      <span class="wb-card-hint">仅券商快照口径</span>
    </header>
    <div v-if="view" class="wb-metrics">
      <div v-for="m in view.metrics" :key="m.label" class="wb-metric">
        <span class="wb-metric-value" :class="'tone-' + m.tone">{{ m.value }}</span>
        <span class="wb-metric-label">{{ m.label }}</span>
      </div>
    </div>
    <div v-else class="wb-empty">{{ emptyText }}</div>
    <p v-if="view" class="wb-note">{{ view.note }}</p>
  </section>
</template>

<script setup lang="ts">
import type { RiskOverviewView } from '@/utils/personal-workbench'

defineProps<{
  /** 实盘风险概览视图模型；null 时展示不可用回退文案 */
  view: RiskOverviewView | null
  /** 无可用券商快照时的占位说明 */
  emptyText: string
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
}

.wb-metric-label {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.wb-empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 12px 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-muted);
}

.wb-note {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}
</style>
