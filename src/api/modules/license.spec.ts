import { beforeEach, describe, expect, it, vi } from 'vitest'

const invokeMock = vi.fn()
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...args: unknown[]) => invokeMock(...args) }))

async function loadLicense() {
  vi.resetModules()
  return await import('./license')
}

beforeEach(() => invokeMock.mockReset())

describe('getLicenseStatus', () => {
  it('透传 Rust 的授权结论与有效期', async () => {
    invokeMock.mockResolvedValue({
      authorized: true,
      reason: 'ok',
      detail: '已授权',
      licensee: '张三',
      edition: 'pro',
      features: ['sim', 'live'],
      expiresAt: '2028-12-31T23:59:59+08:00',
      daysLeft: 757,
      licenseId: 'abc',
      fingerprint: 'A1B2-C3D4-E5F6-0708-0910-1112-1314-1516',
      weakBinding: false,
    })
    const { getLicenseStatus } = await loadLicense()
    const status = await getLicenseStatus()
    expect(status?.authorized).toBe(true)
    expect(status?.daysLeft).toBe(757)
    expect(invokeMock).toHaveBeenCalledWith('get_license_status')
  })

  it('未授权也返回结构化原因，界面不靠抛错判断', async () => {
    invokeMock.mockResolvedValue({
      authorized: false,
      reason: 'expired',
      detail: '许可已于 2026-01-01 到期',
      features: [],
      fingerprint: 'A1B2',
      weakBinding: false,
    })
    const { getLicenseStatus } = await loadLicense()
    const status = await getLicenseStatus()
    expect(status?.authorized).toBe(false)
    expect(status?.reason).toBe('expired')
  })

  it('浏览器环境（无命令）返回 null', async () => {
    invokeMock.mockResolvedValue(undefined)
    const { getLicenseStatus } = await loadLicense()
    expect(await getLicenseStatus()).toBeNull()
  })
})
