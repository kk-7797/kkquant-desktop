/**
 * 策略名称解析：界面优先展示名称，ID 只做兜底与排查。
 *
 * 背景（2026-11-29）：在线工作台/运行实例在策略列表接口失败时只剩 strategyId，
 * 表格里直接出现「策略 9403」，用户认不出是哪条策略。这里做两件事：
 * 1) 每次拿到带名称的策略列表就记一份本机缓存（localStorage），列表接口抖动时仍能显示名称；
 * 2) 统一兜底文案，明确写「策略 #id」而不是把裸 ID 当名称。
 */

const CACHE_KEY = 'kk:strategy-name-map'

type NameMap = Record<string, string>

function readMap(): NameMap {
  try {
    const raw = localStorage.getItem(CACHE_KEY)
    const parsed = raw ? (JSON.parse(raw) as unknown) : null
    return parsed && typeof parsed === 'object' ? (parsed as NameMap) : {}
  } catch {
    return {}
  }
}

function writeMap(map: NameMap): void {
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(map))
  } catch {
    // 隐私模式/配额满：缓存失败不影响页面
  }
}

/** 记下 id → 名称；只写好名字，空值不覆盖已有缓存 */
export function rememberStrategyNames(items: Array<{ strategyId?: number | string | null; strategyName?: string | null }>): void {
  const map = readMap()
  let changed = false
  for (const item of items) {
    const id = item?.strategyId == null ? '' : String(item.strategyId)
    const name = String(item?.strategyName ?? '').trim()
    if (!id || !name || name === id) continue
    if (map[id] !== name) {
      map[id] = name
      changed = true
    }
  }
  if (changed) writeMap(map)
}

/** 读缓存里的名称；没有就返回空串 */
export function cachedStrategyName(id?: number | string | null): string {
  const key = id == null ? '' : String(id)
  if (!key) return ''
  return readMap()[key] || ''
}

/** 清空缓存（改名后需要重新拉列表才会更新） */
export function clearStrategyNameCache(): void {
  try {
    localStorage.removeItem(CACHE_KEY)
  } catch {
    // 忽略
  }
}

/**
 * 展示用名称：行内名称 → 缓存 → 兜底。
 * 兜底写「策略 #id」，让用户知道这是缺名称，而不是一条叫 "9403" 的策略。
 * @param note 兜底后缀，例如实例接口不带名称时可传「不在策略库」
 */
export function strategyDisplayName(
  id?: number | string | null,
  inlineName?: string | null,
  note?: string,
): string {
  const name = String(inlineName ?? '').trim()
  const key = id == null ? '' : String(id)
  if (name && name !== key) return name
  const cached = cachedStrategyName(id)
  if (cached) return cached
  if (!key) return '—'
  return note ? `策略 #${key}（${note}）` : `策略 #${key}`
}
