/**
 * M0-7 同步通道本地技验（不连云端就能验完的一半）
 *
 * 断言的是"发出去的东西对不对"，不是"代码里有这个函数"：
 * - 请求体里不能出现任何归属字段（owner_id 等）——伪造越权必须在本地就被拦住；
 * - Authorization 必须带当前 token，且只发一次（401/403 不重试）；
 * - batchId 必须确定性，重试才是幂等，而不是每重试一次写一遍。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const fetchMock = vi.fn()

vi.mock('@/config/server', () => ({
  platformFetch: (...args: unknown[]) => fetchMock(...args),
  getApiBaseUrl: () => 'https://cloud.example.com'
}))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ token: 'jwt-abc' })
}))

import {
  SYNC_INBOX_PATH,
  SYNC_SCHEMA_VERSION,
  SyncAuthError,
  SyncContractError,
  SyncOwnerMismatchError,
  createSyncBatch,
  makeBatchId,
  pushSyncBatch,
  type SyncBatch
} from '@/api/modules/mobile-sync'

const AS_OF = '2026-11-11T09:30:00+08:00'

function batch(): SyncBatch {
  return createSyncBatch({
    deviceId: 'dev-001',
    asOf: AS_OF,
    items: [
      {
        table: 'advice',
        rowId: 'ad-1',
        op: 'upsert',
        payloadHash: 'sha256:aa',
        payload: { symbol: '300308', side: 'buy', qty: 100 },
        occurredAt: AS_OF
      }
    ]
  })
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' }
  })
}

beforeEach(() => {
  fetchMock.mockReset()
})

describe('同步通道：请求形状', () => {
  it('POST 到 /mobile/sync/inbox，带 Bearer 与 schema 版本，只发一次', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { accepted: 1, duplicated: 0, serverAsOf: AS_OF }))

    const ack = await pushSyncBatch(batch(), { baseUrl: 'http://127.0.0.1:18790', token: 'jwt-abc' })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`http://127.0.0.1:18790${SYNC_INBOX_PATH}`)
    expect(init.method).toBe('POST')
    expect(init.headers.Authorization).toBe('Bearer jwt-abc')
    expect(init.headers['X-Sync-Schema']).toBe(SYNC_SCHEMA_VERSION)
    expect(ack.accepted).toBe(1)
  })

  it('请求体不含任何归属字段（归属只能由服务端从 token 派生）', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { accepted: 1 }))

    const sent = batch()
    await pushSyncBatch(sent, { baseUrl: 'http://127.0.0.1:18790', token: 'jwt-abc' })

    const raw = fetchMock.mock.calls[0][1].body as string
    expect(raw).not.toMatch(/owner_id|ownerId|"owner"|user_id|userId|tenant_id|tenantId/)
  })

  it('请求体里一旦出现 owner_id，本地就拒绝发送（伪造越权不该占用云端往返）', async () => {
    const forged = {
      ...batch(),
      items: [
        {
          table: 'advice',
          rowId: 'ad-2',
          op: 'upsert',
          payloadHash: 'sha256:bb',
          payload: { symbol: '300308', owner_id: 'someone-else' },
          occurredAt: AS_OF
        }
      ]
    } as unknown as SyncBatch

    expect(() => createSyncBatch({ deviceId: 'dev-001', asOf: AS_OF, items: forged.items })).toThrow(
      SyncContractError
    )
    // pushSyncBatch 是 async：抛错表现为 rejected promise，不是同步 throw
    await expect(pushSyncBatch(forged)).rejects.toBeInstanceOf(SyncContractError)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('同步通道：失败语义', () => {
  it('403 映射成 SyncOwnerMismatchError，且不重试', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(403, { msg: '归属与登录态不一致' }))

    await expect(
      pushSyncBatch(batch(), { baseUrl: 'http://127.0.0.1:18790', token: 'jwt-abc' })
    ).rejects.toBeInstanceOf(SyncOwnerMismatchError)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('401 映射成 SyncAuthError，且不重试', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, { msg: 'token 失效' }))

    await expect(
      pushSyncBatch(batch(), { baseUrl: 'http://127.0.0.1:18790', token: 'jwt-abc' })
    ).rejects.toBeInstanceOf(SyncAuthError)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('没有 token 时直接拒绝，不发出请求', async () => {
    await expect(pushSyncBatch(batch(), { baseUrl: 'http://127.0.0.1:18790', token: '' })).rejects.toBeInstanceOf(
      SyncAuthError
    )
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('同一 device + asOf 重试得到同一个 batchId（幂等前提）', () => {
    expect(makeBatchId('dev-001', AS_OF)).toBe(makeBatchId('dev-001', AS_OF))
    expect(makeBatchId('dev-001', AS_OF)).not.toBe(makeBatchId('dev-002', AS_OF))
  })
})
