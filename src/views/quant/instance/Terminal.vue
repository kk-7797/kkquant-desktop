<template>
  <div class="terminal-page">
    <!-- 顶部状态栏 -->
    <header class="terminal-header">
      <div class="header-left">
        <span class="back-btn" @click="goBack">← 返回</span>
        <span class="terminal-title">QUANT TERMINAL</span>
        <el-tooltip content="快捷键：Space 暂停日志 · R 重连 · F 最大化面板" placement="bottom">
          <span class="shortcut-hint" tabindex="0" aria-label="快捷键说明">⌨</span>
        </el-tooltip>
        <el-tag :type="statusTagType" size="small" effect="dark">{{ statusText }}</el-tag>
      </div>
      <div class="header-right">
        <span class="metric metric-equity"><span class="metric-label">净值</span> {{ formatMoney(equity) }}</span>
        <span class="metric" :class="pnl >= 0 ? 'metric-positive' : 'metric-negative'">
          <span class="metric-label">盈亏</span>
          {{ pnl >= 0 ? '+' : '' }}{{ formatMoney(pnl) }}
          <span class="metric-sub">({{ pnlRate.toFixed(2) }}%)</span>
        </span>
        <span class="metric"><span class="metric-label">延迟</span> {{ heartbeat?.latencyMs ?? 0 }}ms</span>
        <span class="metric"><span class="metric-label">信号</span> {{ signals.length }}</span>
        <span class="metric" :class="{ 'metric-stale': staleLevel !== 'ok' }">
          <span class="metric-label">更新</span> {{ lastEventText }}
        </span>
        <span
          class="stream-dot"
          :class="streamDotClass"
          role="status"
          :aria-label="`实时连接状态：${streamText}`"
          :title="`SSE: ${stream.status.value}`"
        />
        <el-button size="small" link class="detail-btn" aria-label="实例详情" @click="showDetailDrawer = true">详情</el-button>
      </div>
    </header>

    <!-- 实时连接告警：断线 / 重连 / 数据过期必须显性可见，避免值守人员长时间看"假数据" -->
    <transition name="alert-slide">
      <div
        v-if="streamAlert"
        class="stream-alert"
        :class="`alert-${streamAlert.level}`"
        role="alert"
        aria-live="assertive"
      >
        <span class="alert-icon" aria-hidden="true">{{ streamAlert.icon }}</span>
        <span class="alert-text">
          {{ streamAlert.title }}
          <span class="alert-desc">{{ streamAlert.desc }}</span>
        </span>
        <el-button v-if="streamAlert.retryable" size="small" :loading="reconnecting" @click="handleReconnect">
          立即重连
        </el-button>
      </div>
    </transition>

    <!-- 主体四宫格（支持单面板最大化，布局持久化） -->
    <div class="terminal-body" :class="`layout-${layoutMode}`">
      <!-- 左上：K 线 + 信号标注 -->
      <section class="panel panel-kline">
        <div class="panel-header">
          <span class="panel-title">K 线图</span>
          <el-autocomplete
            v-model="symbolInput"
            size="small"
            placeholder="标的代码，如 SH600000"
            class="symbol-input"
            :fetch-suggestions="querySymbolSuggestions"
            value-key="value"
            clearable
            popper-class="symbol-popper"
            aria-label="K线标的输入"
            @select="handleKlineSearch"
            @keyup.enter="handleKlineSearch"
          />
          <el-select v-model="klinePeriod" size="small" class="period-select" aria-label="K线周期" @change="loadKline">
            <el-option label="日线" value="1d" />
            <el-option label="60分" value="60" />
            <el-option label="30分" value="30" />
            <el-option label="15分" value="15" />
            <el-option label="5分" value="5" />
          </el-select>
          <el-button size="small" :loading="klineLoading" @click="handleKlineSearch">查询</el-button>
          <label class="ma-toggle"><input type="checkbox" v-model="showMA" @change="renderKline(currentBars, currentMarks)" /> MA</label>
          <el-button
            class="panel-btn"
            size="small"
            link
            :title="layoutMode === 'split-kline-signals' ? '恢复四宫格' : '切换为 K线 + 信号 上下分栏'"
            @click="toggleSplit"
          >
            {{ layoutMode === 'split-kline-signals' ? '退出分栏' : '分栏' }}
          </el-button>
          <el-button class="panel-btn" size="small" link @click="toggleFocus('kline')">
            {{ layoutMode === 'focus-kline' ? '还原' : '最大化' }}
          </el-button>
        </div>
        <div class="chart-wrap">
          <div ref="klineChartRef" class="chart-container" />
          <div v-if="klineTip" class="chart-tip">{{ klineTip }}</div>
        </div>
      </section>

      <!-- 右上：信号面板 -->
      <section class="panel panel-signals">
        <div class="panel-header">
          <span class="panel-title">信号面板 <span class="panel-count">{{ signals.length }}</span></span>
          <span class="sig-stats">
            <span class="sig-stat-buy">买 {{ signalBuyCount }}</span>
            <span class="sig-stat-sell">卖 {{ signalSellCount }}</span>
          </span>
          <el-select v-model="signalFilter" size="small" class="filter-select" aria-label="信号方向筛选">
            <el-option label="全部" value="ALL" />
            <el-option label="买入" value="BUY" />
            <el-option label="卖出" value="SELL" />
          </el-select>
          <el-input v-model="signalKeyword" size="small" placeholder="标的" class="filter-input" clearable aria-label="信号标的关键字" />
          <el-button size="small" link :class="{ 'pause-active': signalsPaused }" :aria-label="signalsPaused ? '恢复信号滚动' : '暂停信号滚动'" @click="togglePauseSignals">
            {{ signalsPaused ? '▶' : '⏸' }}
          </el-button>
          <el-button size="small" link aria-label="导出信号 CSV" @click="exportSignals">⤓</el-button>
          <el-button class="panel-btn" size="small" link @click="toggleFocus('signals')">
            {{ layoutMode === 'focus-signals' ? '还原' : '最大化' }}
          </el-button>
        </div>
        <div ref="signalListRef" class="signal-list">
          <div v-if="signalHistoryError" class="empty-hint">
            历史信号读取失败：{{ signalHistoryError }}
            <el-button size="small" link @click="loadSignalHistory">重试</el-button>
          </div>
          <div v-if="displaySignals.length" :style="{ height: `${signalTotalSize}px`, position: 'relative', width: '100%' }">
            <div
              v-for="item in signalVirtualItems"
              :key="displaySignals[item.index]?.signalId ?? item.key"
              class="signal-item"
              :class="`sig-${String(displaySignals[item.index]?.action || '').toLowerCase()}`"
              :style="{ position: 'absolute', top: 0, left: 0, width: '100%', height: `${item.size}px`, transform: `translateY(${item.start}px)` }"
            >
              <span class="sig-time">{{ formatTime(displaySignals[item.index]?.ts) }}</span>
              <span class="sig-action">{{ displaySignals[item.index]?.action || '-' }}</span>
              <span class="sig-symbol">{{ displaySignals[item.index]?.symbol || '-' }}</span>
              <span class="sig-price">@ {{ displaySignals[item.index]?.price ?? '-' }}</span>
              <span class="sig-qty">× {{ displaySignals[item.index]?.quantity ?? '-' }}</span>
            </div>
          </div>
          <div v-else-if="!signalHistoryError" class="empty-hint">
            {{ loadingSignals ? '加载信号历史...' : '暂无信号（等待引擎推送）' }}
          </div>
        </div>
      </section>

      <!-- 左下：策略引擎状态 -->
      <section class="panel panel-engine">
        <div class="panel-header">
          <span class="panel-title">策略引擎</span>
          <span v-if="heartbeat" class="engine-runtime">
            <span class="engine-label">CPU</span> {{ ((heartbeat.cpu ?? 0) * 100).toFixed(0) }}%
            <span class="engine-label">MEM</span> {{ ((heartbeat.mem ?? 0) * 100).toFixed(0) }}%
          </span>
          <el-button class="panel-btn" size="small" link @click="toggleFocus('engine')">
            {{ layoutMode === 'focus-engine' ? '还原' : '最大化' }}
          </el-button>
        </div>
        <div class="engine-grid">
          <div class="engine-item"><span class="engine-label">实例ID</span><span class="engine-value mono">{{ instanceId }}</span></div>
          <div class="engine-item"><span class="engine-label">策略</span><span class="engine-value">{{ strategyName || '-' }}</span></div>
          <div class="engine-item"><span class="engine-label">版本</span><span class="engine-value">{{ instance?.strategyVersion || '-' }}</span></div>
          <div class="engine-item"><span class="engine-label">账户</span><span class="engine-value mono">{{ instance?.accountId || '默认账户' }}</span></div>
          <div class="engine-item"><span class="engine-label">初始资金</span><span class="engine-value">{{ formatMoney(instance?.initialCapital) }}</span></div>
          <div class="engine-item"><span class="engine-label">净值</span><span class="engine-value highlight">{{ formatMoney(equity) }}</span></div>
          <div class="engine-item"><span class="engine-label">持仓数</span><span class="engine-value">{{ positions.length }}</span></div>
          <div class="engine-item"><span class="engine-label">最近Bar</span><span class="engine-value">{{ formatTime(instance?.lastBarTs) }}</span></div>
          <div v-if="positions.length" class="engine-item engine-item-full">
            <span class="engine-label">持仓明细</span>
          </div>
          <div v-for="pos in positions.slice(0, 8)" :key="pos.symbol" class="engine-item pos-item">
            <span class="engine-label">{{ pos.symbol }}</span>
            <span class="engine-value" :class="pos.qty >= 0 ? 'pos-long' : 'pos-short'">{{ pos.qty }} @ {{ pos.price }}</span>
          </div>
          <div v-if="instance?.message" class="engine-item engine-item-full">
            <span class="engine-label">状态消息</span><span class="engine-value warn">{{ instance.message }}</span>
          </div>
          <div v-if="instanceLoadError" class="engine-item engine-item-full">
            <span class="engine-label">实例读取失败</span>
            <span class="engine-value warn">{{ instanceLoadError }}</span>
            <el-button size="small" link @click="loadInstance">重试</el-button>
          </div>
          <div v-if="!instance && !loadingInstance && !instanceLoadError" class="engine-item engine-item-full">
            <span class="engine-value warn">未找到实例 {{ instanceId }}（可能已删除或无权访问）</span>
          </div>
        </div>
      </section>

      <!-- 右下：终端日志 -->
      <section class="panel panel-log">
        <div class="panel-header">
          <span class="panel-title">终端日志 <span class="panel-count">{{ logs.length }}</span></span>
          <span class="log-stats">
            <span v-if="logErrorCount" class="log-stat-error">ERR {{ logErrorCount }}</span>
            <span v-if="logWarnCount" class="log-stat-warn">WARN {{ logWarnCount }}</span>
          </span>
          <el-select v-model="logFilter" size="small" class="filter-select" aria-label="日志级别筛选">
            <el-option label="全部" value="ALL" />
            <el-option label="ERROR" value="ERROR" />
            <el-option label="WARN" value="WARN" />
            <el-option label="INFO" value="INFO" />
          </el-select>
          <el-input v-model="logKeyword" size="small" placeholder="关键字" class="filter-input" clearable aria-label="日志关键字" />
          <el-button size="small" link :class="{ 'pause-active': logsPaused }" :aria-label="logsPaused ? '恢复日志滚动' : '暂停日志滚动'" @click="togglePauseLogs">
            {{ logsPaused ? '▶' : '⏸' }}
          </el-button>
          <el-button size="small" link aria-label="导出日志 CSV" @click="exportLogs">⤓</el-button>
          <el-button class="panel-btn" size="small" link @click="toggleFocus('log')">
            {{ layoutMode === 'focus-log' ? '还原' : '最大化' }}
          </el-button>
        </div>
        <div ref="logListRef" class="log-list">
          <div v-if="logLoadError" class="empty-hint">
            日志读取失败：{{ logLoadError }}（将自动重试）
            <el-button size="small" link @click="loadLogs">重试</el-button>
          </div>
          <div v-if="displayLogs.length" :style="{ height: `${logTotalSize}px`, position: 'relative', width: '100%' }">
            <div
              v-for="item in logVirtualItems"
              :key="displayLogs[item.index]?.id ?? item.key"
              class="log-item"
              :class="`log-${String(displayLogs[item.index]?.level || '').toLowerCase()}`"
              :style="{ position: 'absolute', top: 0, left: 0, width: '100%', height: `${item.size}px`, transform: `translateY(${item.start}px)` }"
            >
              <span class="log-time">{{ displayLogs[item.index]?.ts }}</span>
              <span class="log-level">{{ displayLogs[item.index]?.level }}</span>
              <span class="log-msg" :title="displayLogs[item.index]?.msg">{{ displayLogs[item.index]?.msg }}</span>
            </div>
          </div>
          <div v-else-if="!logLoadError" class="empty-hint">
            {{ logOffline ? '引擎日志暂不可用（Python 引擎未启动）' : '暂无日志' }}
          </div>
        </div>
      </section>
    </div>

    <!-- 实例详情抽屉（次要指标：实例ID/策略/版本/账户/初始资金/CPU/持仓明细） -->
    <el-drawer v-model="showDetailDrawer" title="实例详情" direction="rtl" size="340px" class="detail-drawer">
      <div class="detail-content">
        <div class="detail-row"><span class="detail-label">实例ID</span><span class="detail-value mono">{{ instanceId }}</span></div>
        <div class="detail-row"><span class="detail-label">策略</span><span class="detail-value">{{ strategyName || '-' }}</span></div>
        <div class="detail-row"><span class="detail-label">版本</span><span class="detail-value">{{ instance?.strategyVersion || '-' }}</span></div>
        <div class="detail-row"><span class="detail-label">账户</span><span class="detail-value mono">{{ instance?.accountId || '默认账户' }}</span></div>
        <div class="detail-row"><span class="detail-label">初始资金</span><span class="detail-value">{{ formatMoney(instance?.initialCapital) }}</span></div>
        <div class="detail-row"><span class="detail-label">净值</span><span class="detail-value highlight">{{ formatMoney(equity) }}</span></div>
        <div class="detail-row">
          <span class="detail-label">盈亏</span>
          <span class="detail-value" :class="pnl >= 0 ? 'positive' : 'negative'">
            {{ pnl >= 0 ? '+' : '' }}{{ formatMoney(pnl) }} ({{ pnlRate.toFixed(2) }}%)
          </span>
        </div>
        <div class="detail-row"><span class="detail-label">持仓数</span><span class="detail-value">{{ positions.length }}</span></div>
        <div class="detail-row"><span class="detail-label">CPU</span><span class="detail-value">{{ (heartbeat?.cpu ?? 0).toFixed(0) }}%</span></div>
        <div class="detail-row"><span class="detail-label">最近Bar</span><span class="detail-value">{{ formatTime(instance?.lastBarTs) }}</span></div>
        <div v-if="positions.length" class="detail-section">
          <div class="detail-section-title">持仓明细</div>
          <div v-for="pos in positions" :key="pos.symbol" class="detail-row">
            <span class="detail-label">{{ pos.symbol }}</span>
            <span class="detail-value">{{ pos.qty }} @ {{ pos.price }}</span>
          </div>
        </div>
        <div v-if="instance?.message" class="detail-row">
          <span class="detail-label">状态消息</span>
          <span class="detail-value warn">{{ instance.message }}</span>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, shallowReactive, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useVirtualizer } from '@tanstack/vue-virtual'
