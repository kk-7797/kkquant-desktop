<template>
  <div class="lp-panel">
    <!-- 实时净值：真实成交流水按日聚合，不是回测假设 -->
    <section class="lp-card">
      <header class="lp-head">
        <span class="lp-title">实时净值曲线</span>
        <span class="lp-scope">{{ isLocal ? '本机' : '云端' }}</span>
        <span class="lp-sub">{{ modeLabel }} · {{ isLocal ? '含最新持仓估值' : '按成交日聚合' }}</span>
        <span
          v-if="curve && curve.hasData && metrics.cumReturn != null"
          class="lp-badge font-numeric"
          :class="pctTone(metrics.cumReturn)"
        >
          {{ pctText(metrics.cumReturn) }}
        </span>
      </header>

      <div class="lp-kpis">
        <div class="lp-kpi">
          <em>基准资金</em>
          <b class="font-numeric">{{ baseCapitalText }}</b>
        </div>
        <div class="lp-kpi">
          <em>最大回撤</em>
          <b class="font-numeric down">{{ metrics.maxDrawdown == null ? '—' : `${metrics.maxDrawdown.toFixed(2)}%` }}</b>
        </div>
        <div class="lp-kpi">
          <em>成交笔数</em>
          <b class="font-numeric">{{ curve?.tradeCount ?? '—' }}</b>
        </div>
        <div class="lp-kpi">
          <em>波动/夏普</em>
          <b class="font-numeric">
            {{ metrics.volatility == null ? '—' : `${metrics.volatility.toFixed(2)}%` }} /
            {{ metrics.sharpe == null ? '—' : metrics.sharpe.toFixed(2) }}
          </b>
        </div>
      </div>

      <div
        v-if="chartPoints.length >= 2"
        class="lp-chart"
        @mousemove="onMove"
        @mouseleave="hover = null"
      >
        <svg viewBox="0 0 600 120" preserveAspectRatio="none">
          <line
            v-for="g in gridY"
            :key="`g-${g}`"
            x1="0"
            :y1="g"
            x2="600"
            :y2="g"
            class="lp-grid"
          />
          <polyline
            :points="polyline"
            class="lp-line"
          />
          <line
            v-if="hover"
            :x1="hover.x"
            y1="0"
            :x2="hover.x"
            y2="120"
            class="lp-hline"
          />
          <circle
            v-if="hover"
            :cx="hover.x"
            :cy="hover.y"
            r="3"
            class="lp-dot"
          />
        </svg>
        <div
          v-if="hover"
          class="lp-tip"
          :style="{ left: `${hover.left}%` }"
        >
          <b class="font-numeric">{{ hover.nav.toFixed(4) }}</b>
          <span class="font-numeric">{{ hover.date }}</span>
        </div>
      </div>
      <div
        v-else
        class="lp-empty"
      >
        {{ emptyText }}
      </div>

      <footer class="lp-foot">
        <span class="lp-note">{{ sourceNote }}</span>
        <span class="lp-range font-numeric">{{ curve?.startDate || '—' }} ~ {{ curve?.endDate || '—' }}</span>
        <button
          class="lp-refresh"
          type="button"
          :disabled="busy"
          @click="reload"
        >
          {{ busy ? '刷新中…' : '刷新' }}
        </button>
      </footer>
    </section>

    <!-- 委托分布：今天的真实委托，不是信号也不是回测 -->
    <section class="lp-card">
      <header class="lp-head">
        <span class="lp-title">委托分布</span>
        <span class="lp-scope">{{ isLocal ? '本机' : '云端' }}</span>
        <span class="lp-sub">最近 {{ dist?.days ?? 1 }} 日 · {{ modeLabel }}</span>
        <span class="lp-counter font-numeric">
          {{ dist?.total ?? 0 }} 笔
        </span>
      </header>

      <div class="lp-split">
        <div class="lp-side buy">
          <em>买入</em>
          <b class="font-numeric">{{ dist?.buyCount ?? 0 }} 笔</b>
          <span class="font-numeric">{{ money(dist?.buyAmount) }}</span>
        </div>
        <div class="lp-side sell">
          <em>卖出</em>
          <b class="font-numeric">{{ dist?.sellCount ?? 0 }} 笔</b>
          <span class="font-numeric">{{ money(dist?.sellAmount) }}</span>
        </div>
      </div>

      <div
        v-if="symbolBars.length"
        class="lp-bars"
      >
        <div
          v-for="b in symbolBars"
          :key="b.symbol"
          class="lp-bar-row"
        >
          <span class="lp-bar-name">{{ b.symbol }}</span>
          <span class="lp-bar-track">
            <i
              class="lp-bar-buy"
              :style="{ width: `${b.buyPct}%` }"
            />
            <i
              class="lp-bar-sell"
              :style="{ width: `${b.sellPct}%` }"
            />
          </span>
          <span class="lp-bar-meta font-numeric">
            {{ b.buyCount ? `${b.buyCount}买` : '' }}{{ b.buyCount && b.sellCount ? ' ' : '' }}{{ b.sellCount ? `${b.sellCount}卖` : '' }}
          </span>
          <span class="lp-bar-amt font-numeric">{{ money(b.amount) }}</span>
        </div>
      </div>
      <div
        v-else
        class="lp-empty"
      >
        {{ distEmptyText }}
      </div>

      <footer class="lp-foot">
        <span class="lp-note">按标的成交额排序，条形为买/卖金额占比</span>
        <span class="lp-range font-numeric">{{ dist?.updatedAt || '—' }}</span>
      </footer>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import {
  getEquityCurve,
  getOrderDist,
  type DistBucket,
  type EquityCurve,
  type EquityCurveMetrics,
  type OrderDist,
} from '@/api/modules/workbench'
import {
  getLocalPulseEquityCurve,
  getLocalPulseOrderDist,
} from '@/api/modules/local'
import { describeApiError } from '@/utils/api-error'

