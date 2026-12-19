import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({
  listInstances: vi.fn(),
  createInstance: vi.fn(),
  startInstance: vi.fn(),
  pauseInstance: vi.fn(),
  resumeInstance: vi.fn(),
  stopInstance: vi.fn(),
}))
const msg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))

vi.mock('@/api/modules/quant-sim-trading', () => api)
vi.mock('element-plus/es/components/message/index', () => ({ default: msg }))

import SimInstancePage from '../index.vue'

const stubs = {
  PageHeader: {
    props: ['title', 'description'],
    template: '<header class="title-stub"><slot name="actions" /></header>',
  },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub"><slot /></span>' },
  NumberCell: { props: ['value'], template: '<span class="number-cell-stub" />' },
  'el-card': { template: '<section class="card-stub"><header><slot name="header" /></header><slot /></section>' },
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><span>{{ title }}</span><slot /></div>',
  },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading', 'density'],
    emits: ['refresh'],
    template: '<div class="table-stub" :data-count="data.length" :data-density="density"><slot name="toolbar" /><slot /></div>',
  },
  TablePrefsControl: {
    name: 'TablePrefsControl',
    props: ['columns', 'hidden', 'density'],
    template: '<div class="table-prefs" />',
  },
  'el-table-column': true,
  'el-tag': {
    props: ['type'],
    template: '<span class="tag-stub" :data-type="type"><slot /></span>',
  },
  'el-button': {
    props: ['disabled', 'loading'],
    template: '<button class="btn-stub" :disabled="disabled"><slot /></button>',
  },
  PaginationBar: {
    name: 'PaginationBar',
    props: ['currentPage', 'pageSize', 'total'],
    emits: ['update:currentPage', 'update:pageSize', 'change'],
    template: '<div class="pager-stub">{{ total }}</div>',
  },
  'el-dialog': {
    props: ['modelValue', 'title'],
    template: '<div v-if="modelValue" class="dialog-stub" :data-title="title"><slot /><slot name="footer" /></div>',
  },
  'el-form': {
    template: '<form class="form-stub"><slot /></form>',
    methods: {
      validate(cb: (ok: boolean) => void) {
        cb(true)
      },
    },
  },
  'el-form-item': { template: '<div class="form-item"><slot /></div>' },
  'el-input-number': {
    props: ['modelValue'],
    template: '<span class="number-stub">{{ modelValue }}</span>',
  },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-icon': true,
}

type PageVm = {
  openCreate: () => void
  handleSave: () => Promise<void>
  doAction: (row: { instanceId: string; status: string }, act: string) => Promise<void>
}

function pageBody() {
  return mount(SimInstancePage, { global: { stubs } })
}

function vmOf(wrapper: ReturnType<typeof pageBody>) {
  return wrapper.vm as unknown as PageVm
}

describe('模拟交易实例页：列表、创建与动作异常', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.listInstances.mockReset().mockResolvedValue({
      data: { data: { records: [{ instanceId: 'sim-1', strategyId: 7, status: 'RUNNING', initialCapital: 100000 }], total: 1 } },
    })
    api.createInstance.mockReset().mockResolvedValue({})
    api.startInstance.mockReset().mockResolvedValue({})
    api.pauseInstance.mockReset().mockResolvedValue({})
    api.resumeInstance.mockReset().mockResolvedValue({})
    api.stopInstance.mockReset().mockResolvedValue({})
    msg.success.mockReset()
    msg.error.mockReset()
  })

  it('挂载查询默认分页，列表与 total 落到表格和分页', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.listInstances).toHaveBeenCalledWith({
      pageNum: 1,
      pageSize: 15,
      status: undefined,
      strategyId: undefined,
    })
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    expect(wrapper.find('.pager-stub').text()).toBe('1')
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(wrapper.find('.table-stub').attributes('data-density')).toBe('comfortable')
    wrapper.unmount()
  })

  it('接口失败展示错误条并清空旧数据，重试恢复', async () => {
    api.listInstances.mockRejectedValueOnce(new Error('模拟引擎 503'))
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.find('.alert-stub').text()).toContain('实例加载失败：模拟引擎 503')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('0')

    await wrapper.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(api.listInstances).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.alert-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('新建实例打开弹窗并重置表单默认值', async () => {
    const wrapper = pageBody()
    await flushPromises()

    vmOf(wrapper).openCreate()
    await nextTick()

    expect(wrapper.find('.dialog-stub').attributes('data-title')).toBe('新建模拟实例')
    // 策略ID 不再写死默认 1，留空待用户填写并由表单校验拦截
    expect(wrapper.findAll('.number-stub')[0].text()).toBe('')
    expect(wrapper.findAll('.number-stub')[1].text()).toBe('1000000')
    wrapper.unmount()
  })

  it('创建成功关闭弹窗、提示并刷新列表；失败提示创建失败', async () => {
    const wrapper = pageBody()
    await flushPromises()
    vmOf(wrapper).openCreate()
    await nextTick()
    ;(wrapper.vm as any).form.strategyId = 7

    await vmOf(wrapper).handleSave()
    await flushPromises()
    expect(api.createInstance).toHaveBeenCalledTimes(1)
    expect(api.createInstance).toHaveBeenCalledWith(expect.objectContaining({ strategyId: 7 }))
    expect(msg.success).toHaveBeenCalledWith('实例已创建')
    expect(wrapper.find('.dialog-stub').exists()).toBe(false)
    expect(api.listInstances).toHaveBeenCalledTimes(2)

    vmOf(wrapper).openCreate()
    await nextTick()
    ;(wrapper.vm as any).form.strategyId = 7
    api.createInstance.mockRejectedValueOnce(new Error('余额不足'))
    await vmOf(wrapper).handleSave()
    await flushPromises()
    expect(msg.error).toHaveBeenCalledWith('创建失败')
    wrapper.unmount()
  })

  it('实例动作透传 instanceId 并刷新；失败不再静默吞掉', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await vmOf(wrapper).doAction({ instanceId: 'sim-1', status: 'RUNNING' }, 'pause')
    await flushPromises()
    expect(api.pauseInstance).toHaveBeenCalledWith('sim-1')
    expect(msg.success).toHaveBeenCalledWith('操作成功')
    expect(api.listInstances).toHaveBeenCalledTimes(2)

    api.stopInstance.mockRejectedValueOnce(new Error('通道未就绪'))
    await vmOf(wrapper).doAction({ instanceId: 'sim-1', status: 'RUNNING' }, 'stop')
    await flushPromises()
    expect(msg.error).toHaveBeenCalledWith('通道未就绪')
    wrapper.unmount()
  })
})