import * as echarts from 'echarts/core'
import { CandlestickChart, BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkPointComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useQuantStream, INSTANCE_STATUS_TEXT, INSTANCE_STATUS_TYPE } from '@/composables/useQuantStream'
import {
  getInstanceList,
  getEngineLogs,
  getInstanceTrace,
  getMonitorKline,
  getStrategyList,
  type QuantInstance,
} from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import { secureStorage } from '@/utils/storage'
import { themeManager } from '@/utils/themeManager'
import { usePolling } from '@/composables/core/usePolling'
import type { InstanceHeartbeatPayload, RealtimeSignalPayload } from '@/types/quant-stream'

echarts.use([CandlestickChart, BarChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkPointComponent, CanvasRenderer])

const route = useRoute()
const router = useRouter()
const instanceId = route.params.id as string

const stream = useQuantStream({ autoConnect: true })

const instance = ref<QuantInstance>()
const heartbeat = ref<InstanceHeartbeatPayload>()
const signals = shallowReactive<RealtimeSignalPayload[]>([])
const logs = shallowReactive<{ id: number; ts: string; level: string; msg: string }[]>([])
const equity = ref(0)
const positions = shallowReactive<{ symbol: string; qty: number; price: number }[]>([])
const symbol = ref('')
const symbolInput = ref('')
const klinePeriod = ref('1d')
const showMA = ref(true)
const currentBars = ref<KlineBar[]>([])
const currentMarks = ref<KlineMark[]>([])

