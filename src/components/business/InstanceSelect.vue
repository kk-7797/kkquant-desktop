<template>
  <el-select
    v-model="current"
    :placeholder="placeholder"
    :disabled="disabled"
    filterable
    clearable
    :loading="loading"
    class="instance-select"
    @change="onChange"
  >
    <el-option v-for="it in instances" :key="it.instanceId" :label="optionLabel(it)" :value="it.instanceId">
      <span class="instance-option">
        <span class="instance-option__id">{{ optionLabel(it) }}</span>
        <StatusTag :status="it.status" class="instance-option__status" />
      </span>
    </el-option>
  </el-select>
</template>

<script setup lang="ts">
/**
 * InstanceSelect —— 模拟实例选择器（规范 §3）。
 * 数据源 listInstances；下拉项展示实例号 + 状态。加载失败留空，不补假实例。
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
  try {
    const res = await listInstances({ pageNum: 1, pageSize: 100 })
    instances.value = rowsOf(res)
  } catch {
    instances.value = []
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
