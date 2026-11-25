/**
 * 转存上传端（§16.8 第 3 项）：本机策略 → 云端策略库 → 本机记账。
 *
 * 关键口径不是"能发请求"，而是字段别错位：
 *  - Java 的 `strategy_source` 才是策略源码，本机 `code` 必须落到这里；
 *  - 云端回的是 `R<Long>`，strategyId 在 `data` 里，取不到就得报错而不是记个空 id；
 *  - 云端成功但本机记账失败时，错误必须带着云端 id 抛出来（否则这条副本成孤儿）。
 */
import { describe, expect, it, vi, beforeEach } from 'vitest'

const invokeMock = vi.fn()
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...a: unknown[]) => invokeMock(...a) }))

const fetchMock = vi.fn()
vi.mock('@/config/server', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/config/server')>()
  return { ...actual, platformFetch: (...a: unknown[]) => fetchMock(...a) }
})

const addStrategyMock = vi.hoisted(() => vi.fn())
vi.mock('@/api/modules/quant', () => ({ addStrategy: (...a: unknown[]) => addStrategyMock(...a) }))

const ID = 'loc-strat-1'

function json(body: unknown) {
  return { ok: true, status: 200, json: async () => body } as unknown as Response
}

beforeEach(() => {
  invokeMock.mockReset()
  fetchMock.mockReset()
  addStrategyMock.mockReset()
  invokeMock.mockImplementation(async (cmd: string) => {
    if (cmd === 'local_ai_port') return 18788
    if (cmd === 'get_local_ai_token') return 'local-token'
    return ''
  })
})

async function load() {
  vi.resetModules()
  return await import('@/api/modules/local')
}

describe('uploadLocalStrategyToCloud', () => {
  it('取最新版本代码/参数 → 写云端策略 → 回写 cloud-link', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith(`/api/strategy/${ID}/versions`)) {
        return json({
          count: 2,
          items: [
            { strategy_id: ID, version: 1, code: 'v1 code', params: { old: 1 }, created_at: '' },
            { strategy_id: ID, version: 3, code: 'v3 code', params: { fast: 10, slow: 30 }, created_at: '' }
          ]
        })
      }
      if (String(url).endsWith(`/api/strategy/${ID}/cloud-link`)) {
        return json({ id: ID, name: '双均线', storage_state: 'cloud_linked', cloud_id: '778' })
      }
      throw new Error(`unexpected ${url}`)
    })
    addStrategyMock.mockResolvedValue({ data: { code: 200, msg: 'ok', data: 778 } })

    const mod = await load()
    const r = await mod.uploadLocalStrategyToCloud(ID, '  双均线  ')

    expect(r.cloudId).toBe('778')
    expect(r.strategy.storage_state).toBe('cloud_linked')

    const payload = addStrategyMock.mock.calls[0][0] as Record<string, any>
    expect(payload.strategyName).toBe('双均线')
    expect(payload.strategySource).toBe('v3 code') // 最新版本，不是 v1
    expect(JSON.parse(payload.strategyJson)).toEqual({ fast: 10, slow: 30 })
    expect(payload.status).toBe('DRAFT')
    expect(String(payload.strategyCode)).toMatch(/^KKL_/)
    expect(payload.description).toContain(`版本 3`)

    const link = fetchMock.mock.calls.find((c) => String(c[0]).endsWith('/cloud-link'))
    expect(link).toBeTruthy()
    // 回写 cloud-link 时 rev 取本机最新版本号（latest.version），样例里最新是 v3
    expect(JSON.parse(String((link as any)[1].body))).toEqual({ cloud_id: '778', rev: 3 })
  })

  it('本机策略没有代码就停在本机，不发云端请求', async () => {
    fetchMock.mockResolvedValue(json({ count: 0, items: [] }))
    const mod = await load()
    await expect(mod.uploadLocalStrategyToCloud(ID)).rejects.toThrow(/没有可上传的代码/)
    expect(addStrategyMock).not.toHaveBeenCalled()
  })

  it('云端不回 strategyId：报错并指出云端没接单，不记空 id', async () => {
    fetchMock.mockResolvedValue(
      json({ count: 1, items: [{ strategy_id: ID, version: 1, code: 'x', params: {}, created_at: '' }] })
    )
    addStrategyMock.mockResolvedValue({ data: { code: 500, msg: '策略名称已存在', data: null } })

    const mod = await load()
    await expect(mod.uploadLocalStrategyToCloud(ID)).rejects.toThrow(/策略名称已存在/)
  })

  it('云端已存但本机记账失败：错误带上云端 id，便于对账', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith(`/api/strategy/${ID}/versions`)) {
        return json({ count: 1, items: [{ strategy_id: ID, version: 1, code: 'x', params: {}, created_at: '' }] })
      }
      if (String(url).endsWith('/cloud-link')) {
        return { ok: false, status: 404, json: async () => ({ detail: '策略不存在' }) } as unknown as Response
      }
      throw new Error(`unexpected ${url}`)
    })
    addStrategyMock.mockResolvedValue({ data: { code: 200, data: 901 } })

    const mod = await load()
    await expect(mod.uploadLocalStrategyToCloud(ID)).rejects.toMatchObject({ cloudId: '901' })
  })

  it('云端副本 rev 更高：409 不静默覆盖，错误标记 conflict 并保留云端 id', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith(`/api/strategy/${ID}/versions`)) {
        return json({ count: 1, items: [{ strategy_id: ID, version: 2, code: 'x', params: {}, created_at: '' }] })
      }
      if (String(url).endsWith('/cloud-link')) {
        // 本机引擎的 P5 冲突响应：409 + detail{code,conflictId,message}
        return {
          ok: false,
          status: 409,
          json: async () => ({
            detail: {
              code: 'SYNC_CONFLICT',
              conflictId: 'cf-1',
              message: '云端副本已到 rev 5，本次转存基于 rev 2'
            }
          })
        } as unknown as Response
      }
      throw new Error(`unexpected ${url}`)
    })
    addStrategyMock.mockResolvedValue({ data: { code: 200, data: 902 } })

    const mod = await load()
    // conflict 标记让 UI 引导到"同步冲突裁决"，而不是让用户反复重试转存
    await expect(mod.uploadLocalStrategyToCloud(ID)).rejects.toMatchObject({
      conflict: true, cloudId: '902'
    })
  })
})
