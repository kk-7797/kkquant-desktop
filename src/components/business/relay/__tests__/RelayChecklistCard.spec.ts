import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import type { RelayConfigStatus } from '@/api/modules/quant'
import type { TradeChannelItem, TradeChannelsResult } from '@/api/modules/broker'
import RelayChecklistCard from '../RelayChecklistCard.vue'

/** 全部满足的 kktrade 通道明细 */
const kktradeOk = {
  spec: { code: 'kktrade', name: 'KKTrade 本机交易网关' },
  enablement: { ready: true, blockers: [], blocker_codes: [] },
  pregate: { status: 'ready' },
  contract_gate_ready: true,
  contract_gate_enforced: true,
} as unknown as TradeChannelItem

const metaOk = { unreachable: false, javaEnabled: true } as unknown as TradeChannelsResult

/** 旧调用点透传的脱敏状态，仅用于设备信息展示 */
const statusWithDeviceId = {
  deviceIdMasked: 'abc…xyz',
} as unknown as RelayConfigStatus

const readyProps = {
  channelItem: kktradeOk,
  tradeChannelsMeta: metaOk,
  channelRegistered: true,
  channelAvailable: true,
}

const blockedProps = {
  ...readyProps,
  channelAvailable: false,
  channelItem: {
    ...kktradeOk,
    enablement: { ready: false, blockers: ['缺少 QD 通道令牌'], blocker_codes: ['token_missing'] },
  } as unknown as TradeChannelItem,
}

const stubs = {
  'el-card': { template: '<div class="card-stub"><slot name="header" /><slot /></div>' },
  'el-skeleton': { props: ['loading', 'rows'], template: '<div class="skeleton-stub" :data-loading="loading"><slot /></div>' },
  'el-popover': { props: ['disabled'], template: '<div class="popover-stub"><slot name="reference" /><slot /></div>' },
  'el-tag': { props: ['type', 'round'], template: '<span class="tag-stub"><slot /></span>' },
  'el-button': { props: ['disabled', 'loading', 'size', 'type', 'icon'], template: '<button class="btn-stub" :disabled="disabled"><slot /></button>' },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-link': { props: ['type'], template: '<button class="link-stub"><slot /></button>' },
  'el-alert': { props: ['title', 'type'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
}

function mountCard(props: Record<string, unknown> = {}) {
  return mount(RelayChecklistCard, { props: props as never, global: { stubs } })
}

describe('RelayChecklistCard 通道准备度清单卡片', () => {
  it('未拉到通道明细：进入骨架屏加载态', () => {
    const wrapper = mountCard({ status: null, channelItem: null })
    expect(wrapper.find('.skeleton-stub').attributes('data-loading')).toBe('true')
    wrapper.unmount()
  })

  it('全部就绪：展示 KKTrade 标题、6 个检查项与「准备就绪」标签', () => {
    const wrapper = mountCard(readyProps)
    expect(wrapper.text()).toContain('KKTrade 本机交易网关准备度清单')
    expect(wrapper.findAll('.check-item')).toHaveLength(6)
    expect(wrapper.text()).toContain('准备就绪')
    wrapper.unmount()
  })

  it('存在未通过项：展示「暂不可启动实盘」标签', () => {
    const wrapper = mountCard(blockedProps)
    expect(wrapper.text()).toContain('暂不可启动实盘')
    expect(wrapper.text()).not.toContain('准备就绪')
    wrapper.unmount()
  })

  it('softWarning 非阻断提醒：不展示就绪/未就绪状态标签', () => {
    const wrapper = mountCard({ ...readyProps, softWarning: true })
    expect(wrapper.text()).not.toContain('准备就绪')
    expect(wrapper.text()).not.toContain('暂不可启动实盘')
    wrapper.unmount()
  })

  it('点击「刷新状态」按钮抛出 refresh 事件', async () => {
    const wrapper = mountCard(readyProps)
    await wrapper.find('.btn-stub').trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
    wrapper.unmount()
  })

  it('展示当前 Device 脱敏信息；showDeviceId=false 时隐藏设备区', () => {
    const wrapper = mountCard({ ...readyProps, status: statusWithDeviceId })
    expect(wrapper.find('.device-info').exists()).toBe(true)
    expect(wrapper.find('.device-info').text()).toContain('abc…xyz')
    wrapper.unmount()

    const hidden = mountCard({ ...readyProps, status: statusWithDeviceId, showDeviceId: false })
    expect(hidden.find('.device-info').exists()).toBe(false)
    hidden.unmount()
  })

  it('就绪时启动实盘按钮可点击并抛出 startLive；未就绪时禁用', async () => {
    const ready = mountCard({ ...readyProps, showStartLiveButton: true })
    const liveButtons = ready.findAll('.btn-stub')
    const liveBtn = liveButtons[liveButtons.length - 1]
    expect(liveBtn.attributes('disabled')).toBeUndefined()
    await liveBtn.trigger('click')
    expect(ready.emitted('startLive')).toHaveLength(1)
    ready.unmount()

    const blocked = mountCard({ ...blockedProps, showStartLiveButton: true })
    const blockedBtn = blocked.findAll('.btn-stub').pop()!
    expect(blockedBtn.attributes('disabled')).toBeDefined()
    await blockedBtn.trigger('click')
    expect(blocked.emitted('startLive')).toBeUndefined()
    expect(blocked.text()).toContain('需要先修复上方未通过的检查项')
    blocked.unmount()
  })

  it('未通过项的修复链接抛出对应跳转事件', async () => {
    const wrapper = mountCard(blockedProps)
    const link = wrapper.findAll('.link-stub').find((el) => el.text().includes('通道健康状态'))!
    await link.trigger('click')
    expect(wrapper.emitted('goto:channels')).toHaveLength(1)
    wrapper.unmount()
  })

  it('demo 通道：标题切换为演示撮合，仅 1 个无需校验项', () => {
    const wrapper = mountCard({ channel: 'demo', status: null })
    expect(wrapper.text()).toContain('演示撮合通道（无需真实通道校验）')
    expect(wrapper.findAll('.check-item')).toHaveLength(1)
    wrapper.unmount()
  })
})
