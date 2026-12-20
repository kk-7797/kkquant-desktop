<template>
  <div class="home">
    <!-- 欢迎行 -->
    <div class="welcome-row">
      <div class="welcome-text">
        <h2>{{ greeting }}, {{ userName }}</h2>
        <p>{{ statusText }}</p>
      </div>
      <div class="quick-actions">
        <button
          class="btn-outline"
          :disabled="pausingAll"
          @click="onPauseAllStrategies"
        >
          <el-icon><VideoPause /></el-icon>
          {{ pausingAll ? '暂停中…' : '暂停所有策略' }}
        </button>
        <button
          class="btn-outline"
          @click="onQuickClosePosition"
        >
          <el-icon><SwitchButton /></el-icon>
          快速平仓
        </button>
      </div>
    </div>

    <!-- 真实数据 KPI 汇总 -->
    <div v-if="!loading" class="kpi-strip">
      <StatCard label="账户余额" :value="portfolioError ? null : accountBalance" unit="元" :decimals="2" />
      <StatCard label="可用资金" :value="portfolioError ? null : availableCash" unit="元" :decimals="2" />
      <StatCard label="策略运行中" :value="instancesLoadFailed ? null : runningStrategies" :unit="instancesLoadFailed ? '' : `/ ${totalStrategies}`" :decimals="0" />
      <StatCard label="今日预警" :value="riskError ? null : warningCount" unit="条" :decimals="0" />
    </div>

    <!-- 2×2 卡片矩阵 -->
    <div
      v-if="loading"
      class="card-grid"
    >
      <div
        v-for="i in 4"
        :key="i"
        class="dashboard-card"
      >
        <el-skeleton :rows="4" animated />
      </div>
    </div>
    <div
      v-else
      class="card-grid"
    >
      <!-- 资金与仓位 -->
      <div class="dashboard-card">
        <div class="card-header">
          <h3><el-icon><Wallet /></el-icon> 资金与仓位</h3>
          <el-icon class="card-arrow"><ArrowRight /></el-icon>
        </div>
        <div class="metric-value font-numeric">{{ portfolioError ? '—' : '¥ ' + formatNumber(totalAssets) }}</div>
        <div class="metric-label">
          <span>账户余额</span>
          <span class="font-numeric">{{ portfolioError ? '—' : '¥ ' + formatNumber(accountBalance) }}</span>
        </div>
        <div class="metric-sub">
          <span>可用资金 <b class="font-numeric">{{ portfolioError ? '—' : '¥ ' + formatNumber(availableCash) }}</b></span>
          <span><TermBubble term="margin_ratio">保证金率</TermBubble> <b class="font-numeric">{{ portfolioError ? '—' : (marginRatio != null ? marginRatio + '%' : '—') }}</b></span>
        </div>
        <div v-if="portfolioError" class="card-error">
          资金读取失败：{{ portfolioError }}
          <button class="card-retry" @click="loadPortfolio">重试</button>
        </div>
      </div>

      <!-- 策略运行状态 -->
      <div class="dashboard-card">
        <div class="card-header">
          <h3><el-icon><DataAnalysis /></el-icon> 策略运行状态</h3>
          <el-icon class="card-arrow"><ArrowRight /></el-icon>
        </div>
        <div class="metric-value font-numeric">{{ instancesLoadFailed ? '—' : runningStrategies }}<span class="metric-unit"> / {{ instancesLoadFailed ? '—' : totalStrategies }}</span></div>
        <div class="metric-label">
          <span>运行中 / 总数</span>
          <span :class="strategyStatusTextClass">{{ strategyStatusText }}</span>
        </div>
        <div v-if="instancesLoadFailed" class="card-error">
          实例读取失败
          <button class="card-retry" @click="loadInstances">重试</button>
        </div>
        <div
          v-for="(s, i) in strategyList"
          :key="s.name"
          class="metric-sub"
          :class="{ tight: i > 0 }"
        >
          <span>{{ s.name }}</span>
          <span :class="statusClass(s.status)">{{ statusLabel(s.status) }}</span>
        </div>
      </div>

      <!-- 实时风控 -->
      <div class="dashboard-card">
        <div class="card-header">
          <h3><el-icon><Warning /></el-icon> 实时风控</h3>
          <el-icon class="card-arrow"><ArrowRight /></el-icon>
        </div>
        <div class="metric-value" :class="riskError ? 'warning' : riskLevel">{{ riskError ? '—' : riskLevelText }}</div>
        <div class="metric-label">
          <span>风险等级</span>
          <span class="warning">{{ riskError ? '—' : warningCount }} 条预警</span>
        </div>
        <div class="metric-sub">
          <span><TermBubble term="max_drawdown">最大回撤</TermBubble> <b class="font-numeric">{{ maxDrawdown ?? '—' }}%</b></span>
          <span><TermBubble term="sharpe">夏普</TermBubble> <b class="font-numeric">{{ sharpe ?? '—' }}</b></span>
        </div>
        <div v-if="riskError" class="card-error">
          风控事件读取失败：{{ riskError }}
          <button class="card-retry" @click="loadRiskEvents">重试</button>
        </div>
      </div>

      <!-- 最新信号 -->
      <div class="dashboard-card">
        <div class="card-header">
          <h3><el-icon><TrendCharts /></el-icon> 最新信号 <span class="card-scope">实盘</span></h3>
          <el-icon class="card-arrow"><ArrowRight /></el-icon>
        </div>
        <div
          v-for="sig in signals"
          :key="sig.symbol + sig.ts"
          class="list-item"
        >
          <span class="symbol font-numeric">{{ sig.symbol }}</span>
          <span class="pnl font-numeric" :class="sig.action">{{ sig.action === 'buy' ? '买入' : '卖出' }} {{ sig.price }}</span>
        </div>
        <div
          v-if="!signals.length"
          class="list-empty"
        >
          暂无信号
        </div>
        <div class="list-footer">{{ signalsUpdatedAt }}</div>
      </div>
    </div>

  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { usePolling } from '@/composables/core/usePolling'
