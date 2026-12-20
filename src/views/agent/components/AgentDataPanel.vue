<template>
  <div class="agent-data-panel" :class="{ 'is-collapsed': collapsed }">
    <div class="panel-head" @click="toggle">
      <span class="head-title">数据面板</span>
      <span class="head-sub">{{ quoteSourceLabel }}</span>
      <el-icon class="head-arrow"><component :is="collapsed ? CaretBottom : CaretTop" /></el-icon>
    </div>

    <div v-show="!collapsed" class="panel-body">
      <el-tabs v-model="tab" class="panel-tabs">
        <el-tab-pane label="行情快照" name="quotes">
          <div class="pane-toolbar">
            <span class="muted">{{ quoteSourceLabel }}</span>
            <el-button v-if="market.id === 'cn'" link size="small" :loading="loadingQuotes" @click="loadCnQuotes">
              刷新
            </el-button>
          </div>
          <div v-if="quotesError" class="muted error-line">
            行情读取失败：{{ quotesError }}
            <el-button link size="small" @click="loadCnQuotes">重试</el-button>
          </div>
          <div v-else-if="!quotes.length" class="muted">暂无行情数据</div>
          <div v-for="q in quotes" :key="q.symbol" class="row">
            <span class="sym">{{ q.symbol }} <i class="nm">{{ q.name }}</i></span>
            <span class="num">{{ q.price.toLocaleString() }}</span>
            <span :class="q.chg >= 0 ? 'up' : 'down'">
              {{ q.chg >= 0 ? '+' : '' }}{{ q.chg }}%
            </span>
          </div>
          <div v-if="market.id === 'cn' && quoteFallback" class="muted hint">
            iFinD 行情数据源未就绪（后端返回空），以上为演示数据；数据源接通后自动显示真实 Tick。
          </div>
        </el-tab-pane>

        <el-tab-pane label="持仓明细" name="positions">
          <div v-if="positionsError" class="muted error-line">
            持仓读取失败：{{ positionsError }}
            <el-button link size="small" @click="loadPositionsAndRisks">重试</el-button>
          </div>
          <div v-else-if="!positions.length" class="muted">{{ positionHint }}</div>
          <div v-for="p in positions" :key="p.symbol + p.side" class="row">
            <span class="sym">{{ p.symbol }}</span>
            <span class="muted">{{ p.side === 'LONG' ? '多' : '空' }} {{ p.qty }}</span>
            <span :class="(p.pnl ?? 0) >= 0 ? 'up' : 'down'">{{ (p.pnl ?? 0).toFixed(2) }}</span>
          </div>
        </el-tab-pane>

        <el-tab-pane label="风控事件" name="risk">
          <div v-if="risksError" class="muted error-line">
            风控事件读取失败：{{ risksError }}
            <el-button link size="small" @click="loadPositionsAndRisks">重试</el-button>
          </div>
          <div v-else-if="!risks.length" class="muted">暂无风控事件</div>
          <div v-for="(r, i) in risks" :key="r.id ?? i" class="row">
            <span :class="{ danger: r.level === 'DANGER', warn: r.level === 'WARN' }">{{ r.level }}</span>
            <span class="sym">{{ r.symbol }}</span>
            <span class="muted ellipsis">{{ r.message }}</span>
          </div>
        </el-tab-pane>

        <el-tab-pane label="引擎日志" name="log">
          <div v-if="logsError" class="muted error-line">
            日志读取失败：{{ logsError }}
            <el-button link size="small" @click="loadLogs">重试</el-button>
          </div>
          <div v-else-if="!logs.length" class="muted">暂无引擎日志</div>
          <pre class="log">{{ logsText }}</pre>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { CaretTop, CaretBottom } from '@element-plus/icons-vue'
import { useMarketStore } from '@/stores/market'
import { researchSnapshot, getMonitorPortfolio, getMonitorRiskEvents, getEngineLogs } from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import { mcpClient, syncMcpMode } from '@/agent/runtime'
import { hasRealLogin } from '@/agent/auth-bridge'

interface QuoteRow {
  symbol: string
  name: string
  price: number
  chg: number
}
interface PositionRow {
  symbol: string
  side?: string
  qty?: number
  pnl?: number
}
interface RiskRow {
  id?: string | number
  level?: string
  symbol?: string
  message?: string
}
interface LogRow {
  id?: number
  level?: string
  message?: string
  time?: string
}

const COLLAPSE_KEY = 'kk:agent_data_panel_collapsed'

