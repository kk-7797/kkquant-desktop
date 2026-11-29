import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  LOGIN_PATH,
  STANDALONE_BLOCK_MESSAGE,
  authHeaderPatch,
  classifyTransportFailure,
  decideAuthFailure,
  extractServerMessage,
  isAuthEndpointUrl,
  isAuthServiceUnavailable,
  isStandaloneBlockMessage,
  shouldBlockInStandalone,
  type RouteSnapshot
} from '@/api/interceptor-rules'

const base = {
  data: { code: 401, msg: '登录已过期，请重新登录' },
  skipAuthRedirect: false,
  standalone: false,
  lastLogoutAt: 0,
  now: 1_700_000_000_000,
  current: null as RouteSnapshot | null
}

const route = (path: string, name: string | null = 'AgentWorkbench'): RouteSnapshot => ({
  path,
  fullPath: path,
  name
})

describe('decideAuthFailure', () => {
  it('认证服务暂不可用：只提示，不清登录态', () => {
    const d = decideAuthFailure({ ...base, data: { code: 401, msg: '认证服务暂不可用' } })
    expect(d).toEqual({ kind: 'notice', message: '认证服务暂不可用' })
  })

  it('调用方声明 skipAuthRedirect：只提示，不踢到登录页', () => {
    const d = decideAuthFailure({ ...base, skipAuthRedirect: true, current: route('/agent/strategy/1') })
    expect(d.kind).toBe('notice')
  })

  it('1 秒内的重复 401 被去重，避免并发请求连环登出', () => {
    const d = decideAuthFailure({ ...base, lastLogoutAt: base.now - 300, current: route('/agent/x') })
    expect(d).toEqual({ kind: 'ignore', reason: 'dedup' })
  })

  it('真正登录失效：清凭证 + 记住当前页 + 跳登录', () => {
    const d = decideAuthFailure({ ...base, current: route('/agent/strategy/1') })
    expect(d).toEqual({ kind: 'expire', now: base.now, rememberPath: true, navigateTo: LOGIN_PATH })
  })

  it('已经在登录页：不再记回跳地址', () => {
    const d = decideAuthFailure({ ...base, current: route('/login', 'Login') })
    expect(d).toMatchObject({ kind: 'expire', rememberPath: false, navigateTo: LOGIN_PATH })
  })

  it('单机模式：照清凭证，但绝不把用户送到登录页', () => {
    const d = decideAuthFailure({ ...base, standalone: true, current: route('/agent/strategy/1') })
    expect(d).toEqual({ kind: 'expire', now: base.now, rememberPath: false, navigateTo: null })
  })

  it('路由尚未就绪（启动早期 / 单测）：可以清凭证但不记路径', () => {
    const d = decideAuthFailure({ ...base, current: null })
    expect(d).toMatchObject({ kind: 'expire', rememberPath: false })
  })

  it('已过期 1 秒之后的第二次 401 不再被去重', () => {
    const d = decideAuthFailure({ ...base, lastLogoutAt: base.now - 1000, current: route('/agent/x') })
    expect(d.kind).toBe('expire')
  })
})

describe('服务端文案', () => {
  it('msg 优先于 message，并去首尾空白', () => {
    expect(extractServerMessage({ msg: '  账户被锁定 ', message: '另一句' })).toBe('账户被锁定')
  })

  it('只有 message 时用它', () => {
    expect(extractServerMessage({ message: '令牌失效' })).toBe('令牌失效')
  })

  it('非对象 / 空串回退到默认文案', () => {
    expect(extractServerMessage(null)).toBe('登录已过期，请重新登录')
    expect(extractServerMessage({ msg: '   ' })).toBe('登录已过期，请重新登录')
  })

  it('认证故障关键字只在 msg/message 里找', () => {
    expect(isAuthServiceUnavailable({ msg: '认证服务暂不可用，请稍后重试' })).toBe(true)
    expect(isAuthServiceUnavailable({ msg: '账号密码错误' })).toBe(false)
    expect(isAuthServiceUnavailable('认证服务暂不可用')).toBe(false)
  })
})

describe('请求侧规则', () => {
  it('公开接口不带 token：login / captcha / refresh', () => {
    expect(isAuthEndpointUrl('/auth/login')).toBe(true)
    expect(isAuthEndpointUrl('/api/auth/captcha?x=1')).toBe(true)
    expect(isAuthEndpointUrl('/auth/refresh')).toBe(true)
  })

  it('logout 必须带 token（否则服务端会话还在）', () => {
    expect(isAuthEndpointUrl('/auth/logout')).toBe(false)
    expect(isAuthEndpointUrl('/auth/user/info')).toBe(false)
    expect(isAuthEndpointUrl(undefined)).toBe(false)
  })

  it('单机模式拦云端请求，但放行公开接口', () => {
    expect(shouldBlockInStandalone(true, '/agent/strategy/list')).toBe(true)
    expect(shouldBlockInStandalone(true, '/auth/login')).toBe(false)
    expect(shouldBlockInStandalone(false, '/agent/strategy/list')).toBe(false)
  })

  it('鉴权头：公开接口或没有 token 时什么都不加', () => {
    expect(authHeaderPatch({ isAuthEndpoint: true, token: 't', tenantId: '1' })).toEqual({})
    expect(authHeaderPatch({ isAuthEndpoint: false, token: null, tenantId: '1' })).toEqual({})
  })

  it('鉴权头：有 token 才带，租户为空时不带 X-Tenant-Id', () => {
    expect(authHeaderPatch({ isAuthEndpoint: false, token: 'tk', tenantId: 't1' })).toEqual({
      Authorization: 'Bearer tk',
      'X-Tenant-Id': 't1'
    })
    expect(authHeaderPatch({ isAuthEndpoint: false, token: 'tk', tenantId: '' })).toEqual({
      Authorization: 'Bearer tk'
    })
  })
})

describe('classifyTransportFailure', () => {
  it('网关连不上：置离线态并给网络文案', () => {
    expect(classifyTransportFailure({ hasResponse: false, canceled: false, message: 'Network Error' })).toEqual({
      setOffline: true,
      message: '网络连接失败，请检查网络设置'
    })
  })

  it('主动取消不算离线', () => {
    expect(classifyTransportFailure({ hasResponse: false, canceled: true, message: 'canceled' })).toEqual({
      setOffline: false,
      message: null
    })
  })

  it('单机拦截不是网络故障：不能把界面标成离线', () => {
    expect(
      classifyTransportFailure({ hasResponse: false, canceled: false, message: STANDALONE_BLOCK_MESSAGE })
    ).toEqual({ setOffline: false, message: null })
  })

  it('有响应时不改文案（由服务端文案分支处理）', () => {
    expect(classifyTransportFailure({ hasResponse: true, canceled: false, message: 'x' })).toEqual({
      setOffline: false,
      message: null
    })
  })

  it('单机拦截文案识别是前缀匹配', () => {
    expect(isStandaloneBlockMessage(`${STANDALONE_BLOCK_MESSAGE}（detail）`)).toBe(true)
    expect(isStandaloneBlockMessage('网络连接失败，请检查网络设置')).toBe(false)
  })
})

describe('api/base.ts 结构约束', () => {
  it('不再在模块顶层 import router（否则单测要 mock createRouter）', () => {
    const src = readFileSync(resolve(process.cwd(), 'src/api/base.ts'), 'utf8')
    expect(src).not.toMatch(/from\s+'@\/router'/)
    expect(src).toContain('configureAuthNavigation')
  })
})
