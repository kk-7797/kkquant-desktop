import { beforeEach, describe, expect, it, vi } from 'vitest'

const invokeMock = vi.fn()
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...args: unknown[]) => invokeMock(...args) }))

async function loadDevice() {
  vi.resetModules()
  return await import('./device')
}

beforeEach(() => invokeMock.mockReset())

describe('getDeviceFingerprint', () => {
  it('透传 Rust 返回的指纹与组件强度', async () => {
    invokeMock.mockResolvedValue({ fingerprint: 'A1B2-C3D4-E5F6-0708-0910-1112-1314-1516', components: 3, weak: false })
    const { getDeviceFingerprint } = await loadDevice()
    expect(await getDeviceFingerprint()).toEqual({
      fingerprint: 'A1B2-C3D4-E5F6-0708-0910-1112-1314-1516',
      components: 3,
      weak: false,
    })
    expect(invokeMock).toHaveBeenCalledWith('get_device_fingerprint')
  })

  it('空指纹视为读取失败，不把空串当机器码', async () => {
    invokeMock.mockResolvedValue({ fingerprint: '', components: 0, weak: true })
    const { getDeviceFingerprint } = await loadDevice()
    expect(await getDeviceFingerprint()).toBeNull()
  })
})
