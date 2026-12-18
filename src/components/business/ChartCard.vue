<template>
  <el-card class="chart-card" shadow="never">
    <div v-if="title || description || $slots.actions" class="chart-card__head">
      <div class="chart-card__main">
        <span v-if="title" class="chart-card__title">{{ title }}</span>
        <span v-if="description" class="chart-card__desc">{{ description }}</span>
      </div>
      <div v-if="$slots.actions" class="chart-card__actions">
        <slot name="actions" />
      </div>
    </div>

    <div class="chart-card__body" :style="{ height: bodyHeight }">
      <StateBlock v-if="loading" type="loading" title="图表加载中…" />
      <StateBlock v-else-if="error" type="error" :title="error" />
      <StateBlock v-else-if="empty" type="empty" :title="resolvedEmptyText" />
      <slot v-else />
    </div>
  </el-card>
</template>

<script lang="ts" setup>
/**
 * ChartCard —— 图表卡（规范 §3）。
 * 统一封装图表的标题/描述/操作槽与加载、空态、错误态；图表本体（VChart）由默认槽接入。
 * 图表色从 tradingTheme / config/echarts 色板取，不在卡片内写死 hex。
 */
import { computed } from 'vue'
import StateBlock from '@/components/common/StateBlock.vue'

const props = withDefaults(defineProps<{
  title?: string
  description?: string
  loading?: boolean
  /** 无数据标记；为 true 时展示 emptyText，为字符串时作为空态文案 */
  empty?: boolean | string
  emptyText?: string
  /** 错误态文案；非空时优先展示错误块 */
  error?: string
  /** 图表区高度，默认 320px */
  height?: string
}>(), {
  title: '',
  description: '',
  loading: false,
  empty: false,
  emptyText: '暂无图表数据',
  error: '',
  height: '320px',
})

const bodyHeight = computed(() => props.height)
const resolvedEmptyText = computed(() => (typeof props.empty === 'string' ? props.empty : props.emptyText))
</script>

<style scoped>
.chart-card {
  border-radius: var(--kk-radius-md);
}

.chart-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--kk-spacing-sm);
  margin-bottom: var(--kk-spacing-sm);
}

.chart-card__main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.chart-card__title {
  font-size: var(--kk-font-size-lg);
  font-weight: var(--kk-font-weight-semibold);
  color: var(--kk-text-primary);
}

.chart-card__desc {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.chart-card__actions {
  display: flex;
  align-items: center;
  gap: var(--kk-spacing-sm);
}

.chart-card__body {
  width: 100%;
}
</style>
