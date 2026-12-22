<script setup lang="ts">
// 个人端「策略监控」：只盯运行中的策略 —— 状态、持仓、信号/异常事件与最近执行。
// 策略库浏览与发布在「策略开发」页，启停入口在「策略运行」页；本页默认只列运行中的实例，
// 需要看历史时可把状态筛选切到「全部实例 / 已停止」。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  deleteLocalRun,
  getLocalRunDetail,
  listLocalRuns,
  listLocalStrategies,
  stopLocalRun,
  tickLocalRun,
  type LocalRun,
  type LocalRunEvent
} from '@/api/modules/local'
import StateBlock from '@/components/common/StateBlock.vue'
import { channelLabelText } from '@/utils/channel-label'
import { strategyDisplayName } from '@/utils/strategy-name'
import { useNarrowViewport } from '@/composables/useNarrowViewport'
import { untrackRunLease } from '@/utils/run-lease-keeper'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'

const REFRESH_MS = 15_000

const router = useRouter()
/** 窄窗口：列太多会把持仓/状态压到固定操作列底下，按宽度收起次要列 */
const narrow = useNarrowViewport()
const userStore = useUserStore()
const runs = ref<LocalRun[]>([])
const loading = ref(false)
const lastError = ref('')
const lastRefresh = ref('')
const busyId = ref('')

const keyword = ref('')
const statusFilter = ref('running')
// 模式筛选默认跟随顶部「模拟盘 / 实盘」视图；切「全部模式」可同时看两边
const tradingMode = useTradingModeStore()
const modeFilter = ref(tradingMode.isLive ? 'live' : 'sim')
watch(
  () => tradingMode.mode,
  (m) => {
    modeFilter.value = m === 'LIVE' ? 'live' : 'sim'
  }
)

const STATUS_FILTERS = [
  { value: 'running', label: '运行中' },
  { value: '', label: '全部实例' },
  { value: 'stopped', label: '已停止' },
  { value: 'error', label: '异常' }
]

const MODE_FILTERS = [
  { value: '', label: '全部模式' },
  { value: 'sim', label: '模拟' },
  { value: 'live', label: '实盘' }
]

// --- 汇总 --------------------------------------------------------------------

const runningRuns = computed(() => runs.value.filter((r) => r.status === 'running'))
const runningCount = computed(() => runningRuns.value.length)
const simRunning = computed(() => runningRuns.value.filter((r) => r.mode === 'sim').length)
const liveRunning = computed(() => runningRuns.value.filter((r) => r.mode === 'live').length)
const errorCount = computed(() => runs.value.filter((r) => r.status === 'error').length)
const positionSymbols = computed(() => {
  const set = new Set<string>()
  for (const r of runningRuns.value) {
    for (const [symbol, qty] of Object.entries(r.positions || {})) {
      if (Number(qty) > 0) set.add(symbol)
    }
  }
  return set.size
})
/** 有实盘在跑就一直挂红色横幅：真实资金下单，别让人以为只是模拟 */
const liveActive = computed(() => liveRunning.value > 0)

const filtered = computed(() => {
  const kw = keyword.value.trim()
  return runs.value.filter((r) => {
    if (statusFilter.value && r.status !== statusFilter.value) return false
    if (modeFilter.value && r.mode !== modeFilter.value) return false
    if (kw && !r.strategyName.includes(kw)) return false
    return true
  })
})

// --- 展示小工具 --------------------------------------------------------------

function clockNow(): string {
  const d = new Date()
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, '0')).join(':')
}

function asRun(row: unknown): LocalRun {
  return row as LocalRun
}

function statusMeta(status: string): { label: string; tag: 'success' | 'info' | 'danger' } {
  if (status === 'running') return { label: '运行中', tag: 'success' }
  if (status === 'error') return { label: '异常', tag: 'danger' }
  return { label: '已停止', tag: 'info' }
}

function modeMeta(mode: string): { label: string; tag: 'success' | 'danger' } {
  return mode === 'live' ? { label: '实盘', tag: 'danger' } : { label: '模拟', tag: 'success' }
}

/** sim 走本地账本；live 显示通道名（白名单内才有值） */
function channelText(run: LocalRun): string {
  if (run.mode !== 'live') return '本地模拟盘'
  return channelLabelText(run.channel)
}

function symbolsText(run: LocalRun): string {
  const joined = (run.symbols || []).join('、')
  if (joined) return joined
  return run.symbolsSource === 'auto' ? '自动选股' : '策略自带'
}

