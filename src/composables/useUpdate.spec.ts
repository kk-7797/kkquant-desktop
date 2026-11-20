import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useUpdate } from './useUpdate'
import { useUserStore } from '@/stores/user'

vi.mock('./useTauri', () => ({
  isTauri: vi.fn(() => false),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn())
}))

import { isTauri, invoke } from './useTauri'

describe('useUpdate', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(isTauri).mockReturnValue(false)
    const userStore = useUserStore()
    userStore.sessionMode = 'ONLINE'
  })

  describe('checkUpdate', () => {
    it('should not invoke when user is in standalone mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      const userStore = useUserStore()
      userStore.sessionMode = 'STANDALONE'
      const { checkUpdate } = useUpdate()
      const info = await checkUpdate()
      expect(info.available).toBe(false)
      expect(invoke).not.toHaveBeenCalled()
    })

    it('should return unavailable when not in Tauri', async () => {
      vi.mocked(isTauri).mockReturnValue(false)
      const { checkUpdate } = useUpdate()
      const info = await checkUpdate()
      expect(info.available).toBe(false)
      expect(info.version).toBe('')
    })

    it('should invoke check_update and update store in Tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue({ available: true, version: '2.0.0', notes: '新版本' })
      const { checkUpdate } = useUpdate()
      const info = await checkUpdate()
      expect(invoke).toHaveBeenCalledWith('check_update')
      expect(info.available).toBe(true)
      expect(info.version).toBe('2.0.0')
    })

    it('should set checking to true during check', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue({ available: false, version: '', notes: '' })
      const { checkUpdate, checking } = useUpdate()
      const promise = checkUpdate()
      expect(checking.value).toBe(true)
      await promise
      expect(checking.value).toBe(false)
    })
  })

  describe('downloadAndInstall', () => {
    it('should do nothing when not in Tauri', async () => {
      vi.mocked(isTauri).mockReturnValue(false)
      const { downloadAndInstall } = useUpdate()
      await downloadAndInstall()
      expect(invoke).not.toHaveBeenCalled()
    })

    it('should invoke download_and_install in Tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue(undefined)
      const { downloadAndInstall, downloading } = useUpdate()
      const promise = downloadAndInstall()
      expect(downloading.value).toBe(true)
      await promise
      expect(downloading.value).toBe(false)
      expect(invoke).toHaveBeenCalledWith('download_and_install')
    })
  })

  describe('checkOnStartup', () => {
    it('should silently fail when checkUpdate throws', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockRejectedValue(new Error('network'))
      const { checkOnStartup } = useUpdate()
      await expect(checkOnStartup()).resolves.toBeUndefined()
    })

    it('should log when update is available', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue({ available: true, version: '2.0.0', notes: '' })
      const logSpy = vi.spyOn(console, 'log').mockImplementation(() => {})
      const { checkOnStartup } = useUpdate()
      await checkOnStartup()
      expect(logSpy).toHaveBeenCalledWith(expect.stringContaining('2.0.0'))
      logSpy.mockRestore()
    })
  })
})