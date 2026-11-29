/**
 * 游客本地离线 AI 请求层（PA-02）
 *
 * 直连本机 quant-desk（127.0.0.1:18788），不经过云端网关；必须携带
 * X-KK-Local-Token，由桌面运行时（Rust 侧）生成并透传给 Python 服务。
 * 游客态零出网：无 token 或云端不可达时，本层直接抛错，不回退到网关。
 */
import { platformFetch } from '@/config/server'
import { invoke } from '@tauri-apps/api/core'
import { ownerHeaders } from '@/config/ownerContext'
// 只读本机索引（localStorage），不带任何出网链路：单机模式导入本模块也不会拖进网关 axios
import { linkOfSlot } from '@/utils/account-claim'
import { toCloudStrategyCode } from '@/utils/cloudStrategyCode'
// 数据域判定（纯函数，无出网依赖）：补传白名单的唯一来源
import { linkedStrategyIds } from '@/config/dataDomain'
// 净值/委托分布与云端同构的类型（仅类型引用，运行时仍走本机 fetch）
import type { EquityCurve, OrderDist } from './workbench'

/** 本机 quant-desk 默认端口（F4：仅绑 127.0.0.1）。运行时优先端口被占用时会换随机端口，故实际地址按下方解析 */
export const LOCAL_AI_PORT = 18788
export const LOCAL_AI_BASE = `http://127.0.0.1:${LOCAL_AI_PORT}`

let tokenCache: string | null = null
let portCache: number | null = null

/** 读运行时信息的 invoke 上限：Rust 侧命令若卡住（线程 panic / 锁中毒），
 *  await 会永远不返回——首屏每个本机请求都先等它，界面就永远停在「未连接」。
 *  超时后按默认端口继续，至少让探活能打出去。 */
const INVOKE_TIMEOUT_MS = 3_000

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`invoke timeout (${ms}ms)`)), ms)
    p.then(
      (v) => {
        clearTimeout(timer)
        resolve(v)
      },
      (e) => {
        clearTimeout(timer)
        reject(e)
      }
    )
  })
}

/**
 * 本机库的归属上下文：单机模式与在线模式共用同一个 quant_desk.sqlite3，
 * 在线模式的请求必须带 X-Owner-Scope/X-Owner-Id，否则账号侧的建议/策略会落成
 * 单机行，表现为「工作台永远空、退出登录后反而看到自己的数据」。
 *
 * 值域与写入方都在 `@/config/ownerContext`（唯一写入口是 `stores/user.ts`）：
 * 这里只读，页面不再各自 setOwnerContext——多一处写入就多一种"首屏请求带错归属"的时序。
 * 对外发的是新模式值 `STANDALONE / ACCOUNT`，本机服务侧映射回存储值（见 scope.py）。
 */

/**
 * 实际端口以桌面运行时为准（runtime.rs 先试 18788，占用则随机空闲端口）。
 * 只写死 18788 时，端口冲突的机器上游客能力会整片失效。
 *
 * 这里刻意不缓存：运行时可能在首次启动失败后换端口（18788 处于 TIME_WAIT 时
 * Windows 上 bind 会失败），一旦缓存了旧端口，后续所有请求都会打到没人监听的
 * 端口上，界面就永远显示"引擎未连接"。
 */
export async function getLocalBase(): Promise<string> {
  try {
    const port = (await withTimeout(invoke('local_ai_port') as Promise<number>, INVOKE_TIMEOUT_MS)) as number
    if (typeof port === 'number' && port > 0 && port < 65536) {
      portCache = port
      return `http://127.0.0.1:${port}`
    }
  } catch {
    /* 非 Tauri 环境没有这个 command；或运行时响应超时，按默认端口继续 */
  }
  portCache = LOCAL_AI_PORT
  return LOCAL_AI_BASE
}

/** 从桌面运行时取本机 token（与 Python 服务 KK_LOCAL_TOKEN 一致） */
export async function getLocalToken(): Promise<string> {
  if (tokenCache !== null) return tokenCache
  try {
    tokenCache =
      ((await withTimeout(invoke('get_local_ai_token') as Promise<string>, INVOKE_TIMEOUT_MS)) as string) || ''
  } catch {
    tokenCache = ''
  }
  return tokenCache
}

/**
 * 运行环境自检（T16「安装失败有可定位日志」的可见入口）。
 * 引擎起不来时，用户不用翻 %APPDATA% 就能看到：用了哪个解释器、venv 在不在、
 * wheel 在不在、当前端口健康与否、日志多大。
 */
export async function diagnoseLocalRuntime(): Promise<string> {
  try {
    const text = (await invoke('diagnose_local_runtime')) as string
    return typeof text === 'string' && text.trim() ? text : '自检没有返回内容'
  } catch (e) {
    return `自检失败：${e instanceof Error ? e.message : String(e)}`
  }
}

/** 一键修复的阶段进度（Rust 侧经 runtime:repair-progress 事件推送） */
export interface RepairProgress {
  stage: 'stopping' | 'cleaning' | 'rebuilding' | 'done' | 'failed' | string
  message: string
}

/** 一键修复结果。detail 成功时为就绪地址，失败时为含运行环境自检的可定位信息。 */
export interface RepairResult {
  ok: boolean
  detail: string
}

/**
 * 一键修复本机运行环境：停引擎 → 删损坏 venv → 离线重建 → 重新拉起。
 *
 * 必须在 invoke 之前订阅事件：修复全程可能几分钟（首次离线装依赖），
 * Rust 侧按阶段推 `runtime:repair-progress`，界面据此显示当前进度而不是死转圈。
 * 非 Tauri 环境没有该命令，直接返回失败，由调用方展示。
 */
export async function repairLocalRuntime(
  onProgress?: (p: RepairProgress) => void
): Promise<RepairResult> {
  let unlisten: (() => void) | undefined
  try {
    const { listen } = await import('@tauri-apps/api/event')
    unlisten = await listen<RepairProgress>('runtime:repair-progress', (e) => {
      onProgress?.(e.payload)
    })
  } catch {
    /* 非 Tauri 环境没有事件 API，进度退化为无，不影响命令调用 */
  }
  try {
    const msg = (await invoke('repair_local_runtime')) as string
    return { ok: true, detail: String(msg) }
  } catch (e) {
    const reason = e instanceof Error ? e.message : String(e)
    return { ok: false, detail: reason }
  } finally {
    unlisten?.()
  }
}

/** 运行时当前状态（"ready on 127.0.0.1:18788｜端口 18788：健康"），拿不到返回空串 */
export async function getLocalRuntimeStatus(): Promise<string> {
  try {
    return ((await invoke('local_runtime_status')) as string) || ''
  } catch {
    return ''
  }
}

// --- 环境引导 / 依赖管理（Rust runtime.rs 命令）-------------------------------

export type PythonEnvMode = 'bundled' | 'custom'

export interface PythonChoiceInfo {
  mode: PythonEnvMode | string
  custom_path: string
  custom_path_exists: boolean
  bundled_exists: boolean
  venv_ready: boolean
  venv_base: string
  current_interpreter: string
  current_version: string
  runtime_status: string
}

export interface PythonProbeResult {
  ok: boolean
  version: string
  can_venv: boolean
  ready: boolean
  reason: string
}

export interface PipPackageInfo {
  name: string
  version: string
}

/** 环境选择 + 检测现状（向导第①步） */
export async function getPythonChoice(): Promise<PythonChoiceInfo | null> {
  try {
    return (await invoke('get_python_choice')) as PythonChoiceInfo
  } catch {
    return null
  }
}

/** 探测用户指定的 Python 解释器是否可用 */
export async function probePythonInterpreter(path: string): Promise<PythonProbeResult> {
  try {
    return (await invoke('probe_python_interpreter', { path })) as PythonProbeResult
  } catch (e) {
    return { ok: false, version: '', can_venv: false, ready: false, reason: (e as Error)?.message || String(e) }
  }
}

/** 落盘环境模式选择（bundled / custom） */
export async function setPythonChoice(mode: PythonEnvMode, customPath?: string): Promise<string> {
  return (await invoke('set_python_choice', { mode, customPath: customPath ?? null })) as string
}

/** 强制（重）建 venv 并启动引擎 */
export async function installLocalRuntime(): Promise<string> {
  return (await invoke('install_local_runtime')) as string
}

/** 本机 venv 已安装的包 */
export async function listInstalledPackages(): Promise<PipPackageInfo[]> {
  try {
    const list = (await invoke('list_installed_packages')) as PipPackageInfo[]
    return Array.isArray(list) ? list : []
  } catch {
    return []
  }
}

/** 随包离线可装的包名（wheels/ + wheels-extra/），用于标注预设是否可离线装 */
export async function listBundledWheels(): Promise<string[]> {
  try {
    const list = (await invoke('list_bundled_wheels')) as string[]
    return Array.isArray(list) ? list : []
  } catch {
    return []
  }
}

/** 受控安装额外依赖；source=bundled（离线 wheels-extra）或 online（受控镜像） */
export async function pipInstallPackages(names: string[], source: 'bundled' | 'online'): Promise<string> {
  return (await invoke('pip_install_packages', { names, source })) as string
}

/** 卸载额外依赖 */
export async function pipUninstallPackage(name: string): Promise<string> {
  return (await invoke('pip_uninstall_package', { name })) as string
}

/** 兜底重试次数与间隔：首次在线安装耗时较长时，只在后台重试，不打断用户 */
const RUNTIME_RETRY_MAX = 2
const RUNTIME_RETRY_DELAY_MS = 30_000

/**
 * 兜底启动本机引擎（B）。
 *
 * Rust setup 启动期已经自动拉起一次，这里只处理"那次没成功"的情况：
 * 端口还给上一个进程、首次在线安装被打断、或者用户在引擎报错后才打开应用。
 * 失败时把「运行环境自检」一并带回来，用户不用翻 %APPDATA% 就能知道
 * 到底是随包 python 缺失、wheels 为空，还是解释器缺依赖。
 */
export async function ensureLocalRuntimeOnce(): Promise<{ ok: boolean; detail: string }> {
  const status = await getLocalRuntimeStatus()
  if (status.includes('健康')) return { ok: true, detail: status }
  try {
    const msg = (await invoke('start_local_runtime')) as string
    return { ok: true, detail: String(msg) }
  } catch (e) {
    const reason = e instanceof Error ? e.message : String(e)
    const diag = await diagnoseLocalRuntime()
    return { ok: false, detail: `${reason}\n\n运行环境自检：\n${diag}` }
  }
}

/** 启动时兜底：失败后再后台重试两次，最终仍失败才把自检交回界面展示 */
export async function bootstrapLocalRuntime(): Promise<{ ok: boolean; detail: string }> {
  let last = await ensureLocalRuntimeOnce()
  for (let i = 0; i < RUNTIME_RETRY_MAX && !last.ok; i += 1) {
    await new Promise((r) => setTimeout(r, RUNTIME_RETRY_DELAY_MS))
    last = await ensureLocalRuntimeOnce()
  }
  return last
}

export interface LocalToolCall {
  name: string
  args: Record<string, unknown>
  result: string
  ok: boolean
  duration_ms: number
}

export interface LocalChatResp {
  reply: string
  tool_calls: LocalToolCall[]
  advice_card: null
}

/** 单机模式本地 AI 对话：仅 help/diagnose，不返回 advice_card */
export async function localChat(message: string): Promise<LocalChatResp> {
  const token = await getLocalToken()
  const base = await getLocalBase()
  const buildInit = (): RequestInit => ({
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-KK-Local-Token': token
    },
    body: JSON.stringify({ message, identity: 'standalone' })
  })
  let resp: Response
  try {
    resp = await platformFetch(`${base}/api/local/chat`, buildInit())
  } catch (e) {
    // 与 localJson 同一条兜底：先等引擎就绪（含在线模式的按需拉起），再重试一次
    if (!(await waitLocalEngineReady())) normalizeLocalError(e)
    try {
      resp = await platformFetch(`${base}/api/local/chat`, buildInit())
    } catch (e2) {
      normalizeLocalError(e2)
    }
  }
  if (!resp.ok) {
    let msg = `本地 AI 不可用 (${resp.status})`
    try {
      const j = (await resp.json()) as { detail?: unknown }
      if (j?.detail) msg = detailToText(j.detail)
    } catch {
      /* ignore */
    }
    throw new Error(msg)
  }
  return (await resp.json()) as LocalChatResp
}

/**
 * 通用本机请求：游客态所有能力都走这里。
 * 失败直接抛错，不回退云端网关——保证「零出网」这条口径不被悄悄破坏。
 */
/** 本机服务不可达时，fetch 只会抛 `Failed to fetch`；换成能直接执行的提示，并明确不回退云端 */
/**
 * 把后端 detail 转成人能读的一句话。
 * FastAPI 的 detail 可能是字符串、`{message}` 对象，或 422 的 `[{loc,msg}]` 数组；
 * 直接塞进 Error 会渲染成 "[object Object]"，等于什么都没说。
 */
function detailToText(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d) => detailToText(d)).filter(Boolean).join('；')
  }
  if (detail && typeof detail === 'object') {
    const obj = detail as { message?: unknown; msg?: unknown; loc?: unknown }
    if (typeof obj.message === 'string') return obj.message
    if (typeof obj.msg === 'string') {
      const loc = Array.isArray(obj.loc) ? obj.loc.join('.') : ''
      return loc ? `${loc}: ${obj.msg}` : obj.msg
    }
    try {
      return JSON.stringify(detail)
    } catch {
      return String(detail)
    }
  }
  return String(detail)
}

/** 本机接口的业务错误：带 HTTP 状态与后端原因码（nonce_expired / pin_wrong …） */
export class LocalApiError extends Error {
  status: number
  code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.name = 'LocalApiError'
    this.status = status
    this.code = code
  }
}

