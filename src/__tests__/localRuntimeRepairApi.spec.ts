/**
 * repairLocalRuntime 接口层：必须在 invoke 前订阅进度事件（几分钟的重建过程
 * 不能漏掉任何阶段），且无论成功失败都要退订（避免每次修复堆一个监听器）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const invokeMock = vi.fn()
const listenMock = vi.fn()
const unlistenMock = vi.fn()

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (...args: unknown[]) => invokeMock(...args)
}))

vi.mock('@tauri-apps/api/event', () => ({
  listen: (...args: unknown[]) => listenMock(...args)
}))

import { repairLocalRuntime, type RepairProgress } from '@/api/modules/local'

// 记录调用顺序：订阅必须在命令发出之前完成
const order: string[] = []

beforeEach(() => {
  invokeMock.mockReset()
  listenMock.mockReset()
  unlistenMock.mockReset()
  order.length = 0
  listenMock.mockImplementation(async (_event: string, _handler: unknown) => {
    order.push('listen')
    return unlistenMock
  })
  invokeMock.mockImplementation(async () => {
    order.push('invoke')
    return 'local runtime ready on 127.0.0.1:18788'
  })
})

describe('repairLocalRuntime 接口层', () => {
  it('先订阅 runtime:repair-progress 再调用命令，结束后退订', async () => {
    const r = await repairLocalRuntime()
    expect(order).toEqual(['listen', 'invoke'])
    expect(listenMock.mock.calls[0][0]).toBe('runtime:repair-progress')
    expect(unlistenMock).toHaveBeenCalledTimes(1)
    expect(r).toEqual({ ok: true, detail: 'local runtime ready on 127.0.0.1:18788' })
  })

  it('把事件 payload 转给进度回调', async () => {
    let handler: ((e: { payload: RepairProgress }) => void) | undefined
    listenMock.mockImplementation(async (_event: string, h: unknown) => {
      handler = h as (e: { payload: RepairProgress }) => void
      return unlistenMock
    })
    // 命令执行中推一个阶段事件
    invokeMock.mockImplementation(async () => {
      handler?.({ payload: { stage: 'rebuilding', message: '正在重建隔离环境…' } })
      return 'ok'
    })
    const seen: RepairProgress[] = []
    await repairLocalRuntime((p) => seen.push(p))
    expect(seen).toEqual([{ stage: 'rebuilding', message: '正在重建隔离环境…' }])
  })

  it('命令失败时 ok=false 且保留原始原因，仍然退订', async () => {
    invokeMock.mockImplementation(async () => {
      order.push('invoke')
      throw new Error('修复正在进行中，请勿重复点击')
    })
    const r = await repairLocalRuntime()
    expect(r.ok).toBe(false)
    expect(r.detail).toContain('请勿重复点击')
    expect(unlistenMock).toHaveBeenCalledTimes(1)
  })
})
