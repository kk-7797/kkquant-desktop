/**
 * 模拟盘页（B3-9）：可转实盘门槛读取失败显式告警并可重试，不静默当成无门槛数据
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const localApi = vi.hoisted(() => ({
  depositLocalPaper: vi.fn(), getLocalPaperCanGoLive: vi.fn(), getLocalPaperSummaryTyped: vi.fn(),
  listLocalStrategies: vi.fn(), resetLocalPaper: vi.fn(), runLocalBacktest: vi.fn(),
  settleLocalPaper: vi.fn(), withdrawLocalPaper: vi.fn(),
}))
const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() }))

vi.mock('@/api/modules/local', () => localApi)
vi.mock('element-plus', async (orig) => ({ ...(await orig() as object), ElMessage: message }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/router/modules/quant', () => ({ resolveLifecycleRoute: () => '/agent/runs' }))
vi.mock('@/stores/trading-mode', () => ({ useTradingModeStore: () => ({ isLive: false }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isStandalone: true }) }))
vi.mock('@/composables/useEngineStatus', () => ({ useEngineStatus: () => ({ trust: ref(null), dispose: vi.fn() }) }))
vi.mock('@/components/quant/LiveGateCard.vue', () => ({ default: { props: ['paperGate'], template: '<div class="gate-stub" />' } }))

import PaperView from '../PaperView.vue'

const summary = {
  started_at: '2026-12-01T09:00:00', initial_cash: 1000000, cash: 900000,
  trading_days: 5, trades: 3, positions: {}, cash_flows: [],
}

const stubs = {
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table': true,
  'el-table-column': true,
  'el-dialog': { template: '<div><slot /><slot name="footer" /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input': true,
  'el-input-number': true,
  'el-checkbox': true,
}

describe('B3-9 模拟盘门槛错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localApi.getLocalPaperSummaryTyped.mockResolvedValue(summary)
    localApi.getLocalPaperCanGoLive.mockResolvedValue({ can_go_live: true, reasons: [] })
  })

  it('门槛读取失败显式告警，重试后恢复不再显示错误', async () => {
    localApi.getLocalPaperCanGoLive.mockRejectedValueOnce(new Error('gate 500')).mockResolvedValueOnce({ can_go_live: true, reasons: [] })
    const w = mount(PaperView, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('可转实盘门槛读取失败：gate 500')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('可转实盘门槛读取失败')
    expect(localApi.getLocalPaperCanGoLive.mock.calls.length).toBeGreaterThanOrEqual(2)
    w.unmount()
  })
})