function normalizeLocalError(e: unknown): never {
  const raw = e instanceof Error ? e.message : String(e)
  // `error sending request for url (...)` 是 Rust reqwest 的措辞（桌面端 HTTP 走
  // tauri-plugin-http），浏览器侧才是 Failed to fetch；两者都要归一成同一句话。
  if (
    /Failed to fetch|NetworkError|Load failed|fetch failed|error sending request/i.test(raw)
  ) {
    throw new Error(
      `本机量化引擎（quant-desk）未连接。请先在桌面端启动本地服务（仅绑 127.0.0.1，端口由运行时分配）；单机模式的能力全部在本机运行，不会回退到云端网关。`
    )
  }
  throw e instanceof Error ? e : new Error(raw)
}
/** 引擎冷启动等待窗口：setup 后台起引擎、首次建 venv 时，首屏请求会撞上"连接被拒"。
 *  取 40s：装好依赖后启动一般 5-10s；首次 import onnxruntime 会慢一些，给足余量。 */
const ENGINE_WAIT_MAX_MS = 40_000
const ENGINE_POLL_MS = 1_200

/** 已确认引擎健康：之后不再等待，直接发请求 */
let engineReady = false
/** 进行中的等待（多个首屏请求共享同一次轮询，不各刷一遍 /api/health） */
let engineWait: Promise<boolean> | null = null
/** 本次会话是否已请求过"按需拉起引擎"（只踢一次，避免每个失败请求都去 spawn） */
let runtimeKickStarted = false
/** 上一次踢的时间：上一次没踢起来（环境缺依赖、用户正在装）时，冷却期后要允许再踢一次，
 *  否则用户修好环境还得重启客户端才能生效；60s 内不重复，避免每轮探活都 spawn。 */
let lastKickAt = 0
const KICK_COOLDOWN_MS = 60_000

function sleepMs(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

/**
 * 按需拉起本机引擎（在线模式的唯一入口）。
 *
 * 单机模式在启动期由 `Layout` → `bootstrapLocalRuntime()` 兜底拉起；在线模式刻意
 * **不在启动期起引擎**（默认吃云端算力，白起一个引擎只是占内存），于是"在线模式
 * 想在本机跑策略"这条 D2 承诺就没有人负责把引擎叫起来——本机请求只会等满 40s
 * 再报"引擎未连接"，用户也没有任何按钮可以补救。
 *
 * 所以把拉起动作放到请求层：探活失败时才踢，且只在本次会话踢一次。
 * 幂等性由 Rust 侧保证：`start_local_runtime` 发现端口上已有实例会直接返回
 * "already running"（见 `runtime.rs` 的 launch_inner），不会 spawn 第二个引擎去抢 sqlite。
 */
function kickLocalRuntime(): void {
  const now = Date.now()
  if (runtimeKickStarted && now - lastKickAt < KICK_COOLDOWN_MS) return
  runtimeKickStarted = true
  lastKickAt = now
  try {
    const p = invoke('start_local_runtime') as unknown as Promise<string>
    // 失败不外抛：探活循环自己会超时报错，这里再抛一次只会掩盖真实原因
    Promise.resolve(p).catch(() => {})
  } catch {
    // 浏览器预览等非 Tauri 环境没有这个命令，静默跳过
  }
}

/** 单次探活上限：/api/health 正常 0–3s 返回，超过 8s 视为该端口无响应。
 *  没有上限时，一个「监听但不应答」的僵尸端口会让共享的 engineWait 永不落地，
 *  后续每个本机请求都卡在同一处，界面永远停在「未连接」。 */
const PROBE_TIMEOUT_MS = 8_000

/** 探活方式与 Rust 侧 is_healthy 一致：/api/health 必须带 "ok":true */
async function probeLocalHealth(): Promise<boolean> {
  const base = await getLocalBase()
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), PROBE_TIMEOUT_MS)
  try {
    const resp = await platformFetch(`${base}/api/health`, { method: 'GET', signal: ctrl.signal })
    if (!resp.ok) return false
    const body = (await resp.json().catch(() => null)) as { ok?: boolean } | null
    return !!body?.ok
  } catch {
    return false
  } finally {
    clearTimeout(timer)
  }
}

async function waitLocalEngineReady(): Promise<boolean> {
  if (engineReady) return true
  if (!engineWait) {
    engineWait = (async () => {
      const deadline = Date.now() + ENGINE_WAIT_MAX_MS
      while (Date.now() < deadline) {
        if (await probeLocalHealth()) {
          engineReady = true
          return true
        }
        // 探活不通才踢：单机模式下启动期已经在起，这里多数情况是幂等命中；
        // 在线模式冷启动则靠这一脚把引擎叫起来（否则 D2 的"本机运行"无从谈起）
        kickLocalRuntime()
        await sleepMs(ENGINE_POLL_MS)
      }
      return false
    })().finally(() => {
      engineWait = null
    })
  }
  return engineWait
}

async function localJson<T>(path: string, init?: RequestInit): Promise<T> {
  const token = await getLocalToken()
  const base = await getLocalBase()
  const buildInit = (): RequestInit => ({
    ...init,
    headers: {
      'Content-Type': 'application/json',
      'X-KK-Local-Token': token,
      ...ownerHeaders(),
      ...((init?.headers as Record<string, string> | undefined) ?? {})
    }
  })
  let resp: Response
  try {
    resp = await platformFetch(`${base}${path}`, buildInit())
  } catch (e) {
    // 引擎冷启动（窗口先显示、引擎还在建 venv/装依赖）时，首屏请求必然"连接被拒"。
    // 这里先等它就绪再重试一次，只有真起不来才把错误交给界面 —— 否则用户一开客户端
    // 就看到整屏红字，明明几秒后引擎就好了。
    if (!(await waitLocalEngineReady())) normalizeLocalError(e)
    try {
      resp = await platformFetch(`${base}${path}`, buildInit())
    } catch (e2) {
      normalizeLocalError(e2)
    }
  }
  if (!resp.ok) {
    let msg = `本地引擎不可用 (${resp.status})`
    let code: string | undefined
    try {
      const j = (await resp.json()) as { detail?: unknown }
      if (j?.detail) {
        msg = detailToText(j.detail)
        if (j.detail && typeof j.detail === 'object') {
          const c = (j.detail as { code?: unknown }).code
          if (typeof c === 'string') code = c
        }
      }
    } catch {
      /* ignore */
    }
    throw new LocalApiError(msg, resp.status, code)
  }
  return (await resp.json()) as T
}

/** 内置策略模板（「建策略」下拉项来源） */
export interface LocalStrategyTemplate {
  name: string
  label: string
  description: string
  params: Record<string, unknown>
}

export function listLocalStrategyTemplates() {
  return localJson<{ count: number; templates: LocalStrategyTemplate[] }>('/api/strategy/templates')
}

/** 可回测的策略名（与后端 STRATEGIES 同源，避免下拉项被 400 拒） */
export function listLocalBacktestStrategies() {
  return localJson<{ strategies: string[] }>('/api/backtest/strategies')
}

export interface LocalBacktestResult {
  /** 后端回测失败时只回这个字段（行情/K 线不可用等），没有收益指标 */
  error?: string
  /** B9：失败历史记录带 status=failed，成功记录无此字段或为 ok */
  status?: 'failed' | 'ok' | string
  strategy: string
  bars: number
  initial_cash: number
  final_value: number
  pnl: number
  return_pct: number
  max_drawdown_pct: number
  trades: { total: number; won: number; lost: number; win_rate: number }
  /** 净值曲线不足 / 无波动 / 无回撤时后端回 null：这几项是"算不出来"，不是成绩 0 */
  annualized_return?: number | null
  sharpe_ratio?: number | null
  calmar_ratio?: number | null
  profit_loss_ratio?: number | null
  [key: string]: unknown
}

