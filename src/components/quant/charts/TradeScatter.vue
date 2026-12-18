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
 * TradeScatter —— 交易散点（盈亏分布 / 持仓-收益散点，T1-4 业务图壳）。
 * option 拼装在 B2 新增或从既有散点场景迁入本组件。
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
  title: '交易盈亏分布',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无交易记录',
  error: '',
  height: '300px',
  hasData: undefined,
})
</script>
