/**
 * 量化全链路测试页：给 guling 中继发一笔必然被拒的无效交易，验证 vue→java→中继→同花顺 是否连通。
 * 关键契约是「留空 deviceId 必须传 undefined」，否则后端会当成空设备去路由。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({ sendInvalidTrade: vi.fn() }))
vi.mock('@/api/modules/quant-tools', () => api)

const message = vi.hoisted(() => ({ error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import TestTradePage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<div class="title-stub">{{ title }}</div>' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': {
    props: ['loading'],
    inheritAttrs: false,
    template: '<button class="btn-stub" :data-loading="loading" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}</div>' },
  ResultFields: {
    props: ['data'],
    template: '<div class="result-stub">{{ JSON.stringify(data) }}</div>',
  },
}

function page() {
  return mount(TestTradePage, { global: { stubs } })
}

describe('量化全链路测试页', () => {
  beforeEach(() => {
    api.sendInvalidTrade.mockReset()
    message.error.mockReset()
  })

  it('留空 deviceId 时传 undefined，不使用空串', async () => {
    api.sendInvalidTrade.mockResolvedValue({ data: { data: { accepted: false } } })
    const wrapper = page()

    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(api.sendInvalidTrade).toHaveBeenCalledWith(undefined)
    wrapper.unmount()
  })

  it('填了 deviceId 则原样透传，并把回执渲染成可读 JSON', async () => {
    api.sendInvalidTrade.mockResolvedValue({ data: { data: { accepted: false, reason: '标的 999999.SH 不存在' } } })
    const wrapper = page()

    await wrapper.find('.input-stub').setValue('dev-2')
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(api.sendInvalidTrade).toHaveBeenCalledWith('dev-2')
    const result = wrapper.find('.result-stub')
    expect(result.exists()).toBe(true)
    expect(result.text()).toContain('标的 999999.SH 不存在')
    wrapper.unmount()
  })

  it('请求进行中按钮置 loading，返回后复位；异常不会留在 loading 态', async () => {
    let release: (v: unknown) => void = () => {}
    api.sendInvalidTrade.mockReturnValue(new Promise((resolve) => (release = resolve)))
    const wrapper = page()

    await wrapper.find('.btn-stub').trigger('click')
    expect(wrapper.find('.btn-stub').attributes('data-loading')).toBe('true')

    release({ data: { data: { ok: true } } })
    await flushPromises()
    expect(wrapper.find('.btn-stub').attributes('data-loading')).toBe('false')
    expect(wrapper.find('.result-stub').exists()).toBe(true)
    wrapper.unmount()
  })

  it('中继返回失败时给出中文提示，loading 复位而不是卡住', async () => {
    api.sendInvalidTrade.mockRejectedValueOnce(new Error('中继 502'))
    const wrapper = page()

    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(message.error).toHaveBeenCalledWith('中继 502')
    expect(wrapper.find('.btn-stub').attributes('data-loading')).toBe('false')
    wrapper.unmount()
  })
})
