/**
 * 本机请求基座（S3-1b）。
 *
 * 从 `local.ts` 拆出的统一 fetch 封装：引擎探活 / 按需拉起、错误归一化、
 * 业务错误类型与 JSON 请求。各域文件只依赖这里的 `localJson`，不再各写一份。
 * 对外仍由 `local.ts` 统一 `export *`。
 */
import { platformFetch } from '@/config/server'
import { invoke } from '@tauri-apps/api/core'
import { ownerHeaders } from '@/config/ownerContext'
import { getLocalBase, getLocalToken } from './runtime'

/** 本机服务不可达时，fetch 只会抛 `Failed to fetch`；换成能直接执行的提示，并明确不回退云端 */
/**
 * 把后端 detail 转成人能读的一句话。
 * FastAPI 的 detail 可能是字符串、`{message}` 对象，或 422 的 `[{loc,msg}]` 数组；
 * 直接塞进 Error 会渲染成 "[object Object]"，等于什么都没说。
 */
export function detailToText(detail: unknown): string {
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

export function normalizeLocalError(e: unknown): never {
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

export async function waitLocalEngineReady(): Promise<boolean> {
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

export async function localJson<T>(path: string, init?: RequestInit): Promise<T> {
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