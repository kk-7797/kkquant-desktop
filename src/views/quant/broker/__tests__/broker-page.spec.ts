import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listSupported: vi.fn(),
  getChannels: vi.fn(),
  getTradeChannels: vi.fn(),
  listCredentials: vi.fn(),
  createCredential: vi.fn(),
}))
const validateFn = vi.hoisted(() => vi.fn())
const msg = vi.hoisted(() => ({ success: vi.fn() }))

vi.mock('@/api/modules/broker', () => ({ brokerApi: api }))
vi.mock('element-plus', () => ({ ElMessage: msg, ElMessageBox: { confirm: vi.fn() } }))

import BrokerPage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub"><slot /></span>' },
  'el-card': { template: '<section class="card-stub"><header><slot name="header" /></header><slot /></section>' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-table': {
    name: 'ElTable',
    props: ['data', 'emptyText'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  'el-table-column': { props: ['prop', 'label'], template: '<col class="col-stub" />' },
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue', 'title'],
    template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>',
  },
  'el-form': {
    setup: () => ({ validate: validateFn }),
    template: '<form class="form-stub"><slot /></form>',
  },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-input': { template: '<input class="input-stub" />' },
  'el-button': { props: ['type', 'loading', 'disabled'], template: '<button class="btn-stub"><slot /></button>' },
}

function pageBody() {
  return mount(BrokerPage, { global: { stubs, directives: { loading: {} } } })
}

const credential = {
  credentialId: 1, brokerName: 'relay', accountId: 'acct-1',
  credentialRef: 'ref-1', isActive: true, createTime: '2026-11-01 10:00',
}

describe('交易渠道管理页：挂载与绑定凭证', () => {
  beforeEach(() => {
    api.listSupported.mockReset().mockResolvedValue(['relay', 'demo'])
    api.getChannels.mockReset().mockResolvedValue([
      { name: 'relay', available: true },
      { name: 'demo', available: false },
    ])
    api.getTradeChannels.mockReset().mockResolvedValue({
      channels: [{ spec: { code: 'kktrade' }, enablement: { ready: false, blockers: ['缺少交易令牌'] } }],
    })
    api.listCredentials.mockReset().mockResolvedValue([credential])
    api.createCredential.mockReset().mockResolvedValue(1)
    validateFn.mockReset().mockResolvedValue(undefined)
    msg.success.mockReset()
  })

  it('挂载加载券商目录、通道健康态与凭证列表，不可用原因透传展示', async () => {
    const wrapper = pageBody()
    await flushPromises()

    const tags = wrapper.findAll('.tag-stub').map((t) => t.text())
    expect(tags).toContain('KKTrade 通道(默认)')
    expect(tags).toContain('模拟通道(DEMO)')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    expect(wrapper.text()).toContain('缺少交易令牌')
    wrapper.unmount()
  })

  it('打开绑定弹窗，校验通过后创建凭证并提示成功', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'ElDialog' }).exists()).toBe(true)

    await wrapper.findAll('.btn-stub').find((b) => b.text().includes('确定绑定'))!.trigger('click')
    await flushPromises()

    expect(validateFn).toHaveBeenCalledTimes(1)
    expect(api.createCredential).toHaveBeenCalledTimes(1)
    expect(msg.success).toHaveBeenCalledWith('已绑定券商凭证')
    wrapper.unmount()
  })

  it('校验失败（validate 走 reject）时不创建凭证，也不抛未捕获异常', async () => {
    // Element Plus 校验失败是 reject 而非 false；不接住会冒泡成未捕获 rejection，
    // 被 App.vue 的全局错误处理渲染成"页面渲染异常"，把表单提示整个盖掉。
    validateFn.mockRejectedValueOnce(new Error('校验失败'))
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()
    await wrapper.findAll('.btn-stub').find((b) => b.text().includes('确定绑定'))!.trigger('click')
    await flushPromises()

    expect(api.createCredential).not.toHaveBeenCalled()
    expect(msg.success).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
