/**
 * 量化研究页三态（B3-9 续）：交易渠道管理、归因分析、量化开发工作台
 * 读取失败显式错误块/重试；动作失败显式提示不静默吞错。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createPinia } from 'pinia'

const brokerApi = vi.hoisted(() => ({
  listSupported: vi.fn(), getChannels: vi.fn(), getTradeChannels: vi.fn(),
  listCredentials: vi.fn(), createCredential: vi.fn(), deactivateCredential: vi.fn(),
  getCredentialBalance: vi.fn(), getCredentialPositions: vi.fn(),
}))
const requestMock = vi.hoisted(() => ({ get: vi.fn() }))
const toolsApi = vi.hoisted(() => ({
  devEngineHealth: vi.fn(), selfCheckStrategy: vi.fn(), compileStrategy: vi.fn(), saveStrategy: vi.fn(),
  backtestHistory: vi.fn(), backtestDetail: vi.fn(),
}))
const quantApi = vi.hoisted(() => ({ getStrategy: vi.fn() }))
const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
const box = vi.hoisted(() => ({ confirm: vi.fn() }))
const rowsBox = ref<unknown[]>([])

vi.mock('@/api/modules/broker', () => ({ brokerApi }))
vi.mock('@/api/base', () => ({ default: requestMock }))
vi.mock('@/api/modules/quant-tools', () => toolsApi)
vi.mock('@/api/modules/quant', () => quantApi)
vi.mock('element-plus', async (orig) => ({ ...(await orig() as object), ElMessage: message, ElMessageBox: box }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }) }))
vi.mock('echarts/core', () => ({
  use: vi.fn(),
  init: vi.fn(() => ({ setOption: vi.fn(), clear: vi.fn(), resize: vi.fn(), dispose: vi.fn() })),
}))
vi.mock('echarts/charts', () => ({ LineChart: {}, HeatmapChart: {} }))
vi.mock('echarts/components', () => ({ GridComponent: {}, TooltipComponent: {}, LegendComponent: {}, VisualMapComponent: {} }))
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }))

import BrokerPage from '../broker/index.vue'
import AttributionPage from '../attribution/index.vue'
import DevStudioPage from '../dev-studio/index.vue'

const stubs = {
  PageHeader: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  DataTable: {
    props: ['data', 'loading'],
    watch: { data: { immediate: true, handler(v: unknown[]) { rowsBox.value = v || [] } } },
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StatusTag: true,
  NumberCell: { props: ['value'], template: '<span>{{ value }}</span>' },
  TablePrefsControl: true,
  ResultFields: true,
  ChartCard: { template: '<section class="chart-stub"><slot /></section>' },
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': {
    setup() { return { rowsBox } },
    template: '<div class="col-stub"><template v-if="rowsBox.length"><slot :row="rowsBox[0]" /></template></div>',
  },
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div><slot /></div>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { plugins: [createPinia()], stubs, directives: { loading: {} } } })

describe('B3-9 量化研究页错误态续', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('交易渠道管理：三类加载失败分别展示错误块，重试后恢复', async () => {
    brokerApi.listSupported.mockRejectedValueOnce(new Error('supported 500')).mockResolvedValueOnce(['relay'])
    brokerApi.getChannels.mockRejectedValueOnce(new Error('channels 500')).mockResolvedValueOnce([{ name: 'relay', available: true }])
    brokerApi.getTradeChannels.mockResolvedValueOnce({ ok: true, channels: [] })
    brokerApi.listCredentials.mockRejectedValueOnce(new Error('credentials 500')).mockResolvedValueOnce([{ credentialId: 1, brokerName: 'relay', isActive: true }])
    const w = mountPage(BrokerPage)
    await flushPromises()
    const blocks = w.findAll('.state-stub')
    expect(blocks).toHaveLength(3)
    expect(w.text()).toContain('券商渠道加载失败：supported 500')
    expect(w.text()).toContain('通道健康状态加载失败：channels 500')
    expect(w.text()).toContain('交易渠道凭证加载失败：credentials 500')
    for (const b of blocks) await b.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.find('.table-stub[data-count="1"]').exists()).toBe(true)
    w.unmount()
  })

  it('交易渠道管理：停用确认取消不再产生未处理拒绝，业务失败显式提示', async () => {
    brokerApi.listSupported.mockResolvedValue(['relay'])
    brokerApi.getChannels.mockResolvedValue([])
    brokerApi.getTradeChannels.mockResolvedValue({ ok: true, channels: [] })
    brokerApi.listCredentials.mockResolvedValue([{ credentialId: 7, brokerName: 'relay', isActive: true }])
    box.confirm.mockRejectedValueOnce('cancel').mockResolvedValueOnce('confirm')
    brokerApi.deactivateCredential.mockRejectedValueOnce(new Error('deactivate 500'))
    const w = mountPage(BrokerPage)
    await flushPromises()
    const deactivateBtn = w.findAll('.btn-stub').find((b) => b.text().includes('停用'))!
    await deactivateBtn.trigger('click')
    await flushPromises()
    expect(brokerApi.deactivateCredential).not.toHaveBeenCalled()
    await deactivateBtn.trigger('click')
    await flushPromises()
    expect(brokerApi.deactivateCredential).toHaveBeenCalledWith(7)
    expect(message.error).toHaveBeenCalledWith('停用失败：deactivate 500')
    w.unmount()
  })

  it('归因分析：排名/组合选项/差异矩阵失败显式提示，重试后可恢复', async () => {
    requestMock.get.mockImplementation((url: string) => {
      if (url === '/quant/attribution/ranking') {
        return requestMock.get.mock.calls.filter((c) => c[0] === url).length === 1
          ? Promise.reject(new Error('ranking 500'))
          : Promise.resolve({ data: { code: 200, data: [{ researcherId: 1, reportCount: 3, score: 88 }] } })
      }
      if (url === '/quant/portfolio/list') {
        return requestMock.get.mock.calls.filter((c) => c[0] === url).length === 1
          ? Promise.reject(new Error('portfolio 500'))
          : Promise.resolve({ data: { code: 200, data: [{ portfolioId: 1, portfolioName: '组合A' }] } })
      }
      if (url.startsWith('/quant/attribution/diff')) {
        return requestMock.get.mock.calls.filter((c) => c[0] === url).length === 1
          ? Promise.reject(new Error('diff 500'))
          : Promise.resolve({ data: { code: 200, data: { portfolios: ['A'], effects: ['E'], matrix: [[1]] } } })
      }
      return Promise.resolve({ data: { code: 200, data: [] } })
    })
    const w = mountPage(AttributionPage)
    await flushPromises()
    expect(w.text()).toContain('研究员排名加载失败：ranking 500')
    expect(w.text()).toContain('可选组合加载失败：portfolio 500')
    expect(w.text()).toContain('归因差异矩阵加载失败：diff 500')
    for (const b of w.findAll('.state-stub .btn-stub')) await b.trigger('click')
    const portfolioRetry = w.findAll('.btn-stub').find((b) => b.text().includes('重试') && b.element.closest('.alert-stub'))
    if (portfolioRetry) await portfolioRetry.trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.find('.table-stub[data-count="1"]').exists()).toBe(true)
    w.unmount()
  })

  it('开发工作台：回测历史失败展示错误块并可重试，健康检查失败可重试', async () => {
    toolsApi.devEngineHealth.mockRejectedValueOnce(new Error('engine down')).mockResolvedValueOnce({ data: { data: { connected: true, message: 'ok' } } })
    toolsApi.backtestHistory
      .mockRejectedValueOnce(new Error('history 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ taskId: 1, status: 'DONE' }] } } })
    const w = mountPage(DevStudioPage)
    await flushPromises()
    expect(w.text()).toContain('engine down')
    expect(w.text()).toContain('回测历史加载失败：history 500')
    const retry = w.findAll('.btn-stub').filter((b) => b.text().includes('重试'))
    for (const b of retry) await b.trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.text()).not.toContain('engine down')
    expect(w.find('.table-stub[data-count="1"]').exists()).toBe(true)
    w.unmount()
  })
})