<script setup lang="ts">
/**
 * 模型运行监控大屏（Runtime Screen）
 *
 * 参考用户提供的「量子交易机器人监控大屏」视觉：深空底 + 青/金/红高亮、
 * 顶部 KPI 条、中央策略—标的关系网络、右侧持仓分布、底部事件决策栈。
 *
 * 数据全部来自本机引擎真实接口，不伪造收益数字：
 *   - listLocalRuns()        运行中实例（状态 / tick / 持仓 / 标的）
 *   - getLocalRunDetail(id)  每个实例的信号 / 订单 / 异常事件流
 *   - getLocalPaperSummary() 本机模拟盘账本（现金 / 持仓成本）
 * 没有数据时给出明确空态，而不是编造一个漂亮的假盘面。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import '@/config/echarts'
import VChart from 'vue-echarts'
import {
  getLocalPaperSummary,
  getLocalRunDetail,
  listLocalRuns,
  type LocalRun,
  type LocalRunEvent
} from '@/api/modules/local'

import { useUserStore } from '@/stores/user'
import { countExecutionEvents, eventDetailText } from '@/utils/runtime-events'
import { getInstanceList, getStrategyList, type QuantInstance } from '@/api/modules/quant'
import { listInstances, type SimInstanceVO } from '@/api/modules/quant-sim-trading'
import { rememberStrategyNames, strategyDisplayName } from '@/utils/strategy-name'

const router = useRouter()

// 大屏的资金卡读的是「本机纸面账本」/ 本机引擎实例，跟网页端在线账号的云端资产
// 是两套账。在线模式下必须显式标注来源，否则 ¥43.68万 会和云端 4,000,000.00 打架。
const userStore = useUserStore()
const onlineMode = computed(() => userStore.sessionMode === 'ONLINE')

const REFRESH_MS = 15_000
const CLOCK_MS = 1000

const loading = ref(false)
const lastError = ref('')
const lastRefresh = ref('')
const clock = ref('')
const runs = ref<LocalRun[]>([])
const events = ref<Array<LocalRunEvent & { runName: string }>>([])
const cash = ref(0)
const initialCash = ref(0)
const positions = ref<Record<string, { qty: number; avg_cost: number; available?: number }>>({})

/**
 * 云端运行实例（在线模式）。
 * 2026-11-29 反馈「明明有运行中的策略，大屏却一个都不显示」：大屏原来只读本机引擎，
 * 在线模式下在云端启动的实例完全不可见。这里把云端实例并进来，只展示状态/标的/资金，
 * 事件流仍以云端台账为准（客户端拿不到云端的逐笔事件）。
 */
interface CloudRun {
  id: string
  name: string
  mode: 'sim' | 'live'
  status: string
  symbols: string[]
  capital: number
  message: string
}
const cloudRuns = ref<CloudRun[]>([])
const cloudError = ref('')
const cloudNamesError = ref('')
const paperError = ref('')
const eventsError = ref('')

let refreshTimer: number | undefined
let clockTimer: number | undefined

// --- 时钟 --------------------------------------------------------------------
function tickClock() {
  const d = new Date()
  clock.value = [d.getHours(), d.getMinutes(), d.getSeconds()]
    .map((n) => String(n).padStart(2, '0'))
    .join(':')
}

// --- 数据加载 ----------------------------------------------------------------
function num(v: unknown): number {
  const n = Number(v)
  return Number.isFinite(n) ? n : 0
}

let cloudNameLoaded = false

/**
 * 兼容裸数组 / records / list 以及多层 data 包装（axios 响应 → 后端 R 包装 → 分页对象）
 * 注意：这里吃到的是 request 返回的完整 axios 响应，少剥一层就会让在线模式的云端实例恒为空。
 */
function rowsOf(v: unknown): Array<Record<string, unknown>> {
  const walk = (x: unknown, depth: number): Array<Record<string, unknown>> => {
    if (depth > 4) return []
    if (Array.isArray(x)) return x as Array<Record<string, unknown>>
    if (!x || typeof x !== 'object') return []
    const obj = x as { records?: unknown; list?: unknown; data?: unknown }
    if (Array.isArray(obj.records)) return obj.records as Array<Record<string, unknown>>
    if (Array.isArray(obj.list)) return obj.list as Array<Record<string, unknown>>
    if (obj.data !== undefined) return walk(obj.data, depth + 1)
    return []
  }
  return walk(v, 0)
}

/** 云端实例接口不带 strategyName：按策略列表补名称，补不到就写「策略 #id（不在策略库）」 */
async function loadCloudNames(ids: number[]): Promise<Map<number, string>> {
  const map = new Map<number, string>()
  if (!ids.length) return map
  if (!cloudNameLoaded) {
    try {
      const list = (await getStrategyList({ pageNum: 1, pageSize: 100 })) as unknown
      const rows = rowsOf(list)
      rememberStrategyNames(rows as Array<{ strategyId?: number | string | null; strategyName?: string | null }>)
      cloudNameLoaded = true
      cloudNamesError.value = ''
    } catch (e: unknown) {
      const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
      cloudNamesError.value = err?.response?.data?.msg || err?.message || '读取失败'
    }
  }
  const fallbackNote = cloudNamesError.value ? '名称未加载' : '不在策略库'
  for (const id of ids) {
    map.set(id, strategyDisplayName(id, null, fallbackNote))
  }
  return map
}

function parseSymbols(raw?: string): string[] {
  if (!raw) return []
  try {
    const rows = JSON.parse(raw) as Array<{ symbol?: string; qty?: number }>
    return rows.filter((r) => r?.symbol).map((r) => String(r.symbol).replace(/\.(SH|SZ|BJ)$/, ''))
  } catch {
    return []
  }
}

