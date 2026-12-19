/**
 * useTablePrefs —— 表格列显隐 / 密度 / 常用筛选偏好持久化（B3-5）。
 *
 * 口径：
 * - 偏好键走设置白名单前缀 `ui.table.<namespace>.*`，经 settings store 写本机缓存并账号同步；
 * - 每类偏好一个独立命名空间（按页面/表格隔离），namespace 只允许字母数字与 `._-`；
 * - 所有持久化值都是 JSON 字符串；解析失败/非法结构一律回退默认（全显、舒适密度、空筛选），
 *   不抛错进渲染，也不补伪造筛选条件；
 * - 写入走 silent：表格偏好高频变更，不打断页面、不单独弹同步提示。
 */
import { ref, type Ref } from 'vue'
import { useSettingsStore } from '@/stores/settings'

export type TableDensity = 'comfortable' | 'compact'

const MAX_PREF_VALUE = 200

/** namespace 净化：去掉会破坏 `ui.table.*` 键结构的字符 */
function sanitizeNamespace(ns: string): string {
  return ns.replace(/[^a-zA-Z0-9._-]/g, '')
}

function safeParseArray(raw: string): string[] {
  if (!raw) return []
  try {
    const value: unknown = JSON.parse(raw)
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
  } catch {
    return []
  }
}

function safeParseObject(raw: string): Record<string, unknown> {
  if (!raw) return {}
  try {
    const value: unknown = JSON.parse(raw)
    return value && typeof value === 'object' && !Array.isArray(value)
      ? (value as Record<string, unknown>)
      : {}
  } catch {
    return {}
  }
}

export interface TablePrefs {
  /** 被隐藏的列 key 集合（响应式） */
  hidden: Ref<Set<string>>
  /** 表格密度偏好 */
  density: Ref<TableDensity>
  /** 最近一次保存的筛选条件快照 */
  filter: Ref<Record<string, unknown>>
  /** 切换某列显隐 */
  toggleHidden: (col: string) => void
  /** 列是否被隐藏 */
  isHidden: (col: string) => boolean
  /** 按隐藏集合过滤列 key */
  visibleCols: (keys: string[]) => string[]
  /** 设置密度并持久化 */
  setDensity: (d: TableDensity) => void
  /** 保存筛选条件快照（超长截断，避免越过白名单值长度上限） */
  saveFilter: (snapshot: Record<string, unknown>) => void
  /** 恢复该表格默认偏好 */
  reset: () => void
}

export function useTablePrefs(namespace: string): TablePrefs {
  const settings = useSettingsStore()
  const ns = sanitizeNamespace(namespace)

  if (!ns) {
    throw new Error('useTablePrefs: namespace 不能为空')
  }

  const keyHidden = `ui.table.${ns}.hidden`
  const keyDensity = `ui.table.${ns}.density`
  const keyFilter = `ui.table.${ns}.filter`

  const hidden = ref<Set<string>>(new Set(safeParseArray(settings.get(keyHidden))))
  const density = ref<TableDensity>(
    settings.get(keyDensity) === 'compact' ? 'compact' : 'comfortable'
  )
  const filter = ref<Record<string, unknown>>(safeParseObject(settings.get(keyFilter)))

  function persistHidden(): void {
    const payload = JSON.stringify([...hidden.value])
    void settings.set(keyHidden, payload, { silent: true })
  }

  function toggleHidden(col: string): void {
    if (!col) return
    const next = new Set(hidden.value)
    if (next.has(col)) {
      next.delete(col)
    } else {
      next.add(col)
    }
    hidden.value = next
    persistHidden()
  }

  function isHidden(col: string): boolean {
    return hidden.value.has(col)
  }

  function visibleCols(keys: string[]): string[] {
    return keys.filter((key) => !hidden.value.has(key))
  }

  function setDensity(d: TableDensity): void {
    density.value = d
    void settings.set(keyDensity, d, { silent: true })
  }

  function saveFilter(snapshot: Record<string, unknown>): void {
    filter.value = { ...snapshot }
    let payload = JSON.stringify(filter.value)
    if (payload.length > MAX_PREF_VALUE) {
      // 超长时截断为安全长度，仍保持 JSON 合法边界外的兜底：存空对象
      payload = '{}'
    }
    void settings.set(keyFilter, payload, { silent: true })
  }

  function reset(): void {
    hidden.value = new Set()
    density.value = 'comfortable'
    filter.value = {}
    void settings.set(keyHidden, '[]', { silent: true })
    void settings.set(keyDensity, 'comfortable', { silent: true })
    void settings.set(keyFilter, '{}', { silent: true })
  }

  return {
    hidden,
    density,
    filter,
    toggleHidden,
    isHidden,
    visibleCols,
    setDensity,
    saveFilter,
    reset
  }
}
