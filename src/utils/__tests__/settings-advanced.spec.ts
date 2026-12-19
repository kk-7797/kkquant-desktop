/**
 * 高级设置副标题：单机模式要先把"配不了"说明白。
 * 改文案时两个分支都得改，避免哪条分支又退回成"点开才知道"。
 */
import { describe, expect, it } from 'vitest'

import { advancedSectionHint, describeCloudLoadError, mcpFailureHint, mcpSuccessLabel, tokenScopeText } from '@/utils/settings-advanced'

describe('高级设置副标题', () => {
  it('已登录在线模式：列出这块能配的东西', () => {
    expect(advancedSectionHint(true)).toBe('服务端渠道、接入令牌、工具执行模式')
  })

  it('单机模式：直接写清需要登录，不用点开才发现', () => {
    const hint = advancedSectionHint(false)
    expect(hint).toContain('登录')
    expect(hint).toContain('在线模式')
    expect(hint).not.toContain('工具执行模式')
  })
})

describe('云端区块失败态', () => {
  const base = 'http://localhost:9999'

  it('网络不通：说清连不上，并把地址带上', () => {
    const view = describeCloudLoadError('channels', { code: 'ERR_NETWORK', message: 'Network Error' }, base)
    expect(view.kind).toBe('network')
    expect(view.title).toContain('连不上服务端')
    expect(view.title).toContain(base)
    expect(view.hint).toContain('服务器设置')
  })

  it('404：判定成地址指错了，不是没数据', () => {
    const view = describeCloudLoadError('tokens', { response: { status: 404 } }, base)
    expect(view.kind).toBe('endpoint')
    expect(view.title).toContain('接入令牌')
    expect(view.hint).toContain('KK 服务端地址')
  })

  it('401：判定成登录态失效，让人重新登录', () => {
    const view = describeCloudLoadError('tokens', { response: { status: 401 } }, base)
    expect(view.kind).toBe('auth')
    expect(view.hint).toContain('重新登录')
  })

  it('5xx：归服务端自己出问题，不误导用户改配置', () => {
    const view = describeCloudLoadError('channels', { response: { status: 503 } }, '')
    expect(view.kind).toBe('server')
    expect(view.hint).toContain('跟账号无关')
  })

  it('业务异常原样带出，不被误分类为网络问题', () => {
    const view = describeCloudLoadError('channels', { message: '租户未开通渠道模块' }, base)
    expect(view.kind).toBe('unknown')
    expect(view.hint).toContain('租户未开通渠道模块')
  })
})

describe('MCP 自检结论', () => {
  it('在线模式失败：说清影响（调不了行情/回测/下单）并带网关地址', () => {
    const hint = mcpFailureHint(true, 'http://localhost:9999')
    expect(hint).toContain('后端网关')
    expect(hint).toContain('http://localhost:9999')
    expect(hint).toContain('下单')
    expect(hint).toContain('服务器设置')
  })

  it('单机模式失败：指向本机运行环境，不提网关', () => {
    const hint = mcpFailureHint(false, 'http://localhost:9999')
    expect(hint).toContain('本机引擎')
    expect(hint).toContain('本机运行环境')
    expect(hint).not.toContain('服务器设置')
  })

  it('成功文案带工具个数', () => {
    expect(mcpSuccessLabel(12)).toBe('12 个工具可用')
  })
})

describe('令牌 scope 文案', () => {
  it('多个权限名用斜杠拼接', () => {
    expect(tokenScopeText({ scopeNames: ['read', 'trade'], tradeEnabled: false })).toBe('read/trade')
  })

  it('开通交易权限时追加「含交易」', () => {
    expect(tokenScopeText({ scopeNames: ['read'], tradeEnabled: true })).toBe('read（含交易）')
  })

  it('无 scope 且未开通交易时兜底占位符', () => {
    expect(tokenScopeText({ scopeNames: [], tradeEnabled: false })).toBe('—')
  })

  it('未传 scopeNames 也不抛错', () => {
    expect(tokenScopeText({ scopeNames: undefined as unknown as string[], tradeEnabled: false })).toBe('—')
  })
})