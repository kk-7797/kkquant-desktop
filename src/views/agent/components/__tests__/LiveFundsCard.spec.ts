import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import LiveFundsCard from '../LiveFundsCard.vue'
import type { LocalChannelAccount } from '@/api/modules/local'

function account(patch: Partial<LocalChannelAccount['account']> = {}): LocalChannelAccount {
  return {
    ok: true,
    channel: 'fqgate',
    account: {
      accountName: '华泰主账户',
      loggedIn: true,
      availableAmount: 12345.6,
      totalAsset: 50000,
      marketValue: 37654.4,
      ...patch,
    },
  }
}

const stubs = {
  'el-button': {
    props: ['loading'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

describe('LiveFundsCard 实盘资金只读展示', () => {
  it('展示账户名、登录态与三项金额', () => {
    const wrapper = mount(LiveFundsCard, {
      props: { account: account(), available: 12345.6, loading: false, error: '', at: '2026-12-19T09:31:20Z', channel: 'fqgate' },
      global: { stubs },
    })
    expect(wrapper.text()).toContain('华泰主账户')
    expect(wrapper.text()).toContain('已登录')
    expect(wrapper.findAll('.lf-cell b').map((b) => b.text())).toEqual(['12,345.60', '50,000.00', '37,654.40'])
    expect(wrapper.text()).toContain('快照 2026-12-19 09:31:20')
    wrapper.unmount()
  })

  it('未读取账户时为占位且显示未登录', () => {
    const wrapper = mount(LiveFundsCard, {
      props: { account: null, available: null, loading: false, error: '', at: '', channel: 'fqgate' },
      global: { stubs },
    })
    expect(wrapper.text()).toContain('账户（未读取）')
    expect(wrapper.text()).toContain('未登录')
    expect(wrapper.findAll('.lf-cell b').map((b) => b.text())).toEqual(['—', '—', '—'])
    expect(wrapper.text()).toContain('尚未同步')
    wrapper.unmount()
  })

  it('错误优先于部分缺失提示，刷新按钮向父层发事件', async () => {
    const wrapper = mount(LiveFundsCard, {
      props: { account: account({ partial: true, missingFields: ['dayProfit'] }), available: 1, loading: false, error: '券商未响应', at: '', channel: 'fqgate' },
      global: { stubs },
    })
    expect(wrapper.find('.lf-warn').text()).toBe('券商未响应')
    await wrapper.find('.btn-stub').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)

    await wrapper.setProps({ error: '' })
    expect(wrapper.find('.lf-warn').text()).toContain('dayProfit')
    wrapper.unmount()
  })
})