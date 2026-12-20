/**
 * 量化研究页三态（B3-9 续）：pip 包管理、投资组合、深度对比（股票池选择）
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const toolsApi = vi.hoisted(() => ({
  listInstalledPackages: vi.fn(), uninstallPackages: vi.fn(), installPackages: vi.fn(),
  packageHistory: vi.fn(), packageWhitelist: vi.fn(), packageBlacklist: vi.fn(),
}))
const requestMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const compareApi = vi.hoisted(() => ({ compareTickers: vi.fn() }))
const poolApi = vi.hoisted(() => ({ listStockPools: vi.fn(), addTickers: vi.fn() }))
const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))

vi.mock('@/api/modules/quant-tools', () => toolsApi)
vi.mock('@/api/base', () => ({ default: requestMock }))
vi.mock('@/api/modules/quant-compare-ticker', () => compareApi)
vi.mock('@/api/modules/quant-stock-pool', () => poolApi)
vi.mock('element-plus', async (orig) => ({ ...(await orig() as object), ElMessage: message }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('echarts/core', () => ({
  use: vi.fn(),
  init: vi.fn(() => ({ setOption: vi.fn(), clear: vi.fn(), resize: vi.fn(), dispose: vi.fn() })),
}))
vi.mock('echarts/charts', () => ({ LineChart: {} }))
vi.mock('echarts/components', () => ({ GridComponent: {}, TooltipComponent: {}, LegendComponent: {}, DataZoomComponent: {} }))
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }))
vi.mock('@/views/quant/compare-ticker/components/CompareTickerCharts.vue', () => ({ default: { template: '<div class="charts-stub" />' } }))

import PackagesPage from '../packages/index.vue'
import PortfolioPage from '../portfolio/index.vue'
import CompareTickerPage from '../compare-ticker/index.vue'

const tableRows = ref<unknown[]>([])

const stubs = {
  TitleArea: { props: ['title'], template: '<header>{{ title }}</header>' },
  PageHeader: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  ChartCard: { props: ['empty', 'title'], template: '<section class="chart-stub">{{ title }}<slot name="actions" /><slot /></section>' },
  DataTable: {
    props: ['data', 'loading'],
    emits: ['current-change'],
    watch: { data: { immediate: true, handler(v: unknown[]) { tableRows.value = v || [] } } },
    template: '<div class="table-stub" :data-count="(data || []).length"><button class="select-row" @click="$emit(\'current-change\', (data || [])[0])">select</button><slot /></div>',
  },
  CompareTickerCharts: true,
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': {
    setup() { return { tableRows } },
    template: '<div class="col-stub"><template v-if="tableRows.length"><slot :row="tableRows[0]" /></template></div>',
  },
  'el-card': { template: '<section class="card-stub"><slot name="header" /><slot /></section>' },
  'el-tag': { template: '<span><slot /></span>' },
  'el-divider': true,
  'el-input': { props: ['modelValue'], emits: ['update:modelValue'], template: '<textarea @input="$emit(\'update:modelValue\', $event.target.value)" />' },
  'el-input-number': true,
  'el-select': true,
  'el-option': true,
  'el-dialog': { template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>' },
  'el-drawer': { template: '<div class="drawer-stub"><slot /><slot name="footer" /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-text': { template: '<span><slot /></span>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('B3-9 量化研究数据页错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('pip 包管理：已安装/历史加载失败显示错误块可重试，安装/卸载失败显式提示', async () => {
    toolsApi.listInstalledPackages.mockRejectedValueOnce(new Error('installed 500')).mockResolvedValueOnce({ data: { data: [{ name: 'numpy', packageName: 'numpy' }] } })
    toolsApi.packageHistory.mockRejectedValueOnce(new Error('history 500')).mockResolvedValueOnce({ data: { data: [{ name: 'numpy', action: 'INSTALL' }] } })
    toolsApi.packageWhitelist.mockRejectedValueOnce(new Error('whitelist 500')).mockResolvedValueOnce({ data: { data: ['pandas'] } })
    toolsApi.packageBlacklist.mockResolvedValue({ data: { data: [] } })
    const w = mountPage(PackagesPage)
    await flushPromises()
    expect(w.text()).toContain('已安装包加载失败：installed 500')
    expect(w.text()).toContain('安装/卸载历史加载失败：history 500')
    expect(w.text()).toContain('白名单/黑名单加载失败：whitelist 500')
    for (const b of w.findAll('.state-stub .btn-stub')) await b.trigger('click')
    const metaRetry = w.findAll('.btn-stub').find((b) => b.text().includes('重试') && b.element.closest('.alert-stub'))
    if (metaRetry) await metaRetry.trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.find('.table-stub[data-count="1"]').exists()).toBe(true)
    // 卸载失败显式提示
    toolsApi.uninstallPackages.mockRejectedValueOnce(new Error('uninstall 500'))
    const installBtn = w.findAll('.btn-stub').filter((b) => b.text().includes('卸载')).at(-1)!
    await installBtn.trigger('click')
    await flushPromises()
    expect(toolsApi.uninstallPackages).toHaveBeenCalledWith(['numpy'])
    expect(message.error).toHaveBeenCalledWith('卸载失败：uninstall 500')
    w.unmount()
  })

  it('投资组合：列表与净值失败不再伪装成空数据，重试后恢复', async () => {
    requestMock.get.mockImplementation((url: string) => {
      if (url === '/quant/portfolio/list') {
        return requestMock.get.mock.calls.filter((c) => c[0] === url).length === 1
          ? Promise.reject(new Error('list 500'))
          : Promise.resolve({ data: { code: 200, data: [{ portfolioId: 1, portfolioName: '组合A', benchmark: '000300.SH' }] } })
      }
      if (url.includes('/nav')) {
        return requestMock.get.mock.calls.filter((c) => c[0] === url).length === 1
          ? Promise.reject(new Error('nav 500'))
          : Promise.resolve({ data: { code: 200, data: [{ tradeDate: '2026-12-19', nav: 1.1, excessReturn: 0.02 }] } })
      }
      return Promise.resolve({ data: { code: 200, data: [] } })
    })
    const w = mountPage(PortfolioPage)
    await flushPromises()
    expect(w.text()).toContain('组合列表加载失败：list 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    await w.find('.select-row').trigger('click')
    await flushPromises()
    expect(w.text()).toContain('组合净值加载失败：nav 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    w.unmount()
  })

  it('深度对比：股票池列表读取失败在抽屉内显式提示并可重试', async () => {
    compareApi.compareTickers.mockResolvedValue({
      data: { data: { tickers: ['600519.SH', '000858.SZ'], diffMatrix: { dimensions: ['price'] }, snapshots: [] } },
    })
    poolApi.listStockPools.mockRejectedValueOnce(new Error('pools 500')).mockResolvedValueOnce({ data: { data: [{ poolId: 1, poolName: '核心池' }] } })
    const w = mountPage(CompareTickerPage)
    await w.find('textarea').setValue('600519.SH\n000858.SZ')
    const startBtn = w.findAll('.btn-stub').find((b) => b.text().includes('开始对比'))!
    await startBtn.trigger('click')
    await flushPromises()
    const poolBtn = w.findAll('.btn-stub').find((b) => b.text().includes('加入股票池'))!
    await poolBtn.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('股票池列表加载失败：pools 500')
    const retry = w.find('.alert-stub .btn-stub')
    await retry.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('股票池列表加载失败')
    w.unmount()
  })
})