<template>
  <span class="ph" :class="`ph--${kind}`" :title="reason || undefined">{{ text }}</span>
</template>

<script setup lang="ts">
/**
 * 占位语渲染组件（P0-1.5）
 *
 * 与 `StateBlock` 分工：StateBlock 表达整块「空/错/降级」，本组件只负责
 * 一个数值位的「算不出来 / 没结算 / 缺失」。文案与判定统一走 `utils/placeholder`。
 */
import { computed } from 'vue'
import { resolvePlaceholderText, type PlaceholderKind } from '@/utils/placeholder'

const props = withDefaults(
  defineProps<{
    value?: number | string | null
    kind?: PlaceholderKind
    suffix?: string
    /** 悬停说明：为什么这里显示占位语 */
    reason?: string
  }>(),
  { value: null, kind: 'missing', suffix: '', reason: '' }
)

const text = computed(() => resolvePlaceholderText(props.value, props.kind, props.suffix))
</script>

<style scoped>
.ph {
  font: inherit;
  color: inherit;
}
.ph--metric,
.ph--missing {
  color: var(--tx-3);
}
.ph--pending,
.ph--unknown,
.ph--unavailable {
  color: var(--finance-warn);
}
.ph--starting,
.ph--connecting {
  color: var(--accent);
}
</style>