<template>
  <div class="ticker-cell">
    <PlaceholderText v-if="!code" :value="null" kind="missing" />
    <template v-else>
      <span class="ticker-cell__code">{{ code }}</span>
      <span v-if="name" class="ticker-cell__name">{{ name }}</span>
      <el-tag v-if="market" size="small" type="info" class="ticker-cell__market">{{ market }}</el-tag>
      <slot />
    </template>
  </div>
</template>

<script lang="ts" setup>
/**
 * TickerCell —— 标的单元格（规范 §3）。
 * 代码等宽主显 + 名称次要 + 可选市场标签；代码缺失走占位语，不显示空白。
 */
import PlaceholderText from '@/components/common/PlaceholderText.vue'

withDefaults(defineProps<{
  code?: string | null
  name?: string
  market?: string
}>(), {
  code: null,
  name: '',
  market: '',
})
</script>

<style scoped>
.ticker-cell {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.ticker-cell__code {
  font-family: var(--kk-font-family-numeric);
  font-weight: var(--kk-font-weight-semibold);
  color: var(--kk-text-primary);
  white-space: nowrap;
}

.ticker-cell__name {
  color: var(--kk-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ticker-cell__market {
  flex-shrink: 0;
}
</style>
