<template>
  <div class="instance-select">
    <el-select
      v-model="current"
      :placeholder="placeholder"
      :disabled="disabled"
      filterable
      clearable
      :loading="loading"
      class="instance-select__control"
      @change="onChange"
    >
      <el-option v-for="it in instances" :key="it.instanceId" :label="optionLabel(it)" :value="it.instanceId">
        <span class="instance-option">
          <span class="instance-option__id">{{ optionLabel(it) }}</span>
          <StatusTag :status="it.status" class="instance-option__status" />
        </span>
      </el-option>
    </el-select>
    <div v-if="loadError" class="select-load-error">
      <span>实例列表加载失败：{{ loadError }}</span>
      <el-button link type="primary" size="small" @click="load">重试</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * InstanceSelect —— 模拟实例选择器（规范 §3）。
 * 数据源 listInstances；下拉项展示实例号 + 状态。加载失败留空并显式提示错误与重试，不补假实例。
 */
import { ref, watch, onMounted } from 'vue'
import { listInstances, type SimInstanceVO } from '@/api/modules/quant-sim-trading'
import StatusTag from './StatusTag.vue'

const props = withDefaults(defineProps<{
  modelValue?: string
  disabled?: boolean
  placeholder?: string
}>(), {
  modelValue: undefined,
  disabled: false,
  placeholder: '选择实例',
})

const emit = defineEmits<{
  (e: 'update:modelValue', v: string | undefined): void
  (e: 'change', row: SimInstanceVO | null): void
}>()

const instances = ref<SimInstanceVO[]>([])
const loading = ref(false)
const loadError = ref('')
const current = ref<string | undefined>(props.modelValue)
watch(() => props.modelValue, (v) => { current.value = v })

function rowsOf(res: unknown): SimInstanceVO[] {
  const walk = (v: unknown): unknown[] => {
    if (Array.isArray(v)) return v
    const x = v as { records?: unknown; list?: unknown; data?: unknown } | null
    if (Array.isArray(x?.records)) return x.records as unknown[]
    if (Array.isArray(x?.list)) return x.list as unknown[]
    if (x?.data !== undefined) return walk(x.data)
    return []
  }
  return walk(res) as SimInstanceVO[]
}

function optionLabel(it: SimInstanceVO): string {
  return it.instanceId || `实例 #${it.id}`
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listInstances({ pageNum: 1, pageSize: 100 })
    instances.value = rowsOf(res)
  } catch (e: any) {
    instances.value = []
    loadError.value = e?.response?.data?.msg || e?.message || '读取失败'
  } finally {
    loading.value = false
  }
}

function onChange(v: string | undefined) {
  current.value = v
  emit('update:modelValue', v)
  emit('change', instances.value.find((i) => i.instanceId === v) ?? null)
}

onMounted(load)
</script>

<style scoped>
.instance-select {
  display: inline-flex;
  flex-direction: column;
  gap: 4px;
}
.instance-select__control { width: 100%; }
.select-load-error {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: var(--kk-font-size-xs);
  color: var(--el-color-danger);
}
.instance-option {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.instance-option__id {
  font-family: var(--kk-font-family-numeric);
}

.instance-option__status {
  margin-left: auto;
}
</style>
