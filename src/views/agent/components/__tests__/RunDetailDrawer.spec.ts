import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import RunDetailDrawer from '../RunDetailDrawer.vue'
import type { LocalAccount, LocalRun, LocalRunEvent } from '@/api/modules/local'

const run = {
  id: 'r1',
  strategyId: 's1',
  strategyName: 'M-Board60',
  mode: 'sim',
  channel: '',
  symbols: ['600000'],
  symbolsSource: 'user',
  capital: 100000,
  tickInterval: 60,
  status: 'running',
  phase: 'trading',
  nextOpenAt: '',
  lastError: '',
  tickCount: 3,
  lastTickAt: '2026-12-20 14:30:01',
  createdAt: '2026-12-20 09:30:00',
  stoppedAt: '',
  positions: { '600000': 100 },
  accountSlot: 1,
} as unknown as LocalRun

const accounts: LocalAccount[] = [{ slot: 1, name: '主账户' }] as LocalAccount[]

const events: LocalRunEvent[] = [
  {
    id: 1,
    ts: '2026-12-20 14:30:01',
    kind: 'signal',
    symbol: '600000',
    side: 'buy',
    qty: 100,
    price: 12.34,
    detail: '{"signalDate":"2026-12-20"}',
  },
]

const stubs = {
  'el-drawer': { template: '<div class="drawer-stub"><slot /></div>' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-alert': true,
  'el-timeline': { template: '<div><slot /></div>' },
  'el-timeline-item': { template: '<div><slot /></div>' },
  StateBlock: {
    props: ['type', 'size', 'title', 'description'],
    template: '<div class="state-stub">{{ title }}</div>',
  },
}

describe('RunDetailDrawer 运行详情只读展示', () => {
  it('渲染参数网格、持仓与事件文案', () => {
    const wrapper = mount(RunDetailDrawer, {
      props: { open: true, run, accounts, events, loading: false },
      global: { stubs },
    })
    const text = wrapper.text()
    expect(text).toContain('M-Board60')
    expect(text).toContain('模拟')
    expect(text).toContain('主账户（slot 1）')
    expect(text).toContain('600000×100')
    expect(text).toContain('买入 100 股 @ 12.34（信号日 2026-12-20）')
    wrapper.unmount()
  })

  it('无事件时渲染空态', () => {
    const wrapper = mount(RunDetailDrawer, {
      props: { open: true, run, accounts, events: [], loading: false },
      global: { stubs },
    })
    expect(wrapper.find('.state-stub').text()).toBe('还没有事件')
    wrapper.unmount()
  })

  it('事件加载中显示占位文案', () => {
    const wrapper = mount(RunDetailDrawer, {
      props: { open: true, run, accounts, events: [], loading: true },
      global: { stubs },
    })
    expect(wrapper.text()).toContain('加载中…')
    wrapper.unmount()
  })

  it('详情刷新失败显示告警并可点击重试', async () => {
    const wrapper = mount(RunDetailDrawer, {
      props: { open: true, run, accounts, events, loading: false, refreshError: 'detail 500' },
      global: {
        stubs: {
          ...stubs,
          'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
          'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
        },
      },
    })
    expect(wrapper.text()).toContain('详情读取失败：detail 500')
    await wrapper.find('.alert-stub .btn-stub').trigger('click')
    expect(wrapper.emitted('retry')).toBeTruthy()
    wrapper.unmount()
  })
})
