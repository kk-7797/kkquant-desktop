import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const update = vi.hoisted(() => ({
  downloading: null as unknown,
  downloadProgress: null as unknown,
  downloadAndInstall: vi.fn()
}))
const env = vi.hoisted(() => ({ tauri: true }))
const invokeMock = vi.hoisted(() => vi.fn())
const msg = vi.hoisted(() => ({ info: vi.fn(), error: vi.fn() }))

vi.mock('@/composables/useUpdate', async () => {
  const { ref } = await import('vue')
  update.downloading = ref(false)
  update.downloadProgress = ref(0)
  return { useUpdate: () => update }
})
vi.mock('@/composables/useTauri', () => ({ isTauri: () => env.tauri, invoke: invokeMock }))
vi.mock('element-plus', () => ({ ElMessage: msg }))

import UpdatePrompt from '../UpdatePrompt.vue'

const stubs = {
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue', 'title'],
    template: '<div class="dialog-stub" :data-open="String(modelValue)"><slot /></div>'
  },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><slot name="title" />{{ title }}<slot /></div>'
  },
  'el-progress': {
    props: ['percentage'],
    template: '<div class="progress-stub">{{ percentage }}%</div>'
  },
  'el-button': {
    props: ['disabled', 'loading'],
    template: '<button class="btn-stub" :disabled="disabled"><slot /></button>'
  }
}

function mountPrompt(info = { available: true, version: '1.0.51', notes: '修复启动白屏' }) {
  return mount(UpdatePrompt, {
    props: { modelValue: true, info },
    global: { stubs }
  })
}

function buttonByText(wrapper: ReturnType<typeof mountPrompt>, text: string) {
  return wrapper.findAll('.btn-stub').find((b) => b.text().includes(text))
}

describe('UpdatePrompt 启动更新提示', () => {
  beforeEach(() => {
    vi.stubGlobal('__APP_VERSION__', '1.0.50')
    ;(update.downloading as { value: boolean }).value = false
    ;(update.downloadProgress as { value: number }).value = 0
    update.downloadAndInstall.mockReset().mockResolvedValue(undefined)
    env.tauri = true
    invokeMock.mockReset().mockResolvedValue(undefined)
    msg.info.mockReset()
    msg.error.mockReset()
  })

  it('展示当前/最新版本、更新说明与“本地数据不删除”承诺', () => {
    const wrapper = mountPrompt()
    const text = wrapper.text()
    expect(text).toContain('v1.0.51')
    expect(text).toContain('当前版本 v1.0.50')
    expect(text).toContain('修复启动白屏')
    expect(text).toContain('不会删除本地数据')
    expect(text).toContain('~/.quant-desk')
    expect(buttonByText(wrapper, '立即更新')).toBeTruthy()
    wrapper.unmount()
  })

  it('“稍后”关闭提示，不触发下载', async () => {
    const wrapper = mountPrompt()
    await buttonByText(wrapper, '稍后')!.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([false])
    expect(update.downloadAndInstall).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('“立即更新”触发一键下载安装', async () => {
    const wrapper = mountPrompt()
    await buttonByText(wrapper, '立即更新')!.trigger('click')
    await flushPromises()
    expect(update.downloadAndInstall).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('更新失败时展示具体错误，不静默吞掉', async () => {
    update.downloadAndInstall.mockRejectedValueOnce(new Error('签名校验失败'))
    const wrapper = mountPrompt()
    await buttonByText(wrapper, '立即更新')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('更新失败：签名校验失败')
    wrapper.unmount()
  })

  it('下载中显示进度、隐藏“稍后”并禁用更新按钮', async () => {
    ;(update.downloading as { value: boolean }).value = true
    ;(update.downloadProgress as { value: number }).value = 42
    const wrapper = mountPrompt()
    expect(wrapper.find('.progress-stub').text()).toContain('42%')
    expect(buttonByText(wrapper, '稍后')).toBeUndefined()
    const btn = buttonByText(wrapper, '正在下载并安装 42%')!
    expect(btn).toBeTruthy()
    expect((btn.element as HTMLButtonElement).disabled).toBe(true)
    wrapper.unmount()
  })

  it('自动更新不可用时可以打开发布页', async () => {
    const wrapper = mountPrompt()
    await buttonByText(wrapper, '打开发布页')!.trigger('click')
    await flushPromises()
    expect(invokeMock).toHaveBeenCalledWith('open_release_page')
    wrapper.unmount()
  })
})