import {
  getInstanceList,
  getInstanceTrace,
  getMonitorPortfolio,
  getMonitorRiskEvents,
  pauseInstance,
  type QuantInstance,
  type SignalTrace,
} from '@/api/modules/quant'
import {
  Wallet, DataAnalysis, Warning, TrendCharts,
  VideoPause, SwitchButton, ArrowRight,
} from '@element-plus/icons-vue'
import TermBubble from '@/components/common/TermBubble.vue'
import StatCard from '@/components/business/StatCard.vue'
import { homeStatusText } from '@/utils/home-status'

const router = useRouter()
const userStore = useUserStore()

// 欢迎语（根据当前时段）
const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '凌晨好'
  if (h < 12) return '上午好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})


// 数字格式化
function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return Number(n).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

// === 资金与仓位（getMonitorPortfolio）===
const totalAssets = ref<number | null>(null)
const accountBalance = ref<number | null>(null)
const availableCash = ref<number | null>(null)
const marginRatio = ref<number | null>(null)
const portfolioError = ref('')

// === 策略运行状态（getInstanceList）===
const runningStrategies = ref(0)
const totalStrategies = ref(0)
const instances = ref<QuantInstance[]>([])
const instancesLoadFailed = ref(false)
interface StrategyRow { name: string; status: string }
const strategyList = ref<StrategyRow[]>([])

const statusText = computed(() => homeStatusText({
  loggedIn: userStore.isLogin,
  loading: loading.value,
  loadFailed: instancesLoadFailed.value,
  instanceCount: instances.value.length,
  errorCount: instances.value.filter((x) => x.status === 'ERROR').length,
  pausedCount: instances.value.filter((x) => x.status === 'PAUSED').length,
}))

