<template>
  <div class="title-area" role="region" :aria-label="title">
    <div class="title-area__main">
      <h2 :id="`title-${title.replace(/\s+/g, '-')}`" class="title-area__text">{{ title }}</h2>
      <p v-if="description" class="title-area__desc">{{ description }}</p>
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
import { Refresh } from '@element-plus/icons-vue'

withDefaults(defineProps<{
  title: string
  description?: string
  showRefresh?: boolean
  loading?: boolean
}>(), {
  showRefresh: false,
  loading: false
})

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
