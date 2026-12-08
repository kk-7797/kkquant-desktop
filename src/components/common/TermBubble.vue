<template>
  <span class="term-bubble">
    <slot>{{ displayLabel }}</slot>
    <el-tooltip
      v-if="definition"
      :content="definition"
      placement="top"
      :show-after="120"
      effect="dark"
    >
      <sup
        class="term-bubble__mark"
        tabindex="0"
        role="button"
        :aria-label="`术语解释：${displayLabel}`"
      >?</sup>
    </el-tooltip>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { getTerm } from '@/data/glossary'

const props = withDefaults(
  defineProps<{
    /** 词表 key（见 @/data/glossary）。提供后 label/definition 自动从词表取 */
    term?: string
    /** 自定义展示文本（不传则用词表 label 或空） */
    label?: string
    /** 自定义解释（不传则用词表 definition） */
    definition?: string
  }>(),
  {},
)

const entry = computed(() => (props.term ? getTerm(props.term) : undefined))
const displayLabel = computed(() => props.label ?? entry.value?.label ?? '')
const definition = computed(() => props.definition ?? entry.value?.definition ?? '')
</script>

<style scoped lang="scss">
.term-bubble {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.term-bubble__mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 13px;
  height: 13px;
  margin-left: 1px;
  font-size: var(--kk-font-size-3xs);
  font-weight: 700;
  line-height: 1;
  color: var(--kk-text-primary);
  background: var(--kk-brand);
  border-radius: 50%;
  cursor: help;
  user-select: none;
  outline: none;
  transition: transform var(--kk-transition-fast), background-color var(--kk-transition-fast);

  &:hover,
  &:focus-visible {
    transform: scale(1.15);
    background: var(--kk-brand-2);
  }
}
</style>
