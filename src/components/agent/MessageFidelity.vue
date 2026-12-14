<!--
  回答数字校验条：气泡底部的「本轮 N 个数字 · 未核实 M 处」。
  点开看具体哪几个数没在本轮工具返回里找到出处。只标注不删正文，
  所以这里也不做「修正」动作，避免用户以为系统改写过答案。
-->
<script setup lang="ts">
import { ref } from 'vue'
import type { FidelityIssue } from '@/utils/numberFidelity'

const props = defineProps<{
  total: number
  unmatched: number
  issues: FidelityIssue[]
}>()

const open = ref(false)
</script>

<template>
  <div class="mf">
    <button
      type="button"
      class="mf-sum"
      :class="{ warn: props.unmatched > 0 }"
      :aria-expanded="open"
      @click="open = !open"
    >
      本轮 {{ props.total }} 个数字 ·
      {{ props.unmatched > 0 ? `未核实 ${props.unmatched} 处` : '全部有出处' }}
      <span v-if="props.issues.length" class="mf-toggle">{{ open ? '收起' : '查看' }}</span>
    </button>
    <ul v-if="open && props.issues.length" class="mf-list">
      <li v-for="(it, i) in props.issues" :key="i">
        <b class="mf-num">{{ it.raw }}{{ it.unit }}</b>
        <span v-if="it.reason === 'magnitude'" class="mf-tag">量级可能不一致</span>
        <span class="mf-ctx">{{ it.context }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.mf {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px dashed var(--kk-border);
}
.mf-sum {
  font-family: inherit;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
  background: transparent;
  border: 0;
  padding: 0;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.mf-sum.warn {
  color: var(--kk-warning);
}
.mf-sum:hover {
  text-decoration: underline;
}
.mf-toggle {
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  padding: 0 6px;
  color: var(--kk-text-secondary);
}
.mf-list {
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.mf-list li {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
  line-height: 1.5;
}
.mf-num {
  font-family: var(--kk-font-mono);
  color: var(--kk-text-primary);
  font-weight: 500;
  margin-right: 6px;
}
.mf-tag {
  margin-right: 6px;
  color: var(--kk-warning);
  border: 1px solid currentColor;
  border-radius: var(--kk-radius-xs);
  padding: 0 4px;
}
.mf-ctx {
  color: var(--kk-text-tertiary);
}
</style>
