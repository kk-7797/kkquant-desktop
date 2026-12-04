/**
 * 引擎状态「单一事实源」（走查 B5 / B8，对应优化方案主题 3）。
 *
 * 走查实测：客户端空闲停在首页，30s 内引擎收到 16 次 /api/health + 4 次 /api/trust。
 * 原因是 6 个组件各自 setInterval 调 /api/health（慢端点，上游没起要 2.5–2.8s）。
 *
 * 本 composable 在模块级只保留一个定时器：
 * - 10s 轮询 health + trust + trade channels，所有订阅者共用同一份数据；
 * - 页面隐藏 / 窗口失焦降频到 60s，恢复可见立即刷新一次；
 * - 失败指数退避 10s → 20s → 40s，成功即复位；
 * - 暴露 lastUpdatedAt 与 detecting（B8 第三态「检测中」），供状态条区分
 *   「检测中 / 已连接 / 未连接」。
 */
import { computed, ref, type Ref } from 'vue'
import {
  getLocalHealth,
  getLocalTradeChannels,
  getLocalTrust,
  type LocalHealth,
  type LocalTradeChannel,
  type LocalTrust,
} from '@/api/modules/local'

const BASE_MS = 10_000
const HIDDEN_MS = 60_000
const MAX_BACKOFF_MS = 40_000

const health = ref<LocalHealth | null>(null)
const trust = ref<LocalTrust | null>(null)
const channels = ref<LocalTradeChannel[]>([])
const engineError = ref('')
const lastUpdatedAt = ref<number | null>(null)
/** B8：引擎健康但交易端 session 还没建链期间为 true，避免误报「未连接」 */
const detecting = ref(false)
/** 冷启动宽限期（30s）：引擎还在拉 Python/依赖，此时「未连接」是「正在启动」不是故障。
 *  初始为 true：首帧还没拿到 health 时也不能先闪一下「未连接」。 */
const warming = ref(true)
const WARMUP_GRACE_MS = 30_000

let timer: ReturnType<typeof setTimeout> | null = null
let subscribers = 0
let backoffMs = BASE_MS
let startedAt = 0
let visibleHandler: (() => void) | null = null
let blurHandler: (() => void) | null = null
let focusHandler: (() => void) | null = null

function pageActive(): boolean {
  if (typeof document === 'undefined') return true
  return !document.hidden && document.hasFocus()
}

function currentDelay(): number {
  if (!pageActive()) return HIDDEN_MS
  return backoffMs
}

/** 包成 Promise，避免某个 API 在测试替身里缺失时同步抛错拖垮整轮刷新 */
function safe<T>(exec: () => Promise<T>): Promise<T> {
  try {
    return exec()
  } catch (e) {
    return Promise.reject(e)
  }
}

async function tick(): Promise<void> {
  const [h, t, c] = await Promise.allSettled([
    safe(() => getLocalHealth()),
    safe(() => getLocalTrust()),
    safe(() => getLocalTradeChannels(false)),
  ])

  if (h.status === 'fulfilled') {
    health.value = h.value
    engineError.value = ''
    lastUpdatedAt.value = Date.now()
    warming.value = false
    // B8：引擎健康、行情也已就绪，只有 KKTrade 通道还在建链时才算「检测中」；
    // 行情都没连上就降级为「未连接」，避免把真正的离线误报成"正在连接"。
    const traderReady = Boolean(h.value.trader?.online && h.value.trader?.channel_healthy)
    const marketReady = Boolean(h.value.market?.online)
    detecting.value = marketReady && !traderReady
  } else {
    health.value = null
    engineError.value = h.reason instanceof Error ? h.reason.message : String(h.reason ?? '本机引擎未响应')
    detecting.value = Date.now() - startedAt < 30_000
    // 启动后 30s 内连不上，按「正在启动」处理：别在首屏吓得用户去改环境设置
    warming.value = Date.now() - startedAt < WARMUP_GRACE_MS
  }
  trust.value = t.status === 'fulfilled' ? t.value : null
  channels.value = c.status === 'fulfilled' ? (c.value.channels ?? []) : []
  schedule()
  // 下一次按退避拉长；成功即在上分支复位到 BASE_MS
  backoffMs = h.status === 'fulfilled' ? BASE_MS : Math.min(backoffMs * 2, MAX_BACKOFF_MS)
}

function schedule(): void {
  if (timer !== null) clearTimeout(timer)
  timer = setTimeout(() => void tick(), currentDelay())
}

function stop(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
  if (typeof document !== 'undefined') {
    if (visibleHandler) document.removeEventListener('visibilitychange', visibleHandler)
    if (blurHandler) window.removeEventListener('blur', blurHandler)
    if (focusHandler) window.removeEventListener('focus', focusHandler)
  }
  visibleHandler = null
  blurHandler = null
  focusHandler = null
}

function start(): void {
  startedAt = Date.now()
  if (typeof document !== 'undefined') {
    visibleHandler = () => {
      if (!document.hidden) void refreshNow()
      else schedule()
    }
    blurHandler = () => schedule()
    focusHandler = () => void refreshNow()
    document.addEventListener('visibilitychange', visibleHandler)
    window.addEventListener('blur', blurHandler)
    window.addEventListener('focus', focusHandler)
  }
  void tick()
}

/**
 * 仅供单测：彻底复位模块级单例状态。
 * 真实应用里组件每次 mount/unmount 都成对调用，不需要也不应调用它。
 */
export function resetEngineStatusForTest(): void {
  stop()
  subscribers = 0
  backoffMs = BASE_MS
  health.value = null
  trust.value = null
  channels.value = []
  engineError.value = ''
  lastUpdatedAt.value = null
  detecting.value = false
  warming.value = false
}

/** 立即刷新一次并重置退避（页面恢复可见、用户点刷新时调用） */
async function refreshNow(): Promise<void> {
  backoffMs = BASE_MS
  if (timer !== null) clearTimeout(timer)
  await tick()
}

/** 2.0.1 起没有「受控端会话」概念：通道+账户就绪折算成 1 个可下单通道。 */
const sessions = computed(() =>
  health.value?.trader?.online && health.value?.trader?.channel_healthy ? 1 : 0
)
const engineOnline = computed(() => health.value !== null)
const channelOnline = computed(() => Boolean(health.value?.trader?.online) && sessions.value > 0)

export function useEngineStatus(options: { enabled?: boolean } = {}) {
  const enabled = options.enabled !== false
  let disposed = false
  if (enabled) {
    subscribers += 1
    if (subscribers === 1) start()
  }

  const dispose = () => {
    if (disposed || !enabled) return
    disposed = true
    subscribers = Math.max(0, subscribers - 1)
    if (subscribers === 0) stop()
  }

  return {
    // 共享快照：调用方只读，不做本地写回（TS 侧用 Ref 类型避免 deep-readonly 与 API 类型冲突）
    health: health as Ref<LocalHealth | null>,
    trust: trust as Ref<LocalTrust | null>,
    channels: channels as Ref<LocalTradeChannel[]>,
    engineError: engineError as Ref<string>,
    lastUpdatedAt: lastUpdatedAt as Ref<number | null>,
    detecting: detecting as Ref<boolean>,
    warming: warming as Ref<boolean>,
    engineOnline,
    channelOnline,
    sessions,
    refreshNow,
    dispose,
  }
}
