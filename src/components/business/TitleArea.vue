<template>
  <div class="title-area" role="region" :aria-label="title">
    <div class="title-area__main">
      <h2 :id="`title-${title.replace(/\s+/g, '-')}`" class="title-area__text">{{ title }}</h2>
      <p v-if="resolvedDescription" class="title-area__desc">{{ resolvedDescription }}</p>
    </div>
    <div v-if="$slots.actions || showRefresh" class="title-area__actions">
      <el-button
        v-if="showRefresh"
        circle
        :icon="Refresh"
        :loading="loading"
        aria-label="刷新页面数据"
        @click="$emit('refresh')"
      />
      <slot name="actions" />
    </div>
  </div>
</template>

<script lang="ts" setup>
import { computed } from 'vue'
import { Refresh } from '@element-plus/icons-vue'

// `subtitle` 为 `description` 的兼容别名：历史页面两种写法并存，统一在组件内收口到同一描述槽
const props = withDefaults(defineProps<{
  title: string
  description?: string
  /** 兼容别名，等价于 description */
  subtitle?: string
  showRefresh?: boolean
  loading?: boolean
}>(), {
  description: undefined,
  subtitle: undefined,
  showRefresh: false,
  loading: false
})

const resolvedDescription = computed(() => props.subtitle ?? props.description)

defineEmits<{
  refresh: []
}>()
</script>

<style scoped>
.title-area {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--spacing-lg);
  margin-bottom: var(--spacing-lg);
}

.title-area__main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.title-area__text {
  margin: 0;
  font-size: var(--font-size-xl);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
  line-height: var(--line-height-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.title-area__desc {
  margin: 0;
  font-size: var(--font-size-xs);
  color: var(--el-text-color-secondary);
  line-height: var(--line-height-sm);
}

.title-area__actions {
  display: flex;
  align-items: center;
  gap: var(--spacing-sm);
  flex-shrink: 0;
}
</style>
