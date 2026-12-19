/**
 * quant-report.ts 研报/研报模板 API 契约测试：锁定路径、方法与参数透传。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }))

vi.mock('@/api/base', () => ({ default: { get: mocks.get, post: mocks.post, put: mocks.put } }))

import {
  listReportTemplates,
  getReportTemplate,
  saveReportTemplate,
  toggleReportTemplate,
  approveReport,
  rejectReport,
  listReportApprovalTrail,
} from './quant-report'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.put.mockReset()
})

describe('研报模板 API（/quant/report-template）', () => {
  it('列表与详情走 GET，并按 reportType 过滤', () => {
    listReportTemplates({ reportType: 'STRATEGY' })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/report-template/list')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ reportType: 'STRATEGY' })

    getReportTemplate(7)
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/report-template/7')
  })

  it('保存走 POST /save，携带模板字段', () => {
    saveReportTemplate({ templateId: 7, templateName: '周度复盘', reportType: 'STRATEGY', chaptersJson: '[]' })
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/report-template/save')
    expect(mocks.post.mock.calls[0][1]).toMatchObject({ templateId: 7, templateName: '周度复盘', reportType: 'STRATEGY' })
  })

  it('启停走 PUT /{id}/toggle 并透传 status', () => {
    toggleReportTemplate(7, 'DISABLED')
    expect(mocks.put.mock.calls[0][0]).toBe('/quant/report-template/7/toggle')
    expect(mocks.put.mock.calls[0][2].params).toEqual({ status: 'DISABLED' })
  })
})

describe('研报审批 API（/quant/report）', () => {
  it('通过走 POST /{id}/approve 并透传 opinion', () => {
    approveReport(11, '同意发布')
    expect(mocks.post).toHaveBeenCalledWith('/quant/report/11/approve', null, { params: { opinion: '同意发布' } })
  })

  it('驳回走 POST /{id}/reject 并透传 opinion', () => {
    rejectReport(11, '口径需补充')
    expect(mocks.post).toHaveBeenCalledWith('/quant/report/11/reject', null, { params: { opinion: '口径需补充' } })
  })

  it('审批轨迹走 GET /{id}/approval-trail', () => {
    listReportApprovalTrail(11)
    expect(mocks.get).toHaveBeenCalledWith('/quant/report/11/approval-trail')
  })
})