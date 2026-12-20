/**
 * AI 测试模板选择弹窗：模板读取失败显式提示并可重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const aiApi = vi.hoisted(() => ({ getPromptPage: vi.fn() }))
const msg = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('@/api/modules/ai', () => aiApi)
vi.mock('element-plus', () => ({ ElMessage: msg }))

import TemplateSelector from '../TestTemplateSelector.vue'

const stubs = {
  'el-dialog': { props: ['modelValue', 'title'], template: '<div v-if="modelValue" class="dialog-stub"><slot /><slot name="footer" /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-input': true,
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table': { template: '<div class="table-stub"><slot /></div>' },
  'el-table-column': true,
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
}

describe('AI 测试模板选择弹窗错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    aiApi.getPromptPage.mockResolvedValue({ data: { code: 200, data: { records: [] } } })
  })

  it('模板读取失败显式提示，重试后恢复', async () => {
    aiApi.getPromptPage.mockRejectedValueOnce(new Error('prompt 500'))
    const w = mount(TemplateSelector, {
      props: { modelValue: true },
      global: { stubs: stubs as never, directives: { loading: {} } },
    })
    await w.findAll('.btn-stub').find((b) => b.text() === '查询')!.trigger('click')
    await flushPromises()
    expect(aiApi.getPromptPage).toHaveBeenCalledTimes(1)
    expect(w.text()).toContain('模板列表加载失败：prompt 500')

    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('模板列表加载失败')
    expect(aiApi.getPromptPage).toHaveBeenCalledTimes(2)
    w.unmount()
  })
})