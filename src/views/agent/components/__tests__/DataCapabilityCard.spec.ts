import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import DataCapabilityCard from '../DataCapabilityCard.vue'
import DataCapHelpDrawer from '../DataCapHelpDrawer.vue'

const stubs = {
  'el-button': {
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-switch': {
    props: ['modelValue', 'loading'],
    emits: ['change'],
    template: '<button class="switch-stub" @click="$emit(\'change\', !modelValue)"></button>',
  },
  'el-popover': {
    template: '<div class="pop-stub"><slot name="reference" /><slot /></div>',
  },
  'el-tag': { template: '<span><slot /></span>' },
  DataCapHelpDrawer: {
    props: ['open'],
    emits: ['update:open'],
    template: '<button class="help-stub" @click="$emit(\'update:open\', false)">{{ open }}</button>',
  },
}

function cap(overrides: Record<string, unknown> = {}) {
  return {
    id: 'daily.bars',
    label: '日线',
    description: 'A 股日线',
    grain: ['day'],
    fields: ['open', 'close'],
    frequency: 'daily',
    historyDepthDays: 3650,
    adjustSupported: ['forward'],
    pitRequired: false,
    latencyClass: 'eod',
    license: 'public',
    phase: 'P0',
    planned: false,
    derived: false,
    status: 'ok',
    statusLabel: '可用',
    providers: [{ id: 'kkdate', label: 'kkdate', kind: 'local', status: 'ok', detail: '', latencyMs: 10 }],
    ...overrides,
  }
}

function capsResponse(capabilities: unknown[]) {
  return {
    ok: true,
    generatedAt: '2026-12-20T00:00:00Z',
    summary: { total: capabilities.length, ok: 1, degraded: 0, missing: 0, planned: 0, error: 0, unsupported: 0, empty: 0 },
    capabilities,
    providers: [],
    runs: [],
    lastProbe: { id: 'r1', providerId: 'kkdate', startedAt: '', finishedAt: '', total: 1, ok: 1, failed: 0 },
    probeError: '',
    gateEnabled: false,
  }
}

function baseProps(overrides: Record<string, unknown> = {}) {
  return {
    dataCaps: capsResponse([cap()]),
    dataCapsLoading: false,
    dataCapsProbing: false,
    dataCapsError: '',
    gateOn: false,
    probeAutoOn: false,
    publicSourcesOn: false,
    settingsSaving: false,
    marketBreadth: null,
    marketTurnover: null,
    marketLoading: false,
    focus: false,
    ...overrides,
  } as never
}

describe('DataCapabilityCard 数据能力卡', () => {
  it('展示可用摘要并上抛刷新、探测、开关与说明事件', async () => {
    const wrapper = mount(DataCapabilityCard, {
      props: baseProps(),
      global: { stubs },
    })
    expect(wrapper.text()).toContain('可用 1/1')
    expect(wrapper.text()).toContain('本机行情数据清单')
    const buttons = wrapper.findAll('.btn-stub')
    const byText = (t: string) => buttons.find((b) => b.text().trim() === t)!
    await byText('刷新').trigger('click')
    expect(wrapper.emitted('refresh')).toEqual([[]])
    await byText('重新探测').trigger('click')
    expect(wrapper.emitted('reprobe')).toEqual([[]])
    const switches = wrapper.findAll('.switch-stub')
    await switches[0].trigger('click')
    expect(wrapper.emitted('toggle-data')).toEqual([['data.gate', true]])
    await byText('说明').trigger('click')
    expect(wrapper.findComponent(DataCapHelpDrawer).props('open')).toBe(true)
    wrapper.unmount()
  })

  it('能力行动作按 key 上抛，由父页执行具体 runner', async () => {
    const missingCap = cap({ id: 'market.quotes', label: '实时行情', status: 'absent', statusLabel: '缺失' })
    const wrapper = mount(DataCapabilityCard, {
      props: baseProps({ dataCaps: capsResponse([missingCap]) }),
      global: { stubs },
    })
    const actionBtn = wrapper.findAll('.btn-stub').find((b) => b.text().trim() === '一键启动行情软件')
    expect(actionBtn).toBeTruthy()
    await actionBtn!.trigger('click')
    const emitted = wrapper.emitted('cap-action') as unknown[][]
    expect(emitted).toHaveLength(1)
    expect(emitted[0][0]).toBe('start_market')
    expect((emitted[0][1] as { id: string }).id).toBe('market.quotes')
    wrapper.unmount()
  })

  it('规划中能力折叠展示，展开后能看到条目', async () => {
    const plannedCap = cap({ id: 'tick.l2', label: 'Level-2', description: '十档行情', planned: true, statusLabel: '未接入' })
    const wrapper = mount(DataCapabilityCard, {
      props: baseProps({ dataCaps: capsResponse([cap(), plannedCap]) }),
      global: { stubs },
    })
    expect(wrapper.text()).toContain('后续规划（1）')
    expect(wrapper.text()).not.toContain('十档行情')
    await wrapper.find('.dc-planned-toggle').trigger('click')
    expect(wrapper.text()).toContain('十档行情')
    wrapper.unmount()
  })
})