const showDetailDrawer = ref(false)

const pnl = computed(() => {
  const eq = Number(equity.value) || 0
  const cap = Number(instance.value?.initialCapital) || 0
  return eq - cap
})

const pnlRate = computed(() => {
  const cap = Number(instance.value?.initialCapital) || 0
  if (!cap) return 0
  return (pnl.value / cap) * 100
})

const strategyName = ref('')
const loadingInstance = ref(false)
const loadingSignals = ref(false)
const klineLoading = ref(false)
const klineTip = ref('')
const logOffline = ref(false)
const instanceLoadError = ref('')
const signalHistoryError = ref('')
const logLoadError = ref('')

const signalListRef = ref<HTMLElement>()
const logListRef = ref<HTMLElement>()

const klineChartRef = ref<HTMLElement>()
let klineChart: echarts.ECharts | null = null

const statusText = computed(() => {
  const s = instance.value?.status
  return s ? (INSTANCE_STATUS_TEXT as Record<string, string>)[s] ?? s : '未知'
})
type TagType = 'info' | 'primary' | 'success' | 'warning' | 'danger'
const TAG_TYPES: TagType[] = ['info', 'primary', 'success', 'warning', 'danger']
const statusTagType = computed<TagType>(() => {
  const s = instance.value?.status
  const t = s ? (INSTANCE_STATUS_TYPE as Record<string, string>)[s] : undefined
  return TAG_TYPES.includes(t as TagType) ? (t as TagType) : 'info'
})
const streamDotClass = computed(() => {
  const map: Record<string, string> = { connected: 'dot-online', connecting: 'dot-pending', disconnected: 'dot-offline' }
  return map[stream.status.value] ?? 'dot-offline'
})

// ==================== 实时连接健康度 ====================
/** 超过该时长未收到推送 → 警告；再超 → 视为数据过期 */
const STALE_WARN_MS = 15_000
const STALE_ERROR_MS = 30_000

const now = ref(Date.now())
let clockTimer: ReturnType<typeof setInterval> | undefined

const streamText = computed(() => {
  const map: Record<string, string> = { connected: '已连接', connecting: '连接中', disconnected: '已断开' }
  return map[stream.status.value] ?? String(stream.status.value)
})

/** 实例处于"应当有实时推送"的状态 */
const instanceActive = computed(() => {
  const s = instance.value?.status
  return s === 'RUNNING' || s === 'PAUSED'
})

/** 距上次收到实时事件的毫秒数 */
const sinceLastEvent = computed(() => (stream.lastEventAt.value ? now.value - stream.lastEventAt.value : 0))

const staleLevel = computed<'ok' | 'warn' | 'error'>(() => {
  if (stream.status.value !== 'connected') return 'error'
  if (!instanceActive.value) return 'ok'
  if (sinceLastEvent.value >= STALE_ERROR_MS) return 'error'
  if (sinceLastEvent.value >= STALE_WARN_MS) return 'warn'
  return 'ok'
})

