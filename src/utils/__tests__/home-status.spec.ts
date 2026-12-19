import { describe, expect, it } from 'vitest'
import { homeStatusText } from '../home-status'

describe('首页欢迎行状态文案', () => {
  const base = { loggedIn: true, loading: false, loadFailed: false, instanceCount: 2, errorCount: 0, pausedCount: 0 }

  it('不输出写死的行情延时文案', () => {
    expect(homeStatusText(base)).toBe('实盘已连接 · 2 个实例运行正常')
    expect(homeStatusText(base)).not.toContain('ms')
  })

  it('未登录/同步中/加载失败分别说明', () => {
    expect(homeStatusText({ ...base, loggedIn: false })).toContain('未登录')
    expect(homeStatusText({ ...base, loading: true })).toBe('正在同步实盘数据…')
    expect(homeStatusText({ ...base, loadFailed: true })).toContain('实例列表读取失败')
  })

  it('按真实实例状态给出异常/暂停/无实例文案', () => {
    expect(homeStatusText({ ...base, errorCount: 1, pausedCount: 1 })).toBe('实盘已连接 · 1 个实例异常')
    expect(homeStatusText({ ...base, pausedCount: 1 })).toBe('实盘已连接 · 1 个实例暂停')
    expect(homeStatusText({ ...base, instanceCount: 0 })).toBe('实盘已连接 · 暂无运行实例')
  })
})