/** 本地回测（行情源不可用时后端回 503/501，按错误原样抛出） */
export function runLocalBacktest(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalBacktestResult>('/api/backtest', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 模拟盘账户摘要（本地 paper-trading 账本，游客态不落云端） */
export function getLocalPaperSummary() {
  return localJson<Record<string, unknown>>('/api/paper-trading/summary')
}

export interface LocalGenerateResp {
  ok: boolean
  sandbox?: Record<string, unknown> | null
  strategy?: { id?: string; name?: string; [key: string]: unknown } | null
  backtest?: LocalBacktestResult | null
  error?: string
}

/** 模板生成策略：沙箱校验 → 自动回测 → 保存，一步产出可回测结果 */
export function generateLocalStrategy(payload: {
  name: string
  template: string
  description?: string
  params?: Record<string, unknown>
  /** true 时后端生成完立刻跑一次回测（共享策略「本机复现回测」就靠这一步） */
  auto_backtest?: boolean
  backtest_market?: string
  backtest_code?: string
  backtest_count?: number
}) {
  return localJson<LocalGenerateResp>('/api/strategy/generate', {
    method: 'POST',
    body: JSON.stringify({ mode: 'template', ...payload })
  })
}

// --- 本地 AI 草稿（W5-2）与版本 diff（W5-3）----------------------------------
// 草稿由本机 quant-desk 确定性生成，不联网；认不出信号时后端回 422 + 可选表达方向。

export interface LocalAssumption {
  key: string
  label: string
  value: string
  required: boolean
  /** inferred=模型/默认值推断，user=用户给的值，missing=缺 */
  source: 'inferred' | 'user' | 'missing'
  hint: string
}

export interface LocalSandbox {
  passed: boolean
  errors: string[]
  warnings: string[]
}

export interface LocalDraft {
  ok: boolean
  intent: string
  intent_label: string
  template: string
  name: string
  code: string
  explanation: string
  params: Record<string, unknown>
  sandbox: LocalSandbox
  assumptions: LocalAssumption[]
  missing: string[]
  notes: string[]
  backtest: { market: string; code: string; count: number }
}

export interface LocalDraftSaveResp {
  ok: boolean
  sandbox: LocalSandbox
  strategy: LocalStrategy | null
  assumptions?: Record<string, string>
  warnings?: string[]
  missing?: string[]
  error?: string
}

/** 认不出信号的草稿请求：带后端的澄清问题，不生成任何策略 */
export class LocalDraftClarifyError extends LocalApiError {
  questions: string[]
  constructor(message: string, questions: string[]) {
    super(message, 422)
    this.name = 'LocalDraftClarifyError'
    this.questions = questions
  }
}

export function draftLocalStrategy(payload: {
  prompt: string
  market?: string
  symbol?: string
  timeframe?: string
  params?: Record<string, unknown>
  assumptions?: Record<string, string>
}) {
  return localJson<LocalDraft>('/api/strategy/draft', {
    method: 'POST',
    body: JSON.stringify(payload)
  }).catch((e: unknown) => {
    // 422 的 detail 是 {questions, recognized}，localJson 只留了字符串，这里还原问题列表
    if (e instanceof LocalApiError && e.status === 422) {
      try {
        const parsed = JSON.parse(e.message) as { questions?: string[] }
        if (Array.isArray(parsed?.questions)) {
          throw new LocalDraftClarifyError(parsed.questions.join('；'), parsed.questions)
        }
      } catch (inner) {
        if (inner instanceof LocalDraftClarifyError) throw inner
      }
    }
    throw e
  })
}

export function saveLocalStrategyDraft(payload: {
  prompt: string
  name?: string
  description?: string
  code?: string
  params?: Record<string, unknown>
  assumptions: Record<string, string>
  tags?: string[]
}) {
  return localJson<LocalDraftSaveResp>('/api/strategy/draft/save', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

export interface LocalStrategyVersion {
  strategy_id: string
  version: number
  code: string
  params: Record<string, unknown>
  created_at: string
}

export function listLocalStrategyVersions(id: string) {
  return localJson<{ count: number; items: LocalStrategyVersion[] }>(
    `/api/strategy/${encodeURIComponent(id)}/versions`
  )
}

export interface LocalDiffItem {
  key: string
  label: string
  old: unknown
  new: unknown
  changed: boolean
  group: 'params' | 'assumptions' | 'meta'
  restorable: boolean
}

export interface LocalVersionDiff {
  strategy_id: string
  from_version: number
  to_version: number
  params: LocalDiffItem[]
  code_changed: boolean
  code_lines: { kind: '+' | '-' | ' '; text: string }[]
  code_truncated: boolean
  restorable: boolean
  restorable_reason: string
  changed_count: number
}

export function diffLocalStrategyVersions(id: string, fromVersion: number, toVersion?: number) {
  const q = new URLSearchParams({ from_version: String(fromVersion) })
  if (toVersion) q.set('to_version', String(toVersion))
  return localJson<LocalVersionDiff>(
    `/api/strategy/${encodeURIComponent(id)}/versions/diff?${q.toString()}`
  )
}

export interface LocalRollbackResult {
  ok: boolean
  strategy: LocalStrategy | null
  applied: string[]
  skipped: string[]
  params: Record<string, unknown>
  code: string
  sandbox: LocalSandbox | null
  error: string
}

/** 逐项回滚：只恢复选中项，生成新版本（不回写历史） */
export function rollbackLocalStrategyItems(id: string, fromVersion: number, keys: string[]) {
  return localJson<LocalRollbackResult>(
    `/api/strategy/${encodeURIComponent(id)}/versions/rollback-items`,
    { method: 'POST', body: JSON.stringify({ from_version: fromVersion, keys }) }
  )
}

/** 整版回滚：把当前策略整体恢复到某个版本（逐项回滚做不了时的退路） */
export function rollbackLocalStrategy(id: string, version: number) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/rollback`, {
    method: 'POST',
    body: JSON.stringify({ version })
  })
}

// --- 回测与解释（W5-4）-----------------------------------------------------
// 解释里的每个数字都由后端从报告取值后注入，`verification` 是事后回报告的核对结果。

export interface LocalExplainPoint {
  key: string
  text: string
  refs: string[]
}

export interface LocalExplainCheck {
  key: string
  label: string
  verdict: 'ok' | 'warn' | 'unknown'
  detail: string
  refs: string[]
}

export interface LocalBacktestExplanation {
  strategy_id: string
  backtest_id: string
  generated_at: string
  has_report: boolean
  /** fqgate / trader_fallback / offline_sample；空表示旧报告没记来源 */
  market_source?: string
  metrics: LocalExplainPoint[]
  sample: LocalExplainPoint[]
  overfitting: LocalExplainCheck[]
  failure_conditions: LocalExplainPoint[]
  limits: string[]
  verification: { total: number; verified: number; unverified: string[]; passed: boolean }
}

/** 对已存策略跑一次回测并落库（行情不可用时 ok=false + error，不假造结果） */
export function runLocalStrategyBacktest(
  id: string,
  payload?: { market?: string; code?: string; count?: number; cash?: number; commission?: number }
) {
  return localJson<{
    ok: boolean
    backtest_id?: string
    backtest: LocalBacktestResult | null
    /** offline_sample 表示断网时用了随包样例行情，不是真实行情 */
    market_source: string | null
    /** 实际使用的标的（留空时由策略自带标的解析） */
    code?: string
    error: string | null
  }>(`/api/strategy/${encodeURIComponent(id)}/backtest/run`, {
    method: 'POST',
    body: JSON.stringify(payload ?? {})
  })
}

/** 解释一次回测（缺省取最新一次）；没跑过回测后端回 404 */
export function explainLocalBacktest(id: string, backtestId?: string) {
  return localJson<LocalBacktestExplanation>(`/api/strategy/${encodeURIComponent(id)}/explain`, {
    method: 'POST',
    body: JSON.stringify(backtestId ? { backtest_id: backtestId } : {})
  })
}

// --- 回测稳健性（内置策略：过拟合 / 参数扫描 / 组合）------------------------
// 这三个端点只接受后端内置策略名（/api/backtest/strategies），不接受本机策略 id。

export interface LocalOverfitResult {
  /** 样本不足时后端只回这个字段 */
  error?: string
  in_sample?: {
    bars: number
    return_pct: number
    max_drawdown_pct: number
    sharpe_ratio: number | null
  }
  out_sample?: {
    bars: number
    return_pct: number
    max_drawdown_pct: number
    sharpe_ratio: number | null
  }
  overfit_score?: number
  is_overfit?: boolean
  warning?: string
}

export interface LocalSweepRow {
  params: Record<string, number>
  return_pct: number
  max_drawdown_pct: number
  sharpe_ratio: number | null
  win_rate: number
  final_value: number
}

export interface LocalPortfolioSymbol {
  market?: string
  code: string
  weight: number
}

export interface LocalPortfolioResult {
  strategy: string
  symbols: string[]
  weights: Record<string, number>
  initial_cash: number
  final_value: number
  pnl: number
  return_pct: number
  correlation: Record<string, Record<string, number>>
  per_symbol: Record<string, {
    final_value: number
    return_pct: number
    max_drawdown_pct: number
    trades: number
  }>
  equity_curve: Array<{ date: string; value: number }>
}

/** 过拟合检测：样本内/样本外分割（内置策略） */
export function runLocalOverfit(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalOverfitResult>('/api/backtest/overfit', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 参数网格扫描（内置策略；不传 grid 时后端用默认 fast/slow 网格） */
export function runLocalParamSweep(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<{ count: number; results: LocalSweepRow[] }>('/api/backtest/sweep', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 多标的组合回测（权重按传入值归一化） */
export function runLocalPortfolioBacktest(payload: {
  symbols: LocalPortfolioSymbol[]
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalPortfolioResult>('/api/backtest/portfolio', {
    method: 'POST',
    body: JSON.stringify({ count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

// --- 风控应急（本机引擎）------------------------------------------------------
// 四个动作都由 quant-desk 的 EmergencyService 兜底（冷却 + 幂等），前端只负责二次确认。

export interface LocalEmergencyAuditEntry {
  at?: string
  action?: string
  channel?: string
  result?: unknown
  [key: string]: unknown
}

function emergencyPost(path: string) {
  return localJson<Record<string, unknown>>(`/api/emergency/${path}`, {
    method: 'POST',
    body: '{}'
  })
}

/** 一键全停：停止所有运行中的策略实例 */
export function emergencyAllStop() {
  return emergencyPost('all-stop')
}

/**
 * 一键全平：``channel=fqgate`` 时只对取得到最新价的标的下限价单，
 * 取不到价的标的会跳过并计入 ``no_price``，绝不猜价。
 */
export function emergencyAllClose(channel = 'fqgate') {
  return localJson<Record<string, unknown>>(
    `/api/emergency/all-close?channel=${encodeURIComponent(channel)}`,
    { method: 'POST', body: '{}' }
  )
}

/** 撤销全部未成交委托 */
export function emergencyCancel(channel = 'fqgate') {
  return localJson<Record<string, unknown>>(
    `/api/emergency/cancel?channel=${encodeURIComponent(channel)}`,
    { method: 'POST', body: '{}' }
  )
}

/** 收紧风控阈值 */
export function emergencyTighten() {
  return emergencyPost('tighten')
}

/** 应急操作审计日志（新的在前，由后端决定） */
export function getEmergencyAudit() {
  return localJson<{ log: LocalEmergencyAuditEntry[] }>('/api/emergency/audit')
}

// --- AI 推理 / 风险扫描 / 行情细粒度（W2 能力接线，2026-11-18）---------------
// 契约以 quant-desk app.py 为准：/api/ai/predict L1035、/api/ai/risk-scan L1047、
// /api/market/depth L1115、/tick L1126、/intraday L1144、/search-symbols L1165。
// 三条纪律：① 503（行情不可用）由 localJson 归一化后抛错，UI 显示明确原因，禁止占位数字；
//           ② 风险扫描返回 enabled=false 时前端隐藏面板而非显示空图；
//           ③ 全部沿用 ownerHeaders，保证个人/企业空间归属不串。

export interface LocalAIPredictResult {
  market: string
  code: string
  [key: string]: unknown
}

/** 单标的 AI 预测（返回结构随模型版本变化，故保留扩展字段） */
export function aiPredict(req: {
  market?: string
  code: string
  count?: number
  horizon?: number
  base_pct?: number
}) {
  return localJson<LocalAIPredictResult>('/api/ai/predict', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', ...req })
  })
}

export interface LocalRiskItem {
  code: string
  risk?: number
  suggested_pct?: number
  [key: string]: unknown
}

export interface LocalRiskScanResult {
  enabled: boolean
  items: LocalRiskItem[]
  summary?: Record<string, unknown>
  [key: string]: unknown
}

/**
 * 组合风险扫描。风险模型未启用时后端返回 enabled=false，
 * 调用方据此隐藏面板，不要渲染空图或全 0 占位。
 */
export function aiRiskScan(req: { symbols: string[]; base_pct?: number; max_symbols?: number }) {
  return localJson<LocalRiskScanResult>('/api/ai/risk-scan', {
    method: 'POST',
    body: JSON.stringify(req)
  })
}

/** 五档盘口：后端 503 表示行情不可用，禁止用上一次价格冒充实时 */
export function marketDepth(securities: unknown[]) {
  return localJson<{ source: string; data: unknown }>('/api/market/depth', {
    method: 'POST',
    body: JSON.stringify({ securities })
  })
}

/** 逐笔快照 */
export function marketTick(market: string, code: string) {
  return localJson<{ source: string; data: unknown }>('/api/market/tick', {
    method: 'POST',
    body: JSON.stringify({ market, code })
  })
}

/** 分时数据 */
export function marketIntraday(market: string, code: string) {
  return localJson<{ source: string; data: unknown }>('/api/market/intraday', {
    method: 'POST',
    body: JSON.stringify({ market, code })
  })
}

/** 标的搜索（回测选标的用）；行情不可用时抛错，不返回空列表伪装"无结果" */
export function marketSearchSymbols(pattern: string, needMarket?: string) {
  return localJson<Record<string, unknown>>('/api/market/search-symbols', {
    method: 'POST',
    body: JSON.stringify({ pattern, need_market: needMarket })
  })
}

/** 告警规则 CRUD（后端 /api/alerts/rules 已实现；列表与启用态供 AlertCenter 规则 tab 使用） */
export function listAlertRules() {
  return localJson<{ count: number; rules: Record<string, unknown>[] }>('/api/alerts/rules')
}

export function saveAlertRule(rule: Record<string, unknown>) {
  return localJson<Record<string, unknown>>('/api/alerts/rules', {
    method: 'POST',
    body: JSON.stringify(rule)
  })
}

export function deleteAlertRule(ruleId: string) {
  return localJson<Record<string, unknown>>(`/api/alerts/rules/${encodeURIComponent(ruleId)}`, {
    method: 'DELETE'
  })
}

// --- 个人端工作台 / 状态条（W1-2 / W1-3）-------------------------------------
// 契约以 quant-desk 实测为准（2026-11-09 本机起服务逐个校验）：
// 行情不可用时 /api/health 的 market.online=false 且带 error，不返回任何价格。

export interface LocalMarketHealth {
  online: boolean
  error?: string
  base_url?: string
  [key: string]: unknown
}

export interface LocalHealth {
  ok: boolean
  /**
   * 引擎能力契约版本（quant_desk/api/app.py 的 API_CONTRACT）。
   * 打包运行时包比源码旧一代时这里会缺字段或小于 2，客户端据此提示「引擎需更新」。
   */
  api_contract?: number
  market: LocalMarketHealth
  trader: { online: boolean; sessions: unknown[] }
  risk?: Record<string, unknown>
  local_trader?: { connected?: boolean; process_running?: boolean; last_action?: string }
  /** FQGate 本机进程态：区分"没装/没启动"与"进程在但行情没连（未登录）" */
  local_fqgate?: {
    exe_path?: string | null
    process_running?: boolean | null
    last_action?: string
    last_error?: string | null
  }
}

/** 本机引擎 + 行情 + 执行通道健康（状态查询，行情不可用时 online=false 而非报错） */
export function getLocalHealth() {
  return localJson<LocalHealth>('/api/health')
}

export interface LocalTrust {
  current_level: string
  target_level: string
  dry_run: boolean
  days_elapsed: number
  days_needed: number
  win_rate: number
  win_rate_needed: number
  samples: number
  samples_needed: number
  incidents: number
  can_upgrade: boolean
  blockers: string[]
}

/** 信任阶梯（L0-L4）：状态条展示当前/下一级，工作台「最近复盘」展示解锁缺口 */
export function getLocalTrust() {
  return localJson<LocalTrust>('/api/trust')
}

/** T+5 结算结果：没有结算时接口返回 null，界面必须显示"待结算"而不是 0 或空 */
export interface LocalAdviceOutcome {
  advice_id: string
  settle_date: string
  horizon_days: number
  price_at_settle: number
  pnl_pct: number
  hit_stop: boolean
  outcome: 'win' | 'loss' | 'flat' | string
}

export interface LocalAdvice {
  id: string
  created_at: string
  trade_date: string
  symbol: string
  market: string
  side: 'buy' | 'sell' | string
  qty: number
  price_ref: number | null
  stop_loss: number | null
  position_pct: number | null
  thesis: string | null
  confidence: 'low' | 'medium' | 'high' | string
  evidence: Record<string, unknown>
  status: 'proposed' | 'accepted' | 'rejected' | 'executed' | 'expired' | string
  decided_at: string | null
  /** 拒绝原因码：too_expensive / disagree_logic / already_bought / qty_adjusted */
  reject_reason: string | null
  order_client_id: string | null
  source: string
  /** 仅 `with_outcome=true` 的列表与详情带这个字段 */
  outcome?: LocalAdviceOutcome | null
}

export interface LocalAdviceList {
  count: number
  items: LocalAdvice[]
}

/** 建议台账（待你处理 = status=proposed；可按拒绝原因筛出）
 *
 * `withOutcome` 让服务端一次带上 T+5 结算列（W3-1 台账），否则列表里没有 outcome。
 */
export function listLocalAdvice(
  params: {
    status?: string
    symbol?: string
    date?: string
    reject_reason?: string
    withOutcome?: boolean
  } = {}
) {
  const qs = new URLSearchParams()
  if (params.status) qs.set('status', params.status)
  if (params.symbol) qs.set('symbol', params.symbol)
  if (params.date) qs.set('date', params.date)
  if (params.reject_reason) qs.set('reject_reason', params.reject_reason)
  if (params.withOutcome) qs.set('with_outcome', 'true')
  const suffix = qs.toString()
  return localJson<LocalAdviceList>(`/api/advice${suffix ? `?${suffix}` : ''}`)
}

/** 台账下钻：建议详情 + 证据链 + 结算结果（无结算为 null） */
export function getLocalAdviceDetail(adviceId: string) {
  return localJson<{ advice: LocalAdvice; outcome: LocalAdviceOutcome | null }>(
    `/api/advice/${encodeURIComponent(adviceId)}`
  )
}

/** 用户决策：accept / reject。拒绝必须带原因码（后端缺 reason 会 422）
 *
 * accept 还要带 `nonce` + `pin`（W2-3）：nonce 由 `issueConfirmNonce()` 当场签发，
 * 60 秒有效且一次性；改量同理。
 */
export function decideLocalAdvice(
  adviceId: string,
  decision: 'accept' | 'reject',
  rejectReason?: 'too_expensive' | 'disagree_logic' | 'already_bought',
  confirm?: { nonce: string; pin: string }
) {
  return localJson<LocalAdvice>(`/api/advice/${encodeURIComponent(adviceId)}/decide`, {
    method: 'POST',
    body: JSON.stringify(
      decision === 'reject'
        ? { decision, reject_reason: rejectReason }
        : { decision, nonce: confirm?.nonce, pin: confirm?.pin }
    ),
  })
}

/** 改量：原建议记 rejected(qty_adjusted)，按新数量返回一条新的 proposed 建议 */
export function reviseLocalAdvice(
  adviceId: string,
  qty: number,
  stopLoss?: number | null,
  confirm?: { nonce: string; pin: string }
) {
  return localJson<LocalAdvice>(`/api/advice/${encodeURIComponent(adviceId)}/revise`, {
    method: 'POST',
    body: JSON.stringify({
      qty,
      ...(stopLoss === undefined ? {} : { stop_loss: stopLoss }),
      nonce: confirm?.nonce,
      pin: confirm?.pin,
    }),
  })
}

/** 确认校验状态：是否已设 PIN、是否锁定、nonce 有效期 */
export interface LocalConfirmState {
  pin_set: boolean
  updated_at: string | null
  failed_attempts: number
  locked: boolean
  lock_remaining_secs: number
  nonce_ttl_secs: number
}

export function getLocalConfirmState() {
  return localJson<LocalConfirmState>('/api/confirm/state')
}

/** 设置 / 重置确认 PIN（6 位数字，服务端只存派生值） */
export function setLocalConfirmPin(pin: string) {
  return localJson<LocalConfirmState>('/api/confirm/pin', {
    method: 'POST',
    body: JSON.stringify({ pin }),
  })
}

/** 签发一次性 nonce：过期或已用都会在提交时被服务端拒掉 */
export function issueLocalConfirmNonce() {
  return localJson<{ nonce: string; expires_in: number }>('/api/confirm/nonce', {
    method: 'POST',
  })
}

/** 回执状态：券商拿不到消息时归 submitted_unconfirmed，只允许查询委托 */
export type LocalReceiptState =
  | 'not_accepted'
  | 'not_submitted'
  | 'submitted_unconfirmed'
  | 'accepted_pending'
  | 'partially_filled'
  | 'filled'
  | 'broker_rejected'
  | 'cancelled'

export interface LocalReceiptAction {
  key: 'query_order' | 'cancel_order' | 'place_order'
  label: string
}

export interface LocalReceipt {
  advice_id: string
  symbol: string
  side: string
  qty: number
  client_order_id: string | null
  state: LocalReceiptState
  state_text: string
  order: { filled_qty: number | null; avg_price: number | null } | null
  position: {
    before: { qty: number | null; cost: number | null } | null
    after: { qty: number | null; cost: number | null } | null
    delta: { before_qty: number; after_qty: number; delta_qty: number } | null
  } | null
  review: { state: 'settled' | 'pending'; result: string | null; note: string | null } | null
  actions: LocalReceiptAction[]
  can_place_again: boolean
  notes: string[]
  as_of: string
}

/** 回执卡数据：委托号/状态/成交/持仓变化/复核结果，全部由服务端装配 */
export function getLocalAdviceReceipt(adviceId: string) {
  return localJson<LocalReceipt>(`/api/advice/${encodeURIComponent(adviceId)}/receipt`)
}

export interface LocalAdviceStats {
  period: string
  total: number
  accepted: number
  rejected: number
  executed: number
  expired: number
  settled: number
  win_rate: number
  avg_pnl_pct: number
  accept_rate: number
}

/** 近一周/一月的建议与结算统计（最近复盘的数据源） */
export function getLocalAdviceStats(period: 'week' | 'month' = 'week') {
  return localJson<LocalAdviceStats>(`/api/advice/stats?period=${period}`)
}

/** 复盘数据状态：partial 表示有数据源没读到，界面必须把 errors 显示出来 */
export interface LocalReviewBase {
  status: 'ok' | 'partial' | string
  errors: string[]
  generated_at: string
}

export interface LocalDailyReview extends LocalReviewBase {
  date: string
  headline: string
  counts: {
    proposed: number
    accepted: number
    rejected: number
    executed: number
    expired: number
    total: number
  }
  settled: number
  notes: string[]
  rows: Array<{
    id: string
    symbol: string
    side: string
    qty: number
    status: string
    status_text: string
    reject_reason: string | null
    ordered: boolean
    pnl_pct: number | null
    outcome: string | null
  }>
  schedule: { at: string; mode: string; note: string }
}

export interface LocalWeeklyReview extends LocalReviewBase {
  week: { from: string; to: string }
  headline: string
  said: {
    total: number
    buy: number
    sell: number
    accepted: number
    rejected: number
    proposed: number
    expired: number
  }
  did: { ordered: number; executed: number; accepted_not_ordered: number }
  gaps: Array<{ key: string; label: string; count: number }>
  rejects: Record<string, number>
  settled: number
  win_rate: number | null
  avg_pnl_pct: number | null
  notes: string[]
  rows: Array<Record<string, unknown>>
}

/** 当日复盘卡（15:10 口径；本机按需计算，响应里带 schedule 说明） */
export function getLocalDailyReview(date?: string) {
  const qs = date ? `?date=${encodeURIComponent(date)}` : ''
  return localJson<LocalDailyReview>(`/api/review/daily${qs}`)
}

/** 周报「说过 vs 做过」：建议数与真实委托数分开算 */
export function getLocalWeeklyReview(date?: string) {
  const qs = date ? `?date=${encodeURIComponent(date)}` : ''
  return localJson<LocalWeeklyReview>(`/api/review/week${qs}`)
}

// --- 长期记忆（W3-4）-------------------------------------------------------

export type LocalMemoryCategory = 'preference' | 'lesson' | 'incident'

/** 一条长期记忆。来源（source + source_type）必填——没有来源的记忆不允许进入 */
export interface LocalMemory {
  id: string
  category: LocalMemoryCategory | string
  key: string
  value: string
  source: string
  source_type: string
  created_at: string
  updated_at: string
  expired: boolean
}

/**
 * 读取长期记忆。**不分归属空间**（all_owners=true）：
 * Agent 经 MCP 写入的记忆没有归属头，按个人空间过滤会一条都看不到。
 * include_expired=true：过期条目也要看得见，否则用户以为删掉了。
 */
export function listLocalMemory(category?: LocalMemoryCategory) {
  const qs = new URLSearchParams({ all_owners: 'true', include_expired: 'true' })
  if (category) qs.set('category', category)
  return localJson<{ count: number; items: LocalMemory[] }>(`/api/memory?${qs.toString()}`)
}

/** 删除长期记忆。incident 由服务端拒绝（409），界面必须如实显示 */
export function deleteLocalMemory(id: string) {
  return localJson<{ deleted: string }>(
    `/api/memory/${encodeURIComponent(id)}?all_owners=true`, { method: 'DELETE' })
}

// --- 告警（W4-1）----------------------------------------------------------

/** 一条告警记录。level 三档：P0 打断 / P1 进中心 / P2 进简报 */
export interface LocalAlert {
  id: string
  rule_id: string
  symbol: string | null
  level: 'P0' | 'P1' | 'P2' | string
  triggered_at: string
  trigger_value: string
  message: string
  delivered_channels: string
  ack_at: string | null
  /** 仅 dedup=true 时返回：同一规则累计触发次数（>=1） */
  repeat_count?: number
  /** 仅 dedup=true 时返回：该规则最早 / 最近一次触发时间 */
  first_triggered_at?: string
  latest_triggered_at?: string
}

/** 告警列表。acked=false 只看未确认；level 只取一档；dedup 把同规则重复触发折叠成一个事件 */
export function listLocalAlerts(opts: {
  date?: string
  level?: string
  acked?: boolean
  dedup?: boolean
} = {}) {
  const qs = new URLSearchParams()
  if (opts.date) qs.set('date', opts.date)
  if (opts.level) qs.set('level', opts.level)
  if (opts.acked !== undefined) qs.set('acked', String(opts.acked))
  if (opts.dedup) qs.set('dedup', 'true')
  const tail = qs.toString() ? `?${qs.toString()}` : ''
  return localJson<{
    count: number
    items: LocalAlert[]
    /** dedup=true 时返回：折叠前的原始记录条数 */
    raw_count?: number
  }>(`/api/alerts${tail}`)
}

/** 确认告警（处理后调用）。确认不是删除，记录仍留档 */
export function ackLocalAlert(id: string) {
  return localJson<{ acked: boolean }>(
    `/api/alerts/${encodeURIComponent(id)}/ack`, { method: 'POST' })
}

/**
 * 按折叠组确认：dedup 折叠出来的是"一个事件"，同 rule_id + 标的 + 级别的
 * 未确认记录必须一起归档。只 ack 最新一条，组里历史行仍会让事件"复活"。
 */
export function ackLocalAlertGroup(opts: {
  rule_id: string
  symbol?: string | null
  level?: string
}) {
  return localJson<{ acked: number }>('/api/alerts/ack-group', {
    method: 'POST',
    body: JSON.stringify({
      rule_id: opts.rule_id,
      symbol: opts.symbol ?? null,
      level: opts.level,
    }),
  })
}

/** 批量确认历史告警（一次性归档）：只写 ack_at，不删记录；before 可选 */
export function ackAllLocalAlerts(before?: string) {
  const q = before ? `?before=${encodeURIComponent(before)}` : ''
  return localJson<{ acked: number }>(`/api/alerts/ack-all${q}`, { method: 'POST' })
}

/** 「为什么推给我」（W6-3）：规则 + 当时的值 + 判级理由 + 防骚扰计数 */
export interface LocalAlertWhy {
  alert_id: string
  rule_id: string
  rule_type: string
  rule_label: string
  /** 规则可能已被删除：false 时阈值无法追溯，界面必须说出来 */
  rule_exists: boolean
  level: string
  level_reason: string
  condition: string
  values: { key: string; label: string; value: string }[]
  throttle: {
    cooldown_secs: number
    daily_limit: number
    pushed_today: number
    suppressed_today: number
    cooldown_remaining_secs: number
  }
  channels: string[]
  /** 合并汇总条目：不是一次新的命中 */
  is_digest: boolean
  summary: string
  trace: { step: string; detail: string }[]
}

/** 取一条告警的推送原因。404 = 告警不存在，不是"没有原因" */
export function getLocalAlertWhy(id: string) {
  return localJson<LocalAlertWhy>(`/api/alerts/${encodeURIComponent(id)}/why`)
}

export interface LocalStrategy {
  id: string
  name: string
  description: string
  status: 'draft' | 'verified' | 'simulating' | 'live' | 'stopped' | string
  version: number
  explanation: string
  tags: string[]
  source: string
  created_at: string
  updated_at: string
  /** 策略参数（含 assumptions / template / symbol 等）；详情弹窗直接读这份 */
  params?: Record<string, unknown>
  /** 策略 Python 源码：列表摘要不需要，详情弹窗按需展示 */
  code?: string
  /** D3 转存前置：local_only（只在本机）/ cloud_linked（云端已有副本） */
  storage_state?: 'local_only' | 'cloud_linked'
  /** 云端记录 id，转存成功后由本机记下 */
  cloud_id?: string | null
  /** 本机视角的修订号（转存时作为云端初版 rev=1） */
  rev?: number
  /** 策略级运行位置，与会话模式正交 */
  run_target?: 'local' | 'cloud'
}

/** 本机策略列表（按当前归属过滤，后端 owner_scope 透传；策略开发页/策略库共用） */
export function listLocalStrategies(params: { status?: string } = {}) {
  const suffix = params.status ? `?status=${encodeURIComponent(params.status)}` : ''
  return localJson<{ count: number; items: LocalStrategy[] }>(`/api/strategy${suffix}`)
}

/** 一条策略的完整资料：主体 + 版本历史 + 回测记录（详情弹窗一次取齐） */
export interface LocalStrategyBacktestRow {
  id: string
  strategy_id: string
  market: string
  code: string
  count: number
  result: Record<string, unknown>
  created_at: string
}

export interface LocalStrategyDetail {
  strategy: LocalStrategy
  versions: LocalStrategyVersion[]
  backtests: LocalStrategyBacktestRow[]
}

export function getLocalStrategyDetail(id: string) {
  return localJson<LocalStrategyDetail>(`/api/strategy/${encodeURIComponent(id)}`)
}

/** 删除一份本机策略：版本历史与回测记录一并清除，不可恢复 */
export function deleteLocalStrategy(id: string) {
  return localJson<{ deleted: string }>(`/api/strategy/${encodeURIComponent(id)}`, {
    method: 'DELETE'
  })
}

/**
 * 策略状态流转（引擎侧状态机校验，非法目标回 409 + 中文原因）。
 *
 * 产品口径：draft = 草稿（未发布）、verified = 已发布（可启动运行）、
 * simulating/live = 运行中、stopped = 已停用。只有 verified 才能启动运行，
 * 所以"发布"就是 draft → verified，"撤回发布"是 verified → draft。
 */
export function transitionLocalStrategy(
  id: string,
  status: 'draft' | 'verified' | 'simulating' | 'live' | 'stopped'
) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/transition`, {
    method: 'POST',
    body: JSON.stringify({ status })
  })
}

/**
 * 转存成功后记账：把本机策略标成 `cloud_linked` 并记下云端 id。
 *
 * **不负责上传**——上传必须由用户在"代码将上传并保存在云端"的确认后触发
 * （P3 的云端 runner 一并做）。这里单独暴露，是为了让 `checkRunTarget`
 * 里的 `cloud_linked` 条件真的能成立，而不是永远停在 `local_only`。
 */
export function markLocalStrategyCloudLinked(id: string, cloudId: string, rev = 1) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/cloud-link`, {
    method: 'POST',
    body: JSON.stringify({ cloud_id: cloudId, rev })
  })
}

/**
 * 取消转存（二期的反向动作）：本机退回 local_only，之后的成交只留本机。
 *
 * 明确不删云端副本——云端那份可能被网页端引用或正在运行，删不删由用户在网页端决定；
 * 引擎侧也会把 run_target 回落 local，避免留下指向不存在副本的云端运行意图。
 */
export function unlinkLocalStrategyFromCloud(id: string) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/cloud-unlink`, {
    method: 'POST'
  })
}

