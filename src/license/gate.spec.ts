import { beforeEach, describe, expect, it, vi } from 'vitest'

const isTauriEnvMock = vi.fn()
const getLicenseStatusMock = vi.fn()
const enforcementMock = vi.fn()

vi.mock('@/config/server', () => ({ isTauriEnv: () => isTauriEnvMock() }))
vi.mock('@/api/modules/license', () => ({
  getLicenseStatus: (...args: unknown[]) => getLicenseStatusMock(...args),
}))
vi.mock('./policy', () => ({ isLicenseEnforcementEnabled: () => enforcementMock() }))

import { ensureLicenseFeature } from './gate'

function status(overrides: Record<string, unknown> = {}) {
  return {
    authorized: true,
    reason: 'ok',
    detail: '已授权',
    edition: 'pro',
    features: ['live'],
    fingerprint: 'A1B2',
    weakBinding: false,
    ...overrides,
  }
}

beforeEach(() => {
  isTauriEnvMock.mockReset()
  getLicenseStatusMock.mockReset()
  enforcementMock.mockReset()
  enforcementMock.mockReturnValue(true)
})

describe('ensureLicenseFeature', () => {
  it('默认不强制：普通用户安装即可用，不读许可状态', async () => {
    enforcementMock.mockReturnValue(false)
    isTauriEnvMock.mockReturnValue(true)
    expect(await ensureLicenseFeature('live')).toEqual({ ok: true })
    expect(getLicenseStatusMock).not.toHaveBeenCalled()
  })

  it('非桌面环境直接放行（本地开发不拦）', async () => {
    isTauriEnvMock.mockReturnValue(false)
    expect(await ensureLicenseFeature('live')).toEqual({ ok: true })
    expect(getLicenseStatusMock).not.toHaveBeenCalled()
  })

  it('桌面环境且已授权、含 live 权限：放行', async () => {
    isTauriEnvMock.mockReturnValue(true)
    getLicenseStatusMock.mockResolvedValue(status())
    expect(await ensureLicenseFeature('live')).toEqual({ ok: true })
  })

  it('未授权：拒绝并给出可读原因', async () => {
    isTauriEnvMock.mockReturnValue(true)
    getLicenseStatusMock.mockResolvedValue(
      status({ authorized: false, reason: 'no_license', detail: '未找到许可文件' })
    )
    const res = await ensureLicenseFeature('live')
    expect(res.ok).toBe(false)
    expect(res.reason).toContain('未导入许可文件')
  })

  it('已授权但许可不含 live：拒绝', async () => {
    isTauriEnvMock.mockReturnValue(true)
    getLicenseStatusMock.mockResolvedValue(status({ features: ['cloud'] }))
    const res = await ensureLicenseFeature('live')
    expect(res.ok).toBe(false)
    expect(res.reason).toContain('实盘交易')
  })

  it('读不到许可状态：拒绝（失败即关闭，不放行）', async () => {
    isTauriEnvMock.mockReturnValue(true)
    getLicenseStatusMock.mockResolvedValue(null)
    expect((await ensureLicenseFeature('live')).ok).toBe(false)
  })
})
