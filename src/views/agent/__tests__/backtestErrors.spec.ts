/**
 * 回测页三态（B3-9）：本机策略/内置策略读取失败可见并可重试，不再静默显示“没有策略”。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

const localApi = vi.hoisted(() => ({
  fetchLocalKlines: vi.fn(),
  listLocalBacktestStrategies: vi.fn(),
  listLocalStrategies: vi.fn(),
  listLocalStrategyBacktests: vi.fn(),
  repairLocalRuntime: vi.fn(),
  runLocalCostDrag: vi.fn(),
  runLocalOverfit: vi.fn(),
  runLocalParamSweep: vi.fn(),
  runLocalPortfolioBacktest: vi.fn(),
  runLocalStrategyBacktest: vi.fn(),
  uploadLocalStrategyToCloud: vi.fn(),
}))
vi.mock('@/api/modules/local', () => localApi)
vi.mock('@/api/modules/quant', () => ({ getBacktest: vi.fn(), submitBacktest: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn().mockResolvedValue(undefined) }) }))

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus', () => ({
  ElMessage: message,
  ElMessageBox: { confirm: vi.fn(), alert: vi.fn() },
  ElLoading: { service: vi.fn(() => ({ close: vi.fn() })) },
}))

import BacktestView from '../BacktestView.vue'

const mountPage = () => shallowMount(BacktestView as never, {
  global: {
    stubs: {
      'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
      'el-select': { template: '<div><slot /></div>' },
      'el-option': true,
      'el-input': true,
      'el-input-number': true,
      'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
      'el-dialog': true,
      'el-drawer': true,
      'el-tabs': true,
      'el-tab-pane': true,
      'el-tag': true,
      'el-tooltip': true,
      'el-table': { template: '<div><slot /></div>' },
      'el-text': { template: '<span><slot /></span>' },
      'el-empty': true,
      'el-radio-group': { template: '<div><slot /></div>' },
      'el-radio': { template: '<span><slot /></span>' },
      'el-checkbox': { template: '<span><slot /></span>' },
      'el-skeleton': true,
      'el-card': { template: '<div><slot /></div>' },
      'el-table-column': true,
      'el-progress': true,
      'el-divider': true,
      'el-icon': { template: '<i><slot /></i>' },
    },
  },
})

describe('回测页策略列表加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('本机策略与内置策略读取失败均展示错误与重试，重试后恢复策略列表', async () => {
    localApi.listLocalStrategies
      .mockRejectedValueOnce(new Error('engine down'))
      .mockResolvedValueOnce({ items: [{ id: 's1', name: '双均线', status: 'ready' }] })
    localApi.listLocalStrategyBacktests.mockResolvedValue({ items: [] })
    localApi.listLocalBacktestStrategies
      .mockRejectedValueOnce(new Error('engine down'))
      .mockResolvedValueOnce({ strategies: ['ma_cross'] })
    const w = mountPage()
    await flushPromises()
    expect(w.text()).toContain('本机策略读取失败：engine down')
    expect(w.text()).toContain('内置策略列表读取失败：engine down')
    const retryButtons = w.findAll('.hist-error .btn-stub')
    expect(retryButtons).toHaveLength(2)
    for (const btn of retryButtons) await btn.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('读取失败')
    expect(w.text()).toContain('为 双均线 回测')
    w.unmount()
  })
})