async function loadCloudRuns(): Promise<void> {
  if (!userStore.isOnline) {
    cloudRuns.value = []
    cloudError.value = ''
    cloudNamesError.value = ''
    return
  }
  try {
    const [liveRes, simRes] = await Promise.allSettled([
      getInstanceList({ pageSize: 100 }),
      listInstances({ pageNum: 1, pageSize: 100 }),
    ])
    const failReason = (e: unknown) => (e instanceof Error ? e.message : String(e || '读取失败'))
    const failures: string[] = []
    if (liveRes.status === 'rejected') failures.push(`实盘实例：${failReason(liveRes.reason)}`)
    if (simRes.status === 'rejected') failures.push(`模拟实例：${failReason(simRes.reason)}`)
    const live = liveRes.status === 'fulfilled' ? rowsOf(liveRes.value) as unknown as QuantInstance[] : []
    const sim = simRes.status === 'fulfilled' ? rowsOf(simRes.value) as unknown as SimInstanceVO[] : []
    const ids = Array.from(new Set([...live, ...sim]
      .map((it) => Number(it.strategyId))
      .filter((n) => Number.isFinite(n) && n > 0)))
    const names = await loadCloudNames(ids)
    cloudRuns.value = [
      ...live.map((it) => ({
        id: String(it.instanceId || it.id || ''),
        name: names.get(Number(it.strategyId)) || strategyDisplayName(it.strategyId, it.strategyName, '不在策略库'),
        mode: 'live' as const,
        status: String(it.status || '').toUpperCase(),
        symbols: parseSymbols(it.positionsSnapshot),
        capital: num(it.initialCapital),
        message: String(it.message || ''),
      })),
      ...sim.map((it) => ({
        id: it.instanceId,
        name: names.get(Number(it.strategyId)) || strategyDisplayName(it.strategyId, null, '不在策略库'),
        mode: 'sim' as const,
        status: String(it.status || '').toUpperCase(),
        symbols: [],
        capital: num(it.initialCapital),
        message: String(it.lastErrorMessage || ''),
      })),
    ]
    cloudError.value = failures.join('；')
  } catch (e) {
    cloudRuns.value = []
    cloudError.value = e instanceof Error ? e.message : String(e)
  }
}

