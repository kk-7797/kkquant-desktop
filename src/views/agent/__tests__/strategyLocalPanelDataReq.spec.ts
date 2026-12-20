/**
 * 策略「数据需求」展示与编辑（KKQ-IMP-DATA-002 P1/P2）。
 *
 * 锁三件事：
 * 1. 能力名必须说人话（日线 / 板块成分），不把 `sector.member` 这种 ID 直接甩给用户；
 * 2. 缺失能力红标，可选的缺失黄标；
 * 3. 编辑器里日线锁定不可取消；把运行时投递不了的能力勾成"必需"时立刻提示会被拦下，
 *    涨停池/证券画像已能投递，不应误报；保存时按 required/optional 生成 manifest
 *    （保留原有其它字段）。
 */
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  createRouter: () => ({
    push: pushMock,
    replace: vi.fn(),
    beforeEach: vi.fn(),
    afterEach: vi.fn(),
    onError: vi.fn(),
    addRoute: vi.fn(),
    getRoutes: () => [],
    resolve: () => ({ href: '/' })
  }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({})
}))

vi.mock('@/router', () => ({
  default: { push: pushMock, replace: vi.fn(), beforeEach: vi.fn(), afterEach: vi.fn() },
  router: { push: pushMock, replace: vi.fn(), beforeEach: vi.fn(), afterEach: vi.fn() }
}))

const listLocalStrategies = vi.fn()
const listLocalStrategyVersions = vi.fn()
const updateReq = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalDraftClarifyError: class LocalDraftClarifyError extends Error {},
  diffLocalStrategyVersions: vi.fn(),
  draftLocalStrategy: vi.fn(),
  explainLocalBacktest: vi.fn(),
  listLocalStrategies: (...a: unknown[]) => listLocalStrategies(...a),
  listLocalStrategyVersions: (...a: unknown[]) => listLocalStrategyVersions(...a),
  rollbackLocalStrategy: vi.fn(),
  rollbackLocalStrategyItems: vi.fn(),
  runLocalStrategyBacktest: vi.fn(),
  saveLocalStrategyDraft: vi.fn()
}))

vi.mock('@/api/modules/data-capability', () => ({
  updateStrategyDataRequirements: (...a: unknown[]) => updateReq(...a)
}))

vi.mock('@/utils/strategy-data-check', () => ({
  preflightStrategyData: vi.fn(async () => ({}))
}))

// 能力状态：日线可用，板块成分缺失（后端 unsupported），用于验证红标文案
vi.mock('@/composables/useCapabilitySummary', () => {
  const caps = [
    { id: 'bar.daily', label: '日线', planned: false, status: 'ok' },
    { id: 'limit.pool', label: '涨停池', planned: false, status: 'ok' },
    { id: 'sector.member', label: '板块成分', planned: false, status: 'absent' }
  ]
  const statusMap: Record<string, string> = {
    'bar.daily': 'ok',
    'limit.pool': 'ok',
    'sector.member': 'absent'
  }
  return {
    useCapabilitySummary: () => ({
      capabilities: { value: caps },
      ensure: vi.fn(async () => {}),
      statusOf: (id: string) => statusMap[id]
    })
  }
})

import StrategyLocalPanel from '@/views/agent/components/StrategyLocalPanel.vue'

function strategy(overrides: Record<string, unknown> = {}) {
  return {
    id: 's-1',
    name: '板块轮动',
    description: '',
    status: 'verified',
    version: 2,
    explanation: '板块效应',
    tags: ['local-ai'],
    source: 'octap',
    created_at: '2026-11-18T09:00:00',
    updated_at: '2026-11-18T09:10:00',
    params: {},
    code: 'def generate_signal(df, params):\n    return 0',
    data_requirements: {
      inferred: false,
      historyBars: 120,
      adjust: 'none',
      required: ['bar.daily', 'sector.member'],
      optional: []
    },
    ...overrides
  }
}

async function mountPanel(items: unknown[]) {
  listLocalStrategies.mockResolvedValue({ items })
  listLocalStrategyVersions.mockResolvedValue({ items: [] })
  const wrapper = mount(StrategyLocalPanel, {
    global: { plugins: [ElementPlus], stubs: { StrategyExplainCard: true } }
  })
  await flushPromises()
  // 选中策略：版本对照面板才有内容
  await wrapper.find('select.select').setValue('s-1')
  await flushPromises()
  return wrapper
}

