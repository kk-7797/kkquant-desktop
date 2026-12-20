import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getInstanceList: vi.fn(),
  resumeInstance: vi.fn(),
  stopInstance: vi.fn(),
  pauseInstance: vi.fn(),
  deleteInstance: vi.fn(),
}))
const pushMock = vi.hoisted(() => vi.fn())
const streamMock = vi.hoisted(() => ({
  status: { value: 'connected' },
  subscribeInstanceStatus: vi.fn(),
  subscribeHeartbeat: vi.fn(),
}))
const marketMock = vi.hoisted(() => ({
  marketStateText: { value: '' },
  marketStateTextClass: { value: '' },
  marketStateRowClass: { value: '' },
  loadMarketStates: vi.fn(),
}))

vi.mock('@/api/modules/quant', () => api)
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ push: pushMock }) }))
vi.mock('@/composables/useQuantStream', () => ({
  useQuantStream: () => streamMock,
  INSTANCE_STATUS_TEXT: {},
  INSTANCE_STATUS_TYPE: {},
}))
vi.mock('@/views/quant/instance/composables/useMarketStates', async () => {
  const { ref } = await import('vue')
  return {
    useMarketStates: () => ({ ...marketMock, marketStatesError: ref('') }),
  }
})
vi.mock('@/views/quant/instance/composables/useStartDialog', async () => {
  const { ref, reactive, computed } = await import('vue')
  return {
    useStartDialog: () => ({
      showStartDialog: ref(false),
      startingNew: ref(false),
      startForm: reactive({ strategyId: undefined, accountId: '', initialCapital: 100000, remark: '' }),
      startDialog: reactive({
        configStatus: null,
        statusLoading: false,
        canStart: false,
        quotaExceeded: false,
        duplicateInstance: false,
        bindingIncomplete: true,
        channel: '',
        channelReady: false,
        gateBlockers: [],
        gateLoading: false,
      }),
      publishedStrategies: ref([]),
      publishedStrategiesError: ref(''),
      selectedStrategyVersion: computed(() => ''),
      relayAccounts: ref([]),
      relayAccountsLoading: ref(false),
      relayAccountsError: ref(''),
      configStatusError: ref(''),
      showConfirmDialog: ref(false),
      confirmTarget: ref(null),
      recomputeStartDialogCanStart: vi.fn(),
      loadStartDialogConfigStatus: vi.fn(),
      onStartDialogOpen: vi.fn(),
      loadPublishedStrategies: vi.fn().mockResolvedValue(undefined),
      loadRelayAccounts: vi.fn().mockResolvedValue(undefined),
      onStrategyChange: vi.fn(),
      handleStartNew: vi.fn(),
      confirmStart: vi.fn(),
    }),
  }
})
vi.mock('@/views/quant/instance/composables/useSignalDrawer', async () => {
  const { ref } = await import('vue')
  return {
    useSignalDrawer: () => ({
      signalDrawerVisible: ref(false),
      drawerInstance: ref(null),
      drawerSignals: ref([]),
      drawerTraces: ref([]),
      drawerTraceError: ref(''),
      traceActiveTab: ref('signals'),
      openSignalDrawer: vi.fn(),
      reloadDrawerTrace: vi.fn(),
      closeSignalDrawer: vi.fn(),
    }),
  }
})
vi.mock('@/views/quant/instance/composables/useLogDrawer', async () => {
  const { ref } = await import('vue')
  return {
    useLogDrawer: () => ({
      logDrawerVisible: ref(false),
      logDrawerInstance: ref(null),
      engineLogs: ref([]),
      logError: ref(''),
      logLevel: ref('INFO'),
      includePublicLogs: ref(false),
      logContainer: ref(null),
      openLogDrawer: vi.fn(),
      closeLogDrawer: vi.fn(),
      resetEngineLogs: vi.fn(),
      loadEngineLogs: vi.fn(),
    }),
  }
})

import InstancePage from '../index.vue'

const stubs = {
  BreadcrumbNav: true,
  PageHeader: {
    props: ['title'],
    template: '<div class="title-area">{{ title }}<slot name="actions" /></div>',
  },
  InstanceOverviewCharts: true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  InstanceCard: {
    props: ['inst'],
    template: '<div class="card-stub">{{ inst.instanceId }}</div>',
  },
  StartInstanceDialog: true,
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  ConfirmStartDialog: true,
  SignalRecordDrawer: true,
  RunLogDrawer: true,
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
}

function pageBody() {
  return mount(InstancePage, {
    global: { stubs, directives: { permission: {} } },
  })
}

describe('实盘实例页：挂载、空态与异常态', () => {
  beforeEach(() => {
    api.getInstanceList.mockReset().mockResolvedValue({ data: { data: { records: [] } } })
    api.resumeInstance.mockReset()
    api.stopInstance.mockReset()
    api.pauseInstance.mockReset()
    api.deleteInstance.mockReset()
    pushMock.mockReset()
    streamMock.subscribeInstanceStatus.mockReset()
    streamMock.subscribeHeartbeat.mockReset()
    marketMock.loadMarketStates.mockReset().mockResolvedValue(undefined)
  })

  it('空列表展示空态与两个出口，不渲染实例卡片', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.getInstanceList).toHaveBeenCalledWith({ pageSize: 100 })
    expect(wrapper.find('.state-stub').attributes('data-type')).toBe('empty')
    expect(wrapper.text()).toContain('暂无运行实例')
    expect(wrapper.text()).toContain('去发布策略')
    expect(wrapper.text()).toContain('策略开发')
    expect(wrapper.findAll('.card-stub')).toHaveLength(0)
    wrapper.unmount()
  })

  it('请求未完成时显示加载遮罩，完成后收起', async () => {
    let resolveList: (value: unknown) => void = () => {}
    api.getInstanceList.mockReturnValueOnce(
      new Promise((resolve) => { resolveList = resolve })
    )
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.find('.loading-mask').exists()).toBe(true)

    resolveList({ data: { data: { records: [] } } })
    await flushPromises()
    expect(wrapper.find('.loading-mask').exists()).toBe(false)
    expect(wrapper.text()).toContain('暂无运行实例')
    wrapper.unmount()
  })

  it('有实例时渲染卡片并订阅状态/心跳，同时在后台拉行情状态', async () => {
    api.getInstanceList.mockResolvedValueOnce({
      data: { data: { records: [{ instanceId: 'inst-9', strategyId: 7, status: 'RUNNING' }] } },
    })
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.find('.card-stub').text()).toBe('inst-9')
    expect(streamMock.subscribeInstanceStatus).toHaveBeenCalledWith('inst-9', expect.any(Function))
    expect(streamMock.subscribeHeartbeat).toHaveBeenCalledWith('inst-9', expect.any(Function))
    expect(marketMock.loadMarketStates).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.state-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('接口失败：展示错误态和重试，不冒充暂无实例', async () => {
    api.getInstanceList.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = pageBody()
    await flushPromises()

    const state = wrapper.find('.state-stub')
    expect(state.attributes('data-type')).toBe('error')
    expect(state.text()).toContain('实例加载失败：网关 502')
    expect(state.text()).not.toContain('暂无运行实例')

    await state.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(api.getInstanceList).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.state-stub').attributes('data-type')).toBe('empty')
    wrapper.unmount()
  })

  it('接口直接返回数组也兼容，不因 records 包装缺失而丢列表', async () => {
    api.getInstanceList.mockResolvedValueOnce({
      data: { data: [{ instanceId: 'inst-array', status: 'STOPPED' }] },
    })
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.find('.card-stub').text()).toBe('inst-array')
    wrapper.unmount()
  })
})
