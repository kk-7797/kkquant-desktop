/**
 * 策略运行页行为安全网（B3-4-4 前置）。
 *
 * 锁两条挂载分支：
 * 1. 离线（本机引擎）模式：挂载后拉本机运行实例 / 通道 / 账户 / 紧急审计，
 *    渲染本机列表页，不挂在线实例面板；
 * 2. 在线模式：只渲染 OnlineRunsPanel，不再向本机引擎发列表请求。
 *
 * 深度对齐 settings-page.spec：挂载冒烟 + 关键互斥分支，不为纯展示分支补全部分支。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  listLocalRuns: vi.fn(),
  listLocalStrategies: vi.fn(),
  listLocalRunChannels: vi.fn(),
  getLocalAccounts: vi.fn(),
  getLocalChannelAccount: vi.fn(),
  getEmergencyAudit: vi.fn(),
  listLibraryStrategies: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: vi.fn() }),
  createRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    beforeEach: vi.fn(),
    afterEach: vi.fn(),
    getRoutes: () => [],
    resolve: () => ({ href: '/' }),
  }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({}),
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
  ElMessageBox: { confirm: vi.fn(), alert: vi.fn() },
}))

const userStore = {
  isOnline: false,
  isStandalone: true,
  sessionMode: 'STANDALONE',
  tenantId: '',
  nickname: '',
}
const tradingMode = {
  mode: 'SIM' as 'SIM' | 'LIVE',
  isLive: false,
  setMode: vi.fn(),
}

vi.mock('@/stores/user', () => ({ useUserStore: () => userStore }))
vi.mock('@/stores/trading-mode', () => ({ useTradingModeStore: () => tradingMode }))

vi.mock('@/api/modules/local', () => ({
  listLocalRuns: (...a: unknown[]) => mocks.listLocalRuns(...a),
  listLocalStrategies: (...a: unknown[]) => mocks.listLocalStrategies(...a),
  listLocalRunChannels: (...a: unknown[]) => mocks.listLocalRunChannels(...a),
  getLocalAccounts: (...a: unknown[]) => mocks.getLocalAccounts(...a),
  getLocalChannelAccount: (...a: unknown[]) => mocks.getLocalChannelAccount(...a),
  getEmergencyAudit: (...a: unknown[]) => mocks.getEmergencyAudit(...a),
  deleteLocalRun: vi.fn(),
  emergencyAllClose: vi.fn(),
  emergencyAllStop: vi.fn(),
  emergencyCancel: vi.fn(),
  emergencyTighten: vi.fn(),
  getLocalRunDetail: vi.fn(),
  generateLocalStrategy: vi.fn(),
  startLocalRun: vi.fn(),
  stopLocalRun: vi.fn(),
  tickLocalRun: vi.fn(),
  transitionLocalStrategy: vi.fn(),
}))

vi.mock('@/api/modules/strategy-library', () => ({
  listLibraryStrategies: (...a: unknown[]) => mocks.listLibraryStrategies(...a),
  mapSharedToLocalTemplate: vi.fn(),
  templateLabel: vi.fn(),
}))

vi.mock('@/api/modules/quant', () => ({
  getInstanceList: vi.fn(),
  startInstance: vi.fn(),
  stopInstance: vi.fn(),
}))

vi.mock('@/api/modules/run-lease', () => ({
  acquireRunLease: vi.fn(),
  getRunLeaseStatus: vi.fn(),
  holderLabel: vi.fn(),
  releaseRunLease: vi.fn(),
}))

vi.mock('@/license/gate', () => ({ ensureLicenseFeature: vi.fn(async () => ({ ok: true })) }))
vi.mock('@/config/runTarget', () => ({ checkRunTarget: vi.fn() }))
vi.mock('@/utils/run-lease-keeper', () => ({ trackRunLease: vi.fn(), untrackRunLease: vi.fn() }))
vi.mock('@/utils/strategy-data-check', () => ({ preflightStrategyData: vi.fn() }))

import RunsView from '../RunsView.vue'
import OnlineRunsPanel from '../components/OnlineRunsPanel.vue'
import RunsEmergencyPanel from '../components/RunsEmergencyPanel.vue'

function mountRuns() {
  return shallowMount(RunsView, {
    global: {
      stubs: {
        'el-table': true,
        'el-table-column': true,
        'el-radio-group': true,
        'el-radio-button': true,
        'el-button': true,
        'el-tag': true,
        'el-alert': true,
        'el-dialog': true,
        'el-form': true,
        'el-form-item': true,
        'el-select': true,
        'el-option': true,
        'el-input': true,
        'el-input-number': true,
        'el-checkbox': true,
        'el-switch': true,
        'el-collapse': true,
        'el-collapse-item': true,
        'el-drawer': true,
        'el-timeline': true,
        'el-timeline-item': true,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  userStore.isOnline = false
  userStore.isStandalone = true
  userStore.sessionMode = 'STANDALONE'
  tradingMode.mode = 'SIM'
  tradingMode.isLive = false

  mocks.listLocalRuns.mockResolvedValue({ items: [] })
  mocks.listLocalStrategies.mockResolvedValue({ count: 0, items: [] })
  mocks.listLocalRunChannels.mockResolvedValue({ items: [] })
  mocks.getLocalAccounts.mockResolvedValue({ accounts: [], current_slot: 0 })
  mocks.getEmergencyAudit.mockResolvedValue({ log: [] })
  mocks.listLibraryStrategies.mockRejectedValue(new Error('离线不连共享库'))
})

describe('策略运行页挂载安全网', () => {
  it('离线模式拉本机实例/通道/账户/审计，渲染本机列表且不挂在线面板', async () => {
    const wrapper = mountRuns()
    await flushPromises()

    expect(wrapper.text()).toContain('策略运行')
    expect(wrapper.findComponent(OnlineRunsPanel).exists()).toBe(false)
    expect(wrapper.findComponent(RunsEmergencyPanel).exists()).toBe(true)

    expect(mocks.listLocalRuns).toHaveBeenCalledTimes(1)
    expect(mocks.listLocalRunChannels).toHaveBeenCalledTimes(1)
    expect(mocks.getLocalAccounts).toHaveBeenCalledTimes(1)
    // 共享库离线不可用，回退本机策略列表
    expect(mocks.listLibraryStrategies).toHaveBeenCalledTimes(1)
    expect(mocks.listLocalStrategies).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })

  it('通道与账户读取失败记录错误，重试成功后清除', async () => {
    mocks.listLocalRunChannels.mockRejectedValueOnce(new Error('chan 500'))
    mocks.getLocalAccounts.mockRejectedValueOnce(new Error('acct 500'))
    const wrapper = mountRuns()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      channelsError: string; accountsError: string
      loadChannels: () => Promise<void>; loadAccounts: () => Promise<void>
    }
    expect(vm.channelsError).toBe('chan 500')
    expect(vm.accountsError).toBe('acct 500')

    mocks.listLocalRunChannels.mockResolvedValue({ items: [] })
    mocks.getLocalAccounts.mockResolvedValue({ accounts: [], current_slot: 0 })
    await vm.loadChannels()
    await vm.loadAccounts()
    await flushPromises()
    expect(vm.channelsError).toBe('')
    expect(vm.accountsError).toBe('')
    wrapper.unmount()
  })

  it('在线模式只渲染在线实例面板，不向本机引擎发列表请求', async () => {
    userStore.isOnline = true
    userStore.sessionMode = 'ONLINE'

    const wrapper = mountRuns()
    await flushPromises()

    expect(wrapper.findComponent(OnlineRunsPanel).exists()).toBe(true)
    expect(mocks.listLocalRuns).not.toHaveBeenCalled()
    expect(mocks.listLocalRunChannels).not.toHaveBeenCalled()
    expect(mocks.getLocalAccounts).not.toHaveBeenCalled()
    expect(mocks.getEmergencyAudit).not.toHaveBeenCalled()

    wrapper.unmount()
  })
})
