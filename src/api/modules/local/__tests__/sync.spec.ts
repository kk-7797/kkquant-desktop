/**
 * 本机引擎 · 同步域单测（批次 C2：`local.ts` 拆出 `local/sync.ts` 后的护栏）。
 *
 * 重点不是"请求发出去了"，而是失败语义不能被拆散：
 * - cursor 拿不到返回 null（调用方据此放弃本轮，而不是从 0 重拉）；
 * - 应用一页失败返回 null（整页回滚，游标不动）；
 * - 冲突列表失败返回 []（界面显示"没有冲突"与"读不到"必须区分在 status 卡上，这里只保证不抛）；
 * - 字段映射 local_only → localOnly（snake_case 服务端 / camelCase 前端，写错就静默显示 0）。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { localJson, listLocalStrategies, linkOfSlot, linkedStrategyIds } = vi.hoisted(() => ({
  localJson: vi.fn(),
  listLocalStrategies: vi.fn(),
  linkOfSlot: vi.fn(),
  linkedStrategyIds: vi.fn()
}))

vi.mock('@/api/modules/local/http', () => ({
  localJson: (...args: unknown[]) => localJson(...args)
}))
vi.mock('@/api/modules/local', () => ({
  listLocalStrategies: (...args: unknown[]) => listLocalStrategies(...args)
}))
vi.mock('@/utils/account-claim', () => ({
  linkOfSlot: (...args: unknown[]) => linkOfSlot(...args)
}))
vi.mock('@/config/dataDomain', () => ({
  linkedStrategyIds: (...args: unknown[]) => linkedStrategyIds(...args)
}))

import {
  applyLocalSyncChanges,
  getLocalOutboxStats,
  getLocalSyncCursor,
  listLocalSyncConflicts,
  resolveLocalSyncConflict
} from '@/api/modules/local/sync'

beforeEach(() => {
  localJson.mockReset()
  listLocalStrategies.mockReset()
  linkOfSlot.mockReset()
  linkedStrategyIds.mockReset()
  linkedStrategyIds.mockReturnValue([])
})

describe('local/sync 拉取与出箱', () => {
  it('cursor 正常返回 lastSeq', async () => {
    localJson.mockResolvedValue({ lastSeq: 42 })
    await expect(getLocalSyncCursor('advice')).resolves.toBe(42)
    expect(localJson).toHaveBeenCalledWith('/api/local/sync/cursor?stream=advice')
  })

  it('cursor 读不到时返回 null（不从 0 重拉）', async () => {
    localJson.mockRejectedValue(new Error('engine down'))
    await expect(getLocalSyncCursor('alert')).resolves.toBeNull()
  })

  it('apply 失败返回 null（整页回滚语义）', async () => {
    localJson.mockRejectedValue(new Error('boom'))
    await expect(
      applyLocalSyncChanges({ stream: 'advice', items: [], nextSeq: 7 })
    ).resolves.toBeNull()
  })

  it('冲突列表失败返回空数组，不向上抛', async () => {
    localJson.mockRejectedValue(new Error('boom'))
    await expect(listLocalSyncConflicts()).resolves.toEqual([])
  })

  it('裁决冲突：POST 到正确路径并原样带 resolution', async () => {
    localJson.mockResolvedValue({ ok: true, conflicts: 0 })
    await expect(resolveLocalSyncConflict('c-1', 'save_as_copy')).resolves.toEqual({
      ok: true,
      conflicts: 0
    })
    expect(localJson).toHaveBeenCalledWith('/api/local/sync/conflicts/c-1/resolve', {
      method: 'POST',
      body: JSON.stringify({ resolution: 'save_as_copy' })
    })
  })

  it('出箱统计：local_only 映射为 localOnly，且透传策略白名单', async () => {
    localJson.mockResolvedValue({
      pending: 3,
      synced: 1,
      local_only: 2,
      earliest_retry_at: '2026-12-01T10:00:00Z'
    })
    const stats = await getLocalOutboxStats(['s-1'])
    expect(stats).toMatchObject({ pending: 3, synced: 1, localOnly: 2 })
    expect(stats?.earliestRetryAt).toBe('2026-12-01T10:00:00Z')
    const [url] = localJson.mock.calls[0] as [string]
    expect(url).toContain('/api/local/sync-outbox/stats')
    expect(url).toContain('strategy_ids=s-1')
  })

  it('出箱统计：缺 pending 字段时返回 null，而不是造一个 0', async () => {
    localJson.mockResolvedValue({ synced: 1 })
    await expect(getLocalOutboxStats(['s-1'])).resolves.toBeNull()
  })
})