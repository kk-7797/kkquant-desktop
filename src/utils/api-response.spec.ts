import { describe, expect, it } from 'vitest'
import { unwrapApi } from '@/utils/api-response'

describe('unwrapApi 后端响应解包', () => {
  it('单层包装 { data: T } 直接返回业务数据', () => {
    expect(unwrapApi({ code: 200, msg: 'ok', data: { a: 1 } })).toEqual({ a: 1 })
  })

  it('双层包装 { data: { data: T } } 取内层业务数据', () => {
    expect(unwrapApi({ code: 200, data: { data: { a: 1 }, extra: 2 } })).toEqual({ a: 1 })
  })

  it('data 为非对象时兜底原样返回响应体', () => {
    expect(unwrapApi({ code: 200, data: 'plain' })).toEqual({ code: 200, data: 'plain' })
    expect(unwrapApi({ code: 200, data: 42 })).toEqual({ code: 200, data: 42 })
  })

  it('响应体为 null/undefined 或无 data 键时原样返回', () => {
    expect(unwrapApi(null)).toBeNull()
    expect(unwrapApi(undefined)).toBeUndefined()
    expect(unwrapApi({ a: 1 })).toEqual({ a: 1 })
  })
})
