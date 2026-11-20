/**
 * 「运行位置」选择器的门控行为（D3 准入落到 UI 上）。
 *
 * 三件事必须锁住：
 *  1. 单机模式点云端 → 给出"需要在线模式"的确认，确认后才引导去切模式（不静默切）；
 *  2. 在线但只在本机 → 给出"先转存"的确认，确认后才发 transfer（不上传）；
 *  3. 准入过了但云端通道没接通（P3）→ 只提示，不把 target 切成 cloud（免得用户
 *     以为马上就要跑在云端）。
 */
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const push = vi.hoisted(() => vi.fn())
const confirm = vi.hoisted(() => vi.fn())
const warning = vi.hoisted(() => vi.fn())
const info = vi.hoisted(() => vi.fn())

vi.mock('vue-router', () => ({
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() })
}))

vi.mock('@/router', () => ({
  default: { push, replace: vi.fn(), back: vi.fn() }
}))

vi.mock('element-plus', () => ({
  ElMessageBox: { confirm: (...a: unknown[]) => confirm(...a) },
  ElMessage: {
    warning: (...a: unknown[]) => warning(...a),
    info: (...a: unknown[]) => info(...a),
    success: vi.fn(),
    error: vi.fn()
  }
}))

import RunTargetSwitch from '@/components/business/RunTargetSwitch.vue'
import { setCloudSubscription } from '@/config/entitlements'
import { useUserStore } from '@/stores/user'

beforeEach(() => {
  // 云端权益是本机存储态：每条用例从"未订阅"开始，避免上一条把它写成已订阅
  localStorage.clear()
  setActivePinia(createPinia())
  confirm.mockReset()
  warning.mockReset()
  info.mockReset()
})

function mountSwitch(props: { storageState?: 'local_only' | 'cloud_linked' } = {}) {
  return mount(RunTargetSwitch, {
    props: { cloudRunnerAvailable: false, ...props },
    global: { stubs: {} }
  })
}

describe('RunTargetSwitch', () => {
  it('单机模式：云端灰显并写出原因，点了先确认再引导切模式', async () => {
    const user = useUserStore()
    user.sessionMode = 'STANDALONE'
    const wrapper = mountSwitch()

    const cloud = wrapper.find('[data-target="cloud"]')
    expect(cloud.attributes('aria-disabled')).toBe('true')
    expect(wrapper.text()).toContain('云端运行需要在线模式')

    confirm.mockResolvedValueOnce('confirm')
    await cloud.trigger('click')
    await flushPromises()

    expect(confirm).toHaveBeenCalled()
    expect(wrapper.emitted('switch-mode')).toHaveLength(1)
    expect(wrapper.emitted('select')).toBeUndefined()
    expect(push).not.toHaveBeenCalled() // 组件不自行导航，交给上层
  })

  it('单机模式：用户取消确认则什么都不发生', async () => {
    const user = useUserStore()
    user.sessionMode = 'STANDALONE'
    const wrapper = mountSwitch()

    confirm.mockRejectedValueOnce(new Error('cancel'))
    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('switch-mode')).toBeUndefined()
    expect(wrapper.emitted('transfer')).toBeUndefined()
  })

  it('在线 + 只在本机：引导转存，确认后才发 transfer', async () => {
    const user = useUserStore()
    user.sessionMode = 'ONLINE'
    const wrapper = mountSwitch({ storageState: 'local_only' })

    expect(wrapper.text()).toContain('转存')

    confirm.mockResolvedValueOnce('confirm')
    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('transfer')).toHaveLength(1)
    expect(wrapper.emitted('select')).toBeUndefined()
  })

  it('在线 + 已转存 + 未订阅：准入过了但云端收费，先讲订阅，不切目标', async () => {
    const user = useUserStore()
    user.sessionMode = 'ONLINE'
    const wrapper = mountSwitch({ storageState: 'cloud_linked' })

    // 2026-11-17 口径：云端必须收费，未订阅时首先挡住的是"钱"，不是"通道"
    expect(wrapper.text()).toContain('付费订阅')

    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()

    expect(warning).toHaveBeenCalled()
    expect(wrapper.emitted('select')).toBeUndefined()
  })

  it('在线 + 已转存 + 已订阅：付费不再拦，只剩通道未接通（P3）', async () => {
    setCloudSubscription({ planId: 'cloud-pro', expiresAt: '2999-01-01T00:00:00Z' })
    const user = useUserStore()
    user.sessionMode = 'ONLINE'
    const wrapper = mountSwitch({ storageState: 'cloud_linked' })

    expect(wrapper.text()).toContain('P3')

    await wrapper.find('[data-target="cloud"]').trigger('click')
    await flushPromises()

    expect(warning).toHaveBeenCalled()
    expect(wrapper.emitted('select')).toBeUndefined()
  })

  it('本机永远可选', async () => {
    const wrapper = mountSwitch()
    await wrapper.find('[data-target="local"]').trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual(['local'])
  })
})
