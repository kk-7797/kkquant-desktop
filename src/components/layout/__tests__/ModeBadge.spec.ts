import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const routerMock = vi.hoisted(() => ({ push: vi.fn() }))
const userState = vi.hoisted(() => ({ sessionMode: 'ONLINE' }))

vi.mock('vue-router', () => ({ useRouter: () => routerMock }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))

import ModeBadge from '../ModeBadge.vue'

describe('ModeBadge 模式徽标', () => {
  beforeEach(() => {
    routerMock.push.mockReset()
    userState.sessionMode = 'ONLINE'
  })

  it('在线模式显示「在线模式」并带在线样式类', () => {
    const wrapper = mount(ModeBadge)
    expect(wrapper.find('.mode-label').text()).toBe('在线模式')
    expect(wrapper.classes()).toContain('is-online')
    expect(wrapper.classes()).not.toContain('is-standalone')
    expect(wrapper.attributes('title')).toContain('云端运行')
    wrapper.unmount()
  })

  it('单机模式显示「单机模式」并带单机样式类', () => {
    userState.sessionMode = 'STANDALONE'
    const wrapper = mount(ModeBadge)
    expect(wrapper.find('.mode-label').text()).toBe('单机模式')
    expect(wrapper.classes()).toContain('is-standalone')
    expect(wrapper.attributes('title')).toContain('本地文件数据库')
    wrapper.unmount()
  })

  it('点击跳转模式选择页，不直接切换模式', async () => {
    const wrapper = mount(ModeBadge)
    await wrapper.find('[data-testid="mode-badge"]').trigger('click')
    expect(routerMock.push).toHaveBeenCalledWith('/login-entry')
    wrapper.unmount()
  })
})
