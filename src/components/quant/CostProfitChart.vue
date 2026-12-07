<script setup lang="ts">
import { computed } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { useAppStore } from '@/stores/app'
import { fmtPct, toWan, type CostStats } from '@/utils/backtestAnalytics'

const props = defineProps<{ stats: CostStats }>()

const app = useAppStore()
const isLight = computed(() => app.theme === 'light')

/** 明暗两套色值：同一张图在浅色主题下不能沿用暗色高饱和，否则整块发脏 */
const palette = computed(() =>
  isLight.value
    ? {
        gross: '#F0A6A6',
        fee: '#E9A97C',
        net: '#7FA8DC',
        ratio: '#6B7280',
        axis: '#EBEDF0',
        text: '#5C6670',
        textStrong: '#1C2128',
      }
    : {
        gross: '#C9736F',
        fee: '#C08850',
        net: '#5F8FC4',
        ratio: '#9CA3AF',
        axis: '#262C35',
        text: '#9AA4AE',
        textStrong: '#E8EBEF',
      }
)

const rows = computed(() => {
  const byYear = props.stats.byYear ?? []
  if (byYear.length) return byYear
  // 分年数据缺失（例如只有一两个月的回测）时不要画空图，退化成"合计"单组
  return [
    {
      year: 0,
      net: props.stats.netProfit,
      fee: props.stats.fee,
      gross: props.stats.grossProfit,
      feeRatio: props.stats.costRatio,
      trades: props.stats.trades,
    },
  ]
})

const categories = computed(() => rows.value.map((r) => (r.year ? `${r.year}` : '合计')))

const option = computed(() => {
  const c = palette.value
  return {
    backgroundColor: 'transparent',
    grid: { left: 8, right: 8, top: 34, bottom: 6, containLabel: true },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (items: Array<{ seriesName: string; value: number; axisValue: string }>) => {
        const head = `<b>${items[0]?.axisValue ?? ''}</b>`
        const lines = items
          .map((it) => {
            const val =
              it.seriesName === '费用占毛利'
                ? fmtPct(Number(it.value))
                : `${Number(it.value).toFixed(2)} 万`
            return `${it.seriesName}：${val}`
          })
          .join('<br/>')
        return `${head}<br/>${lines}`
      },
    },
    legend: {
      top: 0,
      right: 0,
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: c.text, fontSize: 11 },
    },
    xAxis: {
      type: 'category',
      data: categories.value,
      axisLine: { lineStyle: { color: c.axis } },
      axisTick: { show: false },
      axisLabel: { color: c.text, fontSize: 11 },
    },
    yAxis: [
      {
        type: 'value',
        name: '万元',
        nameTextStyle: { color: c.text, fontSize: 10, align: 'left' },
        axisLabel: { color: c.text, fontSize: 11 },
        splitLine: { lineStyle: { color: c.axis, type: 'dashed' } },
      },
      {
        type: 'value',
        name: '占比',
        nameTextStyle: { color: c.text, fontSize: 10 },
        axisLabel: { color: c.text, fontSize: 11, formatter: '{value}%' },
        splitLine: { show: false },
        max: 100,
      },
    ],
    series: [
      {
        name: '毛盈利',
        type: 'bar',
        barMaxWidth: 18,
        data: rows.value.map((r) => toWan(r.gross)),
        itemStyle: { color: c.gross, borderRadius: [3, 3, 0, 0] },
      },
      {
        name: '交易费用',
        type: 'bar',
        barMaxWidth: 18,
        data: rows.value.map((r) => toWan(r.fee)),
        itemStyle: { color: c.fee, borderRadius: [3, 3, 0, 0] },
      },
      {
        name: '净盈利',
        type: 'bar',
        barMaxWidth: 18,
        data: rows.value.map((r) => toWan(r.net)),
        itemStyle: { color: c.net, borderRadius: [3, 3, 0, 0] },
      },
      {
        name: '费用占毛利',
        type: 'line',
        yAxisIndex: 1,
        symbol: 'circle',
        symbolSize: 5,
        connectNulls: false,
        data: rows.value.map((r) => r.feeRatio ?? null),
        lineStyle: { color: c.ratio, width: 1.5, type: 'dashed' },
        itemStyle: { color: c.ratio },
      },
    ],
  }
})

const caption = computed(() => {
  const s = props.stats
  const ratioText = s.costRatio == null ? '毛利不为正，费率无意义' : `综合成本占毛利 ${fmtPct(s.costRatio, 1)}`
  return `交易费用 ${(s.fee / 10000).toFixed(2)} 万（真实扣费）· ${ratioText}（含印花税与滑点估算）`
})
</script>

<template>
  <div class="cost-profit">
    <div class="cp-head">
      <span class="cp-title">年度交易成本占盈利比例</span>
      <span class="cp-sub">{{ caption }}</span>
    </div>
    <v-chart :option="option" autoresize class="cp-chart" />
    <div class="cp-note">
      柱为万元；虚线是当年费用占毛利比。成本合计口径包含印花税与滑点估算，明细见右侧费用结构。
    </div>
  </div>
</template>

<style scoped>
.cost-profit {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.cp-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.cp-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.cp-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  font-variant-numeric: tabular-nums;
}
.cp-chart {
  width: 100%;
  height: 300px;
}
.cp-note {
  font-size: var(--kk-font-size-xs);
  line-height: 1.6;
  color: var(--kk-text-muted);
}
</style>
