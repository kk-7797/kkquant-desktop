/**
 * 设置同步 Store（F09 / SYNC-SETTING-01）
 *
 * 口径（设计书 6.2.9）：
 * - 权威在云端，合并方向恒为「云端覆盖本机」，不做三选一裁决；
 * - 先读本机缓存立即可用，在线模式再拉云端覆盖；云端失败回退本机并标 stale；
 * - 用户改动先写本机并即时生效，再整体 PUT 白名单键；PUT 失败**不回滚**用户刚改的值，
 *   只把 dirty 置上（下次修改/下次登录重试），界面显示「云端未同步」；
 * - 单机模式一个设置请求都不发，只读写本机缓存，状态显示「本机生效」。
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { useUserStore } from '@/stores/user'
import { getUserSettings, putUserSettings, type UserSettingsRejectedError } from '@/api/modules/user'
import {
  getLocalSettingsCache,
  markLocalSettingsSynced,
  putLocalSettingsCache,
  resetLocalSettings
} from '@/api/modules/local'
import {
  DEFAULT_SETTINGS,
  filterCloudSettings,
  filterWhitelistedSettings,
  isWhitelistedSettingsKey,
  normalizeSettingsValue,
  type SettingsMap
} from '@/config/settings-whitelist'

export type SettingsMergeSource = 'default' | 'local' | 'cloud'
export type SettingsSyncStatus = 'local' | 'syncing' | 'synced' | 'dirty'

interface CloudSettingsResult {
  settings: SettingsMap
  updatedAt?: string | null
}

function nowIso() {
  return new Date().toISOString()
}

/** 本机引擎冷启动时请求层会等最多 40s：首屏水合不能被它拖住，超时就按"没有缓存"继续 */
function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), ms)
    promise.then(
      (value) => { clearTimeout(timer); resolve(value) },
      () => { clearTimeout(timer); resolve(null) }
    )
  })
}

/** 本机缓存"来晚了"的哨兵：不阻塞首屏，也不把云端值覆盖回去 */
const CACHE_LATE = Symbol('cache-late')
function afterMs(ms: number): Promise<typeof CACHE_LATE> {
  return new Promise((resolve) => {
    setTimeout(() => resolve(CACHE_LATE), ms)
  })
}

function pickWhitelisted(source: SettingsMap): SettingsMap {
  return filterWhitelistedSettings(source)
}

function mergeOverDefaults(...layers: Array<SettingsMap | null | undefined>): SettingsMap {
  const merged: SettingsMap = { ...DEFAULT_SETTINGS }
  layers.forEach((layer) => {
    if (!layer) return
    const clean = pickWhitelisted(layer)
    Object.assign(merged, clean)
  })
  return merged
}

