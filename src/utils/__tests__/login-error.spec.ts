import { describe, expect, it } from 'vitest'
import { resolveLoginError } from '../login-error'

describe('resolveLoginError', () => {
  it('没有响应体就是连不上，提示去改网关地址', () => {
    const v = resolveLoginError({ message: 'Network Error' }, 'http://localhost:9999')
    expect(v.kind).toBe('network')
    expect(v.text).toContain('连不上服务端')
    expect(v.text).toContain('localhost:9999')
    expect(v.hint).toContain('服务器设置')
  })

  it('超时单独说，不与拒绝连接混为一谈', () => {
    const v = resolveLoginError({ code: 'ECONNABORTED', message: 'timeout of 8000ms exceeded' })
    expect(v.kind).toBe('network')
    expect(v.text).toContain('超时')
  })

  it('404 说明这个地址不是登录接口，不让人怀疑密码', () => {
    const v = resolveLoginError({ response: { status: 404 } })
    expect(v.kind).toBe('endpoint')
    expect(v.text).not.toContain('密码')
    expect(v.hint).toContain('KK 服务端')
  })

  it('401 优先用后端文案，没文案才给兜底', () => {
    expect(resolveLoginError({ response: { status: 401, data: { message: '密码错误' } } }).text).toBe('密码错误')
    const fallback = resolveLoginError({ response: { status: 401 } })
    expect(fallback.kind).toBe('credentials')
    expect(fallback.text).toContain('账号或密码')
  })

  it('400 与 403 都归到账号 / 权限一类', () => {
    expect(resolveLoginError({ response: { status: 400 } }).kind).toBe('credentials')
    expect(resolveLoginError({ response: { status: 403 } }).kind).toBe('credentials')
  })

  it('400 带字符串响应体时解析出服务端原文（如「用户不存在」）', () => {
    const v = resolveLoginError({
      response: { status: 400, data: '{"code":400,"msg":"用户不存在","success":false}' }
    })
    expect(v.text).toBe('用户不存在')
    expect(v.hint).toContain('服务端拒绝')
  })

  it('400 无响应体时明确标出 HTTP 400，并提示可改用单机模式', () => {
    const v = resolveLoginError({ response: { status: 400 } })
    expect(v.text).toContain('HTTP 400')
    expect(v.hint).toContain('单机模式')
  })

  it('5xx 明确写成服务端问题，不误导用户改密码', () => {
    const v = resolveLoginError({ response: { status: 502 } })
    expect(v.kind).toBe('server')
    expect(v.text).toContain('HTTP 502')
    expect(v.hint).toContain('不是账号问题')
  })

  it('其它情况退回原始 message', () => {
    const v = resolveLoginError(new Error('something odd'))
    expect(v.kind).toBe('unknown')
    expect(v.text).toBe('something odd')
  })
})
