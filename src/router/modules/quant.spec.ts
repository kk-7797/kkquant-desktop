import { describe, expect, it } from 'vitest'
import {
  AGENT_ROUTES,
  LEGACY_AGENT_REDIRECTS,
  QUANT_PAGE_TITLES,
  QUANT_ROUTES,
  legacyAgentRedirect,
  resolveLifecycleRoute
} from './quant'

const paths = Object.values(QUANT_ROUTES)

describe('路由常量表', () => {
  it('路径不重复', () => {
    expect(new Set(paths).size).toBe(paths.length)
  })

  it('全部指向 /quant/ 前缀', () => {
    for (const path of paths) {
      expect(path.startsWith('/quant/')).toBe(true)
    }
  })

  it('标题表与路径常量一一对应', () => {
    const fromPaths = paths.map((p) => p.replace(/^\//, '')).sort()
    expect(Object.keys(QUANT_PAGE_TITLES).sort()).toEqual(fromPaths)
  })

  it('标题不为空', () => {
    for (const title of Object.values(QUANT_PAGE_TITLES)) {
      expect(title.trim().length).toBeGreaterThan(0)
    }
  })

  it('个人端路径全部以 /agent 或根路径开头', () => {
    for (const path of Object.values(AGENT_ROUTES)) {
      expect(path === '/workbench' || path.startsWith('/agent/')).toBe(true)
    }
  })
})

describe('生命周期跳转分流', () => {
  it('单机模式走本机页', () => {
    expect(resolveLifecycleRoute('env', true)).toBe(AGENT_ROUTES.settings)
    expect(resolveLifecycleRoute('strategy', true)).toBe(AGENT_ROUTES.strategy)
    expect(resolveLifecycleRoute('backtest', true)).toBe(AGENT_ROUTES.backtest)
    expect(resolveLifecycleRoute('account', true)).toBe(AGENT_ROUTES.paper)
    expect(resolveLifecycleRoute('run', true)).toBe(AGENT_ROUTES.runs)
  })

  it('在线模式走量化页', () => {
    expect(resolveLifecycleRoute('env', false)).toBe(QUANT_ROUTES.engine)
    expect(resolveLifecycleRoute('strategy', false)).toBe(QUANT_ROUTES.devStudio)
    expect(resolveLifecycleRoute('backtest', false)).toBe(QUANT_ROUTES.backtest)
    expect(resolveLifecycleRoute('account', false)).toBe(QUANT_ROUTES.simTradingInstance)
    expect(resolveLifecycleRoute('run', false)).toBe(QUANT_ROUTES.instance)
  })
})

describe('旧路径兼容重定向', () => {
  it('单机模式保持原样（本机链路不能被送到云端页）', () => {
    for (const path of Object.keys(LEGACY_AGENT_REDIRECTS)) {
      expect(legacyAgentRedirect(path, true)).toBeNull()
    }
  })

  it('在线模式落到量化等价页（仅个人端可见的量化页）', () => {
    expect(legacyAgentRedirect('/agent/backtest', false)).toBe(QUANT_ROUTES.backtest)
  })

  it('查询串与 hash 不影响匹配', () => {
    expect(legacyAgentRedirect('/agent/backtest?x=1#a', false)).toBe(QUANT_ROUTES.backtest)
  })

  it('保留清单不重定向（企业后台页或个人端独有页）', () => {
    for (const path of [
      '/agent/strategy',
      '/agent/paper',
      '/agent/runs',
      '/agent/risk',
      '/agent/accounts',
      '/agent/ledger',
      '/agent/settings',
      '/agent/monitor',
      '/agent/alerts'
    ]) {
      expect(legacyAgentRedirect(path, false)).toBeNull()
    }
  })
})