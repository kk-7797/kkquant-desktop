import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import DataCapHelpDrawer from '../DataCapHelpDrawer.vue'

const stubs = {
  'el-drawer': {
    name: 'ElDrawer',
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<div class="drawer-stub"><slot /></div>',
  },
}

describe('DataCapHelpDrawer 数据能力说明只读抽屉', () => {
  it('open 时透传开关并渲染说明章节文案', () => {
    const wrapper = mount(DataCapHelpDrawer, {
      props: { open: true },
      global: { stubs },
    })
    const drawer = wrapper.findComponent({ name: 'ElDrawer' })
    expect(drawer.props('modelValue')).toBe(true)
    expect(wrapper.text()).toContain('这些能力从哪来')
    wrapper.unmount()
  })

  it('关闭抽屉时把 update:modelValue 转成 update:open 上抛', () => {
    const wrapper = mount(DataCapHelpDrawer, {
      props: { open: true },
      global: { stubs },
    })
    wrapper.findComponent({ name: 'ElDrawer' }).vm.$emit('update:modelValue', false)
    expect(wrapper.emitted('update:open')?.[0]).toEqual([false])
    wrapper.unmount()
  })
})
