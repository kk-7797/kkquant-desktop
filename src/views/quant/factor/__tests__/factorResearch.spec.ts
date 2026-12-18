/**
 * 因子研究页测试（P3 深化）：
 * 1. 时序/横截面两种模式可切换，横截面把标的池解析成 codes 数组；
 * 2. 横截面结果展示 IC 与分层，取数失败的标的显式提示；
 * 3. 失败显性：引擎 error 显示「判不了 + 原因」，标的不足前端先拦住。
 */
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  listFactors: vi.fn(),
  runFactorReport: vi.fn(),
  runCrossSectionReport: vi.fn(),
  runFactorCompare: vi.fn(),
}))

vi.mock('@/api/modules/factor', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/modules/factor')>()
  return {
    ...actual,
    listFactors: (...a: unknown[]) => mocks.listFactors(...a),
    runFactorReport: (...a: unknown[]) => mocks.runFactorReport(...a),
    runCrossSectionReport: (...a: unknown[]) => mocks.runCrossSectionReport(...a),
    runFactorCompare: (...a: unknown[]) => mocks.runFactorCompare(...a),
  }
})

import FactorView from '@/views/quant/factor/index.vue'

function mountPage() {
  return mount(FactorView, { global: { plugins: [ElementPlus] } })
}

async function search(wrapper: ReturnType<typeof mountPage>) {
  const btn = wrapper.findAll('button').find((b) => b.text().includes('搜索'))
  expect(btn, '应有搜索按钮').toBeTruthy()
  await btn!.trigger('click')
  await flushPromises()
}

/** 单标的模式：填写代码输入框（时序/横评共用） */
async function fillCode(wrapper: ReturnType<typeof mountPage>, code = '600519') {
  await wrapper.find('input[aria-label="6 位代码"]').setValue(code)
}

/** 横截面模式：填写标的池 */
async function fillCodes(wrapper: ReturnType<typeof mountPage>, codes = '600519,600036,601318,600000,000858,000333') {
  await wrapper.find('input[aria-label="标的池"]').setValue(codes)
}

/** 切换模式：Element Plus radio-button 的模型更新靠内部 input 的 change 事件。 */
async function switchToMode(wrapper: ReturnType<typeof mountPage>, index: number) {
  const radios = wrapper.findAll('.el-radio-button')
  expect(radios.length).toBe(3)
  await radios[index].find('input').setValue(true)
  await flushPromises()
}
const switchToCrossSection = (w: ReturnType<typeof mountPage>) => switchToMode(w, 1)
const switchToCompare = (w: ReturnType<typeof mountPage>) => switchToMode(w, 2)

beforeEach(() => {
  vi.clearAllMocks()
  mocks.listFactors.mockResolvedValue({
    factors: [
      { name: 'momentum', label: '动量', description: '', default_params: {}, min_bars: 20 },
    ],
  })
  mocks.runFactorReport.mockResolvedValue({
    ic: { ic: 0.31, samples: 100, bars: 120, horizon: 5 },
    layered: { rows: [], monotone_increasing: true },
    oos: { ic_mean: 0.2, ic_std: 0.1, ir: 2, positive_ratio: 0.8 },
  })
  mocks.runFactorCompare.mockResolvedValue({
    bars: 120,
    factors: [
      {
        factor: 'momentum', status: 'ok', ic: 0.31, ic_samples: 100,
        layered_monotone: true, layer_spread: 0.05, oos_ic_mean: 0.2,
        oos_ir: 1.5, oos_positive_ratio: 0.8, errors: {},
      },
      {
        factor: 'no_such', status: 'error', ic: null, ic_samples: null,
        layered_monotone: null, layer_spread: null, oos_ic_mean: null,
        oos_ir: null, oos_positive_ratio: null, errors: { factor: '未知因子' },
      },
    ],
    note: '按输入顺序返回，不排序、不标最优；未扣手续费/滑点，不等于可实现收益',
  })
  mocks.runCrossSectionReport.mockResolvedValue({
    factor: 'momentum',
    requestedCodes: 6,
    availableCodes: 5,
    failures: [{ code: '000333', reason: '行情源未返回 K 线' }],
    ic: {
      ic_mean: 0.12, ic_std: 0.05, ir: 2.4, positive_ratio: 0.75, days: 4,
      series: [{ date: '2024-01-02', ic: 0.12, samples: 5 }],
    },
    layered: {
      rows: [{ layer: 1, days: 4, mean_return: -0.01, win_rate: 0.5 }],
      monotone_increasing: false,
    },
  })
})