const lastEventText = computed(() => {
  if (!stream.lastEventAt.value) return '—'
  const s = Math.floor(sinceLastEvent.value / 1000)
  if (s <= 2) return '刚刚'
  if (s < 60) return `${s} 秒前`
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`
  return `${Math.floor(s / 3600)} 小时前`
})

interface StreamAlert {
  level: 'error' | 'warn' | 'info'
  icon: string
  title: string
  desc: string
  retryable: boolean
}

const streamAlert = computed<StreamAlert | null>(() => {
  const st = stream.status.value
  const attempts = stream.reconnectAttempts.value

  if (st === 'closed' || st === 'error') {
    return {
      level: 'error',
      icon: '⚠',
      title: '实时连接已断开，画面数据可能已停止更新',
      desc: `最后更新：${lastEventText.value}${attempts ? ` · 正在自动重连（第 ${attempts} 次）` : ''}`,
      retryable: true,
    }
  }
  if (st === 'connecting') {
    return { level: 'warn', icon: '⟳', title: '正在连接实时流…', desc: `最后更新：${lastEventText.value}`, retryable: false }
  }
  if (!instanceActive.value) {
    return { level: 'info', icon: 'ℹ', title: '实例未在运行，实时推送已暂停', desc: '启动实例后自动恢复', retryable: false }
  }
  if (sinceLastEvent.value >= STALE_ERROR_MS) {
    return {
      level: 'error',
      icon: '⚠',
      title: `已 ${Math.floor(sinceLastEvent.value / 1000)} 秒未收到实时推送，数据可能已过期`,
      desc: '请检查量化引擎或网络状态',
      retryable: true,
    }
  }
  if (sinceLastEvent.value >= STALE_WARN_MS) {
    return {
      level: 'warn',
      icon: '⟳',
      title: `已 ${Math.floor(sinceLastEvent.value / 1000)} 秒未收到实时推送`,
      desc: '若持续无更新请手动重连',
      retryable: true,
    }
  }
  return null
})

const reconnecting = ref(false)

// ==================== 布局：单面板最大化（持久化）====================
type LayoutMode =
  | 'grid'
  | 'focus-kline'
  | 'focus-signals'
  | 'focus-engine'
  | 'focus-log'
  | 'split-kline-signals'
type PanelKey = 'kline' | 'signals' | 'engine' | 'log'
const LAYOUT_STORAGE_KEY = 'kk:quant-terminal-layout'

const layoutMode = ref<LayoutMode>((secureStorage.getItem<LayoutMode>(LAYOUT_STORAGE_KEY) || 'grid') as LayoutMode)

/** 应用布局：再次点击同一模式即还原四宫格 */
function applyLayout(mode: LayoutMode) {
  layoutMode.value = layoutMode.value === mode ? 'grid' : mode
  secureStorage.setItem(LAYOUT_STORAGE_KEY, layoutMode.value)
  // 布局变化后重绘 K 线，避免画布尺寸不跟随
  nextTick(() => klineChart?.resize())
}

function toggleFocus(panel: PanelKey) {
  applyLayout(`focus-${panel}` as LayoutMode)
}

/** 双栏：K 线在上 + 信号在下（值守最常用组合） */
function toggleSplit() {
  applyLayout('split-kline-signals')
}

function handleReconnect() {
  reconnecting.value = true
  stream.disconnect()
  stream.connect()
  setTimeout(() => { reconnecting.value = false }, 1500)
}

// ==================== 信号 / 日志：筛选 + 冻结 + 导出 ====================
/** 单列最多渲染条数（窗口化，避免长时间挂机 DOM 膨胀） */
const MAX_RENDER_SIGNALS = 200
const MAX_RENDER_LOGS = 300

// ── 信号 ─────────────────────────────────────────────
const signalFilter = ref<'ALL' | 'BUY' | 'SELL'>('ALL')
const signalKeyword = ref('')
const signalsPaused = ref(false)
const frozenSignals = ref<RealtimeSignalPayload[]>([])

/** 暂停时展示冻结快照，恢复后回到实时流 */
const signalsSource = computed<RealtimeSignalPayload[]>(() =>
  signalsPaused.value ? frozenSignals.value : signals
)

const filteredSignals = computed(() => {
  const kw = signalKeyword.value.trim().toUpperCase()
  const dir = signalFilter.value
  return signalsSource.value.filter((s: any) => {
    if (dir !== 'ALL' && String(s?.action ?? '').toUpperCase() !== dir) return false
    if (kw && !String(s?.symbol ?? '').toUpperCase().includes(kw)) return false
    return true
  })
})

const signalBuyCount = computed(() => signals.filter((s: any) => String(s?.action ?? '').toUpperCase() === 'BUY').length)
const signalSellCount = computed(() => signals.filter((s: any) => String(s?.action ?? '').toUpperCase() === 'SELL').length)

// 最新在前，仅渲染最近 N 条
const displaySignals = computed(() => filteredSignals.value.slice(-MAX_RENDER_SIGNALS).reverse())

const signalVirtualizer = useVirtualizer(computed(() => ({
  count: displaySignals.value.length,
  getScrollElement: () => signalListRef.value ?? null,
  estimateSize: () => 26,
  overscan: 8,
})) as any)
const signalVirtualItems = computed(() => signalVirtualizer.value?.getVirtualItems() ?? [])
const signalTotalSize = computed(() => signalVirtualizer.value?.getTotalSize() ?? 0)

function togglePauseSignals() {
  signalsPaused.value = !signalsPaused.value
  frozenSignals.value = signalsPaused.value ? signals.slice() : []
}

// ── 日志 ─────────────────────────────────────────────
type LogLevelFilter = 'ALL' | 'ERROR' | 'WARN' | 'INFO'
const logFilter = ref<LogLevelFilter>('ALL')
const logKeyword = ref('')
const logsPaused = ref(false)
const frozenLogs = ref<{ id: number; ts: string; level: string; msg: string }[]>([])

const logsSource = computed(() => (logsPaused.value ? frozenLogs.value : logs))

function matchLevel(level: string, filter: LogLevelFilter) {
  const lvl = String(level ?? '').toUpperCase()
  if (filter === 'ALL') return true
  if (filter === 'WARN') return lvl === 'WARN' || lvl === 'WARNING'
  return lvl === filter
}

const filteredLogs = computed(() => {
  const kw = logKeyword.value.trim().toLowerCase()
  return logsSource.value.filter((l) => {
    if (!matchLevel(l?.level, logFilter.value)) return false
    if (kw && !String(l?.msg ?? '').toLowerCase().includes(kw)) return false
    return true
  })
})

const displayLogs = computed(() => filteredLogs.value.slice(-MAX_RENDER_LOGS).reverse())

const logErrorCount = computed(() => logs.filter((l) => String(l?.level ?? '').toUpperCase() === 'ERROR').length)
const logWarnCount = computed(() => logs.filter((l) => String(l?.level ?? '').toUpperCase() === 'WARN' || String(l?.level ?? '').toUpperCase() === 'WARNING').length)

const logVirtualizer = useVirtualizer(computed(() => ({
  count: displayLogs.value.length,
  getScrollElement: () => logListRef.value ?? null,
  estimateSize: () => 26,
  overscan: 8,
})) as any)
const logVirtualItems = computed(() => logVirtualizer.value?.getVirtualItems() ?? [])
const logTotalSize = computed(() => logVirtualizer.value?.getTotalSize() ?? 0)

function togglePauseLogs() {
  logsPaused.value = !logsPaused.value
  frozenLogs.value = logsPaused.value ? logs.slice() : []
}

// ── 导出 CSV（带 BOM，Excel 打开不乱码）────────────────
function downloadCsv(filename: string, headers: string[], rows: unknown[][]) {
  const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const csv = `\uFEFF${  [headers.map(esc).join(','), ...rows.map((r) => r.map(esc).join(','))].join('\n')}`
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function exportSignals() {
  const rows = filteredSignals.value.map((s: any) => [
    formatTime(s?.ts), s?.action ?? '', s?.symbol ?? '', s?.price ?? '', s?.quantity ?? ''
  ])
  downloadCsv(`signals_${instanceId}_${Date.now()}.csv`, ['时间', '方向', '标的', '价格', '数量'], rows)
}

function exportLogs() {
  const rows = filteredLogs.value.map((l) => [l.ts, l.level, l.msg])
  downloadCsv(`logs_${instanceId}_${Date.now()}.csv`, ['时间', '级别', '内容'], rows)
}

function goBack() { router.push('/quant/instance') }

function formatMoney(v: unknown) {
  const n = Number(v)
  if (!Number.isFinite(n) || n === 0) return '-'
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function formatMem(mb?: number) {
  if (!mb) return '-'
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)}GB`
  return `${mb.toFixed(0)}MB`
}

function formatTime(ts?: string | number) {
  if (!ts) return '--'
  const d = new Date(typeof ts === 'number' ? ts : ts)
  if (Number.isNaN(d.getTime())) return String(ts)
  return d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** 安全解析 JSON（失败返回 null） */
function safeParse<T = any>(text?: string | null): T | null {
  if (!text) return null
  try { return JSON.parse(text) as T } catch { return null }
}

/**
 * 解析持仓快照。
 * 后端 QuantInstance.positionsSnapshot 为 JSON 字符串，兼容
 * [{symbol,qty,price}] 与 {symbol:{qty,price}} 两种结构。
 */
function parsePositions(snapshot?: string) {
  positions.splice(0, positions.length)
  const data = safeParse<any>(snapshot)
  if (!data) return
  const arr: unknown[] = Array.isArray(data)
    ? data
    : Object.entries(data).map(([sym, v]: [string, unknown]) => ({ symbol: sym, ...(typeof v === 'object' && v ? v : { qty: v }) }))
  arr.forEach((p: any) => {
    if (!p) return
    const sym = String(p.symbol ?? p.code ?? '')
    if (!sym) return
    positions.push({
      symbol: sym,
      qty: Number(p.qty ?? p.quantity ?? p.volume ?? 0),
      price: Number(p.price ?? p.avgPrice ?? p.cost ?? 0),
    })
  })
}

async function loadInstance() {
  loadingInstance.value = true
  instanceLoadError.value = ''
  try {
    const res = await getInstanceList()
    const raw = unwrapApi<any>(res)
    // 后端 /quant/instance/list 返回 R<List<QuantInstance>>（纯数组，非分页），兼容分页形态
    const list: QuantInstance[] = Array.isArray(raw) ? raw : (raw?.records ?? raw?.list ?? [])
    instance.value = (list || []).find((i) => i?.instanceId === instanceId)
    if (instance.value) {
      equity.value = Number(instance.value.initialCapital) || 0
      parsePositions((instance.value as any).positionsSnapshot)
      if (!symbol.value && positions.length) symbol.value = positions[0].symbol
      // 列表接口不返回 strategyName，按 strategyId 补全
      fillStrategyName(instance.value.strategyId)
    }
  } catch (e) {
    instanceLoadError.value = (e as Error)?.message || '本机引擎未连接'
  }
  finally { loadingInstance.value = false }
}

/** 用策略列表补全策略名（列表接口不返回 strategyName） */
async function fillStrategyName(strategyId?: number) {
  if (!strategyId) return
  try {
    const res = await getStrategyList({ pageNum: 1, pageSize: 200 })
    const raw = unwrapApi<any>(res)
    const list: unknown[] = Array.isArray(raw) ? raw : (raw?.records ?? raw?.list ?? [])
    const hit = list.find((s: any) => s?.strategyId === strategyId) as any
    if (hit?.strategyName) strategyName.value = hit.strategyName
  } catch { /* ignore */ }
}

/** 从信号全链路追踪回填历史信号（SSE 只推增量，刷新后需要历史） */
async function loadSignalHistory() {
  loadingSignals.value = true
  signalHistoryError.value = ''
  try {
    const res = await getInstanceTrace(instanceId, 100)
    const rows = unwrapApi<any[]>(res) || []
    const seen = new Set(signals.map((s: any) => s.signalId))
    rows
      .filter((r) => r?.stage === 'SIGNAL_GENERATED')
      .forEach((r) => {
        const detail = safeParse<any>(r.detailJson) || {}
        const signalId = String(r.signalId ?? r.id ?? '')
        if (!signalId || seen.has(signalId)) return
        seen.add(signalId)
        signals.push({
          signalId,
          action: detail.action ?? detail.direction ?? detail.side ?? '',
          symbol: detail.symbol ?? '',
          price: Number(detail.price ?? 0),
          quantity: Number(detail.quantity ?? detail.volume ?? detail.qty ?? 0),
          ts: r.createTime as any,
        } as unknown as RealtimeSignalPayload)
        if (!symbol.value && detail.symbol) symbol.value = String(detail.symbol)
      })
    sortSignals()
  } catch (e) {
    signalHistoryError.value = (e as Error)?.message || '接口异常'
  }
  finally { loadingSignals.value = false }
}

/** 按时间升序，保证"最新在前"展示正确 */
function sortSignals() {
  const arr = signals.slice().sort((a: unknown, b: unknown) => {
    const ta = new Date((a as any).ts ?? 0).getTime() || 0
    const tb = new Date((b as any).ts ?? 0).getTime() || 0
    return ta - tb
  })
  signals.splice(0, signals.length, ...arr)
}

let lastLogId = 0

/**
 * 引擎日志：后端返回 {status, count, logs:[{id,ts,level,logger,message,instance_id}], latest_id}
 * 注意不是数组，且需按 latest_id 增量拉取避免重复累积。
 */
async function loadLogs() {
  try {
    const res = await getEngineLogs({ instanceId, limit: 100, lastId: lastLogId || undefined })
    logLoadError.value = ''
    const data = unwrapApi<any>(res) || {}
    logOffline.value = data?.status === 'offline'
    const items: unknown[] = Array.isArray(data?.logs) ? data.logs : []
    if (!items.length) return

    const seen = new Set(logs.map((l) => l.id))
    items.forEach((item: any) => {
      const id = Number(item?.id ?? 0)
      if (!id || seen.has(id)) return
      seen.add(id)
      logs.push({
        id,
        ts: String(item.ts ?? item.timestamp ?? '').replace('T', ' ').substring(0, 19),
        level: String(item.level ?? 'INFO').toUpperCase(),
        msg: item.msg ?? item.message ?? '',
      })
    })

    const latest = Number(data?.latest_id ?? 0)
    if (latest > lastLogId) lastLogId = latest

    // 仅保留最近 300 条，防止长时间挂机内存膨胀
    if (logs.length > 300) logs.splice(0, logs.length - 300)
  } catch (e) {
    logLoadError.value = (e as Error)?.message || '接口异常'
  }
}

// ==================== K 线 ====================

interface KlineBar { date?: string; ts?: string; open?: number; high?: number; low?: number; close?: number; volume?: number }
interface KlineMark { action?: string; status?: string; time?: string; price?: number; quantity?: number }

function initKlineChart() {
  if (!klineChartRef.value) return
  const isDark = themeManager.theme === 'dark'
  klineChart = echarts.init(klineChartRef.value, isDark ? 'dark' : 'light')
  const axisLineColor = isDark ? '#4a5a6a' : '#c0c4cc'
  const splitLineColor = isDark ? '#1a2533' : '#e8e8e8'
  const textColor = isDark ? '#8899aa' : '#606266'
  const tipBg = isDark ? 'rgba(10,14,18,0.95)' : 'rgba(255,255,255,0.95)'
  const tipBorder = isDark ? '#1a2533' : '#dcdfe6'
  const tipText = isDark ? '#e8edf2' : '#303133'
  klineChart.setOption({
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross', lineStyle: { color: '#00d4ff', width: 1, type: 'dashed' } },
      backgroundColor: tipBg,
      borderColor: tipBorder,
      textStyle: { color: tipText, fontSize: 12 },
    },
    legend: { data: ['K线', 'MA5', 'MA10', 'MA20', 'MA60', '成交量'], top: 0, textStyle: { color: textColor, fontSize: 11 } },
    grid: [
      { left: 60, right: 30, top: 30, height: '52%' },
      { left: 60, right: 30, top: '72%', height: '16%' },
    ],
    xAxis: [
      { type: 'category', data: [], axisLabel: { show: false }, axisLine: { lineStyle: { color: axisLineColor } } },
      { type: 'category', data: [], gridIndex: 1, axisLabel: { rotate: 40, color: axisLineColor, fontSize: 10 }, axisLine: { lineStyle: { color: axisLineColor } } },
    ],
    yAxis: [
      { scale: true, splitLine: { lineStyle: { color: splitLineColor } }, axisLabel: { color: axisLineColor, fontSize: 10 } },
      { gridIndex: 1, splitNumber: 2, axisLabel: { show: false }, splitLine: { show: false } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], start: 60, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1], bottom: 0, height: 16, borderColor: splitLineColor, fillerColor: 'rgba(0,180,216,0.1)' },
    ],
    series: [
      { name: 'K线', type: 'candlestick', data: [], itemStyle: { color: '#f56c6c', color0: '#67c23a', borderColor: '#f56c6c', borderColor0: '#67c23a' } },
      { name: 'MA5', type: 'line', data: [], smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#f0c850' } },
      { name: 'MA10', type: 'line', data: [], smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#00d4ff' } },
      { name: 'MA20', type: 'line', data: [], smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#ff8a3b' } },
      { name: 'MA60', type: 'line', data: [], smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#a855f7' } },
      { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: [] },
    ],
  })
}

async function loadKline() {
  const target = symbol.value.trim()
  if (!target) {
    klineTip.value = '未识别到标的，请输入标的代码后查询'
    return
  }
  klineLoading.value = true
  try {
    const res = await getMonitorKline({ symbol: target, period: klinePeriod.value })
    const data = unwrapApi<any>(res) || {}
    const bars = (data.bars ?? []) as KlineBar[]
    if (!bars.length) {
      klineTip.value = data.message || data.error || `暂无 ${target} 的K线数据`
      currentBars.value = []
      currentMarks.value = []
      renderKline([], [])
      return
    }
    klineTip.value = ''
    currentBars.value = bars
    currentMarks.value = (data.marks ?? []) as KlineMark[]
    renderKline(currentBars.value, currentMarks.value)
  } catch {
    klineTip.value = 'K线加载失败'
  } finally {
    klineLoading.value = false
  }
}

/** 计算简单移动均线 */
function calcMA(closes: number[], period: number): (number | null)[] {
  const result: (number | null)[] = []
  for (let i = 0; i < closes.length; i++) {
    if (i < period - 1) { result.push(null); continue }
    let sum = 0
    for (let j = i - period + 1; j <= i; j++) sum += closes[j]
    result.push(sum / period)
  }
  return result
}

function renderKline(bars: KlineBar[], marks: KlineMark[]) {
  if (!klineChart) return
  const dates = bars.map((b) => b.date ?? b.ts ?? '')
  const closes = bars.map((b) => Number(b.close ?? 0))
  const ohlc = bars.map((b) => [b.open, b.close, b.low, b.high].map((v) => Number(v)))
  const volumes = bars.map((b) => ({
    value: Number(b.volume ?? 0),
    itemStyle: { color: Number(b.close ?? 0) >= Number(b.open ?? 0) ? '#f56c6c' : '#67c23a' },
  }))
  const ma5 = showMA.value ? calcMA(closes, 5) : []
  const ma10 = showMA.value ? calcMA(closes, 10) : []
  const ma20 = showMA.value ? calcMA(closes, 20) : []
  const ma60 = showMA.value ? calcMA(closes, 60) : []
  klineChart.setOption({
    xAxis: [{ data: dates }, { data: dates }],
    series: [
      {
        name: 'K线',
        type: 'candlestick',
        data: ohlc,
        markPoint: {
          symbolSize: 40,
          data: marks
            .filter((m) => m.status === 'FILLED')
            .map((m) => {
              const idx = dates.findIndex((d) => String(m.time || '').startsWith(String(d)))
              return {
                name: m.action,
                coord: [idx >= 0 ? idx : Math.max(dates.length - 1, 0), Number(m.price)],
                value: m.action,
                itemStyle: { color: m.action === 'BUY' ? '#f56c6c' : '#67c23a' },
                symbolRotate: m.action === 'BUY' ? 180 : 0,
              }
            }),
        },
      },
      { name: 'MA5', type: 'line', data: ma5 },
      { name: 'MA10', type: 'line', data: ma10 },
      { name: 'MA20', type: 'line', data: ma20 },
      { name: 'MA60', type: 'line', data: ma60 },
      { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: volumes },
    ],
  })
  klineChart.resize()
}

// ==================== K 线标的联想（历史 + 持仓 + 信号标的）====================
const SYMBOL_HISTORY_KEY = 'kk:quant-symbol-history'
const symbolHistory = ref<string[]>((() => {
  try { return JSON.parse(secureStorage.getItem<string>(SYMBOL_HISTORY_KEY) || '[]') as string[] } catch { return [] }
})())

const symbolSuggestions = computed(() => {
  const set = new Set<string>()
  symbolHistory.value.forEach((s) => { if (s) set.add(s) })
  positions.forEach((p) => { if (p?.symbol) set.add(p.symbol) })
  signals.forEach((s: any) => { if (s?.symbol) set.add(String(s.symbol)) })
  return Array.from(set).slice(0, 50).map((value) => ({ value }))
})

function querySymbolSuggestions(queryString: string, cb: (results: { value: string }[]) => void) {
  const q = queryString.trim().toUpperCase()
  const results = q
    ? symbolSuggestions.value.filter((s) => s.value.toUpperCase().includes(q))
    : symbolSuggestions.value
  cb(results)
}

function recordSymbolHistory(sym: string) {
  if (!sym) return
  const hist = symbolHistory.value.filter((s) => s !== sym)
  hist.unshift(sym)
  if (hist.length > 20) hist.length = 20
  symbolHistory.value = hist
  secureStorage.setItem(SYMBOL_HISTORY_KEY, JSON.stringify(hist))
}

function handleKlineSearch() {
  symbol.value = symbolInput.value.trim()
  recordSymbolHistory(symbol.value)
  loadKline()
}

// ==================== 订阅与生命周期 ====================

let unsubHeartbeat: (() => void) | undefined
let unsubSignal: (() => void) | undefined
let unsubStatus: (() => void) | undefined
const seenSignalIds = new Set<string>()

// 日志轮询（3秒，随订阅启停）
const { start: startLogPolling } = usePolling(loadLogs, { intervalMs: 3_000, immediate: false })

function subscribeStream() {
  unsubHeartbeat = stream.subscribeHeartbeat(instanceId, (h: InstanceHeartbeatPayload) => {
    stream.markEvent()
    heartbeat.value = h
  })
  unsubSignal = stream.subscribeRealtimeSignal(instanceId, (sig: RealtimeSignalPayload) => {
    stream.markEvent()
    const sid = String((sig as any)?.signalId ?? '')
    if (sid) {
      if (seenSignalIds.has(sid)) return
      seenSignalIds.add(sid)
    }
    signals.push(sig)
    if (!symbol.value && (sig as any)?.symbol) {
      symbol.value = String((sig as any).symbol)
      symbolInput.value = symbol.value
      loadKline()
    }
  })
  unsubStatus = stream.subscribeInstanceStatus(instanceId, () => {
    stream.markEvent()
    loadInstance()
  })
  startLogPolling()
}

onMounted(async () => {
  // 每秒刷新"最后更新"相对时间
  clockTimer = setInterval(() => { now.value = Date.now() }, 1000)
  await loadInstance()
  await loadLogs()
  await loadSignalHistory()
  symbolInput.value = symbol.value
  subscribeStream()
  await nextTick()
  initKlineChart()
  await loadKline()
  window.addEventListener('resize', handleResize)
  window.addEventListener('keydown', handleShortcut)
  themeManager.onChange(() => {
    klineChart?.dispose()
    initKlineChart()
    renderKline(currentBars.value, currentMarks.value)
  })
})

onUnmounted(() => {
  unsubHeartbeat?.()
  unsubSignal?.()
  unsubStatus?.()
  if (clockTimer) clearInterval(clockTimer)
  klineChart?.dispose()
  window.removeEventListener('resize', handleResize)
  window.removeEventListener('keydown', handleShortcut)
})

function handleResize() { klineChart?.resize() }

/** 终端快捷键：Space 暂停/恢复日志滚动、R 重连、F 循环最大化面板 */
function handleShortcut(e: KeyboardEvent) {
  if (e.ctrlKey || e.metaKey || e.altKey) return
  const tag = (e.target as HTMLElement)?.tagName?.toLowerCase()
  if (tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target as HTMLElement)?.isContentEditable) return
  const key = e.key.toLowerCase()
  if (key === ' ') {
    e.preventDefault()
    togglePauseLogs()
  } else if (key === 'r') {
    e.preventDefault()
    handleReconnect()
  } else if (key === 'f') {
    e.preventDefault()
    const panels: PanelKey[] = ['kline', 'signals', 'engine', 'log']
    const current = panels.find((p) => layoutMode.value === `focus-${p}`)
    if (current) {
      const nextIdx = (panels.indexOf(current) + 1) % panels.length
      toggleFocus(panels[nextIdx])
    } else {
      toggleFocus('kline')
    }
  }
}
</script>

<style scoped>
.terminal-page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--kk-bg-content);
  color: var(--kk-text-primary);
  font-family: 'JetBrains Mono', 'Courier New', monospace;
  overflow: hidden;
}
.terminal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 16px;
  height: 48px;
  background: var(--kk-bg-window);
  border-bottom: 1px solid var(--kk-border-divider);
  flex-shrink: 0;
}
.header-left { display: flex; align-items: center; gap: 12px; }
.back-btn { cursor: pointer; color: var(--kk-color-primary); font-size: var(--kk-font-size-base); }
.back-btn:hover { color: var(--kk-color-primary-50); }
.terminal-title { font-size: var(--kk-font-size-lg); font-weight: 700; color: var(--kk-color-warning); letter-spacing: 2px; }
.shortcut-hint { color: var(--kk-text-tertiary); cursor: help; font-size: var(--kk-font-size-base); }
.shortcut-hint:hover, .shortcut-hint:focus { color: var(--kk-color-primary); }
.header-right { display: flex; align-items: center; gap: 16px; font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); }
.metric { display: flex; gap: 4px; }
.metric-label { color: var(--kk-text-tertiary); }
.stream-dot { width: 8px; height: 8px; border-radius: 50%; }
.dot-online { background: var(--kk-color-success); box-shadow: 0 0 6px var(--kk-color-success); }
.dot-pending { background: var(--kk-color-warning); box-shadow: 0 0 6px var(--kk-color-warning); }
.dot-offline { background: var(--kk-color-danger); }
.metric-stale { color: var(--kk-color-warning); }
.metric-sub { font-size: var(--kk-font-size-xs); opacity: 0.8; }
.metric-positive { color: var(--kk-finance-up); }
.metric-negative { color: var(--kk-finance-down); }
.detail-btn { margin-left: 4px; color: var(--kk-text-secondary); }
.detail-btn:hover { color: var(--kk-color-primary); }

