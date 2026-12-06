import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { secureStorage } from '@/utils/storage'
import { getUserSettings, updateUserSettings } from '@/api/modules/user'
import {
  DEFAULT_TRADING_MODE,
  TRADING_MODE_SETTING_KEY,
  TRADING_MODE_STORAGE_KEY,
  isTradingMode
} from '@/types/trading-mode'
import type { TradingMode } from '@/types/trading-mode'
import { applyTradingModeTheme } from '@/utils/tradingTheme'
import { ensureLicenseFeature } from '@/license/gate'

/**
 * 交易运行模式偏好 Store（实盘 / 模拟，quant_menu_merge）
 *
 * 优先级：后端为准（跨端一致） > 本地缓存兜底（弱网/离线） > 默认 SIM。
 * 仅驱动「交易运行」入口与默认落地页，不改变服务端校验强度。
 */
export const useTradingModeStore = defineStore('trading-mode', () => {
  const mode = ref<TradingMode>(DEFAULT_TRADING_MODE)
  /** 后端同步状态：false 表示当前值为本地兜底 */
  const synced = ref(false)
  const saving = ref(false)
  /** 最近一次因许可不足而拒绝进入实盘的原因（界面可提示） */
  const blockedReason = ref('')

  const isLive = computed(() => mode.value === 'LIVE')
  const isSim = computed(() => mode.value === 'SIM')

  const getStored = (): TradingMode | null => {
    const stored = secureStorage.get(TRADING_MODE_STORAGE_KEY)
    return isTradingMode(stored) ? stored : null
  }

  const persist = (value: TradingMode) => secureStorage.set(TRADING_MODE_STORAGE_KEY, value)

  const apply = (value: TradingMode) => {
    mode.value = value
    persist(value)
    // 主题色跟随模式：实盘整站转红，切回模拟立刻恢复（见 utils/tradingTheme.ts）
    applyTradingModeTheme(value)
  }

  /**
   * 切换运行模式
   *
   * 在线模式：以后端用户设置为准（跨端一致），保存失败回滚并抛出，由调用方提示。
   * 单机模式（localOnly）：后端不可用也不该出网，只落本地缓存；返回 synced=false，
   * 让调用方提示"仅本机生效"，而不是报"保存失败、已回滚"（实测单机下这一步必失败）。
   */
  const setMode = async (
    value: TradingMode,
    options: { localOnly?: boolean } = {}
  ): Promise<{ synced: boolean }> => {
    if (!isTradingMode(value)) return { synced: false }
    const previous = mode.value
    if (previous === value) return { synced: synced.value }

    // 实盘入口许可闸门：未授权 / 指纹不符 / 已到期 / 不含 live 权限一律拒绝。
    if (value === 'LIVE') {
      const gate = await ensureLicenseFeature('live')
      if (!gate.ok) {
        blockedReason.value = gate.reason || '实盘需要有效许可'
        throw new Error(blockedReason.value)
      }
    }
    blockedReason.value = ''

    apply(value)
    if (options.localOnly) {
      synced.value = false
      return { synced: false }
    }

    saving.value = true
    try {
      const res = await updateUserSettings({ [TRADING_MODE_SETTING_KEY]: value })
      if (res?.data?.code !== 200) {
        throw new Error(res?.data?.msg || '运行模式保存失败')
      }
      synced.value = true
      return { synced: true }
    } catch (e) {
      apply(previous)
      synced.value = false
      throw e
    } finally {
      saving.value = false
    }
  }

  /**
   * 初始化：先取本地兜底（可立即渲染），再以后端为准覆盖（跨端一致）
   */
  const initTradingMode = async () => {
    const stored = getStored()
    if (stored) {
      // 本地残留的 LIVE 也要过许可闸门：避免"改本地缓存就进实盘"。
      if (stored === 'LIVE') {
        const gate = await ensureLicenseFeature('live')
        if (gate.ok) {
          apply(stored)
        } else {
          blockedReason.value = gate.reason || '实盘需要有效许可'
        }
      } else {
        apply(stored)
      }
    }
    try {
      const res = await getUserSettings()
      const settings = res?.data?.data as Record<string, string> | undefined
      const remote = settings?.[TRADING_MODE_SETTING_KEY]
      if (isTradingMode(remote)) {
        // 别的端把偏好改成 LIVE 也要在本机过许可，否则跨端同步成了绕过口子。
        if (remote === 'LIVE') {
          const gate = await ensureLicenseFeature('live')
          if (gate.ok) {
            apply(remote)
            synced.value = true
          } else {
            blockedReason.value = gate.reason || '实盘需要有效许可'
            synced.value = false
          }
        } else {
          apply(remote)
          synced.value = true
        }
      }
    } catch (e) {
      synced.value = false
      console.warn('[TradingMode] 拉取后端偏好失败，使用本地兜底:', e)
    }
  }

  /**
   * 登出清理：避免换号后读到上一个用户的交易模式
   */
  const resetTradingMode = () => {
    mode.value = DEFAULT_TRADING_MODE
    synced.value = false
    secureStorage.remove(TRADING_MODE_STORAGE_KEY)
    applyTradingModeTheme(DEFAULT_TRADING_MODE)
  }

  return {
    mode,
    synced,
    saving,
    blockedReason,
    isLive,
    isSim,
    setMode,
    initTradingMode,
    resetTradingMode
  }
})
