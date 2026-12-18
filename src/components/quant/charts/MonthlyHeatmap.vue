<template>
  <OptionChart
    :title="title"
    :description="description"
    :option="option"
    :loading="loading"
    :empty="empty"
    :empty-text="emptyText"
    :error="error"
    :height="height"
    :has-data="hasData"
  />
</template>

<script lang="ts" setup>
/**
 * MonthlyHeatmap —— 月度收益热力图（T1-4 业务图壳）。
 * option 拼装在 B2 从 MonthlyHeatmap.vue / BacktestCharts 迁入本组件。
 */
import OptionChart from './OptionChart.vue'

withDefaults(defineProps<{
  title?: string
  description?: string
  option: Record<string, unknown>
  loading?: boolean
  empty?: boolean | string
  emptyText?: string
  error?: string
  height?: string
  hasData?: boolean
}>(), {
  title: '月度收益热力',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无月度收益数据',
  error: '',
  height: '300px',
  hasData: undefined,
})
</script>
