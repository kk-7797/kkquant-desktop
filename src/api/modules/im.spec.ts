/**
 * IM 风控规则 API 契约测试：锁定删除端点路径与方法。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() }))

vi.mock('@/api/base', () => ({ default: mocks }))

import { deleteRiskRule, toggleRiskRule } from './im'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.put.mockReset()
  mocks.delete.mockReset()
})

describe('IM 风控规则 API', () => {
  it('删除规则走 DELETE /admin/im/risk/rules/{ruleId}', () => {
    deleteRiskRule(12)
    expect(mocks.delete).toHaveBeenCalledWith('/admin/im/risk/rules/12')
  })

  it('启停规则走 PUT /admin/im/risk/rules/{ruleId}/status', () => {
    toggleRiskRule(12, 0)
    expect(mocks.put).toHaveBeenCalledWith('/admin/im/risk/rules/12/status', null, { params: { status: 0 } })
  })
})