/**
 * 把一份本机策略**真的上传**到云端策略库，成功后记下 cloud_id（D3 的"先转存"）。
 *
 * 为什么上传发起方是前端而不是本机引擎：Java 侧 `/quant/strategy` 走登录态鉴权，
 * token 只在客户端里（引擎进程没有）。引擎只负责本机库与记账，不碰云端 token。
 *
 * 幂等：`strategyCode` 由本机 id 派生（**不再带时间戳**），并附带
 * `originClientId + originRev`，Java 侧按 (用户, originClientId) upsert：
 * 重复转存只更新同一条云端记录，不会再堆出重复策略。
 *
 * 两段式：先 `POST /quant/strategy` 拿云端 strategyId，再 `cloud-link` 记账。
 * 记账失败不回滚云端记录——云端已经有一份副本，本机只是"没记住它在哪"，
 * 下一次转存会按 originClientId 找到同一条并补记账。
 */
export async function uploadLocalStrategyToCloud(id: string, name?: string): Promise<{
  cloudId: string
  strategy: LocalStrategy
}> {
  const detail = await localJson<{ count: number; items: LocalStrategyVersion[] }>(
    `/api/strategy/${encodeURIComponent(id)}/versions`
  )
  const latest = [...(detail.items || [])].sort((a, b) => b.version - a.version)[0]
  if (!latest?.code) throw new Error('这份策略没有可上传的代码：先在本机保存一个版本')

  // 本机跑 backtrader（class X(bt.Strategy)），云端只认 quant.BaseStrategy 且沙箱禁止
  // import backtrader：原样上传等于传一份云端跑不动的副本，云端回测会报
  // "name 'bt' is not defined"，发布门禁也就永远过不去。内置模板能翻成云端方言时
  // 优先传译版；翻不出来的仍传原文（至少云端能看代码），由云端回测的报错提示用户。
  const cloudCode = toCloudStrategyCode(latest.params as Record<string, unknown> | undefined)
  const uploadSource = cloudCode || latest.code
  const translated = Boolean(cloudCode)

  // 稳定业务键：由本机 id 派生，重传得到同一个 strategyCode（幂等，不再是新记录）
  const strategyCode = `KKL_${id.replace(/[^0-9A-Za-z]/g, '').slice(0, 8).toUpperCase()}`
  // 云端请求层按需加载：只有真的转存才把 quant.ts（→ axios/网关/router）拖进导入图，
  // 单机模式的请求路径不该因为"存在一个上传函数"就多背整条云端链路。
  const { addStrategy } = await import('./quant')
  const res: any = await addStrategy({
    strategyName: name?.trim() || `本机策略 ${id.slice(-6)}`,
    strategyCode,
    // Java 侧 strategy_source 就是"策略源码"，与 pythonClass 配合时源码优先
    strategySource: uploadSource,
    strategyJson: JSON.stringify(latest.params ?? {}),
    paramsSchema: JSON.stringify(Object.keys(latest.params ?? {}).map((k) => ({ name: k, type: 'number' }))),
    strategyType: 'Python 自定义',
    market: 'A股',
    frequency: '日线',
    status: 'DRAFT',
    description: `由 kk-desktop 本机策略转存（本机 id: ${id}，版本 ${latest.version}${translated ? '，云端方言译版' : ''}）`,
    // 转存幂等键：云端据此 upsert，而不是每次新建
    originClientId: id,
    originRev: latest.version
  })
  const body = res?.data ?? res
  const cloudId = String(body?.data ?? '')
  if (!cloudId) throw new Error(body?.msg || '云端没有返回 strategyId，转存未完成')

  try {
    // 记下"云端这个副本对应本机哪个修订号"，next 转存据此判断是否要覆盖
    const strategy = await markLocalStrategyCloudLinked(id, cloudId, latest.version)
    return { cloudId, strategy }
  } catch (e) {
    // 版本冲突（409）：云端副本比这次转存所基于的修订号新，本机拒绝覆盖并已落下
    // 一条 sync_conflict。这不是"记账失败"，要把用户引到裁决界面，而不是让他重试。
    if (e instanceof LocalApiError && e.status === 409) {
      const err = new Error(e.message) as Error & { cloudId?: string; conflict?: boolean }
      err.cloudId = cloudId
      err.conflict = true
      throw err
    }
    // 云端已落库、本机没记住位置：把云端 id 塞进错误里，别让这条副本变成"孤儿"
    const err = new Error(
      `云端已保存（id ${cloudId}），但本机记账失败：${(e as Error)?.message || '未知原因'}`
    ) as Error & { cloudId?: string }
    err.cloudId = cloudId
    throw err
  }
}

