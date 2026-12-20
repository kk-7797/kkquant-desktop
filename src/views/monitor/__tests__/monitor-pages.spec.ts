/**
 * 监控四页三态补齐（B3-9）：加载失败时必须展示可重试错误块，而不是空白表/未处理异常；
 * 重试成功后错误块消失并恢复真实数据渲染。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listServices: vi.fn(),
  offlineService: vi.fn(),
  listOnline: vi.fn(),
  forceLogout: vi.fn(),
  countOnline: vi.fn(),
  listOperlog: vi.fn(),
  deleteOperlog: vi.fn(),
  cleanOperlog: vi.fn(),
  listLogininfor: vi.fn(),
  deleteLogininfor: vi.fn(),
  cleanLogininfor: vi.fn(),
  getServerMonitor: vi.fn(),
  getDbMonitor: vi.fn(),
  getCacheMonitor: vi.fn(),
  clearCache: vi.fn(),
  getService: vi.fn(),
}))
vi.mock('@/api/modules/monitor', () => api)

const marketApi = vi.hoisted(() => ({
  getMarketHealth: vi.fn(),
  getMarketSnapshot: vi.fn(),
  getMarketIngestStats: vi.fn(),
  triggerMarketSync: vi.fn(),
  extractMarketSnapshotList: (res: any) => res?.data?.data?.items ?? [],
}))
vi.mock('@/api/modules/market', () => marketApi)

const flowApi = vi.hoisted(() => ({
  listOrderLogs: vi.fn(),
  listFillLogs: vi.fn(),
}))
vi.mock('@/api/modules/quant-trade-flow', () => flowApi)

const request = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('@/api/base', () => ({ default: request }))

const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('element-plus', () => ({ ElMessage: message, ElMessageBox: { confirm: vi.fn() } }))

import DataMonitor from '../data/index.vue'
import OnlineMonitor from '../online/index.vue'
import OperlogMonitor from '../operlog/index.vue'
import LogininforMonitor from '../logininfor/index.vue'
import ServerMonitor from '../server/index.vue'
import OrderFlowMonitor from '../order-flow/index.vue'
import PrometheusMonitor from '../prometheus/index.vue'
import PerformanceMonitor from '../performance/index.vue'
import CacheMonitor from '../cache/index.vue'
import RegistryMonitor from '../registry/index.vue'
import MarketCenterMonitor from '../market-center/index.vue'
import RealtimeQuoteMonitor from '../realtime-quote/index.vue'

const stubs = {
  PageHeader: { props: ['title'], template: '<header class="header-stub">{{ title }}</header>' },
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="card-stub"><slot /></section>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StatCard: { props: ['label', 'value'], template: '<span class="stat-stub">{{ label }}:{{ value }}</span>' },
  StatusTag: { props: ['status'], template: '<span class="tag-stub" />' },
  PaginationBar: true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  'el-card': { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-date-picker': true,
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-row': { template: '<div class="row-stub"><slot /></div>' },
  'el-col': { props: ['span'], template: '<div class="col-stub"><slot /></div>' },
  'el-progress': { props: ['percentage'], template: '<div class="progress-stub" />' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-empty': { props: ['description'], template: '<div class="empty-stub">{{ description }}</div>' },
  'el-descriptions': { template: '<div class="desc-stub"><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div class="desc-item"><slot /></div>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-table': { props: ['data'], template: '<div class="el-table-stub" :data-count="(data || []).length"><slot /></div>' },
  'el-switch': true,
  FilterBar: { template: '<div class="filter-stub"><slot /></div>' },
  'el-tabs': { template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { template: '<div class="pane-stub"><slot /></div>' },
  'el-form-item': { template: '<div><slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('监控页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('数据中心监控：失败显示错误块，重试成功后渲染服务列表', async () => {
    api.listServices.mockRejectedValueOnce(new Error('nacos offline')).mockResolvedValueOnce({
      data: { data: [{ id: 'svc-1', name: 'quant-engine', instances: 2, healthStatus: 'UP' }] },
    })
    const w = mountPage(DataMonitor)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('服务列表加载失败：nacos offline')
    expect(message.error).toHaveBeenCalledTimes(1)

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(w.text()).toContain('服务总数:1')
    w.unmount()
  })

  it('在线用户：接口失败不再抛出未处理异常，错误块重试成功恢复会话与在线数', async () => {
    api.listOnline.mockRejectedValueOnce(new Error('gateway timeout')).mockResolvedValueOnce({
      data: { data: [{ userName: 'admin', ipaddr: '10.0.0.1' }] },
    })
    api.countOnline.mockRejectedValueOnce(new Error('gateway timeout')).mockResolvedValueOnce({
      data: { data: 7 },
    })
    const w = mountPage(OnlineMonitor)
    await flushPromises()
    expect(w.text()).toContain('在线用户加载失败：gateway timeout')
    expect(w.text()).toContain('当前在线:0')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(w.text()).toContain('当前在线:7')
    w.unmount()
  })

  it('操作日志：失败清空列表并展示错误块，重试后恢复记录与总数', async () => {
    api.listOperlog.mockRejectedValueOnce(new Error('db down')).mockResolvedValueOnce({
      data: { data: { records: [{ logId: 1, module: 'strategy', operation: '新增', status: 0, executionTime: 20 }], total: 1 } },
    })
    const w = mountPage(OperlogMonitor)
    await flushPromises()
    expect(w.text()).toContain('操作日志加载失败：db down')
    expect(w.text()).toContain('日志总数:0')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(w.text()).toContain('日志总数:1')
    expect(w.text()).toContain('本页成功:1')
    w.unmount()
  })

  it('登录日志：失败展示错误块且提示，重试后恢复记录', async () => {
    api.listLogininfor.mockRejectedValueOnce(new Error('forbidden')).mockResolvedValueOnce({
      data: { data: { records: [{ infoId: 1, loginName: 'qink', ipaddr: '10.0.0.2', status: '0' }], total: 3 } },
    })
    const w = mountPage(LogininforMonitor)
    await flushPromises()
    expect(w.text()).toContain('登录日志加载失败：forbidden')
    expect(message.error).toHaveBeenCalled()

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(w.text()).toContain('日志总数:3')
    w.unmount()
  })

  it('服务器监控：失败展示可重试错误块，重试成功后渲染 CPU 与磁盘', async () => {
    api.getServerMonitor.mockRejectedValueOnce(new Error('actuator 503')).mockResolvedValueOnce({
      data: { data: { cpu: { cpuCount: 8, systemCpuLoad: '12.5' }, jvm: { heapUsage: '30' }, os: { computerName: 'node-1' }, disk: [{ diskName: 'C:/' }] } },
    })
    const w = mountPage(ServerMonitor)
    await flushPromises()
    expect(w.text()).toContain('服务器监控加载失败：actuator 503')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('node-1')
    expect(w.find('.el-table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('订单流监控：失败清空并展示错误块，重试恢复当前 Tab 流水', async () => {
    flowApi.listOrderLogs.mockRejectedValueOnce(new Error('rpc down')).mockResolvedValueOnce({
      data: { data: { records: [{ orderLogId: 'o-1', symbol: '600000' }], total: 1 } },
    })
    const w = mountPage(OrderFlowMonitor)
    await flushPromises()
    expect(w.text()).toContain('订单流加载失败：rpc down')
    expect(message.error).toHaveBeenCalled()
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('Prometheus 监控：拉取失败展示错误块与提示，重试成功后显示指标文本', async () => {
    request.get.mockRejectedValueOnce(new Error('boom')).mockResolvedValueOnce({ data: 'jvm_memory_used_bytes 1024\n' })
    const w = mountPage(PrometheusMonitor)
    await flushPromises()
    expect(w.text()).toContain('Prometheus 指标加载失败：boom')
    expect(message.error).toHaveBeenCalled()
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('pre.metrics').text()).toContain('jvm_memory_used_bytes 1024')
    w.unmount()
  })

  it('性能监控：任一子接口失败不再抛出未处理异常，重试成功后恢复指标', async () => {
    api.getServerMonitor.mockResolvedValue({ data: { data: { cpu: { systemCpuLoad: '12.5', osName: 'node-perf' }, jvm: { heapUsage: '30' }, disk: [] } } })
    api.getDbMonitor.mockResolvedValue({ data: { data: { pool: { usageRate: '10' } } } })
    api.getCacheMonitor
      .mockRejectedValueOnce(new Error('redis down'))
      .mockResolvedValueOnce({ data: { data: { redis_version: '7.2.4', used_memory_human: '2M' } } })
    const w = mountPage(PerformanceMonitor)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('性能监控加载失败：redis down')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('7.2.4')
    w.unmount()
  })

  it('缓存监控：失败显示错误块并隐藏指标卡，重试成功后恢复', async () => {
    api.getCacheMonitor
      .mockRejectedValueOnce(new Error('redis refused'))
      .mockResolvedValueOnce({ data: { data: { redis_version: '7.2.4', used_memory_human: '2M' } } })
    const w = mountPage(CacheMonitor)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('缓存监控加载失败：redis refused')
    expect(w.find('.desc-stub').exists()).toBe(false)

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('7.2.4')
    w.unmount()
  })

  it('注册中心：失败时以错误块替代空表，重试成功后恢复服务列表', async () => {
    api.listServices
      .mockRejectedValueOnce(new Error('nacos 503'))
      .mockResolvedValueOnce({ data: { data: [{ id: 'svc-1', name: 'quant-engine', instances: 2, healthStatus: 'UP' }] } })
    const w = mountPage(RegistryMonitor)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('服务注册中心加载失败：nacos 503')
    expect(w.find('.table-stub').exists()).toBe(false)

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('行情数据中心：健康接口失败展示错误块，重试成功后恢复数据源', async () => {
    marketApi.getMarketHealth
      .mockRejectedValueOnce(new Error('market down'))
      .mockResolvedValueOnce({ data: { data: { sources: [{ source: 'ks', connected: true }] } } })
    marketApi.getMarketSnapshot.mockResolvedValue({ data: { data: { items: [] } } })
    const w = mountPage(MarketCenterMonitor)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('行情数据中心加载失败：market down')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('ks')
    w.unmount()
  })

  it('实时行情监控：健康接口失败展示错误块，重试成功后恢复行情源', async () => {
    marketApi.getMarketHealth
      .mockRejectedValueOnce(new Error('quote timeout'))
      .mockResolvedValueOnce({ data: { data: { sources: [{ source: 'ks', connected: true }] } } })
    marketApi.getMarketSnapshot.mockResolvedValue({ data: { data: { items: [] } } })
    marketApi.getMarketIngestStats.mockResolvedValue({ data: { data: { ingested: 10 } } })
    const w = mountPage(RealtimeQuoteMonitor)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('实时行情监控加载失败：quote timeout')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('ks')
    w.unmount()
  })

  it('实时行情监控：入库统计失败显式告警，重试后恢复', async () => {
    marketApi.getMarketHealth.mockResolvedValue({ data: { data: { sources: [{ source: 'ks', connected: true }] } } })
    marketApi.getMarketSnapshot.mockResolvedValue({ data: { data: { items: [] } } })
    marketApi.getMarketIngestStats
      .mockRejectedValueOnce(new Error('ingest 500'))
      .mockResolvedValueOnce({ data: { data: { ingested: 10 } } })
    const w = mountPage(RealtimeQuoteMonitor)
    await flushPromises()
    expect(w.text()).toContain('入库统计读取失败：ingest 500')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('入库统计读取失败')
    expect(w.text()).toContain('10')
    w.unmount()
  })
})