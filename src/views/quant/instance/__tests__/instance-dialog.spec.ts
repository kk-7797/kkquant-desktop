/**
 * 启动实例对话框（B3-9）：券商凭证 / 执行通道 / 通道就绪明细加载失败显式提示并可重试
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const brokerApi = vi.hoisted(() => ({
  listCredentials: vi.fn(), getChannels: vi.fn(), getTradeChannels: vi.fn(),
}))
vi.mock('@/api/modules/broker', () => ({ brokerApi }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/components/business/relay/RelayChecklistCard.vue', () => ({ default: { template: '<div class="checklist-stub" />' } }))

import StartInstanceDialog from '../components/StartInstanceDialog.vue'

const stubs = {
  'el-dialog': {
    emits: ['open', 'update:modelValue'],
    mounted(this: { $emit: (e: string) => void }) { this.$emit('open') },
    template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>',
  },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': { template: '<span />' },
  'el-input': true,
  'el-input-number': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
}

const baseProps = {
  modelValue: true,
  startingNew: false,
  startForm: { strategyId: undefined, accountId: '', brokerName: '', brokerCredentialId: undefined, initialCapital: 100000, broker: '', accountNo: '', slot: '', accountBindingId: '', remark: '' },
  startDialog: { canStart: true, quotaExceeded: false, duplicateInstance: false, bindingIncomplete: false, gateBlockers: [], statusLoading: false, configStatus: null, channel: 'relay', channelReady: false },
  publishedStrategies: [],
  selectedStrategyVersion: '',
  relayAccounts: [],
  relayAccountsLoading: false,
}

const mountDialog = () => mount(StartInstanceDialog, { props: baseProps as never, global: { stubs } })

describe('B3-9 启动实例对话框加载失败提示', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('券商凭证/执行通道/就绪明细加载失败均显式提示，重试后恢复', async () => {
    brokerApi.listCredentials.mockRejectedValueOnce(new Error('cred 500')).mockResolvedValueOnce([{ credentialId: 1, brokerName: 'relay', accountId: 'SIM-001' }])
    brokerApi.getChannels.mockRejectedValueOnce(new Error('channels 500')).mockResolvedValueOnce([{ name: 'quantdesk-kktrade', available: true }])
    brokerApi.getTradeChannels.mockRejectedValueOnce(new Error('trade-channels 500')).mockResolvedValueOnce({ channels: [] })
    const w = mountDialog()
    await flushPromises()
    expect(w.text()).toContain('券商凭证加载失败：cred 500')
    expect(w.text()).toContain('执行通道加载失败：channels 500')
    expect(w.text()).toContain('通道启用前置明细加载失败（就绪原因可能不完整）：trade-channels 500')
    for (const b of w.findAll('.btn-stub').filter((x) => x.text().includes('重试'))) await b.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('券商凭证加载失败')
    expect(w.text()).not.toContain('执行通道加载失败')
    expect(w.text()).not.toContain('通道启用前置明细加载失败')
    w.unmount()
  })

  it('已发布策略读取失败显式提示并触发重试，不误显示暂无已发布策略', async () => {
    brokerApi.listCredentials.mockResolvedValue([])
    brokerApi.getChannels.mockResolvedValue([])
    brokerApi.getTradeChannels.mockResolvedValue({ channels: [] })
    const w = mount(StartInstanceDialog, {
      props: { ...baseProps, strategiesError: 'strategies 500' } as never,
      global: { stubs },
    })
    await flushPromises()
    expect(w.text()).toContain('已发布策略读取失败：strategies 500')
    expect(w.text()).not.toContain('暂无已发布策略')
    const retry = w.findAll('.btn-stub').find((b) => b.text().includes('重试') && b.attributes('data-none') === undefined)
    expect(retry).toBeTruthy()
    const alerts = w.findAll('.alert-stub').filter((a) => a.text().includes('已发布策略读取失败'))
    await alerts[0].find('.btn-stub').trigger('click')
    expect(w.emitted('refresh-strategies')).toHaveLength(1)
    w.unmount()
  })

  it('中继配置快照与中继账户列表读取失败显式提示并触发重试', async () => {
    brokerApi.listCredentials.mockResolvedValue([])
    brokerApi.getChannels.mockResolvedValue([])
    brokerApi.getTradeChannels.mockResolvedValue({ channels: [] })
    const w = mount(StartInstanceDialog, {
      props: { ...baseProps, configStatusError: 'config 500', relayAccountsError: 'accounts 500' } as never,
      global: { stubs },
    })
    await flushPromises()
    expect(w.text()).toContain('中继配置就绪快照读取失败：config 500')
    expect(w.text()).toContain('中继账户列表加载失败：accounts 500')
    const configRetry = w.findAll('.alert-stub').find((a) => a.text().includes('中继配置就绪快照读取失败'))!.find('.btn-stub')
    await configRetry.trigger('click')
    expect(w.emitted('refresh-config')).toHaveLength(1)
    const accountRetry = w.findAll('.btn-stub').find((b) => b.element.closest('.form-hint--danger') && b.text().includes('重试'))!
    await accountRetry.trigger('click')
    expect(w.emitted('refresh-accounts')).toHaveLength(1)
    w.unmount()
  })
})