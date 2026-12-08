<script setup lang="ts">
// 个人端「策略运行」：单机模式闭环的最后一环。
// 开发（策略开发）→ 回测（回测页）→ 运行（本页）：模拟走本地账本，
// 实盘走 fqgate / guling-trader 通道（白名单外的通道一律不出现在下拉里）。
// 启动校验在引擎侧 fail-closed：通道未就绪、策略不存在、重复运行都会被 400 拒绝。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  deleteLocalRun,
  emergencyAllClose,
  emergencyAllStop,
  emergencyCancel,
  emergencyTighten,
  getEmergencyAudit,
  getLocalAccounts,
  getLocalChannelAccount,
  getLocalRunDetail,
  generateLocalStrategy,
  listLocalRunChannels,
  listLocalRuns,
  listLocalStrategies,
  startLocalRun,
  stopLocalRun,
  tickLocalRun,
  transitionLocalStrategy,
  type LocalAccount,
  type LocalChannelAccount,
  type LocalEmergencyAuditEntry,
  type LocalRun,
  type LocalRunChannel,
  type LocalRunEvent,
  type LocalStrategy,
} from '@/api/modules/local'
import {
  listLibraryStrategies,
  mapSharedToLocalTemplate,
  templateLabel,
  type LibraryStrategy,
} from '@/api/modules/strategy-library'
import StateBlock from '@/components/common/StateBlock.vue'
import OnlineRunsPanel from './components/OnlineRunsPanel.vue'
import StrategyDataReqEditor from './components/StrategyDataReqEditor.vue'
import { channelLabelText } from '@/utils/channel-label'
import { ensureLicenseFeature } from '@/license/gate'
import { strategyDisplayName, rememberStrategyNames } from '@/utils/strategy-name'
import { checkRunTarget } from '@/config/runTarget'
import { capabilityLabel } from '@/utils/capability-labels'
import {
  getInstanceList,
  startInstance as cloudStartInstance,
  stopInstance as cloudStopInstance
} from '@/api/modules/quant'
import {
  acquireRunLease,
  getRunLeaseStatus,
  holderLabel,
  releaseRunLease,
  type RunLeaseView
} from '@/api/modules/run-lease'
import { trackRunLease, untrackRunLease } from '@/utils/run-lease-keeper'
import { preflightStrategyData } from '@/utils/strategy-data-check'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const tradingMode = useTradingModeStore()
const userStore = useUserStore()

const runs = ref<LocalRun[]>([])
const strategies = ref<LocalStrategy[]>([])
/** 共享策略库（只读元数据）：选它要先「复制到本机」才有可执行代码 */
const sharedStrategies = ref<LibraryStrategy[]>([])
const sharedError = ref('')
const copyingKey = ref('')
const channels = ref<LocalRunChannel[]>([])
const loading = ref(false)
const lastError = ref('')

// 页内「模拟盘 / 实盘」不再只是列表筛选，它就是当前交易环境：点了会同步顶部模式，
// 启动弹窗、标题 chip 全部跟着走；「全部」只筛历史实例，不改环境（2026-11-21 统一口径）。
const modeFilter = ref<'sim' | 'live' | ''>(tradingMode.isLive ? 'live' : 'sim')

function onScopeChange(v: string | number | boolean | undefined) {
  const next = String(v ?? '')
  if (next !== 'sim' && next !== 'live') return
  const target = next === 'live' ? 'LIVE' : 'SIM'
  if (tradingMode.mode === target) return
  void tradingMode.setMode(target, { localOnly: userStore.sessionMode !== 'ONLINE' })
}

watch(
  () => tradingMode.mode,
  (m) => {
    // 用户主动选了「全部」时不要被顶部模式切回来
    if (modeFilter.value === '') return
    modeFilter.value = m === 'LIVE' ? 'live' : 'sim'
  }
)
const visibleRuns = computed(() =>
  modeFilter.value ? runs.value.filter((r) => r.mode === modeFilter.value) : runs.value
)

// --- 实盘运行 ---------------------------------------------------------------
// 兑换门槛已于 2026-11-20 取消：实盘直接可用，安全边界在通道与风险确认。
// 实盘资金以券商端为准（见下方「实盘资金（FQGate 同步）」一节）。

/** 列表里是否有运行中的实盘：有就一直挂红色横幅 */
/** 列表里是否有运行中的实盘：有就一直挂红色横幅 */
const liveRunning = computed(() =>
  runs.value.some((r) => r.mode === 'live' && r.status === 'running')
)

// --- 启动弹窗 ---------------------------------------------------------------

const dialogVisible = ref(false)
const starting = ref(false)
const advancedOpen = ref<string[]>([])
const form = ref({
  strategyId: '',
  /** 运行位置：本机引擎 / 云端托管实例（与会话模式正交） */
  target: 'local' as 'local' | 'cloud',
  mode: 'sim' as 'sim' | 'live',
  channel: '',
  symbols: '',
  capital: 100_000,
  tickInterval: 60,
  /** 执行账户 slot（0=不指定）：启动时落库，回答"跑在哪个账户" */
  accountSlot: 0,
})
/** 弹窗内切到实盘也要立即过许可：不能让用户填完表才发现没授权 */
watch(() => form.value.mode, () => { void refreshLiveLicense() })

/** 本机账户（启动弹窗里选"执行账户"，并默认带出该账户的分配资金） */
const accounts = ref<LocalAccount[]>([])
const currentSlot = ref(0)
/** 实盘需要用户显式勾选确认（对应实施文档的实盘启动确认卡） */
const liveConfirmed = ref(false)
/** 实盘许可门禁：空 = 已授权可启动；非空 = 不能启动的原因 */
const liveLicenseReason = ref('')

async function refreshLiveLicense() {
  if (form.value.mode !== 'live') {
    liveLicenseReason.value = ''
    return
  }
  const gate = await ensureLicenseFeature('live')
  liveLicenseReason.value = gate.ok ? '' : gate.reason || '实盘需要有效许可'
}

// --- 实盘资金（券商/受控端为准）---------------------------------------------
// 单机账户里的「分配资金」只是本机台账的额度；实盘真正能下多少单取决于券商可用资金。
// fqgate 读 /v2/trade/summary，guling 读受控端 balance，两边都映射成 availableAmount，
// 金额一律只读——避免拿手填的 10 万去算下单量后被券商连续拒单（引擎启动时还会再核验一次）。
const liveFunds = ref<LocalChannelAccount | null>(null)
const liveFundsLoading = ref(false)
const liveFundsError = ref('')
const liveFundsAt = ref('')

/** 券商/受控端可用资金；快照未返回或字段缺失时为 null（两个实盘通道同一口径） */
const liveAvailable = computed<number | null>(() => {
  if (!liveFunds.value?.ok) return null
  const v = liveFunds.value.account?.availableAmount
  return typeof v === 'number' && Number.isFinite(v) ? v : null
})

async function loadLiveFunds(channel = 'fqgate') {
  liveFundsLoading.value = true
  liveFundsError.value = ''
  try {
    liveFunds.value = await getLocalChannelAccount(channel)
    liveFundsAt.value = liveFunds.value?.account?.observedAtUtc || new Date().toISOString()
    if (liveAvailable.value !== null) {
      // 用券商可用资金覆盖手填额度；实盘不再允许"凭空调大"。
      // 不取整：券商余额带小数（实测 0.01 元），取整会把额度抹成 0。
      form.value.capital = roundMoney(liveAvailable.value)
    }
  } catch (e) {
    liveFunds.value = null
    liveFundsError.value =
      (e as Error)?.message ||
      `读取实盘资金失败（本机引擎未启动或 ${channelLabelText(channel)} 未登录）`
  } finally {
    liveFundsLoading.value = false
  }
}

