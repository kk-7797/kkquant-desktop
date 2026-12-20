/**
 * useLogDrawer（B3-9）：日志读取失败不再静默，记录错误并保留已有日志；手动重试成功清错。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const quant = vi.hoisted(() => ({ getEngineLogs: vi.fn() }))
vi.mock('@/api/modules/quant', () => ({ getEngineLogs: quant.getEngineLogs }))
vi.mock('@/composables/core/usePolling', () => ({
  usePolling: () => ({ start: vi.fn(), stop: vi.fn() }),
}))

import { useLogDrawer } from '../composables/useLogDrawer'

const logRow = (id: number) => ({
  id,
  instance_id: 'i1',
  level: 'INFO',
  logger: 'engine',
  message: `line ${id}`,
  ts: '2026-12-20 10:00:00',
})

describe('B3-9 运行日志抽屉读取错误', () => {
  beforeEach(() => {
    quant.getEngineLogs.mockReset()
  })

  it('读取失败记录错误并保留已有日志，重试成功后恢复', async () => {
    const drawer = useLogDrawer()
    drawer.logDrawerInstance.value = { instanceId: 'i1' } as never

    quant.getEngineLogs.mockResolvedValueOnce({ data: { data: { logs: [logRow(1)], latest_id: 1 } } })
    await drawer.loadEngineLogs()
    expect(drawer.logError.value).toBe('')
    expect(drawer.engineLogs).toHaveLength(1)

    quant.getEngineLogs.mockRejectedValueOnce(new Error('logs 500'))
    await drawer.loadEngineLogs()
    expect(drawer.logError.value).toBe('logs 500')
    expect(drawer.engineLogs).toHaveLength(1)

    quant.getEngineLogs.mockResolvedValueOnce({ data: { data: { logs: [logRow(2)], latest_id: 2 } } })
    await drawer.loadEngineLogs()
    expect(drawer.logError.value).toBe('')
    expect(drawer.engineLogs).toHaveLength(2)
  })
})