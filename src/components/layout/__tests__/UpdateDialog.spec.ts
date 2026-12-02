import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const update = vi.hoisted(() => ({
  checking: false,
  downloading: false,
  downloadProgress: 0,
  checkUpdate: vi.fn(),
  downloadAndInstall: vi.fn(),
}))
const desktopState = vi.hoisted(() => ({
  updateInfo: { available: false, version: '', notes: '' },
}))
const userState = vi.hoisted(() => ({ isStandalone: false }))
const env = vi.hoisted(() => ({ tauri: true }))
const invokeMock = vi.hoisted(() => vi.fn())
const msg = vi.hoisted(() => ({ info: vi.fn(), error: vi.fn() }))

vi.mock('@/composables/useUpdate', () => ({ useUpdate: () => update }))
vi.mock('@/stores/desktop', () => ({ useDesktopStore: () => desktopState }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('@/composables/useTauri', () => ({ isTauri: () => env.tauri, invoke: invokeMock }))
vi.mock('element-plus', () => ({ ElMessage: msg }))

import UpdateDialog from '../UpdateDialog.vue'

const stubs = {
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue', 'title'],
    template: '<div class="dialog-stub" :data-open="String(modelValue)"><slot /></div>',
  },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-progress': {
    props: ['percentage'],
    template: '<div class="progress-stub">{{ percentage }}%</div>',
  },
  'el-button': {
    props: ['disabled', 'loading'],
    template: '<button class="btn-stub" :disabled="disabled"><slot /></button>',
  },
}

function mountDialog() {
  return mount(UpdateDialog, { global: { stubs } })
}

function open(wrapper: ReturnType<typeof mountDialog>) {
  return (wrapper.vm as unknown as { open: () => void }).open()
}

function buttonByText(wrapper: ReturnType<typeof mountDialog>, text: string) {
  return wrapper.findAll('.btn-stub').find((b) => b.text().includes(text))
}

describe('UpdateDialog 检查更新弹窗', () => {
  beforeEach(() => {
    vi.stubGlobal('__APP_VERSION__', '1.0.49')
    update.checking = false
    update.downloading = false
    update.downloadProgress = 0
    update.checkUpdate.mockReset().mockResolvedValue({ available: false })
    update.downloadAndInstall.mockReset().mockResolvedValue(undefined)
    desktopState.updateInfo = { available: false, version: '', notes: '' }
    userState.isStandalone = false
    env.tauri = true
    invokeMock.mockReset().mockResolvedValue(undefined)
    msg.info.mockReset()
    msg.error.mockReset()
  })

  it('open 后立即检查更新；有新版本时展示版本、更新说明与安装按钮', async () => {
    desktopState.updateInfo = { available: true, version: '1.0.50', notes: '修复启动白屏' }
    update.checkUpdate.mockResolvedValue({ available: true, version: '1.0.50' })
    const wrapper = mountDialog()

    open(wrapper)
    await flushPromises()

    expect(wrapper.findComponent({ name: 'ElDialog' }).props('modelValue')).toBe(true)
    expect(update.checkUpdate).toHaveBeenCalledTimes(1)
    expect(msg.info).toHaveBeenCalledWith('发现新版本 v1.0.50')
    const text = wrapper.text()
    expect(text).toContain('发现新版本 v1.0.50')
    expect(text).toContain('修复启动白屏')
    expect(text).toContain('下载并安装')
    expect(text).toContain('当前 v1.0.49')
    wrapper.unmount()
  })

  it('检查请求失败：明确说失败并保留手动下载入口，不谎报已是最新', async () => {
    update.checkUpdate.mockRejectedValueOnce(new Error('404'))
    const wrapper = mountDialog()

    open(wrapper)
    await flushPromises()

    expect(wrapper.text()).toContain('检查更新失败')
    expect(wrapper.text()).not.toContain('当前已是最新版本')
    expect(wrapper.text()).toContain('打开发布页')
    wrapper.unmount()
  })

  it('单机模式同样执行检查；检查成功且无更新时显示已是最新', async () => {
    userState.isStandalone = true
    update.checkUpdate.mockResolvedValue({ available: false, version: '' })
    const wrapper = mountDialog()

    open(wrapper)
    await flushPromises()

    expect(update.checkUpdate).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('当前已是最新版本')
    expect(wrapper.text()).toContain('打开发布页')
    wrapper.unmount()
  })

  it('下载安装成功不弹错误；失败提示稍后重试', async () => {
    desktopState.updateInfo = { available: true, version: '1.0.50', notes: 'notes' }
    update.checkUpdate.mockResolvedValue({ available: true, version: '1.0.50' })
    const wrapper = mountDialog()

    open(wrapper)
    await flushPromises()
    await buttonByText(wrapper, '下载并安装')!.trigger('click')
    await flushPromises()
    expect(update.downloadAndInstall).toHaveBeenCalledTimes(1)
    expect(msg.error).not.toHaveBeenCalled()

    update.downloadAndInstall.mockRejectedValueOnce(new Error('下载中断'))
    await buttonByText(wrapper, '下载并安装')!.trigger('click')
    await flushPromises()
    expect(msg.error).toHaveBeenCalledWith('下载失败，请稍后重试')
    wrapper.unmount()
  })

  it('下载中：进度条显示百分比，安装按钮禁用并改为下载中', async () => {
    desktopState.updateInfo = { available: true, version: '1.0.50', notes: 'notes' }
    update.checkUpdate.mockResolvedValue({ available: true, version: '1.0.50' })
    update.downloading = true
    update.downloadProgress = 42
    const wrapper = mountDialog()

    open(wrapper)
    await flushPromises()

    expect(wrapper.find('.progress-stub').text()).toContain('42%')
    const btn = buttonByText(wrapper, '下载中...')!
    expect(btn).toBeTruthy()
    expect((btn.element as HTMLButtonElement).disabled).toBe(true)
    wrapper.unmount()
  })

  it('非 Tauri：手动入口提示访问发布页；Tauri 下调起打开发布页命令', async () => {
    env.tauri = false
    const browserWrapper = mountDialog()
    open(browserWrapper)
    await flushPromises()
    await buttonByText(browserWrapper, '打开发布页')!.trigger('click')
    await flushPromises()
    expect(msg.info).toHaveBeenCalledWith('请手动访问 gitee.com/qink3636/kkquant-desktop/releases')
    expect(invokeMock).not.toHaveBeenCalled()
    browserWrapper.unmount()

    env.tauri = true
    const tauriWrapper = mountDialog()
    open(tauriWrapper)
    await flushPromises()
    await buttonByText(tauriWrapper, '打开发布页')!.trigger('click')
    await flushPromises()
    expect(invokeMock).toHaveBeenCalledWith('open_release_page')
    tauriWrapper.unmount()
  })
})
