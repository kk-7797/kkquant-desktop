<template>
  <div class="screener-charts" v-if="hasData">
    <div class="chart-row">
      <!-- ① 行业分布饼图 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><OfficeBuilding /></el-icon>行业分布
        </div>
        <v-chart v-if="hasIndustry" :option="industryPieOption" autoresize style="width:100%;height:260px" />
        <StateBlock v-else type="empty" title="无行业数据" />
      </div>

      <!-- ② PE 分布直方图 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><DataAnalysis /></el-icon>PE 分布
        </div>
        <v-chart v-if="hasPe" :option="peHistogramOption" autoresize style="width:100%;height:260px" />
        <StateBlock v-else type="empty" title="无 PE 数据" />
      </div>
    </div>

    <!-- ③ 涨跌幅排行柱状图 -->
    <div class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><TrendCharts /></el-icon>涨跌幅排行（Top 15）
      </div>
      <v-chart v-if="hasChangePct" :option="changePctBarOption" autoresize style="width:100%;height:240px" />
      <StateBlock v-else type="empty" title="无涨跌幅数据" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { OfficeBuilding, DataAnalysis, TrendCharts } from '@element-plus/icons-vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { chartColors } from '@/config/echarts'
import { FINANCE_COLORS } from '@/utils/tradingTheme'
import StateBlock from '@/components/common/StateBlock.vue'

interface ScreenItem {
  thscode: string
  snapshot?: {
    name?: string
    price?: number
    changePct?: number
    pe?: number
    pb?: number
    industry?: string
  }
}

const props = defineProps<{
  resultList: ScreenItem[]
}>()

const hasData = computed(() => props.resultList.length > 0)

// ── ① 行业分布饼图 ──────────────────────────────────────────
const hasIndustry = computed(() =>
  props.resultList.some(r => r.snapshot?.industry)
)

const industryPieOption = computed(() => {
  const counts: Record<string, number> = {}
  for (const r of props.resultList) {
    const ind = r.snapshot?.industry || '未分类'
    counts[ind] = (counts[ind] ?? 0) + 1
  }
  const data = Object.entries(counts)
    .map(([name, value]) => ({ value, name }))
    .sort((a, b) => b.value - a.value)
    .slice(0, 8) // top 8 industries

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { type: 'scroll', bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
    series: [{
      type: 'pie',
      radius: ['35%', '60%'],
      center: ['50%', '42%'],
      itemStyle: { borderRadius: 5, borderColor: '#fff', borderWidth: 2 },
      label: { show: true, formatter: '{b}\n{c}', fontSize: 10 },
      data,
    }],
  }
})

// ── ② PE 分布直方图 ──────────────────────────────────────────
const hasPe = computed(() =>
  props.resultList.some(r => r.snapshot?.pe != null && r.snapshot.pe > 0)
)

const peHistogramOption = computed(() => {
  const peValues = props.resultList
    .map(r => r.snapshot?.pe)
    .filter((v): v is number => v != null && v > 0 && v < 200) // filter outliers
    .sort((a, b) => a - b)

  if (peValues.length === 0) return {}

  // Create bins
  const binCount = 8
  const min = peValues[0]
  const max = peValues[peValues.length - 1]
  const binSize = Math.max((max - min) / binCount, 1)
  const bins: { range: string; count: number }[] = []
  for (let i = 0; i < binCount; i++) {
    const lo = min + i * binSize
    const hi = lo + binSize
    const count = peValues.filter(v => v >= lo && (i === binCount - 1 ? v <= hi : v < hi)).length
    bins.push({ range: `${lo.toFixed(0)}-${hi.toFixed(0)}`, count })
  }

  return {
    tooltip: { trigger: 'axis', formatter: '{b}: {c} 只' },
    grid: { left: '3%', right: '4%', bottom: '10%', top: '8%', containLabel: true },
    xAxis: { type: 'category', data: bins.map(b => b.range), axisLabel: { fontSize: 11 } },
    yAxis: { type: 'value', minInterval: 1 },
    series: [{
      type: 'bar',
      data: bins.map((b, i) => ({
        value: b.count,
        itemStyle: {
          color: {
            type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: chartColors[i % chartColors.length] },
              { offset: 1, color: `${chartColors[i % chartColors.length]  }80` },
            ],
          },
          borderRadius: [4, 4, 0, 0],
        },
      })),
      barWidth: '60%',
      label: { show: true, position: 'top', fontSize: 11 },
    }],
  }
})

// ── ③ 涨跌幅排行柱状图 ──────────────────────────────────────
const hasChangePct = computed(() =>
  props.resultList.some(r => r.snapshot?.changePct != null)
)

const changePctBarOption = computed(() => {
  const sorted = props.resultList
    .map(r => ({
      name: r.snapshot?.name || r.thscode,
      changePct: r.snapshot?.changePct ?? 0,
    }))
    .filter(d => d.changePct !== 0)
    .sort((a, b) => Math.abs(b.changePct) - Math.abs(a.changePct))
    .slice(0, 15)
    .reverse() // reverse for horizontal display

  return {
    tooltip: { trigger: 'axis', formatter: (p: any) => `${p[0].name}: ${p[0].value > 0 ? '+' : ''}${p[0].value}%` },
    grid: { left: '3%', right: '8%', bottom: '5%', top: '5%', containLabel: true },
    xAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
    yAxis: { type: 'category', data: sorted.map(d => d.name), axisLabel: { fontSize: 11 } },
    series: [{
      type: 'bar',
      data: sorted.map(d => ({
        value: d.changePct,
        itemStyle: {
          color: d.changePct >= 0 ? FINANCE_COLORS.up : FINANCE_COLORS.down,
          borderRadius: d.changePct >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4],
        },
      })),
      barWidth: '50%',
      label: {
        show: true,
        position: 'right',
        fontSize: 11,
        formatter: (p: any) => `${p.value > 0 ? '+' : ''}${p.value}%`,
      },
    }],
  }
})
</script>

<style scoped>
.screener-charts { display: flex; flex-direction: column; gap: 16px; margin-bottom: 16px; }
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
