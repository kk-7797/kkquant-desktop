<template>
  <div class="pagination-bar" role="navigation" aria-label="分页导航">
    <el-pagination
      v-model:current-page="innerPage"
      v-model:page-size="innerSize"
      :page-sizes="pageSizes"
      :total="total"
      :layout="layout"
      :background="background"
      aria-label="分页控件"
      @size-change="handleSizeChange"
      @current-change="handlePageChange"
    />
  </div>
</template>

<script lang="ts" setup>
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  currentPage?: number
  pageSize?: number
  total: number
  pageSizes?: number[]
  layout?: string
  background?: boolean
}>(), {
  currentPage: 1,
  pageSize: 20,
  pageSizes: () => [10, 20, 50, 100],
  layout: 'total, sizes, prev, pager, next, jumper',
  background: true
})

const emit = defineEmits<{
  'update:currentPage': [page: number]
  'update:pageSize': [size: number]
  change: [page: number, size: number]
}>()

const innerPage = computed({
  get: () => props.currentPage ?? 1,
  set: (val: number) => emit('update:currentPage', val)
})

const innerSize = computed({
  get: () => props.pageSize ?? 20,
  set: (val: number) => emit('update:pageSize', val)
})

const handleSizeChange = (size: number) => {
  // 改变每页大小后重置到第一页，避免页码越界；使用最新的 innerPage 值
  innerPage.value = 1
  emit('change', 1, size)
}

const handlePageChange = (page: number) => {
  emit('change', page, props.pageSize)
}
</script>

<style scoped>
.pagination-bar {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  padding-top: var(--spacing-md);
}
</style>
