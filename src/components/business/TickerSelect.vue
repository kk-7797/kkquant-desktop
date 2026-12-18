<template>
  <el-select
    v-model="current"
    :placeholder="placeholder"
    :disabled="disabled"
    :filterable="filterable"
    clearable
    :loading="loading"
    class="ticker-select"
    @change="onChange"
  >
    <el-option v-for="opt in options" :key="opt.value" :label="opt.label" :value="opt.value">
      <span class="ticker-option">
        <span class="ticker-option__code">{{ opt.label }}</span>
        <span v-if="opt.name" class="ticker-option__name">{{ opt.name }}</span>
        <span v-if="opt.market" class="ticker-option__market">{{ opt.market }}</span>
      </span>
    </el-option>
  </el-select>
</template>

<script setup lang="ts">
/**
 * TickerSelect —— 标的选择器（规范 §3）。
 * 选项由调用方传入（代码/名称/市场），组件负责可筛选、可清空的统一交互；
 * 远程检索属于后续增强，当前不自行出网。
 */
import { ref, watch } from 'vue'

export interface TickerOption {
  value: string
  label: string
  name?: string
  market?: string
}

const props = withDefaults(defineProps<{
  modelValue?: string
  options?: TickerOption[]
  disabled?: boolean
  loading?: boolean
  placeholder?: string
  filterable?: boolean
}>(), {
  modelValue: undefined,
  options: () => [],
  disabled: false,
  loading: false,
  placeholder: '选择标的',
  filterable: true,
})

const emit = defineEmits<{
  (e: 'update:modelValue', v: string | undefined): void
  (e: 'change', option: TickerOption | null): void
}>()

const current = ref<string | undefined>(props.modelValue)
watch(() => props.modelValue, (v) => { current.value = v })

function onChange(v: string | undefined) {
  current.value = v
  emit('update:modelValue', v)
  emit('change', props.options.find((o) => o.value === v) ?? null)
}
</script>

<style scoped>
.ticker-option {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.ticker-option__code {
  font-family: var(--kk-font-family-numeric);
  font-weight: var(--kk-font-weight-semibold);
}

.ticker-option__name {
  color: var(--kk-text-secondary);
}

.ticker-option__market {
  margin-left: auto;
  color: var(--kk-text-tertiary);
  font-size: var(--kk-font-size-sm);
}
</style>
