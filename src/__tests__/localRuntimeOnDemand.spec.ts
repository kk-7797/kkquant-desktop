/**
 * 在线模式"本机运行"的按需拉起（D2 承诺的落地缺口）。
 *
 * 背景：单机模式在启动期由 Layout 兜底拉起引擎；在线模式刻意不在启动期起引擎。
 * 于是"在线模式（含免费档）想把策略在本机跑"时，没有任何人负责把引擎叫起来——
 * 本机请求只会等满 40s 然后报"引擎未连接"。修法是在探活失败时踢一次
 * `start_local_runtime`（Rust 侧幂等，端口上有实例就直接复用）。
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const invokeMock = vi.fn()
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...args: unknown[]) => invokeMock(...args) }))

const fetchMock = vi.fn()
// 只替身 platformFetch 不够：local.ts 现在还会 import 上传用的 quant.ts → api/base.ts，
// 而 base.ts 会从 '@/config/server' 取 isTauriEnv / getApiBaseUrl。整模块替换会把这两个
// 导出抹掉，报 "No isTauriEnv export"。所以用 importActual 保留其余导出。
vi.mock('@/config/server', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/config/server')>()
  return {
    ...actual,
    platformFetch: (...args: unknown[]) => fetchMock(...args)
  }
})

/** 引擎是否已"起来"：mock 的 start_local_runtime 会把它置 true */
let engineUp = false

function healthResp() {
  return { ok: true, json: async () => ({ ok: engineUp }) } as unknown as Response
}
function jsonResp(body: unknown) {
  return { ok: true, json: async () => body } as unknown as Response
}

beforeEach(() => {
  engineUp = false
  invokeMock.mockReset()
  fetchMock.mockReset()
  invokeMock.mockImplementation(async (cmd: string) => {
    if (cmd === 'local_ai_port') return 18788
    if (cmd === 'get_local_ai_token') return 'local-token'
    if (cmd === 'start_local_runtime') {
      // 模拟真实运行时：拉起成功后引擎就能探活通
      engineUp = true
      return 'started'
    }
    return ''
  })
})

afterEach(() => {
  vi.resetModules()
})

describe('在线模式按需拉起本机引擎', () => {
  it('请求撞上"连接被拒"时会踢一次 start_local_runtime 并重试成功', async () => {
    let firstBizCall = true
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith('/api/health')) return healthResp()
      if (firstBizCall) {
        firstBizCall = false
        throw new TypeError('Failed to fetch')
      }
      return jsonResp({ count: 2, templates: [] })
    })

    vi.resetModules()
    const mod = await import('@/api/modules/local')
    const res = await mod.listLocalStrategyTemplates()

    expect(res.count).toBe(2)
    const kicks = invokeMock.mock.calls.filter((c) => c[0] === 'start_local_runtime')
    expect(kicks.length).toBe(1)
  })

  it('引擎已健康后不再重复踢（每次失败都 spawn 会堆进程）', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith('/api/health')) return healthResp()
      return jsonResp({ count: 1, templates: [] })
    })
    engineUp = true // 引擎本来就在跑：请求一次就通，压根不走兜底路径

    vi.resetModules()
    const mod = await import('@/api/modules/local')
    await mod.listLocalStrategyTemplates()
    await mod.listLocalStrategyTemplates()

    const kicks = invokeMock.mock.calls.filter((c) => c[0] === 'start_local_runtime')
    expect(kicks.length).toBe(0)
  })

  it('localChat 走同一条兜底：先等引擎就绪再重试，而不是直接报"未连接"', async () => {
    let firstChatCall = true
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith('/api/health')) return healthResp()
      if (firstChatCall) {
        firstChatCall = false
        throw new TypeError('Failed to fetch')
      }
      return jsonResp({ reply: '离线规则回复', tool_calls: [], advice_card: null })
    })

    vi.resetModules()
    const mod = await import('@/api/modules/local')
    const resp = await mod.localChat('你好')

    expect(resp.reply).toBe('离线规则回复')
    const kicks = invokeMock.mock.calls.filter((c) => c[0] === 'start_local_runtime')
    expect(kicks.length).toBe(1)
  })
})
