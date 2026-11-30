import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const elMsg = vi.hoisted(() => ({ warning: vi.fn() }))
const tauriEnv = vi.hoisted(() => ({ enabled: false }))

vi.mock('element-plus', () => ({ ElMessage: elMsg }))
vi.mock('@/config/server', () => ({ isTauriEnv: () => tauriEnv.enabled }))
// 桌面端动态加载的 store / 进程插件在 jsdom 下不存在，统一桩掉；失败分支组件内部已 catch 吞掉
vi.mock('@tauri-apps/plugin-store', () => ({
  load: vi.fn().mockResolvedValue({ set: vi.fn(), save: vi.fn() }),
}))
vi.mock('@tauri-apps/plugin-process', () => ({ exit: vi.fn() }))

import RiskConfirmDialog from '../RiskConfirmDialog.vue'

const stubs = {
  'el-dialog': {
    props: ['modelValue', 'title'],
    template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>',
  },
  'el-alert': { template: '<div class="alert-stub"><slot name="title" /><slot /></div>' },
  'el-button': { props: ['type'], template: '<button class="btn-stub"><slot /></button>' },
}

function mountDialog() {
  return mount(RiskConfirmDialog, { global: { stubs } })
}

function exposedOpen(wrapper: ReturnType<typeof mountDialog>) {
  return (wrapper.vm as unknown as { open: () => Promise<boolean> }).open
}

describe('RiskConfirmDialog 风险声明弹窗', () => {
  beforeEach(() => {
    elMsg.warning.mockReset()
    tauriEnv.enabled = false
  })

  it('暴露 open 方法；打开后渲染四类风险条款', async () => {
    const wrapper = mountDialog()
    const open = exposedOpen(wrapper)
    expect(typeof open).toBe('function')

    open()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('市场风险')
    expect(text).toContain('技术风险')
    expect(text).toContain('网络风险')
    expect(text).toContain('配置风险')
    wrapper.unmount()
  })

  it('点击「我已知晓并同意」：Promise resolve(true)，不弹警告', async () => {
    const wrapper = mountDialog()
    const p = exposedOpen(wrapper)()

    const buttons = wrapper.findAll('.btn-stub')
    await buttons[1].trigger('click')
    await flushPromises()

    await expect(p).resolves.toBe(true)
    expect(elMsg.warning).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('点击「不同意，退出」：Promise resolve(false) 并弹出需同意警告', async () => {
    const wrapper = mountDialog()
    const p = exposedOpen(wrapper)()

    const buttons = wrapper.findAll('.btn-stub')
    await buttons[0].trigger('click')
    await flushPromises()

    await expect(p).resolves.toBe(false)
    expect(elMsg.warning).toHaveBeenCalledTimes(1)
    expect(elMsg.warning.mock.calls[0]?.[0]).toContain('同意风险声明')
    wrapper.unmount()
  })

  it('桌面端同意时仍 resolve(true)，store 写入异常被内部吞掉', async () => {
    tauriEnv.enabled = true
    const wrapper = mountDialog()
    const p = exposedOpen(wrapper)()

    const buttons = wrapper.findAll('.btn-stub')
    await buttons[1].trigger('click')
    await flushPromises()

    await expect(p).resolves.toBe(true)
    expect(elMsg.warning).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
