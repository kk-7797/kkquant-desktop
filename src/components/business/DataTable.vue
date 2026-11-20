<template>
  <el-card class="data-table" shadow="never">
    <div v-if="$slots.toolbar" class="data-table__toolbar" role="toolbar" aria-label="表格工具栏">
      <div class="data-table__toolbar-left">
        <slot name="toolbar" />
      </div>
      <div class="data-table__toolbar-right">
        <el-button
          circle
          :icon="Refresh"
          :loading="loading"
          aria-label="刷新表格数据"
          @click="$emit('refresh')"
        />
      </div>
    </div>

    <!-- 加载骨架屏 -->
    <transition name="fade" mode="out-in">
      <DataTableSkeleton
        v-if="loading"
        :rows="skeletonRows"
        :columns="skeletonColumns"
      />
      <!-- 真实表格 -->
      <el-table
        v-else
        v-bind="$attrs"
        :data="data"
        :stripe="stripe"
        :border="border"
        :virtual="isVirtualEnabled"
        :row-height="rowHeight"
        style="width: 100%"
        @selection-change="handleSelectionChange"
        @sort-change="handleSortChange"
      >
        <!-- 包装 el-table-column，自动处理数值列右对齐 -->
        <template v-for="slotName in Object.keys($slots)" #[slotName]="slotProps" :key="slotName">
          <slot :name="slotName" v-bind="slotProps || {}" />
        </template>

        <!-- 自动注入 numericColumns 中指定列的右对齐 -->
        <el-table-column
          v-for="col in numericColumns"
          :key="col"
          :prop="col"
          align="right"
          class-name="numeric-column"
        />
      </el-table>
    </transition>
  </el-card>
</template>

<script lang="ts">
export interface DataTableColumn {
  label: string
  width: string
  skeleton?: boolean
  skeletonWidth?: string[]
}
</script>

<script lang="ts" setup generic="T extends Record<string, any> = Record<string, any>">
import { computed } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import DataTableSkeleton from '@/components/skeleton/DataTableSkeleton.vue'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  data: T[]
  loading?: boolean
  stripe?: boolean
  border?: boolean
  /** 数值列字段名数组，这些列会自动右对齐并应用等宽数字字体 */
  numericColumns?: string[]
  /** 骨架屏行数，默认 8 */
  skeletonRows?: number
  /** 骨架屏列配置 */
  skeletonColumns?: DataTableColumn[]
  /** 虚拟滚动：数据量超过 virtualThreshold 时自动启用 */
  virtualScroll?: boolean
  /** 虚拟滚动阈值，默认 100 行 */
  virtualThreshold?: number
  /** 行高（虚拟滚动计算），默认 48px */
  rowHeight?: number
}>(), {
  loading: false,
  stripe: true,
  border: true,
  numericColumns: () => [],
  skeletonRows: 8,
  skeletonColumns: () => [
    { label: '', width: '50px' },
    { label: '序号', width: '65px' },
    { label: '名称', width: '180px', skeleton: true, skeletonWidth: ['75%'] },
    { label: '状态', width: '80px', skeleton: true, skeletonWidth: ['60%'] },
    { label: '类型', width: '100px', skeleton: true, skeletonWidth: ['70%'] },
    { label: '更新时间', width: '170px', skeleton: true, skeletonWidth: ['85%'] },
    { label: '操作', width: '100px' },
  ],
  virtualScroll: false,
  virtualThreshold: 100,
  rowHeight: 48,
})

const emit = defineEmits<{
  'selection-change': [rows: T[]]
  'sort-change': [sort: { column: any; prop: string | null; order: string | null }]
  refresh: []
}>()

/** 是否实际启用虚拟滚动：显式开启 或 数据量超过阈值 */
const isVirtualEnabled = computed(() =>
  props.virtualScroll || (props.data?.length || 0) > props.virtualThreshold
)

const handleSelectionChange = (rows: T[]) => {
  emit('selection-change', rows)
}

const handleSortChange = (sort: { column: any; prop: string | null; order: string | null }) => {
  emit('sort-change', sort)
}
</script>

<style scoped>
.data-table {
  border-radius: var(--radius-lg);
  overflow: hidden;
}

.data-table__toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--spacing-sm);
  margin-bottom: var(--spacing-md);
}

.data-table__toolbar-left {
  display: flex;
  align-items: center;
  gap: var(--spacing-sm);
}

.data-table__toolbar-right {
  display: flex;
  align-items: center;
  gap: var(--spacing-sm);
}

/* 骨架屏与表格切换过渡动画 */
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
