<template>
  <div class="live-gate-card" :class="`lgc--${gate.state}`">
    <div class="lgc-head">
      <span class="lgc-title">转实盘门槛</span>
      <span class="lgc-state">{{ gate.label }}</span>
    </div>
    <p class="lgc-detail">{{ gate.detail }}</p>

    <div class="lgc-rows">
      <div class="lgc-row">
        <span>模拟天数</span>
        <b>{{ gate.paperProgress }}</b>
      </div>
      <div class="lgc-row">
        <span>信任运行时长</span>
        <b>{{ gate.trustLines.days }}</b>
      </div>
      <div class="lgc-row">
        <span>建议样本</span>
        <b>{{ gate.trustLines.samples }}</b>
      </div>
      <div class="lgc-row">
        <span>胜率</span>
        <b>{{ winRateLine }}</b>
      </div>
    </div>

    <ul v-if="blockers.length" class="lgc-blockers">
      <li v-for="b in blockers" :key="b">{{ b }}</li>
    </ul>

    <div class="lgc-actions">
      <button class="lgc-link" @click="$emit('go-paper')">去模拟盘推进</button>
      <button class="lgc-link" @click="$emit('go-backtest')">去回测取胜率</button>
      <button v-if="canApply" class="lgc-apply" @click="$emit('apply')">申请转实盘 →</button>
      <span v-else class="lgc-locked">还不行：先把上面的缺失项补齐</span>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 转实盘门槛卡（P3）
 *
 * 判定口径复用 `utils/live-gate`（引擎 `/api/paper-trading/can-go-live` 是权威），
 * 本组件只做展示 + 三个跳转，不自己算天数、不改任何状态。
 */
import { computed } from 'vue'
import {
  resolveLiveGate,
  type PaperGateLike,
  type TrustProgressLike
} from '@/utils/live-gate'
import { PLACEHOLDER } from '@/utils/placeholder'

const props = withDefaults(
  defineProps<{
    /** 引擎 can-go-live 原样返回（字段 snake_case） */
    paperGate?: PaperGateLike | null
    trust?: TrustProgressLike | null
    liveRunning?: boolean
    /** 回测胜率（0–100）；null 表示还没算过，不能当成 0 */
    backtestWinRate?: number | null
  }>(),
  { paperGate: null, trust: null, liveRunning: false, backtestWinRate: null }
)

defineEmits<{ 'go-paper': []; 'go-backtest': []; apply: [] }>()

const gate = computed(() =>
  resolveLiveGate({
    trust: props.trust,
    paperGate: props.paperGate,
    liveRunning: props.liveRunning
  })
)

const blockers = computed<string[]>(() => {
  const raw = props.paperGate?.blockers
  const list = Array.isArray(raw) ? raw.filter((b): b is string => typeof b === 'string' && !!b) : []
  if (props.backtestWinRate == null) {
    list.push('回测胜率判不了：先跑一次有平仓样本的回测')
  }
  return list
})

const winRateLine = computed(() =>
  props.backtestWinRate == null
    ? `胜率 ${PLACEHOLDER.unknown}`
    : `回测 ${props.backtestWinRate.toFixed(1)}%`
)

const canApply = computed(() => gate.value.state === 'appliable' && blockers.value.length === 0)
</script>

<style scoped>
.live-gate-card {
  border: 1px solid var(--bk-line, var(--line-1));
  background: var(--bk-ink-1, var(--kk-bg-card));
  border-radius: var(--kk-radius-md);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.lgc-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.lgc-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--bk-text, var(--tx-1));
}
.lgc-state {
  font-size: var(--kk-font-size-xs);
  border-radius: 7px;
  padding: 1px 8px;
  border: 1px solid var(--bk-line-2, var(--line-2));
  color: var(--bk-muted, var(--tx-2));
}
.lgc--appliable .lgc-state {
  color: var(--finance-up);
  border-color: var(--finance-up);
}
.lgc--locked .lgc-state {
  color: var(--finance-warn);
  border-color: var(--finance-warn);
}
.lgc-detail {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--bk-muted, var(--tx-2));
  line-height: 1.6;
}
.lgc-rows {
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: var(--bk-ink-3, var(--kk-bg-content));
  border-radius: var(--kk-radius-sm);
  padding: 8px 10px;
}
.lgc-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: var(--kk-font-size-sm);
  color: var(--bk-muted, var(--tx-2));
}
.lgc-row b {
  color: var(--bk-text, var(--tx-1));
  font-weight: 500;
  font-family: var(--bk-mono, monospace);
}
.lgc-blockers {
  margin: 0;
  padding-left: 16px;
  font-size: 11.5px;
  color: var(--finance-warn);
  line-height: 1.7;
}
.lgc-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.lgc-link {
  border: 1px solid var(--bk-line-2, var(--line-2));
  background: transparent;
  color: var(--bk-muted, var(--tx-2));
  border-radius: 9px;
  padding: 5px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  font-family: inherit;
}
.lgc-link:hover {
  color: var(--bk-text, var(--tx-1));
}
.lgc-apply {
  margin-left: auto;
  border: 1px solid var(--finance-up);
  background: transparent;
  color: var(--finance-up);
  border-radius: 9px;
  padding: 5px 12px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  font-family: inherit;
}
.lgc-locked {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--finance-warn);
}
</style>