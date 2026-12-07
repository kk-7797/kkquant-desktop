<!-- 确认卡（W2-1）：只负责五要素的呈现，「确认/拒绝」按钮由工作台持有（W2-2 再扩三按钮） -->
<template>
  <div
    class="confirm-card"
    :class="{ 'confirm-card--incomplete': !view.ready }"
  >
    <header class="confirm-head">
      <div class="confirm-title">
        <span :class="['confirm-side', `side-${advice.side}`]">{{ sideLabel }}</span>
        <span class="confirm-symbol">{{ advice.symbol || '—' }}</span>
        <span class="confirm-qty">{{ advice.qty > 0 ? `${advice.qty} 股` : '数量缺失' }}</span>
      </div>
      <span class="confirm-time">{{ advice.created_at?.replace('T', ' ').slice(5, 16) || '' }}</span>
    </header>

    <dl class="confirm-elements">
      <div
        v-for="el in view.elements"
        :key="el.key"
        class="confirm-element"
      >
        <dt>{{ el.label }}</dt>
        <dd>
          <span
            class="confirm-value"
            :class="{ 'confirm-value--muted': el.value === '—' }"
          >{{ el.value }}</span>
          <span class="confirm-hint">{{ el.hint }}</span>
        </dd>
      </div>
    </dl>

    <p
      class="confirm-note"
      :class="{ 'confirm-note--warn': !view.ready }"
    >
      {{ view.note }}
    </p>
    <ul
      v-if="view.blockers.length"
      class="confirm-blockers"
    >
      <li
        v-for="b in view.blockers"
        :key="b"
      >
        风控会拒绝：{{ b }}
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { LocalAdvice } from '@/api/modules/local'
import type { ConfirmCardView } from '@/utils/confirm-card'

const props = defineProps<{
  advice: LocalAdvice
  view: ConfirmCardView
}>()

const sideLabel = computed(() => {
  const side = props.advice.side
  return side === 'buy' ? '买入' : side === 'sell' ? '卖出' : side || '方向缺失'
})
</script>

<style scoped>
.confirm-card {
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  padding: 10px 12px;
  background: var(--kk-bg-card);
}

.confirm-card--incomplete {
  border-style: dashed;
  border-color: var(--el-color-warning-light-5);
}

.confirm-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.confirm-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
}

.confirm-side {
  padding: 1px 6px;
  border-radius: var(--kk-radius-xs);
  font-size: var(--kk-font-size-sm);
}

.confirm-side.side-buy { color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.confirm-side.side-sell { color: var(--el-color-success); background: var(--el-color-success-light-9); }
.confirm-side:not(.side-buy):not(.side-sell) { color: var(--kk-text-muted); background: var(--kk-bg-card-hover); }

.confirm-time {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.confirm-elements {
  display: grid;
  gap: 6px;
  margin: 0;
}

.confirm-element {
  display: grid;
  grid-template-columns: 72px 1fr;
  gap: 8px;
  align-items: start;
}

.confirm-element dt {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.confirm-element dd {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.confirm-value {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  word-break: break-all;
}

.confirm-value--muted {
  color: var(--kk-text-muted);
}

.confirm-hint {
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
  color: var(--kk-text-muted);
}

.confirm-note {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.confirm-note--warn {
  color: var(--el-color-warning);
}

.confirm-blockers {
  margin: 6px 0 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-danger);
}
</style>