/* 连接告警条 */
.stream-alert {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 16px;
  font-size: var(--kk-font-size-sm);
  flex-shrink: 0;
  border-bottom: 1px solid transparent;
}
.alert-error { background: var(--kk-a-danger-120); color: var(--kk-color-danger); border-bottom-color: var(--kk-a-danger-350); }
.alert-warn { background: var(--kk-a-warn-120); color: var(--kk-color-warning); border-bottom-color: var(--kk-a-warn-350); }
.alert-info { background: var(--kk-a-info-100); color: var(--kk-color-primary); border-bottom-color: var(--kk-a-info-300); }
.alert-icon { font-size: var(--kk-font-size-base); }
.alert-text { flex: 1; }
.alert-desc { color: var(--kk-text-secondary); margin-left: 6px; }
.stream-alert :deep(.el-button) { background: var(--kk-bg-card-hover); border-color: var(--kk-border-card); color: var(--kk-text-primary); }
.alert-slide-enter-active, .alert-slide-leave-active { transition: opacity 0.2s ease, transform 0.2s ease; }
.alert-slide-enter-from, .alert-slide-leave-to { opacity: 0; transform: translateY(-6px); }

.terminal-body {
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 4px;
  background: var(--kk-border-divider);
  flex: 1;
  overflow: hidden;
  padding: 4px;
}
.panel {
  background: var(--kk-bg-card);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--kk-border-divider);
  border-radius: var(--kk-radius-xs);
}

