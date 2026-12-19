<!-- 资金概览卡（B3-4-1）：只读呈现账户余额 / 持仓市值 / 今日与累计盈亏。
     数据口径由工作台 `accountOverview` 计算属性持有；本组件只接收视图模型与实盘标记，不发请求、不持有事件。 -->
<template>
  <section class="wb-card wb-account">
    <header class="wb-card-head">
      <span class="wb-card-title">资金概览</span>
      <span class="wb-card-hint">{{ isLive ? '实盘 · 券商只读快照' : '模拟 · 本机纸面账本' }}</span>
    </header>
    <div class="wb-metrics">
      <div class="wb-metric">
        <span class="wb-metric-value font-numeric">{{ fmtMoney(overview.totalAsset) }}</span>
        <span class="wb-metric-label">总资产</span>
      </div>
      <div class="wb-metric">
        <span class="wb-metric-value font-numeric">{{ fmtMoney(overview.cash) }}</span>
        <span class="wb-metric-label">可用资金</span>
      </div>
      <div class="wb-metric">
        <span class="wb-metric-value font-numeric">{{ overview.marketValueText }}</span>
        <span class="wb-metric-label">持仓市值</span>
      </div>
      <div class="wb-metric">
        <span class="wb-metric-value font-numeric" :class="overview.todayTone">
          {{ overview.todayText }}
        </span>
        <span class="wb-metric-label">今日浮动收益</span>
      </div>
      <div class="wb-metric">
        <span class="wb-metric-value font-numeric" :class="overview.totalPnlTone">
          {{ overview.totalPnlText }}
        </span>
        <span class="wb-metric-label">累计盈亏</span>
      </div>
      <div class="wb-metric">
        <span class="wb-metric-value font-numeric">{{ overview.positionCountText }}</span>
        <span class="wb-metric-label">持仓数量</span>
      </div>
    </div>
    <p class="wb-note">{{ overview.note }}</p>
  </section>
</template>

<script lang="ts">
export interface AccountOverview {
  totalAsset: number | null
  cash: number | null
  marketValue: number | null
  marketValueText: string
  todayPnl: number | null
  todayText: string
  totalPnl: number | null
  totalPnlText: string
  positionCount: number | null
  positionCountText: string
  todayTone: string
  totalPnlTone: string
  note: string
}
</script>

<script setup lang="ts">
import { fmtMoney } from '@/utils/workbench-format'

defineProps<{
  overview: AccountOverview
  isLive: boolean
}>()
</script>

<style scoped lang="scss">
.wb-card {
  display: flex;
  flex-direction: column;
  min-height: 210px;
  padding: 14px 16px 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  box-shadow: var(--kk-shadow-sm);
}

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
}

.wb-card-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.wb-metrics {
  display: flex;
  gap: 22px;
  padding: 6px 0 2px;
}

.wb-account .wb-metrics {
  flex-wrap: wrap;
  gap: 16px 30px;
}

.wb-account .wb-metric {
  min-width: 118px;
}

.wb-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.wb-metric-value {
  font-size: var(--kk-font-size-2xl);
  font-weight: 600;
  color: var(--kk-text-primary);

  /* 收益语义色：A 股「赚红亏绿」，与上面的状态色是两套口径，亏损不能落成 danger 红 */
  &.up { color: var(--kk-finance-up); }
  &.down { color: var(--kk-finance-down); }
  &.flat { color: var(--kk-text-primary); }
  &.muted { color: var(--kk-text-muted); font-size: var(--kk-font-size-lg); font-weight: 500; }
}

.wb-metric-label {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.wb-note {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}
</style>
