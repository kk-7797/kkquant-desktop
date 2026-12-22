import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  getEmergencyAudit: vi.fn(),
  emergencyAllStop: vi.fn(),
  emergencyAllClose: vi.fn(),
  emergencyCancel: vi.fn(),
  emergencyTighten: vi.fn(),
  prompt: vi.fn(),
  confirm: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: (...a: unknown[]) => mocks.success(...a), error: (...a: unknown[]) => mocks.error(...a) },
  ElMessageBox: {
    prompt: (...a: unknown[]) => mocks.prompt(...a),
    confirm: (...a: unknown[]) => mocks.confirm(...a),
  },
}))
vi.mock('@/api/modules/local', () => ({
  getEmergencyAudit: (...a: unknown[]) => mocks.getEmergencyAudit(...a),
  emergencyAllStop: (...a: unknown[]) => mocks.emergencyAllStop(...a),
  emergencyAllClose: (...a: unknown[]) => mocks.emergencyAllClose(...a),
  emergencyCancel: (...a: unknown[]) => mocks.emergencyCancel(...a),
  emergencyTighten: (...a: unknown[]) => mocks.emergencyTighten(...a),
}))
vi.mock('@/utils/channel-label', () => ({ channelLabelText: (c: string) => String(c).toUpperCase() }))

import RunsEmergencyPanel from '../RunsEmergencyPanel.vue'

const stubs = {
  'el-button': {
    props: ['loading'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}</div>' },
}

function mountPanel(overrides: Record<string, unknown> = {}) {
  return mount(RunsEmergencyPanel, {
    props: {
      runs: [],
      formMode: 'sim',
      formChannel: '',
      ...overrides,
    } as never,
    global: { stubs },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.getEmergencyAudit.mockResolvedValue({ log: [] })
  mocks.emergencyAllStop.mockResolvedValue({ ok: true })
  mocks.emergencyAllClose.mockResolvedValue({ ok: true })
  mocks.emergencyCancel.mockResolvedValue({ ok: true })
  mocks.emergencyTighten.mockResolvedValue({ ok: true })
})

describe('RunsEmergencyPanel 紧急处置', () => {
  it('通道优先取运行中实盘实例，其次表单实盘通道，最后 fqgate 兜底', () => {
    const w1 = mountPanel({
      runs: [
        { mode: 'live', status: 'running', channel: 'guling' },
        { mode: 'sim', status: 'running', channel: 'sim' },
      ],
    })
    expect(w1.text()).toContain('通道 GULING')
    w1.unmount()

    const w2 = mountPanel({ formMode: 'live', formChannel: 'guling' })
    expect(w2.text()).toContain('通道 GULING')
    w2.unmount()

    const w3 = mountPanel()
    expect(w3.text()).toContain('通道 KKTRADE')
    w3.unmount()
  })

  it('一键全平需输入确认并作用于运行中通道，成功后刷新审计', async () => {
    mocks.prompt.mockResolvedValue({ value: '确认' })
    mocks.getEmergencyAudit.mockResolvedValue({ log: [{ at: '2026-12-20', action: 'close' }] })
    const wrapper = mountPanel({
      runs: [{ mode: 'live', status: 'running', channel: 'guling' }],
    })
    const closeBtn = wrapper.findAll('.btn-stub').find((b) => b.text().includes('一键全平'))
    await closeBtn!.trigger('click')
    await flushPromises()
    expect(mocks.prompt).toHaveBeenCalledTimes(1)
    expect(mocks.emergencyAllClose).toHaveBeenCalledWith('guling')
    expect(wrapper.text()).toContain('最近审计')
    expect(wrapper.text()).toContain('close')
    wrapper.unmount()
  })

  it('确认框取消时不调用应急接口', async () => {
    mocks.confirm.mockRejectedValue(new Error('cancel'))
    const wrapper = mountPanel()
    const stopBtn = wrapper.findAll('.btn-stub').find((b) => b.text().includes('一键全停'))
    await stopBtn!.trigger('click')
    await flushPromises()
    expect(mocks.emergencyAllStop).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})