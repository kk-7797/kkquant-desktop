<template>
  <section class="wb-card wb-card--wide">
    <header class="wb-card-head">
      <span class="wb-card-title">
        待你处理 <em v-if="advices.length">({{ advices.length }})</em>
      </span>
      <span class="wb-card-hint">本机建议 · 五要素齐备才可确认</span>
    </header>

    <div
      v-if="loading"
      class="wb-empty"
    >
      读取中…
    </div>
    <div
      v-else-if="todoError"
      class="wb-empty error"
    >
      {{ todoError }}
    </div>
    <div
      v-else-if="!advices.length"
      class="wb-empty"
    >
      今天没有待处理的建议
    </div>
    <ul
      v-else
      class="wb-list wb-list--scroll wb-list--full"
    >
      <li
        v-for="item in advices"
        :key="item.id"
        class="wb-advice"
      >
        <!-- W2-1：五要素卡；缺字段就只显示「信息不足，无法确认」，确认按钮随之禁用 -->
        <ConfirmCard
          :advice="item"
          :view="cardView(item)"
        />
        <div class="wb-advice-actions">
          <el-button
            size="small"
            type="primary"
            :loading="decidingId === item.id"
            :disabled="!cardView(item).ready || cardView(item).blockers.length > 0 || (decidingId !== null && decidingId !== item.id)"
            :title="confirmDisabledTip(item)"
            @click="$emit('decide', item, 'accept')"
          >
            确认
          </el-button>
          <el-button
            size="small"
            :disabled="decidingId !== null"
            title="改量会保留原建议并作废，按新数量生成一条待确认建议"
            @click="$emit('start-revise', item)"
          >
            改量
          </el-button>
          <el-button
            size="small"
            :disabled="decidingId !== null"
            @click="$emit('start-reject', item)"
          >
            拒绝
          </el-button>
        </div>

        <!-- 拒绝原因：三个可选原因落到 reject_reason，台账可筛（W2-2） -->
        <div
          v-if="rejectingId === item.id"
          class="wb-inline"
        >
          <span class="wb-inline-label">拒绝原因</span>
          <el-button
            size="small"
            :loading="decidingId === item.id"
            @click="$emit('decide', item, 'reject', 'too_expensive')"
          >
            太贵
          </el-button>
          <el-button
            size="small"
            :loading="decidingId === item.id"
            @click="$emit('decide', item, 'reject', 'disagree_logic')"
          >
            不同意逻辑
          </el-button>
          <el-button
            size="small"
            :loading="decidingId === item.id"
            @click="$emit('decide', item, 'reject', 'already_bought')"
          >
            已自己买
          </el-button>
          <el-button
            size="small"
            text
            :disabled="decidingId === item.id"
            @click="$emit('cancel-reject')"
          >
            取消
          </el-button>
        </div>

        <!-- 改量：不原地改 qty，原建议作废 + 生成新建议（W2-2） -->
        <div
          v-if="revisingId === item.id"
          class="wb-inline"
        >
          <span class="wb-inline-label">数量改为</span>
          <input
            :value="reviseQty"
            class="wb-inline-input"
            type="number"
            min="1"
            step="100"
            @input="onQtyInput"
          >
          <el-button
            size="small"
            type="primary"
            :loading="revising === item.id"
            :disabled="!Number.isFinite(Number(reviseQty)) || Number(reviseQty) <= 0"
            @click="$emit('submit-revise', item)"
          >
            提交改量
          </el-button>
          <el-button
            size="small"
            text
            :disabled="revising === item.id"
            @click="$emit('cancel-revise')"
          >
            取消
          </el-button>
        </div>
      </li>
    </ul>

    <!-- 回执卡（W2-4）：结果不明时只给"查询委托"，不给重新下单 -->
    <ReceiptCard
      v-if="receipt"
      class="wb-receipt"
      :receipt="receipt"
      :refreshing="receiptBusy"
      @refresh="$emit('refresh-receipt')"
    />

    <!-- 拒绝记录：默认收起，展开后可筛选三种原因（W2-2 DoD「可在台账筛出」的轻量落地） -->
    <details class="wb-rejected wb-more">
      <summary class="wb-rejected-head">
        <span class="wb-rejected-title">拒绝记录（{{ rejected.length }}）</span>
        <span class="wb-more-hint">展开查看</span>
      </summary>
      <div class="wb-rejected-filters">
        <button
          v-for="chip in rejectChips"
          :key="chip.value"
          class="wb-chip"
          :class="{ 'wb-chip--active': rejectFilter === chip.value }"
          @click="$emit('set-reject-filter', chip.value)"
        >
          {{ chip.label }}
        </button>
      </div>
      <div
        v-if="rejectError"
        class="wb-empty error"
      >
        {{ rejectError }}
      </div>
      <div
        v-else-if="!rejected.length"
        class="wb-empty"
      >
        {{ rejectFilter ? '这个原因下还没有拒绝记录' : '还没有拒绝记录' }}
      </div>
      <ul
        v-else
        class="wb-rejected-list"
      >
        <li
          v-for="item in rejected"
          :key="item.id"
          class="wb-rejected-row"
        >
          <span class="wb-rejected-time">{{ shortTime(item.decided_at || item.created_at) }}</span>
          <span class="wb-rejected-symbol">{{ item.symbol }}</span>
          <span class="wb-rejected-side">{{ item.side === 'buy' ? '买入' : '卖出' }} {{ item.qty }} 股</span>
          <span class="wb-rejected-reason">{{ rejectReasonLabel(item.reject_reason) }}</span>
        </li>
      </ul>
    </details>
  </section>
