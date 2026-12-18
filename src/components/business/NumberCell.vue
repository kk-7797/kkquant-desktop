<template>
  <span class="number-cell" :class="alignClass">
    <PlaceholderText v-if="isMissing" :value="null" kind="metric" />
    <template v-else>
      <span v-if="prefix" class="number-cell__prefix">{{ prefix }}</span>
      <span class="number-cell__num">{{ displayText }}</span>
      <span v-if="suffix" class="number-cell__suffix">{{ suffix }}</span>
    </template>
  </span>
</template>

<script lang="ts" setup>
/**
 * NumberCell —— 通用数值单元格（规范 §3）。
 * 等宽数字、右对齐为默认；缺值走占位语。不做涨跌着色（涨跌色用 PnlText）。
 */
import { computed } from 'vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'

const props = withDefaults(defineProps<{
  value?: number | string | null
  decimals?: number
  suffix?: string
  prefix?: string
  align?: 'left' | 'center' | 'right'
  nullable?: boolean
  formatter?: (v: number | string) => string
}>(), {
  value: null,
  decimals: 2,
  suffix: '',
  prefix: '',
  align: 'right',
  nullable: true,
  formatter: undefined,
})

const isMissing = computed(() => props.value === null || props.value === undefined || props.value === '')

const displayText = computed(() => {
  if (isMissing.value) return ''
  if (props.formatter) return props.formatter(props.value as number | string)
  if (typeof props.value === 'number') return props.value.toFixed(props.decimals)
  return String(props.value)
})

const alignClass = computed(() => `number-cell--${props.align}`)
</script>

<style scoped>
.number-cell {
  font-family: var(--kk-font-family-numeric);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.number-cell--left { text-align: left; }
.number-cell--center { text-align: center; }
.number-cell--right { text-align: right; }

.number-cell__suffix,
.number-cell__prefix {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}
</style>
