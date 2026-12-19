<script setup lang="ts">
/**
 * 回测收益率图（两种口径，同一个数据源）：
 * - `mode="strategy"`：只画策略的累计收益率（%）；
 * - `mode="compare"`：策略 vs 基准的累计收益率（%），并给出超额。
 *
 * 两条线各自以自己的起点归一化（见 utils/backtest-returns），
 * 不把「元」和「指数点位」画在一个轴上。
 */
import { computed } from 'vue'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkLineComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import VChart from 'vue-echarts'
import { buildReturnSeries, excessReturn, formatPct, lastFinite } from '@/utils/backtest-returns'

interface ReturnCurvePoint {
  date: string
  equity: number
  benchmark?: number | null
}

use([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkLineComponent, CanvasRenderer])

const props = defineProps<{
  curve: ReturnCurvePoint[]
  mode: 'strategy' | 'compare'
  benchmarkName?: string
}>()

const series = computed(() => buildReturnSeries(props.curve))
const dates = computed(() => props.curve.map((p) => p.date))

const title = computed(() =>
  props.mode === 'strategy' ? '回测收益率曲线' : '基准收益对比'
)

const note = computed(() => {
  const s = lastFinite(series.value.strategy)
  if (props.mode === 'strategy') {
    return `策略区间 ${formatPct(s)}`
  }
  const b = lastFinite(series.value.benchmark)
  const ex = excessReturn(series.value)
  return `策略 ${formatPct(s)} · ${props.benchmarkName || '基准'} ${formatPct(b)} · 超额 ${formatPct(ex)}`
})

const hasData = computed(() =>
  props.mode === 'strategy' ? series.value.strategy.length > 0 : series.value.hasBenchmark
)

const option = computed(() => {
  const pctFmt = (v: unknown) => (typeof v === 'number' ? `${v.toFixed(2)}%` : '—')
  const nameOfBenchmark = props.benchmarkName || '基准'
  const strategySeries = {
    name: '策略收益率',
    type: 'line' as const,
    showSymbol: false,
    smooth: false,
    data: series.value.strategy,
    lineStyle: { color: '#3b82f6', width: 1.6 },
    areaStyle: { color: 'rgba(59,130,246,0.12)' },
    markLine: {
      silent: true,
      symbol: 'none',
      label: { show: false },
      lineStyle: { color: 'rgba(255,255,255,0.18)', type: 'dashed', width: 1 },
      data: [{ yAxis: 0 }],
    },
  }
  const seriesList =
    props.mode === 'compare'
      ? [
          strategySeries,
          {
            name: `${nameOfBenchmark}收益率`,
            type: 'line' as const,
            showSymbol: false,
            data: series.value.benchmark,
            lineStyle: { color: '#9ca3af', width: 1.4, type: 'dashed' },
          },
        ]
      : [strategySeries]

  return {
    backgroundColor: 'transparent',
    grid: { left: 52, right: 18, top: props.mode === 'compare' ? 34 : 16, bottom: 44 },
    tooltip: {
      trigger: 'axis',
      valueFormatter: pctFmt,
    },
    legend:
      props.mode === 'compare'
        ? { data: ['策略收益率', `${nameOfBenchmark}收益率`], textStyle: { color: '#9ca3af' }, top: 0, left: 0 }
        : undefined,
    xAxis: {
      type: 'category',
      data: dates.value,
      axisLabel: { color: '#6b7280', showMaxLabel: true, interval: Math.max(0, Math.floor(dates.value.length / 6)) },
      axisLine: { lineStyle: { color: '#2C2C2E' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      axisLabel: { color: '#6b7280', formatter: (v: number) => `${v.toFixed(0)}%` },
      splitLine: { lineStyle: { color: '#2C2C2E' } },
    },
    dataZoom: [{ type: 'inside' }],
    series: seriesList,
  }
})
</script>

<template>
  <div class="rc">
    <div class="rc-head">
      <span class="rc-title">{{ title }}</span>
      <span class="rc-note">{{ note }}</span>
    </div>
    <VChart v-if="hasData" class="rc-chart" :option="option" autoresize />
    <div v-else class="rc-empty">
      <template v-if="mode === 'compare'">
        这条回测没有基准净值序列（未配置基准或基准行情缺失），算不出「同期买入持有」基准与超额收益。
      </template>
      <template v-else>净值起点是 0，算不出收益率。</template>
    </div>
  </div>
</template>

<style scoped>
.rc {
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
  padding: 10px 12px 6px;
}

.rc-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 2px;
}

.rc-title {
  font-size: var(--kk-font-size-sm);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.rc-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  font-family: var(--kk-font-mono);
}

.rc-chart {
  height: 240px;
}

.rc-empty {
  padding: 18px 4px 22px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-faint, var(--kk-text-muted));
}
</style>
