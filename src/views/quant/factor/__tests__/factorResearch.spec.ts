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
  listPersistedFactors: vi.fn(),
  createPersistedFactor: vi.fn(),
  submitPersistedFactorRun: vi.fn(),
  listPersistedFactorRuns: vi.fn(),
  importModelFeatures: vi.fn(),
  fissionFactor: vi.fn(),
  enqueueDraftFactorRuns: vi.fn(),
  evaluateDraftFactors: vi.fn(),
  listPendingFactors: vi.fn(),
  listActiveFactorStats: vi.fn(),
  syncActiveFactorsToEngine: vi.fn(),
  deprecateStaleFactors: vi.fn(),
  approveFactor: vi.fn(),
  rejectFactor: vi.fn(),
}))

vi.mock('@/api/modules/factor', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/modules/factor')>()
  return {
    ...actual,
    listFactors: (...a: unknown[]) => mocks.listFactors(...a),
    runFactorReport: (...a: unknown[]) => mocks.runFactorReport(...a),
    runCrossSectionReport: (...a: unknown[]) => mocks.runCrossSectionReport(...a),
    runFactorCompare: (...a: unknown[]) => mocks.runFactorCompare(...a),
    listPersistedFactors: (...a: unknown[]) => mocks.listPersistedFactors(...a),
    createPersistedFactor: (...a: unknown[]) => mocks.createPersistedFactor(...a),
    submitPersistedFactorRun: (...a: unknown[]) => mocks.submitPersistedFactorRun(...a),
    listPersistedFactorRuns: (...a: unknown[]) => mocks.listPersistedFactorRuns(...a),
    importModelFeatures: (...a: unknown[]) => mocks.importModelFeatures(...a),
    fissionFactor: (...a: unknown[]) => mocks.fissionFactor(...a),
    enqueueDraftFactorRuns: (...a: unknown[]) => mocks.enqueueDraftFactorRuns(...a),
    evaluateDraftFactors: (...a: unknown[]) => mocks.evaluateDraftFactors(...a),
    listPendingFactors: (...a: unknown[]) => mocks.listPendingFactors(...a),
    listActiveFactorStats: (...a: unknown[]) => mocks.listActiveFactorStats(...a),
    syncActiveFactorsToEngine: (...a: unknown[]) => mocks.syncActiveFactorsToEngine(...a),
    deprecateStaleFactors: (...a: unknown[]) => mocks.deprecateStaleFactors(...a),
    approveFactor: (...a: unknown[]) => mocks.approveFactor(...a),
    rejectFactor: (...a: unknown[]) => mocks.rejectFactor(...a),
  }
})

import FactorView from '@/views/quant/factor/index.vue'

