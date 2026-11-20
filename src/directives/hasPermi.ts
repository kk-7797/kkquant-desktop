import type { Directive } from 'vue'
import { useUserStore } from '@/stores/user'

export const vHasPermi: Directive<HTMLElement, string | string[]> = {
  mounted(el, binding) {
    const userStore = useUserStore()
    const value = binding.value
    if (!value) return
    const required = Array.isArray(value) ? value : [value]
    const has = required.some((p) => userStore.permissions.includes(p))
    if (!has) {
      el.parentNode?.removeChild(el)
    }
  }
}