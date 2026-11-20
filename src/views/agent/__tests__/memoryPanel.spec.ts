/**
 * 长期记忆面板（W3-4）测试。锁四条：
 * 1. 每条记忆必须露出**来源与时间**，否则无从核对；
 * 2. 事故教训不可删除，按钮位置写明"不可删除"；
 * 3. 删除是两步确认，点第一次不调用接口；
 * 4. 读取失败要说读取失败，不能显示成"还没有记忆"。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const listLocalMemory = vi.fn()
const deleteLocalMemory = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalApiError: class LocalApiError extends Error {},
  listLocalMemory: (...a: unknown[]) => listLocalMemory(...a),
  deleteLocalMemory: (...a: unknown[]) => deleteLocalMemory(...a),
}))

import MemoryPanel from '@/views/agent/components/MemoryPanel.vue'

function mem(overrides: Record<string, unknown> = {}) {
  return {
    id: 'mem-1',
    category: 'preference',
    key: 'risk_preference',
    value: '不追涨停',
    source: 'adv-002',
    source_type: 'advice',
    created_at: '2026-11-10T09:00:00',
    updated_at: '2026-11-10T09:30:00',
    expired: false,
    ...overrides,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  listLocalMemory.mockResolvedValue({ count: 0, items: [] })
  deleteLocalMemory.mockResolvedValue({ deleted: 'mem-1' })
})

describe('MemoryPanel 长期记忆', () => {
  it('每条记忆都露出来源与时间', async () => {
    listLocalMemory.mockResolvedValue({ count: 1, items: [mem()] })
    const w = mount(MemoryPanel)
    await flushPromises()
    expect(w.text()).toContain('risk_preference')
    expect(w.text()).toContain('来自建议 · adv-002')
    expect(w.text()).toContain('2026-11-10 09:30')
  })

  it('事故教训不可删除，并说明原因', async () => {
    listLocalMemory.mockResolvedValue({
      count: 1,
      items: [mem({ category: 'incident', source_type: 'incident', key: 'dup_order' })],
    })
    const w = mount(MemoryPanel)
    await flushPromises()
    expect(w.text()).toContain('不可删除')
    expect(w.find('.mm-delete').exists()).toBe(false)
  })

  it('删除要两步确认：第一次点击只进入确认态，不调接口', async () => {
    listLocalMemory.mockResolvedValue({ count: 1, items: [mem()] })
    const w = mount(MemoryPanel)
    await flushPromises()

    await w.find('.mm-delete').trigger('click')
    expect(deleteLocalMemory).not.toHaveBeenCalled()
    expect(w.text()).toContain('确认删除')

    await w.find('.mm-danger').trigger('click')
    await flushPromises()
    expect(deleteLocalMemory).toHaveBeenCalledWith('mem-1')
    // 列表里不再有条目（提示文案里仍会出现 key，所以断言结构而不是全文）
    expect(w.findAll('.mm-key')).toHaveLength(0)
    expect(w.text()).toContain('Agent 下一次查询记忆不会再返回这条')
  })

  it('读取失败显示失败原因，不显示"还没有记忆"', async () => {
    listLocalMemory.mockRejectedValue(new Error('本地引擎不可用 (500)'))
    const w = mount(MemoryPanel)
    await flushPromises()
    expect(w.text()).toContain('读取记忆失败')
    expect(w.text()).toContain('本地引擎不可用')
    expect(w.text()).not.toContain('还没有任何长期记忆')
  })

  it('删除被服务端拒绝时如实显示原因', async () => {
    listLocalMemory.mockResolvedValue({ count: 1, items: [mem()] })
    deleteLocalMemory.mockRejectedValue(new Error('incident 类记忆不可删除（事故教训永久留痕）'))
    const w = mount(MemoryPanel)
    await flushPromises()
    await w.find('.mm-delete').trigger('click')
    await w.find('.mm-danger').trigger('click')
    await flushPromises()
    expect(w.text()).toContain('删除「risk_preference」失败')
    expect(w.text()).toContain('永久留痕')
    // 失败时不能把条目从列表里抹掉
    expect(w.text()).toContain('不追涨停')
  })
})