describe('因子研究页', () => {
  it('默认时序模式：搜索调用单标的报告', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(mocks.listFactors).toHaveBeenCalled()

    await fillCode(wrapper)
    await search(wrapper)
    expect(mocks.runFactorReport).toHaveBeenCalledTimes(1)
    const q = mocks.runFactorReport.mock.calls[0][0]
    expect(q.code).toBe('600519')
    expect(wrapper.text()).toContain('IC · 信息系数')
    expect(wrapper.text()).toContain('0.3100')
  })

  it('切到横截面：解析标的池并以 codes 数组请求；失败标的显式提示', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await switchToCrossSection(wrapper)
    await fillCodes(wrapper)

    await search(wrapper)
    expect(mocks.runCrossSectionReport).toHaveBeenCalledTimes(1)
    const q = mocks.runCrossSectionReport.mock.calls[0][0]
    expect(Array.isArray(q.codes)).toBe(true)
    expect(q.codes).toEqual(['600519', '600036', '601318', '600000', '000858', '000333'])

    const text = wrapper.text()
    expect(text).toContain('横截面 IC')
    expect(text).toContain('0.1200')
    // 取数失败：显式列出失败标的与原因，不静默丢弃
    expect(text).toContain('1 只标的取数失败')
    expect(text).toContain('000333')
    expect(text).toContain('行情源未返回 K 线')
  })

  it('横截面引擎报错时显示「判不了」而不是 0', async () => {
    mocks.runCrossSectionReport.mockResolvedValue({
      requestedCodes: 6, availableCodes: 6, failures: [],
      ic: { error: '有效截面日不足 3（当前 1），无法出 IC 结论' },
      layered: { error: '有效分层截面日不足 3' },
    })
    const wrapper = mountPage()
    await flushPromises()
    await switchToCrossSection(wrapper)
    await fillCodes(wrapper)
    await search(wrapper)

    const text = wrapper.text()
    expect(text).toContain('判不了：有效截面日不足 3')
    expect(text).toContain('判不了：有效分层截面日不足 3')
  })

  it('标的不足 5 只在前端拦住，不发请求', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchToCrossSection(wrapper)

    // 找到标的池输入框（横截面模式下 aria-label="标的池"）
    const codesInput = wrapper.find('input[aria-label="标的池"]')
    expect(codesInput.exists()).toBe(true)
    await codesInput.setValue('600519, 600036')
    await search(wrapper)

    expect(mocks.runCrossSectionReport).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('至少需要 5 只标的')
  })

  it('切到多因子横评：不传 factors（全部内置），展示指标与失败原因', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchToCompare(wrapper)
    await fillCode(wrapper)
    await search(wrapper)

    expect(mocks.runFactorCompare).toHaveBeenCalledTimes(1)
    const q = mocks.runFactorCompare.mock.calls[0][0]
    expect(q.code).toBe('600519')
    expect(q.factors).toBeUndefined()
    expect(q.layers).toBe(5)
    expect(q.params).toEqual({ window: 20 })
    expect(mocks.runFactorReport).not.toHaveBeenCalled()

    const text = wrapper.text()
    expect(text).toContain('多因子横评 · 同一标的同一区间')
    expect(text).toContain('0.3100')
    expect(text).toContain('1.5000')
    expect(text).toContain('80.0%')
    expect(text).toContain('判不了：未知因子')
    expect(text).toContain('不排序、不标最优')
  })

  it('多因子横评接口异常时显性报错，不拿空表冒充结论', async () => {
    mocks.runFactorCompare.mockRejectedValueOnce(new Error('引擎连接失败'))
    const wrapper = mountPage()
    await flushPromises()
    await switchToCompare(wrapper)
    await fillCode(wrapper)
    await search(wrapper)

    const text = wrapper.text()
    expect(text).toContain('引擎连接失败')
    expect(text).not.toContain('多因子横评 · 同一标的同一区间')
  })
})
