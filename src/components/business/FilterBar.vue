<template>
  <el-card class="filter-bar" shadow="never" :body-style="{ paddingBottom: '0' }">
    <el-form
      ref="formRef"
      :model="model"
      :inline="inline"
      :label-width="labelWidth"
      :label-position="labelPosition"
      role="search"
      aria-label="筛选表单"
      @submit.prevent="handleSearch"
    >
      <slot />
      <transition name="filter-advanced">
        <div v-if="$slots.advanced && showAdvanced" class="filter-bar__advanced">
          <slot name="advanced" />
        </div>
      </transition>
      <el-form-item class="filter-bar__actions">
        <el-button type="primary" :icon="Search" @click="handleSearch">
          {{ searchText }}
        </el-button>
        <el-button :icon="Refresh" @click="handleReset">
          {{ resetText }}
        </el-button>
        <el-button
          v-if="$slots.advanced"
          link
          type="primary"
          @click="showAdvanced = !showAdvanced"
        >
          {{ showAdvanced ? '收起高级筛选' : '高级筛选' }}
        </el-button>
        <slot name="extra-actions" />
      </el-form-item>
    </el-form>
  </el-card>
</template>

<script lang="ts" setup>
/**
 * FilterBar —— 统一筛选条（规范 §3）。
 * 标签位、控件宽度由页面在默认槽内放置；提供查询/重置、可选高级筛选折叠与额外操作槽。
 * 事件：search（点查询/回车）、reset（点重置）。
 */
import { ref } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import type { FormInstance } from 'element-plus'

const props = withDefaults(defineProps<{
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
  searchText: '查询',
  resetText: '重置',
})

const emit = defineEmits<{
  search: []
  reset: []
}>()

const formRef = ref<FormInstance>()
const showAdvanced = ref(false)

const handleSearch = () => emit('search')
const handleReset = () => emit('reset')

defineExpose({ formRef })
</script>

<style scoped>
.filter-bar {
  margin-bottom: var(--kk-spacing-md);
  border-radius: var(--kk-radius-lg);
}

.filter-bar__actions {
  margin-bottom: var(--kk-spacing-md);
}

.filter-bar__advanced {
  margin-bottom: var(--kk-spacing-sm);
}

.filter-advanced-enter-active,
.filter-advanced-leave-active {
  transition: opacity var(--kk-transition-fast);
}
.filter-advanced-enter-from,
.filter-advanced-leave-to {
  opacity: 0;
}
</style>
