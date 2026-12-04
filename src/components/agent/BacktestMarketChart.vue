<script setup lang="ts">
/**
 * 回测行情折线：画的是标的收盘价，不是账户净值。
 * 老版本回测记录没有 price_curve，父组件会显示「重跑一次」而不是空图。
 */
import { computed } from 'vue'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import VChart from 'vue-echarts'

use([LineChart, GridComponent, TooltipComponent, DataZoomComponent, CanvasRenderer])

const props = defineProps<{
  curve: Array<{ date: string; close: number }>
}>()

const option = computed(() => ({
  backgroundColor: 'transparent',
  grid: { left: 56, right: 18, top: 18, bottom: 46 },
  tooltip: {
    trigger: 'axis',
    valueFormatter: (v: unknown) => (typeof v === 'number' ? v.toFixed(2) : String(v ?? '—')),
  },
  xAxis: {
    type: 'category',
    data: props.curve.map((p) => p.date),
    axisLabel: {
      color: '#6b7280',
      showMaxLabel: true,
      interval: Math.max(0, Math.floor(props.curve.length / 6)),
    },
    axisLine: { lineStyle: { color: '#2C2C2E' } },
  },
  yAxis: {
    type: 'value',
    scale: true,
    axisLabel: { color: '#6b7280' },
    splitLine: { lineStyle: { color: '#2C2C2E' } },
  },
  dataZoom: [{ type: 'inside' }],
  series: [
    {
      name: '收盘价',
      type: 'line',
      showSymbol: false,
      data: props.curve.map((p) => p.close),
      lineStyle: { color: '#e6a23c', width: 1.5 },
      areaStyle: { color: 'rgba(230,162,60,0.10)' },
    },
  ],
}))
</script>

<template>
  <VChart class="market-chart" :option="option" autoresize />
</template>

<style scoped>
.market-chart {
  height: 240px;
}
</style>
