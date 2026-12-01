import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

const push = vi.fn(() => Promise.resolve())

vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isStandalone: true }) }))
vi.mock('@/stores/agent', () => ({ useAgentModelStore: () => ({ standaloneReady: true }) }))
vi.mock('@/composables/useEngineStatus', () => ({
  useEngineStatus: () => ({
    health: ref({ ok: true, market: { online: true } }),
    channels: ref([]),
    engineError: ref(''),
    warming: ref(false),
    detecting: ref(false),
    sessions: ref(0),
    dispose: vi.fn()
  })
}))

const steps = [
  {
    key: 'env',
    title: '检查运行环境',
    done: true,
    checks: [{ label: '本机引擎', ok: true, detail: '已连接' }],
    next_path: '/agent/settings'
  },
  {
    key: 'strategy',
    title: '发布一个策略',
    done: false,
    checks: [{ label: '已发布策略', ok: false, detail: '策略库还是空的' }],
    blocked_reason: '还没有策略：先写一个并通过沙箱校验',
    next_path: '/agent/strategy'
  }
]

vi.mock('@/composables/useLifecycleSummary', () => ({
  useLifecycleSummary: () => ({
    steps: ref(steps),
    completedCount: ref(1),
    loading: ref(false),
    strategies: ref([]),
    paper: ref(null)
  })
}))

const { default: CoreFlow } = await import('../CoreFlow.vue')

function render() {
  return mount(CoreFlow)
}

beforeEach(() => push.mockClear())

describe('核心链路页', () => {
  it('进度显示已完成数而不是总数', () => {
    const wrapper = render()
    expect(wrapper.find('.fp-num').text()).toBe('1 / 2')
    wrapper.unmount()
  })

  it('未完成步骤展示阻断原因与修法入口', () => {
    const wrapper = render()
    expect(wrapper.findAll('.step-card')).toHaveLength(2)
    expect(wrapper.find('.sc-blocked').text()).toContain('还没有策略')
    wrapper.unmount()
  })

  it('「下一步」只在存在未完成步骤时出现，并直达对应页', async () => {
    const wrapper = render()
    expect(wrapper.find('.next-step-bar .nsb-text').text()).toContain('发布一个策略')
    const next = wrapper.find('.next-step-bar .nsb-go')
    expect(next.exists()).toBe(true)
    await next.trigger('click')
    expect(push).toHaveBeenCalledWith('/agent/strategy')
    wrapper.unmount()
  })

  it('已完成步骤按钮回看一眼，仍可跳转', async () => {
    const wrapper = render()
    const buttons = wrapper.findAll('.step-card .sc-actions button')
    expect(buttons[0].text()).toBe('回看一眼')
    await buttons[0].trigger('click')
    expect(push).toHaveBeenCalledWith('/agent/settings')
    wrapper.unmount()
  })
})