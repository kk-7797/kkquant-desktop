<script setup lang="ts">
// 渠道管理 —— 数据源跟随会话模式（在线模式走服务端，与网页端同一套探测结果）：
//   · 单机：/api/health（行情 FQGate + 本机交易端）+ /api/trade-channels（各通道 PreGate 与启用前置）
//   · 在线：/quant/broker/channels（各券商适配器健康）+ /quant/broker/trade-channels（服务端透传引擎就绪明细）
//   · 在线但服务端不可达：回退本机探测，并在页头标注"未与服务端同步"及原因
// 界面上仍只做"看得见 + 看得懂"：每条阻断原因配可执行的修法。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getLocalTradeChannels,
  getLocalTradeConfig,
  getLocalFqgateStatus,
  launchLocalFqgate,
  setLocalTradeConfig,
  type LocalHealth,
  type LocalChannelEnablement,
  type LocalFqgateStatus
} from '@/api/modules/local'
import { brokerApi } from '@/api/modules/broker'
import { useUserStore } from '@/stores/user'
import { useEngineStatus } from '@/composables/useEngineStatus'
import {
  allowLiveSwitchText,
  channelGateLabel,
  channelLiveAllowedText,
  channelPregateLabel,
  channelReadyLabel,
  channelReadyTone,
} from '@/utils/channel-labels'

const userStore = useUserStore()

const source = ref<'local' | 'server' | 'fallback'>('local')
const sourceLabel = computed(() =>
  source.value === 'server' ? '服务端 · 与网页端同步' : source.value === 'fallback' ? '本机引擎（未同步）' : '本机引擎'
)

/** 统一行模型：本机与服务端返回结构不同，但界面只认这一份 */
interface ChannelRow {
  code: string
  label: string
  planned: boolean
  pregateStatus?: string
  liveAllowed: boolean
  gateReady: boolean
  gateEnforced: boolean
  enablement: LocalChannelEnablement
  notes?: string
  /** 引擎探测明细（同花顺选中账户、登录态等）：有就展示，避免"只说不可用" */
  details?: Record<string, unknown>
}

// 在线模式走服务端探测，不订阅本机引擎单例（避免无谓的 /api/health）
const engine = useEngineStatus({ enabled: userStore.isStandalone })
const health = ref<LocalHealth | null>(null)
const rows = ref<ChannelRow[]>([])
/** 服务端探测摘要（适配器 + 券商通道健康 + 服务端自身阻断） */
const serverProbe = ref<{
  adapterName: string
  ok: boolean
  unreachable: boolean
  blockers: string[]
  brokerChannels: { name: string; available: boolean }[]
} | null>(null)

const loading = ref(false)
const probing = ref(false)
const lastError = ref('')
const fallbackReason = ref('')
const updatedAt = ref('')

/**
 * 服务端说 unreachable 时的本机直连复核。
 *
 * 事故背景（2026-11-26）：Java 网关探 127.0.0.1:18788 报 `quant-desk 不可达: null`，
 * 但同一时刻本机 `GET /api/trade-channels`、`GET /api/health` 都是 200 —— 是服务端
 * 探测器超时（它探的 /api/health 是慢端点，要连带探行情端与交易端）。客户端照实
 * 转述这条结论，用户在渠道页看到红字"不可达"，而底部状态条同时显示"行情可用"，
 * 两个自相矛盾的结论出现在一个屏幕上。
 *
 * 修法：服务端 unreachable 时客户端自己直连一次引擎；能通就把结论降级成
 * "服务端探测超时、本机实际可达"，不再把误报当故障展示。
 */
const localCross = ref<{ ok: boolean; channels: number; error: string; rows: ChannelRow[] } | null>(null)

/** 行情状态三态：ok=已连接 / degraded=服务端误报、待复核 / off=确实未连接 */
const marketState = computed<'ok' | 'degraded' | 'off'>(() => {
  if (source.value === 'server') {
    if (!serverProbe.value) return 'off'
    if (serverProbe.value.unreachable) return localCross.value?.ok ? 'degraded' : 'off'
    return availableBrokerChannels.value > 0 ? 'ok' : 'off'
  }
  return health.value?.market?.online ? 'ok' : 'off'
})
const marketOnline = computed(() => marketState.value === 'ok')
const marketStateText = computed(() =>
  marketState.value === 'ok' ? '行情已连接' : marketState.value === 'degraded' ? '行情待复核（服务端探测超时）' : '行情未连接'
)
const marketError = computed(() => {
  if (source.value === 'server') {
    if (!serverProbe.value) return '服务端未返回通道探测结果'
    if (serverProbe.value.unreachable) {
      if (localCross.value?.ok) {
        return `服务端探不到本机引擎（unreachable），但本机直连复核通过：/api/trade-channels 返回 ${localCross.value.channels} 条通道。这条结论是服务端探测超时的误报，不代表通道不可用。`
      }
      return '服务端连不上量化引擎（服务端 unreachable）'
    }
    if (!availableBrokerChannels.value) return '服务端没有任何可用券商适配器'
    return ''
  }
  return health.value?.market?.error ? String(health.value.market.error) : ''
})
const marketBase = computed(() => String(health.value?.market?.base_url ?? ''))
const traderOnline = computed(() => Boolean(health.value?.trader?.online))
const traderSessions = computed(() => {
  const s = health.value?.trader?.sessions
  return Array.isArray(s) ? s.length : 0
})
const localTraderConnected = computed(() => Boolean(health.value?.local_trader?.connected))
const localTraderProcess = computed(() => Boolean(health.value?.local_trader?.process_running))
const availableBrokerChannels = computed(() => (serverProbe.value?.brokerChannels ?? []).filter((c) => c.available).length)

