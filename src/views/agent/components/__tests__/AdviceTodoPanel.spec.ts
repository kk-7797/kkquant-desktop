import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import AdviceTodoPanel from '../AdviceTodoPanel.vue'

const stubs = {
  ConfirmCard: {
    props: ['advice', 'view'],
    template: '<div class="confirm-card-stub">{{ advice.id }}|{{ view.ready }}</div>',
  },
  ReceiptCard: {
    props: ['receipt', 'refreshing'],
    emits: ['refresh'],
    template: '<button class="receipt-stub" @click="$emit(\'refresh\')">{{ receipt.id }}</button>',
  },
  'el-button': {
    props: ['disabled', 'loading'],
    emits: ['click'],
    template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
}

function advice(id = 'a1') {
  return {
    id,
    symbol: '600519',
    side: 'buy',
    qty: 100,
    created_at: '2026-12-20T09:31:00',
    reject_reason: null,
  }
}

function baseProps(overrides: Record<string, unknown> = {}) {
  return {
    loading: false,
    advices: [advice()] as never,
    todoError: '',
    decidingId: null,
    rejectingId: null,
    revisingId: null,
    reviseQty: 100,
    revising: null,
    receipt: null,
    receiptBusy: false,
    rejected: [] as never,
    rejectFilter: '',
    rejectChips: [
      { label: '全部', value: '' },
      { label: '太贵', value: 'too_expensive' },
    ],
    rejectError: '',
    cardView: () => ({ ready: true, blockers: [] } as never),
    confirmDisabledTip: () => '可确认',
    ...overrides,
  }
}

describe('AdviceTodoPanel 待你处理宽卡', () => {
  it('建议卡动作与拒绝原因事件上抛', async () => {
    const wrapper = mount(AdviceTodoPanel, {
      props: { ...baseProps({ rejectingId: 'a1' }) },
      global: { stubs },
    })
    expect(wrapper.text()).toContain('待你处理')
    expect(wrapper.text()).toContain('a1|true')
    const buttons = wrapper.findAll('.btn-stub')
    await buttons[0].trigger('click')
    expect(wrapper.emitted('decide')).toEqual([[advice(), 'accept']])
    await buttons[2].trigger('click')
    expect(wrapper.emitted('start-reject')).toEqual([[advice()]])

    const rejectRow = buttons.find((b) => b.text() === '太贵')
    await rejectRow!.trigger('click')
    expect(wrapper.emitted('decide')?.[1]).toEqual([advice(), 'reject', 'too_expensive'])
    wrapper.unmount()
  })

  it('错误/空态不伪装成没有建议，回执只给刷新事件', async () => {
    const errorWrapper = mount(AdviceTodoPanel, {
      props: baseProps({ advices: [], todoError: '建议读取失败：500' }),
      global: { stubs },
    })
    expect(errorWrapper.text()).toContain('建议读取失败：500')
    expect(errorWrapper.text()).not.toContain('今天没有待处理的建议')
    errorWrapper.unmount()

    const emptyWrapper = mount(AdviceTodoPanel, {
      props: baseProps({ advices: [] }),
      global: { stubs },
    })
    expect(emptyWrapper.text()).toContain('今天没有待处理的建议')
    emptyWrapper.unmount()

    const receiptWrapper = mount(AdviceTodoPanel, {
      props: baseProps({ receipt: { id: 'r1' } }),
      global: { stubs },
    })
    await receiptWrapper.find('.receipt-stub').trigger('click')
    expect(receiptWrapper.emitted('refresh-receipt')).toEqual([[]])
    receiptWrapper.unmount()
  })

  it('改量输入与拒绝记录筛选事件上抛', async () => {
    const wrapper = mount(AdviceTodoPanel, {
      props: baseProps({
        revisingId: 'a1',
        rejected: [{ ...advice('a2'), reject_reason: 'too_expensive' }],
        rejectFilter: '',
      }),
      global: { stubs },
    })
    const input = wrapper.find('input.wb-inline-input')
    await input.setValue('200')
    expect(wrapper.emitted('update:revise-qty')).toEqual([[200]])

    const submit = wrapper.findAll('.btn-stub').find((b) => b.text() === '提交改量')
    await submit!.trigger('click')
    expect(wrapper.emitted('submit-revise')).toEqual([[advice()]])

    const chip = wrapper.findAll('button.wb-chip')[1]
    await chip.trigger('click')
    expect(wrapper.emitted('set-reject-filter')).toEqual([['too_expensive']])
    expect(wrapper.text()).toContain('拒绝记录（1）')
    wrapper.unmount()
  })
})