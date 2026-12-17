<script setup lang="ts">
// 个人端「设置」：只放用户真正需要配置的项（模式/账号、AI 模型、本机环境、外观），
// 服务端渠道、接入令牌、MCP 等低频能力收进「高级设置」，默认折叠，避免首屏噪音。
import { ref, computed, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Setting, Tools, Star, VideoPlay } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useAppStore } from '@/stores/app'
import { useSettingsStore } from '@/stores/settings'
import { useAgentModelStore } from '@/stores/agent'
import { useChatStore } from '@/stores/chat'
import { getAiChannels, testAiChannel } from '@/api/modules/ai'
import {
  listAgentTokens,
  createAgentToken,
  revokeAgentToken,
  rotateAgentToken,
  type AgentTokenRow,
  type CreatedAgentToken
} from '@/api/modules/agent-token'
import { unwrapApi } from '@/utils/api-response'
import { SPONSOR_CARDS } from '@/constants/sponsor'
import { syncMcpMode, mcpClient } from '@/agent/runtime'
import { hasRealLogin } from '@/agent/auth-bridge'
import { advancedSectionHint, describeCloudLoadError, mcpFailureHint, mcpSuccessLabel, type CloudLoadError } from '@/utils/settings-advanced'
import { getBaseURL } from '@/api/base'
import { getLocalHealth, getLocalTrust, getPythonChoice, purgeAllLocalData, type LocalHealth, type PythonChoiceInfo } from '@/api/modules/local'
import { startMarketApp } from '@/api/modules/market-app'
import { requestWizardOpen } from '@/composables/useFirstRunWizard'
import {
  checkForwardAdjust,
  getDataCalendar,
  getDataCapabilities,
  getDataQuality,
  getDataStore,
  getMarketBreadth,
  getMarketTurnover,
  deriveLocalData,
  probeDataCapabilities,
  syncDataStore,
  type CapabilityItem,
  type DataCalendarResponse,
  type DataCapabilitiesResponse,
  type DataQualityEvent,
  type DataQualityResponse,
  type DataStoreResponse,
  type AdjustCheckResponse,
  type MarketBreadthResponse,
  type MarketTurnoverResponse
} from '@/api/modules/data-capability'
import { adjustCaveat, adjustHeadline, jumpText } from '@/utils/adjust-check'
import { calendarSourceLabel, calendarSyncOutcome } from '@/utils/calendar-source'
import {
  breadthHeadline,
  breadthSegments,
  limitHeadline,
  marketCaveat,
  turnoverLine
} from '@/utils/market-breadth'
import { invoke, isTauri } from '@/composables/useTauri'
import { engineContractState } from '@/utils/engine-contract'
import { marketStatusText } from '@/utils/personal-workbench'
import AiModelDialog from '@/components/ai-gen/AiModelDialog.vue'
import GuestDataAdoptDialog from '@/components/business/GuestDataAdoptDialog.vue'
import { useGuestDataAdopt } from '@/composables/useGuestDataAdopt'
import { useCapabilitySummary } from '@/composables/useCapabilitySummary'
import { adoptEntryDesc, adoptProbeFeedback } from '@/utils/standalone-adopt'
import { deliveryBadge, deliveryText } from '@/utils/runtime-modes'
import MemoryPanel from '@/views/agent/components/MemoryPanel.vue'
import EnvironmentSetupDialog from '@/components/business/EnvironmentSetupDialog.vue'
import DataImportDialog from '@/components/business/DataImportDialog.vue'
import { DATA_CAPABILITY_HELP } from '@/constants/data-capability-help'
import {
  CAP_ACTION_LABELS,
  capDetailText,
  resolveCapAction,
  type CapActionKey
} from '@/utils/capability-action'
import ClearLocalDataDialog from '@/components/business/ClearLocalDataDialog.vue'
import { clearLocalPersistedData } from '@/utils/clear-local-data'

interface ChannelVO {
  channelId?: string
  channelName?: string
  providerCode?: string
  model?: string
  healthStatus?: string
  hasApiKey?: boolean
  apiKeyMasked?: string
  scenes?: string[]
  lastTest?: { testedAt?: string; message?: string; ok?: boolean }
}

const router = useRouter()
const route = useRoute()
const user = useUserStore()
const app = useAppStore()
const settingsStore = useSettingsStore()
const models = useAgentModelStore()
const chat = useChatStore()
// 工作台/策略卡共用同一份能力摘要：这里刷新/探测后让它们的 60 秒缓存失效
const { invalidate: invalidateCapabilityCache } = useCapabilitySummary()

const modelDialogRef = ref<{ open: () => void } | null>(null)

function openModelDialog() {
  modelDialogRef.value?.open()
}

// 单机模式数据：登录后弹过一次「稍后」就再不出现的那个弹窗，这里给常驻入口
const {
  open: adoptOpen,
  preview: adoptPreview,
  checking: adoptChecking,
  probeGuestData,
  dismissGuestAdopt,
  finishGuestAdopt
} = useGuestDataAdopt()

async function openStandaloneAdopt() {
  const result = await probeGuestData()
  const fb = adoptProbeFeedback(result)
  if (fb) ElMessage({ type: fb.type, message: fb.text, duration: 4000 })
}

function onAdoptDismissed() {
  // 设置页是手动入口，不写「以后不再提示」的标记；只是关掉这次的窗
  dismissGuestAdopt()
}

// 本机运行环境（Python / 依赖 / 引擎）
const envSetupOpen = ref(false)
function openEnvSetup() {
  envSetupOpen.value = true
}
/** 主动重开首次启动向导：触发 App 里的向导组件重新弹出（不改完成记录，避免下次启动又强制弹） */
function reopenWizard() {
  requestWizardOpen()
}
function onEnvOpenChange(open: boolean) {
  envSetupOpen.value = open
  // 环境安装/修复会改 Python、依赖与引擎状态，关闭对话框后重新检测一次
  if (!open) void loadRuntime()
}

const health = ref<LocalHealth | null>(null)
const choice = ref<PythonChoiceInfo | null>(null)
const runtimeLoading = ref(false)
const runtimeError = ref('')
/** 健康端点失败、但轻量数据接口能通：引擎活着，只是 /api/health 这次没回来 */
const healthReachable = ref(false)
/** 是否桌面客户端：网页端拿不到 Tauri 命令，Python/venv 探测永远不会有结果 */
const desktopShell = isTauri()

async function loadRuntime() {
  runtimeLoading.value = true
  // P1（2026-11-25 真机）：getPythonChoice 要探解释器与 venv，实测能把整轮检测拖到
  // 40–60 秒。之前两个 invoke 用 Promise.allSettled 一起等，健康结果早就到了，
  // 页面却一直按「health 为 null」渲染成红色的「未连接 / 本机引擎未响应 /
  // 工作台数据不可用」。现在健康先行出结果，Python 信息异步补上。
  const [h] = await Promise.allSettled([getLocalHealth()])
  if (h.status === 'fulfilled') {
    health.value = h.value
    healthReachable.value = true
    runtimeError.value = ''
  } else {
    health.value = null
    // 健康端点失败一次不代表引擎死了：用 /api/trust 这条轻量读二次确认，
    // 只要它通就是「健康检查超时」，不能报成「引擎未响应」。
    const ping = await Promise.allSettled([getLocalTrust()])
    healthReachable.value = ping[0].status === 'fulfilled'
    runtimeError.value = h.reason instanceof Error ? h.reason.message : '本机引擎未响应'
  }
  runtimeLoading.value = false
  void loadPythonChoice()
}

/** Python / venv 信息单独拉：慢，但不该拖住健康状态 */
async function loadPythonChoice() {
  const [c] = await Promise.allSettled([getPythonChoice()])
  choice.value = c.status === 'fulfilled' ? c.value : null
}

/** 在线模式本机引擎按需启动：没响应不是故障，别在这一页判成红色「未连接」 */
const engineIdle = computed(() => user.isOnline && !health.value && !runtimeLoading.value)

/** 引擎能力契约对照：旧运行时包（缺二期冲突拦截）要在这里显式提示，见 D-03 */
const contract = computed(() => engineContractState(health.value))

const runtimeTone = computed(() => {
  if (!health.value) {
    // 检测还没出结论时不能先给红：这一栏之前就是这么误报成「未连接」的
    if (runtimeLoading.value) return 'muted'
    if (engineIdle.value) return 'muted'
    return healthReachable.value ? 'warn' : 'error'
  }
  // 引擎能应答但能力落后：这不是「就绪」，必须给 warn 让用户去更新
  if (contract.value.stale) return 'warn'
  // 引擎应答了、但 Python/依赖还没探测回来：这一栏还不能盖章「就绪」
  if (!choice.value) {
    // D-05：网页端没有 Tauri 命令，getPythonChoice 永远返回 null。
    // 桌面端是「还在探测」，网页端是「探测不了」，不能都停在「检测中…」。
    if (!desktopShell) return health.value.ok ? 'ok' : 'warn'
    return 'muted'
  }
  return health.value.ok && choice.value.venv_ready !== false ? 'ok' : 'warn'
})
const runtimeLabel = computed(() => {
  if (!health.value) {
    if (runtimeLoading.value) return '检测中…'
    if (runtimeTone.value === 'muted') return '按需启动'
    return healthReachable.value ? '健康检查超时' : '未连接'
  }
  if (contract.value.stale) return contract.value.label
  if (!choice.value && desktopShell) return '检测中…'
  if (runtimeTone.value === 'muted') return '检测中…'
  return runtimeTone.value === 'ok' ? '就绪' : '待处理'
})
const runtimeDetail = computed(() => {
  if (!health.value) {
    if (runtimeLoading.value) return '正在检测本机运行环境…'
    if (engineIdle.value) {
      return '在线模式下本机引擎不常驻：打开策略运行、回测等本机功能时自动拉起'
    }
    // 健康端点没回来、但轻量接口通：说明引擎在跑，别写「未响应」
    return healthReachable.value
      ? '引擎在响应（本机数据接口可用），健康检查这次没返回，稍后会自动重试'
      : runtimeError.value || '本机引擎未响应'
  }
  // 能力落后优先说：这比「Python 检测到哪一步」重要，用户要先更新再谈别的
  if (contract.value.stale) return contract.value.detail
  // Python 信息是异步补的：还没回来时只说「在查什么」，不提前报「依赖待安装」，
  // 也不能让左边写着「就绪」、右边写着「正在检测」（2026-11-28 走查发现的矛盾文案）
  if (!choice.value) {
    if (desktopShell) return '引擎已响应 · 正在检测 Python 与依赖…'
    // 网页端没有 Tauri 命令，探测拿不到结果：把限制说清，别让人等「检测中」
    return '网页端读不到 Python / venv 信息，请用桌面客户端查看本机运行环境'
  }
  const py = choice.value.current_version || 'Python 未检测'
  const deps = choice.value.venv_ready ? '依赖已就绪' : '依赖待安装'
  return `${py} · ${deps}`
})
const market = computed(() =>
  marketStatusText(
    health.value,
    runtimeError.value,
    !health.value && runtimeLoading.value,
    engineIdle.value,
    healthReachable.value
  ))

