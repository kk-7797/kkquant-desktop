import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

const permissions = ref<string[]>([])

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ permissions: permissions.value })
}))

import { usePermissionStore } from './permission'

describe('权限 store', () => {
  beforeEach(() => {
    permissions.value = []
    setActivePinia(createPinia())
  })

  it('命中当前用户权限时 hasPermission 返回 true', () => {
    permissions.value = ['system:user:list', 'quant:strategy:edit']
    const store = usePermissionStore()
    expect(store.hasPermission('quant:strategy:edit')).toBe(true)
  })

  it('未命中权限时 hasPermission 返回 false', () => {
    permissions.value = ['system:user:list']
    const store = usePermissionStore()
    expect(store.hasPermission('quant:strategy:edit')).toBe(false)
    expect(store.hasPermission('')).toBe(false)
  })

  it('toggleExpandAll 在展开/收起之间切换', () => {
    const store = usePermissionStore()
    expect(store.expandAll).toBe(false)
    store.toggleExpandAll()
    expect(store.expandAll).toBe(true)
    store.toggleExpandAll()
    expect(store.expandAll).toBe(false)
  })
})
