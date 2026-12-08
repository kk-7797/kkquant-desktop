<template>
  <div class="rc">
    <header class="rc-head">
      <span class="rc-symbol">{{ receipt.symbol }}</span>
      <span class="rc-side">{{ receipt.side === 'sell' ? '卖出' : '买入' }} {{ receipt.qty }} 股</span>
      <span
        class="rc-state"
        :class="`rc-state--${receipt.state}`"
      >{{ receipt.state_text }}</span>
      <span class="rc-time">{{ receipt.as_of }}</span>
    </header>

    <dl class="rc-grid">
      <div class="rc-cell">
        <dt>委托号</dt>
        <dd class="rc-mono">
          {{ receipt.client_order_id || '暂无（还没发单）' }}
        </dd>
      </div>
      <div class="rc-cell">
        <dt>成交</dt>
        <dd>
          <template v-if="receipt.order && receipt.order.filled_qty !== null">
            {{ receipt.order.filled_qty }} 股
            <span class="rc-dim">@ {{ receipt.order.avg_price ?? '—' }}</span>
          </template>
          <span
            v-else
            class="rc-dim"
          >{{ receipt.order ? '成交价未回传' : '还没有成交回执' }}</span>
        </dd>
      </div>
      <div class="rc-cell">
        <dt>持仓变化</dt>
        <dd>
          <template v-if="receipt.position && receipt.position.delta">
            {{ receipt.position.delta.before_qty }} → {{ receipt.position.delta.after_qty }}
            <span class="rc-dim">（{{ receipt.position.delta.delta_qty > 0 ? '+' : '' }}{{ receipt.position.delta.delta_qty }}）</span>
          </template>
          <span
            v-else
            class="rc-dim"
          >算不出（缺发单前快照）</span>
        </dd>
      </div>
      <div class="rc-cell">
        <dt>复核结果</dt>
        <dd>
          <template v-if="receipt.review && receipt.review.state === 'settled'">
            {{ receipt.review.result || '已结算' }}
            <span class="rc-dim">{{ receipt.review.note }}</span>
          </template>
          <span
            v-else-if="receipt.review"
            class="rc-dim"
          >待结算</span>
          <span
            v-else
            class="rc-dim"
          >还没有可复核的成交</span>
        </dd>
      </div>
    </dl>

    <ul
      v-if="receipt.notes.length"
      class="rc-notes"
    >
      <li
        v-for="(n, i) in receipt.notes"
        :key="i"
      >
        {{ n }}
      </li>
    </ul>

    <div
      v-if="receipt.actions.length"
      class="rc-actions"
    >
      <template
        v-for="a in receipt.actions"
        :key="a.key"
      >
        <el-button
          v-if="a.key === 'query_order'"
          size="small"
          :loading="refreshing"
          @click="emit('refresh')"
        >
          {{ a.label }}
        </el-button>
        <el-button
          v-else
          size="small"
          disabled
          :title="a.key === 'place_order' ? '提交下单接执行链路后开放' : '撤单尚未接线'"
        >
          {{ a.label }}
        </el-button>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { LocalReceipt } from '@/api/modules/local'

defineProps<{
  receipt: LocalReceipt
  refreshing?: boolean
}>()

const emit = defineEmits<{ (e: 'refresh'): void }>()
</script>

<style scoped lang="scss">
.rc {
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-control);
  background: var(--kk-bg-raised);
  padding: 12px 14px;
}

.rc-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  border-bottom: 1px solid var(--kk-border-subtle);
  padding-bottom: 8px;
}

.rc-symbol {
  font-family: var(--kk-mono, ui-monospace, monospace);
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.rc-side {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.rc-state {
  font-size: var(--kk-font-size-xs);
  padding: 1px 6px;
  border-radius: var(--kk-radius-tag);
  border: 1px solid currentColor;
}

.rc-state--submitted_unconfirmed {
  color: var(--kk-warn);
}

.rc-state--filled {
  color: var(--kk-success);
}

.rc-state--broker_rejected,
.rc-state--cancelled {
  color: var(--kk-text-muted);
}

.rc-state--not_submitted,
.rc-state--not_accepted,
.rc-state--accepted_pending,
.rc-state--partially_filled {
  color: var(--kk-text-primary);
}

.rc-time {
  margin-left: auto;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  font-variant-numeric: tabular-nums;
}

.rc-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px 16px;
  margin: 10px 0 0;
}

@media (max-width: 900px) {
  .rc-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

.rc-cell dt {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.rc-cell dd {
  margin: 2px 0 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.rc-mono {
  font-family: var(--kk-mono, ui-monospace, monospace);
  font-size: var(--kk-font-size-sm);
  word-break: break-all;
}

.rc-dim {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-sm);
}

.rc-notes {
  margin: 10px 0 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  line-height: 1.7;
}

.rc-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}
</style>