const BLOCKER_HINTS: Record<string, string> = {
  token_missing:
    '程序化下单入口需要 QD_CHANNEL_TOKEN；没配时 /api/order/channel 一律 503（人工下单不受影响）。本客户端会自动生成令牌，出现此提示说明引擎未经桌面壳启动',
  allow_live_off: 'FQGate 通道默认只预演：在本卡片打开「实盘发包」开关后才会真正发包',
  pregate_blocked: '先把交易客户端登录好并确认它能查询；PreGate 查不到委托/持仓时通道不会放行'
}

/**
 * 三个标签统一走 utils/channel-labels：桌面端没接的通道（qmt / paper）
 * 以前同时出现「规划中」「不可用」「PreGate：未实现 / 不可用」，同一件事说三遍。
 */
function channelLabelInput(c: ChannelRow) {
  return {
    planned: c.planned,
    pregateStatus: c.pregateStatus,
    ready: c.enablement?.ready,
    liveAllowed: c.liveAllowed,
    gateEnforced: c.gateEnforced,
  }
}

/** 引擎探测到的"同花顺当前选中账户"（client/state 的 selectedAccountName） */
function traderAccount(c: ChannelRow): string {
  const v = c.details?.selectedAccount
  return typeof v === 'string' ? v : ''
}

function traderLoggedIn(c: ChannelRow): boolean {
  return Boolean(c.details?.loggedIn)
}

function blockerCodes(c: ChannelRow): string[] {
  return (c.enablement?.blocker_codes ?? []).filter((x) => !!x)
}

function blockers(c: ChannelRow): string[] {
  return (c.enablement?.blockers ?? []).filter((x) => !!x)
}

function warnings(c: ChannelRow): string[] {
  return (c.enablement?.warnings ?? []).filter((x) => !!x)
}

function readyText(c: ChannelRow): string {
  return channelReadyLabel(channelLabelInput(c))
}

function readyType(c: ChannelRow): 'success' | 'warning' | 'danger' | 'info' {
  return channelReadyTone(channelLabelInput(c))
}

function pregateText(c: ChannelRow): string {
  return channelPregateLabel(channelLabelInput(c))
}

/** 「实盘放行」一格：只说"否"会跟下面的「实盘发包 已开启」互相打脸，把卡在哪写出来 */
function liveAllowedText(c: ChannelRow): string {
  return channelLiveAllowedText(channelLabelInput(c))
}

/** FQGate 发包开关的状态说明：开启 ≠ 会下单，PreGate 没就绪时引擎照样拦 */
function allowLiveText(c: ChannelRow): string {
  return allowLiveSwitchText({ ...channelLabelInput(c), enabled: allowLive.value })
}

/** 「契约闸门」一格：桌面端没接入的通道没有闸门，这一格留空不显示 */
function gateText(c: ChannelRow): string {
  return channelGateLabel(channelLabelInput(c))
}

/**
 * 一句话结论 + 首要动作。
 *
 * 引擎返回的 blocker 是给开发看的（QD_CHANNEL_TOKEN、host_limited、pregate_blocked…），
 * 用户看到"在线"却不知道实盘为什么不能选。这里按 PreGate 状态与 blocker 码归纳成
 * 「卡在哪 + 下一步做什么」，技术原文仍保留在下方可展开的明细里。
 */