function liveFundsText(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** 金额保留两位小数：券商可用资金可能是 0.01 这类小数，不能用 floor 抹成 0 */
function roundMoney(v: number): number {
  return Math.round(v * 100) / 100
}

/** 切换运行模式/通道就重新取资金：实盘看到的就是通道此刻的可用资金 */
watch(
  [() => form.value.mode, () => form.value.channel],
  ([mode, channel]) => {
    if (mode !== 'live') return
    void loadLiveFunds(channel || 'fqgate')
  }
)

/** 选中的策略与"是否已发布"：只有已发布（verified）的策略允许启动运行 */
const selectedStrategy = computed(() => strategies.value.find((s) => s.id === form.value.strategyId) || null)
const selectedPublished = computed(() => selectedStrategy.value?.status === 'verified')
/** 横截面策略：标的池会作为一个整体传给策略，不能只填一只 */
const isCrossStrategy = computed(() =>
  Boolean((selectedStrategy.value?.data_requirements as { crossSection?: boolean } | undefined)?.crossSection))
/** 数据契约摘要：启动前先让用户看到这份策略到底要什么数据 */
const selectedDataNote = computed(() => {
  const m = (selectedStrategy.value?.data_requirements || {}) as {
    required?: unknown
    optional?: unknown
    inferred?: boolean
    historyBars?: number
  }
  const required = Array.isArray(m.required) ? m.required.map((c) => capabilityLabel(String(c))) : []
  const optional = Array.isArray(m.optional) ? m.optional.map((c) => capabilityLabel(String(c))) : []
  if (!required.length && !optional.length) return ''
  const tail = [m.inferred ? '按存量策略推断' : '', m.historyBars ? `至少 ${m.historyBars} 根日线` : '']
    .filter(Boolean)
    .join(' · ')
  return `数据需求：${required.join('、') || '无'}${optional.length ? `；可选：${optional.join('、')}` : ''}${tail ? `（${tail}）` : ''}`
})

/** 契约保存后重拉策略列表：启动前的门禁判断读的是最新 data_requirements */
async function onDataReqSaved() {
  await load()
}

// --- 运行位置（本机 / 云端）--------------------------------------------------
// 两段准入来自 config/runTarget：在线模式 + 策略已 cloud_linked（转存过）。
// 第三段是"云端实例接口此刻是否可用"：打开弹窗探一次 /quant/instance/list，
// 探不通就如实说通道不可达（可能是没部署或未登录），不让按钮点了才发现失败。
const cloudRunnerReady = ref<boolean | null>(null)
const cloudProbeError = ref('')

const cloudGate = computed(() =>
  checkRunTarget('cloud', {
    isOnline: userStore.isOnline,
    storageState: (selectedStrategy.value?.storage_state as 'local_only' | 'cloud_linked') || 'local_only'
  })
)

/** 云端运行不可用的完整原因（准入 → 通道探测），空字符串表示可选 */
const cloudBlockedReason = computed(() => {
  if (!cloudGate.value.ok) return cloudGate.value.reason || '云端运行暂不可用'
  if (cloudRunnerReady.value === null) return '正在检测云端执行通道…'
  if (cloudRunnerReady.value === false) {
    return `云端执行通道不可达：${cloudProbeError.value || '云端实例接口无响应'}（可先在本机运行）`
  }
  return ''
})

/** 云端实例 id（转存时记下的云端策略 id；非数字就不能拿去启动） */
const cloudStrategyId = computed<number | null>(() => {
  const raw = selectedStrategy.value?.cloud_id
  const n = Number(raw)
  return raw && Number.isFinite(n) && n > 0 ? n : null
})

async function probeCloudRunner() {
  if (cloudRunnerReady.value !== null) return
  if (!userStore.isOnline) {
    cloudRunnerReady.value = false
    cloudProbeError.value = '单机模式不连云端'
    return
  }
  try {
    await getInstanceList({ pageNum: 1, pageSize: 1 })
    cloudRunnerReady.value = true
  } catch (e) {
    cloudRunnerReady.value = false
    cloudProbeError.value = (e as Error)?.message || '云端实例接口无响应'
  }
}

/** 云端只能跑模拟：实盘的券商绑定、资金与风控都在本机通道，不在云端 */
watch(
  () => form.value.target,
  (t) => {
    if (t === 'cloud' && form.value.mode === 'live') form.value.mode = 'sim'
  }
)

/** 本次会话提交的云端实例（本页列表读的是本机引擎，看不到云端，这里单独列出来可停） */
const cloudInstances = ref<Array<{ instanceId: string; strategyName: string; at: string }>>([])
const cloudStopping = ref('')

async function stopCloudInstance(instanceId: string) {
  cloudStopping.value = instanceId
  try {
    await cloudStopInstance(instanceId)
    ElMessage.success('已请求停止云端实例')
    cloudInstances.value = cloudInstances.value.filter((c) => c.instanceId !== instanceId)
  } catch (e) {
    ElMessage.error(`停止云端实例失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    cloudStopping.value = ''
  }
}

const canSubmit = computed(() => {
  if (!form.value.strategyId) return false
  if (!selectedPublished.value) return false
  if (isCrossStrategy.value) {
    const count = form.value.symbols.split(/[,，;；\s]+/).filter(Boolean).length
    if (count === 1 || count > 50) return false
  }
  if (form.value.target === 'cloud') {
    if (cloudBlockedReason.value) return false
    if (cloudStrategyId.value === null) return false
    if (!Number.isFinite(form.value.capital) || form.value.capital <= 0) return false
    return form.value.mode === 'sim'
  }
  if (form.value.mode === 'live') {
    if (liveLicenseReason.value) return false
    if (!form.value.channel) return false
    // 两个实盘通道都必须读到真实可用资金：读不到就不让点（引擎侧同样 fail-closed）
    if (liveFundsLoading.value) return false
    if (liveAvailable.value === null || liveAvailable.value <= 0) return false
    if (!liveConfirmed.value) return false
  }
  return true
})

/**
 * 启动按钮为什么不能点。
 * 弹窗内 ElMessage 会被遮罩压住，用户只会看到"按钮灰着但不知为何"，
 * 所以把原因常驻在底部按钮旁（点之前就可见）。
 */
const submitDisabledReason = computed(() => {
  if (!form.value.strategyId) {
    return strategies.value.length
      ? '先选择要运行的策略。'
      : '本机还没有策略：先到「策略开发」保存一份并完成发布，再回来启动运行。'
  }
  if (!selectedPublished.value) return '该策略还没发布：到「策略开发」发布后才能启动。'
  if (form.value.target === 'cloud') {
    if (cloudBlockedReason.value) return cloudBlockedReason.value
    if (cloudStrategyId.value === null) return '云端没有这条策略的副本 id：回「策略开发」重新转存一次。'
    if (!Number.isFinite(form.value.capital) || form.value.capital <= 0) return '云端模拟资金要大于 0。'
    return ''
  }
  if (form.value.mode === 'live') {
    if (liveLicenseReason.value) return `实盘需要有效许可：${liveLicenseReason.value}`
    if (!form.value.channel) return '选择实盘交易通道。'
    const chName = channelLabelText(form.value.channel)
    if (liveFundsLoading.value) return `正在读取${chName}可用资金…`
    if (liveFundsError.value) return `读取${chName}资金失败：${liveFundsError.value}`
    if (liveAvailable.value === null) {
      return `读不到${chName}可用资金：先在该交易端登录，再点「刷新资金」。`
    }
    if (liveAvailable.value <= 0) return `${chName}可用资金为 0，不足以实盘：先入金或刷新资金快照。`
    if (!liveConfirmed.value) return '勾选下方风险确认后才能启动实盘。'
  }
  return ''
})

const selectedChannel = computed(() =>
  channels.value.find((c) => c.code === form.value.channel)
)

function modeMeta(mode: string): { label: string; tag: 'success' | 'danger' } {
  return mode === 'live'
    ? { label: '实盘', tag: 'danger' }
    : { label: '模拟', tag: 'success' }
}

/** el-table 插槽的 row 是 DefaultRow，入口处统一收窄 */
function asRun(row: unknown): LocalRun {
  return row as LocalRun
}

function statusMeta(status: string): { label: string; tag: 'success' | 'info' | 'danger' } {
  if (status === 'running') return { label: '运行中', tag: 'success' }
  if (status === 'error') return { label: '异常', tag: 'danger' }
  return { label: '已停止', tag: 'info' }
}

/** sim 走本地账本；live 显示通道名（fqgate / guling-trader 白名单内才有值） */
function channelText(run: LocalRun): string {
  if (run.mode !== 'live') return '本地模拟盘'
  return channelLabelText(run.channel)
}

/** 金额展示：0 表示账户还没分配额度 */
function moneyText(v: number | undefined): string {
  const n = Number(v ?? 0)
  return n > 0
    // 两位小数与工作台/账户台账一致：这里曾是 maximumFractionDigits:0，同一笔 100,000
    // 在运行列表里没有小数、到工作台又变成 100,000.00。
    ? n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : '未分配'
}

async function load() {
  loading.value = true
  lastError.value = ''
  try {
    const [r, lib] = await Promise.all([
      listLocalRuns(),
      // 共享库只读：在线模式才取；单机/云端不可达时不影响本机列表
      listLibraryStrategies().catch(() => null),
    ])
    if (lib) {
      strategies.value = lib.items.filter((i) => i.origin === 'local' && i.local).map((i) => i.local as LocalStrategy)
      sharedStrategies.value = lib.items.filter((i) => i.origin === 'shared')
      sharedError.value = lib.sharedLocked
        ? '单机模式不连共享库：复制共享策略需要切到在线模式。'
        : (lib.errors.find((e) => e.startsWith('共享库')) || '')
    } else {
      // 共享库整体不可用（未登录/离线）仍保证本机策略可选
      const s = await listLocalStrategies().catch(() => ({ count: 0, items: [] as LocalStrategy[] }))
      strategies.value = s.items
      sharedStrategies.value = []
      sharedError.value = '共享策略库读取失败：在线模式下再试'
    }
    // 老运行记录可能只存 strategyId：按本机策略库换名称，缺名称时显示「策略 #id」
    const nameById = new Map(strategies.value.map((s) => [String(s.id), s.name || '']))
    runs.value = r.items.map((run) => ({
      ...run,
      strategyName: strategyDisplayName(run.strategyId, run.strategyName || nameById.get(String(run.strategyId)), '不在策略库'),
    }))
  } catch (e) {
    lastError.value = (e as Error)?.message || '读取运行实例失败'
  } finally {
    loading.value = false
  }
}

async function loadChannels() {
  try {
    const c = await listLocalRunChannels()
    channels.value = c.items
  } catch {
    // 引擎未连接时启动弹窗会再报错，这里静默（下拉为空即不可实盘）
    channels.value = []
  }
}

/**
 * 共享策略 → 本机策略：共享库只有元数据、没有可执行代码，所以只能按同族模板复现。
 * 复制出来的是本机草稿（自动回测一次），要等发布（verified）后才能出现在启动下拉里，
 * 实盘同样受这条发布闸门约束——这一步不跳过。
 */
const sharedPick = ref('')

async function onSharedPick(key: string) {
  sharedPick.value = ''
  const row = sharedStrategies.value.find((s) => s.key === key)
  if (row) await copyShared(row)
}

async function copyShared(row: LibraryStrategy) {
  const mapping = mapSharedToLocalTemplate(row)
  if (!mapping) {
    ElMessage.warning('这个策略族本机没有同族模板，复制不了（不会拿别的策略冒充）')
    return
  }
  try {
    await ElMessageBox.confirm(
      `${mapping.note}\n\n将用本机「${templateLabel(mapping.template)}」模板 + 共享库参数生成「共享复现 · ${row.name}」，并立刻回测 600519 / 500 根日线。生成后仍是草稿，发布后才能启动运行。`,
      '从共享策略库复制到本机',
      { type: 'warning', confirmButtonText: '复制到本机', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  copyingKey.value = row.key
  try {
    const resp = await generateLocalStrategy({
      name: `共享复现 · ${row.name}`,
      template: mapping.template,
      description: mapping.note,
      params: mapping.params,
      auto_backtest: true,
      backtest_market: 'USHA',
      backtest_code: '600519',
      backtest_count: 500,
    })
    if (!resp.ok) throw new Error(resp.error || '本机生成失败')
    const newId = resp.strategy?.id || ''
    if (!newId) throw new Error('策略已生成，但没有返回 id：请到「策略开发」手动发布')
    const ret = resp.backtest?.return_pct
    const retText = typeof ret === 'number' && Number.isFinite(ret) ? `${ret.toFixed(2)}%` : '未产出'

    let publishNow = false
    try {
      await ElMessageBox.confirm(
        `已生成本机草稿「共享复现 · ${row.name}」，这次回测收益 ${retText}。\n\n发布后才能启动运行（模拟 / 实盘同一道闸门）。要现在发布并选中它吗？`,
        '发布这份复现策略？',
        { type: 'warning', confirmButtonText: '发布并选中', cancelButtonText: '先留草稿' }
      )
      publishNow = true
    } catch {
      publishNow = false
    }

    if (publishNow) {
      await transitionLocalStrategy(newId, 'verified')
      ElMessage.success('已发布：现在可以直接启动运行')
    } else {
      ElMessage.info('已存为草稿：到「策略开发」点发布后就能启动')
    }
    await load()
    if (publishNow) form.value.strategyId = newId
  } catch (e) {
    ElMessage.error(`复制失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    copyingKey.value = ''
  }
}

async function loadAccounts() {
  try {
    const s = await getLocalAccounts()
    accounts.value = s.accounts ?? []
    currentSlot.value = s.current_slot
  } catch {
    // 引擎没起时账户下拉为空；启动仍可提交，只是不指定账户
    accounts.value = []
    currentSlot.value = 0
  }
}

/** 当前选中的执行账户（用于带出分配资金、提示超额） */
const selectedAccount = computed(() =>
  accounts.value.find((a) => a.slot === form.value.accountSlot) || null
)

/** 切换执行账户时把该账户的分配资金带进"金额"，用户仍可改（实盘以券商资金为准，不覆盖） */
function onAccountChange(slot: number) {
  if (form.value.mode === 'live' && form.value.channel === 'fqgate') return
  const acct = accounts.value.find((a) => a.slot === slot)
  const cap = Number(acct?.capital ?? 0)
  if (cap > 0) form.value.capital = cap
}

function accountLabel(slot: number | undefined): string {
  if (!slot) return '未指定'
  const a = accounts.value.find((x) => x.slot === slot)
  return a ? `${a.name || '账户 ' + a.slot}（slot ${slot}）` : `slot ${slot}`
}

/** 策略自带标的：假设里的 symbol 优先，其次 params.symbol / code；没有就返回空 */
function strategySymbolOf(row?: LocalStrategy | null): string {
  const params = (row?.params || {}) as Record<string, unknown>
  const assumptions = (params.assumptions as Record<string, unknown> | undefined) || {}
  const raw = assumptions.symbol ?? params.symbol ?? params.code
  return raw === undefined || raw === null ? '' : String(raw).trim()
}

/** 横截面策略的标的池：契约里已有 2 只以上就带出；否则留空走整池自动选股 */
function crossSymbolsOf(row?: LocalStrategy | null): string {
  const m = (row?.data_requirements || {}) as {
    crossSection?: boolean
    universe?: { symbols?: unknown }
  }
  if (!m.crossSection) return ''
  const symbols = Array.isArray(m.universe?.symbols)
    ? m.universe!.symbols.map((s) => String(s).trim()).filter(Boolean)
    : []
  return symbols.length >= 2 ? symbols.join(',') : ''
}

/** 留空时的口径：不是"策略自带"，而是引擎开盘自动选股 */
const symbolWillAuto = computed(() => !form.value.symbols.trim())

function onStrategyChange(id: string) {
  const row = strategies.value.find((s) => s.id === id)
  if (!row) return
  // 横截面策略不能只带出一只；池子为空就交给整池自动选股
  const cross = Boolean((row.data_requirements as { crossSection?: boolean } | undefined)?.crossSection)
  form.value.symbols = cross ? crossSymbolsOf(row) : strategySymbolOf(row)
}

/** 列表/详情里的标的文案：空标的不是"策略自带"，而是"自动选股" */
function symbolText(row: LocalRun): string {
  const joined = (row.symbols || []).join('、')
  if (joined) return joined
  return row.symbolsSource === 'auto' ? '自动选股' : '策略自带'
}

function openStart() {
  // 支持「策略监控」页带 strategyId 深链进来，预选策略（未发布的不预选，避免选了也启动不了）
  const pre = String(route.query.strategyId || '')
  const preStrategy = strategies.value.find((s) => s.id === pre)
  const preOk = preStrategy?.status === 'verified'
  if (pre && !preOk) {
    ElMessage.info('选中的策略还没发布：先到「策略开发」发布，发布后才能在运行页启动')
  }
  form.value = {
    strategyId: preOk ? pre : '',
    target: 'local',
    // 运行模式跟随顶部视图：模拟盘视图下默认模拟，实盘视图下默认实盘
    mode: tradingMode.isLive ? 'live' : 'sim',
    channel: '',
    // 优先预填策略自带标的；横截面只带出已有池，无池则留空走整池自动选股
    symbols: preOk
      ? ((preStrategy?.data_requirements as { crossSection?: boolean } | undefined)?.crossSection
        ? crossSymbolsOf(preStrategy)
        : strategySymbolOf(preStrategy))
      : '',
    capital: 100_000,
    tickInterval: 60,
    accountSlot: 0,
  }
  liveConfirmed.value = false
  liveLicenseReason.value = ''
  void refreshLiveLicense()
  // 每次打开弹窗探一次云端通道（登录态/部署可能刚变），别让上次的结论一直留着
  cloudRunnerReady.value = null
  cloudProbeError.value = ''
  void probeCloudRunner()
  if (!channels.value.length) void loadChannels()
  void loadAccounts().then(() => {
    // 默认用"当前账户"；模拟盘带出该账户分配资金，实盘则等 FQGate 资金回读后覆盖
    const acct = accounts.value.find((a) => a.slot === currentSlot.value)
    form.value.accountSlot = currentSlot.value
    if (form.value.mode !== 'live' && Number(acct?.capital ?? 0) > 0) {
      form.value.capital = Number(acct?.capital)
    }
  })
  // 实盘视图直接进来时，先把资金快照拉一次（通道还没选也能按 fqgate 默认读）
  if (form.value.mode === 'live') void loadLiveFunds('fqgate')
  dialogVisible.value = true
}

async function submitStart() {
  if (!canSubmit.value) return
  starting.value = true
  // 本地启动抢到的租约：启动失败要回滚释放，否则会在 TTL 内把策略锁死
  let pendingLease: RunLeaseView | null = null
  try {
    if (form.value.target === 'cloud') {
      // 云端 = 云端托管实例：只提交策略 id + 初始资金，行情/撮合/账本都在云端；
      // 本机不参与下单，所以这里不给 broker 绑定（云端实盘另行接通）。
      const sid = cloudStrategyId.value
      if (sid === null) throw new Error('云端策略 id 缺失：回「策略开发」重新转存一次')
      if (userStore.sessionMode === 'ONLINE') {
        // 云端启动前先看运行权归属：本机正在跑同一策略时，云端再起一个 = 两个撮合源各自记账
        const held = await getRunLeaseStatus(sid)
        if (held?.active && String(held.holderKind).toUpperCase() === 'LOCAL') {
          throw new Error(
            `该策略正在 ${holderLabel(held)} 运行中（约剩 ${held.remainSeconds} 秒租约）。` +
              '请先在本机「运行实例」里停止，或等本机退出后再启动云端实例。'
          )
        }
      }
      const res = (await cloudStartInstance({
        strategyId: sid,
        initialCapital: roundMoney(form.value.capital),
        remark: `KK 客户端云端运行 · ${selectedStrategy.value?.name || ''}`.trim()
      })) as unknown
      const body = ((res as { data?: unknown })?.data ?? res) as Record<string, unknown>
      const instanceId = String(body?.instanceId ?? body?.id ?? '')
      if (!instanceId) {
        throw new Error('云端没有返回 instanceId：实例可能未真正启动，请到网页端核对')
      }
      const name = selectedStrategy.value?.name || '策略'
      // 实例接口只回 strategyId，名字在本机记一份，后续列表/重启后仍能显示
      rememberStrategyNames([{ strategyId: sid, strategyName: name }])
      cloudInstances.value.unshift({ instanceId, strategyName: name, at: new Date().toISOString() })
      dialogVisible.value = false
      ElMessage.success(`云端实例已提交（${instanceId}）：关机也会继续跑，停止在下方「云端实例」里操作`)
      return
    }
    // 本地运行：先体检数据契约。门禁开启时缺必需能力直接拦住；
    // 门禁关闭时也让用户看到缺什么，再决定是否照旧跑。
    if (!(await preflightStrategyData(form.value.strategyId, form.value.mode))) return
    // 策略已转存云端时，先抢本机运行权。抢不到就不启动——
    // 云端 runner 可能正在跑同一策略，两处同时跑会把账本写成两套。
    if (userStore.sessionMode === 'ONLINE' && cloudStrategyId.value !== null) {
      pendingLease = await acquireRunLease(cloudStrategyId.value)
    }
    if (form.value.mode === 'live') {
      // 提交前再验一次：弹窗打开期间许可可能被换掉或到期
      const gate = await ensureLicenseFeature('live')
      if (!gate.ok) throw new Error(gate.reason || '实盘需要有效许可')
    }
    const run = await startLocalRun({
      strategyId: form.value.strategyId,
      mode: form.value.mode,
      channel: form.value.mode === 'live' ? form.value.channel : undefined,
      symbols: form.value.symbols
        .split(/[,，\s]+/)
        .map((s) => s.trim())
        .filter(Boolean),
      capital:
        form.value.mode === 'live' &&
        form.value.channel === 'fqgate' &&
        liveAvailable.value !== null
          ? roundMoney(liveAvailable.value)
          : form.value.capital,
      tickInterval: form.value.tickInterval,
      accountSlot: form.value.accountSlot || undefined,
    })
    // 本机已真正跑起来，才把租约挂到 runId 上开始 30s 续期
    if (pendingLease && cloudStrategyId.value !== null) {
      trackRunLease(run.id, cloudStrategyId.value, pendingLease)
      pendingLease = null
    }
    dialogVisible.value = false
    ElMessage.success(
      run.mode === 'live'
        ? `实盘运行已启动（${channelLabelText(run.channel)}）：每根 K 线只执行一次信号，通道未就绪时自动跳过`
        : '模拟运行已启动：成交落在本地模拟盘账本，可在「模拟盘」页查看'
    )
    // 启动成功但视图不同步会让用户"看不到刚启动的实例"，这里顺手把顶部视图切过去
    if (run.mode === 'live' && !tradingMode.isLive) {
      void tradingMode.setMode('LIVE', { localOnly: userStore.sessionMode !== 'ONLINE' })
    } else if (run.mode === 'sim' && tradingMode.isLive) {
      void tradingMode.setMode('SIM', { localOnly: userStore.sessionMode !== 'ONLINE' })
    }
    await load()
  } catch (e) {
    // 启动失败（含被租约拦截）：刚抢到的运行权必须还回去，否则会白锁策略一个 TTL
    if (pendingLease) {
      const leaseId = pendingLease.leaseId
      pendingLease = null
      void releaseRunLease(leaseId).catch(() => {})
    }
    const msg = (e as Error)?.message || '启动失败'
    ElMessage.error(msg)
  } finally {
    starting.value = false
  }
}

// --- 行操作 -------------------------------------------------------------------

const busyId = ref('')

async function onStop(run: LocalRun) {
  busyId.value = run.id
  try {
    await stopLocalRun(run.id)
    // 引擎真停下来之后才还运行权：先还再停会有"租约已放手、引擎还在撮合"的空窗
    await untrackRunLease(run.id)
    ElMessage.success('已停止')
    await load()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '停止失败')
  } finally {
    busyId.value = ''
  }
}

async function onDelete(run: LocalRun) {
  try {
    await ElMessageBox.confirm(`删除运行实例「${run.strategyName}」？事件记录一并清除。`, '删除确认', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  busyId.value = run.id
  try {
    await deleteLocalRun(run.id)
    await untrackRunLease(run.id)
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '删除失败')
  } finally {
    busyId.value = ''
  }
}

async function onTick(run: LocalRun) {
  busyId.value = run.id
  try {
    const r = await tickLocalRun(run.id)
    if (r.executed.length) {
      ElMessage.success(`本次执行 ${r.executed.length} 笔委托`)
    } else {
      const reason = r.skipped[0]?.reason
      ElMessage.info(reason ? `没有产生委托：${String(reason)}` : '本次没有产生信号')
    }
    await load()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '执行失败')
  } finally {
    busyId.value = ''
  }
}

// --- 详情抽屉 -------------------------------------------------------------------

const drawerVisible = ref(false)
const detailLoading = ref(false)
const detailRun = ref<LocalRun | null>(null)
const detailEvents = ref<LocalRunEvent[]>([])
let refreshTimer: number | undefined

function eventText(ev: LocalRunEvent): string {
  if (ev.kind === 'signal') {
    const d = safeDetail(ev.detail)
    return `${ev.side === 'buy' ? '买入' : '卖出'} ${ev.qty} 股 @ ${ev.price.toFixed(2)}（信号日 ${String(d.signalDate || '—')}）`
  }
  if (ev.kind === 'error') {
    const d = safeDetail(ev.detail)
    return String(d.reason || d.error || ev.detail || '未知错误')
  }
  const d = safeDetail(ev.detail)
  if (d.event === 'started') {
    const source = d.symbolsSource === 'strategy'
      ? ' · 标的取自策略'
      : d.symbolsSource === 'auto'
        ? ' · 自动选股'
        : ''
    return `运行启动（${modeMeta(String(d.mode)).label} · ${channelText(detailRun.value || ({} as LocalRun))}${source}）`
  }
  if (d.event === 'auto_universe') {
    return String(d.note || `自动选股完成：选中 ${(d.selected as unknown[] | undefined)?.length ?? 0} 只`)
  }
  if (d.event === 'stopped') return '运行停止'
  if (d.event === 'tick_skipped') {
    const items = Array.isArray(d.items) ? (d.items as Array<{ symbol?: string; reason?: string }>) : []
    const reason = String(items[0]?.reason || '')
    const symbol = String(items[0]?.symbol || '')
    return `本次跳过${symbol ? `（${symbol}）` : ''}：${reason || '未知原因'}`
  }
  return ev.detail || '—'
}

function safeDetail(raw: string): Record<string, unknown> {
  try {
    return JSON.parse(raw) as Record<string, unknown>
  } catch {
    return {}
  }
}

const EVENT_TAG: Record<string, 'success' | 'danger' | 'warning' | 'info'> = {
  signal: 'success',
  error: 'danger',
  order: 'warning',
  info: 'info',
}

async function openDetail(run: LocalRun) {
  drawerVisible.value = true
  detailLoading.value = true
  try {
    const d = await getLocalRunDetail(run.id)
    detailRun.value = d
    detailEvents.value = d.events
  } catch (e) {
    ElMessage.error((e as Error)?.message || '读取详情失败')
  } finally {
    detailLoading.value = false
  }
}

async function refreshDetail() {
  if (!detailRun.value || !drawerVisible.value) return
  try {
    const d = await getLocalRunDetail(detailRun.value.id)
    detailRun.value = d
    detailEvents.value = d.events
  } catch {
    /* 静默：抽屉自动刷新失败不打断阅读 */
  }
}

// --- 风控应急 ---------------------------------------------------------------
// 四个动作都直接作用于本机执行通道，前端只做二次确认；冷却与幂等由引擎侧兜底。

const emergencyBusy = ref<'' | 'stop' | 'close' | 'cancel' | 'tighten'>('')
const emergencyAudit = ref<LocalEmergencyAuditEntry[]>([])
const emergencyResult = ref<Record<string, unknown> | null>(null)
const emergencyError = ref('')

async function loadEmergencyAudit() {
  try {
    emergencyAudit.value = (await getEmergencyAudit()).log ?? []
  } catch {
    emergencyAudit.value = []
  }
}

const EMERGENCY_META = {
  stop: {
    title: '一键全停',
    text: '停止当前本机全部运行实例。已提交的委托不会自动撤回，需要撤单请单独执行「全部撤单」。',
    button: '全部停止',
  },
  close: {
    title: '一键全平',
    text: '卖出当前通道下全部持仓。取不到最新价的标的会被跳过，绝不按猜测价格下单。',
    button: '执行全平',
  },
  cancel: {
    title: '全部撤单',
    text: '撤销当前通道下全部未成交委托。已成交部分不受影响。',
    button: '执行撤单',
  },
  tighten: {
    title: '收紧风控',
    text: '把本机风控阈值收紧到保守档，减少后续新开仓。不会主动平掉已有持仓。',
    button: '收紧风控',
  },
} as const

/**
 * 应急动作要作用在「真正在跑实盘的那个通道」上：优先取运行中实盘实例的通道，
 * 没有运行中的就退回表单当前选中的实盘通道，全都没有才按 fqgate 兜底。
 * 之前这里写死 fqgate，跑 guling 实盘时点全平会打到错误的通道。
 */
const emergencyChannels = computed<string[]>(() => {
  const live = runs.value.filter((r) => r.mode === 'live' && r.status === 'running')
  const used = [...new Set(live.map((r) => r.channel).filter((c): c is string => Boolean(c)))]
  if (used.length) return used
  if (form.value.mode === 'live' && form.value.channel) return [form.value.channel]
  return ['fqgate']
})

const emergencyChannelText = computed(() => {
  const list = emergencyChannels.value.map((c) => channelLabelText(c)).join('、')
  return `通道 ${list}`
})

async function onEmergency(kind: keyof typeof EMERGENCY_META) {
  const meta = EMERGENCY_META[kind]
  const isChannelAction = kind === 'close' || kind === 'cancel'
  const confirmText = isChannelAction
    ? `${meta.text}\n\n将作用于：${emergencyChannelText.value}。`
    : meta.text
  try {
    if (kind === 'close') {
      await ElMessageBox.prompt(
        `${confirmText}\n\n如确认执行，请输入「确认」。`,
        meta.title,
        {
          type: 'warning',
          confirmButtonText: meta.button,
          cancelButtonText: '取消',
          inputPattern: /^确认$/,
          inputErrorMessage: '请输入「确认」两个字',
        }
      )
    } else {
      await ElMessageBox.confirm(confirmText, meta.title, {
        type: 'warning',
        confirmButtonText: meta.button,
        cancelButtonText: '取消',
      })
    }
  } catch {
    return
  }
  emergencyBusy.value = kind
  emergencyError.value = ''
  try {
    let result: Record<string, unknown>
    if (kind === 'stop') {
      result = await emergencyAllStop()
    } else if (kind === 'tighten') {
      result = await emergencyTighten()
    } else {
      // 多个通道同时有实盘在跑时逐个执行，结果按通道归拢，别只报最后一笔
      const byChannel: Record<string, unknown> = {}
      const errors: string[] = []
      for (const ch of emergencyChannels.value) {
        try {
          byChannel[ch] =
            kind === 'close' ? await emergencyAllClose(ch) : await emergencyCancel(ch)
          byChannel[`${ch}__ok`] = true
        } catch (e) {
          byChannel[`${ch}__error`] = (e as Error)?.message || '执行失败'
          errors.push(`${channelLabelText(ch)}：${byChannel[`${ch}__error`]}`)
        }
      }
      result = byChannel
      if (errors.length && errors.length === emergencyChannels.value.length) {
        throw new Error(errors.join('；'))
      }
      if (errors.length) emergencyError.value = errors.join('；')
    }
    emergencyResult.value = result
    ElMessage.success(`${meta.title}已执行`)
    await loadEmergencyAudit()
  } catch (e) {
    emergencyError.value = (e as Error)?.message || '执行失败'
    ElMessage.error(`${meta.title}失败：${emergencyError.value}`)
  } finally {
    emergencyBusy.value = ''
  }
}

onMounted(() => {
  if (!userStore.isOnline) {
    void load()
    void loadChannels()
    void loadAccounts()
    void loadEmergencyAudit()
  }
  refreshTimer = window.setInterval(() => {
    if (userStore.isOnline) return
    void refreshDetail()
    // 列表轻量轮询：运行中有实例时才刷，避免空转
    if (runs.value.some((r) => r.status === 'running')) void load()
  }, 15_000)
})

watch(() => userStore.isOnline, (online) => {
  if (online) return
  void load()
  void loadChannels()
  void loadAccounts()
  void loadEmergencyAudit()
})

onUnmounted(() => {
  if (refreshTimer) window.clearInterval(refreshTimer)
})
</script>

<template>
  <OnlineRunsPanel v-if="userStore.isOnline" />
  <div v-else class="runs-page">
    <div class="head">
      <div>
        <h2>
          策略运行
          <el-tag size="small" effect="plain" :type="tradingMode.isLive ? 'danger' : 'success'">
            {{ tradingMode.isLive ? '实盘视图' : '模拟盘视图' }}
          </el-tag>
          <!-- 在线模式下「账户管理」走服务端，但本页运行实例/执行账户仍读本机引擎：
               不标出来会让人以为网页端也能看到这些运行 -->
          <span
            v-if="!userStore.isStandalone"
            class="local-badge"
            title="策略运行记录与执行账户来自本机引擎，未同步到服务端；网页端看不到这些实例"
          >本机数据 · 未同步</span>
        </h2>
        <p class="sub">交易时段自动跑策略：模拟落在本机账本，实盘走本机通道。</p>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button size="small" type="primary" @click="openStart">启动运行</el-button>
      </div>
    </div>

    <el-alert v-if="lastError" type="warning" :closable="false" show-icon :title="lastError" class="note" />

    <el-alert
      v-if="liveRunning"
      type="error"
      :closable="false"
      show-icon
      class="note"
      title="实盘运行中"
      description="当前有运行实例正在使用真实资金下单；需要停止时点对应行的「停止」。"
    />

    <section class="emergency">
      <div class="emergency-head">
        <div>
          <b>紧急处置</b>
          <span class="emergency-sub">直接作用于本机执行通道；冷却与幂等由引擎侧兜底</span>
        </div>
        <span class="emergency-channel">{{ emergencyChannelText }}</span>
      </div>
      <div class="emergency-actions">
        <el-button size="small" type="danger" :loading="emergencyBusy === 'stop'" @click="onEmergency('stop')">
          一键全停
        </el-button>
        <el-button
          size="small"
          type="danger"
          plain
          :loading="emergencyBusy === 'close'"
          @click="onEmergency('close')"
        >
          一键全平
        </el-button>
        <el-button
          size="small"
          type="warning"
          plain
          :loading="emergencyBusy === 'cancel'"
          @click="onEmergency('cancel')"
        >
          全部撤单
        </el-button>
        <el-button
          size="small"
          type="warning"
          plain
          :loading="emergencyBusy === 'tighten'"
          @click="onEmergency('tighten')"
        >
          收紧风控
        </el-button>
      </div>
      <el-alert
        v-if="emergencyError"
        type="error"
        :closable="false"
        show-icon
        :title="emergencyError"
        class="note"
      />
      <pre v-if="emergencyResult" class="emergency-result">{{ JSON.stringify(emergencyResult, null, 2) }}</pre>
      <div v-if="emergencyAudit.length" class="emergency-audit">
        <span class="emergency-audit-title">最近审计</span>
        <span v-for="(e, i) in emergencyAudit.slice(0, 3)" :key="i" class="emergency-audit-row">
          {{ e.at || '—' }} · {{ e.action || '—' }}
        </span>
      </div>
    </section>

    <div class="scope-bar">
      <el-radio-group v-model="modeFilter" size="small" @change="onScopeChange">
        <el-radio-button value="sim">模拟盘</el-radio-button>
        <el-radio-button value="live">实盘</el-radio-button>
        <el-radio-button value="">全部</el-radio-button>
      </el-radio-group>
      <span class="scope-note">页签就是当前交易环境，切换会同步顶部「模拟盘 / 实盘」；「全部」只筛历史实例，不改环境</span>
    </div>

    <el-table :data="visibleRuns" size="small">
      <template #empty>
        <!-- 在线模式首次打开这一页要先按需拉起本机引擎（最长约 40s），
             之前这里直接显示「还没有运行实例」，会被读成"我的实例丢了" -->
        <StateBlock
          v-if="loading"
          type="loading"
          title="正在读取运行实例…"
          description="在线模式下本机引擎按需启动，首次打开可能需要 10–30 秒；引擎就绪后会自动加载。"
        />
        <StateBlock
          v-else-if="lastError"
          type="error"
          title="读取运行实例失败"
          :description="lastError"
          action-text="重试"
          action-type="primary"
          @action="load"
        />
        <StateBlock
          v-else
          type="empty"
          title="还没有运行实例"
          description="先在策略开发保存一份策略，再从这里启动模拟或实盘运行"
          action-text="启动运行"
          action-type="primary"
          @action="openStart"
        />
      </template>
      <el-table-column label="策略" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ row.strategyName }}</template>
      </el-table-column>
      <el-table-column label="模式" width="70">
        <template #default="{ row }">
          <el-tag size="small" :type="modeMeta(row.mode).tag" effect="plain">
            {{ modeMeta(row.mode).label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="标的" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ symbolText(row as LocalRun) }}</template>
      </el-table-column>
      <el-table-column label="执行账户" width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ accountLabel(row.accountSlot) }}</template>
      </el-table-column>
      <el-table-column label="运行额度" width="100">
        <template #default="{ row }">{{ moneyText(row.capital) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="statusMeta(row.status).tag" effect="plain">
            {{ statusMeta(row.status).label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="运行情况" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">
          <span v-if="row.status === 'error'" class="err">{{ row.lastError || '运行异常' }}</span>
          <span v-else-if="row.status === 'running'">
            <template v-if="row.phase === 'waiting_open'">
              等待开盘 {{ (row.nextOpenAt || '').slice(11, 16) || '09:30' }} ·
            </template>
            <template v-else-if="row.phase === 'trading'">盯盘中 · </template>
            已执行 {{ row.tickCount }} 次 tick<template v-if="row.lastTickAt"> · 最近 {{ row.lastTickAt.slice(11, 19) }}</template>
          </span>
          <span v-else>停止于 {{ row.stoppedAt?.slice(0, 19) || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="214" fixed="right">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button size="small" @click="openDetail(asRun(row))">详情</el-button>
            <el-button
              v-if="row.status === 'running'"
              size="small"
              type="primary"
              plain
              :loading="busyId === row.id"
              @click="onTick(asRun(row))"
            >
              手动执行
            </el-button>
            <el-button
              v-if="row.status === 'running'"
              size="small"
              type="warning"
              plain
              :loading="busyId === row.id"
              @click="onStop(asRun(row))"
            >
              停止
            </el-button>
            <el-button
              v-else
              size="small"
              type="danger"
              plain
              :loading="busyId === row.id"
              @click="onDelete(asRun(row))"
            >
              删除
            </el-button>
          </div>
        </template>
      </el-table-column>
    </el-table>

    <p class="muted">
      实盘通道只支持 KKTrade 本机交易网关；通道/账户未就绪时引擎会拒绝启动或跳过下单，
      不会伪装成交。模拟运行的成交与持仓在「模拟盘」页可见。
    </p>

    <!-- 本页列表读的是本机引擎，看不到云端实例；本次从客户端提交的云端实例单独列一块，能停 -->
    <section v-if="cloudInstances.length" class="cloud-runs">
      <header class="cr-head">
        <b>云端实例（{{ cloudInstances.length }}）</b>
        <span class="muted">本页列表只列本机实例；这里只含本次会话从客户端提交的云端实例，历史实例到网页端看。</span>
      </header>
      <ul class="cr-list">
        <li v-for="c in cloudInstances" :key="c.instanceId" class="cr-item">
          <div class="cr-main">
            <b>{{ c.strategyName }}</b>
            <span class="cr-id">实例 {{ c.instanceId }}</span>
            <span class="cr-time">提交于 {{ c.at.slice(11, 16) }}</span>
          </div>
          <el-button
            size="small"
            :loading="cloudStopping === c.instanceId"
            @click="stopCloudInstance(c.instanceId)"
          >
            停止
          </el-button>
        </li>
      </ul>
    </section>

    <!-- 启动弹窗：模式决定后续表单项；实盘必须解锁并勾选确认 -->
    <el-dialog
      v-model="dialogVisible"
      :title="
        form.target === 'cloud'
          ? '启动云端模拟运行'
          : form.mode === 'live'
            ? '启动实盘运行（真实资金）'
            : '启动模拟运行'
      "
      width="520px"
      :class="['start-dialog', { 'is-live': form.mode === 'live' && form.target === 'local' }]"
    >
      <el-form label-width="90px" label-position="left">
        <el-form-item label="策略" required>
          <el-select
            v-model="form.strategyId"
            placeholder="选择要运行的策略"
            style="width: 100%"
            no-data-text="还没有策略：先到「策略开发」保存并发布一份"
            @change="onStrategyChange"
          >
            <el-option
              v-for="s in strategies"
              :key="s.id"
              :value="s.id"
              :label="s.status === 'verified' ? `${s.name}（已发布）` : `${s.name}（未发布）`"
              :disabled="s.status !== 'verified'"
            />
          </el-select>
          <div v-if="!strategies.length" class="field-warn">
            本机还没有可运行的策略：到「策略开发」描述策略 → 发布 → 回到这里启动。
          </div>
          <div class="field-note block">
            只有「已发布」的草稿走完发布才能启动运行；未发布的策略请先到「策略开发」发布。
          </div>
          <div v-if="selectedDataNote" class="field-note block">{{ selectedDataNote }}</div>
          <StrategyDataReqEditor
            v-if="selectedStrategy"
            :strategy="selectedStrategy"
            compact
            @saved="onDataReqSaved"
          />
          <div v-if="selectedStrategy && !selectedPublished" class="field-warn">
            该策略当前是{{ selectedStrategy.status === 'draft' ? '草稿' : '未发布/已停用' }}状态，不能启动
          </div>
          <!-- 共享策略库：只读元数据，需先复制到本机（同族模板复现）才能进入上面的下拉 -->
          <div class="shared-pick">
            <div class="shared-pick-head">
              <span>共享策略库（{{ sharedStrategies.length }}）</span>
              <em>只读，复制到本机后才能启动</em>
            </div>
            <el-select
              v-model="sharedPick"
              placeholder="从共享策略库复制到本机"
              style="width: 100%"
              :loading="copyingKey !== ''"
              clearable
              :no-data-text="sharedError || '共享库没有可复制策略（单机模式不连共享库）'"
              @change="(v: string | number | boolean | undefined) => onSharedPick(String(v ?? ''))"
            >
              <el-option
                v-for="row in sharedStrategies"
                :key="row.key"
                :value="row.key"
                :label="`${row.name}（共享 · 需复制）`"
                :disabled="!mapSharedToLocalTemplate(row)"
              />
            </el-select>
            <div class="field-note block">
              共享库只存元数据没有可执行代码：复制时用本机同族模板+共享参数生成一份草稿并回测，
              是本机复现、不等于原实现；发布后才能启动。
            </div>
            <div v-if="sharedError" class="field-note block is-warn">{{ sharedError }}</div>
          </div>
        </el-form-item>
        <el-form-item label="运行位置" required>
          <el-radio-group v-model="form.target" class="mode-radio">
            <el-radio-button value="local">本机</el-radio-button>
            <el-radio-button value="cloud" :disabled="!!cloudBlockedReason">云端</el-radio-button>
          </el-radio-group>
          <div v-if="cloudBlockedReason" class="field-note block is-warn">
            {{ cloudBlockedReason }}
            <template v-if="!cloudGate.ok && cloudGate.action === 'transfer'">
              先在本页「策略开发」的「··· → 转存到云端」上传一份，再回来选云端。
            </template>
          </div>
          <div v-else class="field-note block">
            云端 = 云端托管实例：关机也会继续跑，本页列表只列本机实例，云端实例在下方单独列出。
          </div>
        </el-form-item>
        <el-form-item label="运行模式" required>
          <el-radio-group v-model="form.mode" class="mode-radio">
            <el-radio-button value="sim">模拟盘</el-radio-button>
            <el-radio-button value="live" :disabled="form.target === 'cloud'">实盘 · 真实资金</el-radio-button>
          </el-radio-group>
          <div v-if="form.target === 'cloud'" class="field-note block">
            云端只跑模拟（虚拟资金）：实盘的券商绑定、资金与风控都在本机通道，云端实盘托管尚未接通。
          </div>
          <div v-else class="field-note block">
            默认跟随顶部视图；这里改选另一种也可以启动，实盘仍需勾选下方风险确认，启动成功后顶部视图会自动同步过去。
          </div>
        </el-form-item>

        <el-form-item v-if="form.target === 'local'" label="执行账户" required>
          <div class="account-field">
            <el-select
              v-model="form.accountSlot"
              placeholder="选择用哪个账户跑这个策略"
              style="width: 100%"
              no-data-text="还没有账户：先到「账户管理」添加"
              @change="onAccountChange"
            >
              <el-option
                v-for="a in accounts"
                :key="a.slot"
                :value="a.slot"
                :label="`${a.name || '账户 ' + a.slot}（slot ${a.slot}${a.broker ? ' · ' + a.broker : ''}）`"
                :disabled="!a.enabled"
              >
                <span>{{ a.name || '账户 ' + a.slot }}</span>
                <span class="opt-side">
                  slot {{ a.slot }} · {{ a.enabled ? '分配额度 ' + moneyText(a.capital) : '已停用' }}
                </span>
              </el-option>
            </el-select>
            <!-- 在线模式下账户管理走服务端，这里的下拉仍取自本机引擎：放标签里会挤坏表单，放在控件右侧 -->
            <span
              v-if="!userStore.isStandalone"
              class="local-badge"
              title="下拉里的账户是本机引擎的账户，与服务端「账户管理」不是同一套"
            >本机账户</span>
          </div>
          <div class="field-note block">
            账户会记在运行实例上（谁跑的、跑在哪个 slot），账户停用时引擎拒绝启动；
            <template v-if="form.mode === 'live'">
              实盘资金与下单额度以{{ channelLabelText(form.channel) }}回读的可用资金为准，这里的「分配资金」只是本机台账额度。
            </template>
            <template v-else>去「账户管理」可改账户分配额度。</template>
          </div>
        </el-form-item>
        <!-- 实盘不再单列「运行额度」：额度就是通道可用资金，同一数字不该出现两处。
             模拟模式仍需手填额度，这里只保留模拟分支。 -->
        <el-form-item v-if="form.mode !== 'live' && form.target === 'local'" label="账户额度">
          <el-input-number v-model="form.capital" :min="0" :step="1000" controls-position="right" />
          <span class="field-note">选账户时自动带出该账户的分配额度，可按本次运行调整（模拟本金按你填的算，不再自动抬到 1 万）</span>
          <div v-if="selectedAccount && form.capital > Number(selectedAccount.capital ?? 0) && Number(selectedAccount.capital ?? 0) > 0" class="field-warn">
            本次运行额度 {{ form.capital.toLocaleString('zh-CN') }} 超过该账户分配额度
            {{ Number(selectedAccount.capital).toLocaleString('zh-CN') }}，请确认是否要手动放宽
          </div>
        </el-form-item>

        <el-form-item v-if="form.target === 'cloud'" label="云端模拟资金" required>
          <el-input-number v-model="form.capital" :min="1000" :step="1000" controls-position="right" />
          <div class="field-note block">
            云端实例自己的初始模拟资金，独立于本机账户额度；实盘资金不在这里动。
          </div>
        </el-form-item>

        <!-- 标签不再拼通道名：通道已经在卡片头部的账户名/登录标签里，拼进来会挤成三行 -->
        <el-form-item v-if="form.mode === 'live'" label="实盘资金">
          <div class="live-funds">
            <div class="lf-head">
              <span class="lf-name">
                {{ liveFunds?.account?.accountName || `${channelLabelText(form.channel)} 账户（未读取）` }}
              </span>
              <span class="lf-tag" :class="{ off: liveFunds?.account?.loggedIn !== true }">
                {{ liveFunds?.account?.loggedIn === true ? `${channelLabelText(form.channel)} 已登录` : `${channelLabelText(form.channel)} 未登录` }}
              </span>
              <el-button size="small" :loading="liveFundsLoading" @click="loadLiveFunds(form.channel || 'fqgate')">
                刷新资金
              </el-button>
            </div>
            <div class="lf-grid">
              <div class="lf-cell">
                <label>可用资金</label>
                <b>{{ liveFundsText(liveAvailable) }}</b>
              </div>
              <div class="lf-cell">
                <label>总资产</label>
                <b>{{ liveFundsText(liveFunds?.account?.totalAsset) }}</b>
              </div>
              <div class="lf-cell">
                <label>持仓市值</label>
                <b>{{ liveFundsText(liveFunds?.account?.marketValue) }}</b>
              </div>
            </div>
            <div v-if="liveFundsError" class="lf-warn">{{ liveFundsError }}</div>
            <div v-else-if="liveFunds?.account?.partial" class="lf-warn">
              部分字段券商未提供（{{ (liveFunds?.account?.missingFields || []).join('、') || '见 warnings' }}）
            </div>
            <div class="lf-note">
              本次运行额度已按该可用资金自动填入（只读；要改额度请在该端出入金后点「刷新资金」）。
              实盘下单额度以{{ channelLabelText(form.channel) }} 可用资金为准（{{ liveFundsAt ? '快照 ' + liveFundsAt.slice(0, 19).replace('T', ' ') : '尚未同步' }}），
              启动时引擎会再回读一次核验。
            </div>
          </div>
        </el-form-item>

        <template v-if="form.mode === 'live'">
          <el-form-item label="交易通道" required>
            <el-select
              v-model="form.channel"
              placeholder="选择实盘通道"
              style="width: 100%"
              no-data-text="引擎未连接，无法探测通道"
            >
              <el-option
                v-for="c in channels"
                :key="c.code"
                :value="c.code"
                :label="c.label"
                :disabled="!c.ready"
              >
                <span>{{ c.label }}</span>
                <span class="opt-side">
                  {{ c.ready ? '已就绪' : `未就绪：${c.blockReason}` }}
                </span>
              </el-option>
            </el-select>
            <div v-if="form.channel && !selectedChannel?.ready" class="field-warn">
              该通道当前不可用：{{ selectedChannel?.blockReason }}
            </div>
          </el-form-item>
        </template>

        <el-form-item label="标的">
          <el-input
            v-model="form.symbols"
            :placeholder="isCrossStrategy ? '留空 = 自动整池（成交额前 50）；也可填 2-50 只，逗号分隔' : (symbolWillAuto ? '留空 = 自动选股（全A成交额前 50）；也可填 6 位代码' : '多个标的用逗号分隔')"
          />
          <div class="field-note block">
            <template v-if="isCrossStrategy">
              横截面策略：整个标的池一起交给策略，留空时自动取全 A 成交额前 50 只作为池子（不再用单标的买入信号预筛）；至少 2 只，单次最多 50 只，资金按标的等分。
            </template>
            <template v-else-if="symbolWillAuto">
              留空即自动选股：每日开盘扫描全 A 成交额前 50，用本策略的买入信号筛出标的（最多 50 只，资金等权）；启动后第一轮 tick 就会扫描一次。
            </template>
            <template v-else>
              已带出策略自带标的，可改；运行额度按标的均分后 ×95% 计算股数（整百）。
            </template>
          </div>
          <div
            v-if="isCrossStrategy && form.symbols.trim() && (form.symbols.split(/[,，;；\s]+/).filter(Boolean).length < 2 || form.symbols.split(/[,，;；\s]+/).filter(Boolean).length > 50)"
            class="field-warn"
          >
            横截面策略至少填 2 只、最多 50 只；留空则自动取成交额前 50 只作为整池。
          </div>
        </el-form-item>

        <el-collapse v-model="advancedOpen" class="advanced">
          <el-collapse-item title="高级设置（执行间隔）" name="advanced">
            <el-form-item label="执行间隔">
              <el-input-number v-model="form.tickInterval" :min="15" :max="3600" :step="15" controls-position="right" />
              <span class="field-note">秒；仅交易时段内执行</span>
            </el-form-item>
            <el-form-item v-if="form.mode === 'live'" label="下单口径">
              <span class="field-note inline">
                运行额度按标的均分后 ×95% 计算股数（整百）；模拟运行按「模拟盘」账本结算，运行额度只做记录
              </span>
            </el-form-item>
          </el-collapse-item>
        </el-collapse>
      </el-form>

      <el-alert
        v-if="form.mode === 'sim'"
        type="info"
        :closable="false"
        show-icon
        class="confirm-card"
        title="模拟运行说明"
        description="成交与持仓记在本地模拟盘账本（T+1 口径），不触碰券商通道；行情不可用时该次 tick 跳过。"
      />
      <template v-else>
        <el-alert
          type="error"
          :closable="false"
          show-icon
          class="confirm-card"
          title="实盘运行说明"
          description="真实资金下单：通道未就绪时拒绝启动与下单；卖出按本运行实例的成交持仓计算；随时可停止。"
        />
        <el-checkbox v-model="liveConfirmed">
          我已确认通道、标的与资金无误，愿意承担实盘风险
        </el-checkbox>
      </template>

      <template #footer>
        <div class="dialog-footer">
          <span v-if="submitDisabledReason" class="submit-reason">{{ submitDisabledReason }}</span>
          <el-button @click="dialogVisible = false">取消</el-button>
          <el-button
            :type="form.mode === 'live' && form.target === 'local' ? 'danger' : 'primary'"
            :loading="starting"
            :disabled="!canSubmit"
            @click="submitStart"
          >
            {{
              form.target === 'cloud'
                ? '确认启动云端实例'
                : form.mode === 'live'
                  ? '确认启动实盘'
                  : '启动模拟'
            }}
          </el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 详情抽屉：运行参数 + 事件时间线（15s 自动刷新） -->
    <el-drawer v-model="drawerVisible" title="运行详情" size="460px">
      <div v-if="detailRun" class="detail">
        <div class="detail-grid">
          <div><span>策略</span><b>{{ detailRun.strategyName }}</b></div>
          <div><span>模式</span><b>{{ modeMeta(detailRun.mode).label }}</b></div>
          <div><span>通道</span><b>{{ channelText(detailRun) }}</b></div>
          <div><span>执行账户</span><b>{{ accountLabel(detailRun.accountSlot) }}</b></div>
          <div><span>运行额度</span><b>{{ moneyText(detailRun.capital) }}</b></div>
          <div><span>标的</span><b>{{ symbolText(detailRun) }}</b></div>
          <div>
            <span>状态</span>
            <b>
              {{ statusMeta(detailRun.status).label }}
              <template v-if="detailRun.status === 'running' && detailRun.phase === 'waiting_open'">
                · 等待开盘 {{ (detailRun.nextOpenAt || '').slice(11, 16) || '09:30' }}
              </template>
              <template v-else-if="detailRun.status === 'running' && detailRun.phase === 'trading'">
                · 盯盘中
              </template>
            </b>
          </div>
          <div><span>tick 次数</span><b>{{ detailRun.tickCount }}</b></div>
          <div><span>启动时间</span><b>{{ detailRun.createdAt?.slice(0, 19) || '—' }}</b></div>
          <div>
            <span>本 run 持仓</span>
            <b>
              {{ Object.entries(detailRun.positions || {}).map(([k, v]) => `${k}×${v}`).join('、') || '无' }}
            </b>
          </div>
        </div>
        <el-alert
          v-if="detailRun.lastError"
          type="warning"
          :closable="false"
          show-icon
          class="confirm-card"
          :title="detailRun.lastError"
        />
        <h4>事件记录（最近 {{ detailEvents.length }} 条）</h4>
        <div v-if="detailLoading" class="muted">加载中…</div>
        <el-timeline v-else-if="detailEvents.length">
          <el-timeline-item
            v-for="ev in detailEvents"
            :key="ev.id"
            :type="EVENT_TAG[ev.kind] || 'info'"
            :timestamp="ev.ts?.slice(0, 19)"
          >
            <div class="ev-line">
              <el-tag v-if="ev.symbol" size="small" effect="plain">{{ ev.symbol }}</el-tag>
              <span>{{ eventText(ev) }}</span>
            </div>
          </el-timeline-item>
        </el-timeline>
        <StateBlock
          v-else
          type="empty"
          size="small"
          title="还没有事件"
          description="交易时段内产生信号后会在这里记录；也可以点列表里的「手动执行」验证链路"
        />
      </div>
    </el-drawer>
  </div>
</template>

<style scoped lang="scss">
.runs-page {
  padding: 18px;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;

  h2 {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 0 4px;
    font-size: var(--kk-font-size-xl);
  }

  .sub {
    margin: 0;
    color: var(--el-text-color-secondary);
    font-size: var(--kk-font-size-sm);
  }
}

.scope-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

/* 环境页签的选中态要明显：金底深字 + 加粗，避免和未选中只差一点点底色 */
.scope-bar :deep(.el-radio-button.is-active .el-radio-button__inner) {
  background: var(--kk-brand);
  border-color: var(--kk-brand);
  color: var(--kk-text-on-primary);
  font-weight: 700;
  box-shadow: none;
}

.scope-note {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}

.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.note {
  margin-bottom: 10px;
}

.muted {
  margin-top: 10px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}

.err {
  color: var(--el-color-danger);
}

/* 云端实例块：轻卡片，与主表区分但不抢视线 */
.cloud-runs {
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card);
}

.cr-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: baseline;
  margin-bottom: 8px;

  b {
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }

  .muted {
    margin-top: 0;
    flex: 1 1 220px;
  }
}

.cr-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.cr-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border-radius: var(--kk-radius-control);
  background: var(--kk-bg-card-hover);
}

.cr-main {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: baseline;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);

  b {
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }
}

