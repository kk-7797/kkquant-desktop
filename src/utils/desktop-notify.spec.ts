import { beforeEach, describe, expect, it, vi } from 'vitest'

const plugin = vi.hoisted(() => ({
  isPermissionGranted: vi.fn(),
  requestPermission: vi.fn(),
  sendNotification: vi.fn(),
}))
vi.mock('@tauri-apps/plugin-notification', () => plugin)

import { notifyDesktop } from '@/utils/desktop-notify'

beforeEach(() => {
  vi.clearAllMocks()
})

describe('notifyDesktop 桌面通知三态', () => {
  it('已有权限 → 发送通知，返回 sent', async () => {
    plugin.isPermissionGranted.mockResolvedValue(true)
    await expect(notifyDesktop('标题', '内容')).resolves.toBe('sent')
    expect(plugin.sendNotification).toHaveBeenCalledWith({ title: '标题', body: '内容' })
  })

  it('无权限但请求后获批 → 发送，返回 sent', async () => {
    plugin.isPermissionGranted.mockResolvedValue(false)
    plugin.requestPermission.mockResolvedValue('granted')
    await expect(notifyDesktop('t', 'b')).resolves.toBe('sent')
  })

  it('权限被拒 → 返回 denied，不发送', async () => {
    plugin.isPermissionGranted.mockResolvedValue(false)
    plugin.requestPermission.mockResolvedValue('denied')
    await expect(notifyDesktop('t', 'b')).resolves.toBe('denied')
    expect(plugin.sendNotification).not.toHaveBeenCalled()
  })

  it('环境无 Tauri 插件（调用抛错）→ 返回 unavailable', async () => {
    plugin.isPermissionGranted.mockRejectedValue(new Error('no tauri'))
    await expect(notifyDesktop('t', 'b')).resolves.toBe('unavailable')
  })
})
