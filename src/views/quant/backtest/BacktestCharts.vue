<template>
  <div class="backtest-charts">
    <!-- ① 净值+回撤双轴图 -->
    <div class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><DataLine /></el-icon><TermBubble term="net_value">净值</TermBubble>曲线 &amp; <TermBubble term="max_drawdown">回撤</TermBubble>双轴图
      </div>
      <div class="chart-desc">左轴：策略<TermBubble term="net_value">净值</TermBubble> | 右轴：<TermBubble term="max_drawdown">回撤</TermBubble>幅度（%）</div>
      <v-chart :option="equityDrawdownOption" autoresize style="width:100%;height:360px" />
    </div>

    <!-- ①-b 基准收益对比：策略/基准各自按起点归一化为累计收益率，并标出超额 -->
    <BacktestReturnChart :curve="equityData" mode="compare" />

    <!-- ② 月度收益热力图 -->
    <div class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><HotWater /></el-icon>月度收益热力图
      </div>
      <div class="chart-desc">按年×月统计收益率，红色为正、绿色为负</div>
      <v-chart v-if="monthlyHeatmapData.length" :option="monthlyHeatmapOption" autoresize style="width:100%;height:300px" />
      <StateBlock v-else type="empty" title="净值数据不足" description="无法计算月度收益" />
    </div>

    <!-- ③ 风险雷达图 -->
    <div class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><Aim /></el-icon>风险调整收益雷达图
      </div>
      <div class="chart-desc">多维度评估策略风险调整收益能力</div>
      <v-chart v-if="radarData.length" :option="radarOption" autoresize style="width:100%;height:340px" />
      <StateBlock v-else type="empty" title="暂无风险指标数据" />
    </div>

    <!-- ④ 交易散点图 -->
    <div class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><TrendCharts /></el-icon>交易<TermBubble term="signal">信号</TermBubble>散点图
      </div>
      <div class="chart-desc">在<TermBubble term="net_value">净值</TermBubble>曲线上标注买入（红）和卖出（绿）<TermBubble term="signal">信号</TermBubble>点</div>
      <v-chart v-if="scatterData.length" :option="scatterOption" autoresize style="width:100%;height:360px" />
      <StateBlock v-else type="empty" title="暂无交易信号数据" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { DataLine, HotWater, Aim, TrendCharts } from '@element-plus/icons-vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import StateBlock from '@/components/common/StateBlock.vue'
import TermBubble from '@/components/common/TermBubble.vue'
import BacktestReturnChart from '@/components/agent/BacktestReturnChart.vue'
import { FINANCE_COLORS, hexToRgba } from '@/utils/tradingTheme'

// ── Props ─────────────────────────────────────────────────────
interface EquityPoint {
  date: string
  equity: number
  nav?: number
  benchmark?: number | null
}

interface SignalRow {
  date: string
  symbol?: string
  action?: string
  price?: number
  quantity?: number
  reason?: string
}

interface Metrics {
  totalReturn?: number
  annualReturn?: number
  sharpeRatio?: number
  maxDrawdown?: number
  winRate?: number
  totalTrades?: number
  profitFactor?: number
  calmarRatio?: number
  sortinoRatio?: number
  sortino?: number
  informationRatio?: number
  annualVolatility?: number
  payoffRatio?: number
  monthlyWinRate?: number
  avgHoldingDays?: number
  stabilityRatio?: number
  [key: string]: unknown
}

const props = defineProps<{
  equityData: EquityPoint[]
  signals: SignalRow[]
  metrics: Metrics | null
}>()