function positionsText(run: LocalRun): string {
  const items = Object.entries(run.positions || {}).filter(([, qty]) => Number(qty) > 0)
  if (!items.length) return '无持仓'
  return items.map(([symbol, qty]) => `${symbol} × ${qty}`).join('、')
}

function lastTickText(run: LocalRun): string {
  if (!run.lastTickAt) return '尚未执行'
  return run.lastTickAt.replace('T', ' ').slice(11, 19)
}

function safeDetail(raw: string): Record<string, unknown> {
  try {
    return JSON.parse(raw) as Record<string, unknown>
  } catch {
    return {}
  }
}

function asEventText(ev: LocalRunEvent): string {
  const detail = safeDetail(ev.detail)
  if (ev.kind === 'signal') {
    return `${ev.side === 'buy' ? '买入' : '卖出'} ${ev.qty} 股 @ ${Number(ev.price).toFixed(2)}（信号日 ${String(detail.signalDate || '—')}）`
  }
  if (ev.kind === 'error') return String(detail.reason || detail.error || ev.detail || '未知错误')
  if (detail.event === 'started') {
    const mode = modeMeta(String(detail.mode || 'sim')).label
    const source = detail.symbolsSource === 'strategy'
      ? ' · 标的取自策略'
      : detail.symbolsSource === 'auto'
        ? ' · 自动选股'
        : ''
    return `运行启动（${mode}${source}）`
  }
  if (detail.event === 'auto_universe') {
    return String(detail.note || '自动选股完成')
  }
  if (detail.event === 'stopped') return '运行停止'
  if (detail.event === 'tick_skipped') {
    const items = Array.isArray(detail.items) ? (detail.items as Array<{ symbol?: string; reason?: string }>) : []
    const symbol = String(items[0]?.symbol || '')
    const reason = String(items[0]?.reason || '')
    return `本次跳过${symbol ? `（${symbol}）` : ''}：${reason || '未知原因'}`
  }
  return ev.detail || '—'
}

const EVENT_TAG: Record<string, 'success' | 'warning' | 'danger' | 'info'> = {
  signal: 'success',
  order: 'warning',
  error: 'danger',
  info: 'info'
}

// --- 读取 / 刷新 --------------------------------------------------------------

let strategyNameById: Map<string, string> | null = null

/** 运行实例只存策略 id 时（老记录/手工改库），回策略库按 id 换名称 */
async function resolveRunNames(items: LocalRun[]): Promise<LocalRun[]> {
  if (!items.some((r) => !r.strategyName)) return items
  if (!strategyNameById) {
    try {
      const res = await listLocalStrategies()
      strategyNameById = new Map((res.items || []).map((s) => [String(s.id), s.name || '']))
    } catch {
      strategyNameById = new Map()
    }
  }
  return items.map((r) => ({
    ...r,
    strategyName: strategyDisplayName(r.strategyId, r.strategyName || strategyNameById?.get(String(r.strategyId)), '不在策略库'),
  }))
}

async function load(silent = false) {
  if (!silent) loading.value = true
  lastError.value = ''
  try {
    const res = await listLocalRuns()
    runs.value = await resolveRunNames(res.items || [])
    lastRefresh.value = clockNow()
  } catch (e) {
    if (!silent) {
      runs.value = []
      lastError.value = `读取运行实例失败：${(e as Error)?.message || '本机引擎未连接'}`
    }
  } finally {
    if (!silent) loading.value = false
  }
}

// --- 操作 --------------------------------------------------------------------

function gotoRuns() {
  void router.push('/agent/runs')
}

function gotoStrategyDev() {
  void router.push('/agent/strategy')
}

