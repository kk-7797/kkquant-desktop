/**
 * 研报详情：历史纯文本按插值转义；富文本记录走 sanitizeRichText 后 v-html，脚本标签被剥离。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getReport: vi.fn(),
  listReportVersions: vi.fn(),
}))
vi.mock('@/api/modules/quant-report', () => api)
vi.mock('@/api/base', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
vi.mock('vue-router', () => ({ useRoute: () => ({ params: { reportId: 1 } }), useRouter: () => ({ push: vi.fn(), back: vi.fn() }) }))

import DetailPage from '../detail.vue'

const stubs = {
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub"><slot /></span>' },
  'el-descriptions': { template: '<div class="desc-stub"><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div class="desc-item"><slot /></div>' },
  'el-divider': { template: '<div class="divider-stub" />' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-steps': { template: '<div class="steps-stub"><slot /></div>' },
  'el-step': { props: ['title'], template: '<span />' },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': { props: ['label', 'value'], template: '<span />' },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-result': { template: '<div class="result-stub" />' },
  ResultFields: { props: ['data', 'emptyText'], template: '<div class="result-stub" />' },
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub">{{ title }}</div>' },
}

function page() {
  return mount(DetailPage, { global: { stubs, directives: { loading: {} } } })
}

describe('研报详情页', () => {
  beforeEach(() => {
    api.getReport.mockReset()
    api.listReportVersions.mockReset().mockResolvedValue({ data: { data: [] } })
  })

  it('纯文本正文按插值渲染，不走 v-html', async () => {
    api.getReport.mockResolvedValue({ data: { data: { title: 'T', status: 'DRAFT', contentJson: '普通正文，不含标签' } } })
    const w = page()
    await flushPromises()
    const body = w.find('.report-body')
    expect(body.exists()).toBe(true)
    expect(body.classes()).not.toContain('report-body--html')
    expect(body.text()).toBe('普通正文，不含标签')
    w.unmount()
  })

  it('富文本正文经清洗后渲染，script 标签被剥离', async () => {
    api.getReport.mockResolvedValue({
      data: { data: { title: 'T', status: 'PUBLISHED', contentJson: '<p>段落</p><script>alert(1)</script>' } },
    })
    const w = page()
    await flushPromises()
    const body = w.find('.report-body--html')
    expect(body.exists()).toBe(true)
    expect(body.html()).not.toContain('alert(1)')
    expect(body.html()).not.toContain('<script')
    w.unmount()
  })

  it('无正文时展示空态', async () => {
    api.getReport.mockResolvedValue({ data: { data: { title: 'T', contentJson: '' } } })
    const w = page()
    await flushPromises()
    expect(w.find('.state-stub').text()).toBe('暂无正文')
    w.unmount()
  })

  it('已发布研报不渲染后端不存在的“导出PDF”按钮', async () => {
    api.getReport.mockResolvedValue({ data: { data: { title: 'T', status: 'PUBLISHED', contentJson: '正文' } } })
    const w = page()
    await flushPromises()
    expect(w.findAll('.btn-stub').map((b) => b.text())).not.toContain('导出PDF')
    w.unmount()
  })
})
