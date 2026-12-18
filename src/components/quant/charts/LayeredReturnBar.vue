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
 * LayeredReturnBar —— 分层收益柱（按持仓/仓位/周期分层的收益对比，T1-4 业务图壳）。
 * option 拼装在 B2 新增或从既有分组柱状场景迁入本组件。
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
  title: '分层收益对比',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无分层数据',
  error: '',
  height: '280px',
  hasData: undefined,
})
</script>