async function load() {
  loading.value = true
  lastError.value = ''
  paperError.value = ''
  eventsError.value = ''
  // 云端实例独立拉：慢/挂了不能拖住本机大屏
  void loadCloudRuns()
  try {
    const runsResp = await listLocalRuns()
    let paper: Record<string, unknown> = {}
    try {
      paper = (await getLocalPaperSummary()) as Record<string, unknown>
    } catch (e) {
      paperError.value = e instanceof Error ? e.message : String(e)
    }
    const items = Array.isArray(runsResp?.items) ? runsResp.items : []
    runs.value = items

    cash.value = num(paper?.cash ?? paper?.available_cash ?? 0)
    initialCash.value = num(paper?.initial_cash ?? 0)
    const pos = paper?.positions
    positions.value = pos && typeof pos === 'object' ? (pos as typeof positions.value) : {}

    // 并发拉每个运行中实例的事件流（最多 6 个，避免大屏首屏打太多请求）
    const targets = items.filter((r) => r.status === 'running').slice(0, 6)
    const results = await Promise.allSettled(targets.map((r) => getLocalRunDetail(r.id, 30)))
    const merged: Array<LocalRunEvent & { runName: string }> = []
    const failedReasons: string[] = []
    results.forEach((res, i) => {
      if (res.status === 'rejected') {
        failedReasons.push(res.reason instanceof Error ? res.reason.message : String(res.reason || '读取失败'))
        return
      }
      for (const ev of res.value.events || []) {
        merged.push({ ...ev, runName: targets[i]?.strategyName || '未命名策略' })
      }
    })
    if (failedReasons.length) {
      eventsError.value = `部分实例事件读取失败（${failedReasons.length}/${targets.length}）：${failedReasons[0]}`
    }
    merged.sort((a, b) => String(b.ts).localeCompare(String(a.ts)))
    events.value = merged.slice(0, 40)

    lastRefresh.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  } catch (e) {
    lastError.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

// --- KPI ---------------------------------------------------------------------
const runningRuns = computed(() => runs.value.filter((r) => r.status === 'running'))
const cloudRunning = computed(() => cloudRuns.value.filter((c) => c.status === 'RUNNING'))
/** 大屏要显示所有在跑的实例：本机引擎 + 在线模式下的云端实例 */
const allRunning = computed(() => [...runningRuns.value, ...cloudRunning.value])
const simCount = computed(() => runningRuns.value.filter((r) => r.mode === 'sim').length)
const liveCount = computed(() => runningRuns.value.filter((r) => r.mode === 'live').length)
const cloudRunningCount = computed(() => cloudRunning.value.length)
/** 有实例但都没在跑：告诉用户是异常/已停止，而不是"一条都没有" */
const idleRuns = computed(() => runs.value.filter((r) => r.status !== 'running'))
const idleCloud = computed(() => cloudRuns.value.filter((c) => c.status !== 'RUNNING'))
const errorCount = computed(() => runs.value.filter((r) => r.status === 'error').length)
const totalTicks = computed(() => runs.value.reduce((s, r) => s + num(r.tickCount), 0))
const signalCount = computed(() => events.value.filter((e) => e.kind === 'signal').length)
/**
 * 成交笔数：引擎把模拟成交的 `execution: filled|submitted` 写在 signal 事件的
 * detail（JSON 文本）里，从不单独产出 kind='order' 事件；历史上这里数 kind='order'
 * 恒为 0，大屏出现「信号 7 / 成交 0」的假象。判据见 utils/runtime-events。
 */
const orderCount = computed(() => countExecutionEvents(events.value))
const symbolCount = computed(() => {
  const set = new Set<string>()
  for (const r of runningRuns.value) for (const s of r.symbols || []) if (s) set.add(s)
  for (const s of Object.keys(positions.value)) set.add(s)
  return set.size
})
const positionCost = computed(() =>
  Object.values(positions.value).reduce((s, p) => s + num(p.qty) * num(p.avg_cost), 0)
)
/**
 * 现金比初始资金少的部分 = 已经买成持仓的钱，不是亏掉的钱。
 * 之前这里直接显示「-17.01万 (-17.01%)」并染成下跌色，被读成浮亏；现在按「买入占用」口径出数，
 * 浮盈浮亏只在「持仓成本」那张卡里按成本价说明。
 */
const cashDeployed = computed(() => (initialCash.value > 0 ? Math.max(0, initialCash.value - cash.value) : 0))
const cashDeployedPct = computed(() => (initialCash.value > 0 ? (cashDeployed.value / initialCash.value) * 100 : 0))

/**
 * 状态条三态：本机请求层在引擎冷启动时会等待最多 40 秒（见 local.ts waitLocalEngineReady），
 * 这期间 load() 既没成功也没报错；此前一律显示"运行中"，监控页会把"引擎还没起来"
 * 误报成"一切正常"。首屏等待中显式显示"连接中"。
 */
const liveStatusText = computed(() => {
  if (lastError.value) return '引擎未连接'
  if (errorCount.value > 0) return `${errorCount.value} 项异常`
  return loading.value && !lastRefresh.value ? '连接中' : '运行中'
})

// --- 实时脉冲曲线（按 tick 计数滚动，不编造收益）-----------------------------
const pulses = ref<number[]>(Array.from({ length: 40 }, () => 0))
function pushPulse() {
  pulses.value = [...pulses.value.slice(-39), totalTicks.value]
}
const pulseDelta = computed(() => {
  const p = pulses.value
  return p.slice(1).map((v, i) => Math.max(0, v - p[i]))
})
// --- 中央关系网络图 -----------------------------------------------------------
interface GraphNode {
  id: string
  name: string
  category: number
  symbolSize?: number
  value?: number
  x?: number
  y?: number
}
interface GraphLink {
  source: string
  target: string
  value?: number
}

const networkOption = computed(() => {
  const nodes: GraphNode[] = []
  const links: GraphLink[] = []
  const seen = new Set<string>()

  nodes.push({ id: '__engine', name: '本机引擎', category: 0, symbolSize: 62, x: 0, y: 0 })
  seen.add('__engine')
  interface ActiveRun { id: string; name: string; mode: 'sim' | 'live' | 'cloud'; symbols: string[]; ticks: number }
  const active: ActiveRun[] = [
    ...runningRuns.value.map((r) => ({
      id: `run:${r.id}`,
      name: r.strategyName,
      mode: r.mode === 'live' ? 'live' as const : 'sim' as const,
      symbols: r.symbols || [],
      ticks: num(r.tickCount),
    })),
    ...cloudRuns.value
      .filter((c) => c.status === 'RUNNING')
      .map((c) => ({ id: `cloud:${c.id}`, name: c.name, mode: 'cloud' as const, symbols: c.symbols, ticks: 0 })),
  ]

  // 云端实例挂在自己的「云端服务」节点上，不画到本机引擎下，避免误读成数据在本机
  const cloudActive = active.filter((r) => r.mode === 'cloud')
  if (cloudActive.length) {
    nodes.push({ id: '__cloud', name: '云端服务', category: 4, symbolSize: 44, x: 80, y: -60 })
    seen.add('__cloud')
  }

  for (const run of active) {
    const rid = run.id
    if (!seen.has(rid)) {
      nodes.push({
        id: rid,
        name: run.name.length > 14 ? run.name.slice(0, 13) + '…' : run.name,
        category: run.mode === 'cloud' ? 4 : (run.mode === 'live' ? 2 : 1),
        symbolSize: 34,
        value: run.ticks
      })
      seen.add(rid)
      links.push({ source: run.mode === 'cloud' ? '__cloud' : '__engine', target: rid, value: Math.max(1, run.ticks) })
    }
    for (const sym of run.symbols || []) {
      if (!sym) continue
      const sid = `sym:${sym}`
      if (!seen.has(sid)) {
        nodes.push({ id: sid, name: sym.replace(/^US[A-Z]/, ''), category: 3, symbolSize: 22 })
        seen.add(sid)
      }
      links.push({ source: rid, target: sid, value: 1 })
    }
  }

  // 没有运行实例时，至少把账本持仓标的画出来，网络图不至于完全空
  if (active.length === 0) {
    for (const sym of Object.keys(positions.value)) {
      const sid = `sym:${sym}`
      if (!seen.has(sid)) {
        nodes.push({ id: sid, name: sym.replace(/^US[A-Z]/, ''), category: 3, symbolSize: 24 })
        seen.add(sid)
        links.push({ source: '__engine', target: sid, value: 1 })
      }
    }
  }

  return {
    backgroundColor: 'transparent',
    animationDurationUpdate: 800,
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(10,16,28,0.94)',
      borderColor: '#2a3a5c',
      textStyle: { color: '#cfe0f5', fontSize: 11 },
      formatter: (p: { dataType: string; data: GraphNode | GraphLink; name?: string }) => {
        if (p.dataType === 'edge') return '关联链路'
        const d = p.data as GraphNode
        return `${d.name}${d.value ? ` · tick ${d.value}` : ''}`
      }
    },
    series: [
      {
        type: 'graph',
        layout: 'force',
        roam: true,
        draggable: true,
        force: { repulsion: 190, edgeLength: [70, 130], gravity: 0.12, friction: 0.6 },
        label: { show: true, position: 'right', color: '#8fa6c4', fontSize: 10 },
        edgeSymbol: ['none', 'arrow'],
        edgeSymbolSize: 5,
        lineStyle: { color: '#2b5f7a', width: 1.2, curveness: 0.12, opacity: 0.7 },
        emphasis: { focus: 'adjacency', lineStyle: { width: 2.4, color: '#4fd1e8' } },
        categories: [
          { name: '引擎', itemStyle: { color: '#e9b872' } },
          { name: '模拟策略', itemStyle: { color: '#3fd6c0' } },
          { name: '实盘策略', itemStyle: { color: '#ff5c72' } },
          { name: '标的', itemStyle: { color: '#5b8def' } },
          { name: '云端实例', itemStyle: { color: '#b98cf0' } }
        ],
        data: nodes.map((n) => ({
          ...n,
          itemStyle: {
            color: undefined,
            shadowBlur: n.category === 0 ? 24 : 12,
            shadowColor: n.category === 0 ? '#e9b87288' : '#3fd6c066'
          }
        })),
        links
      }
    ]
  }
})

// --- 波形图 ------------------------------------------------------------------
const pulseOption = computed(() => ({
  backgroundColor: 'transparent',
  grid: { left: 4, right: 4, top: 6, bottom: 4 },
  xAxis: { type: 'category', show: false, data: pulses.value.map((_, i) => i) },
  // 画累计 tick 而非增量：累计值单调上升，波形有起伏且不会出现"全是 0 的平线"
  yAxis: { type: 'value', show: false, min: 0, max: Math.max(1, ...pulses.value) },
  tooltip: { show: false },
  series: [
    {
      type: 'line',
      data: pulses.value,
      smooth: true,
      symbol: 'none',
      lineStyle: { color: '#3fd6c0', width: 1.6, shadowBlur: 8, shadowColor: '#3fd6c088' },
      areaStyle: {
        color: {
          type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [
            { offset: 0, color: 'rgba(63,214,192,0.28)' },
            { offset: 1, color: 'rgba(63,214,192,0)' }
          ]
        }
      }
    }
  ]
}))

// --- 持仓分布柱状 -------------------------------------------------------------
const distributionOption = computed(() => {
  const rows = Object.entries(positions.value)
    .map(([sym, p]) => ({ sym: sym.replace(/^US[A-Z]/, ''), cost: num(p.qty) * num(p.avg_cost) }))
    .sort((a, b) => b.cost - a.cost)
    .slice(0, 8)
  return {
    backgroundColor: 'transparent',
    grid: { left: 62, right: 16, top: 6, bottom: 18 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      backgroundColor: 'rgba(10,16,28,0.94)', borderColor: '#2a3a5c',
      textStyle: { color: '#cfe0f5', fontSize: 11 },
      formatter: (ps: Array<{ name: string; value: number }>) => `${ps[0].name}<br/>成本 ¥${fmtNum(ps[0].value)}`
    },
    xAxis: {
      type: 'value', splitLine: { lineStyle: { color: '#182438' } },
      axisLabel: { color: '#5c7292', fontSize: 9, formatter: (v: number) => v >= 10000 ? `${(v / 10000).toFixed(0)}万` : String(v) }
    },
    yAxis: {
      type: 'category', data: rows.map((r) => r.sym).reverse(),
      axisLabel: { color: '#8fa6c4', fontSize: 10 }, axisLine: { show: false }, axisTick: { show: false }
    },
    series: [
      {
        type: 'bar', data: rows.map((r) => r.cost).reverse(), barWidth: '58%',
        itemStyle: {
          borderRadius: [0, 3, 3, 0],
          color: {
            type: 'linear', x: 0, y: 0, x2: 1, y2: 0,
            colorStops: [{ offset: 0, color: '#1f6f78' }, { offset: 1, color: '#3fd6c0' }]
          }
        }
      }
    ]
  }
})

// --- 工具 --------------------------------------------------------------------
function fmtNum(v: number, digits = 2): string {
  return v.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}
function fmtCompact(v: number): string {
  if (Math.abs(v) >= 10000) return `${(v / 10000).toFixed(2)}万`
  return fmtNum(v, 0)
}
function eventMeta(kind: string): { label: string; cls: string } {
  if (kind === 'signal') return { label: '信号', cls: 'ev-signal' }
  if (kind === 'order') return { label: '成交', cls: 'ev-order' }
  if (kind === 'error') return { label: '异常', cls: 'ev-error' }
  return { label: '信息', cls: 'ev-info' }
}
function eventTime(ts: string): string {
  if (!ts) return '--:--:--'
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return String(ts).slice(11, 19)
  return d.toLocaleTimeString('zh-CN', { hour12: false })
}
function goRuns() {
  router.push('/agent/trading-hub?tab=runs')
}

onMounted(() => {
  tickClock()
  clockTimer = window.setInterval(tickClock, CLOCK_MS)
  void load()
  pushPulse()
  refreshTimer = window.setInterval(() => { void load(); pushPulse() }, REFRESH_MS)
})
onUnmounted(() => {
  if (clockTimer) window.clearInterval(clockTimer)
  if (refreshTimer) window.clearInterval(refreshTimer)
})
</script>

<template>
  <div class="runtime-screen">
    <!-- 顶部标题栏 -->
    <header class="rs-header">
      <div class="rs-header-left">
        <span class="rs-mark">KK</span>
        <div class="rs-title-wrap">
          <div class="rs-title">MODEL RUNTIME <span class="rs-slash">//</span> 模型运行监控</div>
          <div class="rs-subtitle">LOCAL ENGINE · 本机引擎实时态势 · 数据不出网</div>
        </div>
      </div>
      <div class="rs-header-right">
        <span
          class="rs-live"
          :class="{
            'is-error': !!lastError || errorCount > 0,
            'is-waiting': !lastError && loading && !lastRefresh
          }"
        >
          <i class="rs-dot"></i>{{ liveStatusText }}
        </span>
        <span class="rs-clock">{{ clock }}</span>
        <span class="rs-refresh">刷新 {{ lastRefresh || '--:--:--' }}</span>
        <button class="rs-icon-btn" title="刷新" :disabled="loading" @click="load">⟳</button>
      </div>
    </header>

    <div v-if="lastError" class="rs-error">
      {{ lastError }}
      <button @click="load">重试</button>
      <button @click="goRuns">去策略运行页排查 →</button>
    </div>

    <!-- KPI 条 -->
    <section class="rs-kpis">
      <div class="rs-kpi">
        <div class="rs-kpi-label">运行中实例 <span>RUNNING</span></div>
        <div class="rs-kpi-value">{{ allRunning.length }}<small>个</small></div>
        <div class="rs-kpi-foot">
          <b class="c-sim">模拟 {{ simCount }}</b> · <b class="c-live">实盘 {{ liveCount }}</b>
          <template v-if="cloudRunningCount"> · <b class="c-cloud">云端 {{ cloudRunningCount }}</b></template>
        </div>
      </div>
      <div class="rs-kpi">
        <div class="rs-kpi-label">执行链路 <span>TICKS</span></div>
        <div class="rs-kpi-value">{{ fmtCompact(totalTicks) }}</div>
        <div class="rs-kpi-foot">累计探测次数</div>
      </div>
        <div class="rs-kpi">
        <div class="rs-kpi-label">信号 / 成交 <span>SIGNALS</span></div>
        <div class="rs-kpi-value">{{ signalCount }}<small class="sep">/</small>{{ orderCount }}</div>
        <div class="rs-kpi-foot">近 {{ events.length }} 条事件</div>
      </div>
      <div class="rs-kpi">
        <div class="rs-kpi-label">跟踪标的 <span>SYMBOLS</span></div>
        <div class="rs-kpi-value">{{ symbolCount }}<small>只</small></div>
        <div class="rs-kpi-foot">{{ Object.keys(positions).length }} 只有持仓</div>
      </div>
      <div class="rs-kpi rs-kpi--accent">
        <div class="rs-kpi-label">本机模拟盘现金 <span>CASH</span></div>
        <div class="rs-kpi-value">¥{{ fmtCompact(cash) }}</div>
        <div class="rs-kpi-foot">
          已买入占用 {{ fmtCompact(cashDeployed) }} ({{ cashDeployedPct.toFixed(2) }}%)
        </div>
        <div class="rs-kpi-note">买入占用的钱变成持仓，不是浮亏</div>
      </div>
      <div class="rs-kpi">
        <div class="rs-kpi-label">本机持仓成本 <span>POSITION</span></div>
        <div class="rs-kpi-value">¥{{ fmtCompact(positionCost) }}</div>
        <div class="rs-kpi-foot">按成本价 · 不含浮盈</div>
      </div>
    </section>

    <div v-if="onlineMode" class="rs-source-note">
      资金卡与标的数据来自本机引擎的纸面账本，且按账号隔离（当前只显示本账号名下的模拟盘持仓），与云端资产是两套账；在线资产请回工作台 / 账户台账查看。
      <template v-if="cloudRunningCount">云端实例 {{ cloudRunningCount }} 个只展示状态与标的，逐笔事件以云端台账为准。</template>
    </div>
    <div v-if="cloudError" class="rs-source-note rs-source-note--warn">
      云端实例读取失败：{{ cloudError }}。未成功的部分当前不显示。
      <button class="rs-note-retry" @click="loadCloudRuns">重试</button>
    </div>
    <div v-if="cloudNamesError" class="rs-source-note rs-source-note--warn">
      云端策略名称读取失败：{{ cloudNamesError }}。实例名称暂按编号展示。
      <button class="rs-note-retry" @click="loadCloudRuns">重试</button>
    </div>
    <div v-if="paperError && !lastError" class="rs-source-note rs-source-note--warn">
      本机模拟盘账本读取失败：{{ paperError }}。资金与持仓暂按空值展示。
      <button class="rs-note-retry" @click="load">重试</button>
    </div>
    <div v-if="eventsError" class="rs-source-note rs-source-note--warn">
      本机运行事件读取失败：{{ eventsError }}。
      <button class="rs-note-retry" @click="load">重试</button>
    </div>

    <!-- 主区 -->
    <section class="rs-main">
      <!-- 左：实时脉冲 -->
      <div class="rs-panel rs-panel--pulse">
        <div class="rs-panel-head"><span>实时脉冲</span><small>TICK PULSE</small></div>
        <VChart class="rs-pulse-chart" :option="pulseOption" autoresize />
        <div class="rs-pulse-stats">
          <div><label>累计 TICK</label><b>{{ fmtCompact(totalTicks) }}</b></div>
          <div><label>本轮增量</label><b>{{ pulseDelta.at(-1) || 0 }}</b></div>
        </div>
        <div class="rs-panel-foot">每 {{ REFRESH_MS / 1000 }} 秒采样一次执行链路</div>
      </div>

      <!-- 中：关系网络 -->
      <div class="rs-panel rs-panel--net">
        <div class="rs-panel-head">
          <span>策略运行图谱</span>
          <small>ENGINE → STRATEGY → SYMBOL</small>
          <div class="rs-legend">
            <i class="lg lg-engine"></i>引擎
            <i class="lg lg-sim"></i>模拟
            <i class="lg lg-live"></i>实盘
            <i class="lg lg-cloud"></i>云端
            <i class="lg lg-sym"></i>标的
          </div>
        </div>
        <VChart v-if="allRunning.length || Object.keys(positions).length" class="rs-net-chart" :option="networkOption" autoresize />
        <div v-else class="rs-empty">
          <div class="rs-empty-icon">◎</div>
          <div class="rs-empty-title">暂无运行中的模型</div>
          <div v-if="idleRuns.length || idleCloud.length" class="rs-empty-desc">
            已有 {{ idleRuns.length + idleCloud.length }} 个实例但都不在运行：异常
            {{ [...idleRuns, ...idleCloud].filter((r) => String(r.status).toUpperCase() === 'ERROR').length }} 个，
            已停止
            {{ [...idleRuns, ...idleCloud].filter((r) => String(r.status).toUpperCase() !== 'ERROR').length }} 个。去实例列表看原因或重新启动。
          </div>
          <div v-else class="rs-empty-desc">启动一个策略实例后，策略—标的关联图谱将在这里实时绘制</div>
          <button @click="goRuns">去启动运行 →</button>
        </div>
      </div>

      <!-- 右：持仓分布 -->
      <div class="rs-panel rs-panel--dist">
        <div class="rs-panel-head"><span>持仓分布</span><small>BY COST</small></div>
        <div v-if="paperError" class="rs-empty rs-empty--sm">
          <div class="rs-empty-icon">▤</div>
          <div class="rs-empty-desc">持仓数据读取失败</div>
        </div>
        <VChart v-else-if="Object.keys(positions).length" class="rs-dist-chart" :option="distributionOption" autoresize />
        <div v-else class="rs-empty rs-empty--sm">
          <div class="rs-empty-icon">▤</div>
          <div class="rs-empty-desc">暂无持仓</div>
        </div>
      </div>
    </section>

    <!-- 底部：事件决策栈 -->
    <section class="rs-events">
      <div class="rs-events-head">
        <span>决策栈 <small>DECISION STACK</small></span>
        <span class="rs-events-hint">信号 → 裁决 → 成交 → 复盘，全链路留痕</span>
      </div>
      <div class="rs-events-body">
        <template v-if="events.length">
          <div v-for="ev in events" :key="`${ev.id}-${ev.ts}`" class="rs-event" :class="eventMeta(ev.kind).cls">
            <span class="rs-ev-time">{{ eventTime(ev.ts) }}</span>
            <span class="rs-ev-kind">{{ eventMeta(ev.kind).label }}</span>
            <span class="rs-ev-name">{{ ev.runName }}</span>
            <span class="rs-ev-sym">{{ ev.symbol || '—' }}</span>
            <span class="rs-ev-detail">{{ eventDetailText(ev) }}</span>
          </div>
        </template>
        <div v-else-if="eventsError" class="rs-events-empty">事件流读取失败：{{ eventsError }}，请点击上方重试或等待下轮刷新</div>
        <div v-else class="rs-events-empty">暂无事件 · 模型运行时产生的信号、成交与异常会实时出现在这里</div>
      </div>
    </section>
  </div>