function mountPage() {
  return mount(FactorView, {
    global: {
      plugins: [ElementPlus],
      stubs: {
        ElDrawer: { props: ['modelValue'], template: '<div v-if="modelValue" class="drawer-stub"><slot /></div>' },
        ElDialog: {
          props: ['modelValue'],
          template: '<div v-if="modelValue" class="dialog-stub"><slot /><slot name="footer" /></div>',
        },
      },
    },
  })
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
  mocks.listPersistedFactors.mockResolvedValue({
    data: {
      data: [
        { id: 5, factorCode: 'my_momentum_20', factorName: '动量20', factorType: 'MOMENTUM', version: '1.0', status: 'draft', createTime: '2026-12-19 10:00:00' },
      ],
    },
  })
  mocks.createPersistedFactor.mockResolvedValue({ data: { data: { id: 6, factorCode: 'new_factor', status: 'draft' } } })
  mocks.submitPersistedFactorRun.mockResolvedValue({ data: { data: { id: 11, status: 'QUEUED' } } })
  mocks.listPersistedFactorRuns.mockResolvedValue({
    data: {
      data: [
        { id: 11, factorId: 5, universe: 'pool:600519,600036', status: 'DONE', icMean: 0.12, ir: 1.5, topGroupReturn: 0.08, bottomGroupReturn: -0.02 },
      ],
    },
  })
  mocks.importModelFeatures.mockResolvedValue({
    data: {
      data: {
        model: 'm-board60', version: 'v3', scanned: 2,
        created: ['rsi_14'], skipped: ['ma_gap（不可复算：缺算子）'], unportedCount: 1,
      },
    },
  })
  mocks.fissionFactor.mockResolvedValue({
    data: {
      data: {
        base: 'my_momentum_20', variantCount: 2,
        created: ['my_momentum_10', 'abs_my_momentum_20'],
        skipped: ['zscore_my_momentum_20（无 zscore 算子）'], warnings: [],
      },
    },
  })
  mocks.enqueueDraftFactorRuns.mockResolvedValue({
    data: { data: { universe: 'index:000300.SH', range: '2025-11-14~2026-12-19', queued: [5], queuedCount: 1, skipped: [] } },
  })
  mocks.evaluateDraftFactors.mockResolvedValue({
    data: {
      data: {
        scanned: 3,
        promotedCount: 1,
        promoted: [{ factorId: 5, factorCode: 'my_momentum_20', icMean: 0.12, icPValue: 0.01, days: 260 }],
        notPromoted: [{ factorCode: 'weak_factor', reason: '|IC| 低于门槛 0.03' }],
      },
    },
  })
  mocks.listPendingFactors.mockResolvedValue({
    data: { data: [{ id: 5, factorCode: 'my_momentum_20', factorType: 'MOMENTUM', status: 'pending_review', description: '待复核' }] },
  })
  mocks.listActiveFactorStats.mockResolvedValue({
    data: { data: [{ factorId: 7, factorCode: 'value_bp', factorType: 'VALUE', icMean: 0.05, ir: 1.2, days: 250, icPValue: 0.02, finishAt: '2026-12-19 04:00:00' }] },
  })
  mocks.syncActiveFactorsToEngine.mockResolvedValue({ data: { data: { count: 1, ok: true } } })
  mocks.deprecateStaleFactors.mockResolvedValue({
    data: { data: { windowDays: 60, minRuns: 3, scanned: 1, deprecated: [], deprecatedCount: 0 } },
  })
  mocks.approveFactor.mockResolvedValue({ data: { data: { id: 5, status: 'ACTIVE' } } })
  mocks.rejectFactor.mockResolvedValue({ data: { data: { id: 5, status: 'rejected' } } })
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

  it('因子库：打开加载持久化因子，新建因子按后端字段提交并刷新', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.findAll('button').find((b) => b.text() === '因子库')!.trigger('click')
    await flushPromises()
    expect(mocks.listPersistedFactors).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('my_momentum_20')

    await wrapper.findAll('button').find((b) => b.text() === '新建因子')!.trigger('click')
    await flushPromises()
    await wrapper.find('input[aria-label="因子编码"]').setValue('new_factor')
    await wrapper.find('input[aria-label="因子名称"]').setValue('新因子')
    await wrapper.findAll('button').filter((b) => b.text() === '创建').at(-1)!.trigger('click')
    await flushPromises()

    expect(mocks.createPersistedFactor).toHaveBeenCalledWith(
      expect.objectContaining({ factorCode: 'new_factor', factorName: '新因子', factorType: 'MOMENTUM', version: '1.0' }),
    )
    expect(mocks.listPersistedFactors).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('因子库：提交运行后显示入队消息并加载运行历史', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.findAll('button').find((b) => b.text() === '因子库')!.trigger('click')
    await flushPromises()

    await wrapper.findAll('button').find((b) => b.text() === '提交运行')!.trigger('click')
    await flushPromises()
    await wrapper.find('input[aria-label="标的池"]').setValue('pool:600519,600036')
    await wrapper.findAll('button').filter((b) => b.text() === '提交').at(-1)!.trigger('click')
    await flushPromises()

    expect(mocks.submitPersistedFactorRun).toHaveBeenCalledWith(5, {
      universe: 'pool:600519,600036',
      startDate: undefined,
      endDate: undefined,
    })
    expect(mocks.listPersistedFactorRuns).toHaveBeenCalledWith(5, 20)
    expect(wrapper.text()).toContain('运行历史')
    expect(wrapper.text()).toContain('0.1200')
    expect(wrapper.text()).toContain('DONE')
    wrapper.unmount()
  })

  it('因子库：导入模型特征按 model/version/topN 提交，展示新建与跳过明细', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '因子库')!.trigger('click')
    await flushPromises()

    await wrapper.findAll('button').find((b) => b.text() === '导入模型特征')!.trigger('click')
    await flushPromises()
    await wrapper.find('input[aria-label="模型 ID"]').setValue('m-board60')
    await wrapper.find('input[aria-label="模型版本"]').setValue('v3')
    await wrapper.findAll('button').filter((b) => b.text() === '导入').at(-1)!.trigger('click')
    await flushPromises()

    expect(mocks.importModelFeatures).toHaveBeenCalledWith('m-board60', 'v3', 12)
    const text = wrapper.text()
    expect(text).toContain('模型 m-board60（版本 v3）扫描 2 个特征')
    expect(text).toContain('rsi_14')
    expect(text).toContain('ma_gap（不可复算：缺算子）')
    expect(text).toContain('引擎未迁移 1 个')
    expect(mocks.listPersistedFactors).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('因子库：行内裂变按最多变体数提交，展示新建与跳过变体', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '因子库')!.trigger('click')
    await flushPromises()

    await wrapper.findAll('button').find((b) => b.text() === '裂变')!.trigger('click')
    await flushPromises()
    await wrapper.find('input[aria-label="最多变体数"]').setValue('12')
    await wrapper.findAll('button').find((b) => b.text() === '开始裂变')!.trigger('click')
    await flushPromises()

    expect(mocks.fissionFactor).toHaveBeenCalledWith(5, 12)
    const text = wrapper.text()
    expect(text).toContain('由 my_momentum_20 裂变：引擎给出 2 个变体')
    expect(text).toContain('my_momentum_10')
    expect(text).toContain('zscore_my_momentum_20（无 zscore 算子）')
    wrapper.unmount()
  })

  it('因子治理：排程、门槛评估、复核通过/驳回、同步与下架均接真实接口', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '因子库')!.trigger('click')
    await flushPromises()

    expect(mocks.listPendingFactors).toHaveBeenCalledTimes(1)
    expect(mocks.listActiveFactorStats).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('value_bp')

    await wrapper.findAll('button').find((b) => b.text() === '排程运行')!.trigger('click')
    await flushPromises()
    expect(mocks.enqueueDraftFactorRuns).toHaveBeenCalledWith({ limit: 5, universe: undefined })
    expect(wrapper.text()).toContain('已排程 1 个')

    await wrapper.findAll('button').find((b) => b.text() === '门槛评估')!.trigger('click')
    await flushPromises()
    expect(mocks.evaluateDraftFactors).toHaveBeenCalledWith({
      maxPerDay: 5, minAbsIc: 0.03, maxP: 0.05, minDays: 250,
    })
    expect(wrapper.text()).toContain('扫描 3 个 draft，晋级待复核 1 个')
    expect(wrapper.text()).toContain('|IC| 低于门槛 0.03')

    await wrapper.findAll('button').find((b) => b.text() === '通过')!.trigger('click')
    await flushPromises()
    expect(mocks.approveFactor).toHaveBeenCalledWith(5)

    await wrapper.findAll('button').find((b) => b.text() === '驳回')!.trigger('click')
    await flushPromises()
    // 未填写原因时不提交
    await wrapper.findAll('button').find((b) => b.text() === '确认驳回')!.trigger('click')
    await flushPromises()
    expect(mocks.rejectFactor).not.toHaveBeenCalled()
    await wrapper.find('textarea[aria-label="驳回原因"]').setValue('样本外失效')
    await wrapper.findAll('button').find((b) => b.text() === '确认驳回')!.trigger('click')
    await flushPromises()
    expect(mocks.rejectFactor).toHaveBeenCalledWith(5, '样本外失效')

    await wrapper.findAll('button').find((b) => b.text() === '同步 ACTIVE 到引擎')!.trigger('click')
    await flushPromises()
    expect(mocks.syncActiveFactorsToEngine).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('已同步 1 个 ACTIVE 因子到引擎')

    await wrapper.findAll('button').find((b) => b.text() === '下架长期失效')!.trigger('click')
    await flushPromises()
    expect(mocks.deprecateStaleFactors).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('检查 1 个 ACTIVE，下架 0 个')
    wrapper.unmount()
  })
})
