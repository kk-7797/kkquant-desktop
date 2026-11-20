import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import ReceiptCard from '@/views/agent/components/ReceiptCard.vue'
import type { LocalReceipt } from '@/api/modules/local'

const stubs = {
  'el-button': {
    props: ['disabled', 'loading'],
    template: '<button :disabled="disabled"><slot /></button>',
  },
}

function receipt(overrides: Partial<LocalReceipt> = {}): LocalReceipt {
  return {
    advice_id: 'adv-1',
    symbol: '600519',
    side: 'buy',
    qty: 100,
    client_order_id: 'coid-1',
    state: 'submitted_unconfirmed',
    state_text: '结果不明：可能已成交，也可能没送到',
    order: null,
    position: null,
    review: null,
    actions: [{ key: 'query_order', label: '查询委托' }],
    can_place_again: false,
    notes: ['这一笔可能已成交，先查询委托；换新单号重发会造成重复下单'],
    as_of: '2026-11-10T10:00:00',
    ...overrides,
  }
}

describe('ReceiptCard 回执卡', () => {
  it('结果不明时只出现"查询委托"，不出现重新下单', () => {
    const wrapper = mount(ReceiptCard, { props: { receipt: receipt() }, global: { stubs } })
    const text = wrapper.text()
    expect(text).toContain('结果不明')
    expect(text).toContain('查询委托')
    expect(text).toContain('coid-1')
    expect(text).not.toContain('重新下单')
    expect(text).not.toContain('提交下单')
    wrapper.unmount()
  })

  it('点"查询委托"只是重新拉回执，不会发起新单', async () => {
    const wrapper = mount(ReceiptCard, { props: { receipt: receipt() }, global: { stubs } })
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
    wrapper.unmount()
  })

  it('成交后显示成交量与成交价，持仓变化来自快照对比', () => {
    const wrapper = mount(ReceiptCard, {
      props: {
        receipt: receipt({
          state: 'filled',
          state_text: '已成交',
          order: { filled_qty: 100, avg_price: 1720.5 },
          position: {
            before: { qty: 0, cost: null },
            after: { qty: 100, cost: 1720.5 },
            delta: { before_qty: 0, after_qty: 100, delta_qty: 100 },
          },
          actions: [{ key: 'query_order', label: '查询委托' }],
          notes: [],
        }),
      },
      global: { stubs },
    })
    const text = wrapper.text()
    expect(text).toContain('100 股')
    expect(text).toContain('1720.5')
    expect(text).toContain('0 → 100')
    expect(text).toContain('+100')
    wrapper.unmount()
  })

  it('缺发单前快照时说算不出持仓变化，而不是给 0', () => {
    const wrapper = mount(ReceiptCard, {
      props: {
        receipt: receipt({
          state: 'filled',
          state_text: '已成交',
          order: { filled_qty: 100, avg_price: 1720.5 },
          position: {
            before: null,
            after: { qty: 100, cost: 1720.5 },
            delta: null,
          },
          notes: ['缺少发单前仓位快照，算不出持仓变化'],
        }),
      },
      global: { stubs },
    })
    expect(wrapper.text()).toContain('算不出')
    expect(wrapper.text()).not.toContain('0 → 100')
    wrapper.unmount()
  })
})