.cr-id,
.cr-time {
  font-variant-numeric: tabular-nums;
}


.opt-side {
  float: right;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}

/* 本机数据标识：与「渠道管理」页的未同步提示同色系（琥珀告警），不抢主体内容 */
.local-badge {
  flex-shrink: 0;
  padding: 0 6px;
  border-radius: var(--kk-radius-xs);
  border: 1px solid var(--kk-a-brand-400);
  background: var(--kk-a-brand-100);
  color: var(--kk-brand);
  font-size: var(--kk-font-size-xs);
  font-weight: 400;
  line-height: 18px;
  white-space: nowrap;
  cursor: help;
}

.account-field {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;

  :deep(.el-select) {
    flex: 1;
    min-width: 0;
  }
}

.field-warn {
  width: 100%;
  margin-top: 4px;
  color: var(--el-color-warning);
  font-size: var(--kk-font-size-sm);
}

.field-note {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);

  &.block {
    display: block;
    width: 100%;
    margin: 4px 0 0;
    line-height: 1.5;
  }

  &.is-warn {
    color: var(--el-color-warning);
  }
}

/* 共享策略库入口：放在策略下拉下面，说明"只读/需复制" */
.shared-pick {
  width: 100%;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border);

  .shared-pick-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: 6px;
    font-size: var(--kk-font-size-sm);
    color: var(--el-text-color-regular);

    em {
      font-style: normal;
      color: var(--el-text-color-secondary);
    }
  }
}

