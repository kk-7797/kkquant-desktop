import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import CloudServiceNoticeDialog from '../CloudServiceNoticeDialog.vue'

const stubs = {
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue', 'title'],
    emits: ['update:modelValue'],
    template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>',
  },
  'el-button': { props: ['type'], template: '<button class="btn-stub"><slot /></button>' },
}

function mountDialog(props: Record<string, unknown> = {}) {
  return mount(CloudServiceNoticeDialog, {
    props: { modelValue: true, ...props } as never,
    global: { stubs },
  })
}

describe('CloudServiceNoticeDialog 云端服务未部署提示弹窗', () => {
  it('渲染说明文案与两张收款码卡片', () => {
    const wrapper = mountDialog()
    const text = wrapper.text()
    expect(text).toContain('云端运行、云端回测、托管、手机远程')
    expect(text).toContain('微信扫码打赏')
    expect(text).toContain('支付宝扫码打赏')
    expect(wrapper.findAll('.cn-qr')).toHaveLength(2)
    wrapper.unmount()
  })

  it('「先回单机模式」emit standalone，「仍然登录在线模式」emit continue', async () => {
    const wrapper = mountDialog()
    const buttons = wrapper.findAll('.btn-stub')
    await buttons[0].trigger('click')
    await buttons[1].trigger('click')
    expect(wrapper.emitted('standalone')).toEqual([[]])
    expect(wrapper.emitted('continue')).toEqual([[]])
    wrapper.unmount()
  })

  it('收款码图片加载失败时显示缺失占位，重复失败不重复登记', async () => {
    const wrapper = mountDialog()
    const imgs = wrapper.findAll('img')
    expect(imgs).toHaveLength(2)
    await imgs[0].trigger('error')
    await imgs[0].trigger('error')
    expect(wrapper.findAll('.cn-qr-missing')).toHaveLength(1)
    expect(wrapper.text()).toContain('收款码图片缺失')
    wrapper.unmount()
  })

  it('关闭弹窗时回写 update:modelValue=false', async () => {
    const wrapper = mountDialog()
    await wrapper.findComponent({ name: 'ElDialog' }).vm.$emit('update:modelValue', false)
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
    wrapper.unmount()
  })
})
