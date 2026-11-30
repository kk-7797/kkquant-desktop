import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { GuestDataPreview } from '@/api/modules/local'

const adopt = vi.hoisted(() => vi.fn())

vi.mock('@/api/modules/local', () => ({ adoptGuestData: adopt }))

import GuestDataAdoptDialog from '../GuestDataAdoptDialog.vue'

const preview: GuestDataPreview = {
  strategies: 3,
  backtests: 2,
  memories: 1,
  advices: 1,
  signals: 0,
  total: 7,
  already_adopted: false,
  adopted_at: null,
  warnings: ['策略 1 重复', '建议 2 重复'],
}

function mountDialog(props: Record<string, unknown> = {}) {
  return mount(GuestDataAdoptDialog, { props: props as never })
}

describe('GuestDataAdoptDialog 单机数据导入提示', () => {
  beforeEach(() => {
    adopt.mockReset()
  })

  it('open=false 时不渲染弹窗遮罩', () => {
    const wrapper = mountDialog({ open: false, preview })
    expect(wrapper.find('.gad-mask').exists()).toBe(false)
    wrapper.unmount()
  })

  it('打开后按预览数量展示分类明细，重复项 warnings 拼接展示', () => {
    const wrapper = mountDialog({ open: true, preview })
    const text = wrapper.text()
    expect(text).toContain('7 条数据')
    expect(text).toContain('策略 3')
    expect(text).toContain('回测 2')
    expect(text).toContain('记忆 1')
    expect(text).toContain('建议 1')
    expect(wrapper.find('.gad-warn').text()).toContain('策略 1 重复；建议 2 重复')
    wrapper.unmount()
  })

  it('点击「稍后」：关闭弹窗并抛出 dismiss', async () => {
    const wrapper = mountDialog({ open: true, preview })
    const later = wrapper.findAll('.gad-btn')[0]
    await later.trigger('click')
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    expect(wrapper.emitted('dismiss')).toHaveLength(1)
    wrapper.unmount()
  })

  it('导入成功：汇总 copied 条数抛出 done，并关闭弹窗', async () => {
    adopt.mockResolvedValue({ ok: true, already_adopted: false, copied: { strategies: 3, backtests: 2, memories: 1 } })
    const wrapper = mountDialog({ open: true, preview })
    const importBtn = wrapper.findAll('.gad-btn')[1]
    await importBtn.trigger('click')
    await flushPromises()

    expect(adopt).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('done')).toEqual([[6]])
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    expect(wrapper.emitted('failed')).toBeUndefined()
    wrapper.unmount()
  })

  it('导入失败：抛出 failed 错误信息并内联展示错误文案', async () => {
    adopt.mockRejectedValue(new Error('网络异常'))
    const wrapper = mountDialog({ open: true, preview })
    const importBtn = wrapper.findAll('.gad-btn')[1]
    await importBtn.trigger('click')
    await flushPromises()

    expect(wrapper.emitted('failed')).toEqual([['网络异常']])
    expect(wrapper.find('.gad-err').text()).toContain('网络异常')
    expect(wrapper.emitted('done')).toBeUndefined()
    wrapper.unmount()
  })

  it('导入进行中：按钮禁用并显示「导入中…」', async () => {
    let resolveAdopt: (v: unknown) => void = () => {}
    adopt.mockImplementation(() => new Promise((r) => { resolveAdopt = r }))
    const wrapper = mountDialog({ open: true, preview })
    const importBtn = wrapper.findAll('.gad-btn')[1]
    await importBtn.trigger('click')
    await flushPromises()

    expect(importBtn.attributes('disabled')).toBeDefined()
    expect(importBtn.text()).toContain('导入中…')

    resolveAdopt({ ok: true, copied: {} })
    await flushPromises()
    wrapper.unmount()
  })
})
