<template>
  <el-select
    v-model="current"
    :placeholder="placeholder"
    :disabled="disabled"
    filterable
    clearable
    @change="onChange"
  >
    <el-option v-for="b in brokers" :key="b.id" :label="b.display_name" :value="b.id">
      <span>{{ b.display_name }}</span>
      <span class="bs-option-tag">
        {{ b.auth_type === 'local_gui' ? '本地客户端' : '接口接入' }}
      </span>
    </el-option>
  </el-select>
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

watch(
  () => props.modelValue,
  (v) => {
    current.value = v
  }
)

async function load() {
  try {
    const res = (await userRelayApi.getBrokers()) as any
    brokers.value = res?.brokers ?? []
  } catch (e) {
    brokers.value = []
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
.bs-option-tag { float: right; color: var(--kk-text-tertiary); font-size: var(--kk-font-size-sm); }
</style>
