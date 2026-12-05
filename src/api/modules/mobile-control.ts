/**
 * 本机策略状态上报（供 App 端展示「本机运行策略」）。
 *
 * 手机配对远程启停功能已移除；这里只保留两条只读上报：
 * 1. 心跳（30 秒）—— App 端据此判定桌面在线；
 * 2. 本机策略快照（60 秒）—— App 端据此展示本机策略列表。
 *
 * 约束：归属（owner）全部由云端 token 派生，本模块不发送任何 owner 字段。
 * 只有在桌面登录态下才调用；未登录直接不启动，不做任何出网。
 */
import { getApiBaseUrl, platformFetch } from '@/config/server'
import { useUserStore } from '@/stores/user'
import { getLocalBase, getLocalToken } from './local'
import { ownerHeaders } from '@/config/ownerContext'

const BASE = '/quant/mobile'

export interface AgentStatus {
  agentOnline: boolean
  lastSeenAt: string | null
}

/** 桌面上报的本机策略快照（App 端展示 runtime=LOCAL） */
export interface LocalStrategySnapshotItem {
  strategyId: string
  name: string
  status: string
  mode: 'PAPER' | 'LIVE'
  controllable: boolean
  lastSignalAt: string | null
  runDays: number | null
}

const DESKTOP_ID_KEY = 'kk_desktop_device_id'

/** 每台桌面一个稳定 ID；多台桌面各自心跳，避免 A 关机 B 在线仍显示离线。 */
export function getDesktopId(): string {
  try {
    const saved = localStorage.getItem(DESKTOP_ID_KEY)
    if (saved) return saved
    const id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `desktop-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
    localStorage.setItem(DESKTOP_ID_KEY, id)
    return id
  } catch {
    return 'desktop'
  }
}

function authHeaders(): Record<string, string> {
  const store = useUserStore()
  if (!store.token) throw new Error('未登录，状态上报不启动')
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${store.token}`,
    'X-Client-Type': 'desktop',
    // 桌面在场证明：云端要求该 ID 有 90 秒内心跳（手机不知道这个值）
    'X-Desktop-Id': getDesktopId()
  }
  if (store.tenantId) headers['X-Tenant-Id'] = store.tenantId
  return headers
}

async function unwrap<T>(resp: Response): Promise<T> {
  let body: unknown = null
  try {
    body = await resp.json()
  } catch {
    /* 空响应体按状态码处理 */
  }
  if (!resp.ok) {
    const data = body as { msg?: string; message?: string; code?: string } | null
    const msg = data?.msg || data?.message || `请求失败 (${resp.status})`
    throw new Error(data?.code ? `${data.code}: ${msg}` : msg)
  }
  const wrapper = body as { data?: T } | null
  return (wrapper && 'data' in wrapper ? wrapper.data : body) as T
}

/** 当前客户端版本号；测试/非构建环境没有注入 __APP_VERSION__，typeof 兜底避免 ReferenceError */
function injectedAppVersion(): string {
  try {
    return typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : ''
  } catch {
    return ''
  }
}

let resolvedAppVersion: string | null = null

/**
 * 解析客户端版本号。
 *
 * <p>Vite 构建会注入 __APP_VERSION__；开发模式（vite dev / 某些旧包）可能为空，
 * 此时回退到 Tauri 的 get_app_version，避免心跳以空版本上报、管理端「版本」列永远是空的。</p>
 */
export async function resolveAppVersion(): Promise<string> {
  const injected = injectedAppVersion()
  if (injected) return injected
  if (resolvedAppVersion !== null) return resolvedAppVersion
  try {
    const { invoke } = await import('@tauri-apps/api/core')
    resolvedAppVersion = (await invoke<string>('get_app_version')) || ''
  } catch {
    resolvedAppVersion = ''
  }
  return resolvedAppVersion
}

/** 桌面上报心跳（建议 30 秒一次；90 秒无心跳云端判离线） */
export async function reportHeartbeat(appVersion?: string): Promise<AgentStatus> {
  const version = appVersion ?? (await resolveAppVersion())
  const resp = await platformFetch(`${getApiBaseUrl()}${BASE}/agent/heartbeat`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ deviceId: getDesktopId(), appVersion: version })
  })
  return unwrap<AgentStatus>(resp)
}

