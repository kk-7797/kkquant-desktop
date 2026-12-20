/**
 * 研报编辑：正文为空拦截提交；有正文时先保存再提交审批。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getReport: vi.fn(),
  saveReport: vi.fn(),
  submitReport: vi.fn(),
  createReport: vi.fn(),
}))
vi.mock('@/api/modules/quant-report', () => api)
const requestMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/api/base', () => ({ default: requestMock }))
vi.mock('@wangeditor/editor-for-vue', () => ({
  Editor: {
    name: 'Editor',
    props: ['modelValue'],
    emits: ['update:modelValue', 'on-created'],
    template: '<textarea class="editor-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  Toolbar: { name: 'Toolbar', template: '<div class="toolbar-stub" />' },
}))
const push = vi.hoisted(() => vi.fn())
const routeParams = vi.hoisted(() => ({ reportId: '1' as string | undefined }))
vi.mock('vue-router', () => ({ useRoute: () => ({ params: routeParams }), useRouter: () => ({ push }) }))

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import EditPage from '../edit.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub">{{ title }}<slot name="actions" /></header>' },
  PageCard: { template: '<section class="card-stub"><slot /></section>' },
  'el-alert': { props: ['title', 'type'], template: '<div class="alert-stub">{{ title }}</div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-input': {
    props: ['modelValue', 'placeholder', 'disabled'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': { props: ['label', 'value'], template: '<span />' },
  'el-tag': { props: ['closable'], template: '<span class="tag-stub"><slot /></span>' },
  'el-button': { props: ['type', 'disabled', 'loading'], emits: ['click'], template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>' },
  StateBlock: { props: ['title'], template: '<div class="state-stub">{{ title }}<slot /></div>' },
}

function page() {
  return mount(EditPage, { global: { stubs, directives: { loading: {} } } })
}

describe('研报编辑页', () => {
  beforeEach(() => {
    routeParams.reportId = '1'
    api.getReport.mockReset().mockResolvedValue({ data: { data: { title: '研报 A', status: 'DRAFT', contentJson: '<p>正文</p>', relatedTickers: '600519' } } })
    api.saveReport.mockReset().mockResolvedValue({ data: { data: true } })
    api.submitReport.mockReset().mockResolvedValue({ data: { data: true } })
    api.createReport.mockReset().mockResolvedValue({ data: { data: { reportId: 99, status: 'DRAFT' } } })
    message.warning.mockReset()
    message.success.mockReset()
    message.error.mockReset()
    push.mockReset()
    requestMock.get.mockReset().mockResolvedValue({ data: { data: false } })
    requestMock.post.mockReset()
  })

  it('挂载回填标题与关联标的', async () => {
    const w = page()
    await flushPromises()
    expect(w.text()).toContain('研报 A')
    expect(w.find('.tag-stub').text()).toBe('600519')
    w.unmount()
  })

  it('正文为空时拦截提交，不调用保存/提交', async () => {
    api.getReport.mockResolvedValue({ data: { data: { title: 'B', status: 'DRAFT', contentJson: '' } } })
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('提交审批'))!.trigger('click')
    expect(message.warning).toHaveBeenCalled()
    expect(api.saveReport).not.toHaveBeenCalled()
    expect(api.submitReport).not.toHaveBeenCalled()
    w.unmount()
  })

  it('有正文时先保存（清洗后）再提交审批并跳转详情', async () => {
    const w = page()
    await flushPromises()
    expect(api.saveReport).not.toHaveBeenCalled()
    await w.findAll('.btn-stub').find((b) => b.text().includes('提交审批'))!.trigger('click')
    expect(api.saveReport).toHaveBeenCalledTimes(1)
    expect(api.saveReport.mock.calls[0][0]).toBe(1)
    expect(api.saveReport.mock.calls[0][1]).toEqual(expect.objectContaining({ relatedTickers: '600519' }))
    expect(api.submitReport).toHaveBeenCalledWith(1)
    expect(push).toHaveBeenCalledWith('/quant/report/detail/1')
    w.unmount()
  })

  it('无 reportId 时为新建研报：填标题正文后先创建再提交审批', async () => {
    routeParams.reportId = undefined
    const w = page()
    await flushPromises()
    expect(w.text()).toContain('新建研报')
    await w.findAll('input')[0].setValue('新建研报 A')
    await w.find('.editor-stub').setValue('<p>新建正文</p>')
    await w.findAll('.btn-stub').find((b) => b.text().includes('提交审批'))!.trigger('click')
    await flushPromises()
    expect(api.getReport).not.toHaveBeenCalled()
    expect(api.createReport).toHaveBeenCalledWith(expect.objectContaining({
      title: '新建研报 A',
      reportType: 'INDUSTRY_DEEP',
      contentJson: '<p>新建正文</p>',
    }))
    expect(api.submitReport).toHaveBeenCalledWith(99)
    expect(push).toHaveBeenCalledWith('/quant/report/detail/99')
    w.unmount()
  })

  it('被驳回研报可继续编辑并重新提交审批（先保存回到草稿再提交）', async () => {
    api.getReport.mockResolvedValue({ data: { data: { title: '驳回稿', status: 'REJECTED', contentJson: '<p>旧正文</p>' } } })
    const w = page()
    await flushPromises()
    expect(w.text()).toContain('当前研报已被驳回')
    const submitBtn = w.findAll('.btn-stub').find((b) => b.text().includes('重新提交审批'))!
    expect(submitBtn.attributes('disabled')).toBeUndefined()
    await submitBtn.trigger('click')
    await flushPromises()
    expect(api.saveReport).toHaveBeenCalledTimes(1)
    expect(api.submitReport).toHaveBeenCalledWith(1)
    w.unmount()
  })

  it('添加关联标的时调用后端存在的禁投池判定端点，命中禁投则不加入', async () => {
    requestMock.get.mockResolvedValue({ data: { data: true } })
    const w = page()
    await flushPromises()
    const tickerInput = w.findAll('input')[1]
    await tickerInput.setValue('600000')
    await w.findAll('.btn-stub').find((b) => b.text() === '添加')!.trigger('click')
    await flushPromises()
    expect(requestMock.get).toHaveBeenCalledWith(
      '/quant/information-barrier/report-banned-check',
      { params: { thscode: '600000' } },
    )
    expect(message.error).toHaveBeenCalledWith(expect.stringContaining('禁投池'))
    expect(w.findAll('.tag-stub').map((t) => t.text())).not.toContain('600000')
    w.unmount()
  })

  it('未命中禁投池时允许加入关联标的', async () => {
    const w = page()
    await flushPromises()
    const tickerInput = w.findAll('input')[1]
    await tickerInput.setValue('600000')
    await w.findAll('.btn-stub').find((b) => b.text() === '添加')!.trigger('click')
    await flushPromises()
    expect(w.findAll('.tag-stub').map((t) => t.text())).toContain('600000')
    w.unmount()
  })

  it('禁投池校验失败时仍允许添加但显式告警', async () => {
    requestMock.get.mockRejectedValue(new Error('barrier 500'))
    const w = page()
    await flushPromises()
    const tickerInput = w.findAll('input')[1]
    await tickerInput.setValue('600000')
    await w.findAll('.btn-stub').find((b) => b.text() === '添加')!.trigger('click')
    await flushPromises()
    expect(message.warning).toHaveBeenCalledWith(expect.stringContaining('禁投池校验失败'))
    expect(w.findAll('.tag-stub').map((t) => t.text())).toContain('600000')
    w.unmount()
  })

  it('研报加载失败显示错误块并禁用提交，重试成功后恢复表单', async () => {
    api.getReport.mockRejectedValueOnce(new Error('get 500'))
    const w = page()
    await flushPromises()
    expect(w.text()).toContain('研报加载失败：get 500')
    expect(w.find('.form-stub').exists()).toBe(false)
    const submitBtn = w.findAll('.btn-stub').find((b) => b.text().includes('提交审批'))!
    expect(submitBtn.attributes('disabled')).toBeDefined()

    api.getReport.mockResolvedValueOnce({ data: { data: { title: '恢复稿', status: 'DRAFT', contentJson: '<p>正文</p>' } } })
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('研报加载失败')
    expect(w.text()).toContain('恢复稿')
    expect(w.find('.form-stub').exists()).toBe(true)
    w.unmount()
  })

  it('自动保存失败显式告警，重试成功后告警消失', async () => {
    const w = page()
    await flushPromises()
    await w.find('.editor-stub').setValue('<p>修改后的正文</p>')
    api.saveReport.mockRejectedValueOnce(new Error('disk full'))
    const vm = w.vm as unknown as { doAutoSave: () => Promise<void> }
    await vm.doAutoSave()
    await flushPromises()
    expect(w.text()).toContain('自动保存失败：disk full')

    api.saveReport.mockResolvedValueOnce({ data: { data: true } })
    await vm.doAutoSave()
    await flushPromises()
    expect(w.text()).not.toContain('自动保存失败')
    w.unmount()
  })
})
