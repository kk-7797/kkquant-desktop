/**
 * 量化实例终端（B3-9）：实例 / 信号历史 / 日志读取失败显式提示并可重试
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const quantApi = vi.hoisted(() => ({
  getInstanceList: vi.fn(), getEngineLogs: vi.fn(), getInstanceTrace: vi.fn(),
  getMonitorKline: vi.fn(), getStrategyList: vi.fn(),
}))
const streamHolder = vi.hoisted(() => ({ current: null as any }))
const streamRef = {
  status: ref('disconnected'), lastEventAt: ref(0), reconnectAttempts: ref(0), markEvent: vi.fn(),
  subscribeHeartbeat: vi.fn(() => () => {}), subscribeRealtimeSignal: vi.fn(() => () => {}),
  subscribeInstanceStatus: vi.fn(() => () => {}), disconnect: vi.fn(), connect: vi.fn(),
}

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'inst-1' } }),
  useRouter: () => ({ push: vi.fn(), back: vi.fn() }),
}))
vi.mock('@/api/modules/quant', () => quantApi)
vi.mock('@/composables/useQuantStream', () => ({
  useQuantStream: () => streamHolder.current,
  INSTANCE_STATUS_TEXT: {}, INSTANCE_STATUS_TYPE: {},
}))
vi.mock('@/composables/core/usePolling', () => ({ usePolling: () => ({ start: vi.fn() }) }))
vi.mock('@/utils/storage', () => ({ secureStorage: { getItem: () => null, setItem: vi.fn() } }))
vi.mock('@/utils/themeManager', () => ({ themeManager: { theme: 'light', onChange: vi.fn() } }))
vi.mock('@tanstack/vue-virtual', () => ({
  useVirtualizer: () => ref({ getVirtualItems: () => [], getTotalSize: () => 0 }),
}))
vi.mock('echarts/core', () => ({ use: vi.fn(), init: () => ({ setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() }) }))
vi.mock('echarts/charts', () => ({ CandlestickChart: {}, BarChart: {} }))
vi.mock('echarts/components', () => ({ GridComponent: {}, TooltipComponent: {}, LegendComponent: {}, DataZoomComponent: {}, MarkPointComponent: {} }))
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }))

import Terminal from '../Terminal.vue'

const stubs = {
  'el-tooltip': { template: '<div><slot /></div>' },
  'el-tag': { template: '<span><slot /></span>' },
  'el-button': { emits: ['click'], template: '<button class="stub-btn" @click="$emit(\'click\')"><slot /></button>' },
  'el-autocomplete': true,
  'el-input': true,
  'el-select': { template: '<div><slot /></div>' },
  'el-option': true,
  'el-drawer': { template: '<div><slot /></div>' },
}

describe('B3-9 实例终端错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    streamHolder.current = streamRef
    quantApi.getInstanceList.mockRejectedValue(new Error('list 500'))
    quantApi.getInstanceTrace.mockRejectedValue(new Error('trace 500'))
    quantApi.getEngineLogs.mockRejectedValue(new Error('logs 500'))
    quantApi.getMonitorKline.mockResolvedValue({})
    quantApi.getStrategyList.mockResolvedValue({})
  })

  it('三类读取失败均显式提示，不伪装为空态；重试成功后错误消失', async () => {
    const w = mount(Terminal, { global: { stubs } })
    await flushPromises()
    const text = w.text()
    expect(text).toContain('实例读取失败')
    expect(text).toContain('list 500')
    expect(text).toContain('历史信号读取失败：trace 500')
    expect(text).toContain('日志读取失败：logs 500')
    expect(text).not.toContain('未找到实例')
    expect(text).not.toContain('暂无信号')
    expect(text).not.toContain('暂无日志')

    quantApi.getInstanceList.mockResolvedValue([])
    quantApi.getInstanceTrace.mockResolvedValue([])
    quantApi.getEngineLogs.mockResolvedValue({ logs: [] })
    for (const btn of w.findAll('.empty-hint .stub-btn')) await btn.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('历史信号读取失败')
    expect(w.text()).not.toContain('日志读取失败')
    w.unmount()
  })
})