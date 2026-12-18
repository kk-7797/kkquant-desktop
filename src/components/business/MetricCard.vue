<template>
  <StatCard
    :label="label"
    :value="formattedValue"
    :unit="unit"
    :trend="trend"
    :trend-suffix="trendSuffix"
    :status="status"
    :decimals="decimals"
    :nullable="nullable"
  >
    <template #trend>
      <slot name="trend" />
    </template>
  </StatCard>
</template>

<script lang="ts" setup>
/**
 * MetricCard —— 指标卡的数值格式化变体（规范 §3）。
 * 与 StatCard 共用展示骨架，额外提供 `formatter` 对数值做自定义格式化（百分比、金额、倍数等）。
 */
import { computed } from 'vue'
import StatCard from './StatCard.vue'

const props = withDefaults(defineProps<{
  label: string
  value?: number | string | null
  unit?: string
  trend?: number | null
  trendSuffix?: string
  status?: 'up' | 'down' | 'neutral' | 'success' | 'warning' | 'danger'
  decimals?: number
  nullable?: boolean
  formatter?: (v: number | string | null | undefined) => string
}>(), {
  value: null,
  unit: '',
  trend: null,
  trendSuffix: '%',
  status: 'neutral',
  decimals: 2,
  nullable: true,
  formatter: undefined,
})

const formattedValue = computed(() => {
  if (props.formatter) return props.formatter(props.value)
  return props.value ?? null
})
</script>
