/**
 * 账户管理页（B3-9）：补传状态 / 云端拉取 / 同步冲突 / 待补传明细读取失败显式告警可重试，
 * 认领与补传动作失败显式提示，不静默吞错。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ path: '/agent/accounts', query: {} }),
  createRouter: () => ({ push: vi.fn(), beforeEach: vi.fn() }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({})
}))
vi.mock('@/router', () => ({ default: { push: vi.fn() }, router: { push: vi.fn() } }))
vi.mock('@/stores/trading-mode', () => ({
  useTradingModeStore: () => ({ isLive: false, isSim: true, mode: 'SIM' })
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    isStandalone: false,
    isOnline: true,
    sessionMode: 'ONLINE',
    isPersonalMode: true,
    userId: 'u1'
  })
}))

const getLocalAccounts = vi.fn()
const getLocalPaperSummaryTyped = vi.fn()
const getLocalOutboxStats = vi.fn()
const getLocalOutboxPending = vi.fn()
const markLocalOutboxSkipped = vi.fn()
const unskipLocalOutbox = vi.fn()
const unblockLocalOutbox = vi.fn()
const syncLocalOrderReceiptsToCloud = vi.fn()
const listLocalSyncConflicts = vi.fn()
const resolveLocalSyncConflict = vi.fn()
const pullAllStreams = vi.fn()
const claimAllLocalAccounts = vi.fn()
const quantList = vi.fn()

vi.mock('@/api/modules/local', () => ({
  getLocalAccounts: (...a: unknown[]) => getLocalAccounts(...a),
  getLocalPaperSummaryTyped: (...a: unknown[]) => getLocalPaperSummaryTyped(...a),
  getLocalOutboxStats: (...a: unknown[]) => getLocalOutboxStats(...a),
  getLocalOutboxPending: (...a: unknown[]) => getLocalOutboxPending(...a),
  markLocalOutboxSkipped: (...a: unknown[]) => markLocalOutboxSkipped(...a),
  unskipLocalOutbox: (...a: unknown[]) => unskipLocalOutbox(...a),
  unblockLocalOutbox: (...a: unknown[]) => unblockLocalOutbox(...a),
  syncLocalOrderReceiptsToCloud: (...a: unknown[]) => syncLocalOrderReceiptsToCloud(...a),
  listLocalSyncConflicts: (...a: unknown[]) => listLocalSyncConflicts(...a),
  resolveLocalSyncConflict: (...a: unknown[]) => resolveLocalSyncConflict(...a),
  createLocalAccount: vi.fn(),
  updateLocalAccount: vi.fn(),
  deleteLocalAccount: vi.fn(),
  switchLocalAccount: vi.fn(),
  getLocalHealth: vi.fn(),
  getLocalTradeChannels: vi.fn(),
  getLocalTradeConfig: vi.fn(),
  setLocalTradeConfig: vi.fn(),
  localJson: vi.fn(),
  getLocalChannelAccount: vi.fn(),
  listLocalRuns: vi.fn().mockResolvedValue({ items: [] })
}))
vi.mock('@/api/modules/quantAccount', () => ({
  quantAccountApi: { list: (...a: unknown[]) => quantList(...a), create: vi.fn(), update: vi.fn(), close: vi.fn(), positions: vi.fn() }
}))
vi.mock('@/api/modules/broker', () => ({ brokerApi: { getTradeChannels: vi.fn(), getChannels: vi.fn() } }))
vi.mock('@/api/modules/reconcile', () => ({
  reconcileApi: { run: vi.fn().mockResolvedValue({ ok: true }), diffs: vi.fn().mockResolvedValue([]), ack: vi.fn() }
}))
vi.mock('@/api/modules/sync-pull', () => ({ pullAllStreams: (...a: unknown[]) => pullAllStreams(...a) }))
vi.mock('@/utils/account-claim', () => ({
  claimAllLocalAccounts: (...a: unknown[]) => claimAllLocalAccounts(...a),
  dropSlotLink: vi.fn(),
  slotOfCloudAccount: () => undefined
}))

import AccountsView from '@/views/agent/AccountsView.vue'
import { ElMessage } from 'element-plus'

const stubs = {
  'el-button': { emits: ['click'], template: '<button class="stub-btn" @click="$emit(\'click\')"><slot /></button>' },
  'el-alert': { props: ['title'], template: '<div class="stub-alert">{{ title }}<slot /></div>' },
  'el-tag': { template: '<span><slot /></span>' },
  'el-switch': { template: '<span />' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-drawer': { template: '<div class="drawer-stub"><slot /></div>' },
  'el-form': { template: '<div><slot /></div>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input': { template: '<input />' },
  'el-input-number': { template: '<input />' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio-button': { template: '<span><slot /></span>' },
  'el-table': { template: '<div class="stub-table" />' },
  'el-table-column': { template: '<div />' }
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  getLocalAccounts.mockResolvedValue({
    current_slot: 1,
    current: { slot: 1, name: '本机账户', broker: 'ths', account_no: '8888', enabled: true },
    accounts: [{ slot: 1, name: '本机账户', broker: 'ths', account_no: '8888', enabled: true }]
  })
  getLocalPaperSummaryTyped.mockResolvedValue({ initial_cash: 1000000, cash: 1000000, positions: {}, trades: 0, trading_days: 0 })
  getLocalOutboxStats.mockResolvedValue({ pending: 0, synced: 0, failed: 0, retrying: 0, skipped: 0, localOnly: 0 })
  getLocalOutboxPending.mockResolvedValue([])
  listLocalSyncConflicts.mockResolvedValue([])
  pullAllStreams.mockResolvedValue([])
  claimAllLocalAccounts.mockResolvedValue({ claimed: [], failed: [] })
  quantList.mockResolvedValue({ records: [] })
  syncLocalOrderReceiptsToCloud.mockResolvedValue({ ok: true, confirmed: 0, pendingLeft: 0, localOnly: 0 })
})

describe('B3-9 账户管理页后台加载与动作失败显式提示', () => {
  it('补传状态/云端拉取/同步冲突读取失败显式告警，重试后恢复', async () => {
    getLocalOutboxStats
      .mockRejectedValueOnce(new Error('stats 500'))
      .mockResolvedValueOnce({ pending: 2, synced: 0, failed: 0, retrying: 0, skipped: 0, localOnly: 0 })
    pullAllStreams.mockRejectedValueOnce(new Error('pull 500')).mockResolvedValueOnce([])
    listLocalSyncConflicts.mockRejectedValueOnce(new Error('conflict 500')).mockResolvedValueOnce([])
    const w = mount(AccountsView, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('单机成交待补传状态读取失败：stats 500')
    expect(w.text()).toContain('云端数据拉取失败：pull 500')
    expect(w.text()).toContain('同步冲突读取失败：conflict 500')
    const retries = w.findAll('.stub-btn').filter((b) => b.text().trim() === '重试')
    expect(retries.length).toBeGreaterThanOrEqual(3)
    for (const b of retries) await b.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('单机成交待补传状态读取失败')
    expect(w.text()).not.toContain('云端数据拉取失败')
    expect(w.text()).not.toContain('同步冲突读取失败')
    expect(w.text()).toContain('2 笔单机成交待补传')
    w.unmount()
  })

  it('待补传明细读取失败显式告警，重试后重新拉取', async () => {
    getLocalOutboxStats.mockResolvedValue({ pending: 1, synced: 0, failed: 0, retrying: 0, skipped: 0, localOnly: 0 })
    getLocalOutboxPending.mockRejectedValueOnce(new Error('pending 500')).mockResolvedValueOnce([])
    const w = mount(AccountsView, { global: { stubs } })
    await flushPromises()
    const openBtn = w.findAll('.stub-btn').find((b) => b.text().includes('查看明细'))
    expect(openBtn).toBeTruthy()
    await openBtn!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('待补传明细读取失败：pending 500')
    const retry = w.find('.drawer-stub').findAll('.stub-btn').find((b) => b.text().trim() === '重试')
    expect(retry).toBeTruthy()
    await retry!.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('待补传明细读取失败')
    expect(getLocalOutboxPending).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('本机账户认领失败显式提示，重新认领成功后恢复', async () => {
    claimAllLocalAccounts
      .mockRejectedValueOnce(new Error('claim 500'))
      .mockResolvedValueOnce({ claimed: [{ accountId: 1 }], failed: [] })
    const w = mount(AccountsView, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('本机账户认领失败：claim 500')
    const retry = w.findAll('.stub-btn').find((b) => b.text().includes('重新认领本机账户'))
    expect(retry).toBeTruthy()
    await retry!.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('本机账户认领失败')
    expect(w.text()).toContain('本机账户已认领 1 个')
    w.unmount()
  })

  it('同步冲突裁决失败显式提示而非静默抛出', async () => {
    const errSpy = vi.spyOn(ElMessage, 'error').mockImplementation((() => undefined) as never)
    listLocalSyncConflicts.mockResolvedValue([
      { id: 9, table_name: 'advice', row_id: '1', kind: 'content', local_rev: 1, cloud_rev: 2, created_at: 'now', local_payload: {}, cloud_payload: {} }
    ])
    resolveLocalSyncConflict.mockRejectedValueOnce(new Error('resolve 500'))
    const w = mount(AccountsView, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('1 条同步冲突待裁决')
    const keep = w.findAll('.stub-btn').find((b) => b.text().includes('保留本地'))
    expect(keep).toBeTruthy()
    await keep!.trigger('click')
    await flushPromises()
    expect(errSpy).toHaveBeenCalledWith('resolve 500')
    errSpy.mockRestore()
    w.unmount()
  })
})