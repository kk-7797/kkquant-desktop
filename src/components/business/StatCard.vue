<template>
  <div class="stat-card" :class="`stat-card--${statusTone}`">
    <div class="stat-card__label">{{ label }}</div>
    <div class="stat-card__value-row">
      <span v-if="isMissing && nullable" class="stat-card__value">
        <PlaceholderText :value="null" kind="metric" />
      </span>
      <template v-else>
        <span class="stat-card__value" :class="{ 'stat-card__value--numeric': isNumeric }">{{ displayValue }}</span>
        <span v-if="unit" class="stat-card__unit">{{ unit }}</span>
      </template>
    </div>
    <div v-if="$slots.trend" class="stat-card__trend">
      <slot name="trend" />
    </div>
    <div v-else-if="trend != null" class="stat-card__trend" :class="trendClass">
      <span class="stat-card__trend-arrow">{{ trendArrow }}</span>
      <span>{{ formatTrend }}<slot name="trend-suffix" /></span>
    </div>
  </div>
</template>

<script lang="ts" setup>
/**
 * StatCard —— 指标卡（规范 §3）。
 * 标签 + 数值 + 单位 + 可选同比/环比趋势；缺值走 PlaceholderText 显示 —，不补 0。
 * 数值默认等宽数字；趋势色按 up/down/neutral 口径。
 */
import { computed } from 'vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'

type Tone = 'up' | 'down' | 'neutral' | 'success' | 'warning' | 'danger'

const props = withDefaults(defineProps<{
  label: string
  value?: number | string | null
  unit?: string
  /** 同比/环比变化（百分数数值，如 12.34 表示 +12.34%） */
  trend?: number | null
  trendSuffix?: string
  status?: Tone
  decimals?: number
  /** 缺值是否显示占位语；false 时原样渲染空串 */
  nullable?: boolean
}>(), {
  value: null,
  unit: '',
  trend: null,
  trendSuffix: '%',
  status: 'neutral',
  decimals: 2,
  nullable: true,
})

const isMissing = computed(() => props.value === null || props.value === undefined || props.value === '')
const isNumeric = computed(() => typeof props.value === 'number' || !Number.isNaN(Number(props.value)))

const displayValue = computed(() => {
  if (isMissing.value) return ''
  if (typeof props.value === 'number') return props.value.toFixed(props.decimals)
  return String(props.value)
})

const statusTone = computed<Tone>(() => {
  if (props.status !== 'neutral') return props.status
  if (props.trend != null) return props.trend > 0 ? 'up' : props.trend < 0 ? 'down' : 'neutral'
  return 'neutral'
})

const trendClass = computed(() => ({
  'stat-card__trend--up': (props.trend ?? 0) > 0,
  'stat-card__trend--down': (props.trend ?? 0) < 0,
}))

const trendArrow = computed(() => (props.trend ?? 0) > 0 ? '▲' : (props.trend ?? 0) < 0 ? '▼' : '—')

const formatTrend = computed(() => {
  const t = props.trend
  if (t == null) return ''
  const sign = t > 0 ? '+' : ''
  return `${sign}${t.toFixed(props.decimals)}`
})
</script>

<style scoped>
.stat-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: var(--kk-spacing-md);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.stat-card__label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.stat-card__value-row {
  display: flex;
  align-items: baseline;
  gap: 4px;
}

.stat-card__value {
  font-size: var(--kk-font-size-2xl);
  font-weight: var(--kk-font-weight-semibold);
  color: var(--kk-text-primary);
}

.stat-card__value--numeric {
  font-family: var(--kk-font-family-numeric);
}

.stat-card__unit {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}

.stat-card__trend {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--kk-font-size-sm);
}

.stat-card__trend--up { color: var(--kk-finance-up); }
.stat-card__trend--down { color: var(--kk-finance-down); }

.stat-card--up .stat-card__value { color: var(--kk-finance-up); }
.stat-card--down .stat-card__value { color: var(--kk-finance-down); }
.stat-card--success .stat-card__value { color: var(--kk-color-success); }
.stat-card--warning .stat-card__value { color: var(--kk-color-warning); }
.stat-card--danger .stat-card__value { color: var(--kk-color-danger); }
</style>
