/**
 * 策略信号台账的模式隔离回归。
 *
 * 台账带 is_paper 字段：模拟视图只查模拟信号、实盘视图只查实盘审计信号，
 * 绝不在一张表里并列两种口径。实盘信号是 auto_executed 成交审计，只读、不裁决。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi, beforeEach } from 'vitest'

const { liveMode } = vi.hoisted(() => ({ liveMode: { value: false } }))

vi.mock('@/stores/trading-mode', () => ({
  useTradingModeStore: () => ({
    get isLive() { return liveMode.value },
    isSim: !liveMode.value,
    mode: liveMode.value ? 'LIVE' : 'SIM',
  })
}))

const listLocalSignals = vi.fn()
const resolveLocalSignal = vi.fn()
vi.mock('@/api/modules/local', () => ({
  listLocalSignals: (...a: unknown[]) => listLocalSignals(...a),
  resolveLocalSignal: (...a: unknown[]) => resolveLocalSignal(...a),
}))

const ElMessageWarn = vi.fn()
const ElMessageSuccess = vi.fn()
const ElMessageBoxConfirm = vi.fn()
vi.mock('element-plus', () => ({
  ElMessage: {
    success: (...a: unknown[]) => ElMessageSuccess(...a),
    error: vi.fn(), info: vi.fn(),
    warning: (...a: unknown[]) => ElMessageWarn(...a),
  },
  ElMessageBox: { confirm: (...a: unknown[]) => ElMessageBoxConfirm(...a) },
}))

import SignalLedgerView from '@/views/agent/SignalLedgerView.vue'

const stubs = {
  'el-button': { template: '<button><slot /></button>' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': { template: '<div />' },
  'el-alert': { template: '<div><slot /></div>' },
  'el-icon': { template: '<span />' },
  // 表格 stub 不渲染行：测试环境未全局注册 ElementPlus，scoped slot 的 row
  // 拿不到会导致 row.side 报错。裁决逻辑改用组件方法直接调用来验证。
  'el-table': { template: '<div class="stub-table" />' },
  'el-table-column': { template: '<div />' },
}

function conflictSignal(overrides: Record<string, unknown> = {}) {
  return {
    id: 'sig-conflict-1', strategy_id: 's1', advice_id: null,
    symbol: '600519', market: 'USHA', side: 'buy', qty: 100,
    price_ref: 1800, stop_loss: null, reason: '回调买入',
    conflict_status: 'conflict', conflict_with: 'sig-conflict-2',
    is_paper: true, created_at: '2026-11-22 10:00:00',
    ...overrides,
  }
}

beforeEach(() => {
  liveMode.value = false
  listLocalSignals.mockReset()
  listLocalSignals.mockResolvedValue({ count: 0, items: [] })
  resolveLocalSignal.mockReset()
  resolveLocalSignal.mockResolvedValue({})
  ElMessageBoxConfirm.mockReset()
  ElMessageBoxConfirm.mockResolvedValue(undefined)
  ElMessageWarn.mockReset()
  ElMessageSuccess.mockReset()
})

describe('SignalLedgerView · 模式隔离', () => {
  it('模拟态只请求 is_paper=true 的模拟信号', async () => {
    const wrapper = mount(SignalLedgerView, { global: { stubs, directives: { loading: {} } } })
    await flushPromises()

    expect(listLocalSignals).toHaveBeenCalled()
    expect(listLocalSignals.mock.calls[0][0]).toMatchObject({ is_paper: true })
    expect(wrapper.text()).toContain('模拟盘 · 可裁决')
    wrapper.unmount()
  })

  it('实盘态只请求 is_paper=false 的审计信号，且整页只读、不裁决', async () => {
    liveMode.value = true
    listLocalSignals.mockResolvedValue({
      count: 1,
      items: [conflictSignal({ is_paper: false, conflict_status: 'executed', advice_id: null })],
    })
    const wrapper = mount(SignalLedgerView, { global: { stubs, directives: { loading: {} } } })
    await flushPromises()

    expect(listLocalSignals.mock.calls[0][0]).toMatchObject({ is_paper: false })
    const text = wrapper.text()
    expect(text).toContain('实盘 · 只读审计')
    expect(text).toContain('仅作审计')
    wrapper.unmount()
  })

  it('实盘态直接调用裁决也被拦截，不写后端、不弹确认', async () => {
    liveMode.value = true
    const wrapper = mount(SignalLedgerView, { global: { stubs, directives: { loading: {} } } })
    await flushPromises()

    const sig = conflictSignal()
    await (wrapper.vm as unknown as { resolve: (s: unknown, accept: boolean) => Promise<void> }).resolve(sig, true)

    expect(ElMessageBoxConfirm).not.toHaveBeenCalled()
    expect(resolveLocalSignal).not.toHaveBeenCalled()
    expect(ElMessageWarn).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('页面从后台切回可见时补拉一次，避免后台定时器被节流导致数据过期', async () => {
    const wrapper = mount(SignalLedgerView, { global: { stubs, directives: { loading: {} } } })
    await flushPromises()
    const initialCalls = listLocalSignals.mock.calls.length
    expect(initialCalls).toBe(1)

    // 模拟距上次刷新超过阈值后切回可见
    const spy = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 10_000)
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()

    expect(listLocalSignals.mock.calls.length).toBeGreaterThan(initialCalls)
    spy.mockRestore()
    wrapper.unmount()
  })

  it('模拟态裁决冲突信号：二次确认后调用 resolve', async () => {
    const wrapper = mount(SignalLedgerView, { global: { stubs, directives: { loading: {} } } })
    await flushPromises()

    const sig = conflictSignal()
    await (wrapper.vm as unknown as { resolve: (s: unknown, accept: boolean) => Promise<void> }).resolve(sig, true)

    expect(ElMessageBoxConfirm).toHaveBeenCalled()
    expect(resolveLocalSignal).toHaveBeenCalledWith('sig-conflict-1', true)
    expect(ElMessageSuccess).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('模拟态取消确认弹窗则不调用 resolve', async () => {
    ElMessageBoxConfirm.mockRejectedValue('cancel')
    const wrapper = mount(SignalLedgerView, { global: { stubs, directives: { loading: {} } } })
    await flushPromises()

    const sig = conflictSignal()
    await (wrapper.vm as unknown as { resolve: (s: unknown, accept: boolean) => Promise<void> }).resolve(sig, false)

    expect(resolveLocalSignal).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
