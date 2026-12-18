<template>
  <el-card class="page-card" shadow="never">
    <template v-if="title || description || $slots.actions || $slots.header" #header>
      <div class="page-card__head">
        <div class="page-card__main">
          <span v-if="title" class="page-card__title">{{ title }}</span>
          <span v-if="description" class="page-card__desc">{{ description }}</span>
        </div>
        <div v-if="$slots.actions" class="page-card__actions">
          <slot name="actions" />
        </div>
      </div>
    </template>
    <slot />
  </el-card>
</template>

<script lang="ts" setup>
/**
 * PageCard —— 统一卡片（规范 §3）。
 * 卡片头：标题 + 描述 + 操作槽；正文走默认槽。替代各页自绘的 `.card-head`。
 */
withDefaults(defineProps<{
  title?: string
  description?: string
}>(), {
  title: '',
  description: ''
})
</script>

<style scoped>
.page-card {
  border-radius: var(--kk-radius-md);
}

.page-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--kk-spacing-sm);
}

.page-card__main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.page-card__title {
  font-size: var(--kk-font-size-lg);
  font-weight: var(--kk-font-weight-semibold);
  color: var(--kk-text-primary);
}

.page-card__desc {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.page-card__actions {
  display: flex;
  align-items: center;
  gap: var(--kk-spacing-sm);
  flex-shrink: 0;
}
</style>
