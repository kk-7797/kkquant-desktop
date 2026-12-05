/**
 * 统一登录分发：KKQuant 桌面登录一次，交易客户端的在线状态也要亮起来。
 *
 * 单机模式的注入口是本机网关（17800）；在线模式不启网关，客户端自己监听 17801。
 * 这里断言桌面端"先客户端、再网关"的注入顺序，避免在线模式的交易客户端在云端消失。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const { postMock, localJsonMock } = vi.hoisted(() => ({
  postMock: vi.fn(),
  localJsonMock: vi.fn()
}))

vi.mock('@/api/base', () => ({
  default: { post: postMock },
  getBaseURL: () => 'http://cloud.example:9999'
}))

vi.mock('@/api/modules/local', () => ({
  localJson: localJsonMock
}))

import { injectGatewayCredentials } from '@/api/modules/presence'

type FetchCall = [url: string, init?: RequestInit]
type FetchMock = { mock: { calls: FetchCall[] } }

const TOKEN = 'p'.repeat(48)

function presenceTokenResponse() {
  return { data: { data: { token: TOKEN } } }
}

/** 只保留 KKTRADE 那次注入打到的地址，其它 app 的请求不参与断言。 */
function kktradeHits(fetchMock: FetchMock): string[] {
  return fetchMock.mock.calls
    .map((call) => String(call[0]))
    .filter((url) => url.includes('/v1/internal/presence-credentials'))
}

function okFetch() {
  return vi.fn<(...args: FetchCall) => Promise<Response>>(
    async () => new Response('{"accepted":true}', { status: 200 })
  )
}

beforeEach(() => {
  postMock.mockReset().mockResolvedValue(presenceTokenResponse())
  localJsonMock.mockReset().mockImplementation(async (path: string) => {
    if (path === '/api/runtime/endpoints') {
      return { kkdate_url: 'http://127.0.0.1:8787', kktrade_url: 'http://127.0.0.1:17800' }
    }
    return {}
  })
})

describe('三端在线状态统一分发', () => {
  it('在线模式：客户端 17801 在听，就注给它，不再打本机网关', async () => {
    const fetchMock = okFetch()
    vi.stubGlobal('fetch', fetchMock)

    await injectGatewayCredentials()

    expect(kktradeHits(fetchMock)).toEqual(['http://127.0.0.1:17801/v1/internal/presence-credentials'])
    const hit = fetchMock.mock.calls.find((call) => String(call[0]).includes(':17801'))
    expect(JSON.parse(String(hit?.[1]?.body))).toEqual({
      token: TOKEN,
      cloud_url: 'http://cloud.example:9999'
    })
  })

  it('单机模式：客户端 17801 不在听，回落到本机网关 17800', async () => {
    const fetchMock = vi.fn<(...args: FetchCall) => Promise<Response>>(async (url) => {
      if (String(url).includes(':17801')) throw new TypeError('fetch failed')
      return new Response('{"accepted":true}', { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)

    await injectGatewayCredentials()

    expect(kktradeHits(fetchMock)).toEqual([
      'http://127.0.0.1:17801/v1/internal/presence-credentials',
      'http://127.0.0.1:17800/v1/internal/presence-credentials'
    ])
  })

  it('每个 app 单独换 token：交易客户端不能拿桌面端的凭证冒充', async () => {
    vi.stubGlobal('fetch', okFetch())

    await injectGatewayCredentials()

    const apps = postMock.mock.calls.map((call) => (call[2] as { params?: { app?: string } })?.params?.app)
    expect(apps).toEqual(['KK_QUANT_DESKTOP', 'KKDATACENTER', 'KKTRADE'])
  })
})
