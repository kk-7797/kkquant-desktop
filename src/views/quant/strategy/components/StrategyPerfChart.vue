<template>
  <div class="strategy-perf-chart">
    <div v-if="loading" class="perf-loading">
      <el-skeleton :rows="6" animated />
    </div>

    <div v-else-if="!hasData" class="perf-empty">
      <StateBlock type="empty" title="暂无绩效数据" description="请先执行回测" />
    </div>

    <div v-else class="perf-content">
      <!-- 回测选择器 -->
      <div class="perf-selector">
        <el-select v-model="selectedTaskId" placeholder="选择回测任务" style="width: 280px" @change="loadPerfData" aria-label="选择回测任务">
          <el-option
            v-for="bt in completedBacktests"
            :key="bt.taskId"
            :label="`#${bt.taskId}  ${bt.startDate} ~ ${bt.endDate}`"
            :value="bt.taskId!"
          />
        </el-select>
        <el-tag v-if="currentMetrics" type="info" size="small" style="margin-left: 12px">
          初始资金 ¥{{ currentMetrics.initialCapital?.toLocaleString() ?? '-' }}
        </el-tag>
      </div>

      <!-- ① 净值/收益曲线 -->
      <div class="chart-section">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><DataLine /></el-icon>净值曲线 & 回撤
        </div>
        <v-chart :option="equityChartOption" autoresize style="width: 100%; height: 320px" />
      </div>

      <!-- ② 风险雷达图 + 关键指标 -->
      <div class="chart-row">
        <div class="chart-card">
          <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><Aim /></el-icon>风险调整收益雷达
        </div>
          <v-chart :option="radarChartOption" autoresize style="width: 100%; height: 300px" />
        </div>
        <div class="chart-card">
          <div class="chart-title">📋 核心绩效指标</div>
          <div class="metrics-grid">
            <div class="metric-item">
              <span class="metric-label">总收益率</span>
              <span class="metric-value" :class="metricClass(currentMetrics.totalReturn)">
                {{ fmtPct(currentMetrics.totalReturn) }}
              </span>
            </div>
            <div class="metric-item">
              <span class="metric-label">年化收益</span>
              <span class="metric-value" :class="metricClass(currentMetrics.annualReturn)">
                {{ fmtPct(currentMetrics.annualReturn) }}
              </span>
            </div>
            <div class="metric-item">
              <span class="metric-label">夏普比率</span>
              <span class="metric-value">{{ fmtNum(currentMetrics.sharpeRatio) }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">最大回撤</span>
              <span class="metric-value text-down">{{ fmtPct(currentMetrics.maxDrawdown) }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">卡玛比率</span>
              <span class="metric-value">{{ fmtNum(currentMetrics.calmarRatio) }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">胜率</span>
              <span class="metric-value">{{ fmtPct(currentMetrics.winRate) }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">盈亏比</span>
              <span class="metric-value">{{ fmtNum(currentMetrics.profitLossRatio) }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">交易次数</span>
              <span class="metric-value">{{ currentMetrics.totalTrades ?? '-' }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { chartColors } from '@/config/echarts'
import { DataLine, Aim } from '@element-plus/icons-vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { getBacktest, getBacktestEquity } from '@/api/modules/quant'

// ── Types ─────────────────────────────────────────────────────
interface BacktestTask {
  taskId?: number
  startDate?: string
  endDate?: string
  status?: string
  finishAt?: string
}
interface EquityPoint {
  date: string
  equity: number
  drawdown?: number
}
interface BacktestMetrics {
  initialCapital?: number
  totalReturn?: number
  annualReturn?: number
  sharpeRatio?: number
  maxDrawdown?: number
  calmarRatio?: number
  winRate?: number
  profitLossRatio?: number
  totalTrades?: number
  volatility?: number
  sortinoRatio?: number
  alpha?: number
  beta?: number
}

// ── Props ─────────────────────────────────────────────────────
const props = defineProps<{
  strategyId?: number
  backtests: BacktestTask[]
}>()

// ── State ─────────────────────────────────────────────────────
const loading = ref(false)
const selectedTaskId = ref<number | null>(null)
const equityData = ref<EquityPoint[]>([])
const currentMetrics = ref<BacktestMetrics>({})

const completedBacktests = computed(() =>
  (props.backtests || []).filter(b => b.status === 'DONE' && b.taskId)
)

const hasData = computed(() => completedBacktests.value.length > 0)

// ── Data Loading ──────────────────────────────────────────────
async function loadPerfData(taskId: number) {
  loading.value = true
  try {
    const [detailRes, equityRes] = await Promise.allSettled([
      getBacktest(taskId),
      getBacktestEquity(taskId),
    ])

    // Parse metrics from backtest detail
    if (detailRes.status === 'fulfilled') {
      const raw = (detailRes.value as any)?.data?.data ?? (detailRes.value as any)?.data?.data ?? {}
      currentMetrics.value = {
        initialCapital: raw.initialCapital ?? raw.initialCapitalAmount,
        totalReturn: raw.totalReturn ?? raw.totalReturnRate,
        annualReturn: raw.annualReturn ?? raw.annualizedReturn,
        sharpeRatio: raw.sharpeRatio ?? raw.sharpe,
        maxDrawdown: raw.maxDrawdown ?? raw.maxDrawdownRate,
        calmarRatio: raw.calmarRatio ?? raw.calmar,
        winRate: raw.winRate ?? raw.winRatePct,
        profitLossRatio: raw.profitLossRatio ?? raw.plRatio,
        totalTrades: raw.totalTrades ?? raw.tradeCount,
        volatility: raw.volatility ?? raw.annualVolatility,
        sortinoRatio: raw.sortinoRatio ?? raw.sortino,
        alpha: raw.alpha,
        beta: raw.beta,
      }
    }

    // Parse equity curve
    if (equityRes.status === 'fulfilled') {
      const raw = (equityRes.value as any)?.data?.data ?? (equityRes.value as any)?.data?.data ?? []
      if (Array.isArray(raw)) {
        equityData.value = raw.map((p: Record<string, unknown>) => ({
          date: String(p.date ?? p.time ?? p.ts ?? ''),
          equity: Number(p.equity ?? p.value ?? p.nav ?? 0),
          drawdown: p.drawdown != null ? Number(p.drawdown) : undefined,
        }))
      } else if (raw.equityCurve && Array.isArray(raw.equityCurve)) {
        equityData.value = raw.equityCurve.map((p: Record<string, unknown>) => ({
          date: String(p.date ?? p.time ?? ''),
          equity: Number(p.equity ?? p.value ?? 0),
          drawdown: p.drawdown != null ? Number(p.drawdown) : undefined,
        }))
      }
    }
  } catch (e) {
    console.warn('[策略绩效] 加载失败:', e)
  } finally {
    loading.value = false
  }
}

// Auto-select first completed backtest when backtests change
watch(() => props.backtests, (newList) => {
  const done = (newList || []).filter(b => b.status === 'DONE' && b.taskId)
  if (done.length > 0 && !selectedTaskId.value) {
    selectedTaskId.value = done[0].taskId!
    loadPerfData(done[0].taskId!)
  }
}, { immediate: true })

// ── ① Equity & Drawdown Chart ────────────────────────────────
const equityChartOption = computed(() => {
  const points = equityData.value
  if (points.length === 0) return {}

  const dates = points.map(p => p.date)
  const equities = points.map(p => p.equity)
  const drawdowns = points.map(p => p.drawdown ?? 0)

  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
    },
    legend: {
      data: ['净值曲线', '回撤'],
      top: 0,
    },
    grid: { left: '3%', right: '4%', bottom: '15%', top: '12%', containLabel: true },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { rotate: 30, fontSize: 11 },
    },
    yAxis: [
      {
        type: 'value',
        name: '净值',
        scale: true,
        axisLabel: { formatter: (v: number) => v >= 10000 ? `${(v / 10000).toFixed(1)}万` : v.toFixed(0) },
      },
      {
        type: 'value',
        name: '回撤%',
        max: 0,
        axisLabel: { formatter: '{value}%' },
      },
    ],
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      { type: 'slider', start: 0, end: 100, height: 20 },
    ],
    series: [
      {
        name: '净值曲线',
        type: 'line',
        data: equities,
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, color: chartColors[0] },
        areaStyle: {
          color: {
            type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: `${chartColors[0]  }40` },
              { offset: 1, color: `${chartColors[0]  }05` },
            ],
          },
        },
      },
      {
        name: '回撤',
        type: 'line',
        yAxisIndex: 1,
        data: drawdowns,
        symbol: 'none',
        lineStyle: { width: 1, color: chartColors[3] },
        areaStyle: { color: `${chartColors[3]  }20` },
      },
    ],
  }
})