/* 实盘资金卡：券商账户名 + 可用资金/总资产/持仓市值 + 同步时间 */
.live-funds {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.lf-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;

  .lf-name {
    font-size: var(--kk-font-size-body);
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  .lf-tag {
    padding: 0 6px;
    border: 1px solid var(--kk-a-brand-340);
    border-radius: var(--kk-radius-xs);
    color: var(--kk-brand);
    font-size: var(--kk-font-size-xs);
    line-height: 18px;

    &.off {
      border-color: var(--kk-border);
      color: var(--kk-text-muted);
    }
  }
}

.lf-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
}

.lf-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 110px;

  label {
    font-size: var(--kk-font-size-dense-sm);
    color: var(--kk-text-muted);
  }

  b {
    font-size: var(--kk-font-size-md);
    font-weight: 600;
    color: var(--kk-text-primary);
    font-family: var(--kk-font-family-numeric);
  }
}

.lf-warn {
  margin-top: 8px;
  color: var(--el-color-warning);
  font-size: var(--kk-font-size-sm);
}

.lf-note {
  margin-top: 8px;
  font-size: var(--kk-font-size-dense-sm);
  line-height: 1.5;
  color: var(--kk-text-muted);
}

/* 实盘额度：只读展示券商可用资金 */
.live-capital {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;

  b {
    font-size: var(--kk-font-size-md);
    font-weight: 600;
    color: var(--kk-text-primary);
    font-family: var(--kk-font-family-numeric);
  }
}

