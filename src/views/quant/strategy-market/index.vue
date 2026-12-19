<template>
  <div class="page-container">
    <BreadcrumbNav />
    <PageHeader
      title="策略市场"
      :description="`浏览已上架策略。${MARKET_CLIENT_SCOPE_HINT}。策略市场依赖账号身份与授权，仅在在线登录状态下可用。`"
    >
      <template #actions>
        <el-tag v-if="canUseMarket" type="success" effect="plain" size="small">在线登录</el-tag>
        <el-tag v-else type="warning" effect="plain" size="small">暂不可用</el-tag>
      </template>
    </PageHeader>

    <!-- 在线登录硬门禁：单机 / 未登录 / 网关不可达时，不发任何市场请求 -->
    <StateBlock
      v-if="!canUseMarket"
      type="degraded"
      :title="gateTitle"
      :description="gateDescription"
    >
      <el-button type="primary" size="small" @click="handleGateAction">
        {{ gateActionText }}
      </el-button>
      <!-- 单机态不能只留一个「去登录」把没账号的人顶在空页上：给一条回本机继续干活的出口 -->
      <el-button v-if="userStore.isStandalone" size="small" @click="backToLocal">
        回本机工作台
      </el-button>
      <p v-if="userStore.isStandalone" class="sm-fallback-tip">
        本机策略库、回测与模拟盘都在单机模式下可用；市场只是订阅云端策略的入口，不影响本地功能。
      </p>
    </StateBlock>

    <template v-else>
      <SearchArea :model="query" @search="handleSearch" @reset="handleReset">
        <el-form-item label="市场">
          <el-radio-group v-model="scope" @change="handleSearch">
            <el-radio-button value="tenant">企业市场</el-radio-button>
            <el-radio-button value="public">社区市场</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="策略名称">
          <el-input
            v-model="query.keyword"
            placeholder="筛选当前页"
            clearable
            style="width: 180px"
          />
        </el-form-item>
        <el-form-item label="排序">
          <el-select v-model="query.sortBy" style="width: 130px" @change="handleSearch">
            <el-option label="评分" value="rating" />
            <el-option label="销量" value="sales" />
            <el-option label="夏普" value="sharpe" />
            <el-option label="索提诺" value="sortino" />
            <el-option label="卡玛" value="calmar" />
          </el-select>
        </el-form-item>
      </SearchArea>

      <StateBlock
        v-if="loadError"
        type="error"
        title="策略市场加载失败"
        :description="loadError"
      >
        <el-button size="small" type="primary" @click="loadData">重新加载</el-button>
        <!-- 401/403 不是普通网络抖动：token 已失效，重试只会再失败一次，给回登录的出口 -->
        <el-button v-if="authExpired" size="small" @click="relogin">重新登录</el-button>
      </StateBlock>

      <!-- 领取记录没拉通时明说，避免已购策略继续显示「免费领取」 -->
      <el-alert
        v-if="purchasesError && !loadError"
        class="purchase-warning"
        type="warning"
        :closable="false"
        show-icon
        title="领取记录未同步"
      >
        <span>已购策略可能仍显示「免费领取」，重复领取由服务端兜底判定。</span>
        <el-button size="small" text type="primary" @click="retryPurchases">重试查询</el-button>
      </el-alert>

      <DataTable :data="filteredRows" :loading="loading" :density="density" stripe @refresh="loadData">
        <template #toolbar>
          <el-tag type="info" effect="plain" size="small">
            {{ MARKET_CLIENT_SCOPE_HINT }}
          </el-tag>
          <el-tag v-if="query.keyword.trim()" type="info" effect="plain" size="small">
            本页命中 {{ filteredRows.length }} 条
          </el-tag>
          <el-tag type="info" effect="plain" size="small">
            订阅 / 买断策略不提供源码，仅免费白盒策略领取后可查看源码
          </el-tag>
          <TablePrefsControl
            :columns="TABLE_COLUMNS"
            :hidden="[...hidden]"
            :density="density"
            @toggle="toggleHidden"
            @update:density="setDensity"
            @reset="handleResetPrefs"
          />
        </template>

        <el-table-column label="ID" prop="id" width="80" align="center" />
        <el-table-column label="策略名称" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="listing-title">{{ row.title || '-' }}</span>
            <el-tag :type="priceModelTagType(row.priceModel)" size="small" effect="dark" class="listing-model">
              {{ priceModelLabel(row.priceModel) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('price')" label="价格" width="110" align="right">
          <template #default="{ row }">{{ formatListingPrice(row) }}</template>
        </el-table-column>
        <el-table-column v-if="!isHidden('ratingAvg')" label="评分" prop="ratingAvg" width="90" align="right">
          <template #default="{ row }">{{ formatMetric(row.ratingAvg) }}</template>
        </el-table-column>
        <el-table-column v-if="!isHidden('sharpeRatio')" label="夏普" prop="sharpeRatio" width="90" align="right">
          <template #default="{ row }">{{ formatMetric(row.sharpeRatio) }}</template>
        </el-table-column>
        <el-table-column v-if="!isHidden('sortinoRatio')" label="索提诺" prop="sortinoRatio" width="95" align="right">
          <template #default="{ row }">{{ formatMetric(row.sortinoRatio) }}</template>
        </el-table-column>
        <el-table-column v-if="!isHidden('calmarRatio')" label="卡玛" prop="calmarRatio" width="90" align="right">
          <template #default="{ row }">{{ formatMetric(row.calmarRatio) }}</template>
        </el-table-column>
        <el-table-column v-if="!isHidden('annualizedReturn')" label="年化收益" width="100" align="right">
          <template #default="{ row }">
            <span :style="{ color: pnlColor(row.annualizedReturn) }">{{ formatMetric(row.annualizedReturn) }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('maxDrawdown')" label="最大回撤" width="100" align="right">
          <template #default="{ row }">{{ formatMetric(row.maxDrawdown) }}</template>
        </el-table-column>
        <el-table-column v-if="!isHidden('salesCount')" label="销量" prop="salesCount" width="80" align="right" />
        <el-table-column label="操作" width="90" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </DataTable>

      <PaginationBar
        v-model:current-page="query.page"
        v-model:page-size="query.size"
        :total="total"
        @change="loadData"
      />

      <el-dialog v-model="detailVisible" title="策略详情" width="820px" @closed="resetDetail">
        <div class="detail-head">
          <span class="detail-title">{{ detail.title || '-' }}</span>
          <el-tag :type="priceModelTagType(detail.priceModel)" size="small" effect="dark">
            {{ priceModelLabel(detail.priceModel) }}
          </el-tag>
          <el-tag :type="sourceAllowed ? 'success' : 'warning'" size="small" effect="plain">
            {{ sourceAllowed ? '免费白盒 · 可查看源码' : '订阅 / 黑盒 · 不公开源码' }}
          </el-tag>
        </div>

        <el-descriptions :column="2" border class="detail-desc">
          <el-descriptions-item label="上架 ID">{{ detail.id ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="策略 ID">{{ detail.strategyId ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="计价方式">{{ priceModelLabel(detail.priceModel) }}</el-descriptions-item>
          <el-descriptions-item label="价格">{{ formatListingPrice(detail) }}</el-descriptions-item>
          <el-descriptions-item label="评分">{{ formatMetric(detail.ratingAvg) }}</el-descriptions-item>
          <el-descriptions-item label="销量">{{ detail.salesCount ?? 0 }}</el-descriptions-item>
          <el-descriptions-item label="夏普">{{ formatMetric(detail.sharpeRatio) }}</el-descriptions-item>
          <el-descriptions-item label="索提诺">{{ formatMetric(detail.sortinoRatio) }}</el-descriptions-item>
          <el-descriptions-item label="卡玛">{{ formatMetric(detail.calmarRatio) }}</el-descriptions-item>
          <el-descriptions-item label="年化收益">
            <span :style="{ color: pnlColor(detail.annualizedReturn) }">{{ formatMetric(detail.annualizedReturn) }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="最大回撤">{{ formatMetric(detail.maxDrawdown) }}</el-descriptions-item>
          <el-descriptions-item label="上架时间">{{ detail.createTime || '-' }}</el-descriptions-item>
        </el-descriptions>

        <div v-if="detail.description" class="detail-section">
          <div class="section-title">策略描述</div>
          <div class="detail-text">{{ detail.description }}</div>
        </div>

        <div v-if="!sourceAllowed" class="detail-section">
          <el-alert
            type="warning"
            :closable="false"
            show-icon
            title="订阅策略不提供源码"
            description="该策略为订阅 / 买断或黑盒交付。源码由服务端加密托管，客户端不请求、不展示源码；授权仅用于运行与回测。"
          />
        </div>

        <div v-else v-loading="sourceLoading" class="detail-section">
          <div class="section-title">策略源码</div>
          <pre v-if="detailSource" class="code-preview">{{ detailSource }}</pre>
          <StateBlock
            v-else-if="!sourceLoading && !acquired"
            type="info"
            size="small"
            title="领取后可查看源码"
            description="免费白盒策略领取后会生成属于你的策略副本，源码只在你的副本里可见。"
          />
          <StateBlock
            v-else-if="!sourceLoading"
            type="empty"
            size="small"
            :title="copyId ? '该策略没有可展示的源码' : '已领取，但未找到策略副本'"
            :description="copyId
              ? '内置策略或服务端未返回源码字段。'
              : '已确认领取记录，但暂时没找到你的副本；请稍后重新打开详情重试。'"
          />
        </div>

        <template #footer>
          <el-button @click="detailVisible = false">关闭</el-button>
          <el-button
            v-if="marketListingAction(detail) === 'claim' && !acquired"
            type="primary"
            :loading="purchasing"
            @click="acquireListing"
          >
            免费领取并读取源码
          </el-button>
          <el-tag v-else-if="marketListingAction(detail) === 'claim'" type="success" effect="plain" size="small">
            已领取 · 源码自动读取
          </el-tag>
          <el-tag v-else-if="marketListingAction(detail) === 'subscribe'" type="warning" effect="plain" size="small">
            订阅请在网页管理台开通 · 开通后回客户端刷新
          </el-tag>
          <el-tag v-else-if="marketListingAction(detail) === 'console'" type="warning" effect="plain" size="small">
            买断 / 黑盒策略仅支持网页管理台办理
          </el-tag>
        </template>
      </el-dialog>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { useDesktopStore } from '@/stores/desktop'
import { unwrapApi } from '@/utils/api-response'
import { secureStorage } from '@/utils/storage'
import {
  formatListingPrice,
  formatMetric,
  canViewListingSource,
  marketListingAction,
  priceModelLabel,
  priceModelTagType,
  MARKET_CLIENT_SCOPE_HINT
} from '@/utils/strategy-market'
import {
  getMarketListings,
  getPublicMarketListings,
  getMarketListingDetail,
  getMyMarketPurchases,
  purchaseMarketListing,
  type MarketListing,
  type MarketPage,
  type MarketPurchaseResult,
  type MarketPurchaseView
} from '@/api/modules/strategy-market'
import { getStrategy, getStrategyList, type QuantStrategy } from '@/api/modules/quant'
import BreadcrumbNav from '@/components/business/BreadcrumbNav.vue'
import PageHeader from '@/components/business/PageHeader.vue'
import SearchArea from '@/components/business/SearchArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'

defineOptions({ name: 'QuantStrategyMarket' })

const router = useRouter()
const userStore = useUserStore()
const desktopStore = useDesktopStore()

/** 策略市场是纯云端能力：在线模式 + 有效登录 + 网关可达，三者缺一不可 */
const canUseMarket = computed(
  () => userStore.isOnline && userStore.isLogin && !desktopStore.offline
)

const gateTitle = computed(() => {
  if (userStore.isStandalone) return '策略市场需要在线登录'
  if (!userStore.isLogin) return '请先登录账号'
  return '服务端暂时不可达'
})

const gateDescription = computed(() => {
  if (userStore.isStandalone) {
    return '策略授权依赖账号身份，单机模式没有云端账号，无法领取或查看市场策略。'
  }
  if (!userStore.isLogin) {
    return '登录后才能浏览策略市场、领取免费白盒策略并查看自己的策略副本源码。'
  }
  return '网络请求失败，已切换到离线状态。请检查网关地址或网络后重试。'
})

const gateActionText = computed(() => {
  if (userStore.isStandalone) return '选择在线模式'
  if (!userStore.isLogin) return '去登录'
  return '重新连接'
})

function backToLocal() {
  router.push('/standalone').catch(() => {})
}

/** 收益色：A 股口径，赚红亏绿，0/缺值保持中性 */
function pnlColor(v: unknown): string {
  if (v == null || !Number.isFinite(Number(v)) || Number(v) === 0) return 'inherit'
  return Number(v) > 0 ? 'var(--finance-up)' : 'var(--finance-down)'
}

function handleGateAction() {
  if (userStore.isStandalone) {
    router.push('/login-entry')
    return
  }
  if (!userStore.isLogin) {
    userStore.setRedirectPath(router.currentRoute.value.fullPath)
    router.push('/login')
    return
  }
  desktopStore.exitOfflineMode()
  void loadData()
  void loadMyPurchases()
}

const scope = ref<'tenant' | 'public'>('tenant')
const query = reactive({ page: 1, size: 20, sortBy: 'rating', keyword: '' })

const TABLE_COLUMNS = [
  { key: 'price', label: '价格' },
  { key: 'ratingAvg', label: '评分' },
  { key: 'sharpeRatio', label: '夏普' },
  { key: 'sortinoRatio', label: '索提诺' },
  { key: 'calmarRatio', label: '卡玛' },
  { key: 'annualizedReturn', label: '年化收益' },
  { key: 'maxDrawdown', label: '最大回撤' },
  { key: 'salesCount', label: '销量' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.strategy-market')

const loading = ref(false)
const loadError = ref('')
const total = ref(0)
const rows = ref<MarketListing[]>([])

/**
 * 登录失效与普通请求失败要分开处置：401/403、token 过期这类错误重试也不会成功，
 * 必须先把人送回登录页，否则用户会一直在错误块里点「重新加载」。
 * 后端目前只抛消息文本，这里按状态码与常见提示词兜底识别。
 */
const AUTH_ERROR_PATTERN = /(^|\D)(401|403)(\D|$)|登录(已)?(过期|失效)|未登录|请重新登录|token\s*(过期|失效)/i
const authExpired = computed(() => AUTH_ERROR_PATTERN.test(loadError.value))

function relogin() {
  userStore.setRedirectPath(router.currentRoute.value.fullPath)
  router.push('/login').catch(() => {})
}

/** 后端没有 keyword 参数，这里只做当前页筛选，避免假装服务端搜索 */
const filteredRows = computed(() => {
  const keyword = query.keyword.trim().toLowerCase()
  if (!keyword) return rows.value
  return rows.value.filter((row) =>
    [row.title, row.description, row.strategyId]
      .some((value) => String(value ?? '').toLowerCase().includes(keyword))
  )
})

async function loadData() {
  if (!canUseMarket.value) return
  loading.value = true
  loadError.value = ''
  try {
    const params = { page: query.page, size: query.size, sortBy: query.sortBy }
    const res = scope.value === 'public'
      ? await getPublicMarketListings(params)
      : await getMarketListings(params)
    const page = unwrapApi<MarketPage>(res)
    rows.value = Array.isArray(page?.records) ? page.records : []
    total.value = Number(page?.total ?? 0)
  } catch (error: unknown) {
    loadError.value = error instanceof Error ? error.message : '加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function handleSearch() {
  query.page = 1
  saveFilter({ scope: scope.value, keyword: query.keyword, sortBy: query.sortBy })
  loadData()
}

function handleReset() {
  scope.value = 'tenant'
  query.sortBy = 'rating'
  query.keyword = ''
  query.page = 1
  saveFilter({ scope: 'tenant', keyword: '', sortBy: 'rating' })
  loadData()
}

function handleResetPrefs() {
  resetTablePrefs()
  scope.value = 'tenant'
  query.sortBy = 'rating'
  query.keyword = ''
  query.page = 1
  loadData()
}

const detailVisible = ref(false)
const detail = ref<MarketListing>({})
const detailSource = ref('')
const sourceLoading = ref(false)
const purchasing = ref(false)

/** 已领取的上架 ID（来自 /my-purchases），避免重复点击「免费领取」 */
const acquiredIds = reactive(new Set<string>())
const purchasesLoaded = ref(false)
const purchasesError = ref('')
/** 当前运行里解析出的买家副本 id */
const copyIds = reactive<Record<string, number>>({})

const COPY_MAP_KEY = 'market_copy_ids'
type CopyMap = Record<string, Record<string, number>>

function readCopyMap(): CopyMap {
  const stored = secureStorage.getItem<CopyMap>(COPY_MAP_KEY)
  return stored && typeof stored === 'object' && !Array.isArray(stored) ? stored : {}
}

function readCachedCopyId(listingId: string | number): number | undefined {
  const uid = String(userStore.userId || '')
  if (!uid) return undefined
  const value = readCopyMap()[uid]?.[String(listingId)]
  return typeof value === 'number' && value > 0 ? value : undefined
}

function writeCachedCopyId(listingId: string | number, strategyId: number): void {
  const uid = String(userStore.userId || '')
  if (!uid) return
  const map = readCopyMap()
  map[uid] = { ...(map[uid] || {}), [String(listingId)]: strategyId }
  secureStorage.setItem(COPY_MAP_KEY, map)
}

const copyId = computed(() => {
  const id = detail.value.id
  return id == null ? undefined : copyIds[String(id)]
})
const sourceAllowed = computed(() => canViewListingSource(detail.value))
const acquired = computed(() => {
  const id = detail.value.id
  if (id == null) return false
  const key = String(id)
  return !!copyIds[key] || acquiredIds.has(key)
})

async function loadMyPurchases() {
  try {
    const res = await getMyMarketPurchases()
    const purchases = unwrapApi<MarketPurchaseView[]>(res)
    acquiredIds.clear()
    ;(Array.isArray(purchases) ? purchases : []).forEach((purchase) => {
      if (purchase.listingId != null && (purchase.status === 'PAID' || purchase.status === 'SUCCESS')) {
        acquiredIds.add(String(purchase.listingId))
      }
    })
    purchasesError.value = ''
    purchasesLoaded.value = true
  } catch (error: unknown) {
    // 购买记录只用于跳过重复领取，失败不阻塞浏览；但不能装作已同步——
    // 否则已购条目仍显示「免费领取」，用户点进去才发现领不了。
    purchasesLoaded.value = false
    purchasesError.value = error instanceof Error ? error.message : '领取记录查询失败'
  }
}

function retryPurchases() {
  purchasesError.value = ''
  void loadMyPurchases()
}

/**
 * /my-purchases 不返回副本 id，按后端约定反查：
 * 副本编码 = MKT{listingId}-U{buyerUserId}，且副本归属当前登录用户。
 */
async function resolveCopyId(listing: MarketListing): Promise<number | undefined> {
  const listingId = listing.id
  if (listingId == null) return undefined
  const key = String(listingId)
  if (copyIds[key]) return copyIds[key]
  const cached = readCachedCopyId(key)
  if (cached) {
    copyIds[key] = cached
    return cached
  }
  const uid = String(userStore.userId || '')
  if (!uid) return undefined
  const expectedCode = `MKT${key}-U${uid}`
  const findByCode = async (name?: string): Promise<number | undefined> => {
    const res = await getStrategyList({ pageNum: 1, pageSize: 100, name })
    const page = unwrapApi<{ records?: QuantStrategy[] }>(res)
    const hit = (page?.records || []).find((strategy) => strategy.strategyCode === expectedCode)
    return hit?.strategyId ? Number(hit.strategyId) : undefined
  }
  let found = await findByCode(listing.title)
  if (!found && listing.title) found = await findByCode()
  if (found) {
    copyIds[key] = found
    writeCachedCopyId(key, found)
  }
  return found
}

async function loadSourceFromCopy() {
  const strategyId = copyId.value
  // 二次防线：订阅 / 黑盒策略即使有副本 id 也不去取源码
  if (!strategyId || !sourceAllowed.value) return
  sourceLoading.value = true
  try {
    const res = await getStrategy(strategyId)
    const copy = unwrapApi<QuantStrategy>(res)
    detailSource.value = copy?.strategySource || ''
  } catch (error: unknown) {
    detailSource.value = ''
    ElMessage.error(error instanceof Error ? error.message : '读取策略副本源码失败')
  } finally {
    sourceLoading.value = false
  }
}

async function openDetail(row: MarketListing) {
  detail.value = { ...row }
  detailSource.value = ''
  detailVisible.value = true
  if (row.id == null) return
  const key = String(row.id)
  const cached = readCachedCopyId(key)
  if (cached) copyIds[key] = cached
  try {
    const res = await getMarketListingDetail(Number(row.id))
    detail.value = { ...row, ...unwrapApi<MarketListing>(res) }
  } catch (error: unknown) {
    ElMessage.error(error instanceof Error ? error.message : '加载策略详情失败')
  }
  // 仅免费白盒策略会读取源码；订阅策略不会走到这里。
  // 已领取过的策略自动反查副本并读取源码，不再要求用户重新点领取。
  if (!sourceAllowed.value) return
  if (!purchasesLoaded.value) await loadMyPurchases()
  try {
    if (!copyId.value && acquired.value) {
      sourceLoading.value = true
      await resolveCopyId(detail.value)
    }
  } catch {
    // 反查失败时保留「已领取」状态，不弹干扰提示
  } finally {
    sourceLoading.value = false
  }
  if (copyId.value) await loadSourceFromCopy()
}

function resetDetail() {
  detail.value = {}
  detailSource.value = ''
  sourceLoading.value = false
  purchasing.value = false
}

async function acquireListing() {
  const listingId = detail.value.id
  if (listingId == null) return
  // 客户端只能订阅 / 领取免费白盒；订阅开通、买断与上架都在网页管理台完成
  if (marketListingAction(detail.value) !== 'claim') {
    ElMessage.warning(MARKET_CLIENT_SCOPE_HINT)
    return
  }
  if (!sourceAllowed.value) {
    ElMessage.warning('订阅 / 买断策略不提供源码')
    return
  }
  purchasing.value = true
  try {
    const res = await purchaseMarketListing(Number(listingId))
    const result = unwrapApi<MarketPurchaseResult>(res)
    acquiredIds.add(String(listingId))
    if (result?.strategyId) {
      const strategyId = Number(result.strategyId)
      copyIds[String(listingId)] = strategyId
      writeCachedCopyId(listingId, strategyId)
      await loadSourceFromCopy()
    }
    detail.value = { ...detail.value, salesCount: (detail.value.salesCount ?? 0) + 1 }
    ElMessage.success('策略已领取到你的账号')
  } catch (error: unknown) {
    ElMessage.error(error instanceof Error ? error.message : '领取策略失败')
  } finally {
    purchasing.value = false
  }
}

onMounted(() => {
  if (filter.value.scope === 'tenant' || filter.value.scope === 'public') scope.value = filter.value.scope
  if (typeof filter.value.keyword === 'string') query.keyword = filter.value.keyword
  if (typeof filter.value.sortBy === 'string') query.sortBy = filter.value.sortBy
  if (!canUseMarket.value) return
  void loadData()
  void loadMyPurchases()
})
</script>

<style scoped lang="scss">
.listing-title {
  font-weight: var(--kk-font-weight-medium);
  margin-right: 8px;
}

.listing-model {
  vertical-align: middle;
}

.detail-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.detail-title {
  font-size: var(--font-size-lg, 16px);
  font-weight: var(--font-weight-semibold, 600);
  color: var(--el-text-color-primary);
}

.detail-desc {
  margin-bottom: 16px;
}

.detail-section {
  margin-top: 16px;
}

.section-title {
  font-size: var(--font-size-sm, 13px);
  font-weight: var(--kk-font-weight-medium);
  color: var(--el-text-color-regular);
  margin-bottom: 8px;
}

.detail-text {
  white-space: pre-wrap;
  line-height: 1.6;
  color: var(--el-text-color-regular);
}

.code-preview {
  max-height: 360px;
  overflow: auto;
  margin: 0;
  padding: 12px;
  border-radius: var(--kk-radius-sm, 6px);
  background: var(--kk-bg-content);
  color: var(--el-text-color-primary);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
}

/* 单机态出口说明：弱化，只在门禁块里出现，别抢「选择在线模式」的注意力 */
.sm-fallback-tip {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
</style>