function channelConclusion(c: ChannelRow): { tone: 'ok' | 'warn' | 'bad'; title: string; action: string } {
  if (c.planned) {
    return {
      tone: 'warn',
      title: '桌面端还没接入这个通道',
      action: '现在能用的是 FQGate 插件交易和 guling-trader 主通道；这个通道接入后才会出现在可选列表里',
    }
  }
  if (c.enablement?.ready) {
    return { tone: 'ok', title: '已就绪，可以启动实盘', action: '到「策略运行」页启动；实盘会用真实资金下单' }
  }
  const status = c.pregateStatus || ''
  const codes = blockerCodes(c)
  if (status === 'login_required') {
    return { tone: 'bad', title: '交易客户端还没登录', action: '打开交易客户端登录，确认能看到委托 / 持仓，再点右上「重新探测」' }
  }
  if (status === 'query_blocked') {
    return {
      tone: 'bad',
      title: '交易客户端的查询被卡住了',
      action: '在交易端手动查一次委托 / 持仓；若提示上一笔下单未完成，等它结束后再点「重新探测」'
    }
  }
  if (status === 'not_available') {
    return { tone: 'bad', title: '这个通道暂时不可用', action: '换用 FQGate 插件或 guling-trader 通道' }
  }
  if (codes.includes('token_missing')) {
    return {
      tone: 'bad',
      title: '程序化下单还没配置令牌',
      action: '配置 QD_CHANNEL_TOKEN（未配置时下单接口会直接拒绝；在交易端人工下单不受影响）'
    }
  }
  if (codes.includes('allow_live_off')) {
    return { tone: 'warn', title: '目前只预演，不会真实发包', action: '需要真实成交时，在本卡片打开「实盘发包」开关（会先要求确认）' }
  }
  return { tone: 'bad', title: '有阻断项，暂时不能启动实盘', action: '展开下方「技术明细」按原因逐项处理，再点「重新探测」' }
}

/** 没有任何通道就绪时，在行情源面板补一句：行情在线 ≠ 交易就绪 */
const noReadyChannel = computed(() => rows.value.length > 0 && rows.value.every((r) => !r.enablement?.ready))

// --- fqgate 实盘发包开关（仅单机模式；在线模式结论由服务端下发，本机开关不适用） ---
const allowLive = ref(false)
const allowLiveEnvLocked = ref(false)
const allowLiveBusy = ref(false)
/** 引擎没有 /api/trade-config（旧引擎或未随桌面壳启动）时隐藏开关，免得点了报错 */
const allowLiveSupported = computed(() => (source.value === 'local' || source.value === 'fallback') && tradeConfigAvailable.value)
const tradeConfigAvailable = ref(true)

async function loadTradeConfig() {
  try {
    const cfg = await getLocalTradeConfig()
    allowLive.value = Boolean(cfg?.allowLive)
    allowLiveEnvLocked.value = Boolean(cfg?.envOverride)
    tradeConfigAvailable.value = true
  } catch {
    tradeConfigAvailable.value = false
  }
}

// --- FQGate 一键启动（仅单机模式；FQGate 是外部网关，引擎不会替它自动启动） ---
const fqgateStatus = ref<LocalFqgateStatus | null>(null)
const launchingFqgate = ref(false)
const fqgateNotice = ref('')

/** 进程态优先用状态接口的实时值，health 里的那份是随 10s 轮询刷新的兜底 */
const fqgateProcess = computed(
  () => Boolean(fqgateStatus.value?.process_running ?? health.value?.local_fqgate?.process_running)
)
const fqgateExePath = computed(() => fqgateStatus.value?.exe_path || health.value?.local_fqgate?.exe_path || '')

async function loadFqgateStatus() {
  try {
    fqgateStatus.value = await getLocalFqgateStatus()
  } catch {
    // 旧引擎没有这个端点：按钮照常可用，失败时再提示
    fqgateStatus.value = null
  }
}

/** 拉起后轮询行情：FQGate 冷启动 + 人工登录后健康端点才会 200，一步到位不现实 */
async function waitMarketAfterLaunch() {
  for (let i = 0; i < 6; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 3000))
    await loadFqgateStatus()
    await engine.refreshNow()
    health.value = engine.health.value
    if (health.value?.market?.online) {
      ElMessage.success('行情已连接')
      fqgateNotice.value = ''
      return
    }
  }
  fqgateNotice.value = 'FQGate 已启动，但行情仍未连上：请在它的窗口里完成同花顺登录后点「重新探测」'
}

