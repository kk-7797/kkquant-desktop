import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import StartRunDialog from '../StartRunDialog.vue'

const stubs = {
  'el-dialog': {
    props: ['modelValue', 'title', 'width'],
    emits: ['update:modelValue'],
    template: '<div v-if="modelValue" class="dialog-stub"><h3>{{ title }}</h3><slot /><slot name="footer" /></div>',
  },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div class="form-item"><slot /></div>' },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': { template: '<div class="option-stub" />' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio-button': { template: '<span><slot /></span>' },
  'el-input': { template: '<input />' },
  'el-input-number': { template: '<input />' },
  'el-collapse': { template: '<div><slot /></div>' },
  'el-collapse-item': { template: '<div><slot /></div>' },
  'el-alert': {
    props: ['title', 'description'],
    template: '<div class="alert-stub">{{ title }}｜{{ description }}</div>',
  },
  'el-checkbox': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<button class="checkbox-stub" @click="$emit(\'update:modelValue\', !modelValue)"><slot /></button>',
  },
  'el-button': {
    props: ['disabled', 'loading', 'type'],
    emits: ['click'],
    template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  LiveFundsCard: {
    props: ['account', 'available', 'loading', 'error', 'at', 'channel'],
    emits: ['refresh'],
    template: '<button class="funds-stub" @click="$emit(\'refresh\')">{{ channel }}</button>',
  },
  StrategyDataReqEditor: { template: '<div class="data-req-stub" />' },
}

const baseProps = {
  open: true,
  form: {
    strategyId: '',
    target: 'local',
    mode: 'sim',
    channel: '',
    symbols: '',
    capital: 100000,
    tickInterval: 60,
    accountSlot: 0,
  },
  strategies: [],
  selectedStrategy: null,
  selectedPublished: false,
  selectedDataNote: '',
  sharedStrategies: [],
  sharedPick: '',
  sharedError: '',
  copyingKey: '',
  cloudBlockedReason: '',
  cloudGate: { ok: true },
  accounts: [],
  accountsError: '',
  channels: [],
  channelsError: '',
  liveFunds: null,
  liveAvailable: null,
  liveFundsLoading: false,
  liveFundsError: '',
  liveFundsAt: null,
  selectedAccount: null,
  selectedChannel: null,
  isCrossStrategy: false,
  symbolWillAuto: false,
  liveConfirmed: false,
  starting: false,
  canSubmit: false,
  submitDisabledReason: '',
  standalone: true,
}

function mountDialog(overrides: Record<string, unknown> = {}) {
  return mount(StartRunDialog, {
    props: { ...baseProps, ...overrides },
    global: { stubs },
  })
}

describe('StartRunDialog 启动运行弹窗', () => {
  it('模拟本机：空策略告警、账户读取失败可重试，取消关闭、按钮禁用态与原因可见', async () => {
    const wrapper = mountDialog({
      accountsError: 'acct 500',
      submitDisabledReason: '请先选择策略',
    })
    expect(wrapper.text()).toContain('启动模拟运行')
    expect(wrapper.text()).toContain('本机还没有可运行的策略')
    expect(wrapper.text()).toContain('账户读取失败：acct 500')
    expect(wrapper.text()).toContain('请先选择策略')

    const buttons = wrapper.findAll('.btn-stub')
    expect(buttons.map((b) => b.text())).toEqual(['重试', '取消', '启动模拟'])
    expect((buttons[2].element as HTMLButtonElement).disabled).toBe(true)

    await buttons[0].trigger('click')
    expect(wrapper.emitted('retry-accounts')).toEqual([[]])

    await buttons[1].trigger('click')
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    wrapper.unmount()
  })

  it('实盘本机：展示实盘风险确认与资金卡，勾选/刷新事件上抛', async () => {
    const wrapper = mountDialog({
      form: { ...baseProps.form, mode: 'live' },
      canSubmit: true,
    })
    expect(wrapper.text()).toContain('启动实盘运行（真实资金）')
    expect(wrapper.text()).toContain('实盘运行说明')
    expect(wrapper.find('.funds-stub').text()).toBe('')

    await wrapper.find('.checkbox-stub').trigger('click')
    expect(wrapper.emitted('update:live-confirmed')).toEqual([[true]])

    await wrapper.find('.funds-stub').trigger('click')
    expect(wrapper.emitted('refresh-funds')).toEqual([['kktrade']])

    const buttons = wrapper.findAll('.btn-stub')
    expect(buttons.map((b) => b.text())).toEqual(['取消', '确认启动实盘'])
    await buttons[1].trigger('click')
    expect(wrapper.emitted('submit')).toEqual([[]])
    wrapper.unmount()
  })

  it('云端运行：标题切换且转存闸门提示可见', () => {
    const wrapper = mountDialog({
      form: { ...baseProps.form, target: 'cloud' },
      cloudBlockedReason: '策略还没有转存到云端',
      cloudGate: { ok: false, action: 'transfer' },
    })
    expect(wrapper.text()).toContain('启动云端模拟运行')
    expect(wrapper.text()).toContain('策略还没有转存到云端')
    expect(wrapper.text()).toContain('转存到云端')
    wrapper.unmount()
  })
})