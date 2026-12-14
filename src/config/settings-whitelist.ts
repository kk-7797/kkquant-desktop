/**
 * 设置同步白名单（F09 / SYNC-SETTING-01，设计书表6-21）
 *
 * 云端是权威，整体 PUT 覆盖；因此"哪些键允许出网"必须是一张显式清单：
 * 密钥、券商账号、BYOK、引擎端口与 local_ai_token 永远不在清单里。
 * 本文件与 `quant-desk` 的 `local/settings_store.py` 是同一套规则的镜像，
 * 服务端仍须独立校验（AC-15 判的是服务端 422，不是客户端自觉）。
 */
export type SettingsValue = string

export type SettingsMap = Record<string, SettingsValue>

/** 布尔类键：统一落 '1' / '0' */
const BOOL_KEYS = [
  'notify.advice', 'notify.alert', 'sync.memory', 'sync.auto',
  // 数据能力层开关（只对本机引擎有效，见 LOCAL_ONLY_KEYS）
  'data.gate', 'data.probe.auto', 'data.public_sources'
] as const

/**
 * 只属于本机引擎的键：可以进本机缓存，但不随设置 PUT 出网。
 * 云端不认识这些键（服务端白名单是表6-21），带上整包会被 422，
 * 而门禁/预热/公共源开关本来就该按"每台机器自己的数据情况"设，不该跨设备同步。
 */
export const LOCAL_ONLY_KEYS = new Set(['data.gate', 'data.probe.auto', 'data.public_sources'])

const ENUM_KEYS: Record<string, readonly string[]> = {
  'ui.mode': ['STANDARD', 'PRO'],
  'quant.trading_mode': ['LIVE', 'SIM'],
  'ui.theme': ['ink', 'system', 'dark', 'light'],
  'ui.density': ['compact', 'standard', 'comfortable'],
}

const INT_RANGES: Record<string, [number, number]> = {
  'sync.interval': [30, 86_400],
}

const PREFIX_KEYS = ['ui.table.']
const PREFIX_VALUE_MAX = 200

export const DEFAULT_SETTINGS: SettingsMap = {
  'ui.mode': 'STANDARD',
  'quant.trading_mode': 'SIM',
  'ui.theme': 'ink',
  'ui.density': 'standard',
  'notify.advice': '1',
  'notify.alert': '1',
  'sync.memory': '0',
  'sync.auto': '1',
  'sync.interval': '180',
  // 门禁默认关、启动预热默认开、公共研究源默认关（与引擎 DataConfig 同口径）
  'data.gate': '0',
  'data.probe.auto': '1',
  'data.public_sources': '0',
}

/** 密钥类键：命中即拒，连本地缓存都不落 */
const SECRET_KEY_RE = /(api[_-]?key|apikey|secret|token|passw|credential|byok|broker|密钥|券商账号)/i

const TRUE_TOKENS = new Set(['1', 'true', 'on', 'yes', 'y'])
const FALSE_TOKENS = new Set(['0', 'false', 'off', 'no', 'n'])

export function isWhitelistedSettingsKey(key: string): boolean {
  if (SECRET_KEY_RE.test(key)) return false
  return (
    BOOL_KEYS.includes(key as (typeof BOOL_KEYS)[number]) ||
    key in ENUM_KEYS ||
    key in INT_RANGES ||
    PREFIX_KEYS.some((prefix) => key.startsWith(prefix) && key.length > prefix.length)
  )
}

export function normalizeSettingsValue(key: string, value: unknown): SettingsValue {
  if (BOOL_KEYS.includes(key as (typeof BOOL_KEYS)[number])) {
    const token = typeof value === 'string' ? value.trim().toLowerCase()
      : value === true ? '1' : value === false ? '0' : String(value ?? '')
    if (TRUE_TOKENS.has(token)) return '1'
    if (FALSE_TOKENS.has(token)) return '0'
    throw new Error('只接受开/关')
  }
  if (key in INT_RANGES) {
    const [low, high] = INT_RANGES[key]
    const number = Number(String(value ?? '').trim())
    if (!Number.isInteger(number) || number < low || number > high) {
      throw new Error(`只接受 ${low}–${high} 的整数`)
    }
    return String(number)
  }
  if (key in ENUM_KEYS) {
    const token = String(value ?? '').trim()
    if (!ENUM_KEYS[key].includes(token)) {
      throw new Error(`只接受 ${ENUM_KEYS[key].join(' / ')}`)
    }
    return token
  }
  if (PREFIX_KEYS.some((prefix) => key.startsWith(prefix))) {
    const token = String(value ?? '').trim()
    if (!token) throw new Error('不能为空')
    if (token.length > PREFIX_VALUE_MAX) throw new Error(`长度不得超过 ${PREFIX_VALUE_MAX}`)
    return token
  }
  throw new Error('不在白名单内')
}

/** 只留白名单键：设置接口是整体 PUT，绝不能把本机私有键夹带出网 */
export function filterWhitelistedSettings(source: SettingsMap): SettingsMap {
  const out: SettingsMap = {}
  Object.keys(source).forEach((key) => {
    if (!isWhitelistedSettingsKey(key)) return
    try {
      out[key] = normalizeSettingsValue(key, source[key])
    } catch {
      /* 非法值由调用方按具体键处理，这里直接丢弃，避免整包被服务端 422 */
    }
  })
  return out
}

/** 出网用：白名单键里剔除只属于本机引擎的键（云端不认识它们，会更整包 422） */
export function filterCloudSettings(source: SettingsMap): SettingsMap {
  const out = filterWhitelistedSettings(source)
  LOCAL_ONLY_KEYS.forEach((key) => { delete out[key] })
  return out
}
