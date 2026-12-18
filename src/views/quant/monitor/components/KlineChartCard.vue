<template>
  <el-card shadow="never" class="logs-row">
    <template #header>
      <div class="card-header-flex">
        <span>② 标的 K 线 + <TermBubble term="signal">信号</TermBubble>标注</span>
        <div class="logs-controls">
          <el-input
            v-model="klineSymbol"
            size="small"
            placeholder="如 SH600000"
            style="width: 160px"
            @keyup.enter="loadKline" aria-label="如 SH600000"
          />
          <el-button size="small" :icon="Refresh" @click="loadKline">查询</el-button>
          <el-tooltip content="在新窗口打开" placement="top">
            <el-button size="small" :icon="FullScreen" circle @click="openDetached" />
          </el-tooltip>
        </div>
      </div>
    </template>
    <div v-if="klineError" class="fallback-tip">{{ klineError }}</div>
    <!-- 修复 DEF-011：bars 为空时展示引导文案，区分「数据源未启用/无数据」与真实 K 线故障 -->
    <div class="kline-wrap">
      <div ref="klineRef" class="kline-container" />
      <div v-if="klineEmpty" class="kline-empty">
        <StateBlock
          :type="dataSourceDisabled ? 'degraded' : 'empty'"
          :title="dataSourceDisabled ? '行情数据源未启用' : '暂无该标的 K 线'"
          :description="dataSourceDisabled
            ? 'quant.fuyao.enabled=false 或数据源降级，可在「数据源管理」中启用并配置'
            : '数据源已返回但该标的无 K 线，请确认代码格式（如 SH600000）'"
          action-text="前往数据源管理"
          size="small"
          @action="goDataSource"
        />
      </div>
    </div>
    <div v-if="klineMarks.length" class="kline-marks">
      <el-tag
        v-for="(m, i) in klineMarks"
        :key="i"
        :type="m.action === 'BUY' ? 'success' : 'danger'"
        size="small"
        style="margin-right: 6px; margin-bottom: 4px"
      >
        {{ m.time?.slice?.(5, 16) || '--' }} {{ m.action }} {{ m.symbol }} x{{ m.quantity }} @{{ m.price }}
      </el-tag>
    </div>
  </el-card>
</template>