async function startFqgate() {
  if (launchingFqgate.value) return
  launchingFqgate.value = true
  fqgateNotice.value = ''
  try {
    const r = await launchLocalFqgate()
    fqgateStatus.value = {
      ok: r.ok,
      exe_path: r.exe_path ?? fqgateStatus.value?.exe_path ?? null,
      process_running: r.reason === 'already_running' ? true : Boolean(r.running),
      last_action: r.message || ''
    }
    if (r.reason === 'exe_not_found') {
      fqgateNotice.value = '没找到 FQGate.exe：先安装本体，或用环境变量 QD_FQGATE_EXE_PATH 指定 exe 路径'
      ElMessage.warning(fqgateNotice.value)
      return
    }
    if (r.reason === 'already_running') {
      fqgateNotice.value = 'FQGate 进程已在运行；行情没连上通常是还没登录同花顺账号'
      ElMessage.info(fqgateNotice.value)
      return
    }
    if (!r.ok) {
      fqgateNotice.value = r.message || 'FQGate 启动失败'
      ElMessage.error(fqgateNotice.value)
      return
    }
    fqgateNotice.value = '已启动 FQGate，请在弹出的窗口登录同花顺；登录后行情约 10–20 秒连上'
    ElMessage.success('已启动 FQGate.exe')
    await waitMarketAfterLaunch()
  } catch (e) {
    fqgateNotice.value = (e as Error)?.message || '启动失败，请确认本机引擎已启动'
    ElMessage.error(fqgateNotice.value)
  } finally {
    launchingFqgate.value = false
  }
}

async function onToggleAllowLive(next: boolean) {
  if (allowLiveEnvLocked.value) {
    allowLive.value = !next
    ElMessage.warning('引擎被环境变量 QD_FQGATE_TRADE_ALLOW_LIVE 钉住，界面开关不生效；如需改动请先移除该环境变量')
    return
  }
  if (next) {
    try {
      await ElMessageBox.confirm(
        '打开后，FQGate 通道的策略运行与下单请求会提交到真实券商账户，使用真实资金，成交不可撤销。确认继续？',
        '开启实盘发包',
        { type: 'warning', confirmButtonText: '确认开启', cancelButtonText: '先用预演', confirmButtonClass: 'el-button--danger' }
      )
    } catch {
      allowLive.value = false
      return
    }
  }
  allowLiveBusy.value = true
  try {
    await setLocalTradeConfig(next)
    allowLive.value = next
    ElMessage.success(next ? '实盘发包已开启（即时生效，重启后保持）' : '已切回只预演模式')
    // allow_live 即时生效：重探让卡片结论与 blocker 列表立刻对齐
    void load(true)
  } catch (e) {
    allowLive.value = !next
    ElMessage.error((e as Error)?.message || '设置失败，请确认本机引擎已启动')
  } finally {
    allowLiveBusy.value = false
  }
}

async function loadLocal(force: boolean) {
  // B5：health 与常规通道状态改为订阅全局单例，只有 force 探测才直连绕过缓存
  const t = force ? await getLocalTradeChannels(true) : { channels: engine.channels.value as never[] }
  health.value = engine.health.value
  serverProbe.value = null
  rows.value = (t?.channels ?? []).map((c) => ({
    code: c.spec?.code || '',
    label: c.spec?.label || c.spec?.code || '未命名通道',
    planned: c.spec?.desktop_supported === false,
    pregateStatus: c.pregate?.status,
    liveAllowed: Boolean(c.pregate?.live_allowed),
    gateReady: Boolean(c.contract_gate_ready),
    gateEnforced: Boolean(c.contract_gate_enforced),
    enablement: (c.enablement ?? {}) as LocalChannelEnablement,
    notes: c.spec?.notes,
    details: (c.pregate?.details ?? {}) as Record<string, unknown>
  }))
}

async function loadServer() {
  const [probe, brokerChannels] = await Promise.all([brokerApi.getTradeChannels(), brokerApi.getChannels()])
  health.value = null
  serverProbe.value = {
    adapterName: String(probe?.adapterName ?? '—'),
    ok: Boolean(probe?.ok),
    unreachable: Boolean(probe?.unreachable),
    blockers: (probe?.blockers ?? []).filter((b) => !!b),
    brokerChannels: (brokerChannels ?? []).map((c) => ({ name: c.name, available: Boolean(c.available) }))
  }
  // 服务端说不可达时，客户端自己直连复核一次，避免把服务端超时误报当故障展示
  if (serverProbe.value.unreachable) await crossCheckLocal()
  else localCross.value = null
  rows.value = (probe?.channels ?? []).map((c) => {
    const pre = (c.pregate ?? {}) as { status?: string; detail?: string; live_allowed?: boolean; details?: Record<string, unknown> }
    return {
      code: c.spec?.code || c.spec?.name || '',
      label: c.spec?.name || c.spec?.code || '未命名通道',
      planned: false,
      pregateStatus: pre.status,
      liveAllowed: Boolean(pre.live_allowed),
      gateReady: Boolean(c.contract_gate_ready),
      gateEnforced: Boolean(c.contract_gate_enforced),
      enablement: (c.enablement ?? {}) as LocalChannelEnablement,
      notes: pre.detail,
      details: pre.details ?? {}
    }
  })
  // 服务端超时但本机可达：用本机明细兜住通道卡片，页面不再是一片空
  if (serverProbe.value.unreachable && localCross.value?.ok) rows.value = localCross.value.rows
}

