<!-- 持仓行（B3-4-1 1c）：实盘券商快照与模拟纸面账本共用同一行；只展示标的 / 数量 / 成本，不做口径换算。 -->
<template>
  <li class="wb-strategy">
    <span class="wb-strategy-name font-numeric">{{ position.symbol }}</span>
    <span class="wb-strategy-origin font-numeric">{{ position.qty }} 股</span>
    <span class="wb-strategy-version font-numeric">{{ position.avgCost === null ? '成本 —' : position.avgCost.toFixed(2) }}</span>
  </li>
</template>

<script setup lang="ts">
interface PositionRowData {
  symbol: string
  qty: number
  avgCost: number | null
}

defineProps<{
  position: PositionRowData
}>()
</script>

<style scoped lang="scss">
.wb-strategy {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wb-strategy-name {
  flex: 1;
  min-width: 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.wb-strategy-origin {
  flex: 0 0 auto;
  font-size: var(--kk-font-size-xs);
  line-height: 1;
  padding: 2px 5px;
  border-radius: var(--kk-radius-xs);
  color: var(--kk-text-muted);
  border: 1px solid var(--kk-border-highlight);
}

.wb-strategy-version {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  flex-shrink: 0;
}
</style>