/**
 * 把单机模式产生的成交回执补传到云端账本（仅在线模式、有登录 token 时可用）。
 *
 * 三段式，Python 全程不出网（token 只在前端）：
 *   1. 读本机 outbox pending（带 owner 归属，只拿到本账号的单）；
 *   2. 用主网关 axios（Bearer token）POST 到 Java `/quant/order-receipt/sync`；
 *   3. 把 Java 确认的 entryId 回 ack，标记本地已同步（幂等，重复补传不会重复计数）。
 *
 * 任一环节失败都不抛给调用方 UI——补传是后台对账能力，不该打断用户下单；
 * 返回状态供「账本同步」状态卡展示。
 */
export interface LocalSyncResult {
  ok: boolean
  pushed: number
  confirmed: number
  pendingLeft: number
  /** 本轮被判为不可自愈（403 归属错配）并置为 blocked 的条数 */
  blocked?: number
  /** 本轮被数据域门控拦下的条数：策略未转存，只留本机、不上传 */
  localOnly: number
  error?: string
}

/** 正在进行的补传 promise；并发触发共用同一次，避免重复入账。 */
let localSyncInFlight: Promise<LocalSyncResult> | null = null

/**
 * 当前可上传的策略白名单：本机策略里 storage_state = cloud_linked 的那些。
 *
 * 这是数据域隔离的唯一裁决点——补传不按"有单就传"，而是按策略是否转存。
 * 引擎不可达 / 读取失败时返回空数组：宁可这一轮什么都不传，也不上传归属不明的成交。
 */
async function uploadableStrategyIds(): Promise<string[]> {
  try {
    const r = await listLocalStrategies()
    return linkedStrategyIds(r?.items ?? [])
  } catch {
    return []
  }
}

/** 统计查询带上白名单：引擎据此把"仅本机"条数单独算出来（空串=一条都没转存） */
function outboxStatsPath(linkedIds: string[], orderOnly = false): string {
  const base = `/api/local/sync-outbox/stats?linked_strategy_ids=${encodeURIComponent(linkedIds.join(','))}`
  // order=1：状态条只数成交回执，避免把业务事件算成"还有 N 笔成交待补传"
  return orderOnly ? `${base}&order=1` : base
}

async function syncLocalOrderReceiptsToCloudInner(force: boolean): Promise<LocalSyncResult> {
  try {
    // 0. 补传前先确定白名单。没有一条已转存策略时，本轮一笔都不传：
    //    这既是数据域隔离的硬边界，也省掉一次无意义的云端往返。
    const linkedIds = await uploadableStrategyIds()
    if (!linkedIds.length) {
      const stats = await localJson<{ pending: number; local_only?: number }>(
        outboxStatsPath(linkedIds)
      ).catch(() => null)
      return { ok: true, pushed: 0, confirmed: 0, pendingLeft: stats?.pending ?? 0,
               localOnly: stats?.local_only ?? stats?.pending ?? 0 }
    }
    // 1. 补传前先查本机券商，把"已发出的单"刷新为真实成交状态/价量
    //    （只查 FQGate/guling，不访问云端，单机零出网约束不变）。
    try {
      await localJson('/api/local/sync-outbox/refresh?limit=200', { method: 'POST' })
    } catch { /* 本机交易端离线时保持原状态，下次再刷新 */ }
    // ready=1：退避窗口没到期的条目不参与本轮。云端刚恢复时它们会被挡住最多 1h，
    // 换来的是"云端长时间不可达"不再每 3 分钟重打同一批、把 attempts 刷成噪音。
    // force=true（用户手动点「立即补传」）绕过窗口：用户明确知道云端已恢复，
    // 立刻重打一次比等窗口更符合直觉；失败仍会按次数重新排窗口，不重置 attempts。
    // strategy_ids=白名单：未转存策略的回执根本不出现在这一批里（服务端过滤）。
    const pending = await localJson<{
      items: Array<Record<string, any>>
      count: number
    }>(`/api/local/sync-outbox/pending?limit=200&order=1${force ? '' : '&ready=1'}` +
       `&strategy_ids=${encodeURIComponent(linkedIds.join(','))}`)
    if (!pending.count || !pending.items.length) {
      // 队列里可能还有处于退避窗口的：pendingLeft 必须回真实积压数，不能报 0
      // （否则状态条显示"0 笔待补传"，用户会以为账本已经对齐）。
      const stats = await localJson<{ pending: number; local_only?: number }>(
        outboxStatsPath(linkedIds)
      ).catch(() => null)
      return { ok: true, pushed: 0, confirmed: 0, pendingLeft: stats?.pending ?? 0,
               localOnly: stats?.local_only ?? 0 }
    }
    // 云端请求层按需加载：单机模式不把网关链路拖进导入图。
    const { syncLocalOrderReceipts } = await import('./quant')
    const items = pending.items.map((r) => {
      let payload: Record<string, any> = {}
      try { payload = JSON.parse(r.payload_json || '{}') } catch { /* 空 payload 交给服务端跳过 */ }
      // P0-2/P0-3：本机 slot 已认领到云端账户时带上 cloudAccountId，
      // 云端据此精确归账（否则只能拿券商账号原文去撞内部编号，永远撞不上）。
      // 没有映射就留空，服务端会退化到 掩码+slot / 内部编号 匹配，再不行记 UNCLASSIFIED。
      const slot = payload.account_slot == null ? undefined : Number(payload.account_slot)
      const cloudAccountId = linkOfSlot(slot)?.cloudAccountId
      return {
        entryId: r.id,
        clientOrderId: r.client_order_id,
        eventType: r.event_type || 'order_placed',
        symbol: payload.symbol,
        side: payload.side,
        quantity: Number(payload.qty ?? 0),
        price: payload.price == null ? undefined : Number(payload.price),
        status: payload.state,
        channel: r.channel || payload.channel,
        // 账户/模式维度：云端据此把成交归到 quant_account，并在流水页区分模拟/实盘
        accountNo: payload.account_no || undefined,
        cloudAccountId,
        accountType: payload.account_type || undefined,
        execMode: payload.exec_mode || undefined,
        accountSlot: slot,
        adviceId: payload.advice_id || '',
        placedAt: payload.placed_at,
        // truth_as_of 是客户端查券商成交/委托后的真实成交查询时间；隔夜单今天成交时必须用它，
        // 不能拿 placed_at（下单时间）冒充成交时间，否则云端 T+1 和当日盈亏会按昨天算。
        filledAt: payload.truth_as_of || undefined,
        fillPrice: payload.fill_price == null ? undefined : Number(payload.fill_price),
        fillQuantity: payload.fill_qty == null ? undefined : Number(payload.fill_qty)
      }
    })
    const pushedIds = items.map((it) => it.entryId)
    let body: any
    try {
      const resp: any = await syncLocalOrderReceipts(items)
      body = resp?.data ?? resp
    } catch (e: any) {
      const status = Number(e?.response?.status || 0)
      const code = String(e?.response?.data?.code ?? '')
      const msg = e instanceof Error ? e.message : String(e)
      // 429/503 的 Retry-After（秒或 HTTP 日期）：解析成秒回写本机退避窗口，
      // 避免云端说"30 分钟后再来"而本地 1 分钟就撞一次。
      const retryAfter = parseRetryAfterHeader(e?.response?.headers?.['retry-after'])
      // 401 是登录态问题（重新登录就好），不该记失败：记了会进退避窗口，
      // 重新登录后要再等一小时。403 不同——归属/租户错配不会自己好，
      // 交给本机队列置 blocked，由用户在明细里解除（IF-16）。
      if (status === 401) {
        return { ok: false, pushed: items.length, confirmed: 0,
                 pendingLeft: pending.count, blocked: 0, localOnly: 0, error: msg }
      }
      if (status === 403) {
        await markLocalOutboxFailed(pushedIds, msg, {
          httpStatus: 403, errorCode: code || 'OWNER_MISMATCH'
        })
        return { ok: false, pushed: items.length, confirmed: 0,
                 pendingLeft: pending.count, blocked: pushedIds.length, localOnly: 0, error: msg }
      }
      await markLocalOutboxFailed(pushedIds, msg, { httpStatus: status, retryAfter })
      return { ok: false, pushed: items.length, confirmed: 0,
               pendingLeft: pending.count, localOnly: 0, error: msg }
    }
    if (body?.code !== 200) {
      const msg = body?.msg || '云端补传失败'
      // 网关把归属拒绝包成业务码 403 时也要进 blocked，否则这批会每轮重打
      const bizCode = Number(body?.code || 0)
      if (bizCode === 403) {
        await markLocalOutboxFailed(pushedIds, msg, {
          httpStatus: 403, errorCode: String(body?.errorCode || 'OWNER_MISMATCH')
        })
        return { ok: false, pushed: items.length, confirmed: 0,
                 pendingLeft: pending.count, blocked: pushedIds.length, localOnly: 0, error: msg }
      }
      await markLocalOutboxFailed(pushedIds, msg)
      return { ok: false, pushed: items.length, confirmed: 0,
               pendingLeft: pending.count, localOnly: 0, error: msg }
    }
    const accepted: string[] = (body?.data?.accepted || []) as string[]
    // 服务端没确认的（回执字段不合法 / 被风控拒收等）同样记失败：否则它们会
    // 在下一轮被原样重打，用户只看到"待补传数不动"却查不到原因。
    const rejected = pushedIds.filter((id) => !accepted.includes(id))
    if (rejected.length) await markLocalOutboxFailed(rejected, '云端未确认该笔回执')
    let confirmed = 0
    if (accepted.length) {
      const ack = await localJson<{ confirmed: number }>('/api/local/sync-outbox/ack', {
        method: 'POST',
        body: JSON.stringify({ entry_ids: accepted })
      })
      confirmed = ack?.confirmed ?? 0
    }
    // 有确认入账就顺带清理已同步历史：桌面端长期在线时 synced 行只增不减，
    // 不清理会让本地 sqlite 与每次补传的扫描成本一起膨胀。清理失败不影响补传结果。
    if (confirmed > 0) void purgeLocalOutboxSynced()
    const stats = await localJson<{ pending: number; local_only?: number }>(
      outboxStatsPath(linkedIds)
    )
    return { ok: true, pushed: items.length, confirmed, pendingLeft: stats?.pending ?? 0,
             localOnly: stats?.local_only ?? 0 }
  } catch (e) {
    // 离线/未登录/云端不可达：静默返回，等下次在线窗口再补
    return { ok: false, pushed: 0, confirmed: 0, pendingLeft: -1, localOnly: 0,
             error: e instanceof Error ? e.message : String(e) }
  }
}

