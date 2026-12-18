<template>
  <!-- 兼容封装：内部已迁移到 FilterBar，对外 props / 事件 / 暴露 formRef 保持不变 -->
  <FilterBar
    ref="barRef"
    :model="model"
    :inline="inline"
    :label-width="labelWidth"
    :label-position="labelPosition"
    :search-text="searchText"
    :reset-text="resetText"
    @search="emit('search')"
    @reset="emit('reset')"
  >
    <slot />
    <template #extra-actions>
      <slot name="extra-actions" />
    </template>
  </FilterBar>
</template>

<script lang="ts" setup>
/**
 * SearchArea —— 历史兼容筛选条。
 * 内部实现已迁移到 `FilterBar`（规范 §3），保留对外接口：
 * props `model/inline/labelWidth/labelPosition/searchText/resetText`、事件 `search/reset`、暴露 `formRef`。
 */
import { ref } from 'vue'
import FilterBar from './FilterBar.vue'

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

const barRef = ref<InstanceType<typeof FilterBar> | null>(null)

defineExpose({
  get formRef() {
    return barRef.value?.formRef
  }
})
</script>
