import * as echarts from 'echarts/core'
import {
  BarChart, PieChart, LineChart, RadarChart, ScatterChart, FunnelChart,
  EffectScatterChart, SunburstChart, TreemapChart, HeatmapChart, GraphChart, SankeyChart, BoxplotChart, CandlestickChart, CustomChart, GaugeChart
} from 'echarts/charts'
import {
  GridComponent, TooltipComponent, LegendComponent, DataZoomComponent,
  RadarComponent, VisualMapComponent, AriaComponent, GraphicComponent, MarkLineComponent, MarkPointComponent, MarkAreaComponent, CalendarComponent
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  BarChart, PieChart, LineChart, RadarChart, ScatterChart, FunnelChart,
  EffectScatterChart, SunburstChart, TreemapChart, HeatmapChart, GraphChart, SankeyChart, BoxplotChart, CandlestickChart, CustomChart, GaugeChart,
  GridComponent, TooltipComponent, LegendComponent, DataZoomComponent,
  RadarComponent, VisualMapComponent, AriaComponent, GraphicComponent, MarkLineComponent, MarkPointComponent, MarkAreaComponent, CalendarComponent,
  CanvasRenderer
])

// DeepSeek 品牌色板
const deepSeekPalette = [
  '#4D6BFE', '#36D399', '#F59E0B', '#F87171', '#38BDF8',
  '#6A84FF', '#52E3AA', '#FCD34D', '#FCA5A5', '#7DD3FC',
  '#A78BFA', '#FB923C', '#2DD4BF',
]

// 获取当前文本色（兼容 CSS 变量）
function getTextColor(dark: boolean): string {
  return dark ? '#A0B3CC' : '#64748B'
}

function getBorderColor(dark: boolean): string {
  return dark ? '#2A3A5C' : '#E2E8F0'
}

// 浅色主题配置
echarts.registerTheme('deepseek', {
  color: deepSeekPalette,
  backgroundColor: 'transparent',
  textStyle: {
    color: '#1F2937',
    fontFamily: "'Roboto', 'Noto Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
    fontSize: 12,
  },
  title: {
    textStyle: { color: '#1F2937', fontSize: 16, fontWeight: 600 },
    subtextStyle: { color: '#6B7280', fontSize: 12 },
  },
  legend: {
    textStyle: { color: '#4B5563' },
    pageTextStyle: { color: '#9CA3AF' },
  },
  tooltip: {
    backgroundColor: 'rgba(255, 255, 255, 0.96)',
    borderColor: '#E2E8F0',
    borderWidth: 1,
    textStyle: { color: '#1F2937', fontSize: 12 },
    extraCssText: 'box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12); border-radius: 8px;',
  },
  grid: {
    borderColor: '#E2E8F0',
    left: '3%',
    right: '4%',
    bottom: '3%',
    containLabel: true,
  },
  categoryAxis: {
    axisLine: { lineStyle: { color: '#E2E8F0' } },
    axisTick: { lineStyle: { color: '#E2E8F0' } },
    axisLabel: { color: '#9CA3AF' },
    splitLine: { lineStyle: { color: '#F3F4F6', type: 'dashed' as const } },
  },
  valueAxis: {
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: '#9CA3AF' },
    splitLine: { lineStyle: { color: '#F3F4F6', type: 'dashed' as const } },
  },
  line: {
    smooth: true,
    symbol: 'circle',
    symbolSize: 6,
    lineStyle: { width: 2 },
  },
  bar: {
    barMaxWidth: 40,
  },
})

// 深色主题配置
echarts.registerTheme('deepseek-dark', {
  color: deepSeekPalette,
  backgroundColor: 'transparent',
  textStyle: {
    color: '#E5E7EB',
    fontFamily: "'Roboto', 'Noto Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
    fontSize: 12,
  },
  title: {
    textStyle: { color: '#F9FAFB', fontSize: 16, fontWeight: 600 },
    subtextStyle: { color: '#9CA3AF', fontSize: 12 },
  },
  legend: {
    textStyle: { color: '#D1D5DB' },
    pageTextStyle: { color: '#6B7280' },
  },
  tooltip: {
    backgroundColor: 'rgba(20, 27, 45, 0.95)',
    borderColor: '#2A3A5C',
    borderWidth: 1,
    textStyle: { color: '#F1F5F9', fontSize: 12 },
    extraCssText: 'box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4); border-radius: 8px;',
  },
  grid: {
    borderColor: '#2A3A5C',
    left: '3%',
    right: '4%',
    bottom: '3%',
    containLabel: true,
  },
  categoryAxis: {
    axisLine: { lineStyle: { color: '#374151' } },
    axisTick: { lineStyle: { color: '#374151' } },
    axisLabel: { color: '#9CA3AF' },
    splitLine: { lineStyle: { color: '#1F2937', type: 'dashed' as const } },
  },
  valueAxis: {
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: '#9CA3AF' },
    splitLine: { lineStyle: { color: '#1F2937', type: 'dashed' as const } },
  },
  line: {
    smooth: true,
    symbol: 'circle',
    symbolSize: 6,
    lineStyle: { width: 2 },
  },
  bar: {
    barMaxWidth: 40,
  },
})

