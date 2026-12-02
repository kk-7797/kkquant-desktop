import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useUpdate } from './useUpdate'
import { UPDATE_CHECK_DATE_KEY, localDateKey } from '@/utils/update-schedule'

vi.mock('./useTauri', () => ({
  isTauri: vi.fn(() => false),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn())
}))

import { isTauri, invoke } from './useTauri'

describe('useUpdate', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
    vi.clearAllMocks()
    vi.mocked(isTauri).mockReturnValue(false)
  })

  describe('checkUpdate', () => {
    it('单机模式也执行检查（只请求固定版本清单）', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue({ available: true, version: '2.0.0', notes: '' })
      const { checkUpdate } = useUpdate()
      const info = await checkUpdate()
      expect(info.available).toBe(true)
      expect(invoke).toHaveBeenCalledWith('check_update')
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

    it('先校验本地数据目录，再下载安装', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue(undefined)
      const { downloadAndInstall, downloading } = useUpdate()
      const promise = downloadAndInstall()
      await promise
      expect(downloading.value).toBe(false)
      expect(invoke).toHaveBeenNthCalledWith(1, 'update_preflight')
      expect(invoke).toHaveBeenNthCalledWith(2, 'download_and_install')
    })

    it('前置校验失败时不下载，避免覆盖安装目录内的数据', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockRejectedValueOnce(new Error('数据目录位于安装目录内'))
      const { downloadAndInstall, downloading } = useUpdate()
      await expect(downloadAndInstall()).rejects.toThrow('安装目录')
      expect(downloading.value).toBe(false)
      expect(invoke).toHaveBeenCalledTimes(1)
      expect(invoke).toHaveBeenCalledWith('update_preflight')
    })
  })

  describe('checkOnStartup 每天一次', () => {
    it('第一次启动检查并记录当天日期', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue({ available: true, version: '2.0.0', notes: '' })
      const { checkOnStartup } = useUpdate()
      const info = await checkOnStartup()
      expect(info?.version).toBe('2.0.0')
      expect(localStorage.getItem(UPDATE_CHECK_DATE_KEY)).toBe(localDateKey())
    })

    it('同一天第二次启动不再请求更新服务', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      localStorage.setItem(UPDATE_CHECK_DATE_KEY, localDateKey())
      const { checkOnStartup } = useUpdate()
      const info = await checkOnStartup()
      expect(info).toBeNull()
      expect(invoke).not.toHaveBeenCalled()
    })

    it('跨天后重新检查', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      localStorage.setItem(UPDATE_CHECK_DATE_KEY, '2000-01-01')
      vi.mocked(invoke).mockResolvedValue({ available: false, version: '', notes: '' })
      const { checkOnStartup } = useUpdate()
      const info = await checkOnStartup()
      expect(info?.available).toBe(false)
      expect(invoke).toHaveBeenCalledWith('check_update')
      expect(localStorage.getItem(UPDATE_CHECK_DATE_KEY)).toBe(localDateKey())
    })

    it('网络/清单失败时静默返回 null，不写当天标记，下次启动还能重试', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockRejectedValue(new Error('404'))
      const { checkOnStartup } = useUpdate()
      await expect(checkOnStartup()).resolves.toBeNull()
      expect(localStorage.getItem(UPDATE_CHECK_DATE_KEY)).toBeNull()
    })

    it('非 Tauri 环境不检查', async () => {
      vi.mocked(isTauri).mockReturnValue(false)
      const { checkOnStartup } = useUpdate()
      await expect(checkOnStartup()).resolves.toBeNull()
      expect(invoke).not.toHaveBeenCalled()
    })
  })
})
