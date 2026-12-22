/**
 * 账户管理页 / 渠道管理页的渲染与数据源回归。
 *
 * 钉三件事：
 * 1. 单机模式读本机引擎（/api/accounts、/api/trade-channels），数字与阻断原因都能渲染；
 * 2. 在线模式读服务端（/quant/account、/quant/broker/*），页头明确标"服务端 · 与网页端同步"；
 * 3. 在线但服务端不可达时回退本机数据，并显著提示"未与服务端同步"——不允许假装已同步。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi, beforeEach } from 'vitest'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ path: '/agent/accounts', query: {} }),
  createRouter: () => ({ push: vi.fn(), beforeEach: vi.fn() }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({})
}))

vi.mock('@/router', () => ({
  default: { push: vi.fn(), currentRoute: { value: { path: '/' } } },
  router: { push: vi.fn() }
}))

// 会话模式用可变对象控制：视图每次读 userStore.isStandalone，切一下就是另一个模式
const mode = vi.hoisted(() => ({ standalone: true }))
const localJson = vi.hoisted(() => vi.fn())
// 交易模式同样用可变对象：AccountsView 的资金快照按 isLive 二选一
const { liveMode } = vi.hoisted(() => ({ liveMode: { value: false } }))

vi.mock('@/stores/trading-mode', () => ({
  useTradingModeStore: () => ({
    get isLive() { return liveMode.value },
    isSim: !liveMode.value,
    mode: liveMode.value ? 'LIVE' : 'SIM',
  })
}))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    get isStandalone() {
      return mode.standalone
    },
    get isOnline() {
      return !mode.standalone
    }
  })
}))

const getLocalAccounts = vi.fn()
const getLocalPaperSummaryTyped = vi.fn()
const getLocalHealth = vi.fn()
const getLocalTradeChannels = vi.fn()
const getLocalTradeConfig = vi.fn()
const setLocalTradeConfig = vi.fn()
const serverList = vi.fn()
const serverCreate = vi.fn()
const serverUpdate = vi.fn()
const serverClose = vi.fn()
const getServerTradeChannels = vi.fn()
const getServerBrokerChannels = vi.fn()
const getLocalChannelAccount = vi.fn()

vi.mock('@/api/modules/local', () => ({
  getLocalAccounts: (...a: unknown[]) => getLocalAccounts(...a),
  getLocalPaperSummaryTyped: (...a: unknown[]) => getLocalPaperSummaryTyped(...a),
  // AccountsView 挂载时会读补传队列：不 mock 会产生 unhandled rejection（该套件
  // 曾因此即使断言全过也 exit 1）
  getLocalOutboxStats: vi.fn().mockResolvedValue({ pending: 0, synced: 0, failed: 0, retrying: 0, skipped: 0, localOnly: 0 }),
  getLocalOutboxPending: vi.fn().mockResolvedValue([]),
  createLocalAccount: vi.fn(),
  updateLocalAccount: vi.fn(),
  deleteLocalAccount: vi.fn(),
  switchLocalAccount: vi.fn(),
  getLocalHealth: (...a: unknown[]) => getLocalHealth(...a),
  getLocalTradeChannels: (...a: unknown[]) => getLocalTradeChannels(...a),
  getLocalTradeConfig: (...a: unknown[]) => getLocalTradeConfig(...a),
  setLocalTradeConfig: (...a: unknown[]) => setLocalTradeConfig(...a),
  localJson: (...a: unknown[]) => localJson(...a),
  // AccountsView 实盘态会同步券商资金快照（/api/channel/account）
  getLocalChannelAccount: (...a: unknown[]) => getLocalChannelAccount(...a)
}))

vi.mock('@/api/modules/quantAccount', () => ({
  quantAccountApi: {
    list: (...a: unknown[]) => serverList(...a),
    create: (...a: unknown[]) => serverCreate(...a),
    update: (...a: unknown[]) => serverUpdate(...a),
    close: (...a: unknown[]) => serverClose(...a),
    positions: vi.fn()
  }
}))

vi.mock('@/api/modules/broker', () => ({
  brokerApi: {
    getTradeChannels: (...a: unknown[]) => getServerTradeChannels(...a),
    getChannels: (...a: unknown[]) => getServerBrokerChannels(...a)
  }
}))

import AccountsView from '@/views/agent/AccountsView.vue'
import ChannelView from '@/views/agent/ChannelView.vue'

const stubs = {
  'el-button': { emits: ['click'], template: '<button class="stub-btn" @click="$emit(\'click\')"><slot /></button>' },
  'el-alert': { props: ['title'], template: '<div class="stub-alert">{{ title }}<slot /></div>' },
  'el-tag': { template: '<span class="stub-tag"><slot /></span>' },
  'el-switch': { template: '<span class="stub-switch" />' },
  'el-dialog': { template: '<div><slot /></div>' },
  'el-form': { template: '<div><slot /></div>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input': { template: '<input />' },
  'el-input-number': { template: '<input />' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio-button': { template: '<span><slot /></span>' },
  // 表格在 jsdom 里 stub 掉：列插槽需要真实行数据，这里只验页头/当前账户/资金三块的绑定
  'el-table': { template: '<div class="stub-table" />' },
  'el-table-column': { template: '<div />' }
}

const localAccountsPayload = {
  current_slot: 1,
  current: { slot: 1, name: '测试账户', broker: 'ths', account_no: '', enabled: true },
  accounts: [
    { slot: 1, name: '测试账户', broker: 'ths', account_no: '', enabled: true },
    { slot: 2, name: '打新账户', broker: 'ths', account_no: '8888', enabled: false }
  ]
}
const paperPayload = {
  initial_cash: 1000000,
  cash: 900000,
  positions: {},
  trades: 3,
  trading_days: 0,
  started_at: '2026-11-18T21:47:32'
}
const localChannelsPayload = {
  ok: true,
  channels: [
    {
      spec: { code: 'kktrade', label: 'KKTrade 本机交易网关', desktop_supported: true, notes: 'xiadan/query 501 → 强制 dry_run' },
      pregate: {
        status: 'login_required',
        live_allowed: false,
        details: { loggedIn: false, selectedAccount: '模拟炒股/*12z', query_available: false }
      },
      enablement: {
        ready: false,
        blockers: ['QD_KKTRADE_ALLOW_LIVE=false：只预演不发包'],
        blocker_codes: ['allow_live_off'],
        warnings: ['QD_RISK_DRY_RUN=true：风控只判定不拦截']
      }
    }
  ]
}

beforeEach(() => {
  mode.standalone = true
  liveMode.value = false
  getLocalAccounts.mockReset()
  getLocalPaperSummaryTyped.mockReset()
  getLocalChannelAccount.mockReset()
  getLocalChannelAccount.mockResolvedValue({
    ok: true,
    channel: 'kktrade',
    account: { loggedIn: true, totalAsset: 12345.67, availableAmount: 12345.67, marketValue: 0, positionRowCount: 0, partial: false }
  })
  getLocalHealth.mockReset()
  getLocalTradeChannels.mockReset()
  getLocalTradeConfig.mockReset()
  setLocalTradeConfig.mockReset()
  localJson.mockReset()
  localJson.mockResolvedValue({ kkdate_url: 'http://127.0.0.1:8787', kktrade_url: 'http://127.0.0.1:17800' })
  serverList.mockReset()
  getServerTradeChannels.mockReset()
  getServerBrokerChannels.mockReset()

  getLocalAccounts.mockResolvedValue(localAccountsPayload)
  getLocalPaperSummaryTyped.mockResolvedValue(paperPayload)
  getLocalHealth.mockResolvedValue({
    ok: true,
    market: { online: true, base_url: 'http://127.0.0.1:8787' },
    trader: { online: true, sessions: [{ id: 1 }] },
    local_trader: { connected: true, process_running: true }
  })
  getLocalTradeChannels.mockResolvedValue(localChannelsPayload)
  getLocalTradeConfig.mockResolvedValue({ ok: true, allowLive: false, envOverride: false })
})

describe('账户管理页 · 单机模式', () => {
  it('读本机引擎：当前账户、列表数量与资金都能渲染', async () => {
    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('账户管理')
    expect(text).toContain('本机引擎')
    expect(text).toContain('当前账户')
    expect(text).toContain('测试账户')
    expect(text).toContain('账户列表（2）')
    expect(text).toContain('900,000.00')
    expect(text).toContain('持仓只数')
    // 单机模式不该去碰服务端
    expect(serverList).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('引擎读不到时给出可读原因，而不是空白页', async () => {
    getLocalAccounts.mockRejectedValue(new Error('本机引擎不可用 (503)'))
    getLocalPaperSummaryTyped.mockRejectedValue(new Error('offline'))

    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('本机引擎不可用')
    expect(wrapper.text()).toContain('模拟账户汇总加载失败：offline')
    wrapper.unmount()
  })

  it('模拟账户汇总失败显式告警，重试后恢复账本区块', async () => {
    getLocalPaperSummaryTyped.mockRejectedValueOnce(new Error('paper 500')).mockResolvedValueOnce(paperPayload)
    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()
    expect(wrapper.text()).toContain('模拟账户汇总加载失败：paper 500')
    const retry = wrapper.findAll('.stub-btn').find((b) => b.text().includes('重试'))
    expect(retry).toBeTruthy()
    await retry!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('模拟账户汇总加载失败')
    expect(wrapper.text()).toContain('900,000.00')
    wrapper.unmount()
  })

  it('模拟态只读模拟账本，不碰券商接口、不显示券商资金区块', async () => {
    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()

    expect(getLocalPaperSummaryTyped).toHaveBeenCalled()
    expect(getLocalChannelAccount).not.toHaveBeenCalled()
    const text = wrapper.text()
    expect(text).toContain('本机资金（模拟盘账本）')
    expect(text).not.toContain('实盘资金同步')
    wrapper.unmount()
  })

  it('实盘态只读券商快照，不读模拟账本、不显示模拟资金区块', async () => {
    liveMode.value = true
    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()

    expect(getLocalChannelAccount).toHaveBeenCalledWith('kktrade')
    expect(getLocalPaperSummaryTyped).not.toHaveBeenCalled()
    const text = wrapper.text()
    expect(text).toContain('实盘资金同步')
    expect(text).toContain('12,345.67')
    expect(text).not.toContain('本机资金（模拟盘账本）')
    wrapper.unmount()
  })
})

describe('账户管理页 · 在线模式', () => {
  it('读服务端台账（/quant/account），页头标明"服务端 · 与网页端同步"', async () => {
    mode.standalone = false
    serverList.mockResolvedValue({
      records: [
        {
          id: 1,
          accountName: '主模拟账户',
          accountType: 'SIM',
          channel: 'relay',
          accountNo: 'A001',
          status: 'ACTIVE',
          initialCapital: 1000000,
          cashAvailable: 800000,
          marketValue: 200000,
          totalAsset: 1000000
        },
        { id: 2, accountName: '实盘账户', accountType: 'LIVE', channel: 'guling', status: 'ACTIVE', initialCapital: 500000, cashAvailable: 500000, marketValue: 0, totalAsset: 500000 }
      ],
      total: 2
    })

    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('服务端 · 与网页端同步')
    expect(text).toContain('资金账户台账（2）')
    // 汇总按账户累加：初始 150 万、可用 130 万
    expect(text).toContain('1,500,000.00')
    expect(text).toContain('1,300,000.00')
    // 在线模式仍会读一次本机账户，但只用于"认领到云端台账"（同一券商账号云端只留一行），
    // 读到的本机账户不得进入展示：页面里的账户名必须全部来自服务端
    expect(text).not.toContain('测试账户')
    expect(text).not.toContain('打新账户')
    expect(getLocalAccounts.mock.calls.length).toBeLessThanOrEqual(1)
    wrapper.unmount()
  })

  it('服务端不可达：回退本机数据并显著提示未同步', async () => {
    mode.standalone = false
    serverList.mockRejectedValue(new Error('接口 404 /quant/account'))

    const wrapper = mount(AccountsView, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('未与服务端同步')
    expect(text).toContain('本机引擎（未同步）')
    // 仍能看到本机账户，不至于白屏
    expect(text).toContain('测试账户')
    wrapper.unmount()
  })
})

describe('渠道管理页 · 单机模式', () => {
  it('通道阻断原因与修法一起渲染', async () => {
    const wrapper = mount(ChannelView, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('渠道管理')
    expect(text).toContain('KKTrade 本机交易网关')
    expect(text).not.toContain('kktrade')
    expect(text).toContain('只预演不发包')
    // allow_live 的修法指向卡片上的开关，不再让用户改环境变量
    expect(text).toContain('在本卡片打开「实盘发包」开关')
    // kktrade 卡片带「实盘发包」开关（默认关：只预演）
    expect(text).toContain('实盘发包')
    expect(text).toContain('已关闭：只预演，不向券商发真实委托')
    expect(text).toContain('行情已连接')
    // 只报"不可用"不够：要把交易客户端当前选中的账户与登录态摆出来
    expect(text).toContain('交易客户端选中账户：模拟炒股/*12z')
    expect(text).toContain('登录态：未登录')
    expect(getServerTradeChannels).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('网关地址读取失败显式告警并可重试恢复', async () => {
    localJson.mockRejectedValueOnce(new Error('endpoint 503'))
    const wrapper = mount(ChannelView, { global: { stubs } })
    await flushPromises()
    expect(wrapper.text()).toContain('网关地址读取失败：endpoint 503')
    const alert = wrapper.find('.stub-alert')
    await alert.find('.stub-btn').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('网关地址读取失败')
    wrapper.unmount()
  })
})

describe('渠道管理页 · 在线模式', () => {
  it('读服务端 /quant/broker 的探测结果，并标明与服务端同步', async () => {
    mode.standalone = false
    getServerTradeChannels.mockResolvedValue({
      ok: true,
      adapterName: 'QuantDeskBrokerAdapter',
      unreachable: false,
      blockers: [],
      channels: [
        {
          spec: { code: 'kktrade', name: 'KKTrade 本机交易网关' },
          pregate: { status: 'login_required', live_allowed: false, detail: '服务端透传：插件查询不可用' },
          enablement: { ready: false, blockers: ['QD_CHANNEL_TOKEN 未配置'], blocker_codes: ['token_missing'] }
        }
      ]
    })
    getServerBrokerChannels.mockResolvedValue([
      { name: 'relay', available: true },
      { name: 'qmt', available: false }
    ])

    const wrapper = mount(ChannelView, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('服务端 · 与网页端同步')
    expect(text).toContain('服务端 /quant/broker')
    expect(text).toContain('KKTrade 本机交易网关')
    expect(text).not.toContain('kktrade')
    expect(text).toContain('QD_CHANNEL_TOKEN 未配置')
    expect(text).toContain('1 / 2 可用')
    expect(getLocalHealth).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('服务端不可达：回退本机探测并提示未同步', async () => {
    mode.standalone = false
    getServerTradeChannels.mockRejectedValue(new Error('未登录或接口不可用'))

    const wrapper = mount(ChannelView, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('未与服务端同步')
    expect(text).toContain('本机引擎（未同步）')
    expect(text).toContain('KKTrade 本机交易网关')
    wrapper.unmount()
  })
})