describe('策略数据需求（中文名 / 红标 / 编辑器）', () => {
  beforeEach(() => {
    listLocalStrategies.mockReset()
    listLocalStrategyVersions.mockReset()
    updateReq.mockReset()
    updateReq.mockResolvedValue({ strategy: {}, dataCheck: { summary: '必需数据齐', blocked: false } })
  })

  it('能力名显示中文，缺失能力用红标并带状态提示', async () => {
    const wrapper = await mountPanel([strategy()])
    const tags = wrapper.findAll('.req-row .el-tag')
    const texts = tags.map((t) => t.text())
    expect(texts).toContain('日线')
    expect(texts).toContain('板块成分')
    expect(texts.join(' ')).not.toContain('sector.member')

    const sectorTag = tags.find((t) => t.text().includes('板块成分'))
    expect(sectorTag?.classes()).toContain('el-tag--danger')

    // 策略列表顶部要有缺数据汇总，不能只靠用户逐个点开才知道
    const gap = wrapper.find('.strategy-gap')
    expect(gap.exists()).toBe(true)
    expect(gap.text()).toContain('1 份策略缺必需数据')
    expect(gap.text()).toContain('板块成分')
  })

  it('编辑器：日线锁定，非日线"必需"给出拦截提示', async () => {
    const wrapper = await mountPanel([strategy()])

    // 点「编辑」进入编辑态
    const editBtn = wrapper.findAll('button').find((b) => b.text() === '编辑')
    expect(editBtn).toBeTruthy()
    await editBtn!.trigger('click')
    await flushPromises()

    expect(wrapper.find('.req-editor').exists()).toBe(true)
    // 日线那行整组 radio 禁用（运行时唯一会投递的能力，不允许取消）
    const dailyRow = wrapper.findAll('.req-editor-row').find((r) => r.text().includes('bar.daily'))
    const dailyInputs = dailyRow!.findAll('input[type="radio"]')
    expect(dailyInputs.length).toBeGreaterThan(0)
    expect(dailyInputs.every((i) => i.attributes('disabled') !== undefined)).toBe(true)
    // 其它能力不禁用
    const sectorRow = wrapper.findAll('.req-editor-row').find((r) => r.text().includes('sector.member'))
    expect(sectorRow!.findAll('input[type="radio"]').some((i) => i.attributes('disabled') === undefined)).toBe(true)
    expect(sectorRow!.text()).toContain('运行时不可投递')
    const limitRow = wrapper.findAll('.req-editor-row').find((r) => r.text().includes('limit.pool'))
    expect(limitRow!.text()).not.toContain('运行时不可投递')
    // 板块成分被声明为必需 → 提示会被运行时拦下
    expect(wrapper.find('.req-editor-warn').text()).toContain('板块成分')
    expect(wrapper.find('.req-editor-warn').text()).toContain('DATA_RUNTIME_UNSUPPORTED')
  })

  it('运行时已投递的涨停池标必需时，不误报 DATA_RUNTIME_UNSUPPORTED', async () => {
    const wrapper = await mountPanel([
      strategy({
        data_requirements: {
          inferred: false,
          historyBars: 120,
          adjust: 'none',
          required: ['bar.daily', 'limit.pool'],
          optional: ['sector.member']
        }
      })
    ])

    const editBtn = wrapper.findAll('button').find((b) => b.text() === '编辑')
    await editBtn!.trigger('click')
    await flushPromises()

    expect(wrapper.find('.req-editor-warn').exists()).toBe(false)
    expect(wrapper.text()).toContain('涨停池、证券画像、A 股目录可直接投递')
  })

  it('保存只覆盖 required/optional，并保留 historyBars 等原字段', async () => {
    const wrapper = await mountPanel([strategy()])
    const editBtn = wrapper.findAll('button').find((b) => b.text() === '编辑')
    await editBtn!.trigger('click')
    await flushPromises()

    const saveBtn = wrapper.findAll('button').find((b) => b.text() === '保存')
    expect(saveBtn).toBeTruthy()
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(updateReq).toHaveBeenCalledTimes(1)
    const [sid, manifest] = updateReq.mock.calls[0] as [string, Record<string, unknown>]
    expect(sid).toBe('s-1')
    expect(manifest.required).toEqual(['bar.daily', 'sector.member'])
    expect(manifest.optional).toEqual([])
    // 原有字段不能被重置
    expect(manifest.historyBars).toBe(120)
    expect(manifest.adjust).toBe('none')
  })

  it('本地策略列表加载失败不伪装成空态，重试后恢复', async () => {
    listLocalStrategies.mockReset()
    listLocalStrategies.mockRejectedValueOnce(new Error('local 500')).mockResolvedValueOnce({ items: [strategy()] })
    listLocalStrategyVersions.mockReset().mockResolvedValue({ items: [] })
    const wrapper = mount(StrategyLocalPanel, {
      global: { plugins: [ElementPlus], stubs: { StrategyExplainCard: true } }
    })
    await flushPromises()
    expect(wrapper.text()).toContain('本地策略加载失败：local 500')
    expect(wrapper.text()).not.toContain('还没有本地策略')
    const retry = wrapper.findAll('button').find((b) => b.text() === '重试')
    expect(retry).toBeTruthy()
    await retry!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('本地策略加载失败')
    expect(wrapper.find('select.select').text()).toContain('板块轮动')
    wrapper.unmount()
  })

  it('横截面开关会强制声明 A 股目录，并清空 symbols 走本机目录', async () => {
    const wrapper = await mountPanel([strategy()])
    const editBtn = wrapper.findAll('button').find((b) => b.text() === '编辑')
    await editBtn!.trigger('click')
    await flushPromises()

    await wrapper.find('.req-editor-cross input[type="checkbox"]').setValue(true)
    await flushPromises()
    const saveBtn = wrapper.findAll('button').find((b) => b.text() === '保存')
    await saveBtn!.trigger('click')
    await flushPromises()

    const [, manifest] = updateReq.mock.calls[0] as [string, Record<string, unknown>]
    expect(manifest.crossSection).toBe(true)
    expect(manifest.required).toContain('universe.cn')
    expect(manifest.universe).toEqual({ kind: 'list', symbols: [], limit: 50 })
  })
})
