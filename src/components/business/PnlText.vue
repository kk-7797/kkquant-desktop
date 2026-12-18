<template>
  <span class="pnl-text" :class="toneClass">
    <PlaceholderText v-if="isMissing" :value="null" kind="metric" />
    <template v-else>
      <span class="pnl-text__sign">{{ sign }}</span>
      <span class="pnl-text__num">{{ absText }}</span>
      <span v-if="suffixText" class="pnl-text__suffix">{{ suffixText }}</span>
    </template>
  </span>
</template>

<script lang="ts" setup>
/**
 * PnlText —— 盈亏数值（规范 §3）。
 * A 股口径：红涨（--kk-finance-up）绿跌（--kk-finance-down）；0 走中性；缺值走占位语，不补 0。
 * mode=amount 为金额，mode=rate 为收益率（默认带 %）。
 */
import { computed } from 'vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'

const props = withDefaults(defineProps<{
  value?: number | string | null
  mode?: 'amount' | 'rate'
  decimals?: number
  /** 后缀；rate 默认 %，amount 默认空串 */
  suffix?: string
  /** 是否显示正负号 */
  showSign?: boolean
  nullable?: boolean
}>(), {
  value: null,
  mode: 'amount',
  decimals: 2,
  suffix: undefined,
  showSign: true,
  nullable: true,
})

const isMissing = computed(() => props.value === null || props.value === undefined || props.value === '')

const numeric = computed(() => Number(props.value))

const suffixText = computed(() => props.suffix ?? (props.mode === 'rate' ? '%' : ''))

const sign = computed(() => {
  if (!props.showSign) return ''
  if (numeric.value > 0) return '+'
  if (numeric.value < 0) return '−'
  return ''
})

const absText = computed(() => Math.abs(numeric.value).toFixed(props.decimals))

const toneClass = computed(() => {
  if (isMissing.value) return 'pnl-text--neutral'
  if (numeric.value > 0) return 'pnl-text--up'
  if (numeric.value < 0) return 'pnl-text--down'
  return 'pnl-text--neutral'
})
</script>

<style scoped>
.pnl-text {
  font-family: var(--kk-font-family-numeric);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.pnl-text--up { color: var(--kk-finance-up); }
.pnl-text--down { color: var(--kk-finance-down); }
.pnl-text--neutral { color: var(--kk-text-secondary); }

.pnl-text__suffix {
  margin-left: 2px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}
</style>
