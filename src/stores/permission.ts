import { defineStore } from 'pinia'
import { useUserStore } from './user'

export const usePermissionStore = defineStore('permission', {
  state: () => ({
    expandAll: false
  }),
  actions: {
    hasPermission(perm: string): boolean {
      const userStore = useUserStore()
      return userStore.permissions.includes(perm)
    },
    toggleExpandAll() {
      this.expandAll = !this.expandAll
    }
  }
})