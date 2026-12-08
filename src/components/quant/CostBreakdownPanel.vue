<script setup lang="ts">
import { computed } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { useAppStore } from '@/stores/app'
import { fmtPct, fmtWan, type CostStats } from '@/utils/backtestAnalytics'

const props = defineProps<{ stats: CostStats }>()

const app = useAppStore()
const isLight = computed(() => app.theme === 'light')

const palette = computed(() =>
  isLight.value
    ? ['#E9A97C', '#D98A8A', '#7FA8DC', '#9CA3AF']
    : ['#C08850', '#C9736F', '#5F8FC4', '#6B7280']
)

const items = computed(() => (props.stats.breakdown ?? []).filter((b) => b.amount > 0))
const hasCost = computed(() => props.stats.costTotal > 0)

const donutOption = computed(() => ({
  backgroundColor: 'transparent',
  tooltip: {
    trigger: 'item',
    formatter: (p: { name: string; value: number; percent: number }) =>
      `${p.name}<br/>${(p.value / 10000).toFixed(2)} 万（${p.percent.toFixed(1)}%）`,
  },
  series: [
    {
      type: 'pie',
      radius: ['48%', '72%'],
      center: ['50%', '50%'],
      avoidLabelOverlap: true,
      label: { show: false },
      labelLine: { show: false },
      itemStyle: { borderWidth: 0 },
      data: items.value.map((b, i) => ({
        name: b.label,
        value: b.amount,
        itemStyle: { color: palette.value[i % palette.value.length] },
      })),
    },
  ],
}))

const totalWan = computed(() => fmtWan(props.stats.costTotal))

const summary = computed(() => [
  { label: '总交易费用（实扣佣金）', value: fmtWan(props.stats.fee) },
  { label: '毛盈利', value: fmtWan(props.stats.grossProfit) },
  { label: '净盈利', value: fmtWan(props.stats.netProfit) },
  { label: '成本占毛利', value: fmtPct(props.stats.costRatio, 1) },
  { label: '累计成交额', value: fmtWan(props.stats.turnover) },
  { label: '成交笔数', value: `${props.stats.trades} 笔` },
])

function ratioWidth(v: number): string {
  return `${Math.max(0, Math.min(100, v))}%`
}
</script>

<template>
  <div class="cost-breakdown">
    <div class="cb-head">
      <span class="cb-title">费用结构分析</span>
      <span class="cb-sub">真实扣费与模型估算分开标注</span>
    </div>

    <div class="cb-body">
      <div class="cb-donut">
        <v-chart v-if="hasCost" :option="donutOption" autoresize class="donut" />
        <div v-else class="donut-empty">无逐笔成交，成本结构不可拆</div>
        <div class="donut-center">
          <span class="dc-label">成本合计</span>
          <span class="dc-value">{{ totalWan }}</span>
        </div>
      </div>

      <ul class="cb-list">
        <li v-for="item in stats.breakdown" :key="item.key" class="cb-row">
          <div class="row-top">
            <span class="row-label">
              <i class="dot" :class="item.source === 'broker' ? 'dot-broker' : 'dot-model'" />
              {{ item.label }}
            </span>
            <span class="row-value">
              {{ fmtWan(item.amount) }}
              <em class="row-ratio">{{ item.ratio.toFixed(1) }}%</em>
            </span>
          </div>
          <div class="bar-track">
            <div
              class="bar-fill"
              :class="item.source === 'broker' ? 'fill-broker' : 'fill-model'"
              :style="{ width: ratioWidth(item.ratio) }"
            />
          </div>
          <span class="row-badge" :class="item.source === 'broker' ? 'badge-real' : 'badge-est'">
            {{ item.source === 'broker' ? '实扣' : '估算' }}
          </span>
        </li>
      </ul>
    </div>

    <dl class="cb-summary">
      <div v-for="row in summary" :key="row.label" class="sum-row">
        <dt>{{ row.label }}</dt>
        <dd>{{ row.value }}</dd>
      </div>
    </dl>

    <ul class="cb-notes">
      <li v-for="note in stats.notes" :key="note">{{ note }}</li>
    </ul>
  </div>
</template>

<style scoped>
.cost-breakdown {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.cb-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.cb-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.cb-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.cb-body {
  display: grid;
  grid-template-columns: 168px 1fr;
  gap: 14px;
  align-items: start;
}
.cb-donut {
  position: relative;
  height: 168px;
}
.donut {
  width: 100%;
  height: 100%;
}
.donut-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  font-size: var(--kk-font-size-xs);
  line-height: 1.6;
  color: var(--kk-text-muted);
  text-align: center;
  border: 1px dashed var(--kk-border-subtle, var(--kk-a-w-120));
  border-radius: var(--kk-radius-sm);
}
.donut-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  pointer-events: none;
}
.dc-label {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.dc-value {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}
.cb-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.cb-row {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.row-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.row-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
}
.dot-broker {
  background: var(--kk-chart-1);
}
.dot-model {
  background: var(--kk-chart-1);
}
.row-value {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}
.row-ratio {
  margin-left: 6px;
  font-style: normal;
  color: var(--kk-text-muted);
}
.bar-track {
  height: 4px;
  border-radius: var(--kk-radius-2xs);
  background: var(--kk-bg-hover, var(--kk-a-w-060));
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  border-radius: var(--kk-radius-2xs);
  transition: width 200ms ease;
}
.fill-broker {
  background: var(--kk-chart-1);
}
.fill-model {
  background: var(--kk-chart-1);
}
.row-badge {
  position: absolute;
  right: 0;
  top: -1px;
  transform: translateY(-100%);
  font-size: var(--kk-font-size-2xs);
  padding: 0 4px;
  border-radius: var(--kk-radius-tag);
  opacity: 0;
}
.badge-real {
  background: var(--kk-a-bronze-160);
  color: var(--kk-chart-1);
}
.badge-est {
  background: var(--kk-a-steel-160);
  color: var(--kk-chart-1);
}
.cb-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 6px 14px;
  margin: 4px 0 0;
  padding-top: 8px;
  border-top: 1px solid var(--kk-border-subtle, var(--kk-a-w-080));
}
.sum-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
}
.sum-row dt {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.sum-row dd {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}
.cb-notes {
  margin: 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.7;
  color: var(--kk-text-muted);
}
</style>
