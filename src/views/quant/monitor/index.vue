<template>
  <div class="quant-monitor">
    <BreadcrumbNav />
    <PageHeader title="量化引擎监控" description="实时监控引擎运行状态、任务进度与交易信号">
      <template #actions>
        <div class="stream-indicator">
          <span class="stream-dot" :class="streamStatusClass" />
          <span class="stream-text">{{ streamStatusText }}</span>
        </div>
      </template>
    </PageHeader>

    <div class="monitor-layout">
      <!-- ========== 左列：引擎健康摘要 ========== -->
      <aside class="monitor-col monitor-col--left">
        <section class="panel-section">
          <div class="section-title">引擎健康</div>
          <div class="health-list">
            <div class="health-item">
              <el-icon aria-hidden="true" class="health-icon" :class="engineStatusClass"><Monitor /></el-icon>
              <div class="health-body">
                <div class="health-label">引擎状态</div>
                <div class="health-value" :class="engineStatusClass">{{ engineStatusText }}</div>
              </div>
            </div>
            <div class="health-item">
              <el-icon aria-hidden="true" class="health-icon" style="color: var(--accent)"><Cpu /></el-icon>
              <div class="health-body">
                <div class="health-label">CPU 使用率</div>
                <el-progress :percentage="cpuPercent" :color="cpuColor" :stroke-width="6" />
              </div>
            </div>
            <div class="health-item">
              <el-icon aria-hidden="true" class="health-icon" style="color: var(--up)"><Histogram /></el-icon>
              <div class="health-body">
                <div class="health-label">内存使用</div>
                <el-progress :percentage="memPercent" :color="memColor" :stroke-width="6" />
              </div>
            </div>
            <div class="health-item">
              <el-icon aria-hidden="true" class="health-icon" style="color: var(--finance-warn)"><Connection /></el-icon>
              <div class="health-body">
                <div class="health-label">gRPC 活跃流</div>
                <div class="health-value">{{ overview?.engine.activeStreams ?? '--' }}</div>
              </div>
            </div>
            <div class="health-item">
              <el-icon aria-hidden="true" class="health-icon" style="color: var(--tx-3)"><Timer /></el-icon>
              <div class="health-body">
                <div class="health-label">运行时长</div>
                <div class="health-value">{{ uptimeText }}</div>
              </div>
            </div>
          </div>
        </section>

        <section class="panel-section">
          <div class="section-title">引擎详情</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="HTTP 状态">{{ overview?.engine.status ?? '--' }}</el-descriptions-item>
            <el-descriptions-item label="gRPC 存活">
              <el-tag :type="overview?.engine.grpcAlive ? 'success' : 'danger'">
                {{ overview?.engine.grpcAlive ? '正常' : '不可达' }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="磁盘使用">{{ diskText }}</el-descriptions-item>
            <el-descriptions-item label="内存">{{ memText }}</el-descriptions-item>
            <el-descriptions-item label="已注册策略">
              <el-tag v-for="s in (overview?.engine.registeredStrategies ?? [])" :key="s" style="margin-right: 6px;">{{ s }}</el-tag>
              <span v-if="!overview?.engine.registeredStrategies?.length">--</span>
            </el-descriptions-item>
          </el-descriptions>
        </section>

        <section class="panel-section">
          <div class="section-title">交易通道状态</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="通道连通">
              <el-tag :type="relayConnected ? 'success' : 'danger'" size="small">{{ relayConnected ? '已连接' : '不可达' }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="探测延迟">{{ relayStatus.latencyMs ?? '--' }} ms</el-descriptions-item>
            <el-descriptions-item label="设备/认证">{{ relayMessage || '--' }}</el-descriptions-item>
            <el-descriptions-item label="调用ID">
              <span class="mono">{{ relayStatus.callId || '--' }}</span>
            </el-descriptions-item>
          </el-descriptions>
        </section>
      </aside>

      <!-- ========== 中列：主图 + 信号流 ========== -->
      <main class="monitor-col monitor-col--main">
        <MonitorCharts
          :engine="overview?.engine ?? null"
          :tasks="overview?.tasks ?? null"
          :instances="overview?.instances ?? null"
          :perf="perf"
        />

        <section class="panel-section">
          <div class="section-title card-header-flex">
            <span>信号实时流</span>
            <el-tag size="small" :type="streamStatusType">{{ filteredSignals.length }} 条</el-tag>
          </div>
          <div class="signal-filter">
            <el-select v-model="filter.direction" placeholder="方向" size="small" clearable style="width: 104px">
              <el-option label="买入" value="BUY" />
              <el-option label="卖出" value="SELL" />
              <el-option label="持有" value="HOLD" />
            </el-select>
            <el-select v-model="filter.risk" placeholder="风控结论" size="small" clearable style="width: 118px">
              <el-option label="通过" value="PASS" />
              <el-option label="拒绝" value="REJECT" />
              <el-option label="转人工" value="MANUAL" />
            </el-select>
            <el-select v-model="filter.fill" placeholder="成交状态" size="small" clearable style="width: 118px">
              <el-option label="已成交" value="FILLED" />
              <el-option label="待成交" value="PENDING" />
              <el-option label="已拒绝" value="REJECTED" />
              <el-option label="持有" value="HOLD" />
            </el-select>
            <el-input
              v-model="filter.keyword"
              size="small"
              clearable
              placeholder="策略 / 标的 / 实例 / 通道单号"
              style="width: 220px"
            />
          </div>
          <el-table :data="filteredSignals" stripe size="small" max-height="320" style="width: 100%" @row-click="onSignalRowClick">
            <el-table-column prop="ts" label="时间" width="90">
              <template #default="{ row }">{{ formatTimeStr(String(row.ts)) }}</template>
            </el-table-column>
            <el-table-column prop="strategyName" label="策略" min-width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ row.strategyName || '-' }}</template>
            </el-table-column>
            <el-table-column prop="instanceId" label="实例ID" width="140" show-overflow-tooltip>
              <template #default="{ row }"><span class="mono">{{ row.instanceId || '-' }}</span></template>
            </el-table-column>
            <el-table-column prop="action" label="方向" width="70">
              <template #default="{ row }">
                <el-tag :type="row.action === 'BUY' ? 'success' : row.action === 'SELL' ? 'danger' : 'info'" size="small">{{ row.action }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="symbol" label="标的" width="90" />
            <el-table-column prop="quantity" label="数量" width="70" />
            <el-table-column label="风控" width="80">
              <template #default="{ row }">
                <el-tag
                  :type="row.riskDecision === 'PASS' ? 'success' : row.riskDecision === 'REJECT' ? 'danger' : 'warning'"
                  size="small"
                >{{ row.riskDecision || '-' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="成交状态" width="90">
              <template #default="{ row }">
                <el-tag :type="fillStatusType(row.fillStatus)" size="small">{{ row.fillStatus || '待成交' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="relayOrderId" label="通道单号" width="130" show-overflow-tooltip>
              <template #default="{ row }"><span class="mono">{{ row.channelOrderId || row.relayOrderId || '-' }}</span></template>
            </el-table-column>
            <el-table-column prop="reason" label="原因/拒绝理由" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.fillStatus === 'REJECTED' ? (row.rejectReason || row.reason) : row.reason }}</template>
            </el-table-column>
          </el-table>
        </section>

        <KlineChartCard :default-symbol="selectedSymbol || signals[0]?.symbol || ''" />
        <EngineLogPanel />
      </main>

      <!-- ========== 右列：资金/风控摘要 ========== -->
      <aside class="monitor-col monitor-col--right">
        <section class="panel-section">
          <div class="section-title card-header-flex">
            <span>实时净值 / 持仓</span>
            <el-tag size="small" :type="portfolioSourceType">{{ portfolioSourceText }}</el-tag>
          </div>
          <el-row :gutter="12">
            <el-col :span="8"><el-statistic title="总资产"><template #default>{{ fmtAsset(portfolio?.totalAsset) }}</template></el-statistic></el-col>
            <el-col :span="8"><el-statistic title="可用资金"><template #default>{{ fmtAsset(portfolio?.available) }}</template></el-statistic></el-col>
            <el-col :span="8"><el-statistic title="持仓市值"><template #default>{{ fmtAsset(portfolio?.marketValue) }}</template></el-statistic></el-col>
          </el-row>
          <el-table :data="portfolioPositions" size="small" max-height="180" style="width: 100%; margin-top: 10px">
            <el-table-column prop="symbol" label="标的" width="110" />
            <el-table-column prop="quantity" label="数量" show-overflow-tooltip />
            <el-table-column prop="cost" label="成本" show-overflow-tooltip />
          </el-table>
          <div v-if="portfolioFallback" class="fallback-tip">{{ portfolioFallback }}</div>
        </section>

        <section class="panel-section">
          <div class="section-title">绩效仪表盘</div>
          <el-row :gutter="8">
            <el-col :span="6"><el-statistic title="信号总数" :value="perf.totalSignals ?? 0" /></el-col>
            <el-col :span="6"><el-statistic title="已成交" :value="perf.filled ?? 0" :value-style="{ color: 'var(--up)' }" /></el-col>
            <el-col :span="6"><el-statistic title="被拒绝" :value="perf.rejected ?? 0" :value-style="{ color: 'var(--down)' }" /></el-col>
            <el-col :span="6"><el-statistic title="成交率" :value="perf.fillRate ?? 0" :formatter="(v: number) => `${v}%`" /></el-col>
          </el-row>
          <div class="perf-meta">
            标的数 {{ perf.symbolCount ?? 0 }} ｜ 买入额 {{ moneyText(perf.buyAmount) }} ｜ 卖出额 {{ moneyText(perf.sellAmount) }}
          </div>
        </section>

        <section class="panel-section">
          <div class="section-title card-header-flex">
            <span>异常与风控事件</span>
            <el-tag size="small" type="danger">今日拒绝 {{ riskEvents.rejectedToday ?? 0 }}</el-tag>
          </div>
          <el-table :data="riskEventRows" size="small" max-height="240" style="width: 100%">
            <el-table-column prop="createTime" label="时间" width="100">
              <template #default="{ row }">{{ formatTimeStr(row.createTime) }}</template>
            </el-table-column>
            <el-table-column prop="symbol" label="标的" width="90" />
            <el-table-column prop="action" label="方向" width="64">
              <template #default="{ row }">
                <el-tag :type="row.action === 'BUY' ? 'success' : row.action === 'SELL' ? 'danger' : 'info'" size="small">{{ row.action }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="decision" label="决策" width="86">
              <template #default="{ row }">
                <el-tag :type="row.decision === 'REJECTED' ? 'danger' : row.decision === 'APPROVED' ? 'success' : 'warning'" size="small">{{ row.decision }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="hitRuleCode" label="规则" width="104" show-overflow-tooltip />
            <el-table-column prop="decisionReason" label="原因" min-width="110" show-overflow-tooltip />
          </el-table>
          <div v-if="(riskEvents.total ?? 0) > 8" class="risk-more">
            共 {{ riskEvents.total }} 条，已展示最近 8 条
          </div>
        </section>

        <section class="panel-section">
          <div class="section-title">回测任务统计</div>
          <el-row :gutter="8">
            <el-col :span="6"><el-statistic title="排队中" :value="overview?.tasks.queued ?? 0" /></el-col>
            <el-col :span="6"><el-statistic title="执行中" :value="overview?.tasks.running ?? 0" /></el-col>
            <el-col :span="6"><el-statistic title="今日完成" :value="overview?.tasks.todayDone ?? 0" /></el-col>
            <el-col :span="6"><el-statistic title="今日失败" :value="overview?.tasks.todayFailed ?? 0" :value-style="{ color: 'var(--down)' }" /></el-col>
          </el-row>
          <div class="section-title" style="margin-top: 12px">实盘实例统计</div>
          <el-row :gutter="8">
            <el-col :span="8"><el-statistic title="运行中" :value="overview?.instances.running ?? 0" :value-style="{ color: 'var(--up)' }" /></el-col>
            <el-col :span="8"><el-statistic title="异常" :value="overview?.instances.error ?? 0" :value-style="{ color: 'var(--down)' }" /></el-col>
            <el-col :span="8"><el-statistic title="总计" :value="overview?.instances.total ?? 0" /></el-col>
          </el-row>
        </section>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onUnmounted, shallowReactive } from 'vue'
import { Monitor, Cpu, Histogram, Connection, Timer } from '@element-plus/icons-vue'
import { getEngineMonitorOverview, getMonitorPortfolio, getMonitorRiskEvents, getMonitorPerformance, getMonitorRelayStatus, type MonitorOverview } from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import { useQuantStream } from '@/composables/useQuantStream'
import { usePolling } from '@/composables/core/usePolling'
import { onOrderFilled } from '@/api/modules/quant-sse'
import type { RealtimeSignalPayload, OrderFilledPayload } from '@/types/quant-stream'
import EngineLogPanel from './components/EngineLogPanel.vue'
import BreadcrumbNav from '@/components/business/BreadcrumbNav.vue'
import PageHeader from '@/components/business/PageHeader.vue'
import KlineChartCard from './components/KlineChartCard.vue'
import MonitorCharts from './components/MonitorCharts.vue'

const overview = ref<MonitorOverview | null>(null)

// ===== M3 T3-1 监控大盘：实时净值 / 交易通道 / 绩效 / 风控事件 =====
interface PortfolioPosition {
  symbol: string
  quantity: number
  cost?: number
}
interface PortfolioView {
  source?: string
  fallbackReason?: string
  dataUnavailable?: boolean
  totalAsset?: number | string | null
  available?: number | string | null
  marketValue?: number | string | null
  positions?: PortfolioPosition[] | Record<string, number>
}
interface RelayStatusView {
  connected?: boolean
  message?: string
  callId?: string
  latencyMs?: number
}
interface PerfView {
  totalSignals?: number
  filled?: number
  rejected?: number
  fillRate?: number
  symbolCount?: number
  buyAmount?: number
  sellAmount?: number
}
interface RiskEventItem {
  createTime?: string
  symbol?: string
  action?: string
  decision?: string
  hitRuleCode?: string
  decisionReason?: string
}
interface RiskEventsView {
  total?: number
  rejectedToday?: number
  items?: RiskEventItem[]
}
const portfolio = ref<PortfolioView>({})
const relayStatus = ref<RelayStatusView>({})
const perf = ref<PerfView>({})
const riskEvents = ref<RiskEventsView>({})

const portfolioPositions = computed<PortfolioPosition[]>(() => {
  const pos = portfolio.value?.positions
  if (Array.isArray(pos)) return pos as PortfolioPosition[]
  if (pos && typeof pos === 'object') {
    return Object.entries(pos).map(([symbol, quantity]) => ({ symbol, quantity: Number(quantity) }))
  }
  return []
})
const portfolioSourceType = computed<'success' | 'warning' | 'info'>(() => {
  const s = portfolio.value?.source
  return s === 'relay' ? 'success' : s === 'fallback-signals' ? 'warning' : 'info'
})
const portfolioSourceText = computed(() => {
  const s = portfolio.value?.source
  if (s === 'relay') return '通道实时'
  if (s === 'fallback-signals') return '信号聚合'
  return '无数据源'
})
const portfolioFallback = computed(() => portfolio.value?.fallbackReason || '')

/** 资产字段格式化：降级源（dataUnavailable）或缺失/非数字一律显示 '--'，不误报 0（DEF-008）。 */
function fmtAsset(v: unknown): string {
  if (portfolio.value?.dataUnavailable) return '--'
  if (v === null || v === undefined || v === '') return '--'
  const n = Number(v)
  if (!Number.isFinite(n)) return '--'
  return fmtMoney(n)
}
const relayConnected = computed(() => !!relayStatus.value?.connected)
const relayMessage = computed(() => relayStatus.value?.message || '--')
const riskEventRows = computed<RiskEventItem[]>(() => riskEvents.value?.items ?? [])

function fmtMoney(v: unknown): string {
  if (v === null || v === undefined || v === '') return '--'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
function moneyText(v: unknown): string {
  if (v === null || v === undefined) return '0'
  const n = Number(v)
  if (Number.isNaN(n)) return '0'
  return `${(n / 10000).toFixed(2)}万`
}
function formatTimeStr(t?: string): string {
  if (!t) return '--'
  return t.length > 16 ? t.slice(5, 16) : t
}

async function loadMonitorExtras() {
  try {
    const [p, r, pf, re] = await Promise.allSettled([
      getMonitorPortfolio(),
      getMonitorRelayStatus(),
      getMonitorPerformance(),
      getMonitorRiskEvents({ page: 1, size: 8 }),
    ])
    portfolio.value = unwrapView(p) as PortfolioView
    relayStatus.value = unwrapView(r) as RelayStatusView
    perf.value = unwrapView(pf) as PerfView
    riskEvents.value = unwrapView(re) as RiskEventsView
  } catch (e) {
    console.warn('[监控] 加载大盘附加数据失败:', e)
  }
}

/** 提取统一响应包装 { data: { data } } / { data } 中的业务数据 */
function unwrapView(x: PromiseSettledResult<unknown>): Record<string, unknown> {
  if (x.status !== 'fulfilled') return {}
  const body = x.value as { data?: unknown } | null
  const data = body?.data
  if (!data || typeof data !== 'object') return {}
  const inner = data as { data?: unknown }
  const target = inner.data && typeof inner.data === 'object' ? inner.data : data
  return target as Record<string, unknown>
}

// SSE 流
const { status: streamStatus, disconnect, subscribeRealtimeSignal } = useQuantStream({
  autoConnect: true,
})

interface MonitorSignalRow {
  signalId: string
  ts: number
  strategyName?: string
  instanceId?: string
  action: string
  symbol: string
  price?: number
  quantity?: number
  reason?: string
  riskDecision?: string
  riskReason?: string
  // 成交回报合并字段
  fillStatus?: string
  relayOrderId?: string
  channelOrderId?: string
  fillPrice?: number
  fillQty?: number
  rejectReason?: string
}

const signals = shallowReactive<MonitorSignalRow[]>([])

// 信号流前端过滤（方向 / 风控结论 / 成交状态 / 关键词，纯前端即时筛选，不回传后端）
const filter = reactive({ direction: '', risk: '', fill: '', keyword: '' })
const selectedSymbol = ref('')
const filteredSignals = computed<MonitorSignalRow[]>(() => {
  const kw = filter.keyword.trim().toLowerCase()
  return signals.filter((s) => {
    if (filter.direction && s.action !== filter.direction) return false
    if (filter.risk && s.riskDecision !== filter.risk) return false
    if (filter.fill && s.fillStatus !== filter.fill) return false
    if (kw) {
      const hay = [s.strategyName, s.symbol, s.instanceId, s.channelOrderId, s.relayOrderId]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      if (!hay.includes(kw)) return false
    }
    return true
  })
})
/** 点击信号行 → 联动下方 K 线标的；无标的时不切换 */
function onSignalRowClick(row: MonitorSignalRow) {
  if (row.symbol) selectedSymbol.value = row.symbol
}

/** signalId -> 行索引（用于成交回报回填） */
const signalIndex = new Map<string, number>()
/** 已注册的成交回报注销函数（signalId -> cleanup） */
const orderCleanups = new Map<string, () => void>()
const MAX_SIGNALS = 100

function fillStatusType(status?: string): 'success' | 'warning' | 'danger' | 'info' {
  switch (status) {
    case 'FILLED': return 'success'
    case 'PENDING': return 'warning'
    case 'REJECTED': return 'danger'
    default: return 'info'
  }
}

function pushSignal(sig: RealtimeSignalPayload) {
  if (!sig) return
  const row: MonitorSignalRow = {
    signalId: sig.signalId,
    ts: sig.ts || 0,
    strategyName: sig.strategyName,
    instanceId: sig.instanceId,
    action: sig.action || '',
    symbol: sig.symbol || '',
    price: sig.price,
    quantity: sig.quantity,
    reason: sig.reason,
    riskDecision: sig.riskDecision,
    riskReason: sig.riskReason,
    // HOLD/风控拒绝/转人工：直接标记成交状态
    fillStatus: sig.action === 'HOLD' ? 'HOLD'
      : sig.riskDecision === 'REJECT' ? 'REJECTED'
      : sig.riskDecision === 'MANUAL' ? 'PENDING'
      : undefined,
    rejectReason: sig.riskDecision === 'REJECT' ? sig.riskReason : undefined,
  }
  signals.unshift(row)
  signalIndex.set(sig.signalId, 0)
  // 注册该信号的成交回报监听（成功/拒绝都会经 order:filled / order:rejected 回填）
  if (!orderCleanups.has(sig.signalId) && sig.action !== 'HOLD') {
    const cleanup = onOrderFilled(sig.signalId, (fill: OrderFilledPayload) => {
      const idx = signalIndex.get(sig.signalId)
      if (idx === undefined) return
      const target = signals[idx]
      if (target) {
        target.fillStatus = fill.status
        target.relayOrderId = fill.channelOrderId || fill.relayOrderId
        target.fillPrice = fill.fillPrice
        target.fillQty = fill.fillQty
        target.rejectReason = fill.rejectReason ?? target.rejectReason
      }
    })
    orderCleanups.set(sig.signalId, cleanup)
  }
  // 超量清理最旧的行
  if (signals.length > MAX_SIGNALS) {
    const removed = signals.pop()
    if (removed) {
      signalIndex.delete(removed.signalId)
      const cln = orderCleanups.get(removed.signalId)
      if (cln) { cln(); orderCleanups.delete(removed.signalId) }
    }
  }
  // 重建索引（unshift 后整体下移）
  signalIndex.clear()
  signals.forEach((s, i) => signalIndex.set(s.signalId, i))
}

subscribeRealtimeSignal('__global__', (sig: RealtimeSignalPayload) => pushSignal(sig))

const streamStatusClass = computed(() => ({
  'dot-online': streamStatus.value === 'connected',
  'dot-offline': streamStatus.value === 'idle' || streamStatus.value === 'error' || streamStatus.value === 'closed',
  'dot-connecting': streamStatus.value === 'connecting' || streamStatus.value === 'reconnecting',
}))

const streamStatusText = computed(() => {
  const map: Record<string, string> = { connected: 'SSE 已连接', idle: 'SSE 未连接', connecting: 'SSE 连接中', reconnecting: 'SSE 重连中', error: 'SSE 错误', closed: 'SSE 已关闭' }
  return map[streamStatus.value] || 'SSE 未知'
})

const streamStatusType = computed(() => {
  const map: Record<string, 'success' | 'info' | 'warning' | 'danger'> = { connected: 'success', idle: 'info', connecting: 'warning', reconnecting: 'warning', error: 'danger', closed: 'info' }
  return map[streamStatus.value] || 'info'
})

const engineStatusText = computed(() => {
  if (!overview.value) return '--'
  const ok = overview.value.engine.status === 'ok' && overview.value.engine.grpcAlive
  return ok ? '运行中' : '离线'
})

const engineStatusClass = computed(() => {
  if (!overview.value) return ''
  const ok = overview.value.engine.status === 'ok' && overview.value.engine.grpcAlive
  return ok ? 'status-ok' : 'status-error'
})

const cpuPercent = computed(() => Math.min(100, Math.round(overview.value?.engine.cpuPercent ?? 0)))
const memPercent = computed(() => Math.min(100, Math.round(overview.value?.engine.memoryPercent ?? 0)))
const cpuColor = computed(() => (cpuPercent.value > 90 ? '#f56c6c' : cpuPercent.value > 70 ? '#e6a23c' : '#4D6BFE'))
const memColor = computed(() => (memPercent.value > 85 ? '#f56c6c' : memPercent.value > 70 ? '#e6a23c' : '#67c23a'))

const memText = computed(() => {
  const used = overview.value?.engine.memoryUsedMb
  const total = overview.value?.engine.memoryTotalMb
  if (used == null || total == null) return '--'
  return `${used.toFixed(0)}MB / ${total.toFixed(0)}MB`
})

const diskText = computed(() => {
  const p = overview.value?.engine.diskPercent
  return p != null ? `${p.toFixed(1)}%` : '--'
})

const uptimeText = computed(() => {
  const s = overview.value?.engine.uptimeSeconds
  if (s == null) return '--'
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h > 0 ? `${h}h ${m}min` : `${m}min`
})

async function loadOverview() {
  // 修复 DEF-013：此前在此额外调用 loadMonitorExtras()，而轮询中又各调一次，
  // 导致 relay/performance/portfolio/risk-events 每组接口 4s 内被打 2 次。
  try {
    const res = await getEngineMonitorOverview()
    overview.value = unwrapApi<MonitorOverview>(res)
  } catch (e) {
    console.warn('[监控] 获取引擎指标失败:', e)
  }
}

// 轮询收敛到 usePolling：页面隐藏自动暂停、失败退避、卸载自动清理
usePolling(loadOverview, { intervalMs: 10_000 })
usePolling(loadMonitorExtras, { intervalMs: 10_000 })

onUnmounted(() => {
  orderCleanups.forEach(fn => fn())
  orderCleanups.clear()
  signalIndex.clear()
  disconnect()
})
</script>

<style scoped>
.quant-monitor { padding: 16px; }

/* 三列布局：左列 260px · 中列 flex-1 · 右列 300px
   列间 1px var(--line-1) 竖分割线；无阴影；令牌化色 */
.monitor-layout {
  display: grid;
  grid-template-columns: 260px 1fr 300px;
  gap: 0;
  margin-top: 16px;
  border: 1px solid var(--line-1);
  border-radius: var(--radius-sm, 6px);
  overflow: hidden;
  min-height: calc(100vh - 120px);
}
.monitor-col { padding: 12px; overflow-y: auto; }
.monitor-col--left { background: var(--el-bg-color-page); }
.monitor-col--main { background: var(--el-bg-color); padding: 12px 14px; }
.monitor-col--right { background: var(--el-bg-color-page); }
.monitor-layout > .monitor-col--left { border-right: 1px solid var(--line-1); }
.monitor-layout > .monitor-col--main { border-right: 1px solid var(--line-1); }

/* 分节 */
.panel-section { margin-bottom: 16px; }
.panel-section:last-child { margin-bottom: 0; }
.section-title {
  font-size: var(--kk-font-size-body); font-weight: 600; color: var(--tx-1);
  margin-bottom: 10px; padding-bottom: 6px;
  border-bottom: 1px solid var(--line-2);
}

/* 引擎健康紧凑列表 */
.health-list { display: flex; flex-direction: column; gap: 10px; }
.health-item { display: flex; align-items: center; gap: 10px; }
.health-icon { font-size: var(--kk-font-size-title); flex-shrink: 0; }
.health-body { flex: 1; min-width: 0; }
.health-label { font-size: var(--kk-font-size-sm); color: var(--tx-3); margin-bottom: 2px; }
.health-value { font-size: var(--kk-font-size-md); font-weight: 600; color: var(--tx-1); }

/* 状态点与文本 */
.stream-indicator { display: flex; align-items: center; gap: 6px; }
.stream-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.dot-online { background: var(--kk-success); }
.dot-offline { background: var(--kk-danger); }
.dot-connecting { background: var(--finance-warn); }
.stream-text { font-size: var(--kk-font-size-body); color: var(--tx-3); }

/* 信号流过滤条 */
.signal-filter { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; align-items: center; }

/* 工具类 */
.card-header-flex { display: flex; justify-content: space-between; align-items: center; }
.mono { font-family: 'Courier New', monospace; font-size: var(--kk-font-size-sm); }
.fallback-tip { margin-top: 8px; font-size: var(--kk-font-size-sm); color: var(--finance-warn); }
.perf-meta { margin-top: 10px; font-size: var(--kk-font-size-sm); color: var(--tx-3); }
.risk-more { margin-top: 8px; text-align: right; font-size: var(--kk-font-size-sm); color: var(--tx-3); }

/* 引擎健康状态语义色 */
.status-ok { color: var(--kk-success); }
.status-error { color: var(--kk-danger); }
</style>