// ── ① 净值+回撤双轴图 ────────────────────────────────────────
const equityDrawdownOption = computed(() => {
  const data = props.equityData
  if (!data.length) return {}

  const dates = data.map(d => d.date)
  const navValues = data.map(d => d.nav ?? d.equity)

  // 计算回撤序列：drawdown_i = (nav_i / runningMax_i - 1) * 100
  let runningMax = navValues[0]
  const drawdownValues = navValues.map(v => {
    if (v > runningMax) runningMax = v
    return ((v / runningMax) - 1) * 100
  })

  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      formatter: (params: any[]) => {
        let html = `${params[0].name}<br/>`
        params.forEach(p => {
          if (p.value != null) {
            const val = p.seriesName === '回撤(%)' ? `${Number(p.value).toFixed(2)}%` : Number(p.value).toFixed(4)
            html += `<span style="color:${p.color}">●</span> ${p.seriesName}: ${val}<br/>`
          }
        })
        return html
      }
    },
    legend: {
      top: 0, textStyle: { color: '#909399', fontSize: 12 }, itemWidth: 14,
      data: ['策略净值', '回撤(%)']
    },
    grid: { top: 36, right: 64, bottom: 32, left: 56 },
    xAxis: {
      type: 'category', data: dates, boundaryGap: false,
      axisLine: { lineStyle: { color: '#E4E7ED' } },
      axisLabel: { fontSize: 11, color: '#909399' }
    },
    yAxis: [
      {
        name: '净值', type: 'value', scale: true,
        splitLine: { lineStyle: { color: '#F5F7FA', type: 'dashed' } },
        axisLabel: { fontSize: 11, color: '#909399' }
      },
      {
        name: '回撤(%)', type: 'value', max: 0,
        splitLine: { show: false },
        axisLabel: { fontSize: 11, color: '#f56c6c', formatter: '{value}%' }
      }
    ],
    series: [
      {
        name: '策略净值', type: 'line', data: navValues, smooth: true,
        lineStyle: { width: 2, color: '#4D6BFE' }, itemStyle: { color: '#4D6BFE' },
        areaStyle: {
          color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [{ offset: 0, color: 'rgba(77,107,254,0.18)' }, { offset: 1, color: 'rgba(77,107,254,0.01)' }]
          }
        }
      },
      {
        name: '回撤(%)', type: 'line', data: drawdownValues, yAxisIndex: 1,
        smooth: true, showSymbol: false,
        lineStyle: { width: 1.5, color: '#f56c6c' }, itemStyle: { color: '#f56c6c' },
        areaStyle: {
          color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [{ offset: 0, color: 'rgba(245,108,108,0.01)' }, { offset: 1, color: 'rgba(245,108,108,0.22)' }]
          }
        }
      }
    ]
  }
})

// ── ② 月度收益热力图 ────────────────────────────────────────
const monthlyHeatmapData = computed(() => {
  const data = props.equityData
  if (data.length < 2) return []

  // 按年月分组合并月末净值
  const monthlyNav: Record<string, { year: number; month: number; nav: number }> = {}
  for (const point of data) {
    const nav = point.nav ?? point.equity
    const parts = point.date.split('-')
    if (parts.length < 2) continue
    const year = parseInt(parts[0])
    const month = parseInt(parts[1])
    if (isNaN(year) || isNaN(month)) continue
    const key = `${year}-${month}`
    monthlyNav[key] = { year, month, nav }
  }

  // 计算月度收益率
  const keys = Object.keys(monthlyNav).sort()
  const returns: { year: number; month: number; ret: number }[] = []
  let prevNav: number | null = null
  for (const key of keys) {
    const item = monthlyNav[key]
    if (prevNav !== null && prevNav > 0) {
      returns.push({ year: item.year, month: item.month, ret: (item.nav / prevNav - 1) * 100 })
    }
    prevNav = item.nav
  }

  if (!returns.length) return []

  // 转为 heatmap data: [yearIndex, monthIndex, value]
  const years = [...new Set(returns.map(r => r.year))].sort()
  const result: [number, number, number][] = []
  for (const r of returns) {
    const yi = years.indexOf(r.year)
    const mi = r.month - 1 // 0-11
    result.push([mi, yi, parseFloat(r.ret.toFixed(2))])
  }
  return result
})

const monthlyHeatmapOption = computed(() => {
  const data = monthlyHeatmapData.value
  if (!data.length) return {}

  const years = [...new Set(props.equityData.map(d => parseInt(d.date.split('-')[0])).filter(y => !isNaN(y)))].sort()
  const months = ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月']

  // 找最大绝对值用于对称 visualMap
  const maxAbs = Math.max(...data.map(d => Math.abs(d[2])), 5)

  return {
    backgroundColor: 'transparent',
    tooltip: {
      position: 'top',
      formatter: (params: any) => `${years[params.value[1]]}年${months[params.value[0]]}<br/>收益: <b>${params.value[2]}%</b>`
    },
    grid: { top: 10, right: 24, bottom: 24, left: 48 },
    xAxis: {
      type: 'category', data: months, splitArea: { show: true },
      axisLabel: { fontSize: 11, color: '#909399' }
    },
    yAxis: {
      type: 'category', data: years.map(String), splitArea: { show: true },
      axisLabel: { fontSize: 11, color: '#909399' }
    },
    visualMap: {
      min: -maxAbs, max: maxAbs, calculable: true, orient: 'horizontal',
      left: 'center', bottom: 0,
      textStyle: { color: '#909399', fontSize: 11 },
      inRange: { color: [FINANCE_COLORS.down, '#fde2e2', '#f5f7fa', '#e1f3d8', FINANCE_COLORS.up] }
    },
    series: [{
      type: 'heatmap', data,
      label: { show: true, fontSize: 10, formatter: (p: any) => `${p.value[2]}%` },
      emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.3)' } }
    }]
  }
})

