import { describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ClearLocalDataDialog from '../ClearLocalDataDialog.vue'

const stubs = {
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue', 'title'],
    emits: ['update:modelValue'],
    template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>',
  },
  'el-alert': { template: '<div class="alert-stub"><slot name="title" /><slot /></div>' },
  'el-checkbox': {
    name: 'ElCheckbox',
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<label class="cb-stub"><input type="checkbox" :checked="modelValue" /><slot /></label>',
  },
  'el-button': {
    props: ['type', 'disabled'],
    template: '<button class="btn-stub" :disabled="disabled"><slot /></button>',
  },
}

function mountDialog() {
  return mount(ClearLocalDataDialog, { global: { stubs } })
}

function exposedOpen(wrapper: ReturnType<typeof mountDialog>) {
  return (wrapper.vm as unknown as { open: () => Promise<boolean> }).open
}

function buttons(wrapper: ReturnType<typeof mountDialog>) {
  return wrapper.findAll('.btn-stub')
}

describe('ClearLocalDataDialog 清除本地数据两步复核弹窗', () => {
  it('打开后停在警告步，列清将清除项与保留项', async () => {
    const wrapper = mountDialog()
    exposedOpen(wrapper)()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('将被清除')
    expect(text).toContain('将保留')
    expect(text).toContain('策略与版本历史')
    expect(buttons(wrapper).map((b) => b.text())).toEqual(['取消', '继续'])
    wrapper.unmount()
  })

  it('警告步点「取消」：Promise resolve(false)，不进入复核', async () => {
    const wrapper = mountDialog()
    const p = exposedOpen(wrapper)()
    await flushPromises()

    await buttons(wrapper)[0].trigger('click')
    await flushPromises()

    await expect(p).resolves.toBe(false)
    expect(wrapper.text()).not.toContain('我已知晓')
    wrapper.unmount()
  })

  it('点「继续」进入复核步；未勾选时确认按钮禁用', async () => {
    const wrapper = mountDialog()
    exposedOpen(wrapper)()
    await flushPromises()

    await buttons(wrapper)[1].trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('我已知晓')
    const confirmBtn = buttons(wrapper).find((b) => b.text().includes('确认清除'))!
    expect(confirmBtn.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('未勾选点确认不触发；勾选后确认 resolve(true)', async () => {
    const wrapper = mountDialog()
    const p = exposedOpen(wrapper)()
    let resolved: boolean | undefined
    p.then((v) => { resolved = v })
    await flushPromises()
    await buttons(wrapper)[1].trigger('click')
    await flushPromises()

    // 未勾选：确认按钮禁用，点击无效果，promise 仍未决
    const confirmBtn = buttons(wrapper).find((b) => b.text().includes('确认清除'))!
    await confirmBtn.trigger('click')
    await flushPromises()
    expect(resolved).toBeUndefined()

    await wrapper.findComponent({ name: 'ElCheckbox' }).vm.$emit('update:modelValue', true)
    await flushPromises()
    const confirmBtn2 = buttons(wrapper).find((b) => b.text().includes('确认清除'))!
    await confirmBtn2.trigger('click')
    await flushPromises()

    await expect(p).resolves.toBe(true)
    expect(resolved).toBe(true)
    wrapper.unmount()
  })

  it('复核步点「上一步」回到警告步', async () => {
    const wrapper = mountDialog()
    exposedOpen(wrapper)()
    await flushPromises()
    await buttons(wrapper)[1].trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('我已知晓')

    await buttons(wrapper)[0].trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('将被清除')
    expect(wrapper.text()).not.toContain('我已知晓')
    wrapper.unmount()
  })
})
