import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const relay = vi.hoisted(() => ({ getBrokers: vi.fn() }))
vi.mock('@/api/modules/user-relay', () => ({ userRelayApi: relay }))

import BrokerSelect from '../BrokerSelect.vue'

const stubs = {
  'el-select': {
    name: 'ElSelect',
    props: ['modelValue', 'disabled', 'placeholder'],
    emits: ['change', 'update:modelValue'],
    template: '<div class="select-stub"><slot /></div>',
  },
  'el-option': {
    name: 'ElOption',
    props: ['label', 'value'],
    template: '<span class="option-stub"><slot /></span>',
  },
  'el-button': {
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

const brokers = [
  { id: 'b1', display_name: '本机客户端', auth_type: 'local_gui' },
  { id: 'b2', display_name: 'QMT 接口', auth_type: 'api' },
]

describe('BrokerSelect 券商选择', () => {
  beforeEach(() => {
    relay.getBrokers.mockReset()
  })

  it('挂载后拉取券商并渲染选项，标注接入方式', async () => {
    relay.getBrokers.mockResolvedValue({ brokers })
    const wrapper = mount(BrokerSelect, { props: { modelValue: 'b1' }, global: { stubs } })
    await flushPromises()

    const options = wrapper.findAll('.option-stub')
    expect(options).toHaveLength(2)
    expect(options[0].text()).toContain('本机客户端')
    expect(options[0].text()).toContain('本地客户端')
    expect(options[1].text()).toContain('QMT 接口')
    expect(options[1].text()).toContain('接口接入')
    wrapper.unmount()
  })

  it('选中后回写 modelValue 并抛出对应券商对象', async () => {
    relay.getBrokers.mockResolvedValue({ brokers })
    const wrapper = mount(BrokerSelect, { props: {}, global: { stubs } })
    await flushPromises()

    const select = wrapper.findComponent({ name: 'ElSelect' })
    await select.vm.$emit('change', 'b2')
    expect(wrapper.emitted('update:modelValue')).toEqual([['b2']])
    const changeEvent = wrapper.emitted('change')
    expect(changeEvent?.[0]?.[0]).toMatchObject({ id: 'b2', display_name: 'QMT 接口' })
    wrapper.unmount()
  })

  it('接口抛错时清空选项并显式提示，重试后恢复', async () => {
    relay.getBrokers.mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce({ brokers })
    const wrapper = mount(BrokerSelect, { props: {}, global: { stubs } })
    await flushPromises()
    expect(wrapper.findAll('.option-stub')).toHaveLength(0)
    expect(wrapper.text()).toContain('券商列表加载失败：network')
    await wrapper.find('.select-load-error .btn-stub').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('券商列表加载失败')
    expect(wrapper.findAll('.option-stub')).toHaveLength(2)
    wrapper.unmount()
  })

  it('外部 modelValue 变化时同步当前选中', async () => {
    relay.getBrokers.mockResolvedValue({ brokers })
    const wrapper = mount(BrokerSelect, { props: { modelValue: 'b1' }, global: { stubs } })
    await flushPromises()
    await wrapper.setProps({ modelValue: 'b2' })
    const select = wrapper.findComponent({ name: 'ElSelect' })
    expect(select.props('modelValue')).toBe('b2')
    wrapper.unmount()
  })
})
