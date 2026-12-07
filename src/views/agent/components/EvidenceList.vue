<!-- 证据链（W3-2）：每个数字都带来源与时间；缺来源或时间的数字不上屏 -->
<template>
  <div class="ev">
    <ul v-if="view.rows.length" class="ev-list">
      <li v-for="row in view.rows" :key="row.key" class="ev-row">
        <span class="ev-label">{{ row.label }}</span>
        <span class="ev-value mono">{{ row.value }}</span>
        <span class="ev-meta">
          <template v-if="row.source">{{ row.source }}</template>
          <template v-if="row.source && row.time"> · </template>
          <template v-if="row.time">{{ row.time }}</template>
        </span>
      </li>
    </ul>
    <p v-if="view.hidden.length" class="ev-hidden">
      以下 {{ view.hidden.length }} 项缺来源或时间，未展示：
      <span
        v-for="item in view.hidden"
        :key="item.key"
        class="ev-hidden-item"
      >{{ item.label }}（{{ item.reason }}）</span>
    </p>
    <p v-if="view.emptyNote" class="ev-empty">{{ view.emptyNote }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { evidenceView } from '@/utils/evidence'

const props = defineProps<{
  evidence: Record<string, unknown> | null | undefined
}>()

const view = computed(() => evidenceView(props.evidence))
</script>

<style scoped lang="scss">
.ev {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ev-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ev-row {
  display: grid;
  grid-template-columns: 76px 1fr;
  gap: 2px 10px;
}

.ev-label {
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
}

.ev-value {
  font-size: var(--kk-font-size-body);
  font-variant-numeric: tabular-nums;
}

.ev-meta {
  grid-column: 2;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
}

.ev-hidden {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-warning, #d48806);
  line-height: 1.6;
}

.ev-hidden-item {
  display: block;
}

.ev-empty {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  line-height: 1.6;
}

.mono {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
}
</style>
