<template>
  <div class="result-table">
    <DataTable :data="rows" :loading="loading" stripe>
      <el-table-column
        v-for="col in columns"
        :key="col"
        :prop="col"
        :label="col"
        min-width="120"
        show-overflow-tooltip
      />
      <template #empty>
        <span class="empty-tip">无数据</span>
      </template>
    </DataTable>
    <div v-if="total != null" class="total-tip">共 {{ total }} 行</div>
  </div>
</template>

<script setup lang="ts">
import DataTable from '@/components/business/DataTable.vue'

withDefaults(defineProps<{
  columns?: string[]
  rows?: any[]
  loading?: boolean
  total?: number | null
}>(), {
  columns: () => [],
  rows: () => [],
  loading: false,
  total: null
})
</script>

<style scoped>
.result-table { width: 100%; }
.total-tip { text-align: right; color: var(--el-text-color-secondary); font-size: var(--kk-font-size-sm); padding-top: 8px; }
.empty-tip { color: var(--el-text-color-secondary); }
</style>
