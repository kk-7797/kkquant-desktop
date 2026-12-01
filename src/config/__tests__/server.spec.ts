import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const { pluginFetch, invokeMock } = vi.hoisted(() => ({
  pluginFetch: vi.fn(),
  invokeMock: vi.fn()
}))

vi.mock('@tauri-apps/plugin-http', () => ({
  fetch: (...args: unknown[]) => pluginFetch(...args)
}))
vi.mock('@tauri-apps/api/core', () => ({
  invoke: (...args: unknown[]) => invokeMock(...args),
  Channel: class {
    onmessage: ((msg: unknown) => void) | null = null
  }
}))
vi.mock('@tauri-apps/plugin-store', () => ({
  load: vi.fn(async () => ({
    get: async () => null,
    set: async () => {},
    save: async () => {}
  }))
}))

import {
  initServerConfig,
  isRemoteProxyEnabled,
  isTauriEnv,
  platformFetch,
  platformStreamFetch,
  setApiBaseUrl
} from '@/config/server'

function enterTauri(): void {
  ;(window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {}
}

function leaveTauri(): void {
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__
}

describe('config/server 出网分流（批次 B3）', () => {
  beforeEach(() => {
    leaveTauri()
    pluginFetch.mockReset()
    invokeMock.mockReset()
    pluginFetch.mockResolvedValue(new Response('ok', { status: 200 }))
  })

  afterEach(() => {
    leaveTauri()
  })

  it('isTauriEnv 依据 __TAURI_INTERNALS__ 判定', () => {
    expect(isTauriEnv()).toBe(false)
    enterTauri()
    expect(isTauriEnv()).toBe(true)
  })

  it('远程受控代理已默认开启', () => {
    expect(isRemoteProxyEnabled()).toBe(true)
  })

  it('浏览器环境走原生 fetch，不触碰 plugin-http / invoke', async () => {
    const nativeFetch = vi.fn(async () => new Response('native', { status: 200 }))
    vi.stubGlobal('fetch', nativeFetch)
    const resp = await platformFetch('https://api.kkquant.com/ping')
    expect(nativeFetch).toHaveBeenCalledTimes(1)
    expect(pluginFetch).not.toHaveBeenCalled()
    expect(invokeMock).not.toHaveBeenCalled()
    expect(await resp.text()).toBe('native')
    vi.unstubAllGlobals()
  })

  it('Tauri + 本机回环：始终走 plugin-http', async () => {
    enterTauri()
    await platformFetch('http://127.0.0.1:18788/api/health')
    expect(pluginFetch).toHaveBeenCalledTimes(1)
    expect(invokeMock).not.toHaveBeenCalled()
  })

  it('Tauri + 非回环：走 net_request 并还原 Response', async () => {
    enterTauri()
    invokeMock.mockImplementation(async (cmd: string) => {
      if (cmd === 'net_request') {
        return { status: 201, headers: { 'x-trace': 'abc' }, body: '{"ok":true}' }
      }
      throw new Error(`unexpected command: ${cmd}`)
    })

    const resp = await platformFetch('https://api.kkquant.com/quant/list', { method: 'POST' })
    expect(pluginFetch).not.toHaveBeenCalled()
    const [cmd, payload] = invokeMock.mock.calls[0] as [
      string,
      { req: { url: string; method: string } }
    ]
    expect(cmd).toBe('net_request')
    expect(payload.req.url).toBe('https://api.kkquant.com/quant/list')
    expect(payload.req.method).toBe('POST')
    expect(resp.status).toBe(201)
    expect(resp.headers.get('x-trace')).toBe('abc')
    expect(await resp.text()).toBe('{"ok":true}')
  })

  it('Tauri + 非回环：abort 能中断等待并抛 AbortError', async () => {
    enterTauri()
    invokeMock.mockImplementation(() => new Promise(() => {}))
    const controller = new AbortController()
    const pending = platformFetch('https://api.kkquant.com/slow', { signal: controller.signal })
    controller.abort()
    await expect(pending).rejects.toThrow(/abort/i)
  })

  it('Tauri + 非回环流式：net_stream 的分块拼成可读流', async () => {
    enterTauri()
    invokeMock.mockImplementation(async (cmd: string, payload: Record<string, unknown>) => {
      if (cmd === 'net_stream') {
        const ch = payload.onEvent as { onmessage: (msg: unknown) => void }
        ch.onmessage({
          kind: 'start',
          status: 200,
          headers: { 'content-type': 'text/event-stream' }
        })
        ch.onmessage({ kind: 'chunk', data: Array.from(new TextEncoder().encode('data: hi\n\n')) })
        ch.onmessage({ kind: 'done' })
        return null
      }
      if (cmd === 'net_abort') return null
      throw new Error(`unexpected command: ${cmd}`)
    })

    const resp = await platformStreamFetch('https://api.kkquant.com/quant/stream/connect')
    expect(pluginFetch).not.toHaveBeenCalled()
    expect(resp.status).toBe(200)
    expect(await resp.text()).toBe('data: hi\n\n')
  })

  it('初始化网关配置时把 host 同步进 Rust 白名单', async () => {
    enterTauri()
    invokeMock.mockImplementation(async (cmd: string) => {
      if (cmd === 'get_gateway_allow') return { hosts: ['old.host'], official_suffixes: [] }
      if (cmd === 'set_gateway_allow') return null
      throw new Error(`unexpected command: ${cmd}`)
    })

    await initServerConfig()
    await setApiBaseUrl('http://100.64.1.20:9999')
    expect(invokeMock).toHaveBeenCalledWith('set_gateway_allow', {
      cfg: { hosts: ['old.host', '100.64.1.20'], official_suffixes: [] }
    })
  })
})