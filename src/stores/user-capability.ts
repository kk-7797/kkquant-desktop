import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { getUserCapability, updateUserCapability } from '@/api/modules/user-capability'
import { secureStorage } from '@/utils/storage'
import {
  DEFAULT_USER_CAPABILITY,
  USER_CAPABILITY_STORAGE_KEY,
  isUserCapability
} from '@/types/user-capability'
import type { UserCapability } from '@/types/user-capability'

/**
 * 用户能力标签 Store（角色分层：普通/专业双模式）
 *
 * 优先级：后端为准（跨端一致） > secureStorage 兜底（离线） > 默认 STANDARD
 * 对应 PRD-TerminalRoleLayering V1.1 §4.1：标签仅驱动视图层，后端数据与配置共享，历史配置零丢失
 */
export const useUserCapabilityStore = defineStore('user-capability', () => {
  const capability = ref<UserCapability>(DEFAULT_USER_CAPABILITY)
  /** 后端同步状态：false 表示当前值为本地兜底，网络恢复后会重新对齐 */
  const synced = ref(false)

  const isProfessional = computed(() => capability.value === 'PROFESSIONAL')
  const isStandard = computed(() => capability.value === 'STANDARD')

  const getStoredCapability = (): UserCapability | null => {
    const stored = secureStorage.get(USER_CAPABILITY_STORAGE_KEY)
    return isUserCapability(stored) ? stored : null
  }

  const persistCapability = (value: UserCapability) => {
    secureStorage.set(USER_CAPABILITY_STORAGE_KEY, value)
  }

  const applyCapability = (value: UserCapability) => {
    capability.value = value
    persistCapability(value)
  }

  /**
   * 切换能力标签：本地即时生效（视图层切换零等待），后端同步失败静默降级
   */
  const setCapability = async (value: UserCapability) => {
    if (!isUserCapability(value)) return
    applyCapability(value)
    try {
      await updateUserCapability(value)
      synced.value = true
    } catch {
      synced.value = false
    }
  }

  /**
   * 初始化：先取本地兜底，再以后端为准覆盖（跨端一致）
   */
  const initCapability = async () => {
    const stored = getStoredCapability()
    if (stored) {
      applyCapability(stored)
    }
    try {
      // base.ts 拦截器返回 AxiosResponse：res.data = R<T> body，业务数据在 body.data
      const res = await getUserCapability()
      const remote = res?.data?.data?.capability
      if (isUserCapability(remote)) {
        applyCapability(remote)
        synced.value = true
      }
    } catch {
      synced.value = false
    }
  }

  /**
   * 登出清理：清除本地缓存，避免换号后读到上一个用户的视图模式
   */
  const resetCapability = () => {
    capability.value = DEFAULT_USER_CAPABILITY
    synced.value = false
    secureStorage.remove(USER_CAPABILITY_STORAGE_KEY)
  }

  return {
    capability,
    synced,
    isProfessional,
    isStandard,
    setCapability,
    initCapability,
    resetCapability
  }
})