/** 直连本机引擎复核（只读 /api/trade-channels?force=true，不带任何副作用写入） */
async function crossCheckLocal() {
  try {
    const t = await getLocalTradeChannels(true)
    const list = (t?.channels ?? []) as Array<{
      spec?: { code?: string; label?: string; desktop_supported?: boolean; notes?: string }
      pregate?: { status?: string; live_allowed?: boolean; details?: Record<string, unknown> }
      contract_gate_ready?: boolean
      contract_gate_enforced?: boolean
      enablement?: LocalChannelEnablement
    }>
    localCross.value = {
      ok: true,
      channels: list.length,
      error: '',
      // 服务端探测超时时，通道卡片用本机这份明细兜住，否则页面只剩"交易通道（0）"
      rows: list.map((c) => ({
        code: c.spec?.code || '',
        label: c.spec?.label || c.spec?.code || '未命名通道',
        planned: c.spec?.desktop_supported === false,
        pregateStatus: c.pregate?.status,
        liveAllowed: Boolean(c.pregate?.live_allowed),
        gateReady: Boolean(c.contract_gate_ready),
        gateEnforced: Boolean(c.contract_gate_enforced),
        enablement: (c.enablement ?? {}) as LocalChannelEnablement,
        notes: c.spec?.notes,
        details: (c.pregate?.details ?? {}) as Record<string, unknown>
      }))
    }
  } catch (e) {
    localCross.value = { ok: false, channels: 0, error: (e as Error)?.message || '本机引擎未响应', rows: [] }
  }
}

async function load(force = false) {
  if (force) probing.value = true
  else loading.value = true
  lastError.value = ''
  fallbackReason.value = ''
  try {
    if (!userStore.isStandalone) {
      try {
        await loadServer()
        source.value = 'server'
        updatedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
        if (force) ElMessage.success('已请求服务端重新探测')
        return
      } catch (e) {
        fallbackReason.value = (e as Error)?.message || '服务端不可达'
        source.value = 'fallback'
      }
    } else {
      source.value = 'local'
    }
    await loadLocal(force)
    updatedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    if (force) ElMessage.success('已重新探测通道')
  } catch (e) {
    lastError.value = (e as Error)?.message || '读取通道状态失败，先确认本机引擎已启动'
  } finally {
    loading.value = false
    probing.value = false
  }
}

// B5：单例刷新后跟随更新本机行，不再自己起定时器；
// 在线模式走服务端探测，绝不能被本机单例覆盖（否则服务端结论被本地旧数据顶掉）
watch(
  () => engine.lastUpdatedAt.value,
  () => {
    if (userStore.isStandalone && !probing.value) void loadLocal(false)
  }
)

onMounted(() => {
  void load()
  void loadTradeConfig()
  if (userStore.isStandalone) void loadFqgateStatus()
})

onUnmounted(() => {
  engine.dispose()
})
</script>