.mode-radio {
  :deep(.el-radio-button__inner) {
    padding: 8px 18px;
  }
}

.lock-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 16px;
  padding: 10px 12px;
  border: 1px solid var(--el-color-danger-light-5);
  border-radius: var(--kk-radius-control);
  background: var(--el-color-danger-light-9);

  b {
    color: var(--el-color-danger);
    font-size: var(--kk-font-size-body);
  }

  p {
    margin: 4px 0 0;
    color: var(--el-text-color-secondary);
    font-size: var(--kk-font-size-sm);
  }
}

.advanced {
  margin-bottom: 10px;

  :deep(.el-collapse-item__header) {
    font-size: var(--kk-font-size-sm);
    color: var(--el-text-color-secondary);
  }
}

:global(.start-dialog.is-live) {
  border-top: 3px solid var(--el-color-danger);

  .el-dialog__title {
    color: var(--el-color-danger);
    font-weight: 600;
  }
}

/* 启动弹窗字段较多（策略 / 模式 / 账户 / 金额 / 通道 / 标的 / 实盘说明），
   小窗口下默认会被挤出屏幕：把内容区改成可滚动区，底部风险确认与「启动」始终可见。 */
:global(.start-dialog .el-dialog__body) {
  max-height: calc(100vh - 250px);
  overflow-y: auto;
}

