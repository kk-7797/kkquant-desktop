<template>
  <el-card class="search-area" shadow="never" :body-style="{ paddingBottom: '0' }">
    <el-form
      ref="formRef"
      :model="model"
      :inline="inline"
      :label-width="labelWidth"
      :label-position="labelPosition"
      role="search"
      aria-label="搜索表单"
      @submit.prevent="handleSearch"
    >
      <slot />
      <el-form-item class="search-area__actions">
        <el-button type="primary" :icon="Search" @click="handleSearch">
          {{ searchText }}
        </el-button>
        <el-button :icon="Refresh" @click="handleReset">
          {{ resetText }}
        </el-button>
        <slot name="extra-actions" />
      </el-form-item>
    </el-form>
  </el-card>
</template>

<script lang="ts" setup>
import { ref } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import type { FormInstance } from 'element-plus'

withDefaults(defineProps<{
  model: Record<string, any>
  inline?: boolean
  labelWidth?: string
  labelPosition?: 'left' | 'right' | 'top'
  searchText?: string
  resetText?: string
}>(), {
  inline: true,
  labelWidth: '90px',
  labelPosition: 'right',
  searchText: '搜索',
  resetText: '重置'
})

const emit = defineEmits<{
  search: []
  reset: []
}>()

const formRef = ref<FormInstance>()

const handleSearch = () => emit('search')
const handleReset = () => emit('reset')

defineExpose({ formRef })
</script>

<style scoped>
.search-area {
  margin-bottom: var(--spacing-md);
  border-radius: var(--radius-lg);
}

.search-area__actions {
  margin-bottom: var(--spacing-md);
}
</style>