/* 单面板最大化：单列铺满 + 隐藏其余面板 */
.terminal-body[class*='layout-focus-'] { grid-template-columns: 1fr; grid-template-rows: 1fr; }
.terminal-body[class*='layout-focus-'] .panel { display: none; }
.terminal-body.layout-focus-kline .panel-kline,
.terminal-body.layout-focus-signals .panel-signals,
.terminal-body.layout-focus-engine .panel-engine,
.terminal-body.layout-focus-log .panel-log { display: flex; }

/* 双栏：K 线在上 + 信号在下 */
.terminal-body.layout-split-kline-signals { grid-template-columns: 1fr; grid-template-rows: 1.6fr 1fr; }
.terminal-body.layout-split-kline-signals .panel { display: none; }
.terminal-body.layout-split-kline-signals .panel-kline,
.terminal-body.layout-split-kline-signals .panel-signals { display: flex; }

/* 响应式：< 1280px 转单列纵向流 */
@media (max-width: 1280px) {
  .terminal-body { grid-template-columns: 1fr; grid-template-rows: repeat(4, minmax(200px, 1fr)); overflow-y: auto; }
  .terminal-body.layout-split-kline-signals { grid-template-rows: 1.6fr 1fr; }
  .terminal-header { flex-wrap: wrap; height: auto; padding: 4px 12px; gap: 4px; }
  .header-right { flex-wrap: wrap; gap: 8px; }
  .symbol-input { width: 120px; }
  .filter-select, .filter-input { width: 70px; }
}
@media (max-width: 768px) {
  .terminal-header { font-size: var(--kk-font-size-xs); }
  .metric-label { display: none; }
  .panel-header { flex-wrap: wrap; gap: 4px; }
}

