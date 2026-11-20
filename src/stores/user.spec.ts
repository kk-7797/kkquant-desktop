import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'

vi.mock('@/api/auth', () => ({
  getUserMenu: vi.fn(),
  getUserPerms: vi.fn()
}))

const secureStorageMock = vi.hoisted(() => ({
  get: vi.fn(),
  set: vi.fn(),
  remove: vi.fn()
}))
vi.mock('@/utils/storage', () => ({ secureStorage: secureStorageMock }))

import { useUserStore } from './user'
import { getOwnerContext } from '@/config/ownerContext'
import { getUserMenu, getUserPerms } from '@/api/auth'

describe('useUserStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    secureStorageMock.get.mockReturnValue('')
  })

  describe('initial state', () => {
    it('defaults to empty token and default tenant', () => {
      const store = useUserStore()
      expect(store.token).toBe('')
      expect(store.userId).toBe('')
      expect(store.username).toBe('')
      expect(store.nickname).toBe('')
      expect(store.tenantId).toBe('default')
      expect(store.permissions).toEqual([])
      expect(store.menuTree).toEqual([])
      expect(store.menuLoaded).toBe(false)
    })

    it('reads persisted token and user info from secureStorage', () => {
      secureStorageMock.get.mockImplementation((key: string) => {
        const map: Record<string, string> = {
          token: 'tok123',
          user_id: 'u1',
          username: 'alice',
          nickname: 'Alice',
          tenant_id: 't9'
        }
        return map[key] ?? ''
      })
      const store = useUserStore()
      expect(store.token).toBe('tok123')
      expect(store.userId).toBe('u1')
      expect(store.username).toBe('alice')
      expect(store.nickname).toBe('Alice')
      expect(store.tenantId).toBe('t9')
    })

    it('isLogin is true when token present', () => {
      secureStorageMock.get.mockImplementation((k: string) => (k === 'token' ? 'tok' : ''))
      const store = useUserStore()
      expect(store.isLogin).toBe(true)
    })

    it('isLogin is false without token', () => {
      const store = useUserStore()
      expect(store.isLogin).toBe(false)
    })

    it('ONLINE 模式即使 token 已清也保持 ONLINE（不能重启后又降级成单机）', () => {
      secureStorageMock.get.mockImplementation((k: string) =>
        k === 'session_mode' ? 'ONLINE' : ''
      )
      const store = useUserStore()
      expect(store.sessionMode).toBe('ONLINE')
      expect(store.isOnline).toBe(true)
      expect(store.isLogin).toBe(false)
      // 不能把合法的 ONLINE 覆盖写回成 STANDALONE
      expect(secureStorageMock.set).not.toHaveBeenCalledWith('session_mode', 'STANDALONE')
    })

    it('旧值 GUEST 映射成 STANDALONE 并写回', () => {
      secureStorageMock.get.mockImplementation((k: string) => (k === 'session_mode' ? 'GUEST' : ''))
      const store = useUserStore()
      expect(store.sessionMode).toBe('STANDALONE')
      expect(secureStorageMock.set).toHaveBeenCalledWith('session_mode', 'STANDALONE')
    })

    it('只有 token 没有模式时按 ONLINE（零出网口径不能被旧安装破坏）', () => {
      secureStorageMock.get.mockImplementation((k: string) => (k === 'token' ? 'tok' : ''))
      const store = useUserStore()
      expect(store.sessionMode).toBe('ONLINE')
    })
  })

  describe('setToken', () => {
    it('updates state and persists', () => {
      const store = useUserStore()
      store.setToken('newTok')
      expect(store.token).toBe('newTok')
      expect(secureStorageMock.set).toHaveBeenCalledWith('token', 'newTok')
    })
  })

  describe('setUserInfo', () => {
    it('updates state and persists all fields', () => {
      const store = useUserStore()
      store.setUserInfo({ userId: 'u2', username: 'bob', nickname: 'Bob', tenantId: 't2' })
      expect(store.userId).toBe('u2')
      expect(store.username).toBe('bob')
      expect(store.nickname).toBe('Bob')
      expect(store.tenantId).toBe('t2')
      expect(secureStorageMock.set).toHaveBeenCalledWith('user_id', 'u2')
      expect(secureStorageMock.set).toHaveBeenCalledWith('username', 'bob')
      expect(secureStorageMock.set).toHaveBeenCalledWith('nickname', 'Bob')
      expect(secureStorageMock.set).toHaveBeenCalledWith('tenant_id', 't2')
    })

    it('falls back to default tenantId when missing', () => {
      const store = useUserStore()
      store.setUserInfo({ userId: 'u3', username: 'c', nickname: 'C', tenantId: '' })
      expect(store.tenantId).toBe('default')
    })

    it('stringifies userId', () => {
      const store = useUserStore()
      store.setUserInfo({ userId: 123 as unknown as string, username: '', nickname: '', tenantId: '' })
      expect(store.userId).toBe('123')
    })
  })

  describe('setPermissions', () => {
    it('sets permissions', () => {
      const store = useUserStore()
      store.setPermissions(['read', 'write'])
      expect(store.permissions).toEqual(['read', 'write'])
    })
  })

  describe('fetchMenuAndPerms', () => {
    it('loads menu and perms from api and sets menuLoaded（企业空间）', async () => {
      vi.mocked(getUserMenu).mockResolvedValue({ data: { data: [{ menuId: 1 }] } } as never)
      vi.mocked(getUserPerms).mockResolvedValue({ data: { data: ['p1'] } } as never)
      const store = useUserStore()
      // 企业空间才加载企业菜单树；个人端（含未选空间的默认态）不加载，见后一条用例
      store.setSpaceType('ENTERPRISE')
      await store.fetchMenuAndPerms()
      expect(store.menuTree).toEqual([{ menuId: 1 }])
      expect(store.permissions).toEqual(['p1'])
      expect(store.menuLoaded).toBe(true)
    })

    it('个人端（未选空间默认个人）不加载企业菜单树', async () => {
      vi.mocked(getUserMenu).mockResolvedValue({ data: { data: [{ menuId: 1 }] } } as never)
      vi.mocked(getUserPerms).mockResolvedValue({ data: { data: ['p1'] } } as never)
      const store = useUserStore()
      store.setSpaceType('')
      expect(store.isPersonalMode).toBe(true)
      await store.fetchMenuAndPerms()
      expect(store.menuTree).toEqual([])
      expect(store.permissions).toEqual(['p1'])
      expect(store.menuLoaded).toBe(true)
    })

    it('defaults to empty arrays when api returns no data', async () => {
      vi.mocked(getUserMenu).mockResolvedValue({} as never)
      vi.mocked(getUserPerms).mockResolvedValue({} as never)
      const store = useUserStore()
      store.setSpaceType('ENTERPRISE')
      await store.fetchMenuAndPerms()
      expect(store.menuTree).toEqual([])
      expect(store.permissions).toEqual([])
      expect(store.menuLoaded).toBe(true)
    })
  })

  describe('resetToken', () => {
    it('clears state and removes from storage', () => {
      secureStorageMock.get.mockImplementation((k: string) => (k === 'token' ? 'tok' : ''))
      const store = useUserStore()
      store.setPermissions(['p'])
      store.resetToken()
      expect(store.token).toBe('')
      expect(store.userId).toBe('')
      expect(store.username).toBe('')
      expect(store.nickname).toBe('')
      expect(store.permissions).toEqual([])
      expect(store.menuTree).toEqual([])
      expect(store.menuLoaded).toBe(false)
      expect(secureStorageMock.remove).toHaveBeenCalledWith('token')
      expect(secureStorageMock.remove).toHaveBeenCalledWith('user_id')
      expect(secureStorageMock.remove).toHaveBeenCalledWith('username')
      expect(secureStorageMock.remove).toHaveBeenCalledWith('nickname')
    })
  })

  describe('expireLogin', () => {    it('只清 token，保留在线模式与账号归属（不悄悄退回单机）', () => {
      secureStorageMock.get.mockImplementation((k: string) => {
        if (k === 'session_mode') return 'ONLINE'
        if (k === 'token') return 'tok'
        if (k === 'user_id') return '42'
        return ''
      })
      const store = useUserStore()
      store.setPermissions(['p'])
      store.menuLoaded = true

      store.expireLogin()

      expect(store.token).toBe('')
      expect(store.isLogin).toBe(false)
      // 关键：模式没被改成单机
      expect(store.isOnline).toBe(true)
      expect(store.isStandalone).toBe(false)
      // 账号归属保留：校验期间仍在跑的本机请求不会掉到 GUEST 行
      expect(store.userId).toBe('42')
      expect(getOwnerContext().scope).toBe('ACCOUNT')
      expect(getOwnerContext().id).toBe('42')
      expect(store.permissions).toEqual([])
      expect(store.menuLoaded).toBe(false)
      expect(secureStorageMock.remove).toHaveBeenCalledWith('token')
      expect(secureStorageMock.remove).not.toHaveBeenCalledWith('user_id')
    })
  })
})
