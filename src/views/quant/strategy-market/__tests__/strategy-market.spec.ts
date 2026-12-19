/**
 * 策略市场（/quant/strategy-market）功能测试。
 *
 * 覆盖点按用户可感知的路径组织，而不是按函数：
 * 门禁三种形态（单机 / 未登录 / 网关掉线）、企业市场与社区市场取数、
 * 当前页筛选、加载失败、免费白盒领取并读副本源码、订阅 / 买断 / 黑盒的
 * 动作收敛（客户端只订阅、不展示源码）。
 *
 * 网络与路由全部替身：真实云端需要账号与网关，这里只验证客户端口径与
 * 请求编排，不发任何真实交易或领取请求。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const pushMock = vi.fn(() => Promise.resolve())

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({
      push: pushMock,
      currentRoute: { value: { fullPath: '/quant/strategy-market' } },
    }),
  }
})

vi.mock('@/api/modules/strategy-market', () => ({
  getMarketListings: vi.fn(),
  getPublicMarketListings: vi.fn(),
  getMarketListingDetail: vi.fn(),
  getMyMarketPurchases: vi.fn(),
  purchaseMarketListing: vi.fn(),
}))

vi.mock('@/api/modules/quant', () => ({
  getStrategy: vi.fn(),
  getStrategyList: vi.fn(),
}))

// 表格偏好经 settings store 写云端设置；单测里替身读写，避免未替身的真实请求传输失败被拦截器误判离线
vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

vi.mock('element-plus', async (importOriginal) => {
  const actual = await importOriginal<typeof import('element-plus')>()
  return {
    ...actual,
    ElMessage: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
  }
})

import MarketPage from '../index.vue'
import { useUserStore } from '@/stores/user'
import { useDesktopStore } from '@/stores/desktop'
import {
  getMarketListingDetail,
  getMarketListings,
  getMyMarketPurchases,
  getPublicMarketListings,
  purchaseMarketListing,
} from '@/api/modules/strategy-market'
import { getStrategy, getStrategyList } from '@/api/modules/quant'
import { secureStorage } from '@/utils/storage'
import { ElMessage } from 'element-plus'

const getMarketListingsMock = vi.mocked(getMarketListings)
const getPublicMarketListingsMock = vi.mocked(getPublicMarketListings)
const getMarketListingDetailMock = vi.mocked(getMarketListingDetail)
const getMyMarketPurchasesMock = vi.mocked(getMyMarketPurchases)
const purchaseMarketListingMock = vi.mocked(purchaseMarketListing)
const getStrategyMock = vi.mocked(getStrategy)
const getStrategyListMock = vi.mocked(getStrategyList)

const stubs = {
  BreadcrumbNav: true,
  PageHeader: {
    props: ['title', 'description'],
    template: '<div class="title-area">{{ title }}|{{ description }}<slot name="actions" /></div>',
  },
  SearchArea: { name: 'SearchArea', props: ['model'], template: '<div class="search-area"><slot /></div>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading', 'density'],
    template: '<div class="data-table" :data-density="density"><slot name="toolbar" />{{ data.length }}</div>',
  },
  PaginationBar: { name: 'PaginationBar', props: ['total', 'currentPage'], template: '<div class="pagination">{{ total }}</div>' },
  StateBlock: {
    props: ['type', 'title', 'description'],
    template: '<div class="state-block">{{ title }}|{{ description }}<slot /></div>',
  },
  TablePrefsControl: {
    name: 'TablePrefsControl',
    props: ['columns', 'hidden', 'density'],
    template: '<div class="table-prefs" />',
  },
  'el-button': { template: '<button><slot /></button>' },
  'el-tag': { template: '<span class="el-tag"><slot /></span>' },
  'el-dialog': {
    props: ['modelValue'],
    template: '<div class="dialog" v-if="modelValue"><slot /><slot name="footer" /></div>',
  },
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { template: '<div><slot /></div>' },
  'el-alert': {
    props: ['title', 'description'],
    template: '<div class="alert">{{ title }}|{{ description }}<slot /></div>',
  },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-radio-group': {
    props: ['modelValue'],
    template:
      '<div><button class="scope-public" @click="$emit(\'update:modelValue\', \'public\'); $emit(\'change\', \'public\')">社区市场</button><slot /></div>',
  },
  'el-radio-button': { props: ['value'], template: '<label><slot /></label>' },
  'el-input': { template: '<input class="kw" />' },
  'el-select': { name: 'ElSelect', template: '<div><slot /></div>' },
  'el-option': true,
  'el-table-column': true,
}

const freeListing = {
  id: 11,
  strategyId: 61,
  title: '双均线交叉',
  description: '经典双均线，慢线确认',
  priceModel: 'FREE',
  price: 0,
  ratingAvg: '4.5',
  sharpeRatio: 1.2,
  salesCount: 3,
}

const monthlyListing = {
  id: 12,
  title: '多因子轮动',
  priceModel: 'MONTHLY',
  price: 99,
  ratingAvg: 4.2,
  salesCount: 9,
}

const blackBoxListing = {
  id: 13,
  title: '黑盒择时',
  priceModel: 'FREE',
  price: 1,
  deliveryMode: 'BLACK_BOX',
}

function setupStores(opts: { mode?: 'STANDALONE' | 'ONLINE'; login?: boolean; offline?: boolean } = {}) {
  const { mode = 'ONLINE', login = true, offline = false } = opts
  setActivePinia(createPinia())
  const user = useUserStore()
  user.sessionMode = mode
  user.token = login ? 'token-qa' : ''
  user.userId = login ? '1001' : ''
  const desktop = useDesktopStore()
  desktop.offline = offline
}

function pageBody() {
  return mount(MarketPage, { global: { stubs, directives: { loading: {} } } })
}

beforeEach(() => {
  vi.clearAllMocks()
  // 副本缓存按账号分桶存在 localStorage，跨用例会串味，先清干净
  localStorage.clear()
  getMarketListingsMock.mockResolvedValue({
    data: { data: { total: 7, page: 1, size: 20, records: [freeListing, monthlyListing] } },
  } as never)
  getPublicMarketListingsMock.mockResolvedValue({
    data: { data: { total: 2, page: 1, size: 20, records: [{ id: 21, title: '社区策略' }] } },
  } as never)
  getMarketListingDetailMock.mockImplementation(
    async (id: number) =>
      ({
        data: { data: id === 11 ? freeListing : id === 12 ? monthlyListing : blackBoxListing },
      }) as never
  )
  getMyMarketPurchasesMock.mockResolvedValue({ data: { data: [] } } as never)
})

describe('策略市场：在线登录硬门禁', () => {
  it('单机模式只给门禁与回本机出口，不发任何市场请求', async () => {
    setupStores({ mode: 'STANDALONE', login: false })
    const wrapper = pageBody()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('策略市场需要在线登录')
    expect(text).toContain('单机模式没有云端账号')
    expect(text).toContain('回本机工作台')
    expect(text).toContain('本机策略库、回测与模拟盘都在单机模式下可用')
    expect(getMarketListingsMock).not.toHaveBeenCalled()
    expect(getMyMarketPurchasesMock).not.toHaveBeenCalled()

    const goOnline = wrapper.findAll('button').find((b) => b.text().includes('选择在线模式'))!
    await goOnline.trigger('click')
    expect(pushMock).toHaveBeenCalledWith('/login-entry')

    const backLocal = wrapper.findAll('button').find((b) => b.text().includes('回本机工作台'))!
    await backLocal.trigger('click')
    expect(pushMock).toHaveBeenCalledWith('/standalone')
    wrapper.unmount()
  })

  it('在线但未登录：提示去登录，并记住原本要去的深链', async () => {
    setupStores({ mode: 'ONLINE', login: false })
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.text()).toContain('请先登录账号')
    const login = wrapper.findAll('button').find((b) => b.text().includes('去登录'))!
    await login.trigger('click')
    expect(useUserStore().redirectPath).toBe('/quant/strategy-market')
    expect(pushMock).toHaveBeenCalledWith('/login')
    expect(getMarketListingsMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('网关掉线：给「服务端暂时不可达」，不假装空列表', async () => {
    setupStores({ mode: 'ONLINE', login: true, offline: true })
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.text()).toContain('服务端暂时不可达')
    expect(wrapper.text()).toContain('已切换到离线状态')
    expect(getMarketListingsMock).not.toHaveBeenCalled()

    const reconnect = wrapper.findAll('button').find((b) => b.text().includes('重新连接'))!
    expect(reconnect).toBeTruthy()
    await reconnect.trigger('click')
    await flushPromises()

    expect(useDesktopStore().offline).toBe(false)
    expect(getMarketListingsMock).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})

describe('策略市场：列表取数与当前页筛选', () => {
  it('在线登录后取企业市场，分页总数与请求参数正确', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenCalledWith({ page: 1, size: 20, sortBy: 'rating' })
    expect(getMyMarketPurchasesMock).toHaveBeenCalledTimes(1)
    expect(wrapper.findComponent({ name: 'DataTable' }).props('data')).toHaveLength(2)
    expect(wrapper.findComponent({ name: 'PaginationBar' }).props('total')).toBe(7)
    expect(wrapper.text()).toContain('客户端只提供订阅')
    wrapper.unmount()
  })

  it('渲染表格偏好控件，默认舒适密度', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(wrapper.find('.data-table').attributes('data-density')).toBe('comfortable')
    wrapper.unmount()
  })

  it('切社区市场走公开接口', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()

    const scope = wrapper.find('.scope-public')
    await scope.trigger('click')
    await flushPromises()

    expect(getPublicMarketListingsMock).toHaveBeenCalledWith({ page: 1, size: 20, sortBy: 'rating' })
    expect(wrapper.findComponent({ name: 'DataTable' }).props('data')).toHaveLength(1)
    wrapper.unmount()
  })

  it('关键词只筛当前页：重新拉第一页，但不向服务端传 keyword', async () => {
    setupStores()
    let call = 0
    getMarketListingsMock.mockImplementation(async (params: { page: number; size: number; sortBy: string }) => {
      call += 1
      const records = call === 1 ? [freeListing, monthlyListing] : [monthlyListing]
      return { data: { data: { total: 2, page: params.page, size: params.size, records } } } as never
    })
    const wrapper = pageBody()
    await flushPromises()

    ;(wrapper.vm as unknown as { query: { keyword: string } }).query.keyword = '轮动'
    wrapper.findComponent({ name: 'SearchArea' }).vm.$emit('search')
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenLastCalledWith({ page: 1, size: 20, sortBy: 'rating' })
    const lastParams = getMarketListingsMock.mock.calls.at(-1)?.[0] as unknown as Record<string, unknown>
    expect(lastParams && 'keyword' in lastParams).toBe(false)
    expect(wrapper.findComponent({ name: 'DataTable' }).props('data')).toHaveLength(1)
    // 分页条总数仍是服务端总数，额外标出本页命中数，避免“总数 7、列表 1”的误读
    expect(wrapper.text()).toContain('本页命中 1 条')
    wrapper.unmount()
  })

  it('市场为空时给空列表，不当成加载失败', async () => {
    setupStores()
    getMarketListingsMock.mockResolvedValue({
      data: { data: { total: 0, page: 1, size: 20, records: [] } },
    } as never)
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.findComponent({ name: 'DataTable' }).props('data')).toHaveLength(0)
    expect(wrapper.findComponent({ name: 'PaginationBar' }).props('total')).toBe(0)
    expect(wrapper.text()).not.toContain('策略市场加载失败')
    wrapper.unmount()
  })

  it('每页条数切换后按新 size 取数', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()

    ;(wrapper.vm as unknown as { query: { size: number } }).query.size = 50
    wrapper.findComponent({ name: 'PaginationBar' }).vm.$emit('change')
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenLastCalledWith({ page: 1, size: 50, sortBy: 'rating' })
    wrapper.unmount()
  })

  it('登录失效（401）：错误块给「重新登录」出口，并记住回跳路径', async () => {
    setupStores()
    getMarketListingsMock.mockRejectedValueOnce(new Error('登录已过期，请重新登录'))
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.text()).toContain('登录已过期，请重新登录')
    const relogin = wrapper.findAll('button').find((b) => b.text().includes('重新登录'))!
    expect(relogin).toBeTruthy()

    await relogin.trigger('click')
    expect(useUserStore().redirectPath).toBe('/quant/strategy-market')
    expect(pushMock).toHaveBeenCalledWith('/login')
    wrapper.unmount()
  })

  it('加载失败给错误块与重试，不把失败渲染成空列表', async () => {
    setupStores()
    getMarketListingsMock.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.text()).toContain('策略市场加载失败')
    expect(wrapper.text()).toContain('网关 502')
    const retry = wrapper.findAll('button').find((b) => b.text().includes('重新加载'))!
    expect(retry).toBeTruthy()

    await retry.trigger('click')
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).not.toContain('网关 502')
    // 普通服务端错误不该冒充登录失效，不能多给「重新登录」
    expect(wrapper.findAll('button').some((b) => b.text().includes('重新登录'))).toBe(false)
    wrapper.unmount()
  })

  it('翻页只改页码，分页组件变化后按新页取数', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()

    ;(wrapper.vm as unknown as { query: { page: number } }).query.page = 2
    wrapper.findComponent({ name: 'PaginationBar' }).vm.$emit('change')
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenLastCalledWith({ page: 2, size: 20, sortBy: 'rating' })
    expect(getPublicMarketListingsMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('切排序回到第一页，排序字段随请求发出', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()

    ;(wrapper.vm as unknown as { query: { sortBy: string; page: number } }).query.sortBy = 'sharpe'
    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit('change', 'sharpe')
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenLastCalledWith({ page: 1, size: 20, sortBy: 'sharpe' })
    wrapper.unmount()
  })
})

describe('策略市场：免费白盒领取与副本源码', () => {
  it('免费白盒详情给「免费领取」，领取后落副本 id 并读源码', async () => {
    setupStores()
    getMyMarketPurchasesMock.mockResolvedValue({ data: { data: [] } } as never)
    getStrategyListMock.mockResolvedValue({
      data: { data: { records: [{ strategyId: 501, strategyCode: 'MKT11-U1001', strategyName: '双均线交叉' }] } },
    } as never)
    getStrategyMock.mockResolvedValue({ data: { data: { strategySource: '# 双均线\nbuy()' } } } as never)
    purchaseMarketListingMock.mockResolvedValue({ data: { data: { strategyId: 501, listingId: 11 } } } as never)

    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => Promise<void> }).openDetail(freeListing)
    await flushPromises()

    expect(wrapper.text()).toContain('免费白盒 · 可查看源码')
    expect(wrapper.text()).toContain('领取后可查看源码')
    const claim = wrapper.findAll('button').find((b) => b.text().includes('免费领取并读取源码'))!
    expect(claim).toBeTruthy()

    await claim.trigger('click')
    await flushPromises()

    expect(purchaseMarketListingMock).toHaveBeenCalledWith(11)
    expect(getStrategyMock).toHaveBeenCalledWith(501)
    expect(wrapper.text()).toContain('buy()')
    expect(ElMessage.success).toHaveBeenCalled()
    // 副本 id 必须按账号落缓存，下次打开详情不再重复领取
    const cache = secureStorage.getItem<Record<string, Record<string, number>>>('market_copy_ids')
    expect(cache?.['1001']?.['11']).toBe(501)
    // 领取成功后销量就地加一
    expect((wrapper.vm as unknown as { detail: { salesCount?: number } }).detail.salesCount).toBe(4)
    wrapper.unmount()
  })

  it('购买记录接口失败：仍能浏览市场，并提示领取记录未同步、可重试查询', async () => {
    setupStores()
    getMyMarketPurchasesMock.mockRejectedValueOnce(new Error('购买记录 500'))
    getMyMarketPurchasesMock.mockResolvedValue({ data: { data: [] } } as never)

    const wrapper = pageBody()
    await flushPromises()

    expect(getMarketListingsMock).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).not.toContain('策略市场加载失败')
    // 不能装作已同步：列表可用，但要明说领取记录没拉通（O-02 修复）
    expect(wrapper.text()).toContain('领取记录未同步')
    expect(wrapper.text()).toContain('已购策略可能仍显示「免费领取」')

    const retry = wrapper.findAll('button').find((b) => b.text().includes('重试查询'))!
    expect(retry).toBeTruthy()
    await retry.trigger('click')
    await flushPromises()
    expect(getMyMarketPurchasesMock).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).not.toContain('领取记录未同步')

    await (wrapper.vm as unknown as { openDetail: (r: unknown) => Promise<void> }).openDetail(freeListing)
    await flushPromises()
    // 记录拿不到时确实判定不了已领取，按钮给出，重复领取由服务端兜底
    expect(wrapper.findAll('button').some((b) => b.text().includes('免费领取并读取源码'))).toBe(true)
    expect(purchaseMarketListingMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('已领取过的条目不再给领取按钮，详情直接反查副本读源码', async () => {
    setupStores()
    getMyMarketPurchasesMock.mockResolvedValue({
      data: { data: [{ listingId: 11, status: 'PAID', pricePaid: 0 }] },
    } as never)
    getStrategyListMock.mockResolvedValue({
      data: { data: { records: [{ strategyId: 501, strategyCode: 'MKT11-U1001' }] } },
    } as never)
    getStrategyMock.mockResolvedValue({ data: { data: { strategySource: '# cached' } } } as never)

    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => Promise<void> }).openDetail(freeListing)
    await flushPromises()

    expect(wrapper.text()).toContain('已领取 · 源码自动读取')
    expect(wrapper.findAll('button').some((b) => b.text().includes('免费领取并读取源码'))).toBe(false)
    // 按 MKT{listingId}-U{userId} 编码反查副本，并把结果写回缓存
    expect(getStrategyListMock).toHaveBeenCalled()
    const cache = secureStorage.getItem<Record<string, Record<string, number>>>('market_copy_ids')
    expect(cache?.['1001']?.['11']).toBe(501)
    expect(getStrategyMock).toHaveBeenCalledWith(501)
    expect(purchaseMarketListingMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('策略市场：订阅 / 买断 / 黑盒的动作收敛', () => {
  it('订阅制只给「订阅」口径：不展示源码、不请求副本', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => void }).openDetail(monthlyListing)
    await flushPromises()

    expect(wrapper.text()).toContain('订阅 / 黑盒 · 不公开源码')
    expect(wrapper.text()).toContain('订阅请在网页管理台开通')
    expect(wrapper.findAll('button').some((b) => b.text().includes('免费领取'))).toBe(false)
    expect(getStrategyMock).not.toHaveBeenCalled()
    expect(getStrategyListMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('对订阅条目调用领取会被客户端能力边界挡住，不发购买请求', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => void }).openDetail(monthlyListing)
    await flushPromises()

    await (wrapper.vm as unknown as { acquireListing: () => Promise<void> }).acquireListing()
    await flushPromises()

    expect(purchaseMarketListingMock).not.toHaveBeenCalled()
    expect(ElMessage.warning).toHaveBeenCalledWith('客户端只提供订阅；上架策略或模型请到网页管理台')
    wrapper.unmount()
  })

  it('标免费但价格大于 0 / 黑盒交付：只指向网页管理台，不给领取', async () => {
    setupStores()
    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => void }).openDetail(blackBoxListing)
    await flushPromises()

    expect(wrapper.text()).toContain('买断 / 黑盒策略仅支持网页管理台办理')
    expect(wrapper.findAll('button').some((b) => b.text().includes('免费领取'))).toBe(false)
    expect(purchaseMarketListingMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('策略市场：异常路径不留下半截状态', () => {
  it('详情接口失败：弹层保留列表行数据，只提示错误，不读源码', async () => {
    setupStores()
    getMarketListingDetailMock.mockRejectedValueOnce(new Error('详情 404'))

    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => Promise<void> }).openDetail(freeListing)
    await flushPromises()

    expect(ElMessage.error).toHaveBeenCalledWith('详情 404')
    // 弹层仍用列表行兜底，标题不丢
    expect(wrapper.text()).toContain('双均线交叉')
    expect(getStrategyMock).not.toHaveBeenCalled()
    expect(getStrategyListMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('副本源码读取失败：清空源码区并提示，不残留半截代码', async () => {
    setupStores()
    getMyMarketPurchasesMock.mockResolvedValue({ data: { data: [] } } as never)
    getStrategyListMock.mockResolvedValue({
      data: { data: { records: [{ strategyId: 501, strategyCode: 'MKT11-U1001' }] } },
    } as never)
    getStrategyMock.mockRejectedValueOnce(new Error('源码服务 503'))
    purchaseMarketListingMock.mockResolvedValue({ data: { data: { strategyId: 501, listingId: 11 } } } as never)

    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => Promise<void> }).openDetail(freeListing)
    await flushPromises()
    const claim = wrapper.findAll('button').find((b) => b.text().includes('免费领取并读取源码'))!
    await claim.trigger('click')
    await flushPromises()

    expect(ElMessage.error).toHaveBeenCalledWith('源码服务 503')
    expect(wrapper.text()).not.toContain('buy()')
    // 领取本身成功，副本 id 仍要落缓存，便于稍后重试读源码
    const cache = secureStorage.getItem<Record<string, Record<string, number>>>('market_copy_ids')
    expect(cache?.['1001']?.['11']).toBe(501)
    wrapper.unmount()
  })

  it('领取失败：提示服务端原因，不写副本缓存，按钮可再试', async () => {
    setupStores()
    getMyMarketPurchasesMock.mockResolvedValue({ data: { data: [] } } as never)
    purchaseMarketListingMock.mockRejectedValueOnce(new Error('该策略已下架'))

    const wrapper = pageBody()
    await flushPromises()
    await (wrapper.vm as unknown as { openDetail: (r: unknown) => Promise<void> }).openDetail(freeListing)
    await flushPromises()
    const claim = wrapper.findAll('button').find((b) => b.text().includes('免费领取并读取源码'))!
    await claim.trigger('click')
    await flushPromises()

    expect(ElMessage.error).toHaveBeenCalledWith('该策略已下架')
    expect(secureStorage.getItem('market_copy_ids')).toBeNull()
    expect(wrapper.findAll('button').some((b) => b.text().includes('免费领取并读取源码'))).toBe(true)
    expect(ElMessage.success).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