// ── ② Risk Radar Chart ───────────────────────────────────────
const radarChartOption = computed(() => {
  const m = currentMetrics.value
  // Normalize values to 0-100 scale for radar
  const sharpe = clamp((m.sharpeRatio ?? 0) * 25, 0, 100)
  const calmar = clamp((m.calmarRatio ?? 0) * 20, 0, 100)
  const sortino = clamp((m.sortinoRatio ?? m.sharpeRatio ?? 0) * 22, 0, 100)
  const winRate = clamp(m.winRate ?? 0, 0, 100)
  const profitLoss = clamp((m.profitLossRatio ?? 0) * 33, 0, 100)
  const returnScore = clamp((m.totalReturn ?? 0) > 0 ? Math.min(100, (m.totalReturn ?? 0)) : 0, 0, 100)

  return {
    tooltip: {},
    radar: {
      indicator: [
        { name: '夏普比率', max: 100 },
        { name: '卡玛比率', max: 100 },
        { name: 'Sortino', max: 100 },
        { name: '胜率', max: 100 },
        { name: '盈亏比', max: 100 },
        { name: '收益得分', max: 100 },
      ],
      radius: '65%',
      splitNumber: 4,
      axisName: { fontSize: 12, color: '#606266' },
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            value: [sharpe, calmar, sortino, winRate, profitLoss, returnScore],
            name: '策略绩效',
            areaStyle: { color: `${chartColors[0]  }40` },
            lineStyle: { color: chartColors[0], width: 2 },
            itemStyle: { color: chartColors[0] },
          },
        ],
      },
    ],
  }
})