export const useSettingsStore = defineStore('settings', () => {
  const values = ref<SettingsMap>({ ...DEFAULT_SETTINGS })
  const hydrated = ref(false)
  const dirty = ref(false)
  /** 云端不可达/拉取失败：当前值来自本机兜底，界面要如实标注 */
  const stale = ref(false)
  const mergedFrom = ref<SettingsMergeSource>('default')
  const syncedAt = ref<string | null>(null)
  const saving = ref(false)
  /** 最近一次云端拒绝的原因（422 密钥类键/未知键时给界面看） */
  const lastError = ref('')
  /**
   * 云端拒绝的原因是"这个账号没有设置权限"（kk-iam 的 /user/settings 挂了
   * `@ApiPermission("system:user:settings")`，新开的个人账号权限数为 0 时直接 400）。
   * 这和"网关炸了/网络断了"不是一回事：重试多少次都不会成功，界面不该一直喊"云端未同步"。
   */
  const permissionDenied = ref(false)

  let hydratePromise: Promise<void> | null = null

  const isStandalone = () => useUserStore().isStandalone

  /** 判断这次失败是不是"账号没权限"，而不是网络/网关故障 */
  function deniedByPermission(e: unknown): boolean {
    const err = e as {
      response?: { status?: number; data?: { msg?: string; message?: string } }
      status?: number
      message?: string
    }
    const text = `${err?.message || ''} ${err?.response?.data?.msg || ''} ${err?.response?.data?.message || ''}`
    return /没有权限|无权限|权限不足|forbidden|Access Denied/i.test(text)
  }

  const status = computed<SettingsSyncStatus>(() => {
    if (isStandalone()) return 'local'
    if (saving.value) return 'syncing'
    if (dirty.value || stale.value) return 'dirty'
    return 'synced'
  })

  const statusText = computed(() => {
    switch (status.value) {
      case 'local':
        return '本机生效'
      case 'syncing':
        return '同步中…'
      case 'dirty':
        return permissionDenied.value ? '本机生效（账号无云端设置权限）' : '云端未同步'
      default:
        return '设置已同步'
    }
  })

  function get(key: string): string {
    return values.value[key] ?? DEFAULT_SETTINGS[key] ?? ''
  }

  function isOn(key: string): boolean {
    return get(key) === '1'
  }

  /** 在线模式拉云端：成功返回白名单内的完整键值，失败抛错交给水合降级 */
  async function fetchCloud(): Promise<CloudSettingsResult> {
    const res = await getUserSettings()
    const raw = (res as { data?: { data?: unknown } } | undefined)?.data?.data
    if (!raw || typeof raw !== 'object') {
      // 空对象不能冒充"没有设置"（6.2.9.7）：只有真拿到对象才算成功
      throw new Error('云端没有返回设置内容')
    }
    return { settings: pickWhitelisted(raw as SettingsMap) }
  }

  async function push(): Promise<boolean> {
    const user = useUserStore()
    if (user.isStandalone) {
      // 单机零出网：只留本机值，状态由 status 显示"本机生效"
      dirty.value = false
      stale.value = false
      mergedFrom.value = 'local'
      return false
    }
    saving.value = true
    lastError.value = ''
    try {
      await putUserSettings(filterCloudSettings(values.value))
      dirty.value = false
      stale.value = false
      mergedFrom.value = 'cloud'
      syncedAt.value = nowIso()
      // 云端回包即权威：状态立刻收敛成"已同步"，本机缓存回写只是收尾，
      // 引擎冷启动时它要等 40s，绝不能让"同步中…"跟着挂住。
      void withTimeout(markLocalSettingsSynced(pickWhitelisted(values.value)), 3000)
      return true
    } catch (e) {
      // 关键：保存失败保留用户刚改的值（6.2.9.9 不许"改了又变回去"）
      dirty.value = true
      stale.value = true
      permissionDenied.value = deniedByPermission(e)
      lastError.value = permissionDenied.value
        ? '当前账号没有云端设置权限（system:user:settings），设置只在本机生效'
        : (e as UserSettingsRejectedError)?.message || '云端保存失败'
      // 本机缓存写失败不影响界面值；引擎冷启动时最多等 40s，不能挂在用户的点击上
      void putLocalSettingsCache(pickWhitelisted(values.value)).catch(() => {})
      return false
    } finally {
      saving.value = false
    }
  }

  /**
   * 水合：本机缓存 →（在线）云端覆盖。
   * force=true 用于切换模式/重新登录：必须重新拉，不得沿用上一归属的内存值。
   */
  async function hydrate(force = false): Promise<void> {
    if (hydratePromise && !force) return hydratePromise
    if (hydrated.value && !force) return

    hydratePromise = (async () => {
      const user = useUserStore()
      // 本机缓存异步读：引擎冷启动时要等到超时（6s），绝不能挡在云端读之前，
      // 否则在线模式首屏先摆一套默认值（sync.memory=false 之类）再跳成云端值。
      const cachePromise = withTimeout(getLocalSettingsCache(), 6000)

      if (user.isStandalone) {
        // 单机：只认本机缓存，一个云端请求都不发
        const cache = await cachePromise
        let localSettings: SettingsMap | null = null
        if (cache) {
          localSettings = cache.settings ?? null
          dirty.value = !!cache.dirty
          syncedAt.value = cache.syncedAt ?? null
        } else {
          dirty.value = false
        }
        values.value = mergeOverDefaults(localSettings)
        mergedFrom.value = localSettings ? 'local' : 'default'
        stale.value = false
        hydrated.value = true
        return
      }

      // 在线：云端是权威，先拿云端（快）。本机缓存只等一小会儿：
      // 引擎冷启动时要 6s 才超时，等它就把首屏摆成默认值（sync.memory=false 之类），
      // 用户看着像"设置被改回去了"。缓存晚到就只补云端没有的键。
      try {
        const cloud = await fetchCloud()
        const earlyCache = await Promise.race([cachePromise, afterMs(400)])
        const cache = earlyCache === CACHE_LATE ? null : (earlyCache as Awaited<ReturnType<typeof getLocalSettingsCache>> | null)
        const localSettings = cache?.settings ?? null
        values.value = mergeOverDefaults(localSettings, cloud.settings)
        mergedFrom.value = 'cloud'
        stale.value = false
        dirty.value = false
        syncedAt.value = cloud.updatedAt || cache?.syncedAt || nowIso()
        hydrated.value = true
        if (earlyCache === CACHE_LATE) {
          // 缓存晚到：只补云端没有的键，绝不覆盖云端值
          void cachePromise.then((late) => {
            const lateSettings = late?.settings ? pickWhitelisted(late.settings) : null
            if (!lateSettings) return
            const cloudKeys = Object.keys(cloud.settings)
            const patch: SettingsMap = {}
            Object.keys(lateSettings).forEach((k) => {
              if (!cloudKeys.includes(k)) patch[k] = lateSettings[k]
            })
            if (Object.keys(patch).length) values.value = { ...values.value, ...patch }
            void withTimeout(markLocalSettingsSynced(values.value), 3000)
          })
        } else {
          try {
            await withTimeout(markLocalSettingsSynced(values.value), 3000)
          } catch {
            /* 本地缓存写失败不影响云端值 */
          }
        }
        return
      } catch (e) {
        const cache = await cachePromise
        let localSettings: SettingsMap | null = null
        if (cache) {
          localSettings = cache.settings ?? null
          dirty.value = !!cache.dirty
          syncedAt.value = cache.syncedAt ?? null
        } else {
          dirty.value = false
        }
        values.value = mergeOverDefaults(localSettings)
        mergedFrom.value = localSettings ? 'local' : 'default'
        stale.value = true
        permissionDenied.value = deniedByPermission(e)
        lastError.value = permissionDenied.value
          ? '当前账号没有云端设置权限（system:user:settings），已回退本机设置'
          : (e as Error)?.message || '云端设置读取失败'
        // 上次还有没推上去的改动：这次登录顺手重试一次（失败就继续标 dirty）
        if (dirty.value) await push()
        hydrated.value = true
      }
    })()

    try {
      await hydratePromise
    } finally {
      hydratePromise = null
    }
  }

  /**
   * 改一项设置：本机即时生效 + 写缓存，再整体 PUT 云端。
   * 返回 { synced }：false 表示只有本机生效（单机模式或云端失败），界面据此提示。
   */
  async function set(key: string, value: unknown, options: { silent?: boolean } = {}) {
    if (!isWhitelistedSettingsKey(key)) {
      throw new Error(`设置项 ${key} 不允许上云`)
    }
    const normalized = normalizeSettingsValue(key, value)
    const previousDirty = dirty.value
    values.value = { ...values.value, [key]: normalized }
    dirty.value = true

    // 本机缓存异步落盘：界面不等引擎（冷启动时请求层会等最多 40s），
    // 开关必须点了就生效（6.2.9.8 "每个开关即时生效，不等云端回包"）。
    const cacheWrite = putLocalSettingsCache({ [key]: normalized })
      .then((cache) => {
        if (cache?.dirty) dirty.value = true
      })
      .catch(() => {
        dirty.value = previousDirty || dirty.value
      })

    if (isStandalone()) {
      dirty.value = false
      stale.value = false
      mergedFrom.value = 'local'
      void cacheWrite
      return { synced: false }
    }

    const synced = await push()
    void cacheWrite
    if (!synced && !options.silent) {
      // 调用方（设置页）负责把 lastError 显示出来；这里不抛，避免开关被"变回去"
      return { synced: false, error: lastError.value }
    }
    return { synced }
  }

  /** 恢复默认：只重置白名单内的键（券商账号、密钥不在本 store 里） */
  async function resetToDefaults() {
    values.value = { ...DEFAULT_SETTINGS }
    dirty.value = true
    try {
      const cache = await resetLocalSettings()
      if (cache?.settings) values.value = { ...DEFAULT_SETTINGS, ...pickWhitelisted(cache.settings) }
    } catch {
      /* 引擎没起：界面用默认值，等云端拉取再对齐 */
    }
    if (isStandalone()) {
      dirty.value = false
      mergedFrom.value = 'local'
      return { synced: false }
    }
    return { synced: await push() }
  }

  /** 登出/切模式清理：内存值回默认，避免把上一账号的偏好带给下一个人 */
  function reset() {
    values.value = { ...DEFAULT_SETTINGS }
    hydrated.value = false
    dirty.value = false
    stale.value = false
    mergedFrom.value = 'default'
    syncedAt.value = null
    lastError.value = ''
  }

  return {
    values,
    hydrated,
    dirty,
    stale,
    mergedFrom,
    syncedAt,
    saving,
    lastError,
    status,
    statusText,
    get,
    isOn,
    hydrate,
    set,
    resetToDefaults,
    reset,
    push
  }
})
