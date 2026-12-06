import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { AxiosError } from 'axios'

vi.mock('@/config/server', () => ({
  platformFetch: vi.fn()
}))

vi.mock('@tauri-apps/plugin-log', () => ({ error: vi.fn() }))

import { tauriAdapter } from './tauri-adapter'
import { platformFetch } from '@/config/server'
import { error as logError } from '@tauri-apps/plugin-log'

function mockResponse(status: number, statusText: string, body: string) {
  return {
    status,
    statusText,
    text: () => Promise.resolve(body),
  }
}

function makeConfig(overrides: Record<string, unknown> = {}): any {
  return {
    url: '/api/test',
    method: 'get',
    headers: {},
    data: undefined,
    timeout: 0,
    ...overrides,
  }
}

describe('tauriAdapter', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('正常 GET 转发并解析 JSON', async () => {
    vi.mocked(platformFetch).mockResolvedValue(
      mockResponse(200, 'OK', JSON.stringify({ code: 0, data: { id: 1 } })) as any
    )
    const resp = await tauriAdapter(makeConfig())
    expect(resp.status).toBe(200)
    expect(resp.data).toEqual({ code: 0, data: { id: 1 } })
  })

  it('POST 带 body 转发', async () => {
    vi.mocked(platformFetch).mockResolvedValue(mockResponse(201, 'Created', '{"ok":true}') as any)
    const resp = await tauriAdapter(makeConfig({ method: 'post', data: '{"name":"x"}' }))
    expect(resp.status).toBe(201)
    expect(resp.data).toEqual({ ok: true })
    const callArgs = vi.mocked(platformFetch).mock.calls[0][1] as any
    expect(callArgs.method).toBe('POST')
    expect(callArgs.body).toBe('{"name":"x"}')
  })

  it('方法统一转大写：小写 post 会被网关当扩展方法回 400 空体', async () => {
    vi.mocked(platformFetch).mockResolvedValue(mockResponse(200, 'OK', '{"ok":true}') as any)
    await tauriAdapter(makeConfig({ method: 'put', data: '{"a":1}' }))
    const callArgs = vi.mocked(platformFetch).mock.calls[0][1] as any
    expect(callArgs.method).toBe('PUT')
  })

  it('超时触发 ECONNABORTED', async () => {
    vi.useFakeTimers()
    vi.mocked(platformFetch).mockImplementation((_url: any, opts: any) => {
      return new Promise((_, reject) => {
        opts.signal.addEventListener('abort', () => {
          reject(new DOMException('aborted', 'AbortError'))
        })
      }) as any
    })
    const promise = tauriAdapter(makeConfig({ timeout: 1 }))
    vi.advanceTimersByTime(2)
    await expect(promise).rejects.toMatchObject({ code: AxiosError.ECONNABORTED })
    vi.useRealTimers()
  })

  it('401 状态码触发 ERR_BAD_REQUEST', async () => {
    vi.mocked(platformFetch).mockResolvedValue(mockResponse(401, 'Unauthorized', '{"msg":"no auth"}') as any)
    await expect(tauriAdapter(makeConfig())).rejects.toMatchObject({
      code: AxiosError.ERR_BAD_REQUEST,
      response: { status: 401 }
    })
  })

  it('4xx/5xx 日志不落 Authorization 与响应体', async () => {
    vi.mocked(platformFetch).mockResolvedValue(
      mockResponse(500, 'Internal Server Error', '{"token":"secret-response"}') as any
    )
    await expect(
      tauriAdapter(makeConfig({ headers: { Authorization: 'Bearer secret-token' } }))
    ).rejects.toMatchObject({ response: { status: 500 } })

    expect(logError).toHaveBeenCalled()
    const logged = vi.mocked(logError).mock.calls.map(c => String(c[0])).join('\n')
    expect(logged).not.toContain('secret-token')
    expect(logged).not.toContain('secret-response')
    expect(logged).toContain('bodyLen=')
  })

  it('非 JSON 响应保留原始文本', async () => {
    vi.mocked(platformFetch).mockResolvedValue(mockResponse(200, 'OK', 'plain-text') as any)
    const resp = await tauriAdapter(makeConfig())
    expect(resp.data).toBe('plain-text')
  })

  it('空响应体返回空字符串', async () => {
    vi.mocked(platformFetch).mockResolvedValue(mockResponse(204, 'No Content', '') as any)
    const resp = await tauriAdapter(makeConfig())
    expect(resp.data).toBe('')
  })

  it('网络错误返回 ERR_NETWORK', async () => {
    vi.mocked(platformFetch).mockRejectedValue(new TypeError('fetch failed'))
    await expect(tauriAdapter(makeConfig())).rejects.toMatchObject({ code: 'ERR_NETWORK' })
  })

  it('并发 5 请求互不干扰', async () => {
    vi.mocked(platformFetch).mockImplementation((url: any) => {
      const id = parseInt(url.split('/').pop(), 10)
      return Promise.resolve(mockResponse(200, 'OK', JSON.stringify({ id })) as any)
    })
    const configs = [1, 2, 3, 4, 5].map((id) => makeConfig({ url: `/api/test/${id}` }))
    const results = await Promise.all(configs.map((c) => tauriAdapter(c)))
    expect(results.map((r) => (r.data as any).id)).toEqual([1, 2, 3, 4, 5])
  })

  it('validateStatus 自定义放行 404', async () => {
    vi.mocked(platformFetch).mockResolvedValue(mockResponse(404, 'Not Found', '{"err":"nf"}') as any)
    const resp = await tauriAdapter(makeConfig({ validateStatus: () => true }))
    expect(resp.status).toBe(404)
    expect(resp.data).toEqual({ err: 'nf' })
  })
})