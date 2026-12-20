<template>
  <div class="workbench ow-page">
    <section class="ow-hero">
      <div class="ow-hero-top">
        <div class="ow-kicker">
          {{ dateLine }}
          <span class="ow-badge">在线 · 网页端账号</span>
          <button
            type="button"
            class="ow-caps"
            :class="`is-${capsChipTone}`"
            :title="capsChipHint"
            @click="openDataCapabilities"
          >
            数据能力 <b class="font-numeric">{{ capsChipText }}</b>
          </button>
        </div>
        <div class="ow-hero-actions">
          <el-button size="small" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
          <el-button size="small" @click="go('/agent/accounts')">账户管理</el-button>
          <el-button size="small" type="primary" @click="go('/quant/instance')">实例总览</el-button>
        </div>
      </div>

      <div class="ow-hero-body">
        <div class="ow-equity">
          <span class="ow-equity-label">账户总资产</span>
          <div class="ow-equity-value font-numeric" :class="{ 'is-empty': !inUseAccounts.length }">
            {{ equityText }}
          </div>
          <div class="ow-equity-sub">{{ equitySub }}</div>
        </div>

        <div class="ow-stats">
          <div class="ow-stat">
            <span>运行中实例</span>
            <b class="font-numeric" :class="{ 'is-zero': runningCount === 0 }">
              {{ runningCount || '—' }}
            </b>
            <em v-if="runningCount">{{ runningBreakdown }}</em>
            <em v-else>当前没有运行</em>
          </div>
          <div class="ow-stat">
            <span>云端策略</span>
            <b class="font-numeric" :class="{ 'is-zero': !strategies.length }">
              {{ strategies.length || '—' }}
            </b>
            <em v-if="!strategies.length">还没有策略</em>
          </div>
          <div class="ow-stat">
            <span>今日委托</span>
            <b class="font-numeric" :class="{ 'is-zero': !tape.length }">{{ tapeCountText }}</b>
            <em v-if="!tape.length">暂无委托</em>
          </div>
        </div>
      </div>

      <!-- 资金概览：首屏直接回答「余额多少、持仓市值多少、今天浮盈浮亏多少」 -->
      <div class="ow-money">
        <div class="ow-money-item">
          <span>可用资金</span>
          <b class="font-numeric">{{ money(cashTotal) }}</b>
          <em>可立即用于买入</em>
        </div>
        <div class="ow-money-item">
          <span>持仓市值</span>
          <b class="font-numeric">{{ money(marketTotal) }}</b>
          <em>按账户现价市值汇总</em>
        </div>
        <div class="ow-money-item" :class="todayFloatTone">
          <span>今日浮动收益</span>
          <b class="font-numeric">{{ todayFloatText }}</b>
          <em>{{ todayFloatBreakdown }}</em>
        </div>
        <div class="ow-money-item" :class="totalPnlTone">
          <span>累计盈亏</span>
          <b class="font-numeric">{{ totalPnlText }}</b>
          <em>{{ totalPnlBreakdown }}</em>
        </div>
        <div class="ow-money-item">
          <span>持仓数量</span>
          <b class="font-numeric">{{ positionCountText }}</b>
          <em>实盘 + 模拟账户</em>
        </div>
      </div>
    </section>

    <!-- 之前直接把后端的「系统异常，请稍后重试。异常ID: xxx」四条并排铺在页面上，
         用户既看不懂也没法处理。现在主文案说人话，异常 ID 收进折叠区留给排查。 -->
    <div v-if="errors.length" class="ow-error-block">
      <div class="ow-error-main">
        <div>
          <div class="ow-error-title">云端数据暂时读不到（{{ errors.length }} 项）</div>
          <div class="ow-error-sub">{{ errorHint }}</div>
        </div>
      </div>
      <details class="ow-error-more">
        <summary>查看排查信息</summary>
        <ul>
          <li v-for="e in errors" :key="e">{{ e }}</li>
        </ul>
      </details>
    </div>

    <!-- 在线模式 = 本机 + 云端：本机账本读本机引擎，云端台账读服务端，两块分开不混口径 -->
    <div class="ow-pulse">
      <div class="ow-pulse-head">
        <span class="ow-section-title">本机账本</span>
        <span class="ow-pulse-hint">本机引擎 · 模拟账本与本机实盘运行</span>
        <el-radio-group v-model="pulseMode" size="small">
          <el-radio-button value="LIVE">实盘</el-radio-button>
          <el-radio-button value="SIM">模拟盘</el-radio-button>
        </el-radio-group>
      </div>
      <LivePulsePanel source="local" :mode="pulseMode" />
    </div>

    <div class="ow-pulse">
      <div class="ow-pulse-head">
        <span class="ow-section-title">云端台账</span>
        <span class="ow-pulse-hint">服务端台账 · 与网页端同源</span>
      </div>
      <LivePulsePanel source="cloud" :mode="pulseMode" />
    </div>

    <section class="wb-card ow-card">
      <header class="wb-card-head">
        <span class="wb-card-title">在线账户</span>
        <div class="ow-hints">
          <span class="ow-pill font-numeric" :class="{ 'is-dim': !inUseAccounts.length }">{{ inUseAccounts.length }} 个</span>
          <span class="ow-pill is-ghost">与网页端同一套台账</span>
        </div>
      </header>
      <el-table v-if="inUseAccounts.length" :data="inUseAccounts" size="small" stripe>
        <el-table-column label="账户" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.accountName || row.accountNo || `账户 ${row.id}` }}</template>
        </el-table-column>
        <el-table-column label="类型" width="76">
          <template #default="{ row }">{{ accountTypeLabel(row.accountType) }}</template>
        </el-table-column>
        <el-table-column label="总资产" width="130" align="right">
          <template #default="{ row }"><span class="font-numeric">{{ money(accountEquity(row as ServerQuantAccount)) }}</span></template>
        </el-table-column>
        <el-table-column label="可用" width="130" align="right">
          <template #default="{ row }"><span class="font-numeric">{{ money(row.cashAvailable) }}</span></template>
        </el-table-column>
        <el-table-column label="持仓市值" width="130" align="right">
          <template #default="{ row }"><span class="font-numeric">{{ money(row.marketValue) }}</span></template>
        </el-table-column>
        <el-table-column label="状态" width="76">
          <template #default="{ row }">{{ accountStatusLabel(row.status) }}</template>
        </el-table-column>
      </el-table>
      <div v-else class="ow-empty">
        <div class="ow-empty-title">还没有资金账户</div>
        <div class="ow-empty-sub">在网页端「账户管理」建账后，这里的总资产、可用与持仓会自动同步</div>
      </div>
    </section>

    <div class="ow-grid">
      <section class="wb-card ow-card">
        <header class="wb-card-head">
          <span class="wb-card-title">策略运行</span>
          <div class="ow-hints">
            <span class="ow-pill" :class="{ 'is-dim': !liveInstances.length }">
              实盘 <b class="font-numeric">{{ liveInstances.length }}</b>
            </span>
            <span class="ow-pill" :class="{ 'is-dim': !simInstances.length }">
              模拟 <b class="font-numeric">{{ simInstances.length }}</b>
            </span>
          </div>
        </header>
        <el-table v-if="allInstances.length" :data="allInstances" size="small" stripe>
          <el-table-column label="策略" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">{{ row.strategyName }}</template>
          </el-table-column>
          <el-table-column label="模式" width="66">
            <template #default="{ row }">{{ row.mode === 'live' ? '实盘' : '模拟' }}</template>
          </el-table-column>
          <el-table-column label="状态" width="76">
            <template #default="{ row }">
              <el-tag size="small" effect="plain" :type="instanceTagType(row.status)">
                {{ instanceStatusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="初始资金" width="120" align="right">
            <template #default="{ row }"><span class="font-numeric">{{ money(row.capital) }}</span></template>
          </el-table-column>
          <el-table-column label="实例" min-width="140" show-overflow-tooltip>
            <template #default="{ row }"><span class="ow-mono">{{ row.instanceId || '—' }}</span></template>
          </el-table-column>
        </el-table>
        <div v-else class="ow-empty">
          <div class="ow-empty-title">还没有策略实例</div>
          <div class="ow-empty-sub">在客户端或网页端启动一个模拟 / 实盘实例，这里会列出运行状态</div>
        </div>
      </section>

      <section class="wb-card ow-card">
        <header class="wb-card-head">
          <span class="wb-card-title">最近委托</span>
          <div class="ow-hints">
            <span class="ow-pill is-ghost">实盘 + 模拟</span>
            <span class="ow-pill font-numeric" :class="{ 'is-dim': !tape.length }">{{ tape.length }} 笔</span>
          </div>
        </header>
        <el-table v-if="tape.length" :data="tape" size="small" stripe>
          <el-table-column label="时间" width="90">
            <template #default="{ row }">{{ shortTime(row.time || row.date) }}</template>
          </el-table-column>
          <el-table-column label="标的" width="86" prop="symbol" />
          <el-table-column label="方向" width="62">
            <template #default="{ row }">{{ actionLabel(row.action) }}</template>
          </el-table-column>
          <el-table-column label="数量" width="82" align="right" prop="quantity" />
          <el-table-column label="价格" width="86" align="right">
            <template #default="{ row }"><span class="font-numeric">{{ money(row.price) }}</span></template>
          </el-table-column>
          <el-table-column label="状态" min-width="70" prop="status" />
        </el-table>
        <div v-else class="ow-empty">
          <div class="ow-empty-title">还没有委托记录</div>
          <div class="ow-empty-sub">策略产生信号并下单后，成交记录会出现在这里</div>
        </div>
      </section>
    </div>

    <p class="ow-foot">「本机账本」来自本机引擎，不写入云端台账；其余数据来自服务端 `/quant` 接口，与网页端同一账号、同一套台账。</p>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Refresh } from '@element-plus/icons-vue'
import { quantAccountApi, type ServerQuantAccount } from '@/api/modules/quantAccount'
import {
  getDashboard,
  getInstanceList,
  getStrategyList,
  type QuantDashboard,
  type QuantInstance,
  type QuantStrategy,
} from '@/api/modules/quant'
import {
  listInstances,
  type SimInstanceVO,
} from '@/api/modules/quant-sim-trading'
import { getTape, type TapeItem } from '@/api/modules/workbench'
import { rememberStrategyNames, strategyDisplayName } from '@/utils/strategy-name'
import { useCapabilitySummary } from '@/composables/useCapabilitySummary'
import LivePulsePanel from './LivePulsePanel.vue'

const router = useRouter()

// 数据能力常驻 chip：在线模式同样要能一眼看到本机数据能力（只读矩阵，60s TTL，不触发探测）
const { summary: capsSummary, ensure: ensureCaps } = useCapabilitySummary()
const capsChipText = computed(() => {
  const s = capsSummary.value
  if (!s) return '—/—'
  return `${s.ok}/${s.total}`
})
const capsChipTone = computed(() => {
  const s = capsSummary.value
  if (!s) return 'muted'
  if (s.ok === s.total) return 'ok'
  return s.ok > 0 ? 'warn' : 'err'
})
const capsChipHint = computed(() => {
  const s = capsSummary.value
  if (!s) return '数据能力还未探测'
  return `可用 ${s.ok} 项 · 缺失 ${s.missing} 项 · 规划中 ${s.planned} 项`
})
function openDataCapabilities() {
  void router.push({ path: '/agent/settings', query: { focus: 'data-capability' } })
}


interface UnifiedInstance {
  key: string
  instanceId: string
  strategyId: number | null
  strategyName: string
  mode: 'live' | 'sim'
  status: string
  capital: number | null
  startedAt: string
  message: string
}

const loading = ref(false)
const errors = ref<string[]>([])
const accounts = ref<ServerQuantAccount[]>([])
const dashboards = ref<Record<'LIVE' | 'SIM', QuantDashboard | null>>({ LIVE: null, SIM: null })
const liveInstances = ref<UnifiedInstance[]>([])
const simInstances = ref<UnifiedInstance[]>([])
const strategies = ref<QuantStrategy[]>([])
const tape = ref<TapeItem[]>([])
const pulseMode = ref<'LIVE' | 'SIM'>('SIM')

function bodyOf(res: unknown): unknown {
  const r = res as { data?: { data?: unknown } } | undefined
  return r?.data?.data ?? r?.data ?? res
}

function listOf(res: unknown): unknown[] {
  const raw = bodyOf(res) as { records?: unknown[]; list?: unknown[] } | unknown[] | undefined
  if (Array.isArray(raw)) return raw
  return raw?.records ?? raw?.list ?? []
}

function num(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function money(v: unknown): string {
  const n = num(v)
  return n === null ? '—' : n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function signedMoney(v: number | null): string {
  if (v === null) return '—'
  const text = money(v)
  return v > 0 ? `+${text}` : text
}

function normStatus(v: unknown): string {
  return String(v ?? '').toUpperCase()
}

function accountTypeLabel(v?: string): string {
  return v === 'LIVE' ? '实盘' : v === 'SIM' ? '模拟' : (v || '—')
}

function accountStatusLabel(v?: string): string {
  const map: Record<string, string> = { ACTIVE: '正常', FROZEN: '冻结', CLOSED: '已销户' }
  return map[v || ''] || v || '—'
}

function instanceStatusLabel(v?: string): string {
  const map: Record<string, string> = {
    RUNNING: '运行中', PAUSED: '已暂停', STOPPED: '已停止', ERROR: '异常', INIT: '启动中',
  }
  return map[normStatus(v)] || v || '—'
}

function instanceTagType(v?: string): 'success' | 'warning' | 'info' | 'danger' | 'primary' {
  const s = normStatus(v)
  if (s === 'RUNNING') return 'success'
  if (s === 'PAUSED') return 'warning'
  if (s === 'ERROR') return 'danger'
  if (s === 'INIT') return 'primary'
  return 'info'
}

function actionLabel(v?: string): string {
  const s = String(v ?? '').toUpperCase()
  if (s.includes('BUY') || s === 'B') return '买入'
  if (s.includes('SELL') || s === 'S') return '卖出'
  return v || '—'
}

function shortTime(v?: string): string {
  if (!v) return '—'
  const m = v.match(/T?(\d{2}:\d{2})/)
  return m ? m[1] : v
}

const dateLine = computed(() => {
  const d = new Date()
  const weekday = d.toLocaleDateString('zh-CN', { weekday: 'long' })
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${weekday}`
})

/**
 * 总资产口径：与网页端看板完全一致 —— 可用现金 + 冻结现金 + 持仓市值（现价 × 数量）。
 *
 * 2026-11-26 排查「工作台总资产和网页端不一样」：网页端 `/quant/dashboard` 的
 * `equity` 是**每次现价重算**的（页面口径说明也写着这个公式），
 * 而客户端原来直接取账户行上的 `totalAsset`——那是服务端上一次同步写进去的快照。
 * 行情一跳（持仓市值 4,092 → 4,080），两端就差 12 块；服务端没及时重算时差得更多。
 * 所以这里改成同样按现价字段重算，`totalAsset` 只在缺字段时兜底。
 * 同时排除已销户（CLOSED）：账户页的「服务端资金汇总」也是这个口径。
 */
const inUseAccounts = computed(() =>
  accounts.value.filter((a) => normStatus(a.status) !== 'CLOSED')
)

const closedCount = computed(() => accounts.value.length - inUseAccounts.value.length)

/**
 * 实盘 / 模拟拆开：网页端工作台的「总资产」通常是实盘口径（真实资金），
 * 模拟盘台账只在「模拟交易」里看。客户端原来把两类账户并进同一个数字，
 * 于是同一账号下 11 个模拟户（199 万）和网页端的实盘总资产天然对不上。
 * 现在页面上把两个口径都写出来，谁是多少一目了然，也方便和网页端逐项核对。
 */
function sumByType(type: 'LIVE' | 'SIM'): number {
  return inUseAccounts.value
    .filter((a) => String(a.accountType || '').toUpperCase() === type)
    .reduce((sum, a) => sum + accountEquity(a), 0)
}

const liveTotal = computed(() => sumByType('LIVE'))
const simTotal = computed(() => sumByType('SIM'))

/** 单账户总资产：优先现价重算（与网页端一致），缺字段才退回服务端缓存值 */
function accountEquity(a: ServerQuantAccount): number {
  const cash = num(a.cashAvailable)
  const frozen = num(a.cashFrozen) ?? 0
  const mv = num(a.marketValue)
  if (cash !== null && mv !== null) return cash + frozen + mv
  const total = num(a.totalAsset)
  if (total !== null) return total
  return cash ?? 0
}

const totalAsset = computed<number | null>(() => {
  if (!inUseAccounts.value.length) return null
  return inUseAccounts.value.reduce((sum, a) => sum + accountEquity(a), 0)
})

function sumAccountField(pick: (a: ServerQuantAccount) => number | null): number | null {
  if (!inUseAccounts.value.length) return null
  let total = 0
  for (const account of inUseAccounts.value) {
    const value = pick(account)
    // 任一账户缺字段就整体显示「—」：把未知当 0 会让首屏看起来像「余额为零」
    if (value === null) return null
    total += value
  }
  return total
}

const cashTotal = computed<number | null>(() => sumAccountField((a) => num(a.cashAvailable)))
const marketTotal = computed<number | null>(() => sumAccountField((a) => num(a.marketValue)))

/**
 * 今日浮动收益 / 累计盈亏只在云端看板有权威口径：
 * 账户行上的 unrealizedPnl 是累计浮动，不是今日；不能拿它冒充「今天赚了多少」。
 * 看板按 mode 返回该类型全部 ACTIVE 账户的合并值，这里把实盘 + 模拟各自加总，
 * 并保留拆分说明，避免一个总数把两类资金混在一起。
 */
function dashboardOf(res: unknown): QuantDashboard | null {
  const raw = (res as { data?: unknown } | undefined)?.data
  const body = (raw as { data?: unknown } | undefined)?.data ?? raw ?? res
  return body && typeof body === 'object' ? (body as QuantDashboard) : null
}

const dashboardParts = computed(() => {
  const out: Array<{ type: 'LIVE' | 'SIM'; data: QuantDashboard }> = []
  for (const type of ['LIVE', 'SIM'] as const) {
    const data = dashboards.value[type]
    if (data && (num(data.accountCount) ?? 0) > 0) out.push({ type, data })
  }
  return out
})

const missingDashboardLabels = computed(() => {
  const labels: string[] = []
  for (const type of ['LIVE', 'SIM'] as const) {
    const hasAccount = inUseAccounts.value.some((a) => String(a.accountType || '').toUpperCase() === type)
    const hasDashboard = dashboardParts.value.some((p) => p.type === type)
    if (hasAccount && !hasDashboard) labels.push(type === 'LIVE' ? '实盘' : '模拟')
  }
  return labels
})

function sumDashboard(key: keyof QuantDashboard): number | null {
  const parts = dashboardParts.value
  if (!parts.length) return null
  const values = parts.map((p) => num(p.data[key]))
  if (values.some((v) => v === null)) return null
  return values.reduce<number>((sum, v) => sum + (v as number), 0)
}

const todayFloatTotal = computed(() => sumDashboard('todayFloatPnl'))
const todayFloatText = computed(() => signedMoney(todayFloatTotal.value))
const todayFloatTone = computed(() => {
  const v = todayFloatTotal.value
  return v === null ? 'muted' : v > 0 ? 'up' : v < 0 ? 'down' : 'muted'
})
const todayFloatBreakdown = computed(() => {
  if (!dashboardParts.value.length) return '云端看板尚未返回今日浮动数据'
  const text = dashboardParts.value
    .map((p) => `${p.type === 'LIVE' ? '实盘' : '模拟'} ${signedMoney(num(p.data.todayFloatPnl))}`)
    .join(' · ')
  return missingDashboardLabels.value.length
    ? `${text} · ${missingDashboardLabels.value.join('、')}看板未返回`
    : text
})

const totalPnlText = computed(() => {
  const v = sumDashboard('totalPnl')
  if (v === null) return '—'
  return signedMoney(v)
})
const totalPnlTone = computed(() => {
  const v = sumDashboard('totalPnl')
  return v === null ? 'muted' : v > 0 ? 'up' : v < 0 ? 'down' : 'muted'
})
const totalPnlBreakdown = computed(() => {
  if (!dashboardParts.value.length) return '云端看板尚未返回累计盈亏'
  const text = dashboardParts.value
    .map((p) => `${p.type === 'LIVE' ? '实盘' : '模拟'} ${signedMoney(num(p.data.totalPnl))}`)
    .join(' · ')
  return missingDashboardLabels.value.length
    ? `${text} · ${missingDashboardLabels.value.join('、')}看板未返回`
    : text
})

const positionCountText = computed(() => {
  const v = sumDashboard('positionCount')
  return v === null ? '—' : String(Math.round(v))
})

const allInstances = computed(() => [...liveInstances.value, ...simInstances.value])

const runningCount = computed(() =>
  allInstances.value.filter((r) => normStatus(r.status) === 'RUNNING').length
)

const runningLiveCount = computed(
  () => liveInstances.value.filter((r) => normStatus(r.status) === 'RUNNING').length
)
const runningSimCount = computed(
  () => simInstances.value.filter((r) => normStatus(r.status) === 'RUNNING').length
)
const runningBreakdown = computed(() => `实盘 ${runningLiveCount.value} · 模拟 ${runningSimCount.value}`)

/** 没有账户时不摆一个 0.00：0 是"没有数据"，不是"资产为零" */
const equityText = computed(() =>
  inUseAccounts.value.length ? money(totalAsset.value) : '—'
)
const equitySub = computed(() => {
  if (!inUseAccounts.value.length) return '还没有资金账户，先去「账户管理」建账'
  const parts = [
    `${inUseAccounts.value.length} 个在用账户`,
    `实盘 ${money(liveTotal.value)}`,
    `模拟 ${money(simTotal.value)}`,
  ]
  if (closedCount.value) parts.push(`已销户 ${closedCount.value} 个不计入`)
  return parts.join(' · ')
})
const tapeCountText = computed(() => (tape.value.length ? String(tape.value.length) : '—'))

/** 错误提示的「人话」版本：异常 ID 留给排查，不摆在第一行 */
const errorHint = computed(() => {
  const networkish = errors.value.some((e) =>
    /Network Error|Failed to fetch|ECONN|ETIMEDOUT|timeout|超时|未连接/i.test(e),
  )
  if (networkish) {
    return '云端服务没有响应（本机可能没部署网关，或网络暂时不通）。单机模式不受影响，恢复后点「刷新」重试。'
  }
  if (errors.value.length >= 3) {
    return '好几个云端接口同时失败了，通常是云端服务暂时不可用。单机模式不受影响，恢复后点「刷新」重试。'
  }
  return '云端接口返回了错误，点「刷新」可以重试；持续失败请把下面的排查信息一起反馈。'
})

function mapInstances(): void {
  const nameById = new Map<number, string>()
  for (const s of strategies.value) {
    if (s.strategyId != null) nameById.set(Number(s.strategyId), s.strategyName || '')
  }

  liveInstances.value = liveInstances.value.map((it) => ({
    ...it,
    strategyName: strategyDisplayName(
      it.strategyId,
      it.strategyId == null ? it.strategyName : (nameById.get(Number(it.strategyId)) || it.strategyName),
      '不在策略库',
    ),
  }))
  simInstances.value = simInstances.value.map((it) => ({
    ...it,
    strategyName: strategyDisplayName(
      it.strategyId,
      it.strategyId == null ? it.strategyName : (nameById.get(Number(it.strategyId)) || it.strategyName),
      '不在策略库',
    ),
  }))
}

async function loadStrategies(): Promise<void> {
  try {
    strategies.value = listOf(await getStrategyList({ pageNum: 1, pageSize: 100 })) as QuantStrategy[]
    rememberStrategyNames(strategies.value)
    mapInstances()
  } catch (e) {
    errors.value.push(`策略读取失败：${String((e as Error)?.message || e)}`)
  }
}

async function loadDashboards(): Promise<void> {
  try {
    const [live, sim] = await Promise.allSettled([
      getDashboard('LIVE'),
      getDashboard('SIM'),
    ])
    if (live.status === 'rejected') {
      errors.value.push(`LIVE 看板读取失败：${String((live.reason as Error)?.message || live.reason)}`)
    }
    if (sim.status === 'rejected') {
      errors.value.push(`SIM 看板读取失败：${String((sim.reason as Error)?.message || sim.reason)}`)
    }
    dashboards.value = {
      LIVE: live.status === 'fulfilled' ? dashboardOf(live.value) : null,
      SIM: sim.status === 'fulfilled' ? dashboardOf(sim.value) : null,
    }
  } catch (e) {
    dashboards.value = { LIVE: null, SIM: null }
    errors.value.push(`看板读取失败：${String((e as Error)?.message || e)}`)
  }
}

async function load(): Promise<void> {
  loading.value = true
  errors.value = []
  dashboards.value = { LIVE: null, SIM: null }
  // 策略列表可能较慢，单独异步拉，先让账户/实例/委托出来
  void loadStrategies()
  // 今日浮动/累计盈亏以云端看板为准；失败只弱化为「—」，不把整个工作台拖成错误页
  void loadDashboards()
  const results = await Promise.allSettled([
    quantAccountApi.list({ pageSize: 50 }),
    getInstanceList({ pageSize: 100 }),
    listInstances({ pageNum: 1, pageSize: 100 }),
    getTape({ limit: 20, mode: 'ALL' }),
  ])

  const [acctRes, liveRes, simRes, tapeRes] = results

  if (acctRes.status === 'fulfilled') {
    accounts.value = acctRes.value.records ?? []
  } else {
    accounts.value = []
    errors.value.push(`账户读取失败：${String((acctRes.reason as Error)?.message || acctRes.reason)}`)
  }

  if (liveRes.status === 'fulfilled') {
    const raw = listOf(liveRes.value) as QuantInstance[]
    liveInstances.value = raw.map((it) => ({
      key: `live:${it.instanceId || it.strategyId}`,
      instanceId: it.instanceId || '',
      strategyId: it.strategyId ?? null,
      strategyName: strategyDisplayName(it.strategyId, it.strategyName, '不在策略库'),
      mode: 'live' as const,
      status: normStatus(it.status),
      capital: num(it.initialCapital),
      startedAt: it.startedAt || it.createTime || '',
      message: it.message || '',
    }))
  } else {
    liveInstances.value = []
    errors.value.push(`实盘实例读取失败：${String((liveRes.reason as Error)?.message || liveRes.reason)}`)
  }

  if (simRes.status === 'fulfilled') {
    const raw = listOf(simRes.value) as SimInstanceVO[]
    simInstances.value = raw.map((it) => ({
      key: `sim:${it.instanceId || it.strategyId}`,
      instanceId: it.instanceId || '',
      strategyId: it.strategyId ?? null,
      strategyName: strategyDisplayName(it.strategyId, null, '不在策略库'),
      mode: 'sim' as const,
      status: normStatus(it.status),
      capital: num(it.initialCapital),
      startedAt: it.startedAt || it.createTime || '',
      message: it.lastErrorMessage || '',
    }))
  } else {
    simInstances.value = []
    errors.value.push(`模拟实例读取失败：${String((simRes.reason as Error)?.message || simRes.reason)}`)
  }

  if (tapeRes.status === 'fulfilled') {
    tape.value = tapeRes.value.items ?? []
  } else {
    tape.value = []
    errors.value.push(`委托流水读取失败：${String((tapeRes.reason as Error)?.message || tapeRes.reason)}`)
  }

  mapInstances()
  if (runningCount.value > 0) {
    pulseMode.value = liveInstances.value.some((i) => normStatus(i.status) === 'RUNNING') ? 'LIVE' : 'SIM'
  }
  loading.value = false
}

function go(path: string): void {
  router.push(path).catch(() => {})
}

onMounted(() => { void load(); void ensureCaps() })
</script>

<style scoped>
.ow-page { padding-bottom: 24px; }
/* 在线模式出错时不要再把后端原文（系统异常 + 异常ID）直接铺给用户：
   主文案一句人话，排查信息折叠，页面上只占一条卡片高度。 */
.ow-error-block {
  margin: 12px 0 0;
  padding: 12px 14px;
  border: 1px solid color-mix(in srgb, var(--el-color-warning) 45%, transparent);
  border-radius: var(--kk-radius-md);
  background: color-mix(in srgb, var(--el-color-warning) 8%, transparent);
}
.ow-error-title { font-size: var(--kk-font-size-body); font-weight: 600; }
.ow-error-sub { margin-top: 4px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); line-height: 1.6; }
.ow-error-more { margin-top: 6px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.ow-error-more summary { cursor: pointer; }
.ow-error-more ul { margin: 6px 0 0 18px; line-height: 1.7; word-break: break-all; }

/* 空态：三块卡片统一成「标题 + 一句说明」，并在卡片内垂直居中，
   避免以前那种一行灰字贴在卡片顶边、右列空着、左列一长串表格的失衡感。 */
.ow-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 140px;
  padding: 24px 12px;
  text-align: center;
}
.ow-empty-title { font-size: var(--kk-font-size-body); color: var(--el-text-color-regular); }
.ow-empty-sub { max-width: 320px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); line-height: 1.6; }

.ow-card { min-width: 0; display: flex; flex-direction: column; }

/* 卡片头的统计改成和顶部「在线 · 网页端账号」同一套胶囊语言。
   以前是三段灰字拼在一行（「0 个 · 与网页端同一套台账」），
   零值和真实数据的视觉分量一样，读起来分不清哪个是重点。 */
.ow-hints {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex-wrap: wrap;
}

.ow-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 8px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
  color: var(--el-color-primary);
  background: var(--kk-a-x409eff-100);
  border: 1px solid var(--kk-a-x409eff-250);
  border-radius: var(--kk-radius-pill);
  white-space: nowrap;
}

.ow-pill b { font-weight: 600; }

/* 说明类（与网页端同一套台账 / 实盘 + 模拟）：中性描边，不跟数字抢眼 */
.ow-pill.is-ghost {
  color: var(--kk-text-muted);
  background: transparent;
  border-color: var(--kk-border);
}

/* 零值弱化：0 个 / 0 笔 不该比 13 更显眼 */
.ow-pill.is-dim {
  color: var(--kk-text-muted);
  background: transparent;
  border-color: var(--kk-border);
}

/* 在线首屏：自己一套布局，不复用单机 hero 的 flex-end——那边有三张卡要贴底，
   这边只有"资产 + 三个统计"，贴着底基线反而显得空、零值数字还特别抢眼 */
.ow-hero {
  padding: 16px 20px 14px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background:
    radial-gradient(560px 230px at 98% 0%, var(--kk-bg-badge), transparent 68%),
    var(--kk-bg-card);
}

.ow-hero-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  flex-wrap: wrap;
}

.ow-kicker {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--kk-font-size-sm);
  letter-spacing: 0.3px;
  color: var(--kk-text-muted);
}

.ow-badge {
  padding: 2px 8px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
  color: var(--el-color-primary);
  background: var(--kk-a-x409eff-100);
  border: 1px solid var(--kk-a-x409eff-250);
  border-radius: var(--kk-radius-pill);
  white-space: nowrap;
}

.ow-hero-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

/* 数据能力 chip：与设置页「可用 x/12」同一口径，点了直达能力卡片 */
.ow-caps {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 9px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
  color: var(--kk-text-secondary);
  background: transparent;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  cursor: pointer;
  transition: border-color 0.15s ease, color 0.15s ease;
}
.ow-caps:hover { border-color: var(--kk-accent); color: var(--kk-text-primary); }
.ow-caps.is-ok { color: var(--kk-success); border-color: color-mix(in srgb, var(--kk-success) 35%, transparent); }
.ow-caps.is-warn { color: var(--kk-warning); border-color: color-mix(in srgb, var(--kk-warn) 35%, transparent); }
.ow-caps.is-err { color: var(--kk-danger); border-color: color-mix(in srgb, var(--kk-danger) 35%, transparent); }
.ow-caps.is-muted { color: var(--kk-text-muted); }

.ow-hero-body {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px 28px;
  margin-top: 12px;
  flex-wrap: wrap;
}

.ow-equity { min-width: 200px; }

.ow-equity-label {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.ow-equity-value {
  margin: 2px 0 4px;
  font-size: var(--kk-font-size-display-md);
  font-weight: 700;
  letter-spacing: -0.5px;
  line-height: 1.1;
  color: var(--kk-text-primary);
}

/* 无账户：不拿 0.00 当资产，缩成弱化占位，视觉上不跟真实金额抢位置 */
.ow-equity-value.is-empty {
  font-size: var(--kk-font-size-2xl);
  font-weight: 500;
  letter-spacing: 0;
  color: var(--kk-text-muted);
}

.ow-equity-sub {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}

.ow-stats {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.ow-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 100px;
  padding: 9px 14px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  /* 用中性抬升面，不用 --kk-bg-badge：那是蓝色徽章底，三张卡一起会发蓝 */
  background: var(--kk-bg-hover, var(--kk-a-x7f7f7f-080));
}

.ow-stat span {
  font-size: var(--kk-font-size-dense-xs);
  color: var(--kk-text-muted);
}

.ow-stat b {
  font-size: var(--kk-font-size-xl-2);
  font-weight: 650;
  line-height: 1.15;
  color: var(--kk-text-primary);
}

.ow-stat b.is-zero {
  font-weight: 500;
  color: var(--kk-text-muted);
}

.ow-stat em {
  font-style: normal;
  font-size: var(--kk-font-size-dense-xs);
  color: var(--kk-text-muted);
}
/* 在线首屏：日期/范围在上，金额与三块计数在下，避免同一组数字在标题区和右侧再报一遍 */
.ow-hero { display: block; padding: 16px 20px; }
.ow-hero-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  flex-wrap: wrap;
}
.ow-hero-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--kk-font-size-dense-sm);
}
.ow-hero-body {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 18px 28px;
  flex-wrap: wrap;
  margin-top: 12px;
}
.ow-hero-asset { min-width: 240px; }
.ow-hero-label {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 4px;
  font-size: var(--kk-font-size-xs);
  letter-spacing: 0.06em;
  color: var(--kk-text-muted);

  em { font-style: normal; letter-spacing: 0; color: var(--kk-text-faint, var(--kk-text-muted)); }
}
.ow-hero-kpi { font-size: var(--kk-font-size-display-md); line-height: 1.08; }
.ow-hero-detail {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  margin-top: 8px;
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);

  b { color: var(--kk-text-primary); font-weight: 600; }
}
.ow-hero-tiles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  flex: 1 1 300px;
  max-width: 420px;
}
.ow-tile {
  min-width: 104px;
  padding: 9px 13px 10px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card);
}
.ow-tile-label {
  display: block;
  font-size: var(--kk-font-size-dense-xs);
  color: var(--kk-text-muted);
}
.ow-tile-value {
  display: block;
  margin-top: 3px;
  font-size: var(--kk-font-size-xl-2);
  font-weight: 700;
  line-height: 1.15;
  letter-spacing: -0.3px;
  color: var(--kk-text-primary);
}
.ow-tile-total {
  margin-left: 1px;
  font-size: var(--kk-font-size-sm);
  font-style: normal;
  font-weight: 500;
  color: var(--kk-text-muted);
}
.ow-money {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(128px, 1fr));
  gap: 8px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--kk-border);
}
.ow-money-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: 8px 11px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-chip);
  background: var(--kk-bg-hover, var(--kk-a-x7f7f7f-060));
}
.ow-money-item span {
  font-size: var(--kk-font-size-dense-xs);
  color: var(--kk-text-muted);
}
.ow-money-item b {
  overflow: hidden;
  font-size: var(--kk-font-size-xl);
  font-weight: 650;
  line-height: 1.2;
  color: var(--kk-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ow-money-item em {
  overflow: hidden;
  font-size: var(--kk-font-size-dense-xs);
  font-style: normal;
  color: var(--kk-text-tertiary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ow-money-item.up b { color: var(--kk-finance-up); }
.ow-money-item.down b { color: var(--kk-finance-down); }
.ow-money-item.muted b { color: var(--kk-text-muted); }

.ow-pulse { margin: 12px 0 16px; }
.ow-pulse-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.ow-pulse-head .el-radio-group { margin-left: auto; }
.ow-pulse-hint { font-size: var(--kk-font-size-xs); color: var(--kk-text-tertiary); }
.ow-section-title { font-size: var(--kk-font-size-md); font-weight: 600; }
.ow-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: stretch;
}
.ow-list { max-height: 280px; overflow: auto; }
.ow-mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: var(--kk-font-size-sm); }
.ow-up { color: var(--kk-price-up); }
.ow-down { color: var(--kk-price-down); }
.ow-foot { margin-top: 16px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
@media (max-width: 1100px) {
  .ow-grid { grid-template-columns: 1fr; }
  .ow-hero-body { align-items: flex-start; }
}
</style>
