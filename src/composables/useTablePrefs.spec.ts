import { describe, expect, it, vi, beforeEach } from 'vitest'

const storeMock = vi.hoisted(() => ({
  map: new Map<string, string>(),
  get: vi.fn((key: string) => storeMock.map.get(key) ?? ''),
  set: vi.fn(async (key: string, value: unknown) => {
    storeMock.map.set(key, String(value))
    return { synced: true as const }
  })
}))

vi.mock('@/stores/settings', () => ({
  useSettingsStore: () => storeMock
}))

import { useTablePrefs } from './useTablePrefs'

beforeEach(() => {
  storeMock.map.clear()
  storeMock.get.mockClear()
  storeMock.set.mockClear()
})

describe('useTablePrefs 默认回退', () => {
  it('无持久化偏好时：全显、舒适密度、空筛选', () => {
    const prefs = useTablePrefs('strategy-list')
    expect([...prefs.hidden.value]).toEqual([])
    expect(prefs.density.value).toBe('comfortable')
    expect(prefs.filter.value).toEqual({})
    expect(prefs.isHidden('code')).toBe(false)
  })

  it('损坏的 JSON 回退默认，不抛错', () => {
    storeMock.map.set('ui.table.broken.hidden', '{not-json')
    storeMock.map.set('ui.table.broken.filter', '[1,2,3]')
    const prefs = useTablePrefs('broken')
    expect([...prefs.hidden.value]).toEqual([])
    expect(prefs.filter.value).toEqual({})
  })

  it('非法 namespace 字符被净化；空 namespace 抛错', () => {
    useTablePrefs('a/b c:d')
    expect(storeMock.map.get('ui.table.abcd.hidden') ?? '').toBe('')
    expect(() => useTablePrefs('///')).toThrow(/namespace/)
  })
})

describe('useTablePrefs 列显隐持久化', () => {
  it('toggleHidden 加入/移除列并写 JSON 数组', () => {
    const prefs = useTablePrefs('strategy-list')
    prefs.toggleHidden('remark')
    expect(prefs.isHidden('remark')).toBe(true)
    expect(prefs.hidden.value.has('remark')).toBe(true)

    prefs.toggleHidden('remark')
    expect(prefs.isHidden('remark')).toBe(false)

    const persisted = storeMock.map.get('ui.table.strategy-list.hidden')
    expect(persisted).toBe('[]')
  })

  it('visibleCols 按隐藏集合过滤', () => {
    const prefs = useTablePrefs('strategy-list')
    prefs.toggleHidden('remark')
    expect(prefs.visibleCols(['code', 'name', 'remark'])).toEqual(['code', 'name'])
  })

  it('空列名不写入', () => {
    const prefs = useTablePrefs('strategy-list')
    prefs.toggleHidden('')
    expect(storeMock.set).not.toHaveBeenCalled()
  })
})

describe('useTablePrefs 密度与筛选快照', () => {
  it('setDensity 持久化紧凑密度', () => {
    const prefs = useTablePrefs('flow')
    prefs.setDensity('compact')
    expect(prefs.density.value).toBe('compact')
    expect(storeMock.map.get('ui.table.flow.density')).toBe('compact')
  })

  it('持久化的 compact 密度在新实例上恢复', () => {
    storeMock.map.set('ui.table.flow.density', 'compact')
    const prefs = useTablePrefs('flow')
    expect(prefs.density.value).toBe('compact')
  })

  it('saveFilter 保存筛选条件快照', () => {
    const prefs = useTablePrefs('flow')
    prefs.saveFilter({ status: 'RUNNING', ticker: '600519' })
    expect(prefs.filter.value).toEqual({ status: 'RUNNING', ticker: '600519' })
    const persisted = JSON.parse(storeMock.map.get('ui.table.flow.filter') ?? '')
    expect(persisted).toEqual({ status: 'RUNNING', ticker: '600519' })
  })

  it('超长筛选快照截断为空对象兜底，不越过白名单长度上限', () => {
    const prefs = useTablePrefs('flow')
    prefs.saveFilter({ blob: 'x'.repeat(300) })
    expect(storeMock.map.get('ui.table.flow.filter')).toBe('{}')
  })
})

describe('useTablePrefs 重置与隔离', () => {
  it('reset 清空三类偏好并写默认值', () => {
    const prefs = useTablePrefs('flow')
    prefs.toggleHidden('remark')
    prefs.setDensity('compact')
    prefs.saveFilter({ status: 'X' })
    prefs.reset()
    expect([...prefs.hidden.value]).toEqual([])
    expect(prefs.density.value).toBe('comfortable')
    expect(prefs.filter.value).toEqual({})
    expect(storeMock.map.get('ui.table.flow.hidden')).toBe('[]')
    expect(storeMock.map.get('ui.table.flow.density')).toBe('comfortable')
    expect(storeMock.map.get('ui.table.flow.filter')).toBe('{}')
  })

  it('不同 namespace 偏好相互隔离', () => {
    const a = useTablePrefs('list-a')
    const b = useTablePrefs('list-b')
    a.toggleHidden('remark')
    expect(a.isHidden('remark')).toBe(true)
    expect(b.isHidden('remark')).toBe(false)
  })
})