// 策略状态文案与配色（替代原写死的"全部正常"）
const strategyStatusText = computed(() => {
  if (instancesLoadFailed.value) return '实例读取失败'
  if (riskLevel.value === 'danger') {
    const n = instances.value.filter((x) => x.status === 'ERROR').length
    return `${n} 个异常`
  }
  if (riskLevel.value === 'warning') {
    const n = instances.value.filter((x) => x.status === 'PAUSED').length
    return `${n} 个暂停`
  }
  return '全部正常'
})
const strategyStatusTextClass = computed(() =>
  instancesLoadFailed.value ? 'down' : riskLevel.value === 'normal' ? 'up' : riskLevel.value
)
const statusLabel = (s: string) => ({
  RUNNING: '运行中', PAUSED: '已暂停', STOPPED: '已停止',
  ERROR: '错误', INIT: '初始化', UNKNOWN: '未知',
} as Record<string, string>)[s] || s
const statusClass = (s: string) => ({
  RUNNING: 'up', PAUSED: 'warning', ERROR: 'down', STOPPED: 'warning',
} as Record<string, string>)[s] || ''

// === 实时风控（getMonitorRiskEvents）===
type RiskLevel = 'normal' | 'warning' | 'danger'
const riskLevel = ref<RiskLevel>('normal')
const riskLevelText = computed(() => ({ normal: '正常', warning: '关注', danger: '告警' }[riskLevel.value]))
const warningCount = ref(0)
const riskError = ref('')
const maxDrawdown = ref<number | null>(null)
const sharpe = ref<number | null>(null)

// === 最新信号（实盘实例 trace，口径与首页其余实盘数据一致）===
interface SignalRow { symbol: string; action: 'buy' | 'sell'; price: string; ts: number }
const signals = ref<SignalRow[]>([])
const signalsUpdatedAt = ref('—')

/** 宽松解析 trace.detailJson（历史脏数据可能是对象或 JSON 字符串） */
function parseDetail(raw: unknown): Record<string, unknown> {
  if (!raw) return {}
  if (typeof raw === 'object') return raw as Record<string, unknown>
  if (typeof raw === 'string') {
    try { return JSON.parse(raw) as Record<string, unknown> } catch { return {} }
  }
  return {}
}

// === 快捷操作状态 ===
const pausingAll = ref(false)

// === 首页加载态 / 欢迎账户名 ===
const loading = ref(true)
const userName = computed(() => userStore.nickname || userStore.username || '交易员')
onMounted(async () => {
  await refreshAll()
  loading.value = false
})

// === 数据加载 ===
async function loadPortfolio() {
  portfolioError.value = ''
  try {
    const resp = await getMonitorPortfolio()
    const data = (resp as any)?.data ?? resp
    if (!data) return
    totalAssets.value = data.totalAsset != null ? Number(data.totalAsset) : null
    availableCash.value = data.available != null ? Number(data.available) : null
    // 账户余额：使用组合真实返回的 balance 字段（后端未单独提供今日盈亏，不做伪映射）
    accountBalance.value = data.balance != null ? Number(data.balance) : null
    // 保证金率：后端未直接返回时留空
    marginRatio.value = data.marginRatio != null ? Number(data.marginRatio) : null
  } catch (e) {
    portfolioError.value = (e as Error)?.message || '接口异常'
  }
}

async function loadInstances() {
  instancesLoadFailed.value = false
  try {
    const resp = await getInstanceList()
    const list: QuantInstance[] = (resp as any)?.data ?? resp ?? []
    const arr = Array.isArray(list) ? list : []
    instances.value = arr
    totalStrategies.value = arr.length
    const running = arr.filter((x) => x.status === 'RUNNING')
    runningStrategies.value = running.length
    strategyList.value = arr.slice(0, 3).map((x) => ({
      name: x.strategyName || `策略#${x.strategyId ?? '-'}`,
      status: x.status || 'UNKNOWN',
    }))
    // 风险等级推断：有 ERROR 实例 → danger；有 PAUSED → warning；否则 normal
    if (arr.some((x) => x.status === 'ERROR')) riskLevel.value = 'danger'
    else if (arr.some((x) => x.status === 'PAUSED')) riskLevel.value = 'warning'
    else riskLevel.value = 'normal'
  } catch {
    instancesLoadFailed.value = true
  }
}

