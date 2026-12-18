<template>
  <el-select
    v-model="current"
    :placeholder="placeholder"
    :disabled="disabled"
    filterable
    clearable
    :loading="loading"
    class="strategy-select"
    @change="onChange"
  >
    <el-option v-for="s in strategies" :key="s.id" :label="s.name" :value="s.id">
      <span class="strategy-option">
        <span class="strategy-option__name">{{ s.name }}</span>
        <StatusTag :status="s.status" class="strategy-option__status" />
      </span>
    </el-option>
  </el-select>
</template>

<script setup lang="ts">
/**
 * StrategySelect —— 策略选择器（规范 §3）。
 * 数据源为本机策略库 listLocalStrategies；下拉项展示名称 + 状态标签。
 * 加载失败时列表留空并如实呈现，不补假策略。
 */
import { ref, watch, onMounted } from 'vue'
import { listLocalStrategies, type LocalStrategy } from '@/api/modules/local'
import StatusTag from './StatusTag.vue'

const props = withDefaults(defineProps<{
  modelValue?: string
  disabled?: boolean
  placeholder?: string
}>(), {
  modelValue: undefined,
  disabled: false,
  placeholder: '选择策略',
})

const emit = defineEmits<{
  (e: 'update:modelValue', v: string | undefined): void
  (e: 'change', row: LocalStrategy | null): void
}>()

const strategies = ref<LocalStrategy[]>([])
const loading = ref(false)
const current = ref<string | undefined>(props.modelValue)
watch(() => props.modelValue, (v) => { current.value = v })

async function load() {
  loading.value = true
  try {
    const res = await listLocalStrategies()
    strategies.value = res?.items ?? []
  } catch {
    strategies.value = []
  } finally {
    loading.value = false
  }
}

function onChange(v: string | undefined) {
  current.value = v
  emit('update:modelValue', v)
  emit('change', strategies.value.find((s) => s.id === v) ?? null)
}

onMounted(load)
</script>

<style scoped>
.strategy-option {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.strategy-option__name {
  color: var(--kk-text-primary);
}

.strategy-option__status {
  margin-left: auto;
}
</style>