<template>
  <div class="channels-page">
    <div class="head">
      <div>
        <h2>
          渠道管理
          <span class="source" :class="source">{{ sourceLabel }}</span>
        </h2>
        <p class="sub">
          {{
            source === 'server'
              ? '在线模式：通道能力与阻断原因由服务端 /quant/broker 下发（与网页端同一套结果），桌面端不再单独探测，避免两端说法不一致。'
              : '单机模式：行情走 FQGate，交易走 guling-trader / FQGate 插件。不可用时给的是能照着做的修法，不是一句"不可用"。'
          }}
        </p>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load()">刷新</el-button>
        <el-button size="small" type="primary" :loading="probing" @click="load(true)">重新探测</el-button>
      </div>
    </div>

    <el-alert
      v-if="fallbackReason"
      type="warning"
      :closable="false"
      show-icon
      :title="`未与服务端同步：${fallbackReason}（当前显示本机探测结果，网页端的通道状态可能与此不同）`"
      class="note"
    />
    <el-alert
      v-if="source === 'server' && serverProbe?.unreachable && localCross?.ok"
      type="warning"
      :closable="false"
      show-icon
      title="服务端探测超时（误报）：本机引擎实际可达"
      :description="`服务端探不到本机引擎，但客户端直连 /api/trade-channels 正常返回 ${localCross.channels} 条通道——多半是服务端探测超时（它探的 /api/health 要连带探行情端与交易端）。点「重新探测」可重试；持续误报需在服务端放宽探测超时或改探轻量端点。`"
      class="note"
    />
    <el-alert v-if="lastError" type="warning" :closable="false" show-icon :title="lastError" class="note" />

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">行情源</span>
        <span class="dot" :class="marketState === 'ok' ? 'on' : marketState === 'degraded' ? 'warn' : 'off'" />
        <span class="state-text">{{ marketStateText }}</span>
        <span v-if="updatedAt" class="panel-note">更新于 {{ updatedAt }}</span>
      </div>

      <div v-if="source === 'server'" class="kv-grid">
        <div class="kv"><label>探测来源</label><b>服务端 /quant/broker</b></div>
        <div class="kv"><label>券商适配器</label><b>{{ serverProbe?.adapterName || '—' }}</b></div>
        <div class="kv">
          <label>引擎可达</label>
          <b v-if="!serverProbe?.unreachable">{{ serverProbe?.ok ? '可达' : '未知' }}</b>
          <b v-else-if="localCross?.ok">服务端超时 · 本机可达</b>
          <b v-else>不可达</b>
        </div>
        <div class="kv">
          <label>券商通道</label>
          <b>{{ availableBrokerChannels }} / {{ serverProbe?.brokerChannels.length ?? 0 }} 可用</b>
        </div>
        <div class="kv"><label>通道明细</label><b>{{ rows.length }} 条</b></div>
        <div class="kv"><label>同步口径</label><b>与网页端一致</b></div>
      </div>

      <div v-else class="kv-grid">
        <div class="kv"><label>行情服务</label><b>FQGate</b></div>
        <div class="kv"><label>地址</label><b>{{ marketBase || '—' }}</b></div>
        <div class="kv"><label>状态</label><b>{{ marketOnline ? '在线' : '离线' }}</b></div>
        <div class="kv"><label>FQGate 进程</label><b>{{ fqgateProcess ? '运行中' : '未运行' }}</b></div>
        <div class="kv"><label>本机交易端进程</label><b>{{ localTraderProcess ? '运行中' : '未运行' }}</b></div>
        <div class="kv"><label>交易端连接</label><b>{{ localTraderConnected ? '已连接' : '未连接' }}</b></div>
        <div class="kv"><label>受控端会话</label><b>{{ traderOnline ? `在线 ${traderSessions} 个` : '离线' }}</b></div>
      </div>

      <div v-if="source !== 'server' && !marketOnline" class="fqgate-start">
        <el-button size="small" type="primary" plain :loading="launchingFqgate" @click="startFqgate">
          启动 FQGate.exe
        </el-button>
        <span class="fqgate-path">{{ fqgateExePath ? `已定位：${fqgateExePath}` : '未定位到 FQGate.exe' }}</span>
        <span v-if="fqgateNotice" class="fqgate-notice">{{ fqgateNotice }}</span>
      </div>

      <div v-if="source === 'server' && (serverProbe?.blockers.length || serverProbe?.brokerChannels.length)" class="blockers">
        <span
          v-for="(b, i) in serverProbe?.blockers ?? []"
          :key="'sb-' + i"
          class="blocker-line"
          :class="{ muted: marketState === 'degraded' }"
        >
          · 服务端探测原文：{{ b }}
        </span>
        <span
          v-for="c in serverProbe?.brokerChannels ?? []"
          :key="'bc-' + c.name"
          class="blocker-line"
          :class="{ muted: !c.available }"
        >
          · 券商通道 {{ c.name }}：{{ c.available ? '可用' : '不可用' }}
        </span>
        <span v-if="marketState === 'degraded' && localCross?.ok" class="hint-line">
          本机直连复核：/api/trade-channels 正常返回 {{ localCross.channels }} 条通道（引擎在线），下面的通道卡片以本机复核为准。
        </span>
      </div>

      <div v-if="source !== 'server' && marketError" class="blockers">
        <span class="blocker-line">· {{ marketError }}</span>
        <span class="hint-line">修法：点上方「启动 FQGate.exe」直接拉起（客户端不会替你启动它），再在它的窗口里登录同花顺，然后点「重新探测」</span>
      </div>
      <div v-else-if="source === 'server' && marketError && marketState !== 'degraded'" class="blockers">
        <span class="blocker-line">· {{ marketError }}</span>
        <span class="hint-line">修法：先确认服务端与量化引擎（quant-desk）连通、并在服务端配好券商适配器后，再点「重新探测」。</span>
      </div>

      <p v-if="noReadyChannel" class="market-note">
        行情在线只代表能取到行情，不代表能下单；能不能启动实盘，看下面「交易通道」每张卡的结论。
      </p>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">交易通道（{{ rows.length }}）</span>
        <span v-if="marketState === 'degraded'" class="panel-note">服务端探测超时，以下通道为本机直连复核结果</span>
        <span v-else class="panel-note">「可启动实盘」= PreGate 就绪且启用前置全部满足</span>
      </div>
      <div class="channel-list">
        <div v-for="c in rows" :key="c.code || c.label" class="channel-card">
          <div class="channel-top">
            <div class="channel-name">
              <b>{{ c.label }}</b>
              <span class="code">{{ c.code }}</span>
            </div>
            <el-tag size="small" :type="readyType(c)" effect="light">{{ readyText(c) }}</el-tag>
          </div>

          <div class="channel-meta">
            <span>PreGate：{{ pregateText(c) }}</span>
            <span>实盘放行：{{ liveAllowedText(c) }}</span>
            <span v-if="gateText(c)">契约闸门：{{ gateText(c) }}</span>
          </div>

          <div v-if="traderAccount(c)" class="channel-meta" :class="{ warn: !traderLoggedIn(c) }">
            <span>交易客户端选中账户：{{ traderAccount(c) }}</span>
            <span>登录态：{{ traderLoggedIn(c) ? '已登录' : '未登录' }}</span>
          </div>

          <div v-if="allowLiveSupported && c.code === 'fqgate'" class="allow-live-row" :class="{ on: allowLive }">
            <div class="al-text">
              <b>实盘发包</b>
              <span>{{ allowLiveText(c) }}</span>
            </div>
            <el-switch
              v-model="allowLive"
              :disabled="allowLiveBusy || allowLiveEnvLocked"
              :loading="allowLiveBusy"
              @change="(v: string | number | boolean) => onToggleAllowLive(Boolean(v))"
            />
          </div>

          <!-- guling 的实盘不由本页开关控制：受控端本身就是真实通道，dry_run 在受控端侧配置。
               这里显式说明，避免"没有开关=不支持实盘"的误读 -->
          <div v-else-if="c.code === 'guling'" class="allow-live-row" :class="{ on: c.liveAllowed }">
            <div class="al-text">
              <b>实盘发包</b>
              <span>
                guling 是受控端真实通道，不由本页开关控制（dry_run 在受控端配置）；
                只要 PreGate 就绪即可作为实盘通道，与 FQGate 二选一使用。
              </span>
            </div>
          </div>

          <div class="channel-summary" :class="channelConclusion(c).tone">
            <div class="cs-title">{{ channelConclusion(c).title }}</div>
            <div class="cs-action">下一步：{{ channelConclusion(c).action }}</div>
          </div>

          <div v-if="!blockers(c).length && !warnings(c).length && !c.notes" class="ok-line">没有阻断项</div>

          <details v-else class="raw-detail">
            <summary>技术明细（引擎原文）</summary>
            <div v-if="blockers(c).length" class="blockers">
              <span v-for="(b, i) in blockers(c)" :key="i" class="blocker-line">· {{ b }}</span>
              <span v-for="code in blockerCodes(c)" :key="'h-' + code" class="hint-line">
                修法（{{ code }}）：{{ BLOCKER_HINTS[code] || '按引擎返回的原因逐项检查配置' }}
              </span>
            </div>

            <div v-if="warnings(c).length" class="warns">
              <span v-for="(w, i) in warnings(c)" :key="'w-' + i">· {{ w }}</span>
            </div>

            <p v-if="c.notes" class="channel-notes">{{ c.notes }}</p>
          </details>
        </div>
        <div v-if="!rows.length && !loading" class="empty">
          {{
            source === 'server'
              ? (localCross && !localCross.ok
                  ? `服务端没有返回通道明细，直连本机引擎也失败：${localCross.error}`
                  : '服务端没有返回通道明细（/quant/broker/trade-channels 为空时也这样）')
              : '暂无通道（引擎未启动时也会为空）'
          }}
        </div>
      </div>
    </section>

    <p class="foot-note">
      <template v-if="source === 'server'">
        说明：在线模式的通道结论来自服务端 <code>/quant/broker/trade-channels</code>（服务端再向量化引擎取），
        与网页端同源；想改账户（名称 / 通道 / 初始资金）请到「账户管理」。
      </template>
      <template v-else>
        说明：通道能力与阻断原因都由本机引擎给出（/api/trade-channels），这里只做展示。
        想改账户（slot / 券商 / 资金账号）请到「账户管理」。
      </template>
    </p>
  </div>