async function onTick(run: LocalRun) {
  busyId.value = run.id
  try {
    const r = await tickLocalRun(run.id)
    if (r.executed.length) ElMessage.success(`本次执行 ${r.executed.length} 笔委托`)
    else {
      const reason = r.skipped[0]?.reason
      ElMessage.info(reason ? `没有产生委托：${String(reason)}` : '本次没有产生信号')
    }
    await load(true)
    await refreshDetail()
  } catch (e) {
    ElMessage.error(`执行失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    busyId.value = ''
  }
}

async function onStop(run: LocalRun) {
  busyId.value = run.id
  try {
    await stopLocalRun(run.id)
    // 停成功才还运行权，避免"租约已放手、引擎还在撮合"
    await untrackRunLease(run.id)
    ElMessage.success('已停止：这条实例记录会保留，方便回看停止原因')
    await load(true)
    await refreshDetail()
  } catch (e) {
    ElMessage.error(`停止失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    busyId.value = ''
  }
}

async function onDelete(run: LocalRun) {
  try {
    await ElMessageBox.confirm(
      `删除运行实例「${run.strategyName}」？事件记录一并清除；策略本身不受影响。`,
      '删除实例',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  busyId.value = run.id
  try {
    await deleteLocalRun(run.id)
    ElMessage.success('已删除')
    if (drawerVisible.value && detailRun.value?.id === run.id) drawerVisible.value = false
    await load(true)
  } catch (e) {
    ElMessage.error(`删除失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    busyId.value = ''
  }
}

// --- 详情抽屉（运行参数 + 事件时间线）----------------------------------------

const drawerVisible = ref(false)
const detailLoading = ref(false)
const detailRun = ref<LocalRun | null>(null)
const detailEvents = ref<LocalRunEvent[]>([])
const detailRefreshError = ref('')

async function openDetail(run: LocalRun) {
  drawerVisible.value = true
  detailLoading.value = true
  detailRefreshError.value = ''
  try {
    const d = await getLocalRunDetail(run.id)
    detailRun.value = { ...d, strategyName: strategyDisplayName(d.strategyId, d.strategyName) }
    detailEvents.value = d.events || []
  } catch (e) {
    detailRun.value = run
    detailEvents.value = []
    detailRefreshError.value = (e as Error)?.message || '接口异常'
    ElMessage.error(`读取实例详情失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    detailLoading.value = false
  }
}

async function refreshDetail() {
  if (!detailRun.value || !drawerVisible.value) return
  try {
    const d = await getLocalRunDetail(detailRun.value.id)
    detailRun.value = d
    detailEvents.value = d.events || []
    detailRefreshError.value = ''
  } catch (e) {
    // 自动刷新失败不打断阅读，但必须显性提示：避免把旧数据当最新状态看
    detailRefreshError.value = (e as Error)?.message || '接口异常'
  }
}

let timer: number | undefined
onMounted(() => {
  void load()
  timer = window.setInterval(() => {
    // 只在有运行中的实例时才轮询列表，避免空转
    if (runningCount.value > 0) void load(true)
    void refreshDetail()
  }, REFRESH_MS)
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="sm-page">
    <div class="sm-head">
      <div>
        <h2>
          策略监控
          <el-tag size="small" effect="plain" :type="tradingMode.isLive ? 'danger' : 'success'">
            {{ tradingMode.isLive ? '实盘视图' : '模拟盘视图' }}
          </el-tag>
        </h2>
        <p class="sm-sub">
          盯运行中的策略：状态、本 run 持仓、信号与异常事件。没有运行中的实例时这里是空的 —— 启停在「策略运行」页。
        </p>
        <!-- 口径说明：在线模式下「策略运行」列的是服务端实例（14 条），本页只列本机引擎的 run，
             两边数字天然不同，不写清会被读成"实例丢了" -->
        <p v-if="userStore.isOnline" class="sm-sub sm-sub-note">
          本页只统计<strong>本机引擎</strong>正在运行的策略；网页端/云端实例（「交易 → 策略运行」里那份服务端清单）
          不受本页管辖，两套数据不混算。
        </p>
      </div>
      <div class="sm-head-actions">
        <el-button size="small" @click="gotoStrategyDev">策略开发</el-button>
        <el-button size="small" :loading="loading" @click="load()">刷新</el-button>
        <el-button size="small" type="primary" @click="gotoRuns">去启动运行</el-button>
      </div>
    </div>

    <div class="sm-cards">
      <div class="sm-card">
        <span class="sm-card-label">运行中</span>
        <b class="sm-card-value">{{ runningCount }}</b>
        <span class="sm-card-note">模拟 {{ simRunning }} · 实盘 {{ liveRunning }}</span>
      </div>
      <div class="sm-card">
        <span class="sm-card-label">异常实例</span>
        <b class="sm-card-value" :class="{ bad: errorCount > 0 }">{{ errorCount }}</b>
        <span class="sm-card-note">{{ errorCount > 0 ? '看下方「异常」行的事件' : '暂无异常' }}</span>
      </div>
      <div class="sm-card">
        <span class="sm-card-label">运行中持仓</span>
        <b class="sm-card-value">{{ positionSymbols }}</b>
        <span class="sm-card-note">个标的（本 run 成交口径）</span>
      </div>
      <div class="sm-card">
        <span class="sm-card-label">最近刷新</span>
        <b class="sm-card-value">{{ lastRefresh || '—' }}</b>
        <span class="sm-card-note">运行中每 15 秒自动刷新</span>
      </div>
    </div>

    <el-alert v-if="lastError" type="warning" :closable="false" show-icon :title="lastError" />
    <el-alert
      v-if="liveActive"
      type="error"
      :closable="false"
      show-icon
      title="实盘运行中"
      description="当前有实例正在使用真实资金下单；需要停止时点对应行的「停止」。"
    />

    <div class="sm-toolbar">
      <el-input
        v-model="keyword"
        size="small"
        placeholder="搜索策略名称"
        clearable
        style="width: 200px"
        aria-label="搜索策略名称"
      />
      <el-select v-model="statusFilter" size="small" placeholder="全部状态" style="width: 130px" aria-label="实例状态">
        <el-option v-for="s in STATUS_FILTERS" :key="s.value" :label="s.label" :value="s.value" />
      </el-select>
      <el-select v-model="modeFilter" size="small" placeholder="全部模式" style="width: 120px" aria-label="运行模式">
        <el-option v-for="m in MODE_FILTERS" :key="m.value" :label="m.label" :value="m.value" />
      </el-select>
      <span class="sm-count">显示 {{ filtered.length }} / {{ runs.length }}</span>
    </div>

    <div class="sm-table">
      <el-table :data="filtered" v-loading="loading" size="small" row-key="id">
        <template #empty>
          <StateBlock
            v-if="statusFilter === 'running' && !runs.length"
            type="empty"
            title="还没有运行中的策略"
            description="到「策略运行」页选一份已发布的策略启动；启动后这里会实时显示状态、持仓与信号事件"
            action-text="去启动运行"
            action-type="primary"
            @action="gotoRuns"
          />
          <StateBlock
            v-else
            type="empty"
            title="当前筛选下没有实例"
            description="把状态筛选切到「全部实例」可以看到已停止的历史记录"
          />
        </template>

        <el-table-column label="策略" :min-width="narrow ? 146 : 150" show-overflow-tooltip>
          <template #default="{ row }">{{ asRun(row).strategyName }}</template>
        </el-table-column>
        <el-table-column label="模式" :width="narrow ? 66 : 80">
          <template #default="{ row }">
            <el-tag size="small" :type="modeMeta(asRun(row).mode).tag" effect="plain">
              {{ modeMeta(asRun(row).mode).label }}
            </el-tag>
          </template>
        </el-table-column>
        <!-- 窄窗口：通道/标的/运行情况会被固定操作列压住，先收起（详情弹窗里仍在） -->
        <el-table-column v-if="!narrow" label="通道" width="100" show-overflow-tooltip>
          <template #default="{ row }">{{ channelText(asRun(row)) }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="标的" min-width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ symbolsText(asRun(row)) }}</template>
        </el-table-column>
        <el-table-column label="本 run 持仓" :min-width="narrow ? 118 : 130" show-overflow-tooltip>
          <template #default="{ row }">{{ positionsText(asRun(row)) }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="运行情况" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="asRun(row).status === 'error'" class="sm-err">
              {{ asRun(row).lastError || '运行异常' }}
            </span>
            <span v-else-if="asRun(row).status === 'running'">
              已执行 {{ asRun(row).tickCount }} 次 · 最近 {{ lastTickText(asRun(row)) }}
            </span>
            <span v-else class="sm-muted">
              停止于 {{ asRun(row).stoppedAt?.replace('T', ' ').slice(0, 19) || '—' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="状态" :width="narrow ? 82 : 90">
          <template #default="{ row }">
            <el-tag size="small" :type="statusMeta(asRun(row).status).tag" effect="plain">
              {{ statusMeta(asRun(row).status).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="narrow ? 178 : 214" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button size="small" @click="openDetail(asRun(row))">详情</el-button>
              <template v-if="asRun(row).status === 'running'">
                <el-button
                  size="small"
                  type="primary"
                  plain
                  :loading="busyId === asRun(row).id"
                  @click="onTick(asRun(row))"
                >
                  手动执行
                </el-button>
                <el-button
                  size="small"
                  type="warning"
                  plain
                  :loading="busyId === asRun(row).id"
                  @click="onStop(asRun(row))"
                >
                  停止
                </el-button>
              </template>
              <el-button
                v-else
                size="small"
                type="danger"
                plain
                :loading="busyId === asRun(row).id"
                @click="onDelete(asRun(row))"
              >
                删除
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <p class="sm-hint">
      运行口径：模拟成交落在本地模拟盘账本，实盘走 KKTrade / guling-trader；通道未就绪时引擎会跳过该次 tick，不会伪装成交。
    </p>

    <el-drawer v-model="drawerVisible" title="实例监控详情" size="460px">
      <div v-if="detailRun" class="sm-detail">
        <div class="sm-detail-grid">
          <div><span>策略</span><b>{{ detailRun.strategyName }}</b></div>
          <div><span>模式</span><b>{{ modeMeta(detailRun.mode).label }}</b></div>
          <div><span>通道</span><b>{{ channelText(detailRun) }}</b></div>
          <div><span>标的</span><b>{{ symbolsText(detailRun) }}</b></div>
          <div><span>状态</span><b>{{ statusMeta(detailRun.status).label }}</b></div>
          <div><span>tick 次数</span><b>{{ detailRun.tickCount }}</b></div>
          <div><span>启动时间</span><b>{{ detailRun.createdAt?.replace('T', ' ').slice(0, 19) || '—' }}</b></div>
          <div><span>最近执行</span><b>{{ lastTickText(detailRun) }}</b></div>
          <div class="sm-detail-wide"><span>本 run 持仓</span><b>{{ positionsText(detailRun) }}</b></div>
        </div>

        <el-alert
          v-if="detailRun.lastError"
          type="warning"
          :closable="false"
          show-icon
          :title="detailRun.lastError"
        />

        <el-alert
          v-if="detailRefreshError"
          type="warning"
          :closable="false"
          show-icon
          :title="`详情读取失败：${detailRefreshError}`"
        >
          <el-button size="small" plain @click="refreshDetail">重试</el-button>
        </el-alert>

        <h4>事件记录（最近 {{ detailEvents.length }} 条）</h4>
        <div v-if="detailLoading" class="sm-muted">加载中…</div>
        <el-timeline v-else-if="detailEvents.length">
          <el-timeline-item
            v-for="ev in detailEvents"
            :key="ev.id"
            :type="EVENT_TAG[ev.kind] || 'info'"
            :timestamp="ev.ts?.replace('T', ' ').slice(0, 19)"
          >
            <div class="sm-ev">
              <el-tag v-if="ev.symbol" size="small" effect="plain">{{ ev.symbol }}</el-tag>
              <span>{{ asEventText(ev) }}</span>
            </div>
          </el-timeline-item>
        </el-timeline>
        <StateBlock
          v-else
          type="empty"
          size="small"
          title="还没有事件记录"
          description="启动后每次信号、委托与跳过原因都会记在这里"
        />
      </div>
    </el-drawer>
  </div>
</template>

<style scoped lang="scss">
.sm-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  padding: 16px;
  overflow: auto;
}

.sm-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.sm-head h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: var(--kk-font-size-xl);
  color: var(--kk-text-primary);
}

.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.sm-sub {
  max-width: 640px;
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.sm-sub-note {
  color: var(--kk-text-secondary, var(--kk-text-muted));
  opacity: 0.92;
}

.sm-sub-note strong {
  color: var(--kk-color-primary);
  font-weight: 600;
}

.sm-head-actions {
  display: flex;
  gap: 8px;
}

.sm-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 10px;
}

.sm-card {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 14px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sm-card-label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}

.sm-card-value {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-title);
  color: var(--kk-text-primary);

  &.bad {
    color: var(--kk-color-danger);
  }
}

.sm-card-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.sm-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sm-count {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sm-table {
  padding: 8px 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sm-hint {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sm-err {
  color: var(--kk-color-danger);
}

.sm-muted {
  color: var(--kk-text-muted);
}

.sm-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.sm-detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 14px;
  padding: 10px 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sm-detail-grid div {
  display: flex;
  gap: 8px;
  min-width: 0;
  font-size: var(--kk-font-size-sm);
}

.sm-detail-grid span {
  flex: none;
  width: 62px;
  color: var(--kk-text-muted);
}

.sm-detail-grid b {
  font-weight: 500;
  color: var(--kk-text-primary);
  word-break: break-all;
}

.sm-detail-wide {
  grid-column: 1 / -1;
}

.sm-detail h4 {
  margin: 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
}

.sm-ev {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
}
</style>
