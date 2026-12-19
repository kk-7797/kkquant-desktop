<template>
  <div class="sweep-heatmap">
    <div class="heat-head">
      <span class="heat-title">
        参数网格热力图<template v-if="axes">（{{ axes.xKey }} × {{ axes.yKey }}）</template>
      </span>
      <el-radio-group v-model="metric" size="small" aria-label="热力图指标">
        <el-radio-button value="return_pct">收益</el-radio-button>
        <el-radio-button value="sharpe_ratio">夏普</el-radio-button>
        <el-radio-button value="max_drawdown_pct">最大回撤</el-radio-button>
      </el-radio-group>
    </div>

    <p v-if="!axes" class="heat-note">
      热力图需要恰好 2 个网格参数（当前 {{ paramKeys.length }} 个），请按下方结果表查看。
    </p>
    <template v-else>
      <div class="heat-scroll">
        <table class="heat-table">
          <thead>
            <tr>
              <th class="heat-corner">{{ axes.yKey }} \ {{ axes.xKey }}</th>
              <th v-for="xv in axes.xValues" :key="String(xv)" class="heat-axis">{{ xv }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="yv in axes.yValues" :key="String(yv)">
              <th class="heat-axis heat-row-head">{{ yv }}</th>
              <td
                v-for="xv in axes.xValues"
                :key="`${xv}-${yv}`"
                class="heat-cell"
                :class="cellClass(findCell(xv, yv))"
                :data-level="cellLevel(findCell(xv, yv))"
                :data-tone="cellTone(findCell(xv, yv))"
                :title="cellTitle(findCell(xv, yv), xv, yv)"
              >
                {{ cellText(findCell(xv, yv)) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="heat-note">
        颜色只表示当前指标在网格内的相对强弱；按网格原值顺序排列，不排序、不标最优，跑不出或参数不成立的格保持 —。
      </p>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

interface SweepHeatmapCell {
  params: Record<string, number>
  status: string
  reason?: string | null
  return_pct?: number | null
  max_drawdown_pct?: number | null
  sharpe_ratio?: number | null
}

const props = defineProps<{
  cells: SweepHeatmapCell[]
  grid: Record<string, number[]> | null | undefined
}>()

type MetricKey = 'return_pct' | 'sharpe_ratio' | 'max_drawdown_pct'

const metric = ref<MetricKey>('return_pct')

const paramKeys = computed(() => {
  const keys = Object.keys(props.grid || {})
  if (keys.length) return keys
  const first = props.cells?.[0]?.params
  return first && typeof first === 'object' ? Object.keys(first) : []
})

function axisValues(key: string): number[] {
  const fromGrid = props.grid?.[key]
  if (Array.isArray(fromGrid) && fromGrid.length) return fromGrid
  const out: number[] = []
  for (const cell of props.cells || []) {
    const v = cell.params?.[key]
    if (typeof v === 'number' && !out.includes(v)) out.push(v)
  }
  return out
}

const axes = computed(() => {
  if (paramKeys.value.length !== 2) return null
  const [xKey, yKey] = paramKeys.value
  const xValues = axisValues(xKey)
  const yValues = axisValues(yKey)
  if (!xValues.length || !yValues.length) return null
  return { xKey, yKey, xValues, yValues }
})

function findCell(xv: number, yv: number): SweepHeatmapCell | undefined {
  const a = axes.value
  if (!a) return undefined
  return (props.cells || []).find(
    (c) => c.params?.[a.xKey] === xv && c.params?.[a.yKey] === yv,
  )
}

function metricValue(cell: SweepHeatmapCell | undefined): number | null {
  if (!cell || cell.status !== 'ok') return null
  const v = cell[metric.value]
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

const maxAbs = computed(() => {
  let max = 0
  for (const cell of props.cells || []) {
    const v = metricValue(cell)
    if (v != null) max = Math.max(max, Math.abs(v))
  }
  return max
})

function cellLevel(cell: SweepHeatmapCell | undefined): number {
  const v = metricValue(cell)
  if (v == null) return -1
  if (maxAbs.value <= 0) return 0
  return Math.min(4, Math.floor((Math.abs(v) / maxAbs.value) * 5))
}

function cellTone(cell: SweepHeatmapCell | undefined): 'pos' | 'neg' | 'flat' | 'muted' {
  const v = metricValue(cell)
  if (v == null) return 'muted'
  if (metric.value === 'max_drawdown_pct') return 'neg'
  if (v > 0) return 'pos'
  if (v < 0) return 'neg'
  return 'flat'
}

function cellClass(cell: SweepHeatmapCell | undefined): string {
  const level = cellLevel(cell)
  if (level < 0) return 'is-muted'
  return `tone-${cellTone(cell)} lv-${level}`
}

function cellText(cell: SweepHeatmapCell | undefined): string {
  const v = metricValue(cell)
  if (v == null) return '—'
  if (metric.value === 'sharpe_ratio') return v.toFixed(2)
  return `${v.toFixed(2)}%`
}

function cellTitle(
  cell: SweepHeatmapCell | undefined,
  xv: number,
  yv: number,
): string {
  const a = axes.value
  if (!a) return ''
  const base = `${a.xKey}=${xv} · ${a.yKey}=${yv}`
  if (!cell) return `${base}：网格缺少该格结果`
  if (cell.status !== 'ok') {
    return `${base}：${cell.status}${cell.reason ? `（${cell.reason}）` : ''}`
  }
  return `${base}：${cellText(cell)}`
}
</script>

<style scoped>
.sweep-heatmap { display: flex; flex-direction: column; gap: 8px; }
.heat-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.heat-title { font-size: var(--kk-font-size-sm); font-weight: 600; color: var(--kk-text-primary); }
.heat-note { margin: 0; font-size: var(--kk-font-size-xs); color: var(--kk-text-secondary); line-height: 1.6; }
.heat-scroll { overflow-x: auto; }
.heat-table { border-collapse: separate; border-spacing: 2px; min-width: 100%; }
.heat-axis, .heat-corner {
  padding: 4px 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
  white-space: nowrap;
  text-align: center;
}
.heat-row-head { text-align: right; }
.heat-cell {
  padding: 8px 10px;
  min-width: 68px;
  text-align: center;
  font-size: var(--kk-font-size-xs);
  font-variant-numeric: tabular-nums;
  border-radius: var(--kk-radius-xs, 4px);
  color: var(--kk-text-primary);
}
.heat-cell.is-muted { background: var(--el-fill-color-light); color: var(--kk-text-secondary); }
.heat-cell.tone-pos.lv-0 { background: color-mix(in srgb, var(--el-color-success) 10%, transparent); }
.heat-cell.tone-pos.lv-1 { background: color-mix(in srgb, var(--el-color-success) 20%, transparent); }
.heat-cell.tone-pos.lv-2 { background: color-mix(in srgb, var(--el-color-success) 32%, transparent); }
.heat-cell.tone-pos.lv-3 { background: color-mix(in srgb, var(--el-color-success) 45%, transparent); }
.heat-cell.tone-pos.lv-4 { background: color-mix(in srgb, var(--el-color-success) 60%, transparent); }
.heat-cell.tone-neg.lv-0 { background: color-mix(in srgb, var(--el-color-danger) 10%, transparent); }
.heat-cell.tone-neg.lv-1 { background: color-mix(in srgb, var(--el-color-danger) 20%, transparent); }
.heat-cell.tone-neg.lv-2 { background: color-mix(in srgb, var(--el-color-danger) 32%, transparent); }
.heat-cell.tone-neg.lv-3 { background: color-mix(in srgb, var(--el-color-danger) 45%, transparent); }
.heat-cell.tone-neg.lv-4 { background: color-mix(in srgb, var(--el-color-danger) 60%, transparent); }
.heat-cell.tone-flat.lv-0 { background: var(--el-fill-color-light); }
</style>