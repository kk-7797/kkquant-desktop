/**
 * 策略「数据需求」可复用编辑器（KKQ-IMP-DATA-002 P1/P2）。
 *
 * 这个组件是从 `StrategyLocalPanel.vue` 抽出来挂到真实页面上的：
 * - 能力名说中文，缺失能力用 danger tag；
 * - 日线锁定必需，不能取消；
 * - 保存按 required/optional 生成 manifest，保留 historyBars 等其它字段。
 */
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const updateReq = vi.fn()

vi.mock('@/api/modules/data-capability', () => ({
  updateStrategyDataRequirements: (...a: unknown[]) => updateReq(...a)
}))

vi.mock('@/composables/useCapabilitySummary', () => {
  const caps = [
    { id: 'bar.daily', label: '日线', planned: false, status: 'ok' },
    { id: 'limit.pool', label: '涨停池', planned: false, status: 'ok' },
    { id: 'sector.member', label: '板块成分', planned: false, status: 'absent' }
  ]
  const statusMap: Record<string, string> = {
    'bar.daily': 'ok',
    'limit.pool': 'ok',
    'sector.member': 'absent'
  }
  return {
    useCapabilitySummary: () => ({
      capabilities: { value: caps },
      ensure: vi.fn(async () => {}),
      statusOf: (id: string) => statusMap[id]
    })
  }
})

import StrategyDataReqEditor from '@/views/agent/components/StrategyDataReqEditor.vue'

const strategy = {
  id: 's-1',
  name: '板块轮动',
  status: 'verified',
  version: 1,
  params: {},
  data_requirements: {
    inferred: false,
    historyBars: 120,
    adjust: 'none',
    required: ['bar.daily', 'sector.member'],
    optional: []
  }
}

function findButton(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find((b) => b.text().trim() === text)
}

describe('StrategyDataReqEditor', () => {
  beforeEach(() => {
    updateReq.mockReset()
    updateReq.mockResolvedValue({ strategy: {}, dataCheck: { summary: '必需数据齐', blocked: false } })
  })

  // 对话框 teleport 到 body：不清掉会把上一个用例的弹窗留给下一个用例
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('中文徽标 + 缺失能力红标', () => {
    const wrapper = mount(StrategyDataReqEditor, {
      props: { strategy: strategy as never },
      global: { plugins: [ElementPlus] }
    })
    expect(wrapper.text()).toContain('数据需求')
    expect(wrapper.text()).toContain('日线')
    expect(wrapper.text()).toContain('板块成分')
    expect(wrapper.text()).not.toContain('sector.member')
    const danger = wrapper.findAll('.el-tag--danger')
    expect(danger.some((t) => t.text().includes('板块成分'))).toBe(true)
  })

  it('编辑保存：日线锁定、保留 historyBars，按 required/optional 提交', async () => {
    const wrapper = mount(StrategyDataReqEditor, {
      props: { strategy: strategy as never },
      global: { plugins: [ElementPlus] },
      attachTo: document.body
    })
    await findButton(wrapper, '编辑')!.trigger('click')
    await flushPromises()
    // 对话框 teleport 到 body，不在组件 wrapper 内
    expect(document.body.textContent).toContain('编辑数据需求')
    expect(document.body.textContent).toContain('未启动')

    const buttons = Array.from(document.body.querySelectorAll('button'))
    const save = buttons.find((b) => b.textContent?.trim() === '保存')
    expect(save).toBeTruthy()
    save!.click()
    await flushPromises()

    expect(updateReq).toHaveBeenCalledTimes(1)
    const [id, manifest] = updateReq.mock.calls[0]
    expect(id).toBe('s-1')
    expect(manifest.required).toEqual(['bar.daily', 'sector.member'])
    expect(manifest.optional).toEqual([])
    expect(manifest.historyBars).toBe(120)
    expect(wrapper.emitted('saved')).toBeTruthy()
    wrapper.unmount()
  })

  it('契约里有词表外/规划中能力时，编辑保存不能把它静默删掉', async () => {
    const planned = {
      ...(strategy as unknown as Record<string, unknown>),
      data_requirements: {
        historyBars: 60,
        required: ['bar.daily', 'fundamental.report'],
        optional: []
      }
    } as never
    const wrapper = mount(StrategyDataReqEditor, {
      props: { strategy: planned as never },
      global: { plugins: [ElementPlus] },
      attachTo: document.body
    })
    expect(wrapper.text()).toContain('财务报表')

    await findButton(wrapper, '编辑')!.trigger('click')
    await flushPromises()
    const buttons = Array.from(document.body.querySelectorAll('button'))
    buttons.find((b) => b.textContent?.trim() === '保存')!.click()
    await flushPromises()

    const [, manifest] = updateReq.mock.calls[0]
    expect(manifest.required).toEqual(['bar.daily', 'fundamental.report'])
    wrapper.unmount()
  })
})

