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
 * AttributionBar —— 收益归因柱（Brinson / 行业/因子归因，T1-4 业务图壳）。
 * option 拼装在 B2 从 attribution、portfolio 手写 echarts.init 逻辑迁入本组件。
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
  title: '收益归因',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无归因数据',
  error: '',
  height: '300px',
  hasData: undefined,
})
</script>