// ── ③ 风险雷达图 ────────────────────────────────────────────
const radarData = computed(() => {
  const m = props.metrics
  if (!m) return []
  return [
    { name: '夏普比率', value: m.sharpeRatio ?? 0, max: 3, good: 1.5 },
    { name: '索提诺比率', value: m.sortinoRatio ?? m.sortino ?? 0, max: 3, good: 1.5 },
    { name: '卡尔马比率', value: m.calmarRatio ?? 0, max: 3, good: 1 },
    { name: '胜率', value: (m.winRate ?? 0) * 3, max: 3, good: 1.5, raw: `${((m.winRate ?? 0) * 100).toFixed(1)}%` },
    { name: '盈亏比', value: m.profitFactor ?? 0, max: 3, good: 1.5 },
    { name: '稳定性', value: m.stabilityRatio ?? 0, max: 1, good: 0.5 }
  ]
})

const radarOption = computed(() => {
  const data = radarData.value
  if (!data.length) return {}

  const indicators = data.map(d => ({ name: d.name, max: d.max }))
  const values = data.map(d => Math.max(0, Math.min(d.max, d.value)))
  const tooltipValues = data.map(d => d.raw ?? d.value.toFixed(2))

  return {
    backgroundColor: 'transparent',
    tooltip: {
      formatter: () => {
        let html = '风险指标<br/>'
        data.forEach((d, i) => {
          html += `<span style="color:var(--kk-brand)">●</span> ${d.name}: <b>${tooltipValues[i]}</b><br/>`
        })
        return html
      }
    },
    radar: {
      indicator: indicators,
      shape: 'polygon',
      splitNumber: 4,
      axisName: { color: '#606266', fontSize: 12 },
      splitLine: { lineStyle: { color: '#E4E7ED' } },
      splitArea: { areaStyle: { color: ['#fafafa', '#f5f7fa'] } },
      axisLine: { lineStyle: { color: '#E4E7ED' } }
    },
    series: [{
      type: 'radar',
      data: [{
        value: values,
        name: '策略指标',
        areaStyle: { color: 'rgba(77,107,254,0.2)' },
        lineStyle: { width: 2, color: '#4D6BFE' },
        itemStyle: { color: '#4D6BFE' }
      }]
    }]
  }
})

// ── ④ 交易散点图 ────────────────────────────────────────────
const scatterData = computed(() => {
  const {signals} = props
  if (!signals.length) return []
  return signals.map(s => ({
    date: s.date,
    action: s.action,
    price: s.price ?? 0,
    quantity: s.quantity ?? 0,
    symbol: s.symbol ?? ''
  }))
})

const scatterOption = computed(() => {
  const data = scatterData.value
  if (!data.length) return {}

  const dates = [...new Set(data.map(d => d.date))].sort()
  const buyPoints = data.filter(d => d.action === 'BUY').map(d => [dates.indexOf(d.date), d.price, d.quantity])
  const sellPoints = data.filter(d => d.action === 'SELL').map(d => [dates.indexOf(d.date), d.price, d.quantity])

  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p: any) => {
        const action = p.seriesName === '买入' ? 'BUY' : 'SELL'
        return `${dates[p.value[0]]}<br/><span style="color:${p.color}">●</span> ${action} @ ${p.value[1]?.toFixed(4)}<br/>数量: ${p.value[2]}`
      }
    },
    legend: {
      top: 0, textStyle: { color: '#909399', fontSize: 12 }, itemWidth: 14,
      data: ['买入', '卖出']
    },
    grid: { top: 36, right: 24, bottom: 32, left: 56 },
    xAxis: {
      type: 'category', data: dates, boundaryGap: true,
      axisLine: { lineStyle: { color: '#E4E7ED' } },
      axisLabel: { fontSize: 11, color: '#909399' }
    },
    yAxis: {
      type: 'value', scale: true,
      splitLine: { lineStyle: { color: '#F5F7FA', type: 'dashed' } },
      axisLabel: { fontSize: 11, color: '#909399' }
    },
    series: [
      {
        name: '买入', type: 'scatter', data: buyPoints,
        symbolSize: (val: any[]) => Math.max(8, Math.min(24, Math.sqrt(val[2] ?? 1) * 3)),
        itemStyle: { color: hexToRgba(FINANCE_COLORS.up, 0.8), borderColor: FINANCE_COLORS.up, borderWidth: 1 }
      },
      {
        name: '卖出', type: 'scatter', data: sellPoints,
        symbolSize: (val: any[]) => Math.max(8, Math.min(24, Math.sqrt(val[2] ?? 1) * 3)),
        itemStyle: { color: hexToRgba(FINANCE_COLORS.down, 0.8), borderColor: FINANCE_COLORS.down, borderWidth: 1 }
      }
    ]
  }
})
</script>

<style scoped>
.backtest-charts {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.chart-section {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  padding: 16px 12px 8px;
}

.chart-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--el-text-color-primary);
  margin-bottom: 4px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.title-icon { color: var(--accent); flex-shrink: 0; }

.chart-desc {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
</style>
