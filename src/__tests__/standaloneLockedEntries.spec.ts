/**
 * T23 / 单机模式灰显：社区、市场、支付、提现、云端运行、云端回测
 * 六个入口必须"看得见、按不下去"。
 * 2026-11-18 口径调整：实盘不再灰显——单机模式实盘走本机引擎直连
 * FQGate / guling-trader 通道（/agent/runs 策略运行页），引擎侧 fail-closed。
 *
 * 为什么不用源码扫描断言：扫描只能证明字面存在，证明不了"点了真的没反应"。
 * 这里 mount 真实组件，点每一张卡，断言路由没动。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'

const { push } = vi.hoisted(() => ({ push: vi.fn() }))

// 保留真实导出：api/base → router/index 需要 createRouter/createWebHistory，
// 只 mock useRouter 会让整份 spec 在收集期就炸掉。
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() })
  }
})

vi.mock('@/composables/useTauri', () => ({
  isTauri: vi.fn(() => true),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn())
}))

vi.mock('@/api/modules/local', () => ({
  localChat: vi.fn(),
  listLocalStrategyTemplates: vi.fn(async () => ({ templates: [] })),
  listLocalBacktestStrategies: vi.fn(async () => ({ strategies: [] })),
  generateLocalStrategy: vi.fn(),
  runLocalBacktest: vi.fn(),
  getLocalPaperSummaryTyped: vi.fn(async () => null),
  // B5：引擎探活走全局单例，首屏失败后由单例在 10s 后重试
  getLocalHealth: vi.fn(async () => ({
    ok: true,
    market: { online: true },
    trader: { online: true, sessions: [{}] },
  })),
  getLocalTrust: vi.fn(async () => ({ current_level: 'L0' })),
  getLocalTradeChannels: vi.fn(async () => ({ ok: true, channels: [] })),
  diagnoseLocalRuntime: vi.fn(async () => '自检桩'),
  repairLocalRuntime: vi.fn(async () => ({ ok: true, detail: '修复桩' }))
}))

vi.mock('@/stores/agent', () => ({
  // 首页智能体区只读这两个字段；真实 store 会拉起 KeyVault/IPC，这里给纯数据桩
  useAgentModelStore: () => ({ standaloneReady: false, standaloneConfigs: [], configs: [] }),
}))

vi.mock('@/stores/chat', () => ({
  useChatStore: () => ({ visible: false, docked: false, setDocked: vi.fn() }),
}))

import StandaloneHome from '@/views/StandaloneHome.vue'
import { STANDALONE_LOCKED_CAPABILITIES } from '@/config/capabilities'

beforeEach(() => {
  setActivePinia(createPinia())
  push.mockClear()
})

describe('单机模式入口灰显', () => {
  it('环境自检失败显式显示失败原因，不抛未处理异常也不停在自检中', async () => {
    const local = await import('@/api/modules/local')
    vi.mocked(local.diagnoseLocalRuntime).mockRejectedValueOnce(new Error('diag 500'))
    const wrapper = mount(StandaloneHome)
    await flushPromises()
    await wrapper.find('.gh-diag-link').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('环境自检失败：diag 500')
    expect(wrapper.find('.gh-diag-link').text()).not.toContain('自检中')
    wrapper.unmount()
  })

  it('四项客观不可用的入口全部列出并标记为不可用（不列支付/充值/提现，实盘已开放）', async () => {
    const wrapper = mount(StandaloneHome)
    await flushPromises()

    const keys = STANDALONE_LOCKED_CAPABILITIES.map((c) => c.key)
    expect(keys).toEqual([
      'community',
      'market',
      'cloud_run',
      'cloud_backtest'
    ])
    expect(keys).not.toContain('live')

    for (const c of STANDALONE_LOCKED_CAPABILITIES) {
      const card = wrapper.find(`[data-capability="${c.key}"]`)
      expect(card.exists(), `${c.key} 入口必须在场（灰显而不是消失）`).toBe(true)
      expect(card.attributes('aria-disabled')).toBe('true')
      expect(card.text()).toContain(c.name)
      expect(card.text()).toContain(c.reason)
      // 卡片里不许藏一个能点的子元素把灰显绕过去
      expect(card.find('button').exists()).toBe(false)
      expect(card.find('a').exists()).toBe(false)
    }
    expect(wrapper.text()).toContain('在线模式')
  })

  it('点灰显入口不跳转、不触发任何导航', async () => {
    const wrapper = mount(StandaloneHome)
    await flushPromises()

    for (const c of STANDALONE_LOCKED_CAPABILITIES) {
      await wrapper.find(`[data-capability="${c.key}"]`).trigger('click')
    }
    expect(push).not.toHaveBeenCalled()
  })

  it('文案里不再出现"游客"', async () => {
    const wrapper = mount(StandaloneHome)
    await flushPromises()
    expect(wrapper.text()).not.toContain('游客')
  })
})

describe('单机本机完整流程入口', () => {
  it('七站入口都在场，且点一下就去对应本机页面', async () => {
    const wrapper = mount(StandaloneHome)
    await flushPromises()

    const flow = wrapper.find('[data-testid="standalone-full-flow"]')
    expect(flow.exists()).toBe(true)
    const cards = flow.findAll('[data-flow-route]')
    expect(cards.map((c) => c.attributes('data-flow-route'))).toEqual([
      '/agent/strategy',
      '/agent/backtest',
      '/agent/runs',
      '/agent/monitor',
      '/agent/paper',
      '/agent/ledger',
      '/agent/alerts'
    ])
    for (const label of ['策略开发', '回测', '策略运行', '策略监控', '模拟盘', '复盘', '告警']) {
      expect(flow.text()).toContain(label)
    }
    // 客户端不收费：这条链路旁边讲清"云端要转存、不要钱"，不能让人以为完整流程含云端
    expect(flow.text()).toContain('不收费')

    // 第 3 站是策略运行（模拟/实盘），第 4 站是策略监控（盯运行中的实例）
    await cards[2].trigger('click')
    expect(push).toHaveBeenCalledWith('/agent/runs')
    await cards[3].trigger('click')
    expect(push).toHaveBeenCalledWith('/agent/monitor')
  })
})

describe('T16 运行环境自检', () => {
  it('点「环境自检」把运行时诊断文本显示出来', async () => {
    const wrapper = mount(StandaloneHome)
    await flushPromises()
    expect(wrapper.find('.gh-diag-text').exists()).toBe(false)

    await wrapper.find('.gh-diag-link').trigger('click')
    await flushPromises()
    expect(wrapper.find('.gh-diag-text').text()).toContain('自检桩')
  })
})

describe('引擎启动期自动重连', () => {
  it('首屏引擎还没起来时不停留在「未连接」，重试成功后自动补齐模板下拉', async () => {
    const { resetEngineStatusForTest } = await import('@/composables/useEngineStatus')
    resetEngineStatusForTest()
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    const mod = await import('@/api/modules/local')
    const templates = vi.fn()
    templates.mockRejectedValueOnce(new Error('本机量化引擎（quant-desk）未连接'))
    templates.mockResolvedValue({
      templates: [{ name: 'ma_cross', label: '双均线交叉', description: '5/20 均线' }]
    })
    const strategies = vi.fn()
    strategies.mockRejectedValueOnce(new Error('本机量化引擎（quant-desk）未连接'))
    strategies.mockResolvedValue({ strategies: ['ma_cross'] })
    ;(mod.listLocalStrategyTemplates as unknown as ReturnType<typeof vi.fn>).mockImplementation(
      templates
    )
    ;(mod.listLocalBacktestStrategies as unknown as ReturnType<typeof vi.fn>).mockImplementation(
      strategies
    )

    // 单例首轮探活失败，10s 后第二轮恢复
    const h = await import('@/api/modules/local')
    ;(h.getLocalHealth as unknown as ReturnType<typeof vi.fn>).mockRejectedValueOnce(
      new Error('本机量化引擎（quant-desk）未连接')
    )
    const wrapper = mount(StandaloneHome)
    await flushPromises()
    expect(wrapper.text()).toContain('本地引擎未连接')

    // B5：单例 10s 后重试命中，状态翻成已连接，模板进入下拉
    await vi.advanceTimersByTimeAsync(10_000)
    await flushPromises()
    expect(wrapper.text()).toContain('本地引擎已连接')
    expect(wrapper.text()).not.toContain('本机量化引擎（quant-desk）未连接')
    expect(wrapper.text()).toContain('双均线交叉')

    wrapper.unmount()
    vi.useRealTimers()
  })
})