/** 一键启动行情软件：拉起 KKDate，然后最多等 40 秒看 8787 是否就绪 */
const marketStarting = ref(false)
const MARKET_WAIT_MS = 40_000

async function startMarket() {
  if (marketStarting.value) return
  marketStarting.value = true
  try {
    const res = await startMarketApp()
    if (res.alreadyRunning) {
      ElMessage.success(res.detail)
      await loadRuntime()
      return
    }
    if (!res.started) {
      // 没找到安装目录 / 网页端：如实说原因，不给"已在启动"的假象
      ElMessage.warning(res.detail)
      return
    }
    ElMessage.success(res.detail)
    const deadline = Date.now() + MARKET_WAIT_MS
    let ready = false
    while (Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 3000))
      await loadRuntime()
      if (health.value?.kkdate?.online) {
        ready = true
        break
      }
    }
    if (ready) {
      ElMessage.success('行情网关已就绪，可以跑行情/回测了')
      void loadDataCaps(true)
    } else {
      // 行情软件起来了但网关没响应：常见是第一轮数据源加载慢，别谎报成功
      ElMessage.warning('行情软件已拉起，但 8787 还没响应：稍等再点一次「重新检测」，或看行情软件自己的日志')
    }
  } finally {
    marketStarting.value = false
  }
}

// ── 数据能力（P0）：本机到底有哪些行情数据 ───────────────────
// 引擎启动时会后台探一遍；首屏可能还没探完，这里最多再补轮询 3 次（只读，不打网关），
// 避免用户一进设置页看到「0 项可用」就以为坏了。
const dataCaps = ref<DataCapabilitiesResponse | null>(null)
const dataCapsLoading = ref(false)
const dataCapsProbing = ref(false)
const dataCapsError = ref('')
let dataCapsTimer: ReturnType<typeof setTimeout> | null = null

async function loadDataCaps(refresh = false, retries = 0) {
  if (dataCapsTimer) {
    clearTimeout(dataCapsTimer)
    dataCapsTimer = null
  }
  dataCapsLoading.value = true
  dataCapsError.value = ''
  try {
    dataCaps.value = await getDataCapabilities(refresh)
    // 页面自己拿到了新矩阵，工作台 chip 的缓存同步失效（不额外多发一次请求）
    invalidateCapabilityCache()
    // 只在「还没探测」时补轮询；已有结论就别反复读
    const pending = !dataCaps.value.lastProbe && dataCaps.value.summary.ok === 0
    if (!refresh && retries > 0 && pending) {
      dataCapsTimer = setTimeout(() => void loadDataCaps(false, retries - 1), 2500)
    }
  } catch (e) {
    dataCapsError.value = (e as Error)?.message || '读取数据能力失败'
  } finally {
    dataCapsLoading.value = false
  }
}