</template>

<style scoped>
.channels-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  height: 100%;
  overflow: auto;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 0 0 4px;
    font-size: 18px;
  }

  .sub {
    margin: 0;
    color: var(--el-text-color-secondary);
    font-size: 12px;
    max-width: 760px;
    line-height: 1.6;
  }
}

.source {
  margin-left: 8px;
  padding: 1px 8px;
  border-radius: 12px;
  font-size: 11px;
  font-weight: 500;
  vertical-align: 2px;
  color: var(--el-color-info);
  border: 1px solid var(--el-border-color);

  &.server {
    color: var(--el-color-success);
    border-color: var(--el-color-success-light-5);
  }

  &.fallback {
    color: var(--el-color-warning);
    border-color: var(--el-color-warning-light-5);
  }
}

.head-actions {
  display: flex;
  gap: 8px;
}

.note {
  margin-bottom: 8px;
  align-items: flex-start;
}

/* 长文案（"未与服务端同步：没有权限访问该资源（当前显示本机探测结果…）"）在
   Element Plus 默认 24px 行高 + 单行盒里会被裁成半截，这里放宽行高并允许换行。 */
.note :deep(.el-alert__title) {
  font-size: 13px;
  line-height: 1.6;
  white-space: normal;
  word-break: break-word;
}

