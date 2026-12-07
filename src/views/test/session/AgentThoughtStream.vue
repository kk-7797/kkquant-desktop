<template>
  <div class="test-msg-thought" :class="{ expanded }">
    <div class="test-msg-thought-header" @click="expanded = !expanded">
      <el-icon><MagicStick /></el-icon>
      <span>思考过程 ({{ steps.length }} 步)</span>
      <el-icon class="toggle-icon"><ArrowDown v-if="!expanded" /><ArrowUp v-else /></el-icon>
    </div>
    <div v-if="expanded" class="test-msg-thought-body">
      <div v-for="(step, i) in steps" :key="i" class="thought-step" :class="step.type">
        <span class="thought-step-type">{{ typeLabel(step.type) }}</span>
        <span class="thought-step-content">{{ step.content }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { MagicStick, ArrowDown, ArrowUp } from '@element-plus/icons-vue'
import type { ThoughtStep } from '../composables/useTestChat'

defineProps<{ steps: ThoughtStep[] }>()

const expanded = ref(false)

function typeLabel(type: ThoughtStep['type']): string {
  const labels: Record<ThoughtStep['type'], string> = {
    thought: '思考',
    tool_call: '调用工具',
    tool_result: '工具结果',
    final_answer: '最终回答',
    error: '错误',
  }
  return labels[type] || type
}
</script>

<style scoped lang="scss">
.test-msg-thought {
  width: 100%;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--kk-radius-control);
  overflow: hidden;

  &.expanded .test-msg-thought-body { display: block; }
}

.test-msg-thought-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  cursor: pointer;
  background: var(--el-fill-color-light);
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);

  .toggle-icon { margin-left: auto; }
}

.test-msg-thought-body {
  padding: 8px 10px;
  max-height: 300px;
  overflow-y: auto;
}

.thought-step {
  display: flex;
  gap: 8px;
  padding: 4px 0;
  font-size: var(--kk-font-size-sm);
  border-bottom: 1px solid var(--el-border-color-lighter);

  &.error { color: var(--el-color-danger); }
  &.final_answer { color: var(--el-color-success); font-weight: 600; }
}

.thought-step-type {
  flex-shrink: 0;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  min-width: 70px;
}
</style>