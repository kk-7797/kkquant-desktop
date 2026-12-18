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
 * RiskRadar —— 风险指标雷达（T1-4 业务图壳）。
 * option 拼装在 B2 从 compare-ticker 雷达图迁入本组件。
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
  title: '风险指标雷达',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无风险指标数据',
  error: '',
  height: '300px',
  hasData: undefined,
})
</script>
