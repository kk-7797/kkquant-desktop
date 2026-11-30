import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const elMsg = vi.hoisted(() => ({ warning: vi.fn(), info: vi.fn() }))
const elBox = vi.hoisted(() => ({ confirm: vi.fn() }))
const userState = vi.hoisted(() => ({ isOnline: true }))

vi.mock('element-plus', () => ({ ElMessage: elMsg, ElMessageBox: elBox }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('@/config/entitlements', () => ({
  CLOUD_PAID_MESSAGE: 'PAID_MSG',
  hasCloudSubscription: () => true,
}))

import RunTargetSwitch from '../RunTargetSwitch.vue'

function mountSwitch(props: Record<string, unknown> = {}) {
  return mount(RunTargetSwitch, { props: props as never })
}

describe('RunTargetSwitch 运行位置选择', () => {
  beforeEach(() => {
    elMsg.warning.mockReset()
    elMsg.info.mockReset()
    elBox.confirm.mockReset()
    userState.isOnline = true
  })

  it('默认选中本机', () => {
    const wrapper = mountSwitch()
    expect(wrapper.find('[data-target="local"]').classes()).toContain('active')
    expect(wrapper.find('[data-target="cloud"]').attributes('aria-checked')).toBe('false')
    wrapper.unmount()
  })

  it('在线且已转存、通道接通：云端可选，点击抛出 select cloud', async () => {
    const wrapper = mountSwitch({ storageState: 'cloud_linked', cloudRunnerAvailable: true })
    expect(wrapper.find('[data-role="reason"]').exists()).toBe(false)
    await wrapper.find('[data-target="cloud"]').trigger('click')
    expect(wrapper.emitted('select')).toEqual([['cloud']])
    wrapper.unmount()
  })

  it('单机模式：云端禁用并引导切模式，确认后抛出 switch-mode', async () => {
    userState.isOnline = false
    elBox.confirm.mockResolvedValue('confirm')
    const wrapper = mountSwitch({ storageState: 'local_only' })
    const reason = wrapper.find('[data-role="reason"]')
    expect(reason.exists()).toBe(true)
    expect(reason.text()).toContain('在线模式')
    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()
    expect(elBox.confirm).toHaveBeenCalled()
    expect(wrapper.emitted('switch-mode')).toHaveLength(1)
    wrapper.unmount()
  })

  it('单机模式取消确认：不抛出 switch-mode', async () => {
    userState.isOnline = false
    elBox.confirm.mockRejectedValue(new Error('cancel'))
    const wrapper = mountSwitch({ storageState: 'local_only' })
    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('switch-mode')).toBeUndefined()
    expect(wrapper.emitted('transfer')).toBeUndefined()
    wrapper.unmount()
  })

  it('在线但策略只在本机：引导转存，确认后抛出 transfer', async () => {
    elBox.confirm.mockResolvedValue('confirm')
    const wrapper = mountSwitch({ storageState: 'local_only' })
    expect(wrapper.find('[data-role="reason"]').text()).toContain('转存')
    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('transfer')).toHaveLength(1)
    wrapper.unmount()
  })

  it('云端通道未接通：提示 P3 文案并 warning，不抛出 select', async () => {
    const wrapper = mountSwitch({ storageState: 'cloud_linked', cloudRunnerAvailable: false })
    expect(wrapper.find('[data-role="reason"]').text()).toContain('P3')
    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()
    expect(elMsg.warning).toHaveBeenCalled()
    expect(wrapper.emitted('select')).toBeUndefined()
    wrapper.unmount()
  })
})