/** 已同步 outbox 的保留窗口：云端账本才是权威，本地只留短期可追溯。 */
const OUTBOX_SYNCED_RETENTION_DAYS = 30
const OUTBOX_SYNCED_KEEP_LATEST = 2000

/**
 * 清理 outbox 里已同步的历史行（本地 housekeeping，不碰待补传事件，不出网）。
 *
 * 清理是优化项：失败静默返回 0，绝不能反过来影响补传主链路。
 */
export async function purgeLocalOutboxSynced(): Promise<number> {
  try {
    const r = await localJson<{ deleted?: number }>(
      `/api/local/sync-outbox/purge-synced?retention_days=${OUTBOX_SYNCED_RETENTION_DAYS}` +
        `&keep_latest=${OUTBOX_SYNCED_KEEP_LATEST}`,
      { method: 'POST' }
    )
    return r?.deleted ?? 0
  } catch {
    return 0
  }
}

/** outbox 计数（纯本地查询，单机模式也能看「有多少笔待补传」）。 */
export interface LocalOutboxStats {
  /** 待补传（含此前失败待重试的；不含已跳过 / 已阻塞） */
  pending: number
  /** 已补传入云端账本 */
  synced: number
  /** 未同步且尝试过 ≥1 次失败 */
  failed: number
  /** 此刻处于退避窗口、要过一会儿才会再试的条数（pending 的子集） */
  retrying: number
  /** 已跳过、不再参与补传的条数（不计入 pending） */
  skipped: number
  /** 已阻塞（403 归属错配，不可自愈）的条数：等用户切回正确账号后手动解除 */
  blocked: number
  /** 未解决的同步冲突条数（下行通道，不分成交/业务口径） */
  conflicts?: number
  /** 策略未转存（或查不到归属）而只留本机、不上传的条数（pending 的子集） */
  localOnly: number
  /** 窗口内最早的重试时间（ISO 本地时间）；空 = 没有条目在退避 */
  earliestRetryAt?: string | null
}

/**
 * 读 outbox 计数；引擎没起 / 离线时返回 null，调用方据此隐藏状态条，
 * 绝不显示假 0（0 pending ≠ 引擎不可达）。
 *
 * `linkedStrategyIds` 传当前已转存策略的 id，引擎据此拆出 `localOnly`（只留本机的条数）。
 * 不传时该字段为 0，保持旧调用点的语义不变。
 */
export async function getLocalOutboxStats(linkedIds?: string[]): Promise<LocalOutboxStats | null> {
  try {
    const ids = linkedIds ?? (await uploadableStrategyIds())
    const r = await localJson<Partial<LocalOutboxStats> & {
      earliest_retry_at?: string | null
      local_only?: number
    }>(outboxStatsPath(ids, true))
    if (!r || typeof r.pending !== 'number') return null
    return {
      pending: r.pending,
      synced: r.synced ?? 0,
      failed: r.failed ?? 0,
      retrying: r.retrying ?? 0,
      skipped: r.skipped ?? 0,
      blocked: r.blocked ?? 0,
      conflicts: r.conflicts ?? 0,
      localOnly: r.local_only ?? 0,
      earliestRetryAt: r.earliest_retry_at ?? null
    }
  } catch {
    return null
  }
}

// ==================== 云端增量拉取（P4 / IF-11 的本机落点） ====================

export type LocalSyncStream = 'advice' | 'alert' | 'strategy' | 'account'

export interface LocalSyncChange {
  table?: string
  rowId: string
  op: 'upsert' | 'delete'
  rev?: number
  payload?: Record<string, unknown>
  serverSeq: number
  updatedAt?: string
}

export interface LocalSyncConflict {
  id: string
  table_name: string
  row_id: string
  kind: 'version' | 'content' | 'delete'
  local_rev: number
  cloud_rev: number
  created_at: string
  resolved_at?: string | null
  resolution?: string | null
  local_payload?: Record<string, unknown> | null
  cloud_payload?: Record<string, unknown> | null
}

export type LocalSyncResolution = 'keep_local' | 'use_cloud' | 'save_as_copy'

/** 读本流游标；返回 null 表示引擎不可达（调用方应放弃本轮拉取，而不是从 0 重拉） */
export async function getLocalSyncCursor(stream: LocalSyncStream): Promise<number | null> {
  try {
    const r = await localJson<{ lastSeq?: number }>(
      `/api/local/sync/cursor?stream=${encodeURIComponent(stream)}`
    )
    return typeof r?.lastSeq === 'number' ? r.lastSeq : null
  } catch {
    return null
  }
}

/** 应用一页云端变更：整页成功才由服务端推进游标，失败会整体回滚 */
export async function applyLocalSyncChanges(input: {
  stream: LocalSyncStream
  items: LocalSyncChange[]
  nextSeq: number
}): Promise<{ applied: number; skipped: number; conflicts: number; cursor: number } | null> {
  try {
    return await localJson('/api/local/sync/apply', {
      method: 'POST',
      body: JSON.stringify(input)
    })
  } catch {
    return null
  }
}

export async function listLocalSyncConflicts(includeResolved = false): Promise<LocalSyncConflict[]> {
  try {
    const r = await localJson<{ items?: LocalSyncConflict[] }>(
      `/api/local/sync/conflicts?include_resolved=${includeResolved ? 1 : 0}`
    )
    return Array.isArray(r?.items) ? r.items : []
  } catch {
    return []
  }
}

