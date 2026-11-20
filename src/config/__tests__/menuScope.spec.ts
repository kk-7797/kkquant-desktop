import { describe, expect, it } from 'vitest'
import { filterMenusForPersonal, isPersonalRoute } from '../menuScope'

type Node = { path?: string; children?: Node[] }

describe('isPersonalRoute', () => {
  it('放行个人端六项入口与回测', () => {
    expect(isPersonalRoute('/workbench')).toBe(true)
    expect(isPersonalRoute('/agent/settings')).toBe(true)
    expect(isPersonalRoute('/agent')).toBe(true)
    expect(isPersonalRoute('/quant/backtest')).toBe(true)
    expect(isPersonalRoute('/quant/backtest/portfolio?x=1')).toBe(true)
    expect(isPersonalRoute('/notice')).toBe(true)
    expect(isPersonalRoute('/account/settings')).toBe(true)
  })

  it('拦截企业后台页', () => {
    expect(isPersonalRoute('/system/user')).toBe(false)
    expect(isPersonalRoute('/monitor/server')).toBe(false)
    expect(isPersonalRoute('/data/source')).toBe(false)
    expect(isPersonalRoute('/scheduler/task')).toBe(false)
    expect(isPersonalRoute('/quant/strategy')).toBe(false)
    expect(isPersonalRoute('')).toBe(false)
  })

  it('按路径边界匹配，不做裸字符串前缀', () => {
    expect(isPersonalRoute('/agentx')).toBe(false)
    expect(isPersonalRoute('/workbenches')).toBe(false)
  })
})

describe('filterMenusForPersonal', () => {
  it('保留个人叶子，剔除企业叶子', () => {
    const menus: Node[] = [
      { path: '/system', children: [{ path: '/system/user' }, { path: '/system/role' }] },
      { path: '/agent', children: [{ path: '/agent/settings' }] },
      { path: '/quant/backtest' }
    ]
    const kept = filterMenusForPersonal(menus)
    expect(kept.map((m) => m.path)).toEqual(['/agent', '/quant/backtest'])
    expect(kept[0].children?.map((c) => c.path)).toEqual(['/agent/settings'])
  })

  it('父节点自身不可见但有可见子节点时保留父节点', () => {
    const menus: Node[] = [{ path: '#', children: [{ path: '/agent/strategy' }] }]
    expect(filterMenusForPersonal(menus)).toHaveLength(1)
  })

  it('不修改原数组', () => {
    const menus: Node[] = [{ path: '/system', children: [{ path: '/system/user' }] }]
    const kept = filterMenusForPersonal(menus)
    expect(kept).toHaveLength(0)
    expect(menus).toHaveLength(1)
  })
})
