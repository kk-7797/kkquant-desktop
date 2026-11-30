/**
 * mobile-sync.ts 纯函数契约测试：Retry-After 解析、归属字段深度自查、确定性批号、批次装配。
 * 不触发 fetch / user store；仅加载模块纯逻辑部分。
 */
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/config/server', () => ({ platformFetch: vi.fn(), getApiBaseUrl: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: vi.fn() }))

import {
  assertNoOwnerFields,
  createSyncBatch,
  makeBatchId,
  parseRetryAfter,
  SyncContractError,
} from './mobile-sync'

describe('parseRetryAfter Retry-After 解析', () => {
  it('空值返回 undefined', () => {
    expect(parseRetryAfter(null)).toBeUndefined()
    expect(parseRetryAfter(undefined)).toBeUndefined()
    expect(parseRetryAfter('')).toBeUndefined()
  })

  it('纯秒数字符串解析为正数；0 或负数返回 undefined', () => {
    expect(parseRetryAfter('30')).toBe(30)
    expect(parseRetryAfter('  15  ')).toBe(15)
    expect(parseRetryAfter('0')).toBeUndefined()
  })

  it('无法解析的字符串返回 undefined', () => {
    expect(parseRetryAfter('abc')).toBeUndefined()
    expect(parseRetryAfter('1.5x')).toBeUndefined()
  })

  it('HTTP 日期换算为剩余秒数；过去日期返回 undefined', () => {
    const future = new Date(Date.now() + 60_000).toUTCString()
    const secs = parseRetryAfter(future)
    expect(secs).toBeGreaterThan(0)
    expect(secs).toBeLessThanOrEqual(60)

    const past = new Date(Date.now() - 60_000).toUTCString()
    expect(parseRetryAfter(past)).toBeUndefined()
  })
})

describe('assertNoOwnerFields 归属字段自查', () => {
  it('合法批次字段不抛错', () => {
    expect(() =>
      assertNoOwnerFields({
        table: 'advice', rowId: 'r1', op: 'upsert', payloadHash: 'h',
        payload: { score: 3 }, occurredAt: '2026-11-30T00:00:00Z',
      })
    ).not.toThrow()
  })

  it('顶层命中禁止字段抛 SyncContractError 并带 JSON 路径', () => {
    expect.assertions(3)
    try {
      assertNoOwnerFields({ owner_id: 'u1' })
    } catch (e) {
      expect(e).toBeInstanceOf(SyncContractError)
      expect((e as SyncContractError).path).toBe('$.owner_id')
      expect((e as Error).message).toContain('owner_id')
    }
  })

  it('嵌套对象与数组递归扫描，命中带完整路径', () => {
    expect.assertions(2)
    try {
      assertNoOwnerFields({ items: [{ payload: { userId: 'u1' } }] })
    } catch (e) {
      expect(e).toBeInstanceOf(SyncContractError)
      expect((e as SyncContractError).path).toBe('$.items[0].payload.userId')
    }
  })

  it('标量与 null 不抛错', () => {
    expect(() => assertNoOwnerFields(null)).not.toThrow()
    expect(() => assertNoOwnerFields('string')).not.toThrow()
    expect(() => assertNoOwnerFields([1, 2, 3])).not.toThrow()
  })
})

describe('makeBatchId 确定性批号', () => {
  it('同一设备同一时点得到同一批号，不含随机数/时间戳', () => {
    expect(makeBatchId('dev-1', '2026-11-30T01:00:00Z')).toBe('dev-1@2026-11-30T01:00:00Z')
    expect(makeBatchId('dev-1', '2026-11-30T01:00:00Z')).toBe(makeBatchId('dev-1', '2026-11-30T01:00:00Z'))
  })
})

describe('createSyncBatch 批次装配', () => {
  const items = [{
    table: 'alert' as const, rowId: 'a1', op: 'upsert' as const,
    payloadHash: 'h1', payload: { level: 'WARN' }, occurredAt: '2026-11-30T02:00:00Z',
  }]

  it('装配 batchId/deviceId/asOf/items，batchId 由设备与时点确定性生成', () => {
    const batch = createSyncBatch({ deviceId: 'dev-9', asOf: '2026-11-30T02:00:00Z', items })
    expect(batch.batchId).toBe('dev-9@2026-11-30T02:00:00Z')
    expect(batch.deviceId).toBe('dev-9')
    expect(batch.asOf).toBe('2026-11-30T02:00:00Z')
    expect(batch.items).toBe(items)
  })

  it('批次内混入归属字段时本地自查抛错，不对外发出', () => {
    expect(() =>
      createSyncBatch({
        deviceId: 'dev-9',
        asOf: '2026-11-30T02:00:00Z',
        items: [{ ...items[0], payload: { ownerId: 'u1' } }],
      })
    ).toThrow(SyncContractError)
  })
})