const market = useMarketStore()
const collapsed = ref(loadCollapsed())
const tab = ref('positions')
const positions = ref<PositionRow[]>([])
const risks = ref<RiskRow[]>([])
const logs = ref<LogRow[]>([])
const positionHint = ref('暂无持仓')
const realQuotes = ref<QuoteRow[]>([])
const quoteFallback = ref(false)
const loadingQuotes = ref(false)
const quotesError = ref('')
const positionsError = ref('')
const risksError = ref('')
const logsError = ref('')

const quotes = computed<QuoteRow[]>(() =>
  market.id === 'cn' && realQuotes.value.length ? realQuotes.value : market.meta.quotes,
)

const quoteSourceLabel = computed(() => {
  if (market.id !== 'cn') return `${market.meta.label} · 演示数据`
  if (loadingQuotes.value) return 'A股 · 拉取中…'
  return realQuotes.value.length ? 'A股实时 Tick' : 'A股 · 演示数据'
})

const logsText = computed(() =>
  logs.value.length
    ? logs.value
        .slice(-30)
        .map((l) => `[${l.level || 'INFO'}] ${l.time ? l.time + ' ' : ''}${l.message || ''}`)
        .join('\n')
    : '',
)

function loadCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === '1'
  } catch {
    return false
  }
}

function toggle() {
  collapsed.value = !collapsed.value
  try {
    localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
  } catch {
    // ignore
  }
}

function pickNum(o: Record<string, unknown>, keys: string[]): number | null {
  for (const k of keys) {
    const v = o?.[k]
    if (typeof v === 'number' && !Number.isNaN(v)) return v
    if (typeof v === 'string' && v.trim() !== '' && !Number.isNaN(Number(v))) return Number(v)
  }
  return null
}

/** A股行情：优先真实快照；后端返回空（数据源未就绪）时回退演示数据并明确标注。 */
async function loadCnQuotes() {
  if (market.id !== 'cn') {
    quotesError.value = ''
    return
  }
  loadingQuotes.value = true
  quoteFallback.value = false
  quotesError.value = ''
  try {
    const raw = unwrapApi<Record<string, unknown>[]>(await researchSnapshot(market.meta.watchSymbols))
    const rows = (Array.isArray(raw) ? raw : []).map((q) => {
      const price = pickNum(q, ['latest_price', 'latestPrice', 'latest', 'last', 'close', 'price']) ?? 0
      const preClose = pickNum(q, ['prev_close', 'preClose', 'prevClose', 'preclose', 'pre_close'])
      let chg = pickNum(q, ['pct_chg', 'pctChg', 'changeRatio', 'chg', 'changePercent'])
      // research 快照的 pct_chg 已经是百分比数值（0.0689 表示 0.0689%），不要再乘 100
      if (chg == null && preClose) chg = ((price - preClose) / preClose) * 100
      return {
        symbol: String(q.thscode ?? q.code ?? q.symbol ?? '—'),
        name: q.name ? String(q.name) : '',
        price,
        chg: chg == null ? 0 : Number(chg.toFixed(2)),
      }
    })
    realQuotes.value = rows
    if (!rows.length) quoteFallback.value = true
  } catch (e) {
    realQuotes.value = []
    quotesError.value = (e as Error)?.message || '接口异常'
  } finally {
    loadingQuotes.value = false
  }
}

function normalizePositions(payload: unknown): PositionRow[] {
  const src = payload as Record<string, unknown> | null
  const list = (src?.positions ?? payload ?? []) as unknown
  if (!Array.isArray(list)) return []
  return list.map((it) => {
    const o = it as Record<string, unknown>
    return {
      symbol: String(o.symbol ?? o.code ?? '—'),
      side: String(o.side ?? 'LONG'),
      qty: Number(o.qty ?? o.quantity ?? 0),
      pnl: Number(o.pnl ?? o.profit ?? 0),
    }
  })
}

function normalizeRisks(payload: unknown): RiskRow[] {
  const src = payload as Record<string, unknown> | null
  const list = (src?.items ?? payload ?? []) as unknown
  if (!Array.isArray(list)) return []
  return list.slice(0, 20).map((it) => {
    const o = it as Record<string, unknown>
    return {
      id: (o.id as string | number) ?? undefined,
      level: String(o.level ?? o.decision ?? 'INFO'),
      symbol: String(o.symbol ?? '—'),
      message: String(o.message ?? o.reason ?? ''),
    }
  })
}