<script setup lang="ts">
import { ref, watch, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { Refresh, FullScreen } from '@element-plus/icons-vue'
import { getMonitorKline } from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import { echarts } from '@/config/echarts'
import StateBlock from '@/components/common/StateBlock.vue'
import TermBubble from '@/components/common/TermBubble.vue'
import { useWindow } from '@/composables/useWindow'

/** 无输入时的默认标的（通常取信号流最近出现的标的） */
const props = withDefaults(defineProps<{ defaultSymbol?: string }>(), { defaultSymbol: '' })

interface KlineBar {
  date?: string
  ts?: string
  open?: number
  high?: number
  low?: number
  close?: number
  volume?: number
}

interface KlineMark {
  action?: string
  status?: string
  time?: string
  price?: number
  quantity?: number
  symbol?: string
}

const klineSymbol = ref('')
const klineError = ref('')
const klineEmpty = ref(false)
const klineMarks = ref<KlineMark[]>([])
const klineRef = ref<HTMLElement>()
let klineChart: echarts.ECharts | null = null

const router = useRouter()
const { createDetachedWindow } = useWindow()

/** 数据源未启用/降级 → 降级态；否则 → 普通空态 */
const dataSourceDisabled = computed(() => /未启用|disabled|fuyao|降级|unavailable/i.test(klineError.value))

function goDataSource() {
  router.push('/data/source')
}

function openDetached() {
  const symbol = klineSymbol.value.trim()
  const route = symbol ? `/quant/monitor?symbol=${symbol}` : '/quant/monitor'
  createDetachedWindow(route, 'K线监控').catch(() => {})
}

/** 读取 CSS 设计令牌（--finance-up/--finance-down），保证图表与页面涨跌色同源 */
function cssVar(name: string, fallback: string): string {
  if (typeof getComputedStyle === 'undefined') return fallback
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

async function loadKline() {
  const symbol = klineSymbol.value.trim()
  if (!symbol) {
    const last = props.defaultSymbol?.trim()
    if (last) {
      klineSymbol.value = last
      return loadKline()
    }
    klineError.value = '请输入标的代码，如 SH600000'
    return
  }
  klineError.value = ''
  try {
    const res = await getMonitorKline({ symbol })
    const data = unwrapApi<{ error?: string; bars?: unknown[]; marks?: unknown[] }>(res)
    if (data.error) {
      klineError.value = data.error
      return
    }
    const bars = (data.bars ?? []) as KlineBar[]
    klineMarks.value = ((data.marks ?? []) as KlineMark[]).map((m) => ({ ...m, symbol }))
    klineEmpty.value = bars.length === 0
    renderKline(symbol, bars, klineMarks.value)
  } catch (e) {
    klineError.value = e instanceof Error ? e.message : 'K线加载失败'
  }
}

function renderKline(symbol: string, bars: KlineBar[], marks: KlineMark[]) {
  if (!klineRef.value) return
  if (!klineChart) {
    klineChart = echarts.init(klineRef.value)
  }
  // 涨红跌绿：与 CSS 令牌同源（亮/暗主题加载时重新渲染即可跟随切换）
  const up = cssVar('--finance-up', '#E5484D')
  const down = cssVar('--finance-down', '#2E9E6B')
  const dates = bars.map((b) => b.date ?? b.ts ?? '')
  const ohlc = bars.map((b) => [b.open, b.close, b.low, b.high].map((v) => Number(v)))
  const volumes = bars.map((b) => ({
    value: Number(b.volume ?? 0),
    itemStyle: {
      color: Number(b.close ?? 0) >= Number(b.open ?? 0) ? up : down,
    },
  }))
  klineChart.setOption({
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    legend: { data: ['K线', '成交量'], top: 0 },
    grid: [
      { left: 60, right: 60, top: 30, height: '55%' },
      { left: 60, right: 60, top: '72%', height: '18%' },
    ],
    xAxis: [
      { type: 'category', data: dates, boundaryGap: true, axisLabel: { show: false } },
      { type: 'category', data: dates, gridIndex: 1, boundaryGap: true, axisLabel: { rotate: 40 } },
    ],
    yAxis: [
      { scale: true, splitArea: { show: true } },
      { gridIndex: 1, splitNumber: 2, axisLabel: { show: false }, splitLine: { show: false } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], start: 60, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1], bottom: 0, height: 16 },
    ],
    series: [
      {
        name: 'K线',
        type: 'candlestick',
        data: ohlc,
        itemStyle: {
          color: up,
          color0: down,
          borderColor: up,
          borderColor0: down,
        },
        markPoint: {
          symbolSize: 44,
          data: marks
            .filter((m) => m.status === 'FILLED')
            .map((m) => {
              const idx = dates.findIndex((d) => (m.time || '').startsWith(String(d)))
              return {
                name: m.action,
                coord: [idx >= 0 ? idx : dates.length - 1, Number(m.price)],
                value: m.action,
                itemStyle: { color: m.action === 'BUY' ? up : down },
                symbolRotate: m.action === 'BUY' ? 180 : 0,
              }
            }),
        },
      },
      {
        name: '成交量',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: volumes,
      },
    ],
  }, true)
  klineChart.resize()
}

function resizeKline() {
  if (klineChart && klineRef.value) klineChart.resize()
}

// 父级点击信号行切换标的后，联动重新拉取 K 线
watch(() => props.defaultSymbol, (v) => {
  if (v) {
    klineSymbol.value = v
    loadKline()
  }
})

onMounted(() => {
  loadKline()
  window.addEventListener('resize', resizeKline)
})

onUnmounted(() => {
  window.removeEventListener('resize', resizeKline)
  if (klineChart) {
    klineChart.dispose()
    klineChart = null
  }
})
</script>

<style scoped>
.card-header-flex { display: flex; justify-content: space-between; align-items: center; }
.logs-row { margin-bottom: 16px; }
.logs-controls { display: flex; align-items: center; gap: 10px; }
.fallback-tip { margin-top: 8px; font-size: var(--kk-font-size-sm); color: var(--finance-warn); }
.kline-wrap { position: relative; }
.kline-container { width: 100%; height: 380px; }
.kline-empty { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: var(--bg-color-secondary); }
.kline-marks { margin-top: 10px; }
</style>
