/**
 * 因子研究 API 契约：端点路径 + 失败显性。
 *
 * 引擎算不出来时返回 { error }（HTTP 200），isFactorError 必须识别，
 * 让界面显示「判不了 + 原因」而不是把错误当成功数据渲染。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  localJson: vi.fn((_path: string, _init?: unknown) => Promise.resolve({}))
}))

vi.mock('@/api/modules/local', () => ({ localJson: mocks.localJson }))

import {
  isFactorError,
  listFactors,
  runFactorIc,
  runFactorLayered,
  runFactorOos,
  runFactorReport,
} from './factor'

beforeEach(() => mocks.localJson.mockClear())

describe('因子研究端点', () => {
  it('factors 是只读 GET', () => {
    listFactors()
    expect(mocks.localJson.mock.calls[0][0]).toBe('/api/factor/factors')
    expect(mocks.localJson.mock.calls[0][1]).toBeUndefined()
  })

  it('四个检验端点都走本机 POST', () => {
    const q = { code: '600519', factor: 'momentum', count: 250 }
    runFactorIc(q)
    runFactorLayered(q)
    runFactorOos(q)
    runFactorReport(q)
    const paths = mocks.localJson.mock.calls.map((c: any[]) => c[0])
    expect(paths).toEqual([
      '/api/factor/ic',
      '/api/factor/layered',
      '/api/factor/oos',
      '/api/factor/report',
    ])
    for (const call of mocks.localJson.mock.calls) {
      expect(call[1]).toMatchObject({ method: 'POST' })
    }
  })

  it('请求体带标的/因子/预测周期', () => {
    runFactorIc({ code: '600519', factor: 'momentum', horizon: 5, params: { window: 20 } })
    const init = mocks.localJson.mock.calls[0][1] as { body: string }
    const body = JSON.parse(init.body)
    expect(body).toMatchObject({ code: '600519', factor: 'momentum', horizon: 5 })
    expect(body.params).toEqual({ window: 20 })
  })
})

describe('失败显性识别', () => {
  it('error 信封被识别，正常结果不被误判', () => {
    expect(isFactorError({ error: '样本不足' })).toBe(true)
    expect(isFactorError({ ic: 0.3 })).toBe(false)
    expect(isFactorError(null)).toBe(false)
    expect(isFactorError({ error: '' })).toBe(false)
  })
})
