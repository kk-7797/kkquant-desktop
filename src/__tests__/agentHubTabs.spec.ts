/**
 * 交易页签随实盘 / 模拟切换（2026-11-22 用户要求）。
 *
 * 口径：切到实盘后，交易里的「模拟盘」页签换成「实盘」，内容是只读的券商资金账户；
 * 切回模拟盘恢复「模拟盘」页签。页签组件本身固定（TradingLedgerTab），只换名字与内部视图，
 * 避免 KeepAlive 因为换 async 组件而白屏。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent } from 'vue'

vi.mock('@/api/modules/user', () => ({
  updateUserSettings: vi.fn().mockResolvedValue({ data: { code: 200 } }),
  getUserSettings: vi.fn().mockResolvedValue({ data: { data: {} } })
}))

const storage = new Map<string, string>()
vi.mock('@/utils/storage', () => ({
  secureStorage: {
    get: (k: string) => storage.get(k) ?? null,
    set: (k: string, v: string) => {
      storage.set(k, v)
    },
    remove: (k: string) => {
      storage.delete(k)
    }
  }
}))

const replace = vi.fn()
const route = {
  path: '/agent/trading-hub',
  query: {} as Record<string, string>,
  meta: {
    hubTabs: [
      {
        key: 'paper',
        label: '模拟盘',
        liveLabel: '实盘',
        load: async () => defineComponent({ template: '<div class="ledger-stub">账本</div>' })
      },
      {
        key: 'runs',
        label: '策略运行',
        load: async () => defineComponent({ template: '<div class="runs-stub">运行</div>' })
      }
    ]
  }
}

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ replace, push: vi.fn() })
}))

// api/base 会在模块顶层拿默认 router 做 401 跳转；别让它真的去 createRouter
vi.mock('@/router', () => ({ default: { push: vi.fn(), replace: vi.fn() } }))

import AgentHub from '@/views/agent/AgentHub.vue'
import TradingLedgerTab from '@/views/agent/TradingLedgerTab.vue'
import { useTradingModeStore } from '@/stores/trading-mode'

function tabLabels(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('.hub-tab').map((b) => b.text())
}

describe('交易页签名称随交易模式切换', () => {
  beforeEach(() => {
    storage.clear()
    setActivePinia(createPinia())
    route.query = {}
  })

  it('模拟盘：页签是「模拟盘」', async () => {
    const wrapper = mount(AgentHub)
    await flushPromises()
    expect(tabLabels(wrapper)).toEqual(['模拟盘', '策略运行'])
  })

  it('实盘：第一个页签换成「实盘」，其它页签不变', async () => {
    const store = useTradingModeStore()
    await store.setMode('LIVE', { localOnly: true })
    const wrapper = mount(AgentHub)
    await flushPromises()
    expect(tabLabels(wrapper)).toEqual(['实盘', '策略运行'])
  })

  it('切回模拟盘：页签恢复「模拟盘」，不需要重建页签组件', async () => {
    const store = useTradingModeStore()
    await store.setMode('LIVE', { localOnly: true })
    const wrapper = mount(AgentHub)
    await flushPromises()
    await store.setMode('SIM', { localOnly: true })
    await flushPromises()
    expect(tabLabels(wrapper)).toEqual(['模拟盘', '策略运行'])
  })
})

describe('TradingLedgerTab 内部视图', () => {
  beforeEach(() => {
    storage.clear()
    setActivePinia(createPinia())
  })

  const stubs = {
    PaperView: { template: '<div class="paper-stub">模拟账本</div>' },
    LiveView: { template: '<div class="live-stub">真实资金</div>' }
  }

  it('模拟盘渲染模拟账本，实盘渲染只读实盘视图', async () => {
    const store = useTradingModeStore()
    const wrapper = mount(TradingLedgerTab, { global: { stubs } })
    await flushPromises()
    expect(wrapper.find('.paper-stub').exists()).toBe(true)
    expect(wrapper.find('.live-stub').exists()).toBe(false)

    await store.setMode('LIVE', { localOnly: true })
    await flushPromises()
    expect(wrapper.find('.live-stub').exists()).toBe(true)
    expect(wrapper.find('.paper-stub').exists()).toBe(false)
  })
})
