<script setup lang="ts">
import { computed } from 'vue'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import VChart from 'vue-echarts'
import type { BacktestResult } from '@kk/agent-core'

use([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer])

const props = defineProps<{ result: BacktestResult }>()

const option = computed(() => ({
  backgroundColor: 'transparent',
  grid: { left: 48, right: 16, top: 30, bottom: 40 },
  tooltip: { trigger: 'axis' },
  legend: { data: ['策略权益', '基准'], textStyle: { color: '#9ca3af' }, top: 0 },
  xAxis: {
    type: 'category',
    data: props.result.equityCurve.map((e) => e.date),
    axisLabel: {
      color: '#6b7280',
      showMaxLabel: true,
      interval: Math.floor(props.result.equityCurve.length / 6),
    },
    axisLine: { lineStyle: { color: '#2C2C2E' } },
  },
  yAxis: {
    type: 'value',
    axisLabel: { color: '#6b7280' },
    splitLine: { lineStyle: { color: '#2C2C2E' } },
  },
  dataZoom: [{ type: 'inside' }],
  series: [
    {
      name: '策略权益',
      type: 'line',
      showSymbol: false,
      data: props.result.equityCurve.map((e) => e.equity),
      lineStyle: { color: '#3b82f6' },
      areaStyle: { color: 'rgba(59,130,246,0.12)' },
    },
    {
      name: '基准',
      type: 'line',
      showSymbol: false,
      data: props.result.equityCurve.map((e) => e.benchmark),
      lineStyle: { color: '#6b7280', type: 'dashed' },
    },
  ],
}))

const m = computed(() => props.result.metrics)

/** 样本外占比：没有样本外数据（sampleOut=0）时不展示，避免虚高的 0% 被读成结论 */
const showSampleOut = computed(() => m.value.sampleOut > 0)
const sampleOutRatio = computed(() => {
  const total = m.value.sampleIn + m.value.sampleOut
  return total > 0 ? `${((m.value.sampleOut / total) * 100).toFixed(0)}%` : '—'
})
</script>

<template>
  <div class="report">
    <div class="metric-groups">
      <section class="group">
        <div class="group-title">收益</div>
        <div class="metrics">
          <div class="metric">
            <span class="k">总收益</span>
            <span class="v" :class="m.totalReturn >= 0 ? 'up' : 'down'">{{ (m.totalReturn * 100).toFixed(1) }}%</span>
            <span class="hint">这段回测账户一共赚 / 亏多少</span>
          </div>
          <div class="metric">
            <span class="k">年化</span>
            <span class="v" :class="m.annualReturn >= 0 ? 'up' : 'down'">{{ (m.annualReturn * 100).toFixed(1) }}%</span>
            <span class="hint">折算成一年的收益，方便不同区间对比</span>
          </div>
        </div>
      </section>

      <section class="group">
        <div class="group-title">风险</div>
        <div class="metrics">
          <div class="metric">
            <span class="k">最大回撤</span>
            <span class="v down">{{ (m.maxDrawdown * 100).toFixed(1) }}%</span>
            <span class="hint">账户从高点跌到低点的最大跌幅，衡量最坏亏多少</span>
          </div>
          <div class="metric">
            <span class="k">夏普</span>
            <span class="v">{{ m.sharpe }}</span>
            <span class="hint">每承担一份风险换来多少收益，越高越好；小于 1 通常不算理想</span>
          </div>
        </div>
      </section>

      <section class="group">
        <div class="group-title">交易</div>
        <div class="metrics">
          <div class="metric">
            <span class="k">胜率</span>
            <span class="v">{{ (m.winRate * 100).toFixed(0) }}%</span>
            <span class="hint">成交单子里盈利单占比；样本少时参考意义有限</span>
          </div>
          <div class="metric">
            <span class="k">交易次数</span>
            <span class="v">{{ m.trades }}</span>
            <span class="hint">这段区间一共成交几笔</span>
          </div>
          <div v-if="showSampleOut" class="metric">
            <span class="k">样本外占比</span>
            <span class="v">{{ sampleOutRatio }}</span>
            <span class="hint">没用来调参数的行情占比，越高越不像调参调出来的</span>
          </div>
        </div>
      </section>
    </div>

    <VChart class="chart" :option="option" autoresize />
    <div class="summary">{{ result.summary }}</div>
  </div>
</template>

<style scoped>
.report {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  padding: 12px;
}

.metric-groups {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 28px;
  margin-bottom: 10px;
}

.group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group-title {
  font-size: 11px;
  color: var(--kk-text-faint, var(--kk-text-muted));
  letter-spacing: 0.04em;
}

.metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 24px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.k {
  font-size: 11px;
  color: var(--kk-text-muted);
}

.v {
  font-size: 16px;
  font-weight: 600;
  font-family: var(--kk-font-mono);
}

.hint {
  max-width: 160px;
  font-size: 10.5px;
  line-height: 1.45;
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.up {
  color: var(--kk-color-danger);
}

.down {
  color: var(--kk-color-success);
}

.chart {
  height: 280px;
}

.summary {
  font-size: 12px;
  color: var(--kk-text-secondary);
  margin-top: 6px;
}
</style>
