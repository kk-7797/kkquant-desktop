<!-- 策略运行行（B3-4-1 1c）：实盘 / 模拟共用；来源文案由父层传入（实盘 · 通道 / 模拟），阶段文案经 workbench-format 统一计算。 -->
<template>
  <li class="wb-strategy">
    <span class="wb-strategy-name">{{ run.strategyName }}</span>
    <span class="wb-strategy-origin">{{ origin }}</span>
    <span class="wb-strategy-tag ok">{{ runPhaseText(run) }}</span>
  </li>
</template>

<script setup lang="ts">
import type { LocalRun } from '@/api/modules/local'
import { runPhaseText } from '@/utils/workbench-format'

defineProps<{
  run: LocalRun
  /** 来源小标：实盘传「实盘 · 通道」，模拟传「模拟」 */
  origin: string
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

.wb-strategy-tag {
  font-size: var(--kk-font-size-xs);
  padding: 1px 6px;
  border-radius: var(--kk-radius-sm);
  border: 1px solid currentColor;
  flex-shrink: 0;

  &.ok { color: var(--el-color-success); }
  &.warn { color: var(--el-color-warning); }
  &.error { color: var(--el-color-danger); }
  &.muted { color: var(--kk-text-muted); }
}
</style>
