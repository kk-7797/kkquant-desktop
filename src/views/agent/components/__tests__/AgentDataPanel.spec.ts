/**
 * Agent 数据面板（B3-9）：行情 / 持仓 / 风控事件 / 日志读取失败显式提示，不再安静降级成空态
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'

const quantApi = vi.hoisted(() => ({
  researchSnapshot: vi.fn(), getMonitorPortfolio: vi.fn(), getMonitorRiskEvents: vi.fn(), getEngineLogs: vi.fn(),
}))

vi.mock('@/api/modules/quant', () => quantApi)
vi.mock('@/stores/market', () => ({
  useMarketStore: () => reactive({ id: 'cn', meta: { label: 'A股', watchSymbols: ['600000'], quotes: [] } }),
}))
vi.mock('@/agent/runtime', () => ({ mcpClient: {}, syncMcpMode: vi.fn() }))
vi.mock('@/agent/auth-bridge', () => ({ hasRealLogin: () => true }))

import AgentDataPanel from '../AgentDataPanel.vue'

const stubs = {
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div><slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="stub-btn" @click="$emit(\'click\')"><slot /></button>' },
  'el-icon': { template: '<span><slot /></span>' },
}

describe('B3-9 Agent 数据面板错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    quantApi.researchSnapshot.mockRejectedValue(new Error('quote 500'))
    quantApi.getMonitorPortfolio.mockRejectedValue(new Error('pos 500'))
    quantApi.getMonitorRiskEvents.mockRejectedValue(new Error('risk 500'))
    quantApi.getEngineLogs.mockRejectedValue(new Error('log 500'))
  })

  it('四类失败显式提示，不显示误导空态；重试成功后错误消失', async () => {
    const w = mount(AgentDataPanel, { global: { stubs } })
    await flushPromises()
    const text = w.text()
    expect(text).toContain('行情读取失败：quote 500')
    expect(text).toContain('持仓读取失败：pos 500')
    expect(text).toContain('风控事件读取失败：risk 500')
    expect(text).toContain('日志读取失败：log 500')
    expect(text).not.toContain('暂无持仓')
    expect(text).not.toContain('暂无风控事件')
    expect(text).not.toContain('暂无引擎日志')

    quantApi.researchSnapshot.mockResolvedValue([])
    quantApi.getMonitorPortfolio.mockResolvedValue({ positions: [] })
    quantApi.getMonitorRiskEvents.mockResolvedValue({ items: [] })
    quantApi.getEngineLogs.mockResolvedValue({ logs: [] })
    for (const btn of w.findAll('.error-line .stub-btn')) await btn.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('读取失败')
    w.unmount()
  })
})