async function loadRiskEvents() {
  riskError.value = ''
  try {
    const resp = await getMonitorRiskEvents({ page: 1, size: 1 })
    const data = (resp as any)?.data ?? resp
    if (!data) return
    warningCount.value = Number(data.rejectedToday ?? data.total ?? 0) || 0
  } catch (e) {
    // 读取失败不能显示成“0 条预警”
    riskError.value = (e as Error)?.message || '接口异常'
  }
}

async function loadSignals() {
  try {
    // 复用 loadInstances 已加载的实盘实例列表，避免重复请求。
    // 用实盘实例的信号追踪（/quant/instance/{id}/trace），与首页其余实盘口径一致；
    // 之前用实盘 instanceId 去查模拟盘 signal-log，两个 ID 体系不同，取不到正确数据。
    const arr = instances.value
    if (!arr.length) return
    const inst = arr.find((x) => x.instanceId) || arr[0]
    if (!inst.instanceId) return
    const resp = await getInstanceTrace(inst.instanceId, 100)
    const traces: SignalTrace[] = (resp as any)?.data?.records
      ?? (resp as any)?.data
      ?? (Array.isArray(resp) ? (resp as unknown as SignalTrace[]) : [])
    if (!Array.isArray(traces)) return
    const rows: SignalRow[] = traces
      .filter((t) => t?.stage === 'SIGNAL_GENERATED')
      .map((t) => {
        const d = parseDetail(t.detailJson)
        const actionRaw = String(d.action ?? d.direction ?? d.side ?? '').toLowerCase()
        return {
          symbol: String(d.symbol ?? '—'),
          action: (actionRaw === 'buy' || actionRaw === 'bid') ? 'buy' as const : 'sell' as const,
          price: d.price != null ? String(d.price) : '—',
          ts: t.createTime ? new Date(t.createTime).getTime() : 0,
        }
      })
      .filter((r) => r.symbol !== '—')
      .slice(0, 3)
    signals.value = rows
    signalsUpdatedAt.value = rows.length ? '实盘信号 · 刚刚更新' : '暂无实盘信号'
  } catch {
    // 接口不可用时保留空态
    signals.value = []
    signalsUpdatedAt.value = '实盘信号不可用'
  }
}

async function refreshAll() {
  await loadInstances()
  await Promise.allSettled([loadPortfolio(), loadRiskEvents(), loadSignals()])
}

// === 快捷操作 ===
async function onPauseAllStrategies() {
  try {
    await ElMessageBox.confirm('确认暂停所有运行中的策略实例？', '暂停所有策略', {
      type: 'warning',
      confirmButtonText: '暂停',
      cancelButtonText: '取消',
    })
  } catch {
    return // 用户取消
  }
  pausingAll.value = true
  try {
    const resp = await getInstanceList()
    const list: QuantInstance[] = (resp as any)?.data ?? resp ?? []
    const arr = Array.isArray(list) ? list : []
    const running = arr.filter((x) => x.status === 'RUNNING' && x.instanceId)
    if (!running.length) {
      ElMessage.info('没有运行中的策略实例')
      return
    }
    await Promise.allSettled(running.map((x) => pauseInstance(x.instanceId!)))
    ElMessage.success(`已暂停 ${running.length} 个策略实例`)
    await loadInstances()
  } catch (e) {
    ElMessage.error('暂停失败')
  } finally {
    pausingAll.value = false
  }
}

function onQuickClosePosition() {
  router.push('/quant/instance').catch(() => {})
}

// === 轮询刷新（5s，页面不可见时自动暂停，连续失败退避）===
usePolling(refreshAll, { intervalMs: 5_000 })
</script>

