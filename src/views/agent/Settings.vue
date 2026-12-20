<script setup lang="ts">
// 个人端「设置」：只放用户真正需要配置的项（模式/账号、AI 模型、本机环境、外观），
// 服务端渠道、接入令牌、MCP 等低频能力收进「高级设置」，默认折叠，避免首屏噪音。
import { ref, computed, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Setting, Tools, Star, VideoPlay } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useSettingsStore } from '@/stores/settings'
import { useAgentModelStore } from '@/stores/agent'
import { useChatStore } from '@/stores/chat'
import { SPONSOR_CARDS } from '@/constants/sponsor'
import { syncMcpMode } from '@/agent/runtime'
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
  type DataQualityResponse,
  type DataStoreResponse,
  type AdjustCheckResponse,
  type MarketBreadthResponse,
  type MarketTurnoverResponse
} from '@/api/modules/data-capability'
import { adjustHeadline } from '@/utils/adjust-check'
import { calendarSourceLabel, calendarSyncOutcome } from '@/utils/calendar-source'
import { invoke, isTauri } from '@/composables/useTauri'
import { engineContractState } from '@/utils/engine-contract'
import { resolveRuntimeView } from '@/utils/settings-runtime'
import { dataStoreTone as storeToneView } from '@/utils/data-caps-view'
import { spaceLabelText } from '@/utils/user-space'
import { marketStatusText } from '@/utils/personal-workbench'
import AiModelDialog from '@/components/ai-gen/AiModelDialog.vue'
import GuestDataAdoptDialog from '@/components/business/GuestDataAdoptDialog.vue'
import { useGuestDataAdopt } from '@/composables/useGuestDataAdopt'
import { useCapabilitySummary } from '@/composables/useCapabilitySummary'
import { adoptEntryDesc, adoptProbeFeedback } from '@/utils/standalone-adopt'
import MemoryPanel from '@/views/agent/components/MemoryPanel.vue'
import EnvironmentSetupDialog from '@/components/business/EnvironmentSetupDialog.vue'
import SettingsPreferencesCards from './components/SettingsPreferencesCards.vue'
import LocalDataStoreCard from './components/LocalDataStoreCard.vue'
import DataCapabilityCard from './components/DataCapabilityCard.vue'
import SettingsAdvancedSection from './components/SettingsAdvancedSection.vue'
import type { CapActionKey } from '@/utils/capability-action'
import ClearLocalDataDialog from '@/components/business/ClearLocalDataDialog.vue'
import { clearLocalPersistedData } from '@/utils/clear-local-data'

const router = useRouter()
const route = useRoute()
const user = useUserStore()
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

/** 运行环境展示状态机：纯推导下沉 utils，页面只持有原始 ref 与加载器（B3-4-3a） */
const runtimeView = computed(() =>
  resolveRuntimeView({
    health: health.value,
    choice: choice.value,
    runtimeLoading: runtimeLoading.value,
    engineIdle: engineIdle.value,
    healthReachable: healthReachable.value,
    desktopShell,
    contract: contract.value,
    runtimeError: runtimeError.value,
  })
)
const runtimeTone = computed(() => runtimeView.value.tone)
const runtimeLabel = computed(() => runtimeView.value.label)
const runtimeDetail = computed(() => runtimeView.value.detail)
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
  import_file: () => openDataImport('fundamental.report')
}

/** 上游已按能力行给出动作 key，这里只负责执行对应 runner */
function runCapAction(key: CapActionKey, cap: CapabilityItem) {
  const run = key === 'import_file' ? () => openDataImport(cap.id) : CAP_ACTION_RUNNERS[key]
  run()
}

// 从工作台 chip 跳过来：滚到能力卡片并短暂高亮，避免用户落地后找不到
const capCardRef = ref<InstanceType<typeof DataCapabilityCard> | null>(null)
const capCardFocus = ref(false)

function focusCapabilityCard() {
  if (route.query.focus !== 'data-capability') return
  void nextTick(() => {
    window.setTimeout(() => {
      capCardRef.value?.scrollIntoView()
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
const dataStoreTone = computed(() => storeToneView(dataStoreError.value, dataStoreInfo.value?.summary))

onBeforeUnmount(() => {
  if (dataCapsTimer) clearTimeout(dataCapsTimer)
})

const spaceLabel = computed(() => spaceLabelText(user.spaceType, user.isStandalone))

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
    <DataCapabilityCard
      ref="capCardRef"
      :data-caps="dataCaps"
      :data-caps-loading="dataCapsLoading"
      :data-caps-probing="dataCapsProbing"
      :data-caps-error="dataCapsError"
      :gate-on="settingsStore.isOn('data.gate')"
      :probe-auto-on="settingsStore.isOn('data.probe.auto')"
      :public-sources-on="settingsStore.isOn('data.public_sources')"
      :settings-saving="settingsStore.saving"
      :market-breadth="marketBreadth"
      :market-turnover="marketTurnover"
      :market-loading="marketLoading"
      :focus="capCardFocus"
      @refresh="loadDataCaps(true)"
      @reprobe="reprobeDataCaps"
      @toggle-data="toggleDataSwitch"
      @fetch-market="loadMarket(true)"
      @cap-action="runCapAction"
    />
    <!-- 本地数据仓（P2）：断网回测有没有数、哪些数据降级过 -->
    <LocalDataStoreCard
      :data-store-tone="dataStoreTone"
      :data-store-info="dataStoreInfo"
      :data-store-error="dataStoreError"
      :data-store-syncing="dataStoreSyncing"
      :data-store-loading="dataStoreLoading"
      :data-deriving="dataDeriving"
      :adjust-checking="adjustChecking"
      :adjust-check-result="adjustCheckResult"
      :calendar-info="calendarInfo"
      :calendar-source-text="calendarSourceText"
      :calendar-syncing="calendarSyncing"
      :data-store-coverage="dataStoreCoverage"
      :data-store-events="dataStoreEvents"
      :data-store-gaps="dataStoreGaps"
      v-model:data-import-open="dataImportOpen"
      :data-import-capability="dataImportCapability"
      @sync-local-bars="syncLocalBars"
      @open-data-import="openDataImport"
      @load-data-store="loadDataStore"
      @derive-limit-pool="deriveLocalLimitPool"
      @derive-profile="deriveLocalProfile"
      @derive-adj-factor="deriveLocalAdjFactor"
      @check-forward="checkForward"
      @sync-calendar="syncCalendar"
      @imported="onDataImported"
    />
    <SettingsPreferencesCards
      :toggle-setting="toggleSetting"
      :change-interval="changeInterval"
      :retry-setting-sync="retrySettingSync"
      :restore-default-settings="restoreDefaultSettings"
    />
    <SettingsAdvancedSection />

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

/* 设置同步状态（F09）：三态之一，禁止把"本机生效"画成"已同步" */
</style>