</template>

<style scoped lang="scss">
.runtime-screen {
  --rs-bg: var(--kk-bg-content);
  --rs-panel: var(--kk-a-x0e1522-820);
  --rs-border: var(--kk-border);
  --rs-cyan: var(--kk-info-cyan);
  --rs-gold: var(--kk-brand);
  --rs-red: var(--kk-danger);
  --rs-text: var(--kk-text-primary);
  --rs-muted: var(--kk-text-tertiary);

  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 16px 14px;
  overflow: auto;
  color: var(--rs-text);
  background:
    radial-gradient(ellipse at 50% 0%, var(--kk-a-x2d608c-160), transparent 60%),
    linear-gradient(var(--kk-a-teal-025) 1px, transparent 1px),
    linear-gradient(90deg, var(--kk-a-teal-025) 1px, transparent 1px),
    var(--rs-bg);
  background-size: 100% 100%, 32px 32px, 32px 32px, 100% 100%;
  font-family: var(--kk-font-family-numeric), var(--kk-font-family-base);
}

.rs-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border: 1px solid var(--rs-border);
  border-radius: var(--kk-radius-sm);
  background: linear-gradient(90deg, var(--kk-a-teal-060), transparent 40%);
  flex: 0 0 auto;
}
.rs-header-left { display: flex; align-items: center; gap: 12px; }
.rs-mark {
  width: 34px; height: 34px; display: grid; place-items: center;
  border: 1px solid var(--rs-gold); border-radius: var(--kk-radius-control);
  color: var(--rs-gold); font-weight: 700; font-size: var(--kk-font-size-base);
  box-shadow: 0 0 14px var(--kk-a-amber2-180);
}
.rs-title { font-size: var(--kk-font-size-md); font-weight: 700; letter-spacing: 0.4px; }
.rs-slash { color: var(--rs-gold); margin: 0 4px; }
.rs-subtitle { font-size: var(--kk-font-size-2xs); color: var(--rs-muted); margin-top: 2px; letter-spacing: 0.5px; }
.rs-header-right { display: flex; align-items: center; gap: 14px; font-size: var(--kk-font-size-sm); }
.rs-live {
  display: inline-flex; align-items: center; gap: 6px;
  color: var(--rs-cyan); font-weight: 600;
  &.is-error { color: var(--rs-red); }
  &.is-waiting { color: var(--rs-gold); }
}
.rs-dot {
  width: 7px; height: 7px; border-radius: 50%; background: currentColor;
  box-shadow: 0 0 10px currentColor; animation: rs-pulse 1.6s ease-in-out infinite;
}
@keyframes rs-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }
.rs-clock { font-size: var(--kk-font-size-xl); font-weight: 700; letter-spacing: 1px; color: var(--rs-text); }
.rs-refresh { color: var(--rs-muted); font-size: var(--kk-font-size-xs); }
.rs-icon-btn {
  border: 1px solid var(--rs-border); background: transparent; color: var(--rs-cyan);
  width: 28px; height: 28px; border-radius: var(--kk-radius-xs); cursor: pointer; font-size: var(--kk-font-size-md);
  &:hover { background: var(--kk-a-teal-100); }
  &:disabled { opacity: 0.4; cursor: default; }
}
.rs-error {
  padding: 8px 12px; border: 1px solid var(--rs-red); border-radius: var(--kk-radius-control);
  color: var(--rs-red); font-size: var(--kk-font-size-sm); display: flex; justify-content: space-between;
  background: var(--kk-a-xff5c72-070);
  button { background: transparent; border: 0; color: var(--rs-red); cursor: pointer; text-decoration: underline; }
}