async function reprobeDataCaps() {
  dataCapsProbing.value = true
  try {
    const res = await probeDataCapabilities()
    if (dataCaps.value) {
      dataCaps.value = {
        ...dataCaps.value,
        generatedAt: res.generatedAt,
        summary: res.summary,
        capabilities: res.capabilities,
        providers: res.providers,
        lastProbe: res.run,
        probeError: ''
      }
    } else {
      await loadDataCaps()
    }
    invalidateCapabilityCache()
    ElMessage.success(`探测完成：${res.run.ok}/${res.run.total} 项通过`)
  } catch (e) {
    ElMessage.error(`探测失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    dataCapsProbing.value = false
  }
}

function capTone(status: string): 'ok' | 'warn' | 'error' | 'muted' {
  if (status === 'ok') return 'ok'
  if (status === 'degraded') return 'warn'
  if (status === 'unknown' || status === 'planned' || status === 'unconfigured') return 'muted'
  return 'error'
}

function capSource(cap: CapabilityItem): string {
  if (cap.planned) return '未接入'
  const cell = cap.providers.find((p) => p.status === cap.status) || cap.providers[0]
  if (!cell) return '无来源'
  if (cell.status === 'planned') return `${cell.label}（规划中）`
  // 右侧已经有独立的状态徽标（cap.statusLabel），这里再拼一遍会显示成
  // 「kkdate 本机行情网关 · 异常异常」；只有来源自身状态和能力状态不一致时
  // 才需要补一句说明。
  if (cell.statusLabel === cap.statusLabel) return cell.label
  return `${cell.label} · ${cell.statusLabel}`
}

const dataCapsHint = computed(() => {
  const caps = dataCaps.value
  if (!caps) return ''
  const statuses = caps.capabilities.flatMap((cap) => cap.providers.map((p) => p.status))
  if (statuses.includes('absent')) return 'kkdate 未启动：先启动本机 kkdate（默认 127.0.0.1:8787）后点「重新探测」。'
  if (statuses.includes('auth')) return 'kkdate 无账号体系；若显示未授权，请检查网关配置。'
  if (statuses.includes('unsupported')) return 'kkdate 暂不提供部分扩展接口，会在策略运行前被拦下；不再回退 FQGate。'
  return ''
})

// 12 项可落地能力是主体；6 项"后续"单独折叠展示，让用户分得清"没有"与"有计划没接"
const capGroups = computed(() => {
  const all = dataCaps.value?.capabilities ?? []
  return {
    ready: all.filter((cap) => !cap.planned),
    planned: all.filter((cap) => cap.planned)
  }
})
const showPlanned = ref(false)
const dataCapsOk = computed(() => dataCaps.value?.summary.ok ?? 0)
const dataCapsTotal = computed(() => dataCaps.value?.summary.total ?? 0)
const dataCapsTone = computed(() => {
  const s = dataCaps.value?.summary
  if (!s || (!s.ok && s.missing && !dataCaps.value?.lastProbe)) return 'muted'
  if (s.ok === s.total) return 'ok'
  return s.ok > 0 ? 'warn' : 'error'
})

// 详情抽屉与"说明"：用户在应用里就能知道这些能力是什么，不用去翻仓库文档
const capHelpOpen = ref(false)

// 能力行详情：一行只看得到「点什么」，内容/最近成功/失败原因都在悬停里
function capLastOk(cap: CapabilityItem): string {
  const cell =
    cap.providers.find((p) => p.lastOkAt && p.status === 'ok') ||
    cap.providers.find((p) => p.lastOkAt) ||
    null
  const stamp = cell?.lastOkAt
  return stamp ? stamp.replace('T', ' ').slice(0, 16) : ''
}

function capError(cap: CapabilityItem): string {
  const cell = cap.providers.find((p) => p.errorMessage) || null
  return cell ? cell.errorMessage : ''
}

/** 来源自带的使用限制（公共源）：悬停里说清楚，别让人以为可以随便再分发 */
function capCompliance(cap: CapabilityItem): string {
  const cell = cap.providers.find((p) => p.compliance) || null
  return cell?.compliance || ''
}

function capFieldsText(cap: CapabilityItem): string {
  return cap.fields.length ? cap.fields.join(' / ') : '—'
}

function capHistoryText(cap: CapabilityItem): string {
  if (!cap.historyDepthDays) return '仅当日'
  if (cap.historyDepthDays >= 365) return `约 ${Math.floor(cap.historyDepthDays / 365)} 年`
  return `${cap.historyDepthDays} 天`
}

interface CapAction {
  label: string
  run: () => void
}

/** 动作的"点下去干什么"留在页面里（要碰 ElMessage / 路由 / 抽屉），
 *  "这一行该给哪个动作"的判定在 utils/capability-action.ts，那边有单测。 */
const CAP_ACTION_RUNNERS: Record<CapActionKey, () => void> = {
  enable_public_research: () => void enablePublicResearch(),
  reprobe_public_research: () => void reprobeDataCaps(),
  // 2026-12-04：从"教用户去命令行起服务"改成同一个一键启动，能点就直接拉起
  start_market: () => void startMarket(),
  check_config: () =>
    ElMessage.info('kkdate 无账号登录；请检查网关 API Key/网络配置后点「重新探测」。'),
  derive_limit_pool: deriveLocalLimitPool,
  derive_profile: deriveLocalProfile,
  derive_adj_factor: deriveLocalAdjFactor,
  // 占位：实际按行调用，见下面 capAction 里的特例
  import_file: () => openDataImport('fundamental.report')
}

/** 每行最多给一个"能立刻做"的动作，其余引导写在文案里，避免一排按钮 */
function capAction(cap: CapabilityItem): CapAction | null {
  const key = resolveCapAction(cap)
  if (!key) return null
  const run = key === 'import_file'
    ? () => openDataImport(cap.id)
    : CAP_ACTION_RUNNERS[key]
  return { label: CAP_ACTION_LABELS[key], run }
}

// 从工作台 chip 跳过来：滚到能力卡片并短暂高亮，避免用户落地后找不到
const capCardRef = ref<HTMLElement | null>(null)
const capCardFocus = ref(false)

function focusCapabilityCard() {
  if (route.query.focus !== 'data-capability') return
  void nextTick(() => {
    window.setTimeout(() => {
      capCardRef.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      capCardFocus.value = true
      window.setTimeout(() => {
        capCardFocus.value = false
      }, 1800)
    }, 350)
  })
}

// ── 本地数据仓（P2）：断网回测到底有没有数 ───────────────────
// 在线回测成功后会自动写穿；这里只展示覆盖与质量问题，不提供批量下载入口，
// 避免用户误以为能「一键补齐全市场」——补数需要明确标的与区间。
const dataStoreInfo = ref<DataStoreResponse | null>(null)
const dataQuality = ref<DataQualityResponse | null>(null)
const calendarInfo = ref<DataCalendarResponse | null>(null)
/** 快照来源的人话：反推的要写「上证指数日线反推」，不能只丢一个 index.kline:SH.000001。 */
const calendarSourceText = computed(() => calendarSourceLabel(calendarInfo.value))
const calendarSyncing = ref(false)
const adjustChecking = ref(false)
const adjustCheckResult = ref<AdjustCheckResponse | null>(null)
const marketBreadth = ref<MarketBreadthResponse | null>(null)
const marketTurnover = ref<MarketTurnoverResponse | null>(null)
const marketLoading = ref(false)
const dataStoreLoading = ref(false)
const dataStoreSyncing = ref(false)
const dataDeriving = ref(false)
const dataStoreError = ref('')
const dataImportOpen = ref(false)
const dataImportCapability = ref('fundamental.report')

async function loadDataStore() {
  dataStoreLoading.value = true
  dataStoreError.value = ''
  try {
    const [storeRes, qualityRes, calendarRes] = await Promise.all([
      getDataStore(),
      getDataQuality(30),
      // 日历快照拿不到不该拖垮整块面板：失败就当没有快照（界面提示去同步）
      getDataCalendar().catch(() => null)
    ])
    dataStoreInfo.value = storeRes
    dataQuality.value = qualityRes
    if (calendarRes) calendarInfo.value = calendarRes
  } catch (e) {
    dataStoreError.value = (e as Error)?.message || '读取本地数据仓失败'
  } finally {
    dataStoreLoading.value = false
  }
}

/** 只有点这个按钮才出网：向本机网关要一次交易日历并落库。 */
async function syncCalendar() {
  calendarSyncing.value = true
  try {
    const res = await getDataCalendar(true)
    calendarInfo.value = res
    const outcome = calendarSyncOutcome(res.sync)
    if (outcome.tone === 'success') ElMessage.success(outcome.text)
    else ElMessage.warning(outcome.text)
  } catch (e) {
    ElMessage.error(`同步交易日历失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    calendarSyncing.value = false
  }
}

async function syncLocalBars() {
  let input = ''
  try {
    const res = await ElMessageBox.prompt(
      '输入股票代码，多个用逗号或空格分隔；默认同花顺前复权口径，单次最多 50 个。',
      '同步日线到本地仓',
      {
        inputPlaceholder: '600519, 300750',
        confirmButtonText: '开始同步',
        cancelButtonText: '取消',
        inputValidator: (v: string) => (v && v.trim() ? true : '至少输入一个代码')
      }
    )
    input = res.value
  } catch {
    return
  }
  const symbols = input
    .split(/[\s,，;；]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  if (!symbols.length) return
  dataStoreSyncing.value = true
  try {
    const res = await syncDataStore(symbols, 250, 'forward', true)
    const ok = res.results.filter((r) => r.ok)
    const failed = res.results.filter((r) => !r.ok)
    const derived = res.derive
    if (ok.length) {
      const suffix = derived?.ok
        ? `，涨停池已增量派生 ${derived.written ?? 0} 行`
        : ''
      ElMessage.success(`已同步 ${ok.length} 个标的到本地仓${suffix}`)
    }
    if (derived && !derived.ok) {
      ElMessage.warning(`日线已同步，但自动派生失败：${derived.message || derived.error || '派生异常'}`)
    }
    if (failed.length) {
      ElMessage.warning(`${failed.length} 个未同步：${failed[0].error || '行情不可用'}`)
    }
    await loadDataStore()
  } catch (e) {
    ElMessage.error(`同步失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    dataStoreSyncing.value = false
  }
}

/** 市场宽度：开关打开后才有这块；默认读本地快照，点「取一次」才出网。 */
async function loadMarket(refresh = false) {
  marketLoading.value = true
  try {
    const [breadth, turnover] = await Promise.all([
      getMarketBreadth(refresh).catch(() => null),
      getMarketTurnover(refresh, 10).catch(() => null)
    ])
    if (breadth) marketBreadth.value = breadth
    if (turnover) marketTurnover.value = turnover
    if (refresh) {
      const failed = breadth && !breadth.ok
      if (failed) {
        ElMessage.warning(breadth.errors?.[0]?.message || '没取到涨跌分布')
      } else if (turnover && !turnover.ok) {
        ElMessage.warning(turnover.errors?.[0]?.message || '没取到成交额榜')
      } else if (breadth || turnover) {
        ElMessage.success('已更新市场宽度快照')
      }
    }
  } finally {
    marketLoading.value = false
  }
}

function openDataImport(capability = 'fundamental.report') {
  dataImportCapability.value = capability
  dataImportOpen.value = true
}

/** 前复权对账：拿「来源给的前复权价」和「因子表推的换算系数」互相对，只读本地。 */async function checkForward(symbol?: string) {
  let input = symbol || ''
  if (!input) {
    try {
      const res = await ElMessageBox.prompt(
        '输入要校验的代码（如 600519）。用本地已缓存的原始价、前复权价与因子表互相对账，不出网。',
        '校验前复权',
        {
          inputPlaceholder: '600519',
          confirmButtonText: '开始校验',
          cancelButtonText: '取消',
          inputValidator: (v: string) => (v && v.trim() ? true : '至少输入一个代码')
        }
      )
      input = res.value
    } catch {
      return
    }
  }
  adjustChecking.value = true
  try {
    const res = await checkForwardAdjust(input.trim(), 250)
    adjustCheckResult.value = res
    if (res.check.status === 'differs') {
      ElMessage.warning(adjustHeadline(res.check, res.symbol))
    } else if (res.check.status === 'insufficient') {
      ElMessage.info(adjustHeadline(res.check, res.symbol))
    } else {
      ElMessage.success(adjustHeadline(res.check, res.symbol))
    }
  } catch (e) {
    ElMessage.error(`校验失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    adjustChecking.value = false
  }
}

async function deriveLocal(capability: 'limit.pool' | 'profile.security' | 'adj.factor') {
  if (capability !== 'adj.factor' && !dataStoreInfo.value?.summary.symbols) {
    ElMessage.warning('本地仓还没有日线，先同步或导入再派生')
    return
  }
  dataDeriving.value = true
  try {
    const res = await deriveLocalData({
      capability,
      count: 120,
      adjust: 'all',
      incremental: true
    })
    if (!res.rows.length) {
      ElMessage.warning(capability === 'adj.factor'
        ? '没有算出因子：请先用「导入数据」选「除权除息（复权因子来源）」导入，文件里要有「除权前收盘价」且送转/分红比例合法'
        : '没有可用的派生结果：检查标的是否至少有两根日线')
    } else if (capability === 'limit.pool') {
      const up = res.counts.up ?? 0
      const down = res.counts.down ?? 0
      const broken = (res.counts.broken_up ?? 0) + (res.counts.broken_down ?? 0)
      ElMessage.success(
        `已生成 ${res.asOf} 涨停池：涨停 ${up}、跌停 ${down}、炸板 ${broken}，覆盖 ${res.symbols} 个标的`
      )
    } else if (capability === 'adj.factor') {
      ElMessage.success(`已生成复权因子：${res.written ?? 0} 条，覆盖 ${res.symbols} 个标的`)
    } else {
      ElMessage.success(`已生成证券画像：覆盖 ${res.symbols} 个标的`)
    }
    try {
      await loadDataStore()
      // 派生后能力矩阵要立刻从「无数据」变「可用」，不能等用户手动刷新
      await loadDataCaps(false)
    } catch {
      ElMessage.warning('派生已完成，但刷新数据仓/能力矩阵失败，请手动刷新')
    }
  } catch (e) {
    ElMessage.error(`派生失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    dataDeriving.value = false
  }
}

function deriveLocalLimitPool() {
  void deriveLocal('limit.pool')
}

function deriveLocalProfile() {
  void deriveLocal('profile.security')
}

function deriveLocalAdjFactor() {
  void deriveLocal('adj.factor')
}

async function onDataImported() {
  await loadDataStore()
}


const dataStoreCoverage = computed(() => (dataStoreInfo.value?.coverage ?? []).slice(0, 8))
const dataStoreEvents = computed(() => (dataQuality.value?.events ?? []).slice(0, 3))
const dataStoreGaps = computed(() => (dataQuality.value?.gaps ?? []).slice(0, 2))
const dataStoreTone = computed(() => {
  if (dataStoreError.value) return 'error'
  const summary = dataStoreInfo.value?.summary
  if (!summary) return 'muted'
  return summary.symbols > 0 ? 'ok' : 'warn'
})

function qualityText(kind: string): string {
  const map: Record<string, string> = {
    degraded: '降级使用本地缓存',
    inconsistent: '本地与网关抽样不一致',
    gap: '区间交易日缺失',
    sync_failed: '预暖失败',
    history_shortfall: '缓存覆盖不足'
  }
  return map[kind] || kind
}

/** gap 事件带 missing 数量，直接显示「缺 N 个交易日」比只写类型更有用。 */
function qualityEventText(event: DataQualityEvent): string {
  const base = qualityText(event.kind)
  if (event.kind !== 'gap') return base
  const missing = Number(event.detail?.missing || 0)
  return missing > 0 ? `${base} · 缺 ${missing} 个交易日` : base
}

/** 缺口原因来自后端，直接在页面展示原始字符串会露出 `calendar_gap:missing=3`。 */
function gapReasonText(reason: string): string {
  if (reason.startsWith('calendar_gap')) return '交易日历缺口'
  if (reason.startsWith('history_shortfall')) return '缓存历史不足'
  if (reason.startsWith('gateway_unavailable')) return '网关不可用'
  return reason || '覆盖缺口'
}

onBeforeUnmount(() => {
  if (dataCapsTimer) clearTimeout(dataCapsTimer)
})

const spaceLabel = computed(() => {
  const t = user.spaceType
  if (t === 'PERSONAL') return '个人空间'
  if (t === 'COMMUNITY') return '社区空间'
  if (t === 'ENTERPRISE') return '企业空间'
  // 空间类型为空有两种完全不同的原因，不能都写成"未识别"：
  // · 单机模式：本来就没接服务端空间；
  // · 在线模式：登录响应 activeSpace 为空（个人账号/单租户常见），前端按个人空间形态渲染。
  // 旧文案"未识别（按个人端处理）"会让在线用户以为登录出了问题。
  return user.isStandalone
    ? '单机模式（未接空间）'
    : '服务端未下发空间类型（按个人空间处理）'
})

// ── 高级设置：服务端渠道 / 接入令牌 / MCP ──────────────────────
const advancedOpen = ref<string[]>([])

const testing = ref('')
const channels = ref<ChannelVO[]>([])
const channelsErr = ref<CloudLoadError | null>(null)
const healthLoading = ref(false)

async function loadChannels() {
  healthLoading.value = true
  try {
    const raw = unwrapApi<ChannelVO[]>(await getAiChannels())
    channels.value = Array.isArray(raw) ? raw : []
    channelsErr.value = null
  } catch (e) {
    channels.value = []
    channelsErr.value = describeCloudLoadError('channels', e, getBaseURL())
  } finally {
    healthLoading.value = false
  }
}

async function runChannelTest(id?: string) {
  if (!id) return
  testing.value = id
  try {
    const r = unwrapApi<{ ok?: boolean; message?: string; testedAt?: string }>(
      await testAiChannel(id)
    )
    ElMessage[r?.ok ? 'success' : 'warning'](r?.message || (r?.ok ? '连通正常' : '渠道不可用'))
    await loadChannels()
  } catch (e) {
    ElMessage.error(`测试失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    testing.value = ''
  }
}

const mcpChecking = ref(false)
/** 最近一次 MCP 自检结果：null = 还没测过 */
const mcpResult = ref<{ ok: boolean; text: string } | null>(null)

async function testMcp() {
  mcpChecking.value = true
  try {
    // 工具目录本身是常量（local/backend 两种模式共用），所以只读目录永远"成功"。
    // 真正要验的是执行通道：拿一个只读工具真调一次。
    const tools = await mcpClient.listTools()
    const probe = await mcpClient.callTool({ tool: 'deploy.get_positions', arguments: {} })
    if (probe?.result == null) throw new Error(`探针返回空结果：${JSON.stringify(probe).slice(0, 80)}`)
    mcpResult.value = {
      ok: true,
      text: `${mcpSuccessLabel(tools.length)}，执行通道已响应（${hasRealLogin() ? '后端 REST' : '本机引擎'}）`
    }
    ElMessage.success(`执行通道正常：${tools.length} 个工具可用`)
  } catch (e) {
    mcpResult.value = { ok: false, text: mcpFailureHint(hasRealLogin(), getBaseURL()) }
    ElMessage.error(`连接失败：${(e as Error)?.message || e}`)
  } finally {
    mcpChecking.value = false
  }
}

// ── 支持作者（打赏收款码）────────────────────────────────────
// 卡片配置与「打赏作者」页共用 src/constants/sponsor.ts，避免两处各写一份后漂移。
const sponsorCards = SPONSOR_CARDS
const sponsorOpen = ref(false)
function openSponsor() {
  sponsorOpen.value = true
}

function logout() {
  chat.close()
  user.resetToken()
  ElMessage.info('已退出登录')
  // 退出后模式已回落单机，停在 /login 会显得"单机模式却在登录"
  router.push('/login-entry').catch(() => {})
  if (location.pathname !== '/login-entry') location.replace('/login-entry')
}

// ── 一键清除本机全部数据（危险操作，两步复核；引擎业务数据 + 前端持久化一并清空）──
const clearDialogRef = ref<{ open: () => Promise<boolean> } | null>(null)
const clearingLocal = ref(false)

async function onClearLocalData() {
  const confirmed = await clearDialogRef.value?.open()
  if (!confirmed) return
  clearingLocal.value = true
  try {
    // 1) 清空本机引擎业务数据：sqlite 业务表 + 业务 JSON / 备份（云端副本不动）
    await purgeAllLocalData()
    // 2) 重启本机引擎，复位后端内存账本 / 规则等状态；非 Tauri（网页端）无此命令，跳过
    if (isTauri()) {
      try {
        await invoke('stop_local_runtime')
        await invoke('start_local_runtime')
      } catch {
        // 启停失败不阻断前端清空，重载后引擎按既有兜底链路重新拉起
      }
    }
    // 3) 清前端持久化与会话，重载让各 store 从空存储重新水合到初始态
    chat.close()
    clearLocalPersistedData()
    ElMessage.success('本机全部数据已清除，即将重新进入')
    setTimeout(() => window.location.reload(), 600)
  } catch (e) {
    clearingLocal.value = false
    ElMessage.error(e instanceof Error ? e.message : '清除本地数据失败')
  }
}

const tokens = ref<AgentTokenRow[]>([])
const tokensLoading = ref(false)
const tokenErr = ref<CloudLoadError | null>(null)
const tokenForm = ref<{ name: string; scopes: string[]; days: number }>({ name: '', scopes: ['R'], days: 90 })
const creating = ref(false)
const created = ref<CreatedAgentToken | null>(null)
const createdVisible = ref(false)

async function loadTokens() {
  if (!hasRealLogin()) {
    tokenErr.value = { kind: 'auth', title: '需要在线账号', hint: '接入令牌要在登录在线模式后管理。' }
    tokens.value = []
    return
  }
  tokensLoading.value = true
  tokenErr.value = null
  try {
    const raw = unwrapApi<{ items?: AgentTokenRow[] }>(await listAgentTokens({ limit: 50, offset: 0 }))
    tokens.value = Array.isArray(raw?.items) ? raw.items : []
  } catch (e) {
    tokenErr.value = describeCloudLoadError('tokens', e, getBaseURL())
    tokens.value = []
  } finally {
    tokensLoading.value = false
  }
}

async function submitToken() {
  if (!tokenForm.value.name.trim()) {
    ElMessage.warning('请填写令牌名称')
    return
  }
  if (!tokenForm.value.scopes.length) {
    ElMessage.warning('至少选择一个权限范围')
    return
  }
  creating.value = true
  try {
    // 只传日期（yyyy-MM-dd）：后端按当日 23:59:59 计算，避免时区偏差
    const expiresAt = tokenForm.value.days > 0
      ? new Date(Date.now() + tokenForm.value.days * 86400000).toISOString().slice(0, 10)
      : undefined
    const data = unwrapApi<CreatedAgentToken>(
      await createAgentToken({
        name: tokenForm.value.name.trim(),
        scopes: tokenForm.value.scopes,
        expiresAt
      })
    )
    created.value = data
    createdVisible.value = true
    tokenForm.value = { name: '', scopes: ['R'], days: 90 }
    await loadTokens()
  } catch (e) {
    ElMessage.error(`签发失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    creating.value = false
  }
}

async function copyToken() {
  const text = created.value?.token
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.warning('复制失败，请手动选中复制')
  }
}

async function removeToken(row: AgentTokenRow) {
  try {
    await revokeAgentToken(row.tokenId)
    ElMessage.success(`已吊销 ${row.name}`)
    await loadTokens()
  } catch (e) {
    ElMessage.error(`吊销失败：${(e as Error)?.message || '接口异常'}`)
  }
}

async function rotateToken(row: AgentTokenRow) {
  try {
    await ElMessageBox.confirm(
      `轮换后「${row.name}」的旧密钥立刻失效，正在用它的 Agent 需要换成新密钥。继续？`,
      '轮换令牌',
      { type: 'warning', confirmButtonText: '轮换', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const data = unwrapApi<CreatedAgentToken>(await rotateAgentToken(row.tokenId))
    created.value = data
    createdVisible.value = true
    await loadTokens()
  } catch (e) {
    ElMessage.error(`轮换失败：${(e as Error)?.message || '接口异常'}`)
  }
}

function scopeText(row: AgentTokenRow) {
  const names = Array.isArray(row.scopeNames) ? row.scopeNames.join('/') : ''
  return row.tradeEnabled ? `${names}（含交易）` : names || '—'
}

// ── 同步与提醒（F09）─────────────────────────────────────────
// 开关点了先落本机并即时生效，再整体 PUT 云端；保存失败不回滚（6.2.9.9），
// 只把状态标成「云端未同步」，用户再点一次就是重试。
async function toggleSetting(key: string, value: boolean) {
  try {
    const result = await settingsStore.set(key, value ? '1' : '0')
    if (!result.synced && !user.isStandalone) {
      ElMessage.warning(settingsStore.lastError || '已在本机生效，云端未同步')
    }
  } catch (e) {
    ElMessage.warning((e as Error)?.message || '设置项不合法')
  }
}

/** 数据层本机开关：保存后立即拉一次能力清单，让「门禁已开/预热已关」马上反映出来 */
async function toggleDataSwitch(key: string, value: boolean) {
  await toggleSetting(key, value)
  // 只重拉矩阵（读缓存），不要因为拨开关就再打一轮 8 秒探测
  void loadDataCaps()
}

/** 从能力行开启公共研究源：点了就是明确同意，顺带把四类能力探一遍 */
async function enablePublicResearch() {
  await toggleDataSwitch('data.public_sources', true)
  ElMessage.info('已开启：抓取结果只落在本机数据仓，仅供自用，不再分发')
  void loadDataCaps(true)
}

/** 能力行的补充说明：公共源关着时那句「去哪开」就挂在这里（实现在 utils 里） */
const capDetail = capDetailText

async function changeInterval(value: number | undefined) {  if (!value) return
  try {
    const result = await settingsStore.set('sync.interval', value)
    if (!result.synced && !user.isStandalone) {
      ElMessage.warning(settingsStore.lastError || '已在本机生效，云端未同步')
    }
  } catch (e) {
    ElMessage.warning((e as Error)?.message || '补传周期不合法')
  }
}

async function retrySettingSync() {
  const ok = await settingsStore.push()
  if (ok) ElMessage.success('设置已同步到云端')
  else ElMessage.warning(settingsStore.lastError || '云端仍不可用，已保留本机设置')
}

async function restoreDefaultSettings() {
  const result = await settingsStore.resetToDefaults()
  if (result.synced) ElMessage.success('已恢复默认并同步到云端')
  else ElMessage.info('已恢复默认，仅本机生效')
}

/** 切模式/重新登录必须重新水合，不沿用上一归属的缓存（6.2.9.9） */
watch(
  () => [user.isStandalone, user.isLogin] as const,
  () => {
    settingsStore.reset()
    void settingsStore.hydrate(true)
  }
)

onMounted(() => {
  syncMcpMode()
  void settingsStore.hydrate()
  void loadRuntime()
  void loadDataCaps(false, 3)
  void loadDataStore()
  // 市场宽度只在开关打开时才读；关着时不发请求（端点也会 409）
  if (settingsStore.isOn('data.public_sources')) void loadMarket(false)
  focusCapabilityCard()
  // 单机模式没有账号，云端两块（AI 渠道 / 接入令牌）一律不发请求：
  // 否则云侧回 401，全局 401 处理会把用户踢到 /login——而单机模式下根本没有登录入口
  if (!hasRealLogin()) {
    channels.value = []
    tokens.value = []
    return
  }
  void loadChannels()
  void loadTokens()
})
</script>

<template>
  <div class="st-page">
    <header class="st-head">
      <div>
        <h2>设置</h2>
        <p class="st-sub">常用配置都在这里，其余保持默认即可</p>
      </div>
      <el-tag size="small" effect="plain" :type="user.isStandalone ? 'info' : 'success'">
        {{ user.isStandalone ? '单机模式' : '在线模式' }}
      </el-tag>
    </header>

    <!-- 宽屏两列：模式/账号、AI 模型、高级设置、打赏这类跨列，短卡两列并排 -->
    <div class="st-body">
    <!-- 模式 / 账号 -->
    <section class="st-card span-2">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">
            {{ user.isStandalone ? '当前为单机模式' : user.isLogin ? (user.nickname || user.username) : '未登录' }}
          </div>
          <div class="row-desc">
            <template v-if="user.isStandalone">
              策略、回测、模拟盘、复盘都在本机运行，不联网。需要云端账号与模型时再切到在线模式。
            </template>
            <template v-else-if="user.isLogin">
              空间 {{ spaceLabel }} · 租户 {{ user.tenantId || '—' }}
            </template>
            <template v-else>登录后可同步策略、使用云端模型渠道。</template>
          </div>
        </div>
        <div class="row-action">
          <el-button v-if="user.isStandalone" size="small" type="primary" plain @click="router.push('/login-entry')">
            切换模式
          </el-button>
          <el-button v-else-if="user.isLogin" size="small" type="danger" plain @click="logout">退出登录</el-button>
          <el-button v-else size="small" type="primary" @click="router.push('/login')">去登录</el-button>
        </div>
      </div>
    </section>

    <!-- AI 模型 -->
    <section class="st-card">
      <header class="st-card-head">
        <span>AI 模型</span>
        <span class="st-pill" :class="models.enabledCount ? 'pill--ok' : 'pill--warn'">
          {{ models.enabledCount ? `已启用 ${models.enabledCount} 个` : '未配置' }}
        </span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">模型配置</div>
          <div class="row-desc">
            {{ models.hasByok ? '使用自有密钥（加密存本机，不上传）' : '使用服务端网关渠道' }}
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" type="primary" :icon="Setting" @click="openModelDialog">管理模型</el-button>
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">选路偏好</div>
          <div class="row-desc">在回答质量、响应速度与成本之间取舍</div>
        </div>
        <div class="row-action">
          <el-radio-group :model-value="models.preference" size="small" @change="(v: any) => models.setPreference(v)">
            <el-radio-button value="quality">质量优先</el-radio-button>
            <el-radio-button value="balanced">均衡</el-radio-button>
            <el-radio-button value="cost">成本优先</el-radio-button>
          </el-radio-group>
        </div>
      </div>
    </section>

    <!-- 本机运行环境 -->
    <section class="st-card">
      <header class="st-card-head">
        <span>本机运行环境</span>
        <span class="st-pill" :class="`pill--${runtimeTone}`">{{ runtimeLabel }}</span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">Python 与依赖</div>
          <div class="row-desc">{{ runtimeDetail }} · 引擎{{ health?.ok ? '已响应' : runtimeLoading ? '检测中' : engineIdle ? '待启动' : healthReachable ? '在响应（健康检查超时）' : '未响应' }}</div>
        </div>
        <div class="row-action">
          <el-button size="small" plain :icon="Tools" @click="openEnvSetup">环境设置</el-button>
          <el-button size="small" plain @click="reopenWizard">启动向导</el-button>
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">行情连接（仅行情）</div>
          <div class="row-desc">{{ market.tip }} 能不能实盘下单，请到「账户 → 通道管理」查看交易通道状态。</div>
        </div>
        <div class="row-action">
          <el-button
            size="small"
            plain
            :icon="VideoPlay"
            :loading="marketStarting"
            :disabled="runtimeLoading && !marketStarting"
            @click="startMarket"
          >
            一键启动行情软件
          </el-button>
          <el-button size="small" plain :icon="Refresh" :loading="runtimeLoading" @click="loadRuntime">
            重新检测
          </el-button>
        </div>
      </div>
    </section>

    <!-- 数据能力（P0）：把「本机有什么数据」说清楚，避免策略跑不起来时靠猜 -->
    <section ref="capCardRef" class="st-card span-2" :class="{ 'dc-card--focus': capCardFocus }">
      <header class="st-card-head">
        <span>数据能力</span>
        <span class="st-pill" :class="`pill--${dataCapsTone}`">
          {{ dataCaps ? `可用 ${dataCapsOk}/${dataCapsTotal}` : '读取中' }}
        </span>
        <el-button link type="primary" class="dc-help-btn" @click="capHelpOpen = true">说明</el-button>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">本机行情数据清单</div>
          <div class="row-desc">
            <template v-if="dataCapsError">{{ dataCapsError }}</template>
            <template v-else-if="!dataCaps">正在读取本机能力…</template>
            <template v-else>
              可用 {{ dataCaps.summary.ok }} 项 · 异常 {{ dataCaps.summary.error ?? 0 }} 项 ·
              该源不支持 {{ dataCaps.summary.unsupported ?? 0 }} 项 · 待生成
              {{ dataCaps.summary.empty ?? 0 }} 项<template
                v-if="dataCaps.summary.unavailable"
              > · 网关不可用 {{ dataCaps.summary.unavailable }} 项</template> · 规划中
              {{ dataCaps.summary.planned }} 项。实时行情统一来自 kkdate；回测可优先读本地仓。缺失项不会被静默替代；{{ dataCaps.gateEnabled ? '数据门禁已开启，依赖缺失能力的策略会在运行前被拦下。' : '数据门禁未开启（下方开关或 QD_DATA_GATE=1 可开启），缺失只在回测/启动前提示。' }}
            </template>
          </div>
          <div v-if="dataCapsHint" class="row-desc dc-hint">{{ dataCapsHint }}</div>
        </div>
        <div class="row-action">
          <el-button
            size="small"
            plain
            :icon="Refresh"
            :loading="dataCapsLoading && !dataCaps"
            @click="loadDataCaps(true)"
          >
            刷新
          </el-button>
          <el-button size="small" type="primary" plain :loading="dataCapsProbing" @click="reprobeDataCaps">
            重新探测
          </el-button>
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">策略数据门禁</div>
          <div class="row-desc">
            开启后，依赖缺失能力的策略在运行/运行实例启动前被直接拦下（fail-closed）；关闭时只提示不拦截。
            该开关只在本机生效，不同步到云端。
          </div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('data.gate')"
            :loading="settingsStore.saving"
            @change="(v) => toggleDataSwitch('data.gate', Boolean(v))"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">启动时自动探测数据源</div>
          <div class="row-desc">
            每次启动引擎顺手探一轮 kkdate（约 8 秒，后台跑），首屏能力清单直接有结论；
            关掉后要手动点「重新探测」。
          </div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('data.probe.auto')"
            :loading="settingsStore.saving"
            @change="(v) => toggleDataSwitch('data.probe.auto', Boolean(v))"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">公共研究源（财报 / 一致预期 / 估值历史 / 公告）</div>
          <div class="row-desc">
            开启后可按需抓取东方财富公开接口的四类研究数据：财报摘要、机构一致预期、
            市盈率历史、公告索引。默认关闭；抓取结果只落在本机数据仓，仅供自用，
            不得再分发或对外提供。该开关只在本机生效，不同步到云端。
          </div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('data.public_sources')"
            :loading="settingsStore.saving"
            @change="(v) => toggleDataSwitch('data.public_sources', Boolean(v))"
          />
        </div>
      </div>
      <div
        v-if="settingsStore.isOn('data.public_sources')"
        class="st-row"
      >
        <div class="row-main">
          <div class="row-title">市场宽度（涨跌分布 / 成交额榜）</div>
          <div class="row-desc">
            涨跌分布来自东财 push2ex（只给家数），成交额榜来自新浪 hs_a（单位元、来源不给交易日期）。
            两家统计范围不同，不能拼在一起算；这两条只用于看当日市场，不进策略数据线。
          </div>
          <div v-if="marketBreadth?.summary.total" class="mw-bars">
            <span
              v-for="seg in breadthSegments(marketBreadth.summary)"
              :key="seg.key"
              class="mw-seg"
              :class="`mw-seg--${seg.key}`"
              :style="{ width: `${seg.pct}%` }"
              :title="`${seg.key} ${seg.count}`"
            />
          </div>
          <div class="mw-text">{{ breadthHeadline(marketBreadth?.summary) }}</div>
          <div v-if="limitHeadline(marketBreadth?.summary)" class="mw-text mw-text--muted">
            {{ limitHeadline(marketBreadth?.summary) }}
            <span v-if="marketBreadth?.asOf"> · {{ marketBreadth.asOf }}</span>
          </div>
          <div v-if="marketTurnover?.items.length" class="dc-list">
            <div v-for="row in marketTurnover.items.slice(0, 5)" :key="row.symbol" class="dc-row">
              <span class="dc-label">{{ row.symbol }}</span>
              <span class="dc-source">{{ turnoverLine(row) }}</span>
            </div>
          </div>
          <div class="dc-note">{{ marketCaveat() }}</div>
        </div>
        <div class="row-action">
          <el-button size="small" plain :loading="marketLoading" @click="loadMarket(true)">
            取一次
          </el-button>
        </div>
      </div>
      <div v-if="capGroups.ready.length" class="dc-list">
        <el-popover
          v-for="cap in capGroups.ready"
          :key="cap.id"
          placement="right"
          :width="330"
          trigger="hover"
          :show-after="120"
          popper-class="dc-popover"
        >
          <template #reference>
            <div class="dc-row" :title="`${cap.label}：悬停查看详情`">
              <span class="dc-dot" :class="`dc-dot--${capTone(cap.status)}`" />
              <span class="dc-label">{{ cap.label }}</span>
              <span class="dc-source">{{ capSource(cap) }}</span>
              <span class="dc-state" :class="`dc-state--${capTone(cap.status)}`">{{ cap.statusLabel }}</span>
              <span v-if="deliveryBadge(cap)" class="dc-state dc-state--muted">{{ deliveryBadge(cap)?.text }}</span>
            </div>
          </template>
          <div class="dc-pop">
            <div class="dc-pop-head">
              <span class="dc-pop-name">{{ cap.label }}</span>
              <code class="dc-pop-id">{{ cap.id }}</code>
              <span class="dc-pop-state" :class="`dc-state--${capTone(cap.status)}`">{{ cap.statusLabel }}</span>
            </div>
            <p class="dc-pop-desc">{{ cap.description }}</p>
            <div class="dc-pop-meta">
              <div><span>频率</span><b>{{ cap.frequency }}</b></div>
              <div><span>历史</span><b>{{ capHistoryText(cap) }}</b></div>
              <div><span>时点</span><b>{{ cap.pitRequired ? '需发布时点（PIT）' : '无要求' }}</b></div>
              <div v-if="deliveryBadge(cap)"><span>运行时</span><b>{{ deliveryText(cap) }}</b></div>
              <div><span>字段</span><b>{{ capFieldsText(cap) }}</b></div>
              <div><span>最近成功</span><b>{{ capLastOk(cap) || '尚无成功记录' }}</b></div>
            </div>
            <p v-if="capError(cap)" class="dc-pop-error">失败原因：{{ capError(cap) }}</p>
            <p v-if="capDetail(cap)" class="dc-pop-error">{{ capDetail(cap) }}</p>
            <p v-if="capCompliance(cap)" class="dc-pop-error">使用限制：{{ capCompliance(cap) }}</p>
            <div class="dc-pop-actions">
              <el-button size="small" :loading="dataCapsProbing" @click="reprobeDataCaps">重新探测</el-button>
              <el-button
                v-if="capAction(cap)"
                size="small"
                type="primary"
                plain
                @click="capAction(cap)?.run()"
              >
                {{ capAction(cap)?.label }}
              </el-button>
            </div>
          </div>
        </el-popover>
      </div>

      <button
        v-if="capGroups.planned.length"
        type="button"
        class="dc-planned-toggle"
        @click="showPlanned = !showPlanned"
      >
        <span>后续规划（{{ capGroups.planned.length }}）· 当前不可用</span>
        <span class="dc-planned-chevron" :class="{ 'is-open': showPlanned }">▾</span>
      </button>
      <div v-if="showPlanned && capGroups.planned.length" class="dc-list dc-list--planned">
        <div v-for="cap in capGroups.planned" :key="cap.id" class="dc-row">
          <span class="dc-dot dc-dot--muted" />
          <span class="dc-label">{{ cap.label }}</span>
          <span class="dc-source">{{ cap.description }}</span>
          <span class="dc-state">未接入</span>
        </div>
      </div>
    </section>

    <!-- 本地数据仓（P2）：断网回测有没有数、哪些数据降级过 -->
    <section class="st-card span-2">
      <header class="st-card-head">
        <span>本地数据仓</span>
        <span class="st-pill" :class="`pill--${dataStoreTone}`">
          {{ dataStoreInfo ? `已缓存 ${dataStoreInfo.summary.symbols} 个标的` : '读取中' }}
        </span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">断网回测缓存</div>
          <div class="row-desc">
            <template v-if="dataStoreError">{{ dataStoreError }}</template>
            <template v-else-if="!dataStoreInfo">正在读取本地仓…</template>
            <template v-else-if="dataStoreInfo.summary.symbols === 0">
              还没有缓存。在线回测成功后会自动写穿；也可以点「同步日线」按代码预暖。缓存够数的标的断网也能复现同一份结果。
            </template>
            <template v-else>
              已缓存 {{ dataStoreInfo.summary.bars }} 根日线（各复权口径合计，{{ dataStoreInfo.summary.startDate }} ~
              {{ dataStoreInfo.summary.endDate }}），最近写入
              {{ (dataStoreInfo.summary.lastIngested || '').replace('T', ' ') || '—' }}。回测优先读本地，不再依赖 FQGate/kkdate 在线。
            </template>
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" type="primary" plain :loading="dataStoreSyncing" @click="syncLocalBars">
            同步日线
          </el-button>
          <el-button size="small" plain @click="openDataImport()">导入文件</el-button>
          <el-button size="small" plain :icon="Refresh" :loading="dataStoreLoading" @click="loadDataStore">
            刷新
          </el-button>
        </div>
      </div>
      <div v-if="dataStoreInfo?.summary.symbols" class="st-row">
        <div class="row-main">
          <div class="row-title">涨停池 / 证券画像（派生）</div>
          <div class="row-desc">
            <template v-if="dataStoreInfo.derived?.rows">
              已派生 {{ dataStoreInfo.derived.rows }} 行、{{ dataStoreInfo.derived.capabilities }} 类，规则
              {{ dataStoreInfo.derived.ruleVersion || 'cn-limit-1' }}，覆盖
              {{ dataStoreInfo.derived.startDate }} ~ {{ dataStoreInfo.derived.endDate }}。只读本地仓，不出网；
              策略可用 self.data.limit_up / limit_down / limit_streak / first_board / limit_broken / limit_pct / lot_size 读取。
            </template>
            <template v-else>
              尚未派生。按本地日线与板块规则推导涨停/跌停/炸板、连板与首板，只读本地仓，不出网。
            </template>
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" plain :loading="dataDeriving" @click="deriveLocalLimitPool">
            生成涨停池
          </el-button>
          <el-button size="small" plain :loading="dataDeriving" @click="deriveLocalProfile">
            生成画像
          </el-button>
        </div>
      </div>
      <div v-if="dataStoreInfo?.adjFactors" class="st-row">
        <div class="row-main">
          <div class="row-title">复权因子（独立表）</div>
          <div class="row-desc">
            <template v-if="dataStoreInfo.adjFactors?.rows">
              已生成 {{ dataStoreInfo.adjFactors.rows }} 条，覆盖
              {{ dataStoreInfo.adjFactors.symbols }} 个标的（{{ dataStoreInfo.adjFactors.startDate }} ~
              {{ dataStoreInfo.adjFactors.endDate }}）；按复权口径读日线时直接使用。
            </template>
            <template v-else>
              尚未生成。先导入「除权除息（复权因子来源）」，再按事件换算累计因子；不会臆造除权事件。
            </template>
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" plain @click="openDataImport('adj.factor')">
            导入除权除息
          </el-button>
          <el-button size="small" plain :loading="dataDeriving" @click="deriveLocalAdjFactor">
            生成复权因子
          </el-button>
          <el-button size="small" plain :loading="adjustChecking" @click="checkForward()">
            校验前复权
          </el-button>
        </div>
      </div>
      <div v-if="adjustCheckResult" class="dc-list">
        <div class="dc-row">
          <span
            class="dc-dot"
            :class="adjustCheckResult.check.status === 'differs' ? 'dc-dot--warn' : 'dc-dot--ok'"
          />
          <span class="dc-label">{{ adjustCheckResult.symbol }}</span>
          <span class="dc-source">{{ adjustHeadline(adjustCheckResult.check) }}</span>
        </div>
        <div
          v-for="jump in adjustCheckResult.check.jumps.slice(0, 3)"
          :key="`${adjustCheckResult.symbol}-${jump.date}`"
          class="dc-row"
        >
          <span class="dc-dot dc-dot--warn" />
          <span class="dc-label">{{ jump.date }}</span>
          <span class="dc-source">{{ jumpText(jump) }}</span>
        </div>
        <div class="dc-row dc-note">{{ adjustCaveat() }}</div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">交易日历（本机快照）</div>
          <div class="row-desc">
            <template v-if="calendarInfo?.snapshot.days">
              已缓存 {{ calendarInfo.snapshot.days }} 个交易日（{{ calendarInfo.snapshot.firstDay }} ~
              {{ calendarInfo.snapshot.lastDay }}），来源 {{ calendarSourceText }}，最近写入
              {{ (calendarInfo.snapshot.updatedAt || '').replace('T', ' ') || '—' }}。区间缺口按这份日历判断
              「哪天该开市」，休市日不再算缺口；同步时会顺带把休市日写进节假日文件，交易时段与报价时效
              判定都按它认假期。
              <span v-if="calendarInfo.sourceKind === 'index'" class="dc-note">{{ calendarInfo.note }}</span>
              <span v-else-if="calendarInfo.sourceKind === 'mixed'" class="dc-note">{{ calendarInfo.note }}</span>
            </template>
            <template v-else>
              尚未同步：缺口判定暂用本机日线并集，整段休市（谁都没数据）看不出来。同步一次即可，只写本机日历，
              不拉任何标的行情。
            </template>
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" plain :loading="calendarSyncing" @click="syncCalendar">
            同步日历
          </el-button>
        </div>
      </div>
      <div v-if="dataStoreCoverage.length" class="dc-list">
        <div v-for="item in dataStoreCoverage" :key="`${item.symbol}-${item.adjust}`" class="dc-row">
          <span class="dc-dot dc-dot--ok" />
          <span class="dc-label">{{ item.symbol }}</span>
          <span class="dc-source">{{ item.adjust }} · {{ item.bars }} 根 · 至 {{ item.endDate }}</span>
          <span class="dc-state dc-state--ok">已缓存</span>
        </div>
      </div>
      <div v-if="dataStoreEvents.length || dataStoreGaps.length" class="dc-list">
        <div v-for="event in dataStoreEvents" :key="event.id" class="dc-row">
          <span class="dc-dot dc-dot--warn" />
          <span class="dc-label">{{ event.symbol || event.capability }}</span>
          <span class="dc-source">{{ qualityEventText(event) }}</span>
          <span class="dc-state dc-state--warn">{{ event.asOf || event.createdAt.slice(0, 10) }}</span>
        </div>
        <div v-for="gap in dataStoreGaps" :key="`${gap.symbol}-${gap.createdAt}`" class="dc-row">
          <span class="dc-dot dc-dot--warn" />
          <span class="dc-label">{{ gap.symbol }}</span>
          <span class="dc-source">{{ gap.startDate }} ~ {{ gap.endDate }}</span>
          <span class="dc-state dc-state--warn">{{ gapReasonText(gap.reason) }}</span>
        </div>
      </div>
      <DataImportDialog
        v-model:open="dataImportOpen"
        :initial-capability="dataImportCapability"
        @imported="onDataImported"
      />

    <!-- 数据能力说明：应用内自查，不要求用户去翻仓库文档 -->
    <el-drawer v-model="capHelpOpen" title="数据能力说明" size="420px" append-to-body>
      <div class="dc-help">
        <section v-for="sec in DATA_CAPABILITY_HELP" :key="sec.title">
          <h4>{{ sec.title }}</h4>
          <p v-for="p in sec.paragraphs" :key="p">{{ p }}</p>
          <ul v-if="sec.bullets?.length">
            <li v-for="b in sec.bullets" :key="b">{{ b }}</li>
          </ul>
        </section>
      </div>
    </el-drawer>
    </section>
    <section class="st-card">
      <header class="st-card-head"><span>外观</span></header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">主题</div>
          <div class="row-desc">「黑金」为默认主题，跟随系统时随操作系统深浅色自动切换</div>
        </div>
        <div class="row-action">
          <el-radio-group :model-value="app.themeMode" size="small" @change="(v: any) => app.setThemeMode(v)">
            <el-radio-button value="ink">黑金</el-radio-button>
            <el-radio-button value="system">跟随系统</el-radio-button>
            <el-radio-button value="dark">暗色</el-radio-button>
            <el-radio-button value="light">亮色</el-radio-button>
          </el-radio-group>
        </div>
      </div>
    </section>

    <!-- 同步与提醒（F09：云端为准，本机兜底） -->
    <section class="st-card">
      <header class="st-card-head">
        <span>同步与提醒</span>
        <span class="st-pill" :class="`sync-pill--${settingsStore.status}`">
          {{ settingsStore.statusText }}
        </span>
      </header>
      <div class="sync-rows">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">建议与预警提醒</div>
          <div class="row-desc">开启后交给你的建议与预警会正常提示；换设备登录保持一致</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('notify.advice')"
            @change="(v: any) => toggleSetting('notify.advice', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">预警弹窗</div>
          <div class="row-desc">价格/风控告警到点时是否弹窗（关闭后只进告警中心）</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('notify.alert')"
            @change="(v: any) => toggleSetting('notify.alert', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">同步 AI 记忆</div>
          <div class="row-desc">默认关闭：记忆只留本机，不随账号上云</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('sync.memory')"
            @change="(v: any) => toggleSetting('sync.memory', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">自动补传</div>
          <div class="row-desc">在线窗口自动把待补传的成交/业务事件推给云端；性能吃紧时可在本机临时关掉</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('sync.auto')"
            @change="(v: any) => toggleSetting('sync.auto', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">补传周期</div>
          <div class="row-desc">两次自动补传之间的间隔（秒，30–86400）</div>
        </div>
        <div class="row-action">
          <el-input-number
            :model-value="Number(settingsStore.get('sync.interval') || 180)"
            :min="30"
            :max="86400"
            :step="30"
            size="small"
            controls-position="right"
            @change="(v: any) => changeInterval(Number(v))"
          />
        </div>
      </div>
      </div><!-- /sync-rows -->
      <div class="sync-foot">
        <span class="sync-dot" :class="`sync-dot--${settingsStore.status}`" />
        <span class="sync-state">{{ settingsStore.statusText }}</span>
        <span v-if="settingsStore.syncedAt && !user.isStandalone" class="sync-at">
          最近同步 {{ settingsStore.syncedAt.slice(0, 16).replace('T', ' ') }}
        </span>
        <el-button
          v-if="settingsStore.dirty && !user.isStandalone"
          link
          type="primary"
          size="small"
          :loading="settingsStore.saving"
          @click="retrySettingSync"
        >
          立即重试
        </el-button>
        <el-button link size="small" @click="restoreDefaultSettings">恢复默认</el-button>
        <span class="sync-private">券商账号、密钥、引擎端口只存本机，不上云</span>
      </div>
    </section>

    <!-- 高级设置（默认折叠） -->
    <el-collapse v-model="advancedOpen" class="st-advanced span-2">
      <el-collapse-item name="advanced">
        <template #title>
          <span class="adv-title">高级设置</span>
          <span class="adv-hint">{{ advancedSectionHint(hasRealLogin()) }}</span>
        </template>

        <div class="adv-body">
          <div class="adv-row">
            <div class="row-main">
              <div class="row-title">
                工具执行模式（MCP）
                <el-tag
                  v-if="mcpResult"
                  size="small"
                  :type="mcpResult.ok ? 'success' : 'danger'"
                  class="mcp-tag"
                >
                  {{ mcpResult.ok ? '正常' : '连不上' }}
                </el-tag>
              </div>
              <div class="row-desc">
                当前：{{ hasRealLogin() ? '后端（直连网关 REST）' : '本地（内置工具，不出网）' }}
              </div>
              <div v-if="mcpResult" class="row-desc mcp-result" :class="{ 'is-bad': !mcpResult.ok }">
                {{ mcpResult.text }}
              </div>
            </div>
            <div class="row-action">
              <el-button size="small" plain :loading="mcpChecking" @click="testMcp">
                {{ mcpResult && !mcpResult.ok ? '重试' : '测试连接' }}
              </el-button>
            </div>
          </div>

          <template v-if="hasRealLogin()">
            <div class="adv-block">
              <div class="adv-block-head">
                <span>服务端 AI 渠道健康</span>
                <el-button size="small" plain :loading="healthLoading" @click="loadChannels">刷新</el-button>
              </div>
              <div v-if="channelsErr" class="adv-empty">
                <div class="row-main">
                  <div class="row-title">{{ channelsErr.title }}</div>
                  <div class="row-desc">{{ channelsErr.hint }}</div>
                </div>
                <div class="row-action">
                  <el-button size="small" plain :loading="healthLoading" @click="loadChannels">重试</el-button>
                </div>
              </div>
              <el-table v-else :data="channels" size="small" empty-text="暂无渠道">
                <el-table-column label="渠道" min-width="150">
                  <template #default="{ row }">
                    <div class="ch-name">{{ row.channelName || row.channelId }}</div>
                    <div class="ch-sub">{{ row.model || row.providerCode }}</div>
                  </template>
                </el-table-column>
                <el-table-column label="健康 / 测试" width="130">
                  <template #default="{ row }">
                    <div class="health-cell">
                      <el-tag size="small" :type="row.healthStatus === 'UP' ? 'success' : 'danger'">
                        {{ row.healthStatus || '—' }}
                      </el-tag>
                      <el-button
                        size="small"
                        link
                        type="primary"
                        :loading="testing === (row.channelId || '')"
                        @click="runChannelTest(row.channelId)"
                      >
                        测试
                      </el-button>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="密钥" width="130">
                  <template #default="{ row }">
                    <el-tag v-if="row.hasApiKey && row.apiKeyMasked" size="small" type="info">
                      {{ row.apiKeyMasked }}
                    </el-tag>
                    <el-tag v-else size="small" type="warning">未配置密钥</el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="最近测试" min-width="180" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span v-if="row.lastTest?.testedAt" class="ch-sub">
                      {{ row.lastTest.testedAt }} · {{ row.lastTest.message || (row.lastTest.ok ? 'OK' : '失败') }}
                    </span>
                    <span v-else class="ch-sub">未测试</span>
                  </template>
                </el-table-column>
              </el-table>
            </div>

            <div class="adv-block">
              <div class="adv-block-head">
                <span>Agent 接入令牌</span>
                <el-button size="small" plain :loading="tokensLoading" @click="loadTokens">刷新</el-button>
              </div>
              <p class="muted">
                供外部 Agent / 脚本调用量化工具的 Bearer 令牌，明文只在签发时显示一次。
              </p>
              <div v-if="tokenErr" class="adv-empty">
                <div class="row-main">
                  <div class="row-title">{{ tokenErr.title }}</div>
                  <div class="row-desc">{{ tokenErr.hint }}</div>
                </div>
                <div class="row-action">
                  <el-button size="small" plain :loading="tokensLoading" @click="loadTokens">重试</el-button>
                </div>
              </div>
              <el-table v-if="!tokenErr" :data="tokens" size="small" empty-text="还没有令牌" class="token-table">
                <el-table-column prop="name" label="名称" min-width="120" />
                <el-table-column prop="tokenPrefix" label="前缀" min-width="130" />
                <el-table-column label="权限" min-width="110">
                  <template #default="{ row }">{{ scopeText(row as AgentTokenRow) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="86">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.active ? 'success' : 'info'">{{ row.active ? '生效' : '已吊销' }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="到期" min-width="110">
                  <template #default="{ row }">{{ row.expiresAt ? row.expiresAt.slice(0, 10) : '—' }}</template>
                </el-table-column>
                <el-table-column label="操作" width="140">
                  <template #default="{ row }">
                    <template v-if="row.active">
                      <el-button size="small" @click="rotateToken(row as AgentTokenRow)">轮换</el-button>
                      <el-button size="small" type="danger" plain @click="removeToken(row as AgentTokenRow)">吊销</el-button>
                    </template>
                    <span v-else class="muted">—</span>
                  </template>
                </el-table-column>
              </el-table>

              <div v-if="!tokenErr" class="token-create">
                <el-input v-model="tokenForm.name" size="small" placeholder="令牌名称，如：桌面客户端" class="tok-name" />
                <el-checkbox-group v-model="tokenForm.scopes" size="small">
                  <el-checkbox value="R">只读 R</el-checkbox>
                  <el-checkbox value="W">写入 W</el-checkbox>
                  <el-checkbox value="B">账单 B</el-checkbox>
                </el-checkbox-group>
                <el-select v-model="tokenForm.days" size="small" class="tok-days">
                  <el-option :value="30" label="30 天" />
                  <el-option :value="90" label="90 天" />
                  <el-option :value="180" label="180 天" />
                </el-select>
                <el-button type="primary" size="small" :loading="creating" @click="submitToken">签发</el-button>
              </div>
            </div>
          </template>

          <div v-else class="adv-login-tip">
            <div class="row-main">
              <div class="row-title">服务端 AI 渠道与接入令牌</div>
              <div class="row-desc">
                这两项属于在线能力：渠道健康、渠道测试、Agent 令牌签发都要连服务端。单机模式下本机的模型与工具照常可以用。
              </div>
            </div>
            <div class="row-action">
              <el-button size="small" type="primary" plain @click="router.push('/login-entry')">
                去登录
              </el-button>
            </div>
          </div>
        </div>
      </el-collapse-item>
    </el-collapse>

    <!-- 本机数据（导入到账号）：入口常驻，不再只在登录后弹一次 -->
    <section class="st-card span-2">
      <header class="st-card-head">
        <span>本机数据</span>
        <span class="st-pill">只在本机</span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">单机模式数据</div>
          <div class="row-desc">{{ adoptEntryDesc(!user.isStandalone) }}</div>
        </div>
        <div class="row-action">
          <el-button
            size="small"
            :loading="adoptChecking"
            :disabled="user.isStandalone"
            @click="openStandaloneAdopt"
          >
            查看并导入
          </el-button>
        </div>
      </div>
    </section>

    <!-- 本地数据（危险区）：清空本机全部业务数据 + 前端持久化 -->
    <section class="st-card span-2">
      <header class="st-card-head">
        <span>本机数据</span>
        <span class="st-pill pill--error">危险操作</span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">清除本机全部数据</div>
          <div class="row-desc">
            一并清除本机保存的登录凭证、本地偏好与缓存，以及策略、版本、回测、模拟盘账本、台账、记忆、告警与配置等引擎业务数据；云端副本不受影响。操作不可恢复。
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" type="danger" plain :loading="clearingLocal" @click="onClearLocalData">一键清除</el-button>
        </div>
      </div>
    </section>

    <!-- 支持作者（打赏） -->
    <section class="st-card sponsor-card span-2">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">支持作者</div>
          <div class="row-desc">
            本工具免费开放；若对你有帮助，可扫码打赏。所得款项将用于云端线上部署与服务维护。
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" type="primary" plain :icon="Star" @click="openSponsor">查看收款码</el-button>
        </div>
      </div>
    </section>

    <div class="st-memory span-2">
      <MemoryPanel />
    </div>
    </div><!-- /st-body -->

    <GuestDataAdoptDialog
      v-model:open="adoptOpen"
      :preview="adoptPreview"
      @done="finishGuestAdopt"
      @dismiss="onAdoptDismissed"
    />

    <ClearLocalDataDialog ref="clearDialogRef" />

    <el-dialog v-model="sponsorOpen" title="支持作者" width="420px" align-center>
      <p class="sponsor-note">
        打赏纯属自愿，不影响任何功能使用。所得款项将用于云端线上部署、服务器与模型网关等服务维护。
      </p>
      <div class="sponsor-grid">
        <figure v-for="card in sponsorCards" :key="card.key" class="sponsor-item">
          <div class="sponsor-qr">
            <img v-if="card.src" :src="card.src" :alt="`${card.label}收款码`" class="sponsor-img" />
            <div v-else class="sponsor-placeholder">
              <span class="sp-placeholder-tip">收款码待添加</span>
              <span class="sp-placeholder-sub">{{ card.label }} · {{ card.hint }}</span>
            </div>
          </div>
          <figcaption>{{ card.label }}</figcaption>
        </figure>
      </div>
      <p class="sponsor-footnote">扫码前请核对收款主体；打赏后不提供发票与订单凭证。</p>
    </el-dialog>

    <el-dialog v-model="createdVisible" title="令牌已签发（只显示这一次）" width="520px">
      <p class="muted">请立即复制保存；关闭本窗口后无法再查看明文，丢失只能吊销重签。</p>
      <el-input :model-value="created?.token" readonly>
        <template #append>
          <el-button @click="copyToken">复制</el-button>
        </template>
      </el-input>
      <p class="muted" v-if="created?.expiresAt">到期时间：{{ created.expiresAt }}</p>
    </el-dialog>

    <AiModelDialog ref="modelDialogRef" />
    <EnvironmentSetupDialog :open="envSetupOpen" @update:open="onEnvOpenChange" />
  </div>
</template>

<style scoped lang="scss">
.st-page {
  max-width: 760px;
  padding: 20px 24px 40px;
}

/*
 * 宽度自适应两列：按卡片实际可用宽度排，而不是按视口宽度。
 * 右侧「策略智能体」展开时主区只剩 ~700px，若仍按视口 ≥1200 强行两列，
 * 「外观」「同步与提醒」会被压到 300px 以内，标题和单选按钮挤成竖排。
 * 单卡最小 420px：够放下「标题 + 说明 + 一排单选」，放不下就自动回落单列。
 */
.st-body {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr));
  gap: 0 18px;
  align-items: stretch;
}

.st-body > * {
  min-width: 0;
}

.st-body > .span-2 {
  grid-column: 1 / -1;
}

@media (min-width: 1200px) {
  .st-page {
    max-width: 1180px;
  }

  /*
   * 同步与提醒这张卡五行开关，撑得比左列「外观」高出一大截，
   * 两列并排时左列下面就空出一块。宽屏把这五行摊成两小列，卡高直接砍半，
   * 左列空白基本消失；窄屏（默认单列）仍按行堆，一行一句读着更顺。
   */
  .sync-rows {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 18px;
  }

  /*
   * 第五行「补传周期」只有一行输入框，落在左半格会让右下角空着一格。
   * 让它跨两列，和其它四行（左标题右开关）保持同一套读法。
   */
  .sync-rows > .st-row:nth-child(5) {
    grid-column: 1 / -1;
  }
}

.st-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;

  h2 {
    margin: 0;
    font-size: var(--kk-font-size-title);
    color: var(--kk-text-primary);
  }
}

.st-sub {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.st-card {
  container-type: inline-size;
  margin-bottom: 14px;
  overflow: hidden;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

@container (max-width: 340px) {
  .st-card .st-row {
    gap: 10px;
  }

  .st-card .row-action {
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
  }

  .st-card .dc-list {
    grid-template-columns: 1fr;
  }
}

.st-card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 16px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
  border-bottom: 1px solid var(--kk-border-card);

  .st-pill {
    margin-left: auto;
  }
}

.st-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  padding: 12px 16px;

  & + .st-row {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

.row-main {
  flex: 1;
  min-width: 0;
}

.row-title {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.row-desc {
  margin-top: 3px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.55;
  color: var(--kk-text-muted);
}

.row-action {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;

  .el-button + .el-button {
    margin-left: 0;
  }
}

.st-pill {
  padding: 1px 9px;
  font-size: var(--kk-font-size-xs);
  line-height: 18px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-card-sm);
}

.pill--ok {
  color: var(--el-color-success);
  border-color: var(--kk-a-x4caf50-400);
}

.pill--warn {
  color: var(--el-color-warning);
  border-color: var(--kk-a-xe0a458-400);
}

.pill--error {
  color: var(--el-color-danger);
  border-color: var(--kk-a-xe5484d-400);
}

.pill--muted {
  color: var(--kk-text-muted);
  border-color: var(--kk-border-card);
}

.st-advanced {
  margin-bottom: 14px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  overflow: hidden;

  :deep(.el-collapse-item__header) {
    height: auto;
    padding: 11px 16px;
    font-size: var(--kk-font-size-body);
    font-weight: 600;
    line-height: 1.4;
    color: var(--kk-text-primary);
    background: var(--kk-bg-card);
    border-bottom-color: var(--kk-border-card);
  }

  :deep(.el-collapse-item__wrap) {
    background: var(--kk-bg-card);
    border-bottom: none;
  }

  :deep(.el-collapse-item__content) {
    padding: 0 16px 14px;
  }
}

.adv-title {
  margin-right: 8px;
}

.adv-hint {
  font-size: var(--kk-font-size-xs);
  font-weight: 400;
  color: var(--kk-text-muted);
}

.adv-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 0;
  border-bottom: 1px solid var(--kk-a-xffffff-045);
}

.adv-block {
  padding-top: 12px;
}

.adv-block + .adv-block {
  margin-top: 12px;
  border-top: 1px solid var(--kk-a-xffffff-045);
}

.adv-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: var(--kk-font-size-sm);
  font-weight: 600;
  color: var(--kk-text-secondary);
}

.adv-login-tip {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--kk-a-xffffff-045);
}

/* 云端区块读不到数据时的空态：结论 + 地址 + 重试，别只甩一行接口原文 */
.adv-empty {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 14px;
  border-radius: var(--kk-radius-control);
  background: var(--kk-a-xffffff-030);
  border: 1px solid var(--kk-a-xffffff-070);
}

.adv-empty .row-title {
  font-size: var(--kk-font-size-body);
}

.adv-empty .row-desc {
  margin-top: 2px;
  line-height: 1.5;
}

.mcp-tag {
  margin-left: 8px;
  font-weight: 400;
}

/* 自检结论：连不上时用警示色，正常时保持次要色 */
.mcp-result {
  margin-top: 2px;
  line-height: 1.5;
}

.mcp-result.is-bad {
  color: var(--kk-warning);
}

.st-memory {
  margin-top: 22px;
}

/* 支持作者 */
.sponsor-card {
  border-color: var(--kk-border-card);
}

.sponsor-note {
  margin: 0 0 16px;
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.65;
  color: var(--kk-text-muted);
}

.sponsor-grid {
  display: flex;
  justify-content: center;
  gap: 24px;
  flex-wrap: wrap;
}

.sponsor-item {
  margin: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;

  figcaption {
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-secondary);
  }
}

.sponsor-qr {
  width: 188px;
  height: 188px;
  border-radius: var(--kk-radius-md);
  border: 1px solid var(--kk-border-card);
  background: var(--kk-bg-card);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.sponsor-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.sponsor-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  color: var(--kk-text-muted);
}

.sp-placeholder-tip {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
}

.sp-placeholder-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.sponsor-footnote {
  margin: 16px 0 0;
  font-size: var(--kk-font-size-dense-sm);
  line-height: 1.6;
  color: var(--kk-text-faint, var(--kk-text-muted));
  text-align: center;
}

.health-cell {
  display: flex;
  align-items: center;
  gap: 4px;
}

.ch-name {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
}

.ch-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.muted {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.token-table {
  margin: 10px 0 12px;
}

.token-create {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.tok-name {
  width: 220px;
}

.tok-days {
  width: 110px;
}

/* 设置同步状态（F09）：三态之一，禁止把"本机生效"画成"已同步" */
.sync-pill--local {
  color: var(--kk-text-muted);
  border-color: var(--kk-border-card);
}

.sync-pill--syncing {
  color: var(--kk-text-secondary, var(--kk-text-muted));
}

.sync-pill--synced {
  color: var(--kk-success);
}

.sync-pill--dirty {
  color: var(--kk-warn);
}

.sync-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border-card);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sync-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--kk-text-faint, var(--kk-text-muted));
}

.sync-dot--synced {
  background: var(--kk-success);
}

.sync-dot--dirty {
  background: var(--kk-warn);
}

.sync-state {
  color: var(--kk-text-secondary, var(--kk-text-muted));
}

.sync-at {
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.sync-private {
  margin-left: auto;
  color: var(--kk-text-faint, var(--kk-text-muted));
}

/* 数据能力：12 项能力两列铺开，避免设置页被一条长竖列拉得过高 */
.dc-hint {
  color: var(--el-color-warning);
}

.dc-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  border-top: 1px solid var(--kk-border-card);
}

.dc-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);

  &:nth-child(odd) {
    border-right: 1px solid var(--kk-a-xffffff-045);
  }

  &:nth-child(n + 3) {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

.dc-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--kk-text-muted);
}

.dc-dot--ok {
  background: var(--el-color-success);
}

.dc-dot--warn {
  background: var(--el-color-warning);
}

.dc-dot--error {
  background: var(--el-color-danger);
}

.dc-label {
  flex: none;
  color: var(--kk-text-primary);
  white-space: nowrap;
}

.dc-source {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--kk-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dc-state {
  flex: none;
  color: var(--kk-text-muted);
}

.dc-state--ok {
  color: var(--el-color-success);
}

.dc-state--warn {
  color: var(--el-color-warning);
}

.dc-state--error {
  color: var(--el-color-danger);
}

@media (max-width: 720px) {
  .dc-list {
    grid-template-columns: 1fr;
  }

  .dc-row:nth-child(odd) {
    border-right: none;
  }

  .dc-row:nth-child(n + 2) {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

/* 数据能力明细：行内只看状态，内容/最近成功/失败原因放悬停，避免一行塞成小作文 */
.dc-help-btn {
  margin-left: auto;
  font-size: var(--kk-font-size-sm);
}

.dc-card--focus {
  box-shadow: 0 0 0 2px var(--kk-color-primary, var(--el-color-primary));
  transition: box-shadow 0.3s ease;
}

.dc-planned-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  cursor: pointer;
  background: transparent;
  border: none;
  border-top: 1px solid var(--kk-border-card);

  &:hover {
    color: var(--kk-text-secondary);
  }
}

.dc-planned-chevron {
  transition: transform 0.2s ease;

  &.is-open {
    transform: rotate(180deg);
  }
}

.dc-list--planned {
  opacity: 0.72;
}

.dc-dot--muted {
  background: var(--kk-text-muted);
}

.dc-note {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
}

/* 涨/平/跌 三段堆叠条：只表达占比，不加图例——下面一行文字给家数 */
.mw-bars {
  display: flex;
  gap: 2px;
  height: 6px;
  margin: 8px 0 6px;
  border-radius: var(--kk-radius-3xs);
  overflow: hidden;
  background: var(--kk-bg-sunken);
}

.mw-seg {
  display: block;
  height: 100%;
}

.mw-seg--up {
  background: var(--kk-finance-up);
}

.mw-seg--flat {
  background: var(--kk-text-muted);
}

.mw-seg--down {
  background: var(--kk-finance-down);
}

.mw-text {
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
}

.mw-text--muted {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

.dc-pop {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: var(--kk-font-size-sm);
}

.dc-pop-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.dc-pop-name {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.dc-pop-id {
  padding: 1px 6px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  background: var(--kk-bg-card-hover);
  border-radius: var(--kk-radius-2xs);
}

.dc-pop-state {
  margin-left: auto;
}

.dc-pop-desc {
  margin: 0;
  line-height: 1.6;
  color: var(--kk-text-secondary);
}

.dc-pop-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 12px;

  div {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  span {
    font-size: var(--kk-font-size-xs);
    color: var(--kk-text-muted);
  }

  b {
    font-weight: 500;
    color: var(--kk-text-primary);
    word-break: break-word;
  }
}

.dc-pop-error {
  margin: 0;
  line-height: 1.5;
  color: var(--el-color-danger);
}

.dc-pop-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.dc-help {
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--kk-text-secondary);

  section + section {
    margin-top: 18px;
  }

  h4 {
    margin: 0 0 6px;
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }

  p {
    margin: 0 0 8px;
  }

  ul {
    margin: 0;
    padding-left: 18px;
  }

  li {
    margin-bottom: 4px;
  }
}
</style>