const props = withDefaults(defineProps<{
  mode?: 'SIM' | 'LIVE'
  /** local=本机引擎账本；cloud=服务端台账（只有在线模式才有数据） */
  source?: 'local' | 'cloud'
}>(), { mode: 'SIM', source: 'cloud' })

const userStore = useUserStore()
const isLocal = computed(() => props.source === 'local')
const busy = ref(false)
const curve = ref<EquityCurve | null>(null)
const dist = ref<OrderDist | null>(null)
const curveError = ref('')
const distError = ref('')

const modeLabel = computed(() => (props.mode === 'LIVE' ? '实盘' : '模拟盘'))
const metrics = computed<EquityCurveMetrics>(() => curve.value?.metrics ?? {})
/** 收益率归一：-0.001% 四舍五入后是 -0.00%，统一收成 0.00%，不把负零显示给用户 */
function pctText(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  const rounded = Math.abs(v) < 0.005 ? 0 : v
  return `${rounded > 0 ? '+' : ''}${rounded.toFixed(2)}%`
}
/** 颜色与文字同源：四舍五入到 0.00% 的收益不再套涨跌色 */
function pctTone(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v) || Math.abs(v) < 0.005) return ''
  return v > 0 ? 'up' : 'down'
}
const baseCapitalText = computed(() =>
  curve.value?.baseCapital == null ? '—' : money(curve.value.baseCapital)
)

/** 抽稀到 60 点：日频数据本就不多，超长回测降级线也只保留形状 */
const chartPoints = computed(() => {
  const raw = curve.value?.points ?? []
  if (raw.length <= 60) return raw
  const step = Math.ceil(raw.length / 60)
  const out = raw.filter((_, i) => i % step === 0)
  const last = raw[raw.length - 1]
  if (out[out.length - 1]?.date !== last?.date) out.push(last)
  return out
})

const bounds = computed(() => {
  const navs = chartPoints.value.map((p) => p.nav)
  const min = Math.min(...navs)
  const max = Math.max(...navs)
  const pad = Math.max((max - min) * 0.12, 0.0002)
  return { min: min - pad, max: max + pad }
})

