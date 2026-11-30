import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const pushMock = vi.hoisted(() => vi.fn())
const routeState = vi.hoisted(() => ({ path: '/agent/strategy' }))
const uiState = vi.hoisted(() => ({ isStandard: true }))
const elMsg = vi.hoisted(() => ({ info: vi.fn() }))

vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push: pushMock }),
}))
vi.mock('@/stores/ui-mode', () => ({ useUiModeStore: () => uiState }))
vi.mock('element-plus', () => ({ ElMessage: elMsg }))

import LinkStepper from '../LinkStepper.vue'

function mountStepper() {
  return mount(LinkStepper)
}

describe('LinkStepper 新手步骤条', () => {
  beforeEach(() => {
    pushMock.mockReset()
    pushMock.mockResolvedValue(undefined)
    elMsg.info.mockReset()
    routeState.path = '/agent/strategy'
    uiState.isStandard = true
  })

  it('专业模式不渲染步骤条', () => {
    uiState.isStandard = false
    const wrapper = mountStepper()
    expect(wrapper.find('nav.link-stepper').exists()).toBe(false)
    wrapper.unmount()
  })

  it('标准模式下按当前路由标记当前步、已完成步与待办步', () => {
    const wrapper = mountStepper()
    const steps = wrapper.findAll('button.step')
    expect(steps).toHaveLength(5)
    expect(steps[0].classes()).toContain('step--done')
    expect(steps[1].classes()).toContain('step--current')
    expect(steps[2].classes()).toContain('step--todo')
    expect(steps[3].classes()).toContain('step--todo')
    expect(steps[4].classes()).toContain('step--todo')
    wrapper.unmount()
  })

  it('点击非当前步跳转到对应路由', async () => {
    const wrapper = mountStepper()
    await wrapper.findAll('button.step')[0].trigger('click')
    expect(pushMock).toHaveBeenCalledWith('/agent/settings')
    wrapper.unmount()
  })

  it('点击当前步不重复跳转', async () => {
    const wrapper = mountStepper()
    await wrapper.findAll('button.step')[1].trigger('click')
    expect(pushMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('前缀路由命中对应步骤（监控子路由）', () => {
    routeState.path = '/agent/monitor/detail'
    const wrapper = mountStepper()
    const steps = wrapper.findAll('button.step')
    expect(steps[4].classes()).toContain('step--current')
    wrapper.unmount()
  })
})
