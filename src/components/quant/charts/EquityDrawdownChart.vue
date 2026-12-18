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
 * EquityDrawdownChart —— 净值与回撤曲线（T1-4 业务图壳）。
 * option 拼装（净值线 + 回撤面积）在 B2 从 BacktestCharts / instance-Terminal 迁入本组件。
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
  title: '净值与回撤',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无净值数据',
  error: '',
  height: '360px',
  hasData: undefined,
})
</script>
