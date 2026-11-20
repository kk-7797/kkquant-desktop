/**
 * 一键修复环境：点按钮 → 显示阶段进度 → 成功后刷新本机数据 / 失败后展示可定位信息。
 * 修复会删 venv 重装依赖（几分钟），进度可见是硬要求，不能只挂一个转圈。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'

// vi.mock 工厂会被提升到文件顶部，里面引用的变量必须用 vi.hoisted 声明
const mocks = vi.hoisted(() => ({
  repairLocalRuntime: vi.fn(),
  diagnoseLocalRuntime: vi.fn(async () => '自检桩'),
  push: vi.fn()
}))
const { repairLocalRuntime, diagnoseLocalRuntime, push } = mocks

// 必须保留真实导出：StandaloneHome 的间接依赖（api/base → router/index）需要
// createRouter/createWebHistory，裸 mock 会在这里炸掉（既有测试也有这个已知问题）。
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mocks.push, replace: vi.fn(), back: vi.fn() })
  }
})

vi.mock('@/composables/useTauri', () => ({
  isTauri: vi.fn(() => true),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn())
}))

vi.mock('@/api/modules/local', () => ({
  localChat: vi.fn(),
  listLocalStrategyTemplates: vi.fn(async () => ({ templates: [] })),
  listLocalBacktestStrategies: vi.fn(async () => ({ strategies: [] })),
  generateLocalStrategy: vi.fn(),
  runLocalBacktest: vi.fn(),
  getLocalPaperSummaryTyped: vi.fn(async () => null),
  diagnoseLocalRuntime: mocks.diagnoseLocalRuntime,
  repairLocalRuntime: mocks.repairLocalRuntime
}))

import StandaloneHome from '@/views/StandaloneHome.vue'

beforeEach(() => {
  setActivePinia(createPinia())
  push.mockClear()
  repairLocalRuntime.mockReset()
  diagnoseLocalRuntime.mockClear()
})

describe('一键修复本机运行环境', () => {
  it('头部有「一键修复环境」入口', async () => {
    const wrapper = mount(StandaloneHome)
    await flushPromises()
    expect(wrapper.find('.gh-repair-link').exists()).toBe(true)
    expect(wrapper.find('.gh-repair-link').text()).toContain('一键修复环境')
  })

  it('点修复逐阶段显示进度，成功后展示就绪结果', async () => {
    // 服务端模拟：调用期间推两次进度，最后返回成功
    repairLocalRuntime.mockImplementation(async (onProgress) => {
      onProgress({ stage: 'stopping', message: '正在停止本机量化引擎…' })
      onProgress({ stage: 'rebuilding', message: '正在重建隔离环境并安装依赖…' })
      return { ok: true, detail: 'local runtime ready on 127.0.0.1:18788' }
    })

    const wrapper = mount(StandaloneHome)
    await flushPromises()

    await wrapper.find('.gh-repair-link').trigger('click')
    // 进度回调同步更新，invoke 返回前即可见
    expect(wrapper.find('.gh-repair-progress').text()).toContain('重建隔离环境')
    await flushPromises()

    expect(wrapper.text()).toContain('修复完成，本机引擎已就绪')
    expect(wrapper.find('.gh-repair-panel .gh-diag-text').text()).toContain('ready on 127.0.0.1:18788')
    expect(wrapper.find('.gh-repair-link').text()).toContain('一键修复环境')
  })

  it('修复失败时把自检信息原样展示，不吞掉原因', async () => {
    repairLocalRuntime.mockResolvedValue({
      ok: false,
      detail: '修复失败：随包 wheels 缺失\n\n运行环境自检：\n0 个 .whl'
    })

    const wrapper = mount(StandaloneHome)
    await flushPromises()
    await wrapper.find('.gh-repair-link').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('修复未完成')
    const panel = wrapper.find('.gh-repair-panel .gh-diag-text')
    expect(panel.text()).toContain('随包 wheels 缺失')
    expect(panel.text()).toContain('运行环境自检')
  })

  it('修复进行中重复点击不再触发第二次命令', async () => {
    let resolveRepair: ((v: unknown) => void) | undefined
    repairLocalRuntime.mockImplementation(
      () => new Promise((resolve) => { resolveRepair = resolve })
    )

    const wrapper = mount(StandaloneHome)
    await flushPromises()
    const btn = wrapper.find('.gh-repair-link')
    await btn.trigger('click')
    await btn.trigger('click')
    expect(repairLocalRuntime).toHaveBeenCalledTimes(1)

    resolveRepair?.({ ok: true, detail: 'done' })
    await flushPromises()
  })
})
