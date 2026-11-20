import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { secureStorage } from '@/utils/storage'
import { getUserSettings, updateUserSettings } from '@/api/modules/user'
import {
  DEFAULT_UI_MODE,
  UI_MODE_STORAGE_KEY,
  UI_MODE_SETTING_KEY,
  isUiMode
} from '@/types/ui-mode'
import type { UiMode } from '@/types/ui-mode'

/**
 * 界面模式偏好 Store（FR-A4：简易 / 专业 双视图）
 *
 * 优先级：后端为准（跨端一致） > 本地缓存兜底（弱网/离线） > 默认 STANDARD
 * 对应 PRD-TerminalRoleLayering V1.1 §4.1：模式仅驱动信息密度，与能力标签（可见性）解耦。
 */
export const useUiModeStore = defineStore('ui-mode', () => {
  const mode = ref<UiMode>(DEFAULT_UI_MODE)
  /** 后端同步状态：false 表示当前值为本地兜底，网络恢复后会重新对齐 */
  const synced = ref(false)

  const isPro = computed(() => mode.value === 'PRO')
  const isStandard = computed(() => mode.value === 'STANDARD')

  const getStored = (): UiMode | null => {
    const stored = secureStorage.get(UI_MODE_STORAGE_KEY)
    return isUiMode(stored) ? stored : null
  }

  const persist = (value: UiMode) => secureStorage.set(UI_MODE_STORAGE_KEY, value)

  const apply = (value: UiMode) => {
    mode.value = value
    persist(value)
  }

  /**
   * 切换界面模式：本地即时生效（视图切换零等待），后端同步失败静默降级
   */
  const setMode = async (value: UiMode) => {
    if (!isUiMode(value)) return
    apply(value)
    try {
      await updateUserSettings({ [UI_MODE_SETTING_KEY]: value })
      synced.value = true
    } catch (e) {
      synced.value = false
      console.warn('[UiMode] 后端同步失败，已使用本地值降级:', e)
    }
  }

  /**
   * 初始化：先取本地兜底，再以后端为准覆盖（跨端一致）
   */
  const initUiMode = async () => {
    const stored = getStored()
    if (stored) {
      apply(stored)
    }
    try {
      const res = await getUserSettings()
      const settings = res?.data?.data as Record<string, string> | undefined
      const remote = settings?.[UI_MODE_SETTING_KEY]
      if (isUiMode(remote)) {
        apply(remote)
        synced.value = true
      }
    } catch (e) {
      synced.value = false
      console.warn('[UiMode] 拉取后端偏好失败，使用本地兜底:', e)
    }
  }

  /**
   * 登出清理：清除本地缓存，避免换号后读到上一个用户的界面模式
   */
  const resetUiMode = () => {
    mode.value = DEFAULT_UI_MODE
    synced.value = false
    secureStorage.remove(UI_MODE_STORAGE_KEY)
  }

  return {
    mode,
    synced,
    isPro,
    isStandard,
    setMode,
    initUiMode,
    resetUiMode
  }
})
