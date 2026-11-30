/**
 * 本机请求基座 http.ts 单测：
 * - detailToText：FastAPI detail 字符串/数组/{message}/{msg+loc}/裸对象归一为可读文案；
 * - normalizeLocalError：reqwest / 浏览器各类断网措辞归一成同一句中文提示，业务错误原样抛；
 * - LocalApiError：携带 HTTP 状态与原因码；
 * - localJson：成功透传 JSON 并注入 token / 归属头；非 ok 抛 LocalApiError 并提取 detail 文案与 code。
 */
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'

const invokeMock = vi.fn()
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...args: unknown[]) => invokeMock(...args) }))

const fetchMock = vi.fn()
vi.mock('@/config/server', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/config/server')>()
  return { ...actual, platformFetch: (...args: unknown[]) => fetchMock(...args) }
})

import { detailToText, normalizeLocalError, LocalApiError, localJson } from './http'
import { setOwnerContext } from '@/config/ownerContext'

function jsonResp(body: unknown, ok = true, status = 200) {
  return { ok, status, json: async () => body } as unknown as Response
}

beforeEach(() => {
  invokeMock.mockReset()
  fetchMock.mockReset()
  invokeMock.mockImplementation(async (cmd: string) => {
    if (cmd === 'local_ai_port') return 18788
    if (cmd === 'get_local_ai_token') return 'local-token'
    return ''
  })
})

afterEach(() => {
  setOwnerContext('STANDALONE')
  vi.resetModules()
})

describe('detailToText', () => {
  it('字符串原样返回', () => {
    expect(detailToText('参数非法')).toBe('参数非法')
  })

  it('数组逐条拼接，过滤空值', () => {
    expect(detailToText(['字段A 缺失', '', '字段B 非法'])).toBe('字段A 缺失；字段B 非法')
  })

  it('对象优先取 message', () => {
    expect(detailToText({ message: '用户名错误' })).toBe('用户名错误')
  })

  it('msg 带 loc 时拼成 loc: msg，无 loc 只取 msg', () => {
    expect(detailToText({ msg: '必须大于 0', loc: ['body', 'qty'] })).toBe('body.qty: 必须大于 0')
    expect(detailToText({ msg: '必填' })).toBe('必填')
  })

  it('无 message/msg 的裸对象 JSON 序列化，不再渲染成 [object Object]', () => {
    expect(detailToText({ foo: 1 })).toBe('{"foo":1}')
  })

  it('null / 非对象转字符串', () => {
    expect(detailToText(null)).toBe('null')
    expect(detailToText(123)).toBe('123')
  })
})

describe('normalizeLocalError', () => {
  const offlinePhrases = ['Failed to fetch', 'NetworkError', 'Load failed', 'fetch failed',
    'error sending request for url (http://127.0.0.1:18788)']

  offlinePhrases.forEach((phrase) => {
    it(`断网措辞「${phrase}」归一成引擎未连接提示`, () => {
      expect(() => normalizeLocalError(new Error(phrase))).toThrow(/本机量化引擎.*未连接/)
      try {
        normalizeLocalError(new Error(phrase))
      } catch (e) {
        expect((e as Error).message).toContain('不会回退到云端网关')
      }
    })
  })

  it('业务错误原样抛出，不归一', () => {
    const boom = new Error('策略代码编译失败')
    expect(() => normalizeLocalError(boom)).toThrow(boom)
  })

  it('非 Error 入参包成 Error', () => {
    expect(() => normalizeLocalError('boom')).toThrow('boom')
  })
})

describe('LocalApiError', () => {
  it('携带 status 与原因码', () => {
    const err = new LocalApiError('nonce 过期', 401, 'nonce_expired')
    expect(err).toBeInstanceOf(Error)
    expect(err.name).toBe('LocalApiError')
    expect(err.status).toBe(401)
    expect(err.code).toBe('nonce_expired')
    expect(err.message).toBe('nonce 过期')
  })
})

describe('localJson 请求装配与成功透传', () => {
  it('拼 base+path，注入 JSON 与本机 token，返回解包 JSON', async () => {
    fetchMock.mockResolvedValue(jsonResp({ count: 2, items: [] }))

    const res = await localJson('/api/strategies', { method: 'POST', body: '{}' })

    expect(res).toEqual({ count: 2, items: [] })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://127.0.0.1:18788/api/strategies')
    expect(init.headers['Content-Type']).toBe('application/json')
    expect(init.headers['X-KK-Local-Token']).toBe('local-token')
  })

  it('账号模式带上 X-Owner-Scope / X-Owner-Id 归属头', async () => {
    setOwnerContext('ACCOUNT', 'u-1')
    fetchMock.mockResolvedValue(jsonResp({ ok: true }))

    await localJson('/api/advice')

    const init = fetchMock.mock.calls[0][1]
    expect(init.headers['X-Owner-Scope']).toBe('ACCOUNT')
    expect(init.headers['X-Owner-Id']).toBe('u-1')
  })

  it('单机模式不带归属头', async () => {
    fetchMock.mockResolvedValue(jsonResp({ ok: true }))

    await localJson('/api/advice')

    const init = fetchMock.mock.calls[0][1]
    expect(init.headers['X-Owner-Scope']).toBeUndefined()
    expect(init.headers['X-Owner-Id']).toBeUndefined()
  })
})

describe('localJson 非 ok 错误归一', () => {
  it('detail 为对象时提取 message 文案与原因码', async () => {
    fetchMock.mockResolvedValue(jsonResp(
      { detail: { message: '令牌不匹配', code: 'token_mismatch' } }, false, 401))

    await expect(localJson('/api/x')).rejects.toMatchObject({
      name: 'LocalApiError',
      status: 401,
      message: '令牌不匹配',
      code: 'token_mismatch',
    })
  })

  it('detail 为 422 数组时拼成 loc: msg 文案', async () => {
    fetchMock.mockResolvedValue(jsonResp(
      { detail: [{ msg: '必须大于 0', loc: ['body', 'qty'] }] }, false, 422))

    await expect(localJson('/api/x')).rejects.toMatchObject({
      status: 422,
      message: 'body.qty: 必须大于 0',
    })
  })

  it('无 detail 时回退默认状态文案', async () => {
    fetchMock.mockResolvedValue(jsonResp({}, false, 500))

    await expect(localJson('/api/x')).rejects.toMatchObject({
      status: 500,
      message: '本地引擎不可用 (500)',
    })
  })
})