.rs-source-note {
  margin: 6px 0 2px;
  padding: 6px 10px;
  border: 1px solid var(--kk-a-x4dd0e1-280);
  border-radius: var(--kk-radius-control);
  background: var(--kk-a-x4dd0e1-060);
  color: var(--rs-muted);
  font-size: var(--kk-font-size-sm);
  &--warn { border-color: var(--kk-a-amber2-350); background: var(--kk-a-amber2-070); color: var(--rs-gold); }
  line-height: 1.6;
}
.rs-note-retry {
  background: transparent; border: 0; padding: 0; margin-left: 6px;
  color: var(--rs-gold); cursor: pointer; text-decoration: underline; font-size: inherit;
}

.rs-kpis {
  display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; flex: 0 0 auto;
}
.rs-kpi {
  position: relative; overflow: hidden;
  padding: 10px 12px; border: 1px solid var(--rs-border); border-radius: var(--kk-radius-sm);
  background: var(--rs-panel);
  &::before { content: ''; position: absolute; left: 0; top: 0; bottom: 0; width: 2px; background: var(--rs-cyan); opacity: 0.6; }
  &--accent::before { background: var(--rs-gold); }
}
.rs-kpi-label { font-size: var(--kk-font-size-xs); color: var(--rs-muted); display: flex; justify-content: space-between; align-items: baseline; }
.rs-kpi-label span { font-size: var(--kk-font-size-3xs); opacity: 0.6; letter-spacing: 0.6px; }
.rs-kpi-value {
  font-size: clamp(16px, 1.7vw, 24px); font-weight: 700; margin: 4px 0 2px;
  line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.rs-kpi-value small { font-size: 0.62em; font-weight: 500; color: var(--rs-muted); margin-left: 2px; }
.rs-kpi-value .sep { color: var(--rs-muted); margin: 0 4px; }
.rs-kpi-foot { font-size: var(--kk-font-size-2xs); color: var(--rs-muted); }
/* 「买入占用」不是涨跌，别用红绿色；再补一行小字说清含义 */
.rs-kpi-note { font-size: var(--kk-font-size-3xs); color: var(--rs-muted); opacity: 0.7; }
.c-sim { color: var(--rs-cyan); } .c-live { color: var(--rs-red); } .c-cloud { color: var(--kk-icon-purple); }
.c-up { color: var(--rs-cyan); } .c-down { color: var(--rs-red); }

.rs-main {
  display: grid; grid-template-columns: 220px minmax(0, 1fr) 280px; gap: 10px;
  flex: 1 1 auto; min-height: 340px;
}
.rs-panel {
  position: relative; display: flex; flex-direction: column; min-height: 0;
  border: 1px solid var(--rs-border); border-radius: var(--kk-radius-sm);
  background: var(--rs-panel); overflow: hidden;
}
.rs-panel-head {
  display: flex; align-items: center; gap: 8px; padding: 8px 12px;
  border-bottom: 1px solid var(--rs-border); font-size: var(--kk-font-size-sm); font-weight: 600;
  flex: 0 0 auto; white-space: nowrap; overflow: hidden;
  > span:first-child { flex: 0 0 auto; }
  small { color: var(--rs-muted); font-weight: 400; font-size: var(--kk-font-size-3xs); letter-spacing: 0.5px; overflow: hidden; text-overflow: ellipsis; }
}
.rs-pulse-chart { flex: 1; min-height: 120px; width: 100%; }
.rs-pulse-stats { display: flex; gap: 16px; padding: 6px 12px; border-top: 1px solid var(--rs-border); }
.rs-pulse-stats div { display: flex; flex-direction: column; }
.rs-pulse-stats label { font-size: var(--kk-font-size-3xs); color: var(--rs-muted); }
.rs-pulse-stats b { font-size: var(--kk-font-size-lg); color: var(--rs-cyan); }
.rs-panel-foot { padding: 6px 12px; font-size: var(--kk-font-size-3xs); color: var(--rs-muted); border-top: 1px solid var(--rs-border); }

.rs-legend {
  margin-left: auto; display: flex; align-items: center; gap: 5px;
  font-size: var(--kk-font-size-3xs); color: var(--rs-muted); font-weight: 400;
  flex: 0 0 auto; white-space: nowrap;
}
.lg { width: 7px; height: 7px; border-radius: 50%; display: inline-block; margin-left: 6px; }
.lg-engine { background: var(--rs-gold); } .lg-sim { background: var(--rs-cyan); }
.lg-live { background: var(--rs-red); } .lg-sym { background: var(--kk-brand); } .lg-cloud { background: var(--kk-icon-purple); }
.rs-net-chart { flex: 1; min-height: 0; width: 100%; }
.rs-dist-chart { flex: 1; min-height: 0; width: 100%; }
.rs-empty {
  flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 8px; text-align: center; padding: 24px; color: var(--rs-muted);
  &--sm { gap: 4px; }
}
.rs-empty-icon { font-size: var(--kk-font-size-display-xl); color: var(--rs-cyan); opacity: 0.5; }
.rs-empty-title { font-size: var(--kk-font-size-base); color: var(--rs-text); font-weight: 600; }
.rs-empty-desc { font-size: var(--kk-font-size-xs); max-width: 300px; line-height: 1.6; }
.rs-empty button {
  margin-top: 6px; padding: 6px 14px; border: 1px solid var(--rs-cyan);
  background: var(--kk-a-teal-080); color: var(--rs-cyan);
  border-radius: var(--kk-radius-xs); cursor: pointer; font-size: var(--kk-font-size-xs);
  &:hover { background: var(--kk-a-teal-180); }
}

.rs-events {
  flex: 0 0 auto; border: 1px solid var(--rs-border); border-radius: var(--kk-radius-sm);
  background: var(--rs-panel); overflow: hidden;
}
.rs-events-head {
  display: flex; justify-content: space-between; align-items: center;
  padding: 8px 12px; border-bottom: 1px solid var(--rs-border); font-size: var(--kk-font-size-sm); font-weight: 600;
  small { color: var(--rs-muted); font-weight: 400; font-size: var(--kk-font-size-3xs); letter-spacing: 0.5px; margin-left: 6px; }
}
.rs-events-hint { font-size: var(--kk-font-size-2xs); color: var(--rs-muted); font-weight: 400; }
.rs-events-body {
  max-height: 160px; overflow: auto;
  display: grid; grid-template-columns: repeat(2, 1fr); gap: 1px 12px; padding: 6px 12px;
}
.rs-event {
  display: grid; grid-template-columns: 66px 38px minmax(0, 1fr) 76px 110px;
  gap: 8px; align-items: center; padding: 5px 6px; font-size: var(--kk-font-size-2xs);
  border-bottom: 1px solid var(--kk-a-x1c2b42-600);
  border-left: 2px solid transparent;
  &.ev-signal { border-left-color: var(--rs-cyan); }
  &.ev-order { border-left-color: var(--rs-gold); }
  &.ev-error { border-left-color: var(--rs-red); }
  &.ev-info { border-left-color: var(--kk-brand); }
}
.rs-ev-time { color: var(--rs-muted); }
.rs-ev-kind { font-weight: 600; text-align: center; border-radius: var(--kk-radius-3xs); padding: 1px 0; background: var(--kk-a-w-050); }
.ev-signal .rs-ev-kind { color: var(--rs-cyan); }
.ev-order .rs-ev-kind { color: var(--rs-gold); }
.ev-error .rs-ev-kind { color: var(--rs-red); }
.ev-info .rs-ev-kind { color: var(--kk-brand); }
.rs-ev-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rs-ev-sym { color: var(--rs-text); }
.rs-ev-detail { color: var(--rs-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rs-events-empty { grid-column: 1 / -1; padding: 20px; text-align: center; color: var(--rs-muted); font-size: var(--kk-font-size-xs); }

@media (max-width: 1200px) {
  .rs-kpis { grid-template-columns: repeat(3, 1fr); }
  .rs-main { grid-template-columns: 180px minmax(0, 1fr) 240px; }
  .rs-events-body { grid-template-columns: 1fr; }
}

/* 980 以下三栏已经压成竖排字（浏览器/窄窗演示），改成两段式：上下文单独一行，图谱+持仓并排 */
@media (max-width: 980px) {
  .rs-header { flex-wrap: wrap; gap: 8px; }
  .rs-header-right { gap: 8px; flex-wrap: wrap; }
  .rs-kpis { grid-template-columns: repeat(2, 1fr); }
  .rs-main { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-template-areas: 'net dist' 'pulse dist'; }
  .rs-panel--net { grid-area: net; min-height: 300px; }
  .rs-panel--dist { grid-area: dist; min-height: 300px; }
  .rs-panel--pulse { grid-area: pulse; min-height: 150px; }
  .rs-pulse-chart { min-height: 90px; }
  .rs-events-body { grid-template-columns: 1fr; }
  .rs-event { grid-template-columns: 56px 34px minmax(0, 1fr); }
  .rs-ev-sym, .rs-ev-detail { display: none; }
}
</style>
