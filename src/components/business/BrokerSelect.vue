<template>
  <div class="broker-select">
    <el-select
      v-model="current"
      :placeholder="placeholder"
      :disabled="disabled"
      filterable
      clearable
      :loading="loading"
      class="broker-select__control"
      @change="onChange"
    >
      <el-option v-for="b in brokers" :key="b.id" :label="b.display_name" :value="b.id">
        <span>{{ b.display_name }}</span>
        <span class="bs-option-tag">
          {{ b.auth_type === 'local_gui' ? '本地客户端' : '接口接入' }}
        </span>
      </el-option>
    </el-select>
    <div v-if="loadError" class="select-load-error">
      <span>券商列表加载失败：{{ loadError }}</span>
      <el-button link type="primary" size="small" @click="load">重试</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, onMounted } from 'vue'
import { userRelayApi } from '@/api/modules/user-relay'

const props = defineProps<{
  modelValue?: string
  disabled?: boolean
  placeholder?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: string): void
  (e: 'change', broker: any): void
}>()

const brokers = ref<any[]>([])
const current = ref<string | undefined>(props.modelValue)
const loading = ref(false)
const loadError = ref('')

watch(
  () => props.modelValue,
  (v) => {
    current.value = v
  }
)

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = (await userRelayApi.getBrokers()) as any
    brokers.value = res?.brokers ?? []
  } catch (e: any) {
    brokers.value = []
    loadError.value = e?.response?.data?.msg || e?.message || '读取失败'
  } finally {
    loading.value = false
  }
}

function onChange(v: string) {
  current.value = v
  emit('update:modelValue', v)
  emit('change', brokers.value.find((x) => x.id === v) ?? null)
}

onMounted(load)
</script>

<style scoped lang="scss">
.broker-select { display: inline-flex; flex-direction: column; gap: 4px; }
.broker-select__control { width: 100%; }
.select-load-error {
  display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
  font-size: var(--kk-font-size-xs); color: var(--el-color-danger);
}
.bs-option-tag { float: right; color: var(--kk-text-tertiary); font-size: var(--kk-font-size-sm); }
</style>
