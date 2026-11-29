import { describe, expect, it } from 'vitest'
import { describeApiError, httpStatusOf } from './api-error'

/** 真机 2026-11-29 的原始报错：axios 只给一句英文状态码，用户读不出原因 */
const axiosLike = (status: number) => new Error(`Request failed with status code ${status}`)

describe('api-error', () => {
  it('从 response.status 取状态码', () => {
    expect(httpStatusOf({ response: { status: 503 } })).toBe(503)
  })

  it('只有 axios 文案时也能解出状态码', () => {
    expect(httpStatusOf(axiosLike(401))).toBe(401)
  })

  it('网络层错误没有状态码', () => {
    expect(httpStatusOf(new Error('Network Error'))).toBeNull()
    expect(httpStatusOf(undefined)).toBeNull()
  })

  it('503 说成云端未就绪，不再回显英文原文', () => {
    const text = describeApiError(axiosLike(503), '净值曲线')
    expect(text).toContain('净值曲线')
    expect(text).toContain('503')
    expect(text).toContain('稍后会自动重试')
    expect(text).not.toContain('Request failed')
  })

  it('401/403 提示重新登录', () => {
    expect(describeApiError({ response: { status: 401 } }, '委托分布')).toContain('重新登录')
    expect(describeApiError({ response: { status: 403 } }, '委托分布')).toContain('重新登录')
  })

  it('网络层错误保留原始信息但加前缀', () => {
    expect(describeApiError(new Error('Network Error'), '净值曲线')).toBe('净值曲线暂时读不到：Network Error')
  })

  it('未知错误给出兜底文案', () => {
    expect(describeApiError(null, '净值曲线')).toBe('净值曲线暂时读不到：服务不可达')
  })
})