/** 展示名：平台 + 安装 ID 前 8 位，多台桌面在「在线客户端」页可以区分 */
function desktopLabel(): string {
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent : ''
  const os = /Windows/i.test(ua)
    ? 'Windows'
    : /Macintosh|Mac OS/i.test(ua)
      ? 'macOS'
      : /Linux/i.test(ua)
        ? 'Linux'
        : '桌面'
  return `KKQuant · ${os} · ${getDesktopId().slice(0, 8)}`
}

/**
 * 桌面在场心跳（「在线客户端」页的数据源）。
 *
 * 去中继后 `quant_trader_device` 没人写了，管理端「在线客户端」与实盘启动的
 * 客户端下拉都会是空的。这里用同一个安装 ID 每 30 秒向 Java 侧报一次：
 * 首见建行、再见只刷新 lastSeenTs，云端按 120 秒新鲜度判在线。
 */
export async function reportDevicePresence(): Promise<unknown> {
  const resp = await platformFetch(`${getApiBaseUrl()}/quant/relay/user/devices/presence`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({
      deviceId: getDesktopId(),
      deviceName: desktopLabel(),
      version: await resolveAppVersion()
    })
  })
  return unwrap<unknown>(resp)
}

/** 桌面上报本机策略快照（整体替换；只上报展示字段，不上报源码/参数） */
export async function reportStrategySnapshot(items: LocalStrategySnapshotItem[]): Promise<number> {
  const resp = await platformFetch(`${getApiBaseUrl()}${BASE}/agent/strategy-snapshot`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ desktopId: getDesktopId(), items })
  })
  return unwrap<number>(resp)
}

/**
 * 读取本机策略清单（只取展示字段）。
 * 状态映射：live/simulating → RUNNING；stopped → STOPPED；draft/verified → INIT。
 */
export function mapLocalStrategy(row: Record<string, unknown>): LocalStrategySnapshotItem | null {
  const strategyId = typeof row?.id === 'string' ? row.id : ''
  if (!strategyId) return null
  const rawStatus = typeof row.status === 'string' ? row.status.toLowerCase() : ''
  const beforeStop = typeof row.status_before_stop === 'string' ? row.status_before_stop.toLowerCase() : ''
  const isLive = rawStatus === 'live' || beforeStop === 'live'
  const mode: 'PAPER' | 'LIVE' = isLive ? 'LIVE' : 'PAPER'
  if (rawStatus === 'live' || rawStatus === 'simulating') {
    return {
      strategyId,
      name: typeof row.name === 'string' ? row.name : strategyId,
      status: 'RUNNING',
      mode,
      controllable: true,
      lastSignalAt: null,
      runDays: null
    }
  }
  if (rawStatus === 'stopped') {
    return {
      strategyId,
      name: typeof row.name === 'string' ? row.name : strategyId,
      status: 'STOPPED',
      mode,
      controllable: mode === 'PAPER',
      lastSignalAt: null,
      runDays: null
    }
  }
  return {
    strategyId,
    name: typeof row.name === 'string' ? row.name : strategyId,
    status: 'INIT',
    mode,
    controllable: false,
    lastSignalAt: null,
    runDays: null
  }
}

export async function fetchLocalStrategySnapshotItems(): Promise<LocalStrategySnapshotItem[]> {
  const [base, token] = await Promise.all([getLocalBase(), getLocalToken()])
  const headers: Record<string, string> = { 'X-KK-Local-Token': token, ...ownerHeaders() }
  const resp = await platformFetch(`${base}/api/strategy`, { method: 'GET', headers })
  if (!resp.ok) {
    throw new Error(`本机策略清单读取失败 (${resp.status})`)
  }
  const body = (await resp.json()) as { items?: Array<Record<string, unknown>> }
  const rows = Array.isArray(body?.items) ? body.items : []
  return rows.map(mapLocalStrategy).filter((item): item is LocalStrategySnapshotItem => item !== null)
}
