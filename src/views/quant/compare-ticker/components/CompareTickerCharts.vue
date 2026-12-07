<template>
  <div class="compare-charts" v-if="hasData">
    <div class="chart-row">
      <!-- ① 多标的雷达对比图 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><Aim /></el-icon>多维度雷达对比
        </div>
        <v-chart v-if="radarData.length > 0" :option="radarOption" autoresize style="width:100%;height:300px" />
        <StateBlock v-else type="empty" title="数据不足" />
      </div>

      <!-- ② 涨跌幅对比柱状图 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><TrendCharts /></el-icon>涨跌幅对比
        </div>
        <v-chart v-if="hasChangePct" :option="changePctOption" autoresize style="width:100%;height:300px" />
        <StateBlock v-else type="empty" title="无涨跌幅数据" />
      </div>
    </div>

    <!-- ③ 指标分组柱状图 -->
    <div class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><DataAnalysis /></el-icon>核心指标对比
      </div>
      <v-chart v-if="hasMetrics" :option="groupedBarOption" autoresize style="width:100%;height:280px" />
      <StateBlock v-else type="empty" title="无指标数据" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Aim, TrendCharts, DataAnalysis } from '@element-plus/icons-vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { chartColors } from '@/config/echarts'
import StateBlock from '@/components/common/StateBlock.vue'
import { FINANCE_COLORS } from '@/utils/tradingTheme'

interface Snapshot {
  thscode?: string
  snapshot?: {
    name?: string
    price?: number
    pe?: number
    pb?: number
    changePct?: number
    volume?: number
  }
  error?: string
}

const props = defineProps<{
  result: Record<string, any> | null
}>()

const snapshots = computed<Snapshot[]>(() => props.result?.snapshots || [])
const hasData = computed(() => snapshots.value.length > 0)

const validSnaps = computed(() =>
  snapshots.value.filter(s => s.snapshot != null && !s.error)
)

const tickerNames = computed(() =>
  validSnaps.value.map(s => s.snapshot?.name || s.thscode || '')
)

// ── ① 雷达对比图 ────────────────────────────────────────────
// Normalize each metric to 0-100 for radar comparison
const radarMetrics = ['pe', 'pb', 'changePct', 'volume']
const radarLabels: Record<string, string> = {
  pe: 'PE',
  pb: 'PB',
  changePct: '涨跌幅',
  volume: '成交量',
}

const radarData = computed(() => {
  if (validSnaps.value.length < 2) return []

  // Find max for each metric (for normalization)
  const maxes: Record<string, number> = {}
  for (const m of radarMetrics) {
    const vals = validSnaps.value
      .map(s => Math.abs(Number((s.snapshot as any)?.[m]) || 0))
      .filter(v => v > 0)
    maxes[m] = vals.length > 0 ? Math.max(...vals) : 1
  }

  return validSnaps.value.map((s, i) => ({
    name: s.snapshot?.name || s.thscode,
    color: chartColors[i % chartColors.length],
    values: radarMetrics.map(m => {
      const v = Math.abs(Number((s.snapshot as any)?.[m]) || 0)
      return maxes[m] > 0 ? Math.round((v / maxes[m]) * 100) : 0
    }),
  }))
})

const radarOption = computed(() => ({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
  radar: {
    indicator: radarMetrics.map(m => ({ name: radarLabels[m], max: 100 })),
    center: ['50%', '48%'],
    radius: '60%',
    axisName: { fontSize: 11 },
  },
  series: [{
    type: 'radar',
    data: radarData.value.map(d => ({
      value: d.values,
      name: d.name,
      itemStyle: { color: d.color },
      areaStyle: { opacity: 0.15 },
    })),
  }],
}))

// ── ② 涨跌幅对比柱状图 ──────────────────────────────────────
const hasChangePct = computed(() =>
  validSnaps.value.some(s => s.snapshot?.changePct != null)
)

const changePctOption = computed(() => {
  const data = validSnaps.value.map(s => ({
    name: s.snapshot?.name || s.thscode || '',
    value: s.snapshot?.changePct ?? 0,
  }))

  return {
    tooltip: { trigger: 'axis', formatter: (p: any) => `${p[0].name}: ${p[0].value > 0 ? '+' : ''}${p[0].value}%` },
    grid: { left: '3%', right: '4%', bottom: '15%', top: '8%', containLabel: true },
    xAxis: {
      type: 'category',
      data: data.map(d => d.name),
      axisLabel: { fontSize: 11, rotate: data.length > 5 ? 30 : 0 },
    },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
    series: [{
      type: 'bar',
      data: data.map(d => ({
        value: d.value,
        itemStyle: {
          color: d.value >= 0 ? FINANCE_COLORS.up : FINANCE_COLORS.down,
          borderRadius: d.value >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4],
        },
      })),
      barWidth: '40%',
      label: {
        show: true,
        position: 'top',
        fontSize: 11,
        formatter: (p: any) => `${p.value > 0 ? '+' : ''}${p.value}%`,
      },
    }],
  }
})

// ── ③ 核心指标分组柱状图 ────────────────────────────────────
const barMetrics = [
  { key: 'price', label: '最新价' },
  { key: 'pe', label: 'PE' },
  { key: 'pb', label: 'PB' },
]
const hasMetrics = computed(() =>
  validSnaps.value.some(s => s.snapshot?.price != null || s.snapshot?.pe != null)
)

const groupedBarOption = computed(() => {
  const names = tickerNames.value
  // Normalize each metric independently for readability
  const series = barMetrics.map((metric, mi) => {
    const vals = validSnaps.value.map(s => Number((s.snapshot as any)?.[metric.key]) || 0)
    const max = Math.max(...vals.map(Math.abs), 1)
    return {
      name: metric.label,
      type: 'bar',
      data: vals.map(v => Math.round((v / max) * 100)),
      itemStyle: { color: chartColors[mi], borderRadius: [4, 4, 0, 0] },
      barGap: '10%',
    }
  })

  return {
    tooltip: {
      trigger: 'axis',
      formatter: (params: any) => {
        let html = `${params[0].name}<br/>`
        params.forEach((p: any) => {
          const origVal = (validSnaps.value[p.dataIndex]?.snapshot as any)?.[barMetrics[p.seriesIndex].key]
          html += `${p.marker}${p.seriesName}: ${origVal ?? '-'}<br/>`
        })
        return html
      },
    },
    legend: { bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
    grid: { left: '3%', right: '4%', bottom: '12%', top: '8%', containLabel: true },
    xAxis: {
      type: 'category',
      data: names,
      axisLabel: { fontSize: 11, rotate: names.length > 5 ? 30 : 0 },
    },
    yAxis: { type: 'value', axisLabel: { formatter: '{value}%' }, name: '归一化' },
    series,
  }
})
</script>

<style scoped>
.compare-charts { display: flex; flex-direction: column; gap: 16px; margin-bottom: 16px; }
.chart-row { display: flex; gap: 16px; }
.chart-card { flex: 1; background: var(--el-bg-color, #fff); border-radius: var(--kk-radius-sm); padding: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }
.chart-section { background: var(--el-bg-color, #fff); border-radius: var(--kk-radius-sm); padding: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }
.chart-title {
  font-size: var(--kk-font-size-base); font-weight: 600; margin-bottom: 4px;
  color: var(--el-text-color-primary, #303133);
  display: flex; align-items: center; gap: 6px;
}
.title-icon { color: var(--accent, #4D6BFE); flex-shrink: 0; }
</style>