</template>

<script setup lang="ts">
import type { LocalAdvice, LocalReceipt } from '@/api/modules/local'
import type { ConfirmCardView } from '@/utils/confirm-card'
import { rejectReasonLabel } from '@/utils/personal-workbench'
import { shortTime } from '@/utils/workbench-format'
import ConfirmCard from './ConfirmCard.vue'
import ReceiptCard from './ReceiptCard.vue'

defineProps<{
  loading: boolean
  advices: LocalAdvice[]
  todoError: string
  decidingId: string | null
  rejectingId: string | null
  revisingId: string | null
  reviseQty: number | string
  revising: string | null
  receipt: LocalReceipt | null
  receiptBusy: boolean
  rejected: LocalAdvice[]
  rejectFilter: string
  rejectChips: Array<{ label: string; value: string }>
  rejectError: string
  cardView: (advice: LocalAdvice) => ConfirmCardView
  confirmDisabledTip: (advice: LocalAdvice) => string
}>()

const emit = defineEmits<{
  (e: 'decide', advice: LocalAdvice, kind: 'accept' | 'reject', reason?: 'too_expensive' | 'disagree_logic' | 'already_bought'): void
  (e: 'start-revise', advice: LocalAdvice): void
  (e: 'start-reject', advice: LocalAdvice): void
  (e: 'cancel-reject'): void
  (e: 'cancel-revise'): void
  (e: 'update:revise-qty', qty: number | string): void
  (e: 'submit-revise', advice: LocalAdvice): void
  (e: 'refresh-receipt'): void
  (e: 'set-reject-filter', value: string): void
}>()

function onQtyInput(e: Event) {
  const raw = (e.target as HTMLInputElement).value
  emit('update:revise-qty', raw === '' ? '' : Number(raw))
}
</script>

<style scoped lang="scss">
.wb-card--wide { grid-column: 1 / -1; }

.wb-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.wb-card-title {
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);

  em {
    font-style: normal;
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-muted);
  }
}

.wb-card-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.wb-empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 12px 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-muted);

  &.error {
    color: var(--el-color-danger);
  }
}

.wb-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.wb-list--scroll.wb-list--full {
  max-height: none;
  overflow: visible;
}

.wb-advice {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-card-sm);
}

.wb-advice-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  flex-shrink: 0;
}

.wb-inline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px 8px;
  border-radius: var(--kk-radius-control);
  background: var(--kk-bg-card-hover);
}

.wb-inline-label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.wb-inline-input {
  width: 96px;
  padding: 2px 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-xs);
}

.wb-receipt {
  margin-top: 10px;
}

.wb-rejected {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--kk-border);
}

.wb-rejected-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
  cursor: pointer;
  list-style: none;

  &::-webkit-details-marker {
    display: none;
  }
}

.wb-more-hint {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}

.wb-rejected-filters {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

.wb-rejected-title {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.wb-chip {
  padding: 1px 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  background: transparent;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-card-sm);
  cursor: pointer;
}

.wb-chip--active {
  color: var(--kk-accent);
  border-color: var(--kk-accent);
}

.wb-rejected-list {
  max-height: 132px;
  overflow-y: auto;
}

.wb-rejected-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 3px 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.wb-rejected-time {
  width: 44px;
  color: var(--kk-text-muted);
}

.wb-rejected-symbol {
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}

.wb-rejected-reason {
  margin-left: auto;
  padding: 0 6px;
  border-radius: var(--kk-radius-xs);
  background: var(--kk-bg-card-hover);
}
</style>