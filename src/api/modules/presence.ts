/**
 * 客户端在线状态代报（P2b-1）。
 *
 * 桌面进程探测本机 kkdate/kktrade 的可用性，经云端 /quant/client/heartbeat
 * 上报；登录后立即发首包，之后 15s 快照。退出登录/切换单机模式时主动下线。
 */
import request, { getBaseURL } from '@/api/base'
import { localJson } from '@/api/modules/local'
import { getDesktopId } from '@/api/modules/mobile-control'

const APP = 'KK_QUANT_DESKTOP'
const INSTANCE_KEY = 'kkpc:presence:instanceId'

let timer: ReturnType<typeof setInterval> | null = null
let refreshTimer: ReturnType<typeof setInterval> | null = null
let refreshing = false
let inFlight = false

/** token 在云端 TTL 为 2h；提前到 1h 续签一次，避免长会话下三个网关进程被云端误判离线。 */
const REFRESH_MS = 60 * 60_000

/** 进程级实例 ID：同一桌面进程内保持不变，页面刷新后重新生成。 */
function instanceId(): string {
  let id = sessionStorage.getItem(INSTANCE_KEY)
  if (!id) {
    id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`
    sessionStorage.setItem(INSTANCE_KEY, id)
  }
  return id
}

async function beat(): Promise<void> {
  if (inFlight) return
  inFlight = true
  try {
    let runtime: {
      market?: { status?: string }
      execution?: { status?: string }
    } | null = null
    try {
      runtime = await localJson<{
        market?: { status?: string }
        execution?: { status?: string }
      }>('/api/runtime/providers')
    } catch {
      // 本机引擎未起：如实报 UNKNOWN，不冒充在线
    }
    // P2b-2：桌面 UI 只上报自身；kktrade/kkdate 由网关进程自报
    await request.post('/quant/client/heartbeat', {
      app: APP,
      instanceId: instanceId(),
      // 稳定安装 ID：instanceId 每个页签一个（刷新即变），靠 deviceId 才能把同一台机器的多条
      // 实例记录归并到一台设备，并与设备表 device_id、实盘启动下拉里的客户端对上。
      deviceId: getDesktopId(),
      sessionMode: 'ONLINE',
      cloudLink: 'ONLINE',
      marketStatus: runtime?.market?.status || 'UNKNOWN',
      tradeStatus: runtime?.execution?.status || 'UNKNOWN',
      capabilities: { source: 'desktop-ui' },
    })
  } catch {
    // 云端不可达时静默，下一轮再试
  } finally {
    inFlight = false
  }
}

/** 用人员凭证换取短期 token，并注入三个网关进程内存（仅本地回环）。
 *
 * 每个网关单独签发：presence_token 绑定 app（C5），一个 token 不能跨客户端冒充。
 */
export async function injectGatewayCredentials(): Promise<void> {
  try {
    const cloudUrl = getBaseURL()
    let endpoints: { kkdate_url?: string; kktrade_url?: string } = {}
    try {
      endpoints = await localJson('/api/runtime/endpoints')
    } catch {
      // 用默认回环地址兜底
    }
    // 行情端默认走 8787（安装版客户端的固定端口）；装了两套时可用
    // VITE_KKDATE_URL 指到正在跑的那套，避免注入打到另一个实例上。
    const dateOverride = (import.meta.env.VITE_KKDATE_URL as string | undefined)?.trim()
    const targets: { app: string; urls: (string | undefined)[]; path: string }[] = [
      { app: 'KK_QUANT_DESKTOP', urls: [undefined], path: '/api/presence/credentials' },
      {
        app: 'KKDATACENTER',
        urls: [dateOverride, endpoints.kkdate_url, 'http://127.0.0.1:8787'].filter(
          (url, index, all) => !!url && all.indexOf(url) === index
        ) as string[],
        path: '/v1/presence/credentials',
      },
      {
        app: 'KKTRADE',
        // 单机模式的注入口是本机网关；在线模式不启网关，客户端自己监听 17801。
        // 两个都试，谁在听就注入谁，用户不必知道这次是哪种模式。
        urls: ['http://127.0.0.1:17801', endpoints.kktrade_url || 'http://127.0.0.1:17800'],
        path: '/v1/internal/presence-credentials',
      },
    ]
    await Promise.all(targets.map(async ({ app, urls, path }) => {
      try {
        const response = await request.post('/quant/client/presence-token', null, {
          params: { app },
        })
        const payload = (response as { data?: { data?: { token?: string } } })?.data?.data
          ?? (response as { data?: { token?: string } })?.data
        const token = payload?.token
        if (!token) return
        const body = JSON.stringify({ token, cloud_url: cloudUrl })
        for (const url of urls) {
          try {
            if (!url) {
              await localJson(path, { method: 'POST', body })
              return
            }
            const injected = await fetch(`${url}${path}`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body,
            })
            // 4xx 说明端点确实在听（只是拒了这次请求），不必再试下一个地址。
            if (injected.status < 500) return
          } catch {
            // 这个端口没进程在听，换下一个
          }
        }
      } catch {
        // 单个 app 换取/注入失败不影响其它客户端
      }
    }))
  } catch {
    // 注入失败时不降级为代报；网关凭证缺失期间云端按 45s 判离线
  }
}

export function startPresenceHeartbeat(): void {
  if (timer) return
  void injectGatewayCredentials().then(() => beat())
  timer = setInterval(() => void beat(), 15_000)
  // 凭证续签：登录态失效时请求会被拒，网关进程保留旧 token 直至过期，云端按 45s 判离线
  if (!refreshTimer) {
    refreshTimer = setInterval(() => {
      if (refreshing) return
      refreshing = true
      void injectGatewayCredentials().finally(() => { refreshing = false })
    }, REFRESH_MS)
  }
}

export async function stopPresenceHeartbeat(): Promise<void> {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
  if (refreshTimer) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
  try {
    await request.delete('/quant/client/offline', {
      params: { app: APP, instanceId: instanceId() },
    })
  } catch {
    // 退出时尽力而为，后端 45s 阈值兜底
  }
}
