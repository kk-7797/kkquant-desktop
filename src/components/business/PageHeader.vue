<template>
  <header class="page-header" role="region" :aria-label="title">
    <div class="page-header__main">
      <h2 class="page-header__title">{{ title }}</h2>
      <p v-if="description" class="page-header__desc">{{ description }}</p>
    </div>
    <div v-if="$slots.actions" class="page-header__actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<script lang="ts" setup>
/**
 * PageHeader —— 页面级标题头（规范 §3）。
 * 标题 + 描述 + 操作槽；替代各页自绘的 `h2.page-title`。
 * 与 `TitleArea` 的关系：TitleArea 为历史兼容封装，新页面统一使用本组件。
 */
withDefaults(defineProps<{
  title: string
  description?: string
}>(), {
  description: ''
})
</script>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--kk-spacing-lg);
  margin-bottom: var(--kk-spacing-lg);
}

.page-header__main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.page-header__title {
  margin: 0;
  font-size: var(--kk-font-size-xl);
  font-weight: var(--kk-font-weight-semibold);
  color: var(--kk-text-primary);
  line-height: var(--kk-line-height-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.page-header__desc {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  line-height: var(--kk-line-height-sm);
}

.page-header__actions {
  display: flex;
  align-items: center;
  gap: var(--kk-spacing-sm);
  flex-shrink: 0;
}
</style>
