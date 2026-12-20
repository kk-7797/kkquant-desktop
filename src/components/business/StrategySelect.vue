<template>
  <div class="strategy-select">
    <el-select
      v-model="current"
      :placeholder="placeholder"
      :disabled="disabled"
      filterable
      clearable
      :loading="loading"
      class="strategy-select__control"
      @change="onChange"
    >
      <el-option v-for="s in strategies" :key="s.id" :label="s.name" :value="s.id">
        <span class="strategy-option">
          <span class="strategy-option__name">{{ s.name }}</span>
          <StatusTag :status="s.status" class="strategy-option__status" />
        </span>
      </el-option>
    </el-select>
    <div v-if="loadError" class="select-load-error">
      <span>策略列表加载失败：{{ loadError }}</span>
      <el-button link type="primary" size="small" @click="load">重试</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * StrategySelect —— 策略选择器（规范 §3）。
 * 数据源为本机策略库 listLocalStrategies；下拉项展示名称 + 状态标签。
 * 加载失败时列表留空并如实呈现错误原因与重试入口，不补假策略。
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
const loadError = ref('')
const current = ref<string | undefined>(props.modelValue)
watch(() => props.modelValue, (v) => { current.value = v })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listLocalStrategies()
    strategies.value = res?.items ?? []
  } catch (e: any) {
    strategies.value = []
    loadError.value = e?.response?.data?.msg || e?.message || '读取失败'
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
.strategy-select {
  display: inline-flex;
  flex-direction: column;
  gap: 4px;
}
.strategy-select__control { width: 100%; }
.select-load-error {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: var(--kk-font-size-xs);
  color: var(--el-color-danger);
}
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