export { echarts }

/* ==================== 金融统一主题（fin-light / fin-dark） ==================== */
/**
 * 设计依据：《前端交互体验优化-专业投资科研平台设计-v1.0.md》§2.6
 * 原则：网格线虚线退后、轴线实线、无背景框；序列 ≤5 用低饱和数据色板；
 * K 线涨红跌绿（中国市场规范）；数字统一等宽（tooltip 内嵌 tabular-nums）。
 * 与 CSS 令牌（theme/vars.css 中 chart 与 up、down 语义变量）保持同源色值。
 */
const finPalette = ['#4a6fa5', '#6b9e78', '#a3855e', '#7d6b9e', '#5e9ea3']
export const FINANCE_COLORS = {
  // 涨跌色须与 utils/tradingTheme.ts 的 FINANCE_COLORS 保持同一对 hex（A 股红涨绿跌），
  // 两侧不得各自抄值，避免「卡片红、K线绿」两套口径。
  up: '#E5484D',      // 涨/红
  down: '#2E9E6B',    // 跌/绿
  flat: '#98a1ab',
  gridLight: '#f1f3f5',
  gridDark: '#1e232b',
  axisLight: '#ebedf0',
  axisDark: '#262c35',
  tx1Light: '#1c2128',
  tx2Light: '#5c6670',
  tx3Light: '#98a1ab',
  tx1Dark: '#e8ebef',
  tx2Dark: '#9aa4ae',
  tx3Dark: '#626c76',
}

const FIN_FONT =
  "'Roboto', 'Noto Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"
const FIN_TOOLTIP_CSS =
  'font-variant-numeric: tabular-nums; letter-spacing: 0.01em; border-radius: 8px;'

echarts.registerTheme('fin-light', {
  color: finPalette,
  backgroundColor: 'transparent',
  textStyle: { color: FINANCE_COLORS.tx1Light, fontFamily: FIN_FONT, fontSize: 12 },
  title: {
    textStyle: { color: FINANCE_COLORS.tx1Light, fontSize: 15, fontWeight: 600 },
    subtextStyle: { color: FINANCE_COLORS.tx2Light, fontSize: 12 },
  },
  legend: { textStyle: { color: FINANCE_COLORS.tx2Light }, pageTextStyle: { color: FINANCE_COLORS.tx3Light } },
  tooltip: {
    backgroundColor: 'rgba(255, 255, 255, 0.98)',
    borderColor: FINANCE_COLORS.axisLight,
    borderWidth: 1,
    textStyle: { color: FINANCE_COLORS.tx1Light, fontSize: 12 },
    extraCssText: FIN_TOOLTIP_CSS + ' box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);',
  },
  grid: { borderColor: FINANCE_COLORS.axisLight, left: '3%', right: '4%', bottom: '3%', containLabel: true },
  categoryAxis: {
    axisLine: { lineStyle: { color: FINANCE_COLORS.axisLight } },
    axisTick: { show: false },
    axisLabel: { color: FINANCE_COLORS.tx3Light },
    splitLine: { lineStyle: { color: FINANCE_COLORS.gridLight, type: 'dashed' as const } },
  },
  valueAxis: {
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: FINANCE_COLORS.tx3Light },
    splitLine: { lineStyle: { color: FINANCE_COLORS.gridLight, type: 'dashed' as const } },
  },
  axisPointer: {
    lineStyle: { color: FINANCE_COLORS.tx3Light, type: 'dashed' as const },
    crossStyle: { color: FINANCE_COLORS.tx3Light, type: 'dashed' as const },
    label: { backgroundColor: FINANCE_COLORS.tx2Light },
  },
  line: { smooth: false, symbol: 'circle', symbolSize: 4, lineStyle: { width: 1.5 } },
  bar: { barMaxWidth: 40 },
  candlestick: {
    itemStyle: {
      color: FINANCE_COLORS.up,          // 阳线=涨红
      color0: FINANCE_COLORS.down,       // 阴线=跌绿
      borderColor: FINANCE_COLORS.up,
      borderColor0: FINANCE_COLORS.down,
    },
  },
})

