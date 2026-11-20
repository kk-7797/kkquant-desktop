<template>
  <div class="data-table-skeleton" role="status" aria-label="加载中">
    <!-- 工具栏骨架 -->
    <div class="skeleton-toolbar">
      <el-skeleton :rows="1" animated :rows-width="['200px']" />
      <el-skeleton :rows="1" animated :rows-width="['120px', '120px']" />
    </div>

    <!-- 表格骨架 -->
    <div class="skeleton-table">
      <!-- 表头 -->
      <div class="skeleton-table__header">
        <div
          v-for="col in columns"
          :key="col.label"
          class="skeleton-table__cell skeleton-table__cell--header"
          :style="{ width: col.width }"
        >
          {{ col.label }}
        </div>
      </div>

      <!-- 表行 -->
      <div
        v-for="row in displayedRows"
        :key="row"
        class="skeleton-table__row"
      >
        <div
          v-for="(col, idx) in columns"
          :key="col.label + row"
          class="skeleton-table__cell"
          :style="getCellStyle(idx, col)"
        >
          <el-skeleton
            v-if="col.skeleton"
            :rows="1"
            animated
            :rows-width="col.skeletonWidth || ['80%']"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

interface Column {
  label: string
  width: string
  skeleton?: boolean
  skeletonWidth?: string[]
}

const props = withDefaults(defineProps<{
  rows?: number
  columns?: Column[]
}>(), {
  rows: 8,
  columns: () => [
    { label: '', width: '50px', skeleton: false },
    { label: '序号', width: '65px', skeleton: false },
    { label: '名称', width: '180px', skeleton: true, skeletonWidth: ['75%'] },
    { label: '状态', width: '80px', skeleton: true, skeletonWidth: ['60%'] },
    { label: '类型', width: '100px', skeleton: true, skeletonWidth: ['70%'] },
    { label: '更新时间', width: '170px', skeleton: true, skeletonWidth: ['85%'] },
    { label: '操作', width: '100px', skeleton: false },
  ]
})

const displayedRows = computed(() => {
  const total = Math.max(props.rows, 5)
  const maxRows = 10
  return Array.from({ length: Math.min(total, maxRows) }, (_, i) => i)
})

/**
 * 根据列索引和列定义生成单元格样式
 * - 序号列: 右对齐 + 等宽数字字体
 * - 操作列: 居中 + 按钮骨架
 */
function getCellStyle(idx: number, col: Column): Record<string, string> {
  const style: Record<string, string> = {}

  // 第一列: selection checkbox
  if (idx === 0) {
    style.width = col.width
    style['text-align'] = 'center'
    return style
  }

  style.width = col.width

  // 序号列 (idx === 1)
  if (idx === 1) {
    style['text-align'] = 'center'
    style['font-variant-numeric'] = 'tabular-nums'
    style['font-family'] = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
    return style
  }

  // 操作列 (最后一个)
  if (idx === props.columns.length - 1) {
    style['text-align'] = 'center'
  }

  return style
}
</script>

<style scoped>
.data-table-skeleton {
  background: var(--el-bg-color-blank);
  border-radius: var(--radius-lg, 10px);
  overflow: hidden;
}

/* 工具栏骨架 */
.skeleton-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--spacing-md, 12px) var(--spacing-lg, 16px);
  margin-bottom: var(--spacing-md, 12px);
}

/* 表格骨架 */
.skeleton-table {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--radius-md, 6px);
  overflow: hidden;
}

.skeleton-table__header {
  display: flex;
  align-items: center;
  background: var(--el-table-header-bg-color);
  border-bottom: 1px solid var(--el-border-color-lighter);
  padding: 0;
}

html.dark .skeleton-table__header {
  background: var(--bg-color-secondary);
  border-bottom-color: var(--border-color);
}

.skeleton-table__row {
  display: flex;
  align-items: center;
  border-bottom: 1px solid var(--el-border-color-lighter);
  min-height: 52px;
  padding: var(--spacing-sm, 8px) 0;
}

html.dark .skeleton-table__row {
  border-bottom-color: var(--el-border-color-light);
}

.skeleton-table__row:last-child {
  border-bottom: none;
}

.skeleton-table__row:hover {
  background: var(--el-table-row-hover-bg-color));
}

html.dark .skeleton-table__row:hover {
  background: var(--bg-color-tertiary, rgba(255, 255, 255, 0.02));
}

.skeleton-table__cell {
  padding: 0 var(--spacing-md, 12px);
  box-sizing: border-box;
  font-size: var(--font-size-base, 14px);
  color: var(--el-text-color-regular);
  display: flex;
  align-items: center;
  flex-shrink: 0;
  overflow: hidden;
}

.skeleton-table__cell--header {
  font-weight: 600;
  font-size: var(--font-size-sm, 13px);
  color: var(--el-text-color-primary);
  height: 44px;
}

html.dark .skeleton-table__cell--header {
  color: var(--text-color-primary);
}
</style>
