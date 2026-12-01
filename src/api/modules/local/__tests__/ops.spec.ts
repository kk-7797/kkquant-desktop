/**
 * 本机引擎 · 运维清空契约测试：锁定 `purge-all` 的路径、方法与 body，
 * 守护返回结果按 `tables / deletedFiles / restartRequired` 原样透出。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const localJsonMock = vi.fn()
vi.mock('../http', () => ({
  localJson: (...args: unknown[]) => localJsonMock(...args),
}))

import { purgeAllLocalData } from '../ops'

beforeEach(() => localJsonMock.mockReset())

describe('purgeAllLocalData 本机整库清空契约', () => {
  it('POST /api/local/ops/purge-all，body 为空对象', async () => {
    localJsonMock.mockResolvedValue({ tables: {}, deletedFiles: [], restartRequired: true })

    const result = await purgeAllLocalData()

    expect(localJsonMock).toHaveBeenCalledWith('/api/local/ops/purge-all', {
      method: 'POST',
      body: '{}',
    })
    expect(result.restartRequired).toBe(true)
  })

  it('各表删除计数与已删文件清单原样透出', async () => {
    localJsonMock.mockResolvedValue({
      tables: { strategy: 3, sync_outbox: 12 },
      deletedFiles: ['accounts.json', 'paper_account.json'],
      restartRequired: true,
    })

    const result = await purgeAllLocalData()

    expect(result.tables).toEqual({ strategy: 3, sync_outbox: 12 })
    expect(result.deletedFiles).toEqual(['accounts.json', 'paper_account.json'])
  })
})
