<template>
  <el-card class="data-table" :class="`data-table--${density}`" shadow="never">
    <div v-if="$slots.toolbar || $slots.batchActions || $slots.export" class="data-table__toolbar" role="toolbar" aria-label="表格工具栏">
      <div class="data-table__toolbar-left">
        <slot name="toolbar" />
        <slot name="batch-actions" />
      </div>
      <div class="data-table__toolbar-right">
        <slot name="export" />
        <el-button
          circle
          :icon="Refresh"
          :loading="loading"
          aria-label="刷新表格数据"
          @click="$emit('refresh')"
        />
      </div>
    </div>

    <!-- 错误态：接口/服务异常时优先于表格展示 -->
    <StateBlock v-if="error" type="error" :title="error" class="data-table__state" />

    <!-- 加载骨架屏 -->
    <transition v-else name="fade" mode="out-in">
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
        :row-height="resolvedRowHeight"
        style="width: 100%"
        @selection-change="handleSelectionChange"
        @sort-change="handleSortChange"
      >
        <!-- 页面声明的列通过默认槽透传；数值列由页面在自身 el-table-column 上 align="right"（逐页接入，基座不追加同名字段列） -->
        <template v-for="slotName in Object.keys($slots)" #[slotName]="slotProps" :key="slotName">
          <slot :name="slotName" v-bind="slotProps || {}" />
        </template>
      </el-table>
    </transition>

    <!-- 空态：页面显式提供 empty 槽时渲染；否则保留 el-table 自带空态 -->
    <div v-if="$slots.empty && !loading && !data?.length" class="data-table__empty">
      <slot name="empty" />
    </div>

    <!-- 合计行 -->
    <div v-if="$slots.summary" class="data-table__summary">
      <slot name="summary" />
    </div>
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
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  data: T[]
  loading?: boolean
  stripe?: boolean
  border?: boolean
  /** 数值列字段名：逐页接入口径，仅作对齐提示；基座不追加同名字段列，右对齐由页面在列上设置 */
  numericColumns?: string[]
  /** 密度：comfortable 默认行高；compact 用于行情/密集表格 */
  density?: 'comfortable' | 'compact'
  /** 错误态文案（非空时优先展示错误块） */
  error?: string
  /** 骨架屏行数，默认 8 */
  skeletonRows?: number
  /** 骨架屏列配置 */
  skeletonColumns?: DataTableColumn[]
  /** 虚拟滚动：数据量超过 virtualThreshold 时自动启用 */
  virtualScroll?: boolean
  /** 虚拟滚动阈值，默认 100 行 */
  virtualThreshold?: number
  /** 行高（虚拟滚动计算），默认 48px；compact 密度 36px */
  rowHeight?: number
}>(), {
  loading: false,
  stripe: true,
  border: true,
  numericColumns: () => [],
  density: 'comfortable',
  error: '',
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
  rowHeight: undefined,
})

const emit = defineEmits<{
  'selection-change': [rows: T[]]
  'sort-change': [sort: { column: any; prop: string | null; order: string | null }]
  refresh: []
}>()

/** 实际行高：未显式传入时按密度取值 */
const resolvedRowHeight = computed(() => props.rowHeight ?? (props.density === 'compact' ? 36 : 48))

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

.data-table__state {
  min-height: 120px;
}

.data-table__empty {
  padding: var(--kk-spacing-md) 0;
}

.data-table__summary {
  margin-top: var(--kk-spacing-sm);
  padding-top: var(--kk-spacing-sm);
  border-top: 1px solid var(--kk-border-divider);
}

.data-table--compact :deep(.el-table) {
  font-size: var(--kk-font-size-dense-sm);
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