.note :deep(.el-alert__content) {
  padding-top: 2px;
}

.note :deep(.el-alert__description) {
  font-size: 12px;
  line-height: 1.6;
}

.panel {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  padding: 12px 14px;
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--kk-text-primary);
}

.panel-note {
  font-size: 11px;
  color: var(--kk-text-faint);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--el-color-info);

  &.on {
    background: var(--el-color-success);
  }

  &.warn {
    background: var(--el-color-warning);
  }

  &.off {
    background: var(--el-color-danger);
  }
}

.state-text {
  font-size: 12px;
  color: var(--kk-text-primary);
}

.kv-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.kv {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;

  label {
    font-size: 11px;
    color: var(--kk-text-faint);
  }

  b {
    font-size: 13px;
    color: var(--kk-text-primary);
  }
}

.blockers {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.fqgate-start {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px dashed var(--el-border-color);
  border-radius: 10px;
}

.fqgate-path {
  font-size: 11px;
  color: var(--kk-text-faint);
  word-break: break-all;
}

.fqgate-notice {
  flex-basis: 100%;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-color-warning);
}

.blocker-line {
  font-size: 12px;
  color: var(--el-color-danger);
  line-height: 1.6;

  &.muted {
    color: var(--kk-text-faint);
  }
}

.hint-line {
  font-size: 12px;
  color: var(--el-color-warning);
  line-height: 1.6;
}

.ok-line {
  font-size: 12px;
  color: var(--el-color-success);
  margin-top: 6px;
}

.channel-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 10px;
}

.channel-card {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.channel-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.channel-name {
  display: flex;
  align-items: center;
  gap: 6px;

  b {
    font-size: 13px;
  }

  .code {
    font-size: 11px;
    color: var(--kk-text-faint);
  }
}

.channel-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 11px;
  color: var(--el-text-color-secondary);

  &.warn {
    color: var(--el-color-warning);
  }
}

.allow-live-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;

  .al-text {
    display: flex;
    flex-direction: column;
    gap: 2px;

    b {
      font-size: 12px;
      color: var(--kk-text-primary);
    }

    span {
      font-size: 11px;
      color: var(--kk-text-faint);
      line-height: 1.5;
    }
  }

  &.on {
    border-color: rgba(239, 68, 68, 0.45);

    .al-text b {
      color: var(--el-color-danger);
    }
  }
}

.channel-summary {
  margin: 10px 0 8px;
  padding: 8px 10px 9px;
  border: 1px solid var(--kk-border-control);
  border-left-width: 3px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.06);

  .cs-title {
    font-size: 13px;
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  .cs-action {
    margin-top: 3px;
    font-size: 12px;
    line-height: 1.65;
    color: var(--el-text-color-secondary);
  }

  &.ok {
    border-color: rgba(34, 197, 94, 0.5);

    .cs-title {
      color: var(--el-color-success);
    }
  }

  &.warn {
    border-color: rgba(245, 158, 11, 0.5);

    .cs-title {
      color: var(--el-color-warning);
    }
  }

  &.bad {
    border-color: rgba(239, 68, 68, 0.5);

    .cs-title {
      color: var(--el-color-danger);
    }
  }
}

.raw-detail {
  margin-top: 6px;
  font-size: 11px;

  summary {
    cursor: pointer;
    color: var(--kk-text-faint);
    font-size: 11px;
    user-select: none;

    &:hover {
      color: var(--kk-text-primary);
    }
  }

  .blockers {
    margin-top: 6px;
  }
}

.market-note {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--kk-text-faint);
}

.warns {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 11px;
  color: var(--el-color-warning);
}

.channel-notes {
  margin: 0;
  font-size: 11px;
  color: var(--kk-text-faint);
  line-height: 1.6;
}

.empty {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  padding: 8px 0;
}

.foot-note {
  margin: 0;
  color: var(--kk-text-faint);
  font-size: 11px;
  line-height: 1.7;
}
</style>