.panel-btn { margin-left: auto; }
.panel-header {
  padding: 8px 12px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-color-primary);
  border-bottom: 1px solid var(--kk-border-divider);
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--kk-bg-card-hover);
}
.panel-count { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-xs); }
.panel-title { color: var(--kk-color-primary); font-weight: 600; }
.filter-select { width: 80px; }
.filter-select :deep(.el-input__wrapper) { background: var(--kk-bg-content); box-shadow: none; border: 1px solid var(--kk-border-divider); height: 24px; }
.filter-select :deep(.el-input__inner) { color: var(--kk-text-primary); font-size: var(--kk-font-size-sm); }
.filter-input { width: 90px; }
.filter-input :deep(.el-input__wrapper) { background: var(--kk-bg-content); box-shadow: none; border: 1px solid var(--kk-border-divider); height: 24px; }
.filter-input :deep(.el-input__inner) { color: var(--kk-text-primary); font-size: var(--kk-font-size-sm); }
.filter-input :deep(.el-input__prefix) { color: var(--kk-text-tertiary); }
.pause-active.pause-active { color: var(--kk-color-warning); }
.panel-header :deep(.el-button.is-link) { color: var(--kk-text-secondary); height: 24px; padding: 0 4px; }
.panel-header :deep(.el-button.is-link:hover) { color: var(--kk-color-primary); }
.symbol-input { width: 160px; }
.symbol-input :deep(.el-input__wrapper) {
  background: var(--kk-bg-content);
  box-shadow: none;
  border: 1px solid var(--kk-border-divider);
}
.symbol-input :deep(.el-input__inner) { color: var(--kk-text-primary); font-size: var(--kk-font-size-sm); }