export async function resolveLocalSyncConflict(
  conflictId: string,
  resolution: LocalSyncResolution
): Promise<{ ok: boolean; conflicts: number } | null> {
  try {
    return await localJson(`/api/local/sync/conflicts/${encodeURIComponent(conflictId)}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ resolution })
    })
  } catch {
    return null
  }
}

/**
 * 把一批 outbox 条目记成失败（引擎侧 attempts+1 + 写退避窗口）。
 *
 * 云端不可达时前端无从 ack，只能把「这批没进账本」回报给本地队列；不回报的话
 * 失败计数永远是 0，下一轮又会把同一批全打一遍。失败静默——连本地引擎都写不进去
 * 时只能等下一轮。
 *
 * ``opts.httpStatus=403``（或 ``errorCode=OWNER_MISMATCH``）时引擎侧改走「阻塞」：
 * 不累加 attempts、不退避，等用户切回正确账号后手动解除。归属错配不会自愈，
 * 记成失败只会让每轮补传都把同一批重打一遍。
 */
/** Retry-After 可能是秒数或 HTTP 日期，统一成秒；解析不出来就忽略 */
function parseRetryAfterHeader(value: unknown): number | undefined {
  if (value == null || value === '') return undefined
  const raw = String(value).trim()
  if (/^\d+$/.test(raw)) return Number(raw) > 0 ? Number(raw) : undefined
  const at = Date.parse(raw)
  if (Number.isNaN(at)) return undefined
  const diff = Math.ceil((at - Date.now()) / 1000)
  return diff > 0 ? diff : undefined
}

export async function markLocalOutboxFailed(
  entryIds: string[],
  error: string,
  opts: { httpStatus?: number; errorCode?: string; retryAfter?: number } = {}
): Promise<void> {  if (!entryIds.length) return
  try {
    await localJson('/api/local/sync-outbox/fail', {
      method: 'POST',
      body: JSON.stringify({
        entry_ids: entryIds,
        error: error.slice(0, 500),
        http_status: opts.httpStatus ?? 0,
        error_code: opts.errorCode ?? '',
        retry_after: opts.retryAfter && opts.retryAfter > 0 ? Math.floor(opts.retryAfter) : 0
      })
    })
  } catch {
    /* 忽略：本地都不可达时这一轮补传本就没开始 */
  }
}

/**
 * 解除阻塞（IF-16）：把 blocked 行放回待补传队列。
 *
 * 只清状态位，不触发立即推送——解除后还是要等下一轮取批被云端接受，
 * 否则一次点击就会把整批被拒事件重推一遍。解除本身不代表补传成功。
 */
export async function unblockLocalOutbox(entryIds: string[], reason = ''): Promise<number> {
  if (!entryIds.length) return 0
  try {
    const r = await localJson<{ unblocked?: number }>('/api/local/sync-outbox/unblock', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds, reason })
    })
    return r?.unblocked ?? 0
  } catch {
    return 0
  }
}

/**
 * 通用 ack：把已成功送到云端的 entryId 标成本机已同步。
 * 成交回执与业务事件共用同一条通路（本机 outbox 只有一张表）。
 */
export async function ackLocalOutbox(entryIds: string[]): Promise<number> {
  if (!entryIds.length) return 0
  try {
    const r = await localJson<{ confirmed?: number }>('/api/local/sync-outbox/ack', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds })
    })
    return r?.confirmed ?? 0
  } catch {
    return 0
  }
}

/** 待上云的业务变更（建议/预警/复盘/记忆/风险），由 mobile-sync 批次推送消费。 */
export interface LocalBusinessChange {
  /** outbox 行 id（ack 用） */
  id: string
  /** 与云端 /quant/mobile/sync/batch 的 table 取值一致 */
  table: string
  rowId: string
  op: 'upsert' | 'delete' | string
  /** 本机改动发生时间（batchId 用它做确定性，重试同批同 id） */
  occurredAt: string
  payloadHash: string
  payload: Record<string, unknown>
}

/**
 * 读待上云的业务变更。
 *
 * 只取 ``business=1``（成交回执走另一条通路，请求体契约不同，混批会被云端整批拒）；
 * 默认按退避窗口过滤（``ready=1``），force=true 是用户手动点「立即同步」。
 */
export async function getLocalBusinessPending(
  limit = 200,
  force = false
): Promise<LocalBusinessChange[]> {
  try {
    const r = await localJson<{ items?: Array<Record<string, any>> }>(
      `/api/local/sync-outbox/pending?limit=${limit}&business=1${force ? '' : '&ready=1'}`
    )
    return (r?.items || []).map((row) => {
      let payload: Record<string, unknown> = {}
      try {
        const parsed = JSON.parse(String(row.payload_json || '{}'))
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) payload = parsed
      } catch {
        payload = {}
      }
      return {
        id: String(row.id || ''),
        table: String(row.table_name || ''),
        rowId: String(row.row_id || ''),
        op: String(row.op || 'upsert'),
        occurredAt: String(row.created_at || ''),
        payloadHash: String(row.payload_hash || ''),
        payload
      }
    })
  } catch {
    return []
  }
}

/** 待补传明细（状态卡「查看明细」用）：引擎侧原始行 + 解析好的 payload。 */
export interface LocalOutboxPendingItem {
  id: string
  /** order_placed / order_cancelled */
  eventType: string
  clientOrderId: string
  channel: string
  /** 已尝试补传次数；>0 表示此前失败过 */
  attempts: number
  lastError: string
  /** 退避窗口结束时间；空 = 下一轮就会重试 */
  nextRetryAt: string
  /** 非空 = 已被跳过、不再参与补传（明细里灰显，可恢复） */
  skipReason: string
  /** 非空 = 已阻塞（403 归属错配），自动补传已停，需人工解除 */
  blockedReason: string
  /** 产生该回执的本机策略 id；空串 = 查不到归属，按仅本机处理 */
  strategyId: string
  createdAt: string
  /** 回执 payload：symbol/side/qty/state/fill_price... */
  payload: Record<string, unknown>
}

/**
 * 读待补传明细（含此前失败的，它们仍在 pending 里等下一轮重试）。
 * ``includeSkipped=true`` 额外带出已跳过的行（明细抽屉要展示"哪些被跳过"）；
 * ``includeBlocked=true`` 额外带出被阻塞的行（否则明细里看不到、也无法解除）。
 * 引擎不可达返回空数组——明细是排障辅助，不能因此弹错误挡住页面。
 */
export async function getLocalOutboxPending(
  limit = 200,
  includeSkipped = false,
  includeBlocked = false
): Promise<LocalOutboxPendingItem[]> {
  try {
    const params = [`limit=${limit}`, 'order=1']
    if (includeSkipped) params.push('include_skipped=1')
    if (includeBlocked) params.push('include_blocked=1')
    const r = await localJson<{ items?: Array<Record<string, any>> }>(
      `/api/local/sync-outbox/pending?${params.join('&')}`
    )
    return (r?.items || []).map((row) => {
      let payload: Record<string, unknown> = {}
      try {
        const parsed = JSON.parse(String(row.payload_json || '{}'))
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) payload = parsed
      } catch {
        payload = {}
      }
      return {
        id: String(row.id || ''),
        eventType: String(row.event_type || ''),
        clientOrderId: String(row.client_order_id || ''),
        channel: String(row.channel || ''),
        attempts: Number(row.attempts || 0),
        lastError: String(row.last_error || ''),
        nextRetryAt: String(row.next_retry_at || ''),
        skipReason: String(row.skip_reason || ''),
        blockedReason: String(row.blocked_reason || ''),
        strategyId: String(row.strategy_id || ''),
        createdAt: String(row.created_at || ''),
        payload
      }
    })
  } catch {
    return []
  }
}

/** 跳过若干条（脏回执 / 用户明确不补传）：引擎侧留 skip_reason，可恢复。 */
export async function markLocalOutboxSkipped(entryIds: string[], reason: string): Promise<void> {
  if (!entryIds.length) return
  try {
    await localJson('/api/local/sync-outbox/skip', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds, reason })
    })
  } catch {
    /* 本地引擎不可达：下一轮再试 */
  }
}

/** 恢复被跳过的条目：回到普通待补传队列。 */
export async function unskipLocalOutbox(entryIds: string[]): Promise<void> {
  if (!entryIds.length) return
  try {
    await localJson('/api/local/sync-outbox/unskip', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds })
    })
  } catch {
    /* 同上 */
  }
}

/**
 * 补传入口（并发安全）：watch immediate + 快速切模式可能连续触发，
 * 共用同一次 in-flight promise，避免两个请求都读到同一批 pending 而重复入账。
 */
export function syncLocalOrderReceiptsToCloud(force = false): Promise<LocalSyncResult> {
  if (!localSyncInFlight) {
    localSyncInFlight = syncLocalOrderReceiptsToCloudInner(force).finally(() => {
      localSyncInFlight = null
    })
  }
  return localSyncInFlight
}

/** 券商侧持仓（受控端在线才可用；未连接时后端回 503 并给出中文原因） */
export function getLocalTraderPosition() {
  return localJson<{ ok: boolean; status?: string; code?: string; data?: unknown; message?: string }>(
    '/api/trader/position'
  )
}

export interface LocalPaperCashFlow {
  timestamp: string
  /** deposit / withdraw / reset */
  kind: string
  amount: number
  cash_after: number
  note: string
}

export interface LocalPaperSummary {
  initial_cash: number
  cash: number
  positions: Record<string, { qty: number; avg_cost: number; available: number }>
  trades: number
  trading_days: number
  started_at: string
  cash_flows?: LocalPaperCashFlow[]
}

/** 模拟盘账户摘要（本地台账，按成本价，不含实时市值） */
export function getLocalPaperSummaryTyped() {
  return localJson<LocalPaperSummary>('/api/paper-trading/summary')
}

/** 模拟盘买入：只动本地纸面账本，不触碰券商通道 */
export function buyLocalPaper(payload: { symbol: string; qty: number; price: number }) {
  return localJson<Record<string, unknown>>('/api/paper-trading/buy', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

/** 模拟盘卖出：同上，本地账本内撮合 */
export function sellLocalPaper(payload: { symbol: string; qty: number; price: number }) {
  return localJson<Record<string, unknown>>('/api/paper-trading/sell', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

/** 模拟盘即时补结算：刷新 T+1 可用量与交易日（天数按日历推算，点击不会多算一天） */
export function settleLocalPaper() {
  return localJson<{
    settled: boolean
    trading_days: number
    /** 交易日历同步结果：source=local 表示沿用本地周一~周五口径 */
    calendar?: { source: 'fqgate' | 'local'; note?: string; added?: number }
  }>('/api/paper-trading/settle', {
    method: 'POST'
  })
}

/** 模拟盘入金：只动本机纸面账本，不涉及真实资金划转 */
export function depositLocalPaper(amount: number, note = '') {
  return localJson<{ ok: boolean; cash: number; initial_cash: number }>(
    '/api/paper-trading/deposit',
    { method: 'POST', body: JSON.stringify({ amount, note }) }
  )
}

/** 模拟盘出金：只能取可用现金（不能把持仓市值当现金抽走） */
export function withdrawLocalPaper(amount: number, note = '') {
  return localJson<{ ok: boolean; cash: number; initial_cash: number }>(
    '/api/paper-trading/withdraw',
    { method: 'POST', body: JSON.stringify({ amount, note }) }
  )
}

/** 重置模拟盘：清空持仓/成交/流水，按新本金重来（破坏性操作，UI 必须先二次确认） */
export function resetLocalPaper(initial_cash: number, note = '') {
  return localJson<LocalPaperSummary & { ok: boolean }>('/api/paper-trading/reset', {
    method: 'POST',
    body: JSON.stringify({ initial_cash, note, confirm: true })
  })
}

/**
 * 本机净值曲线：模拟盘取 paper_account.json 成交，实盘取本机 live 运行委托成交。
 * 与云端 /quant/monitor/equity-curve 返回同构，前端可共用一套渲染。
 */
export function getLocalPulseEquityCurve(mode: 'SIM' | 'LIVE' = 'SIM') {
  return localJson<EquityCurve>(
    `/api/local-pulse/equity-curve?mode=${encodeURIComponent(mode)}`
  )
}

/** 本机委托分布：最近 N 日按标的聚合买/卖笔数与成交额（不经过云端台账） */
export function getLocalPulseOrderDist(params?: {
  days?: number
  limit?: number
  mode?: 'SIM' | 'LIVE'
}) {
  const qs = new URLSearchParams({
    mode: params?.mode ?? 'SIM',
    days: String(params?.days ?? 1),
    limit: String(params?.limit ?? 8)
  })
  return localJson<OrderDist>(`/api/local-pulse/order-dist?${qs.toString()}`)
}

/** 可转实盘判定：模拟天数与回测胜率双门槛 */
export function getLocalPaperCanGoLive(params: { min_days?: number; backtest_win_rate?: number } = {}) {
  const qs = new URLSearchParams()
  if (params.min_days !== undefined) qs.set('min_days', String(params.min_days))
  if (params.backtest_win_rate !== undefined) qs.set('backtest_win_rate', String(params.backtest_win_rate))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return localJson<Record<string, unknown>>(`/api/paper-trading/can-go-live${suffix}`)
}

/** 某策略的历史回测记录（最近在前） */
export function listLocalStrategyBacktests(id: string) {
  return localJson<{ count: number; items: LocalBacktestRecord[] }>(
    `/api/strategy/${encodeURIComponent(id)}/backtest`
  )
}

export interface LocalBacktestRecord {
  id: string
  strategy_id: string
  created_at: string
  market_source?: string | null
  result: LocalBacktestResult
}

// --- 风险三指标（W1-4）------------------------------------------------------
// 三项出自服务端同一份持仓快照；今日浮亏在行情不可用时 value 为 null
// 且带 reason，前端据此显示「不可用」，绝不自行补 0 或用成本价推算。

export interface LocalRiskOverview {
  as_of: string
  source: 'live' | 'paper' | 'none'
  position_count: number
  concentration: {
    max_symbol: string | null
    max_weight_pct: number | null
    basis: 'market_value' | 'cost'
    basis_note: string
    top: { symbol: string; weight_pct: number }[]
  }
  today_pnl: {
    value: number | null
    pct: number | null
    covered: number
    total: number
    reason: string | null
  }
  daily_quota: {
    dry_run: boolean
    cap: number | null
    used: number
    remaining: number | null
    used_pct: number | null
    orders: number
    note: string
  }
  quotes: { online: boolean; error: string | null }
  live_error?: string | null
}

/** 集中度 / 今日浮亏 / 日内额度（服务端算，前端只展示） */
export function getLocalRiskOverview() {
  return localJson<LocalRiskOverview>('/api/risk/overview')
}

// --- T22 游客数据导入（GUEST → PERSON）-------------------------------------
// 首次登录**只查询不导入**：先拿数量给用户看，点“导入”才真的复制。
// 复制而非搬移：退出登录后游客数据还在；登录态原有数据一条不动。

export interface GuestDataPreview {
  strategies: number
  backtests: number
  memories: number
  advices: number
  signals: number
  total: number
  already_adopted: boolean
  adopted_at: string | null
  /** P6：会与个人空间重复的条数（复制一律新建 id，不撞主键，但界面会出现两份） */
  conflicts?: { strategies: number; advices: number }
  /** 给用户看的中文提示（预览阶段就该知道重复后果） */
  warnings?: string[]
}

export interface GuestDataAdoptResult {
  ok: boolean
  already_adopted: boolean
  adopted_at?: string
  copied: Record<string, number>
  empty?: boolean
}

export function getGuestDataPreview() {
  return localJson<GuestDataPreview>('/api/local/adopt/preview')
}

/** 显式导入：必须 confirm=true，后端缺省 false 会回 400 */
export function adoptGuestData() {
  return localJson<GuestDataAdoptResult>('/api/local/adopt', {
    method: 'POST',
    body: JSON.stringify({ confirm: true })
  })
}

// --- 策略运行（单机模式闭环：运行策略 = sim / live）--------------------------
// 运行实例 = 已保存策略 × 模式（sim=模拟盘 / live=实盘通道）× 标的列表；
// 引擎侧按交易时段轮询：窗口重放策略 → 最新 bar 信号 → 同日去重 → 执行。

export interface LocalRunChannel {
  code: string
  label: string
  ready: boolean
  blockReason: string
}

/** 实盘通道白名单（fqgate / guling-trader）+ 就绪探测，启动弹窗的数据源 */
export function listLocalRunChannels() {
  return localJson<{ count: number; items: LocalRunChannel[] }>('/api/run/channels')
}

export interface LocalRun {
  id: string
  strategyId: string
  strategyName: string
  mode: 'sim' | 'live' | string
  /** sim 固定 paper；live 为 fqgate | guling */
  channel: string
  symbols: string[]
  /** 标的来源：user=启动时手填；strategy=策略自带；auto=留空后开盘自动选股 */
  symbolsSource?: 'user' | 'strategy' | 'auto' | string
  capital: number
  tickInterval: number
  status: 'running' | 'stopped' | 'error' | string
  /** trading=盯盘；waiting_open=非交易时段等待开盘 */
  phase?: 'trading' | 'waiting_open' | 'stopped' | string
  /** 下一交易时段开始时间（ISO，仅 waiting_open 有值） */
  nextOpenAt?: string
  lastError: string
  tickCount: number
  lastTickAt: string
  createdAt: string
  stoppedAt: string
  /** 本 run 跟踪的持仓（live 卖出按它计算） */
  positions: Record<string, number>
  /** 执行账户 slot（本机 accounts，0=未指定） */
  accountSlot?: number
}

export interface LocalRunEvent {
  id: number
  ts: string
  kind: 'signal' | 'order' | 'error' | 'info' | string
  symbol: string
  side: string
  qty: number
  price: number
  /** JSON 文本（signalDate / marketSource / reason …） */
  detail: string
}

/** 启动策略运行：live 通道未就绪、策略不存在、重复运行等 → 400 带中文原因 */
export function startLocalRun(payload: {
  strategyId: string
  mode: 'sim' | 'live'
  channel?: string
  symbols: string[]
  capital?: number
  tickInterval?: number
  /** 执行账户 slot（本机账户管理里的序号），引擎会校验存在且已启用 */
  accountSlot?: number
}) {
  return localJson<LocalRun>('/api/runs', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

export function listLocalRuns(status?: string) {
  const qs = status ? `?status=${encodeURIComponent(status)}` : ''
  return localJson<{ count: number; items: LocalRun[] }>(`/api/runs${qs}`)
}

export function getLocalRunDetail(id: string, eventsLimit = 50) {
  return localJson<LocalRun & { events: LocalRunEvent[] }>(
    `/api/runs/${encodeURIComponent(id)}?events_limit=${eventsLimit}`
  )
}

export function stopLocalRun(id: string) {
  return localJson<LocalRun>(`/api/runs/${encodeURIComponent(id)}/stop`, { method: 'POST' })
}

export function deleteLocalRun(id: string) {
  return localJson<{ deleted: string }>(`/api/runs/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

/** 手动触发一次信号探测与执行（不受交易时段限制，用于验证链路 / 离线演示） */
export function tickLocalRun(id: string) {
  return localJson<{ executed: Record<string, unknown>[]; skipped: Record<string, unknown>[] }>(
    `/api/runs/${encodeURIComponent(id)}/tick`,
    { method: 'POST' }
  )
}

// --- 能力解锁状态（实盘 / 风控强平）-----------------------------------------
// 2026-11-20 起取消兑换：引擎 status 恒返回全部已解锁，redeem 接口保留形状不再校验码。
// 前端已无兑换入口（config/rewards.ts 恒解锁），下面这些封装留给诊断脚本与旧调用。

export type RewardFeature = 'live_trading' | 'risk_control'

export interface RewardFeatureStatus {
  key: RewardFeature
  name: string
  unlocked: boolean
  unlockedAt: string
}

export interface RewardStatus {
  features: RewardFeatureStatus[]
  unlocked: Record<RewardFeature, boolean>
}

export function getLocalRewardStatus() {
  return localJson<RewardStatus>('/api/rewards/status')
}

export function redeemLocalReward(code: string) {
  return localJson<{
    ok: boolean
    code: string
    unlocked: RewardFeature[]
    status: RewardStatus
  }>('/api/rewards/redeem', {
    method: 'POST',
    body: JSON.stringify({ code })
  })
}

// --- 本机风控：自动扫描 + 手动强平 ------------------------------------------

export type RiskRuleType =
  | 'STOP_LOSS'
  | 'MAX_LOSS_AMOUNT'
  | 'TAKE_PROFIT'
  | 'MAX_HOLDING_TIME'
  | 'TRAILING_STOP'
  | 'EOD_CLOSE'

export interface LocalRiskRule {
  type: RiskRuleType | string
  name: string
  enabled: boolean
  params: Record<string, number | string>
  priority: number
  scope: 'POSITION' | 'SYSTEM' | string
}

export interface LocalRiskPosition {
  symbol: string
  qty: number
  available: number
  avgCost: number
  lastPrice: number
  priceSource: 'market' | 'cost' | string
  pnl: number
  pnlPct: number
  highestPrice: number
  openedAt: string
}

export interface LocalRiskLivePosition {
  symbol: string
  qty: number
  avgCost: number
  lastPrice: number
  priceSource: 'market' | 'none' | string
  pnl: number
  pnlPct: number
  highestPrice: number
  openedAt: string
  runId: string
  channel: string
  /** 运行实例没有回写成本价：只告警不强平，界面要显式标出 */
  costMissing: boolean
}

export interface LocalRiskEvent {
  id: number
  ts: string
  symbol: string
  rule: string
  reason: string
  qty: number
  price: number
  ok: boolean
  detail: Record<string, unknown>
}

export interface LocalRiskStatus {
  unlocked: boolean
  enabled: boolean
  /** 实盘兜底强平独立开关：默认关闭，避免开启模拟盘风控就自动卖真实持仓 */
  liveEnabled: boolean
  rules: LocalRiskRule[]
  trading: boolean
  positions: LocalRiskPosition[]
  /** 在跑实盘实例的持仓（后台兜底守护的标的），与模拟盘 positions 分开 */
  livePositions: LocalRiskLivePosition[]
  events: LocalRiskEvent[]
  liveNote: string
}

export function getLocalRiskControl() {
  return localJson<LocalRiskStatus>('/api/risk/control')
}

export function updateLocalRiskControl(payload: {
  enabled?: boolean
  liveEnabled?: boolean
  rules?: Array<Pick<LocalRiskRule, 'type' | 'enabled' | 'params' | 'priority' | 'scope'>>
}) {
  return localJson<{ enabled: boolean; liveEnabled: boolean; rules: LocalRiskRule[] }>(
    '/api/risk/control',
    {
      method: 'PUT',
      body: JSON.stringify(payload)
    }
  )
}

export function forceCloseLocalRisk() {
  return localJson<{
    closed: { symbol: string; qty: number; price: number }[]
    skipped: { symbol: string; reason: string }[]
    status: LocalRiskStatus
  }>('/api/risk/force-close', { method: 'POST' })
}

// --- 账户管理（多账户，方案 4.9）-------------------------------------------
// slot 对应 guling-trader 的账号序号（从 1 开始）；切换前引擎会拦在飞委托与待确认建议。

export interface LocalAccount {
  slot: number
  name: string
  broker: string
  account_no: string
  enabled: boolean
  /** 该账户的分配资金（元）：新建时填的初始额度，启动策略时默认带出；0=未分配 */
  capital?: number
}

export interface LocalAccountsState {
  current_slot: number
  current: LocalAccount | null
  accounts: LocalAccount[]
}

export function getLocalAccounts() {
  return localJson<LocalAccountsState>('/api/accounts')
}

export function createLocalAccount(payload: Partial<LocalAccount>) {
  return localJson<LocalAccount>('/api/accounts', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

export function updateLocalAccount(slot: number, payload: Partial<LocalAccount>) {
  return localJson<LocalAccount>(`/api/accounts/${slot}`, {
    method: 'PUT',
    body: JSON.stringify(payload)
  })
}

export function deleteLocalAccount(slot: number) {
  return localJson<{ deleted: number }>(`/api/accounts/${slot}`, { method: 'DELETE' })
}

/** 安全切换：引擎侧校验在飞委托 / 待确认建议，被拦时抛出带原因的 409 */
export function switchLocalAccount(slot: number) {
  return localJson<{ switched: boolean; reason?: string; current_slot: number; account?: LocalAccount }>(
    `/api/accounts/${slot}/switch`,
    { method: 'POST' }
  )
}

// --- 渠道管理（行情 FQGate + 交易通道）---------------------------------------

/** 启用前置：ready=false 时 blockers 说明缺什么，blocker_codes 给出机器可读原因 */
export interface LocalChannelEnablement {
  ready?: boolean
  blockers?: string[]
  blocker_codes?: string[]
  warnings?: string[]
}

export interface LocalChannelPregate {
  status?: string
  live_allowed?: boolean
  block_reason?: string
  fields?: Record<string, unknown>
  details?: Record<string, unknown>
  probed_at?: number
}

export interface LocalTradeChannel {
  spec?: {
    code?: string
    label?: string
    desktop_supported?: boolean
    capabilities?: string[]
    notes?: string
    [key: string]: unknown
  }
  pregate?: LocalChannelPregate
  enablement?: LocalChannelEnablement
  contract_gate_ready?: boolean
  contract_gate_enforced?: boolean
}

export interface LocalTradeChannelsResult {
  ok: boolean
  channels: LocalTradeChannel[]
}

/** 全通道协议状态；force=true 绕过 PreGate 的 5s 缓存（界面上叫"重新探测"） */
export function getLocalTradeChannels(force = false) {
  return localJson<LocalTradeChannelsResult>(`/api/trade-channels?force=${force ? 'true' : 'false'}`)
}

export interface LocalTradeConfig {
  ok: boolean
  allowLive: boolean
  /** 引擎被 QD_FQGATE_TRADE_ALLOW_LIVE 显式钉住时 UI 开关不生效（界面据此置灰并解释） */
  envOverride?: boolean
}

/** 实盘发包开关当前值 */
export function getLocalTradeConfig() {
  return localJson<LocalTradeConfig>('/api/trade-config')
}

/** 翻转 fqgate 实盘发包开关（引擎侧持久化，翻转即时生效无需重启） */
export function setLocalTradeConfig(allowLive: boolean) {
  return localJson<{ ok: boolean; allowLive: boolean }>('/api/trade-config', {
    method: 'POST',
    body: JSON.stringify({ allowLive })
  })
}

/** FQGate 本机进程态（发现到的 exe 路径 + 是否在跑；只读，不会触发启动） */
export interface LocalFqgateStatus {
  ok: boolean
  exe_path?: string | null
  process_running?: boolean | null
  last_action?: string
  last_error?: string | null
}

export function getLocalFqgateStatus() {
  return localJson<LocalFqgateStatus>('/api/local-fqgate/status')
}

export interface LocalFqgateLaunchResult {
  ok: boolean
  launched: boolean
  running: boolean
  exe_path?: string | null
  /** already_running：已在跑不重复拉起；exe_not_found：没装或路径没配；launch_failed：Popen 失败 */
  reason?: 'already_running' | 'exe_not_found' | 'launch_failed' | null
  message?: string
}

/** 用户点「启动 FQGate.exe」：拉起外部网关；不自动、不监护重拉（掉了再点一次） */
export function launchLocalFqgate() {
  return localJson<LocalFqgateLaunchResult>('/api/local-fqgate/launch', { method: 'POST' })
}

/** 实盘资金账户同步：引擎只读回查券商端资金/持仓快照（字段名与 FQGate /v2/trade/summary 一致） */
export interface LocalChannelAccount {
  ok: boolean
  channel: string
  /** ok=false 时的原因（如插件不可用） */
  message?: string
  account: {
    accountId?: string
    accountName?: string
    tradingMode?: string
    loggedIn?: boolean
    /** 总资产（元） */
    totalAsset?: number | null
    /** 可用资金（元） */
    availableAmount?: number | null
    /** 持仓市值（元） */
    marketValue?: number | null
    /** 当日盈亏（元），券商不提供时为 null */
    dayProfit?: number | null
    /** 累计盈亏（元），券商不提供时为 null */
    totalProfit?: number | null
    positionRowCount?: number
    positions?: Array<Record<string, unknown>>
    /** 快照部分字段缺失时为 true（missingFields/warnings 说明缺什么） */
    partial?: boolean
    missingFields?: string[]
    warnings?: string[]
    observedAtUtc?: string
  }
}

/** 读取实盘资金账户快照（channel=fqgate；只读，不涉及发包） */
export function getLocalChannelAccount(channel = 'fqgate') {
  return localJson<LocalChannelAccount>(`/api/channel/account?channel=${encodeURIComponent(channel)}`)
}

// ── 策略信号台账（strategy_signal → advice 闭环）─────────────────────────────
// 后端：POST /api/signals（策略产信号，自动冲突检测）、GET /api/signals（台账）、
//       POST /api/signals/{id}/resolve（用户裁决冲突）。
// 与「待确认建议」是上下游：无冲突的信号自动转成 advice（同一张 advice 表），
// 所以工作台的「待你处理」能看到策略产生的建议；冲突信号留在这里等人裁决。
// 实盘实例自动成交的信号以 auto_executed 直接落 executed（只审计、不转建议，防重复下单）。

/** 信号冲突状态：pending 待处理 / converted 已转建议 / conflict 冲突待裁决 /
 *  merged 同向合并 / rejected 已拒绝 / executed 已成交（auto_executed 审计记录） */
export type LocalSignalStatus =
  | 'pending' | 'converted' | 'conflict' | 'merged' | 'rejected' | 'executed'
  | string

export interface LocalSignal {
  id: string
  strategy_id: string
  /** 转成建议后的 advice id；executed / 冲突信号为 null */
  advice_id: string | null
  symbol: string
  market: string
  side: 'buy' | 'sell' | string
  qty: number
  price_ref: number | null
  stop_loss: number | null
  reason: string
  conflict_status: LocalSignalStatus
  /** conflict 状态下指向对方信号 id */
  conflict_with: string | null
  /** true = 模拟盘信号，false = 实盘信号（来自 auto_executed 成交审计） */
  is_paper: boolean
  created_at: string
}

export interface LocalSignalList {
  count: number
  items: LocalSignal[]
}

/**
 * 策略信号台账。
 * `is_paper` 是模拟/实盘互斥的关键过滤：模拟视图传 true、实盘视图传 false，
 * 绝不在同一张表里并列两种口径。
 */
export function listLocalSignals(
  params: { strategy_id?: string; symbol?: string; conflict_status?: string; is_paper?: boolean } = {}
) {
  const qs = new URLSearchParams()
  if (params.strategy_id) qs.set('strategy_id', params.strategy_id)
  if (params.symbol) qs.set('symbol', params.symbol)
  if (params.conflict_status) qs.set('conflict_status', params.conflict_status)
  if (params.is_paper !== undefined) qs.set('is_paper', params.is_paper ? 'true' : 'false')
  const suffix = qs.toString()
  return localJson<LocalSignalList>(`/api/signals${suffix ? `?${suffix}` : ''}`)
}

/**
 * 裁决冲突信号：accept=true 本信号转建议、对方拒绝；false 反之。
 * 后端只收 { accept }、无 nonce/PIN，所以前端必须自行做二次确认；
 * 本接口不直接下单，转出的建议仍要走 decideLocalAdvice 的 PIN 闸门。
 */
export function resolveLocalSignal(signalId: string, accept: boolean) {
  return localJson<LocalSignal>(`/api/signals/${encodeURIComponent(signalId)}/resolve`, {
    method: 'POST',
    body: JSON.stringify({ accept }),
  })
}

// ==================== F09 设置同步：本机兜底缓存 ====================
// 权威在云端（6.2.9），本机这份只在"云端不可用/单机模式"时兜底，
// 落 local_profile.settings_json（v13 加列），按归属分开记，不跨账号复用。

export interface LocalSettingsCache {
  settings: Record<string, string>
  updatedAt?: string | null
  syncedAt?: string | null
  /** 有本机改动还没被云端确认：界面显示"云端未同步"，下次修改/登录时重试 */
  dirty: boolean
  /** 这份缓存属于哪个归属：GUEST / PERSON:<id> */
  ownerKey: string
  /** cache=有本机缓存；owner_changed=上一归属的缓存，已按默认值重新水合 */
  source: 'cache' | 'empty' | 'owner_changed' | 'no_schema' | string
}

/** 读本机设置缓存（纯本地，不出网；单机模式同样可用） */
export function getLocalSettingsCache() {
  return localJson<LocalSettingsCache>('/api/local/settings')
}

/** 写本机缓存（界面即时生效），默认置 dirty 等云端确认 */
export function putLocalSettingsCache(settings: Record<string, string>) {
  return localJson<LocalSettingsCache>('/api/local/settings', {
    method: 'PUT',
    body: JSON.stringify({ settings })
  })
}

/** 云端水合成功：以云端为准整体覆盖本机缓存并清 dirty */
export function saveLocalSettingsFromCloud(settings: Record<string, string>, syncedAt?: string) {
  return localJson<LocalSettingsCache>('/api/local/settings/from-cloud', {
    method: 'POST',
    body: JSON.stringify({ settings, syncedAt })
  })
}

/** 云端 PUT 成功：清 dirty（没带回包值时保留本机值，不回滚用户刚改的） */
export function markLocalSettingsSynced(settings?: Record<string, string>) {
  return localJson<LocalSettingsCache>('/api/local/settings/mark-synced', {
    method: 'POST',
    body: JSON.stringify(settings ? { settings } : {})
  })
}

/** 恢复默认：只重置白名单内的键，不碰券商账号与密钥 */
export function resetLocalSettings() {
  return localJson<LocalSettingsCache>('/api/local/settings/reset', { method: 'POST' })
}