<style scoped lang="scss">
.home {
  min-height: 100%;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

/* ===== 欢迎行（透明，无卡片背景） ===== */
.welcome-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 4px 0;
}
.welcome-text h2 {
  font-size: var(--kk-font-size-title);
  font-weight: 500;
  color: var(--kk-text-primary);
  margin: 0 0 4px;
  letter-spacing: -0.2px;
}
.welcome-text p {
  margin: 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-muted);
}
.quick-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
@media (max-width: 720px) {
  .welcome-row { align-items: flex-start; }
  .quick-actions { width: 100%; }
  .quick-actions .btn-outline { flex: 1 1 140px; justify-content: center; }
}
.btn-outline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  font-size: var(--kk-font-size-sm);
  font-weight: 500;
  color: var(--kk-text-secondary);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-xl);
  cursor: pointer;
  transition: all var(--kk-transition-fast);
  .el-icon { font-size: var(--kk-font-size-sm); }
  &:hover {
    background: var(--kk-bg-hover);
    border-color: var(--kk-accent);
    color: var(--kk-text-primary);
  }
}

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 1100px) {
  .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

/* ===== 2×2 卡片矩阵 ===== */
.card-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
}
@media (max-width: 1100px) {
  .card-grid { grid-template-columns: 1fr; }
}

.dashboard-card {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--kk-radius-lg);
  padding: 18px 20px;
  box-shadow: var(--kk-shadow-card);
  transition: transform var(--kk-transition-fast), border-color var(--kk-transition-base), box-shadow var(--kk-transition-base);
  display: flex;
  flex-direction: column;
  &:hover {
    border-color: var(--kk-border-hover);
    box-shadow: var(--kk-shadow-lg);
  }
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
  h3 {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 0;
    font-size: var(--kk-font-size-body);
    font-weight: 500;
    color: var(--kk-text-muted);
    text-transform: uppercase;
    letter-spacing: 0.3px;
    .el-icon { font-size: var(--kk-font-size-base); color: var(--kk-brand); }
    .card-scope {
      font-size: var(--kk-font-size-2xs);
      font-weight: 500;
      letter-spacing: 0;
      text-transform: none;
      color: var(--kk-text-faint);
      padding: 1px 6px;
      border: 1px solid var(--kk-border);
      border-radius: var(--kk-radius-card-sm);
    }
  }
}
.card-arrow {
  font-size: var(--kk-font-size-base);
  color: var(--kk-text-faint);
  cursor: pointer;
}

/* 主指标数字 */
.metric-value {
  font-size: var(--kk-font-size-display-sm);
  font-weight: 600;
  color: var(--kk-text-primary);
  letter-spacing: -0.5px;
  line-height: 1.2;
  margin-bottom: 6px;
  .metric-unit {
    font-size: var(--kk-font-size-lg);
    font-weight: 400;
    color: var(--kk-text-muted);
  }
  &.normal { color: var(--kk-color-success); }
  &.warning { color: var(--kk-warning); }
  &.danger { color: var(--kk-color-danger); }
}
.metric-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-faint);
  margin-bottom: 12px;
}
.metric-change {
  font-weight: 500;
  &.up { color: var(--kk-finance-up); }
  &.down { color: var(--kk-finance-down); }
}
.metric-sub {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-muted);
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--kk-border);
  b {
    font-weight: 500;
    color: var(--kk-text-primary);
    margin-left: 4px;
  }
  &.tight {
    border-top: none;
    padding-top: 0;
    margin-top: 4px;
  }
}

/* 信号列表 */
.list-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: var(--kk-font-size-body);
  padding: 8px 0;
  border-bottom: 1px solid var(--kk-border);
  &:last-child { border-bottom: none; }
  .symbol {
    color: var(--kk-text-primary);
    font-weight: 500;
  }
  .pnl {
    font-weight: 500;
    &.buy { color: var(--kk-finance-up); }
    &.sell { color: var(--kk-finance-down); }
  }
}
.list-footer {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
  margin-top: 6px;
  text-align: right;
}
.list-empty {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-faint);
  padding: 12px 0;
  text-align: center;
}

/* 涨跌色通用：A 股口径，涨红跌绿 */
.up { color: var(--kk-finance-up); }
.down { color: var(--kk-finance-down); }
.warning { color: var(--kk-warning); }
.card-error { margin-top: 8px; font-size: var(--kk-font-size-xs); color: var(--kk-warning); display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.card-retry { border: 0; background: transparent; padding: 0; color: var(--kk-color-primary); cursor: pointer; font: inherit; text-decoration: underline; }
</style>