.chart-wrap { position: relative; flex: 1; overflow: hidden; }
.chart-container { width: 100%; height: 100%; }
.chart-tip {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--kk-text-tertiary);
  font-size: var(--kk-font-size-body);
  pointer-events: none;
  text-align: center;
  padding: 0 20px;
}

.signal-list, .log-list { flex: 1; overflow-y: auto; padding: 4px 8px; }
.signal-item, .log-item {
  display: flex;
  gap: 8px;
  padding: 3px 0;
  font-size: var(--kk-font-size-sm);
  border-bottom: 1px solid var(--kk-border-card);
}
.sig-time, .log-time { color: var(--kk-text-tertiary); min-width: 96px; flex-shrink: 0; }
.sig-action { font-weight: 600; min-width: 50px; }
.sig-BUY .sig-action { color: var(--kk-finance-up); }
.sig-SELL .sig-action { color: var(--kk-finance-down); }
.sig-symbol { color: var(--kk-color-primary); min-width: 80px; }
.sig-price, .sig-qty { color: var(--kk-text-secondary); }
.log-level { min-width: 50px; font-weight: 600; flex-shrink: 0; }
.log-info .log-level { color: var(--kk-text-secondary); }
.log-warn .log-level { color: var(--kk-color-warning); }
.log-error .log-level { color: var(--kk-color-danger); }
.log-msg { color: var(--kk-text-primary); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.empty-hint { color: var(--kk-text-tertiary); text-align: center; padding: 20px; font-size: var(--kk-font-size-body); }

.engine-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: 12px;
  flex: 1;
  overflow-y: auto;
  align-content: start;
}
.engine-item { display: flex; flex-direction: column; gap: 2px; padding: 6px 8px; background: var(--kk-bg-content); border-radius: var(--kk-radius-xs); border: 1px solid var(--kk-border-card); }
.engine-item-full { grid-column: 1 / -1; }
.engine-label { font-size: var(--kk-font-size-xs); color: var(--kk-text-tertiary); }
.engine-value { font-size: var(--kk-font-size-body); color: var(--kk-text-primary); word-break: break-all; }
.engine-value.highlight { color: var(--kk-color-warning); font-weight: 600; }
.engine-value.warn { color: var(--kk-color-warning); }
.mono { font-family: monospace; }
</style>

<style>
body .symbol-popper.symbol-popper { background: var(--kk-bg-content); border: 1px solid var(--kk-border-divider); }
.symbol-popper .el-autocomplete-suggestion__wrap { background: var(--kk-bg-content); }
.symbol-popper .el-autocomplete-suggestion__item { color: var(--kk-text-primary); }
.symbol-popper .el-autocomplete-suggestion__item.highlighted { background: var(--kk-bg-card-hover); color: var(--kk-color-primary); }
.symbol-popper .el-autocomplete-suggestion__item:hover { background: var(--kk-bg-card-hover); }
body .symbol-popper.symbol-popper .el-popper__arrow::before { background: var(--kk-bg-content); border-color: var(--kk-border-divider); }

.detail-drawer .el-drawer { background: var(--kk-bg-window); color: var(--kk-text-primary); }
.detail-drawer .el-drawer__header { color: var(--kk-color-primary); border-bottom: 1px solid var(--kk-border-divider); margin-bottom: 0; }
.detail-drawer .el-drawer__close-btn { color: var(--kk-text-secondary); }
.detail-drawer .el-drawer__close-btn:hover { color: var(--kk-color-primary); }
.detail-content { padding: 16px; display: flex; flex-direction: column; gap: 10px; }
.detail-row { display: flex; justify-content: space-between; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--kk-border-card); }
.detail-label { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-sm); flex-shrink: 0; }
.detail-value { color: var(--kk-text-primary); font-size: var(--kk-font-size-body); text-align: right; word-break: break-all; }
.detail-value.highlight { color: var(--kk-color-warning); font-weight: 600; }
.detail-value.warn { color: var(--kk-color-warning); }
.detail-value.positive { color: var(--kk-finance-up); }
.detail-value.negative { color: var(--kk-finance-down); }
.detail-section { margin-top: 8px; }
.detail-section-title { color: var(--kk-color-primary); font-size: var(--kk-font-size-body); font-weight: 600; margin-bottom: 4px; }
</style>
