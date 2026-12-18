<template>
  <ChartCard
    :title="title"
    :description="description"
    :loading="loading"
    :empty="resolvedEmpty"
    :empty-text="emptyText"
    :error="error"
    :height="height"
  >
    <template #actions>
      <slot name="actions" />
    </template>
    <VChart v-if="!loading && !error && hasData" :option="option" autoresize :style="{ width: '100%', height: '100%' }" />
  </ChartCard>
</template>

<script lang="ts" setup>
/**
 * OptionChart —— 通用图表封装（规范 §3 / T1-4）。
 * 基于 ChartCard 封装 vue-echarts 生命周期与加载/空态/错误态；option 由页面组装，
 * 色值走 tradingTheme / config/echarts 色板。各业务图（净值回撤/热力/雷达/散点/分层/归因）
 * 以本组件为壳，在 B2 迁移各自既有 option 拼装逻辑。
 */
import { computed } from 'vue'
import VChart from 'vue-echarts'
import ChartCard from '@/components/business/ChartCard.vue'

const props = withDefaults(defineProps<{
  title?: string
  description?: string
  option: Record<string, unknown>
  loading?: boolean
  empty?: boolean | string
  emptyText?: string
  error?: string
  height?: string
  /** 是否判定有数据：未传时按 option.series 非空推断 */
  hasData?: boolean
}>(), {
  title: '',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无图表数据',
  error: '',
  height: '320px',
  hasData: undefined,
})

const hasData = computed(() => {
  if (props.hasData !== undefined) return props.hasData
  const opt = props.option as Record<string, unknown> | undefined
  const series = opt?.series
  return Array.isArray(series) ? series.length > 0 : !!series
})

const resolvedEmpty = computed(() => props.empty || !hasData.value)
</script>