const polyline = computed(() => {
  const pts = chartPoints.value
  const { min, max } = bounds.value
  const span = max - min || 1
  return pts
    .map((p, i) => {
      const x = (i / Math.max(pts.length - 1, 1)) * 600
      const y = 110 - ((p.nav - min) / span) * 100
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
})

const gridY = [10, 35, 60, 85, 110]

const hover = ref<{ x: number; y: number; left: number; nav: number; date: string } | null>(null)

function onMove(e: MouseEvent) {
  const pts = chartPoints.value
  if (pts.length < 2) return
  const box = (e.currentTarget as HTMLElement).getBoundingClientRect()
  const ratio = Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1)
  const idx = Math.round(ratio * (pts.length - 1))
  const p = pts[idx]
  const { min, max } = bounds.value
  const span = max - min || 1
  hover.value = {
    x: (idx / (pts.length - 1)) * 600,
    y: 110 - ((p.nav - min) / span) * 100,
    left: ratio * 100,
    nav: p.nav,
    date: p.date,
  }
}

const sourceNote = computed(() => {
  if (isLocal.value) {
    if (curveError.value) return '本机引擎暂不可用 · 每 60 秒自动重试'
    if (props.mode === 'LIVE') return '来源：本机实盘成交 + 最新持仓估值'
    return '来源：本机模拟账本 + 最新持仓估值'
  }
  if (userStore.isStandalone) return '单机模式不连接服务端，净值曲线需在线模式'
  // 错误正文只出现在中间的空态里，页脚不重复一遍，避免同一句话占两行
  if (curveError.value) return '服务未就绪 · 每 60 秒自动重试'
  const s = curve.value?.source
  if (s === 'live') return '来源：实盘成交流水按日聚合'
  if (s === 'sim') return '来源：模拟盘成交/已实现盈亏按日聚合'
  if (s === 'backtest') return '暂无成交，已降级为最近回测净值（仅参考，不是实盘业绩）'
  return '日频净值，每笔成交后当日刷新'
})

const emptyText = computed(() => {
  if (isLocal.value) {
    if (curveError.value) return curveError.value
    return props.mode === 'LIVE'
      ? '本机还没有实盘成交，净值要等第一笔成交后才开始画'
      : '本机模拟盘还没有成交，买卖一笔后这里就有曲线'
  }
  if (userStore.isStandalone) return '单机模式暂不加载云端净值'
  if (curveError.value) return curveError.value
  if (props.mode === 'LIVE') return '今天还没有实盘成交，净值要等第一笔成交后才开始画'
  return '还没有可聚合的成交流水'
})

const symbolBars = computed(() => {
  const rows = (dist.value?.bySymbol ?? []).filter((r) => (r.count ?? 0) > 0)
  const maxAmt = Math.max(...rows.map((r) => num(r.amount)), 1)
  return rows.slice(0, 6).map((r: DistBucket) => {
    const buy = num(r.buyAmount)
    const sell = num(r.sellAmount)
    const total = buy + sell
    return {
      symbol: r.symbol ?? '—',
      buyCount: r.buyCount ?? 0,
      sellCount: r.sellCount ?? 0,
      buyPct: total > 0 ? (buy / maxAmt) * 100 : 0,
      sellPct: total > 0 ? (sell / maxAmt) * 100 : 0,
      amount: total,
    }
  })
})

const distEmptyText = computed(() => {
  if (isLocal.value) {
    if (distError.value) return distError.value
    return props.mode === 'LIVE' ? '最近没有本机实盘成交' : '最近没有本机模拟成交'
  }
  if (userStore.isStandalone) return '单机模式暂不加载云端委托'
  if (distError.value) return distError.value
  return props.mode === 'LIVE' ? '最近没有实盘委托' : '最近没有模拟委托'
})

function num(v: number | string | null | undefined): number {
  if (v == null) return 0
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isFinite(n) ? n : 0
}

function money(v: number | string | null | undefined): string {
  return `¥ ${num(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

async function reload() {
  if (busy.value) return
  busy.value = true
  curveError.value = ''
  distError.value = ''
  // 本地面板只读本机引擎；云端面板在单机模式下没有服务端可读
  if (!isLocal.value && userStore.isStandalone) {
    curve.value = null
    dist.value = null
    busy.value = false
    return
  }
  const [c, d] = await Promise.allSettled(
    isLocal.value
      ? [
          getLocalPulseEquityCurve(props.mode),
          getLocalPulseOrderDist({ days: 1, limit: 8, mode: props.mode }),
        ]
      : [
          getEquityCurve(props.mode),
          getOrderDist({ days: 1, limit: 8, mode: props.mode }),
        ]
  )
  if (c.status === 'fulfilled') {
    curve.value = c.value
  } else {
    curve.value = null
    curveError.value = describeApiError(c.reason, '净值曲线')
  }
  if (d.status === 'fulfilled') {
    dist.value = d.value
  } else {
    dist.value = null
    distError.value = describeApiError(d.reason, '委托分布')
  }
  busy.value = false
}

// 切模拟/实盘立刻换口径，不沿用另一边的数字
watch(
  () => props.mode,
  () => void reload()
)

let timer: ReturnType<typeof setInterval> | null = null

onMounted(() => {
  void reload()
  timer = setInterval(() => void reload(), 60000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped lang="scss">
.lp-panel {
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  gap: 14px;
  margin-bottom: 14px;

  @media (max-width: 1180px) {
    grid-template-columns: 1fr;
  }
}

.lp-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px 12px;
  border-radius: var(--kk-radius-md, 12px);
  border: 1px solid var(--kk-border-highlight, rgba(216, 162, 74, 0.18));
  background: var(--kk-bg-card, rgba(20, 20, 22, 0.72));
}

.lp-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.lp-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.lp-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
}

.lp-scope {
  padding: 1px 7px;
  font-size: var(--kk-font-size-2xs);
  border-radius: var(--kk-radius-pill);
  border: 1px solid var(--kk-border-highlight, rgba(216, 162, 74, 0.18));
  color: var(--kk-text-secondary);
  background: var(--kk-bg-card-hover, rgba(255, 255, 255, 0.03));
}

.lp-badge,
.lp-counter {
  margin-left: auto;
  font-size: var(--kk-font-size-xs);
  padding: 2px 8px;
  border-radius: var(--kk-radius-pill);
  border: 1px solid transparent;

  &.up {
    color: var(--kk-color-danger, #e0653f);
    border-color: color-mix(in srgb, var(--kk-color-danger, #e0653f) 35%, transparent);
    background: color-mix(in srgb, var(--kk-color-danger, #e0653f) 10%, transparent);
  }

  &.down {
    color: var(--kk-color-success, #37b978);
    border-color: color-mix(in srgb, var(--kk-color-success, #37b978) 35%, transparent);
    background: color-mix(in srgb, var(--kk-color-success, #37b978) 10%, transparent);
  }
}

.lp-counter {
  color: var(--kk-text-secondary);
  border-color: var(--kk-border-highlight);
}

.lp-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.lp-kpi {
  display: flex;
  flex-direction: column;
  gap: 2px;

  em {
    font-style: normal;
    font-size: var(--kk-font-size-xs);
    color: var(--kk-text-tertiary);
  }

  b {
    font-size: var(--kk-font-size-body);
    font-weight: 600;
    color: var(--kk-text-primary);

    &.down {
      color: var(--kk-color-success, #37b978);
    }
  }
}

.lp-chart {
  position: relative;
  height: 118px;

  svg {
    width: 100%;
    height: 100%;
  }
}

.lp-grid {
  stroke: var(--kk-border-highlight, rgba(255, 255, 255, 0.06));
  stroke-width: 1;
}

.lp-line {
  fill: none;
  stroke: var(--kk-color-primary, #d8a24a);
  stroke-width: 1.6;
  stroke-linejoin: round;
}

.lp-hline {
  stroke: var(--kk-border-hover, rgba(255, 255, 255, 0.16));
  stroke-width: 1;
}

.lp-dot {
  fill: var(--kk-color-primary, #d8a24a);
}

.lp-tip {
  position: absolute;
  top: -4px;
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 4px 8px;
  font-size: var(--kk-font-size-xs);
  border-radius: var(--kk-radius-xs);
  background: var(--kk-bg-overlay-solid, #17171a);
  border: 1px solid var(--kk-border-highlight);

  b {
    color: var(--kk-text-primary);
  }

  span {
    color: var(--kk-text-tertiary);
  }
}

.lp-empty {
  height: 96px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
  border: 1px dashed var(--kk-border-highlight);
  border-radius: var(--kk-radius-sm, 8px);
}

.lp-split {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.lp-side {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border-radius: var(--kk-radius-sm, 8px);
  background: var(--kk-bg-card-hover, rgba(255, 255, 255, 0.03));

  em {
    font-style: normal;
    font-size: var(--kk-font-size-xs);
    color: var(--kk-text-tertiary);
  }

  b {
    font-size: var(--kk-font-size-base);
  }

  span {
    font-size: var(--kk-font-size-xs);
    color: var(--kk-text-secondary);
  }

  &.buy b {
    color: var(--kk-color-danger, #e0653f);
  }

  &.sell b {
    color: var(--kk-color-success, #37b978);
  }
}

.lp-bars {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.lp-bar-row {
  display: grid;
  grid-template-columns: 64px 1fr 76px 96px;
  align-items: center;
  gap: 8px;
  font-size: var(--kk-font-size-xs);
}

.lp-bar-name {
  color: var(--kk-text-primary);
  font-weight: 600;
  letter-spacing: 0.02em;
}

.lp-bar-track {
  position: relative;
  display: flex;
  height: 6px;
  border-radius: var(--kk-radius-pill);
  overflow: hidden;
  background: var(--kk-bg-card-hover, rgba(255, 255, 255, 0.05));

  i {
    display: block;
    height: 100%;
    transition: width 0.3s ease;
  }
}

.lp-bar-buy {
  background: var(--kk-color-danger, #e0653f);
  opacity: 0.75;
}

.lp-bar-sell {
  background: var(--kk-color-success, #37b978);
  opacity: 0.75;
}

.lp-bar-meta {
  color: var(--kk-text-secondary);
  text-align: right;
}

.lp-bar-amt {
  color: var(--kk-text-primary);
  text-align: right;
}

.lp-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: auto;
  padding-top: 6px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
}

.lp-note {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lp-range {
  color: var(--kk-text-secondary);
  white-space: nowrap;
}

.lp-refresh {
  padding: 3px 10px;
  font-size: var(--kk-font-size-xs);
  border-radius: var(--kk-radius-sm, 8px);
  border: 1px solid var(--kk-border-control, rgba(255, 255, 255, 0.12));
  background: var(--kk-bg-card-hover, rgba(255, 255, 255, 0.04));
  color: var(--kk-text-secondary);
  cursor: pointer;

  &:hover:not(:disabled) {
    color: var(--kk-text-primary);
    border-color: var(--kk-border-hover, rgba(255, 255, 255, 0.22));
  }

  &:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }
}
</style>
