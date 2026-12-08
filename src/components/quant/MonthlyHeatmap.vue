<script setup lang="ts">
import { computed } from 'vue'
import type { MonthlyReturnRow } from '@/utils/backtestAnalytics'

const props = withDefaults(
  defineProps<{
    rows: MonthlyReturnRow[]
    /** 只显示最近 N 年（0 = 全显示）。桌面端空间小，默认收着 */
    maxYears?: number
    dense?: boolean
  }>(),
  { maxYears: 0, dense: false }
)

const MONTHS = ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月']

const visibleRows = computed(() => {
  const rows = props.rows ?? []
  if (!props.maxYears || rows.length <= props.maxYears) return rows
  return rows.slice(-props.maxYears)
})

const hiddenYears = computed(() => Math.max(0, (props.rows?.length ?? 0) - visibleRows.value.length))

function cellStyle(v: number | null) {
  if (v == null) return { background: 'transparent' }
  const abs = Math.abs(v)
  // 分档而不是连续渐变：色阶太多时"深一点浅一点"读不出强弱，读者会误判
  const alpha = abs < 1 ? 0.16 : abs < 3 ? 0.3 : abs < 6 ? 0.44 : abs < 10 ? 0.56 : 0.68
  // A 股口径：盈利/上涨红，亏损/下跌绿
  const rgb = v >= 0 ? '229, 72, 77' : '46, 158, 107'
  return {
    background: `rgba(${rgb}, ${alpha})`,
    color: alpha >= 0.44 ? '#ffffff' : 'var(--kk-text-primary)',
  }
}

function cellText(v: number | null) {
  if (v == null) return '—'
  return `${v > 0 ? '+' : ''}${v.toFixed(1)}`
}

function cellTitle(year: number, month: number, v: number | null) {
  if (v == null) return `${year} 年 ${month + 1} 月：无数据`
  return `${year} 年 ${month + 1} 月：${v > 0 ? '+' : ''}${v.toFixed(2)}%`
}

const totalMonths = computed(() =>
  (props.rows ?? []).reduce((n, r) => n + r.months.filter((m) => m != null).length, 0)
)
</script>

<template>
  <div class="monthly-heatmap" :class="{ dense }">
    <div class="hm-head">
      <span class="hm-title">月度收益热力图</span>
      <span class="hm-sub">{{ totalMonths }} 个月<template v-if="hiddenYears">（仅显示最近 {{ visibleRows.length }} 年）</template></span>
    </div>
    <div v-if="visibleRows.length" class="hm-scroll">
      <div class="hm-grid" :style="{ gridTemplateColumns: `56px repeat(12, minmax(0, 1fr))` }">
        <div class="hm-corner" />
        <div v-for="m in MONTHS" :key="m" class="hm-month">{{ m }}</div>
        <template v-for="row in visibleRows" :key="row.year">
          <div class="hm-year">{{ row.year }}</div>
          <div
            v-for="(cell, idx) in row.months"
            :key="`${row.year}-${idx}`"
            class="hm-cell"
            :style="cellStyle(cell)"
            :title="cellTitle(row.year, idx, cell)"
          >
            {{ cellText(cell) }}
          </div>
        </template>
      </div>
    </div>
    <div v-else class="hm-empty">净值数据不足，至少要跨两个月才能算月收益</div>
    <div v-if="visibleRows.length" class="hm-legend">
      <span class="lg-item"><i class="sw sw-up" />盈利</span>
      <span class="lg-item"><i class="sw sw-flat" />0 附近</span>
      <span class="lg-item"><i class="sw sw-down" />亏损</span>
      <span class="lg-note">单位 %，颜色越深幅度越大；空白格表示该月无数据</span>
    </div>
  </div>
</template>

<style scoped>
.monthly-heatmap {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.hm-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.hm-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.hm-sub {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
.hm-scroll {
  overflow-x: auto;
}
.hm-grid {
  display: grid;
  gap: 3px;
  min-width: 640px;
}
.hm-corner {
  width: 56px;
}
.hm-month {
  text-align: center;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  padding-bottom: 2px;
}
.hm-year {
  display: flex;
  align-items: center;
  font-size: var(--kk-font-size-sm);
  font-variant-numeric: tabular-nums;
  color: var(--kk-text-tertiary);
}
.hm-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 26px;
  border-radius: var(--kk-radius-xs);
  font-size: var(--kk-font-size-xs);
  font-variant-numeric: tabular-nums;
  color: var(--kk-text-primary);
  cursor: default;
  transition: filter 150ms ease;
}
.hm-cell:hover {
  filter: brightness(1.15);
}
.dense .hm-cell {
  height: 24px;
  font-size: var(--kk-font-size-xs);
}
.hm-empty {
  padding: 24px 0;
  text-align: center;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
.hm-legend {
  display: flex;
  align-items: center;
  gap: 14px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  flex-wrap: wrap;
}
.lg-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.sw {
  width: 10px;
  height: 10px;
  border-radius: var(--kk-radius-tag);
  display: inline-block;
}
.sw-up {
  background: var(--kk-a-red-500);
}
.sw-flat {
  background: var(--kk-a-slate-240);
}
.sw-down {
  background: var(--kk-a-green2-500);
}
.lg-note {
  color: var(--kk-text-muted);
}
</style>
