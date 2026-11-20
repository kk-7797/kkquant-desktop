import { describe, expect, it, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('@/api/modules/local', () => ({
  adoptGuestData: vi.fn()
}))

import { adoptGuestData } from '@/api/modules/local'
import GuestDataAdoptDialog from '@/components/business/GuestDataAdoptDialog.vue'

const preview = {
  strategies: 2,
  backtests: 3,
  memories: 1,
  advices: 0,
  signals: 0,
  total: 6,
  already_adopted: false,
  adopted_at: null
}

describe('T22 单机模式数据导入提示', () => {
  beforeEach(() => {
    vi.mocked(adoptGuestData).mockReset()
  })

  it('只展示数量，不碰导入接口（首次登录不自动导入）', () => {
    const w = mount(GuestDataAdoptDialog, { props: { open: true, preview } })
    expect(adoptGuestData).not.toHaveBeenCalled()
    expect(w.text()).toContain('6')
    expect(w.text()).toContain('策略 2')
  })

  it('点「稍后」不发请求，只关闭并通知上层去重', async () => {
    const w = mount(GuestDataAdoptDialog, { props: { open: true, preview } })
    await w.findAll('button')[0].trigger('click')
    expect(adoptGuestData).not.toHaveBeenCalled()
    expect(w.emitted('update:open')?.[0]).toEqual([false])
    expect(w.emitted('dismiss')).toBeTruthy()
  })

  it('点「导入」才发请求，并把复制条数回抛给上层', async () => {
    vi.mocked(adoptGuestData).mockResolvedValue({
      ok: true,
      already_adopted: false,
      adopted_at: '2026-11-10T10:00:00',
      copied: { strategies: 2, backtests: 3, memories: 1 }
    })
    const w = mount(GuestDataAdoptDialog, { props: { open: true, preview } })
    await w.findAll('button')[1].trigger('click')
    expect(adoptGuestData).toHaveBeenCalledTimes(1)
    expect(w.emitted('done')?.[0]).toEqual([6])
    expect(w.emitted('update:open')?.[0]).toEqual([false])
  })

  it('导入失败时留在弹窗里并把错误摆出来，不假装成功', async () => {
    vi.mocked(adoptGuestData).mockRejectedValue(new Error('只有登录态（PERSON）才能导入游客数据'))
    const w = mount(GuestDataAdoptDialog, { props: { open: true, preview } })
    await w.findAll('button')[1].trigger('click')
    expect(w.text()).toContain('只有登录态')
    expect(w.emitted('done')).toBeUndefined()
  })
})