// ── Helpers ──────────────────────────────────────────────────
function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v))
}
function fmtPct(v?: number): string {
  if (v == null) return '-'
  return `${v.toFixed(2)}%`
}
function fmtNum(v?: number): string {
  if (v == null) return '-'
  return v.toFixed(3)
}
function metricClass(v?: number): string {
  if (v == null || v === 0) return ''
  return v > 0 ? 'text-up' : 'text-down'
}
</script>

<style scoped>
.strategy-perf-chart {
  min-height: 200px;
}
.perf-loading, .perf-empty {
  padding: 40px 0;
  display: flex;
  justify-content: center;
}
.perf-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.perf-selector {
  display: flex;
  align-items: center;
  margin-bottom: 4px;
}
.chart-section {
  background: var(--el-bg-color);
  border-radius: var(--kk-radius-sm);
  padding: 12px;
  box-shadow: 0 1px 4px var(--kk-a-b-060);
}
.chart-row {
  display: flex;
  gap: 16px;
}
.chart-card {
  flex: 1;
  background: var(--el-bg-color);
  border-radius: var(--kk-radius-sm);
  padding: 12px;
  box-shadow: 0 1px 4px var(--kk-a-b-060);
}
.chart-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  margin-bottom: 8px;
  color: var(--el-text-color-primary);
  display: flex; align-items: center; gap: 6px;
}
.title-icon { color: var(--accent); flex-shrink: 0; }
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
.metric-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  background: var(--kk-bg-content);
  border-radius: var(--kk-radius-control);
  border: 1px solid var(--kk-border);
}
.metric-label {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}
.metric-value {
  font-size: var(--kk-font-size-xl);
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.text-up { color: var(--kk-finance-up); }
.text-down { color: var(--kk-finance-down); }
</style>