.confirm-card {
  margin: 10px 0 4px;
}

/* 底部「为什么不能启动」：左对齐常驻，按钮保持右侧 */
.dialog-footer {
  display: flex;
  align-items: center;
  gap: 8px;
}

.submit-reason {
  margin-right: auto;
  text-align: left;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  color: var(--el-color-warning);
}

.detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 16px;
  margin-bottom: 14px;

  div {
    display: flex;
    flex-direction: column;

    span {
      color: var(--el-text-color-secondary);
      font-size: var(--kk-font-size-sm);
    }

    b {
      font-size: var(--kk-font-size-body);
      word-break: break-all;
    }
  }
}

h4 {
  margin: 16px 0 8px;
  font-size: var(--kk-font-size-body);
}

.ev-line {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
}

.emergency {
  margin: 0 0 12px;
  padding: 10px 12px;
  border: 1px solid var(--el-color-danger-light-5);
  border-radius: var(--kk-radius-control);
  background: var(--el-color-danger-light-9);
}

.emergency-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;

  b {
    color: var(--el-color-danger);
    font-size: var(--kk-font-size-body);
  }
}

.emergency-sub {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-xs);
}

.emergency-channel {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-xs);
  font-family: var(--kk-font-mono);
}

.emergency-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.emergency-result {
  margin: 8px 0 0;
  padding: 8px;
  max-height: 140px;
  overflow: auto;
  border-radius: var(--kk-radius-xs);
  background: var(--el-fill-color-blank);
  font-size: var(--kk-font-size-xs);
  color: var(--el-text-color-regular);
}

.emergency-audit {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--el-text-color-secondary);
}

.emergency-audit-title {
  font-weight: 600;
}
</style>

