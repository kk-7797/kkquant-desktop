/**
 * 风控强平页的交易模式隔离回归。
 *
 * 手动强平（forceCloseLocalRisk）只扫描模拟盘持仓，绝不能在实盘态被调用——
 * 否则"实盘页面强平"实际平的是模拟仓，与顶部真实资金警示自相矛盾。
 * 实盘态只读展示后台兜底守护的实盘持仓（livePositions）。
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

const forceCloseLocalRisk = vi.fn()
const getLocalRiskControl = vi.fn()
const updateLocalRiskControl = vi.fn()

vi.mock('@/api/modules/local', () => ({
  forceCloseLocalRisk: (...a: unknown[]) => forceCloseLocalRisk(...a),
  getLocalRiskControl: (...a: unknown[]) => getLocalRiskControl(...a),
  updateLocalRiskControl: (...a: unknown[]) => updateLocalRiskControl(...a),
}))

const ElMessageWarn = vi.fn()
const ElMessageBoxPrompt = vi.fn()
vi.mock('element-plus', () => ({
  ElMessage: {
    success: vi.fn(), error: vi.fn(), info: vi.fn(),
    warning: (...a: unknown[]) => ElMessageWarn(...a),
  },
  ElMessageBox: { prompt: (...a: unknown[]) => ElMessageBoxPrompt(...a) },
}))

import RiskControlView from '@/views/agent/RiskControlView.vue'

const stubs = {
  'el-button': { template: '<button><slot /></button>' },
  'el-alert': { template: '<div><slot /></div>' },
  'el-switch': { template: '<span class="stub-switch" />' },
  'el-input-number': { template: '<input />' },
  'el-input': { template: '<input />' },
  'el-table': { template: '<div class="stub-table" />' },
  'el-table-column': { template: '<div />' },
  'el-tag': { template: '<span><slot /></span>' },
  StateBlock: { template: '<div class="state-block"><slot /><div>{{ title }}</div></div>', props: ['title', 'type', 'size', 'description'] },
}

const statusPayload = {
  unlocked: true,
  enabled: true,
  liveEnabled: false,
  trading: false,
  liveNote: '模拟盘快照',
  rules: [{ type: 'STOP_LOSS', name: '硬止损', enabled: true, params: { stop_loss_pct: 0.08 }, priority: 1, scope: 'SYSTEM' }],
  positions: [],
  livePositions: [
    {
      symbol: 'USHA600000', qty: 500, avgCost: 10, lastPrice: 9.2,
      priceSource: 'market', pnl: -400, pnlPct: -8,
      highestPrice: 10.5, openedAt: '', runId: 'r1', channel: 'fqgate',
      costMissing: false
    }
  ],
  events: [],
}

beforeEach(() => {
  liveMode.value = false
  forceCloseLocalRisk.mockReset()
  getLocalRiskControl.mockReset()
  updateLocalRiskControl.mockReset()
  ElMessageWarn.mockReset()
  ElMessageBoxPrompt.mockReset()
  getLocalRiskControl.mockResolvedValue(statusPayload)
})

describe('风控强平页 · 交易模式隔离', () => {
  it('模拟态：读取本机风控状态，提供强平入口', async () => {
    const wrapper = mount(RiskControlView, { global: { stubs } })
    await flushPromises()

    expect(getLocalRiskControl).toHaveBeenCalled()
    expect(wrapper.text()).toContain('全部强平')
    wrapper.unmount()
  })

  it('实盘态：展示后台兜底守护的实盘持仓，不显示模拟持仓与强平按钮', async () => {
    liveMode.value = true
    const wrapper = mount(RiskControlView, { global: { stubs } })
    await flushPromises()

    expect(getLocalRiskControl).toHaveBeenCalled()
    const text = wrapper.text()
    expect(text).toContain('实盘兜底守护（1）')
    expect(text).not.toContain('模拟盘持仓')
    expect(text).not.toContain('全部强平')
    expect(text).toContain('券商端强平')
    wrapper.unmount()
  })

  it('实盘兜底强平是独立开关，只提交 liveEnabled，不连带改模拟盘规则', async () => {
    liveMode.value = true
    updateLocalRiskControl.mockResolvedValue({
      enabled: true, liveEnabled: true, rules: []
    })
    const wrapper = mount(RiskControlView, { global: { stubs } })
    await flushPromises()

    await (wrapper.vm as unknown as {
      toggleLiveFallback: (v: boolean) => Promise<void>
    }).toggleLiveFallback(true)

    expect(updateLocalRiskControl).toHaveBeenCalledWith({ liveEnabled: true })
    wrapper.unmount()
  })

  it('安全闸：即使 confirmForceClose 被误触，实盘态也不调用强平接口', async () => {
    liveMode.value = true
    const wrapper = mount(RiskControlView, { global: { stubs } })
    await flushPromises()

    // 直接拿到组件内部方法模拟"旧定时器/残留事件误触"
    await (wrapper.vm as unknown as { confirmForceClose: () => Promise<void> }).confirmForceClose()

    expect(ElMessageBoxPrompt).not.toHaveBeenCalled()
    expect(forceCloseLocalRisk).not.toHaveBeenCalled()
    expect(ElMessageWarn).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('确认弹窗期间切到实盘：不执行强平，提示已取消', async () => {
    // 模拟用户开着确认弹窗时从模拟切到实盘：二次检查必须拦下强平
    ElMessageBoxPrompt.mockImplementation(async () => {
      liveMode.value = true
      return { value: '全平' }
    })
    const wrapper = mount(RiskControlView, { global: { stubs } })
    await flushPromises()

    await (wrapper.vm as unknown as { confirmForceClose: () => Promise<void> }).confirmForceClose()

    expect(ElMessageBoxPrompt).toHaveBeenCalled()
    expect(forceCloseLocalRisk).not.toHaveBeenCalled()
    expect(ElMessageWarn).toHaveBeenCalled()
    wrapper.unmount()
  })
})