async function loadPositionsAndRisks() {
  if (!hasRealLogin()) {
    positionHint.value = '登录后显示真实持仓'
    positions.value = []
    risks.value = []
    return
  }
  positionHint.value = '暂无持仓'
  positionsError.value = ''
  risksError.value = ''
  try {
    syncMcpMode()
    const raw = unwrapApi<unknown>(await getMonitorPortfolio())
    positions.value = normalizePositions(raw)
    const fallback = (raw as Record<string, unknown> | null)?.fallback
    if (fallback) positionHint.value = '后端暂无持仓（返回 fallback 信号）'
  } catch (e) {
    positions.value = []
    positionsError.value = (e as Error)?.message || '接口异常'
  }
  try {
    risks.value = normalizeRisks(unwrapApi<unknown>(await getMonitorRiskEvents({ page: 1, size: 20 })))
  } catch (e) {
    risks.value = []
    risksError.value = (e as Error)?.message || '接口异常'
  }
}

async function loadLogs() {
  if (!hasRealLogin()) {
    logs.value = []
    logsError.value = ''
    return
  }
  logsError.value = ''
  try {
    const raw = unwrapApi<unknown>(await getEngineLogs({ limit: 30 }))
    const list = (raw as Record<string, unknown> | null)?.logs ?? (raw as Record<string, unknown> | null)?.items ?? raw
    logs.value = (Array.isArray(list) ? list : []).map((it) => {
      const o = it as Record<string, unknown>
      // 后端返回的是秒级时间戳 ts，直接当 time 显示会变成一串数字
      let time = ''
      const ts = o.ts
      if (typeof ts === 'number' && ts > 0) {
        const d = new Date(ts * 1000)
        time = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(
          d.getSeconds()
        ).padStart(2, '0')}`
      } else if (typeof o.time === 'string') {
        time = o.time
      }
      return {
        level: String(o.level ?? 'INFO'),
        time,
        message: String(o.message ?? ''),
      }
    })
  } catch (e) {
    logs.value = []
    logsError.value = (e as Error)?.message || '接口异常'
  }
}

let refreshTimer: number | null = null

onMounted(async () => {
  await Promise.all([loadPositionsAndRisks(), loadCnQuotes(), loadLogs()])
  refreshTimer = window.setInterval(() => {
    void loadCnQuotes()
    void loadLogs()
  }, 60_000)
})

onUnmounted(() => {
  if (refreshTimer !== null) {
    window.clearInterval(refreshTimer)
    refreshTimer = null
  }
})

// 切换市场：A股拉真实行情，其余市场展示演示数据
watch(
  () => market.id,
  () => {
    if (market.id === 'cn') void loadCnQuotes()
  },
)

defineExpose({ refresh: loadPositionsAndRisks })
</script>

<style scoped lang="scss">
.agent-data-panel {
  display: flex;
  flex-direction: column;
  flex: 0 0 auto;
  height: 190px;
  border-top: 1px solid var(--el-border-color-light);
  background: var(--kk-bg-card);
  overflow: hidden;
}

.agent-data-panel.is-collapsed {
  height: 30px;
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 30px;
  padding: 0 14px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-regular);
  cursor: pointer;
  user-select: none;
  flex: 0 0 auto;
}

.head-title {
  font-weight: 600;
}

.head-sub {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-xs);
}

.head-arrow {
  margin-left: auto;
  color: var(--el-text-color-secondary);
}

.panel-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
  padding: 0 14px 8px;
}

.panel-tabs {
  :deep(.el-tabs__header) {
    margin: 0 0 4px;
  }

  :deep(.el-tabs__item) {
    height: 28px;
    line-height: 28px;
    font-size: var(--kk-font-size-sm);
  }
}

.pane-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: var(--kk-font-size-xs);
}

.row {
  display: grid;
  grid-template-columns: 1.4fr 0.8fr 0.8fr;
  gap: 12px;
  padding: 4px 0;
  font-size: var(--kk-font-size-sm);
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

.sym {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.num {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
  text-align: right;
}

.row > :last-child {
  text-align: right;
}

.nm {
  font-style: normal;
  color: var(--el-text-color-placeholder);
  margin-left: 4px;
}

.muted {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}

.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hint {
  margin-top: 6px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
}

.up {
  color: var(--el-color-danger);
}

.down {
  color: var(--el-color-success);
}

.danger {
  color: var(--el-color-danger);
  font-weight: 600;
}

.warn {
  color: var(--el-color-warning);
}

.log {
  margin: 0;
  font-family: var(--kk-font-mono, ui-monospace, monospace);
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  white-space: pre-wrap;
}
</style>