echarts.registerTheme('fin-dark', {
  color: finPalette,
  backgroundColor: 'transparent',
  textStyle: { color: FINANCE_COLORS.tx1Dark, fontFamily: FIN_FONT, fontSize: 12 },
  title: {
    textStyle: { color: FINANCE_COLORS.tx1Dark, fontSize: 15, fontWeight: 600 },
    subtextStyle: { color: FINANCE_COLORS.tx2Dark, fontSize: 12 },
  },
  legend: { textStyle: { color: FINANCE_COLORS.tx2Dark }, pageTextStyle: { color: FINANCE_COLORS.tx3Dark } },
  tooltip: {
    backgroundColor: 'rgba(19, 24, 32, 0.96)',
    borderColor: FINANCE_COLORS.axisDark,
    borderWidth: 1,
    textStyle: { color: FINANCE_COLORS.tx1Dark, fontSize: 12 },
    extraCssText: FIN_TOOLTIP_CSS + ' box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);',
  },
  grid: { borderColor: FINANCE_COLORS.axisDark, left: '3%', right: '4%', bottom: '3%', containLabel: true },
  categoryAxis: {
    axisLine: { lineStyle: { color: FINANCE_COLORS.axisDark } },
    axisTick: { show: false },
    axisLabel: { color: FINANCE_COLORS.tx3Dark },
    splitLine: { lineStyle: { color: FINANCE_COLORS.gridDark, type: 'dashed' as const } },
  },
  valueAxis: {
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: FINANCE_COLORS.tx3Dark },
    splitLine: { lineStyle: { color: FINANCE_COLORS.gridDark, type: 'dashed' as const } },
  },
  axisPointer: {
    lineStyle: { color: FINANCE_COLORS.tx3Dark, type: 'dashed' as const },
    crossStyle: { color: FINANCE_COLORS.tx3Dark, type: 'dashed' as const },
    label: { backgroundColor: FINANCE_COLORS.tx2Dark },
  },
  line: { smooth: false, symbol: 'circle', symbolSize: 4, lineStyle: { width: 1.5 } },
  bar: { barMaxWidth: 40 },
  candlestick: {
    itemStyle: {
      color: FINANCE_COLORS.up,
      color0: FINANCE_COLORS.down,
      borderColor: FINANCE_COLORS.up,
      borderColor0: FINANCE_COLORS.down,
    },
  },
})

/** 导出金融数据系列色板（供 option 内自定义 series.color 使用） */
export const finChartColors = finPalette

/**
 * 获取当前图表主题名称（默认已切换为金融统一主题）
 * 兼容说明：历史 'deepseek'/'deepseek-dark' 主题仍保留注册，存量页面不受影响；
 * 新页面与量化模块统一使用 fin-* 主题。
 */
export function getChartTheme(): string {
  const stored = localStorage.getItem('theme')
  // ink（个人端黑金）也是深色底，图表必须走 fin-dark，否则浅色轴线在深底上几乎看不见
  if (stored === 'dark' || stored === 'ink') return 'fin-dark'
  if (stored === 'light') return 'fin-light'
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'fin-dark' : 'fin-light'
}

/**
 * 重新加载图表主题（用于动态切换深色模式时调用）
 * @param chart ECharts 实例
 * @param theme 主题名称，默认为自动检测
 */
export function reloadChartTheme(chart: echarts.ECharts, theme?: string): void {
  const themeName = theme || getChartTheme()
  chart.dispose()
  // 重新初始化会应用新主题
  // 注意：需要在页面中保存原始配置，在重新 init 后 setOption
}

/**
 * 导出品牌色板（用于自定义图表配置）
 */
export const chartColors = deepSeekPalette

/**
 * 获取渐变色配置
 */
export function getGradientColors(index: number = 0): [string, string] {
  const color = deepSeekPalette[index % deepSeekPalette.length]
  const r = parseInt(color.slice(1, 3), 16)
  const g = parseInt(color.slice(3, 5), 16)
  const b = parseInt(color.slice(5, 7), 16)
  return [color, `rgba(${r}, ${g}, ${b}, 0.3)`]
}

export function getChartOption() {
  return {
    responsive: true,
    maintainAspectRatio: false,
  }
}

export default echarts
