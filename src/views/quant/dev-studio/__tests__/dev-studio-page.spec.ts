/**
 * 量化开发工作台：4 步式研发闭环的入口页（审计表 6 第 3 条：工作台冒烟 + 关键交互）。
 *
 * 这页的失败模式都是"静默"的：自检/编译按钮点了没反应、保存成功却不知道
 * strategyId、回测历史空表但没有任何提示。下面锁住这三处。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  devEngineHealth: vi.fn(),
  selfCheckStrategy: vi.fn(),
  compileStrategy: vi.fn(),
  saveStrategy: vi.fn(),
  backtestHistory: vi.fn(),
  backtestDetail: vi.fn(),
}))

vi.mock('@/api/modules/quant-tools', () => api)

const strategyApi = vi.hoisted(() => ({ getStrategy: vi.fn() }))
vi.mock('@/api/modules/quant', () => strategyApi)

const routeQuery = vi.hoisted(() => ({ strategyId: undefined as string | undefined }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: routeQuery }) }))

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import DevStudio from '../index.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="title-stub">{{ title }}</header>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  'el-card': { template: '<section class="card-stub"><header><slot name="header" /></header><slot /></section>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}</div>' },
  'el-descriptions': { template: '<div class="desc-stub"><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div class="desc-item">{{ label }}<slot /></div>' },
  'el-tag': { props: ['type'], template: '<span class="tag-stub" :data-type="type"><slot /></span>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-input': {
    props: ['modelValue', 'placeholder'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :data-placeholder="placeholder" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': { template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub">{{ title }}<slot /></div>' },
}

function page() {
  return mount(DevStudio, { global: { stubs, directives: { loading: {} } } })
}

describe('量化开发工作台', () => {
  beforeEach(() => {
    routeQuery.strategyId = undefined
    strategyApi.getStrategy.mockReset().mockResolvedValue({ data: { data: { strategyId: 42, strategyName: '示例', strategyCode: 'DEMO', pythonClass: 'Demo', strategySource: 'class Demo: pass', version: 1 } } })
    api.devEngineHealth.mockReset().mockResolvedValue({
      data: { data: { connected: true, healthy: true, message: '引擎在线', checkedAt: '2026-12-07 09:30' } },
    })
    api.selfCheckStrategy.mockReset().mockResolvedValue({ data: { data: { ok: true, warnings: [] } } })
    api.compileStrategy.mockReset().mockResolvedValue({ data: { data: { compiled: true } } })
    api.saveStrategy.mockReset().mockResolvedValue({ data: { data: 42 } })
    api.backtestHistory.mockReset().mockResolvedValue({
      data: { data: { records: [{ taskId: 1, strategyId: 3, status: 'DONE' }] } },
    })
    api.backtestDetail.mockReset().mockResolvedValue({ data: { data: { taskId: 1 } } })
    message.warning.mockReset()
    message.success.mockReset()
    message.error.mockReset()
  })

  it('挂载即读引擎健康与回测历史，历史列按首行键生成', async () => {
    const wrapper = page()
    await flushPromises()

    expect(api.devEngineHealth).toHaveBeenCalledTimes(1)
    expect(api.backtestHistory).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.tag-stub').attributes('data-type')).toBe('success')
    expect(wrapper.text()).toContain('健康')
    expect(wrapper.text()).toContain('引擎在线')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    wrapper.unmount()
  })

  it('源码为空时点自检只提示，不打后端', async () => {
    const wrapper = page()
    await flushPromises()

    const buttons = wrapper.findAll('.btn-stub')
    await buttons.find((b) => b.text() === '策略自检')!.trigger('click')
    await flushPromises()

    expect(message.warning).toHaveBeenCalledWith('请输入源码')
    expect(api.selfCheckStrategy).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('填了源码与类名后编译：入参完整透传，结果回填到结果区', async () => {
    const wrapper = page()
    await flushPromises()

    const inputs = wrapper.findAll('.input-stub')
    await inputs[4].setValue('class Demo: pass') // 0=名称, 1=编码, 2=策略ID, 3=类名, 4=源码
    await inputs[3].setValue('Demo')
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '编译')!.trigger('click')
    await flushPromises()

    expect(api.compileStrategy).toHaveBeenCalledWith('class Demo: pass', 'Demo')
    expect(wrapper.find('pre').text()).toContain('"compiled": true')
    wrapper.unmount()
  })

  it('保存策略：按后端字段提交 strategyName / strategyCode / strategySource，新建不传 strategyId', async () => {
    const wrapper = page()
    await flushPromises()

    const inputs = wrapper.findAll('.input-stub')
    await inputs[0].setValue('双均线')
    await inputs[1].setValue('MA_CROSS')
    await inputs[3].setValue('DualMa')
    await inputs[4].setValue('class DualMa: pass')
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '保存策略')!.trigger('click')
    await flushPromises()

    const payload = api.saveStrategy.mock.calls[0][0]
    expect(payload).toMatchObject({
      strategyName: '双均线',
      strategyCode: 'MA_CROSS',
      pythonClass: 'DualMa',
      strategySource: 'class DualMa: pass',
    })
    expect(payload.strategyId).toBeUndefined()
    expect(payload.source).toBeUndefined()
    expect(message.success).toHaveBeenCalledWith('已保存，strategyId=42')
    expect(strategyApi.getStrategy).toHaveBeenCalledWith(42)
    wrapper.unmount()
  })

  it('缺少策略名称或编码时拦截保存，不打后端', async () => {
    const wrapper = page()
    await flushPromises()
    await wrapper.findAll('.input-stub')[4].setValue('class Demo: pass')
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '保存策略')!.trigger('click')
    expect(message.warning).toHaveBeenCalledWith('请输入策略名称')
    expect(api.saveStrategy).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('从策略管理页带 strategyId 进入时加载原策略并携带乐观锁 version 更新', async () => {
    routeQuery.strategyId = '9'
    strategyApi.getStrategy.mockResolvedValue({
      data: { data: { strategyId: 9, strategyName: '旧策略', strategyCode: 'OLD', pythonClass: 'OldCls', strategySource: 'class OldCls: pass', version: 3 } },
    })
    const wrapper = page()
    await flushPromises()
    expect(strategyApi.getStrategy).toHaveBeenCalledWith(9)
    const inputs = wrapper.findAll('.input-stub')
    expect((inputs[0].element as HTMLInputElement).value).toBe('旧策略')
    expect((inputs[1].element as HTMLInputElement).value).toBe('OLD')
    expect((inputs[4].element as HTMLInputElement).value).toBe('class OldCls: pass')
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '保存策略')!.trigger('click')
    await flushPromises()
    const payload = api.saveStrategy.mock.calls[0][0]
    expect(payload.strategyId).toBe(9)
    expect(payload.version).toBe(3)
    expect(payload.strategySource).toBe('class OldCls: pass')
    wrapper.unmount()
  })

  it('引擎不可达时给警告条而不是空白表', async () => {
    api.devEngineHealth.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = page()
    await flushPromises()

    expect(wrapper.find('.alert-stub').text()).toContain('网关 502')
    expect(wrapper.find('.desc-stub').exists()).toBe(false)
    wrapper.unmount()
  })
})
