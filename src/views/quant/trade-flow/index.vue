<template>
  <div class="trade-flow-container">
    <PageHeader
      title="交易流水"
      description="只读审计视图：委托与成交按当前用户/租户隔离；账户性质（模拟 SIM / 实盘 LIVE / 未分类）由补传回执冗余在流水上，未知通道不再默认算实盘。"
    >
      <template #actions>
        <el-button size="small" :icon="Refresh" @click="reload">刷新</el-button>
      </template>
    </PageHeader>

    <FilterBar :model="filter" @search="reload" @reset="resetFilter">
      <el-form-item label="市场">
        <el-select v-model="filter.market" placeholder="全部" clearable style="width: 110px" @change="reload" aria-label="市场口径">
          <el-option label="全部（含未分类）" value="" />
          <el-option label="模拟 SIM" value="SIM" />
          <el-option label="实盘 LIVE" value="LIVE" />
          <el-option label="未分类" value="UNCLASSIFIED" />
        </el-select>
      </el-form-item>
      <el-form-item label="账户ID">
        <el-input v-model="filter.accountId" placeholder="quant_account.id" clearable style="width: 130px" @keyup.enter="reload" aria-label="账户ID" />
      </el-form-item>
      <el-form-item label="实例ID">
        <el-input v-model="filter.instanceId" placeholder="instanceId" clearable style="width: 160px" @keyup.enter="reload" aria-label="实例ID" />
      </el-form-item>
      <el-form-item label="标的">
        <el-input v-model="filter.symbol" placeholder="如 600000" clearable style="width: 120px" @keyup.enter="reload" aria-label="如 600000" />
      </el-form-item>
      <el-form-item label="动作">
        <el-select v-model="filter.action" placeholder="全部" clearable style="width: 110px" @change="reload" aria-label="全部">
          <el-option label="买入 BUY" value="BUY" />
          <el-option label="卖出 SELL" value="SELL" />
          <el-option label="撤单 CANCEL" value="CANCEL" />
        </el-select>
      </el-form-item>
      <el-form-item label="时间范围">
        <el-date-picker
          v-model="timeRange"
          type="datetimerange"
          range-separator="至"
          start-placeholder="开始"
          end-placeholder="结束"
          value-format="YYYY-MM-DD HH:mm:ss"
          style="width: 340px"
        />
      </el-form-item>
    </FilterBar>

    <PageCard>

      <!-- 双 Tab：委托流水 / 成交记录 -->
      <el-tabs v-model="activeTab" @tab-change="reload">
        <el-tab-pane label="委托流水" name="order">
          <DataTable :data="orderRows" :loading="loading" :density="orderPrefs.density.value" stripe border>
            <template #toolbar>
              <TablePrefsControl
                :columns="ORDER_COLUMNS"
                :hidden="[...orderPrefs.hidden.value]"
                :density="orderPrefs.density.value"
                @toggle="orderPrefs.toggleHidden"
                @update:density="orderPrefs.setDensity"
                @reset="orderPrefs.reset"
              />
            </template>
            <el-table-column prop="orderLogId" label="委托流水号" min-width="160" show-overflow-tooltip />
            <el-table-column v-if="!orderPrefs.isHidden('symbol')" prop="symbol" label="标的" width="100" />
            <el-table-column label="动作" width="90">
              <template #default="{ row }">
                <StatusTag :status="row.action" :map="ACTION_MAP" />
              </template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('orderType')" prop="orderType" label="类型" width="90" />
            <el-table-column v-if="!orderPrefs.isHidden('price')" prop="price" label="委托价" width="100" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.price ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('quantity')" prop="quantity" label="委托量" width="100" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.quantity ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('filledPrice')" prop="filledPrice" label="成交均价" width="100" align="right">
              <template #default="{ row }">{{ row.filledPrice ?? '--' }}</template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('filledQuantity')" prop="filledQuantity" label="已成交量" width="100" align="right">
              <template #default="{ row }">{{ row.filledQuantity ?? '--' }}</template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('status')" prop="status" label="状态" width="110">
              <template #default="{ row }">
                <StatusTag v-if="row.status" :status="row.status" :map="ORDER_STATUS_MAP" />
                <span v-else>--</span>
              </template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('channel')" label="券商通道" width="110">
              <template #default="{ row }">
                <el-tag size="small" type="info">{{ row.channel || 'relay' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('account')" label="账户 / 模式" width="140">
              <template #default="{ row }">
                <StatusTag :status="row.accountType || 'UNCLASSIFIED'" :map="ACCOUNT_TYPE_MAP" />
                <span class="account-id">{{ row.accountId == null ? '—' : '#' + row.accountId }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="!orderPrefs.isHidden('instanceId')" prop="instanceId" label="实例" min-width="130" show-overflow-tooltip />
            <el-table-column v-if="!orderPrefs.isHidden('createTime')" prop="createTime" label="时间" width="170" />
            <el-table-column label="操作" width="90" fixed="right">
              <template #default="{ row }">
                <el-button size="small" type="primary" link @click="viewFills(row as OrderLogRecord)">成交</el-button>
              </template>
            </el-table-column>
          </DataTable>
        </el-tab-pane>

        <el-tab-pane :label="fillTabLabel" name="fill">
          <el-alert
            v-if="fillFilter.orderLogId"
            type="success"
            :closable="true"
            show-icon
            style="margin-bottom: 8px"
            :title="`已按委托流水号 ${fillFilter.orderLogId} 收敛，清除后显示租户内全部成交`"
            @close="clearOrderLogScope"
          />
          <DataTable :data="fillRows" :loading="loading" :density="fillPrefs.density.value" stripe border>
            <template #toolbar>
              <TablePrefsControl
                :columns="FILL_COLUMNS"
                :hidden="[...fillPrefs.hidden.value]"
                :density="fillPrefs.density.value"
                @toggle="fillPrefs.toggleHidden"
                @update:density="fillPrefs.setDensity"
                @reset="fillPrefs.reset"
              />
            </template>
            <el-table-column prop="fillId" label="成交回报ID" min-width="160" show-overflow-tooltip />
            <el-table-column v-if="!fillPrefs.isHidden('symbol')" prop="symbol" label="标的" width="100" />
            <el-table-column label="动作" width="90">
              <template #default="{ row }">
                <StatusTag :status="row.action" :map="ACTION_MAP" />
              </template>
            </el-table-column>
            <el-table-column v-if="!fillPrefs.isHidden('fillPrice')" prop="fillPrice" label="成交价" width="110" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.fillPrice ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column v-if="!fillPrefs.isHidden('fillQuantity')" prop="fillQuantity" label="成交量" width="110" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.fillQuantity ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column v-if="!fillPrefs.isHidden('commission')" prop="commission" label="佣金" width="100" align="right">
              <template #default="{ row }">{{ row.commission ?? '--' }}</template>
            </el-table-column>
            <el-table-column v-if="!fillPrefs.isHidden('orderLogId')" prop="orderLogId" label="关联委托" min-width="150" show-overflow-tooltip />
            <el-table-column v-if="!fillPrefs.isHidden('account')" label="账户 / 模式" width="140">
              <template #default="{ row }">
                <StatusTag :status="row.accountType || 'UNCLASSIFIED'" :map="ACCOUNT_TYPE_MAP" />
                <span class="account-id">{{ row.accountId == null ? '—' : '#' + row.accountId }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="!fillPrefs.isHidden('instanceId')" prop="instanceId" label="实例" min-width="130" show-overflow-tooltip />
            <el-table-column v-if="!fillPrefs.isHidden('fillTime')" prop="fillTime" label="成交时间" width="170" />
          </DataTable>
        </el-tab-pane>
      </el-tabs>

      <PaginationBar
        :current-page="pageNum"
        :page-size="pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        @change="onPageChange"
      />
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { ElMessage } from 'element-plus'
import {
  listOrderLogs,
  listFillLogs,
  type OrderLogRecord,
  type FillLogRecord,
} from '@/api/modules/quant-trade-flow'
import { unwrapApi } from '@/utils/api-response'

const activeTab = ref<'order' | 'fill'>('order')
const loading = ref(false)
const ORDER_COLUMNS = [
  { key: 'symbol', label: '标的' },
  { key: 'orderType', label: '类型' },
  { key: 'price', label: '委托价' },
  { key: 'quantity', label: '委托量' },
  { key: 'filledPrice', label: '成交均价' },
  { key: 'filledQuantity', label: '已成交量' },
  { key: 'status', label: '状态' },
  { key: 'channel', label: '券商通道' },
  { key: 'account', label: '账户 / 模式' },
  { key: 'instanceId', label: '实例' },
  { key: 'createTime', label: '时间' },
]
const FILL_COLUMNS = [
  { key: 'symbol', label: '标的' },
  { key: 'fillPrice', label: '成交价' },
  { key: 'fillQuantity', label: '成交量' },
  { key: 'commission', label: '佣金' },
  { key: 'orderLogId', label: '关联委托' },
  { key: 'account', label: '账户 / 模式' },
  { key: 'instanceId', label: '实例' },
  { key: 'fillTime', label: '成交时间' },
]
const orderPrefs = useTablePrefs('quant.trade-flow.order')
const fillPrefs = useTablePrefs('quant.trade-flow.fill')
const orderRows = ref<OrderLogRecord[]>([])
const fillRows = ref<FillLogRecord[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)

const filter = reactive({ instanceId: '', symbol: '', action: '', market: '', accountId: '' })
const fillFilter = reactive({ orderLogId: '' })
const timeRange = ref<[string, string] | null>(null)

type Tone = 'ok' | 'warn' | 'error' | 'muted'
/** 动作字典：买入红、卖出绿、撤单中性 */
const ACTION_MAP: Record<string, { text: string; tone: Tone }> = {
  BUY: { text: '买入', tone: 'error' },
  SELL: { text: '卖出', tone: 'ok' },
  CANCEL: { text: '撤单', tone: 'muted' },
}
/** 账户性质字典：实盘 / 模拟 / 未分类三态显式呈现，未分类不冒充实盘 */
const ACCOUNT_TYPE_MAP: Record<string, { text: string; tone: Tone }> = {
  LIVE: { text: '实盘', tone: 'error' },
  SIM: { text: '模拟', tone: 'ok' },
  UNCLASSIFIED: { text: '未分类', tone: 'warn' },
}
/** 委托状态字典：未知状态由 StatusTag 回退原文 + muted，不伪装成功 */
const ORDER_STATUS_MAP: Record<string, { text: string; tone: Tone }> = {
  PENDING: { text: '待成交', tone: 'warn' },
  PARTIAL: { text: '部分成交', tone: 'warn' },
  FILLED: { text: '已成交', tone: 'ok' },
  CANCELED: { text: '已撤单', tone: 'muted' },
  REJECTED: { text: '已拒绝', tone: 'error' },
  UNKNOWN: { text: '未知', tone: 'muted' },
}

function marketParams() {
  return {
    market: (filter.market || undefined) as 'SIM' | 'LIVE' | 'UNCLASSIFIED' | undefined,
    accountId: filter.accountId ? Number(filter.accountId) : undefined,
  }
}

const fillTabLabel = computed(() => (fillFilter.orderLogId ? `成交记录（按委托收敛）` : '成交记录'))

function timeParams() {
  return timeRange.value
    ? { startTime: timeRange.value[0], endTime: timeRange.value[1] }
    : {}
}

async function loadCurrent() {
  if (activeTab.value === 'order') {
    await loadOrders()
  } else {
    await loadFills()
  }
}

async function reload() {
  pageNum.value = 1
  await loadCurrent()
}

async function loadOrders() {
  loading.value = true
  try {
    const res = await listOrderLogs({
      instanceId: filter.instanceId || undefined,
      symbol: filter.symbol || undefined,
      action: filter.action || undefined,
      ...marketParams(),
      ...timeParams(),
      pageNum: pageNum.value,
      pageSize: pageSize.value,
    })
    const data = unwrapApi<{ records: OrderLogRecord[]; total: number }>(res)
    orderRows.value = data.records ?? []
    total.value = Number(data.total ?? 0)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '委托流水加载失败')
  } finally {
    loading.value = false
  }
}

async function loadFills() {
  loading.value = true
  try {
    const res = await listFillLogs({
      instanceId: filter.instanceId || undefined,
      symbol: filter.symbol || undefined,
      action: filter.action || undefined,
      orderLogId: fillFilter.orderLogId || undefined,
      ...marketParams(),
      ...timeParams(),
      pageNum: pageNum.value,
      pageSize: pageSize.value,
    })
    const data = unwrapApi<{ records: FillLogRecord[]; total: number }>(res)
    fillRows.value = data.records ?? []
    total.value = Number(data.total ?? 0)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '成交记录加载失败')
  } finally {
    loading.value = false
  }
}

/** 从委托行跳到该笔委托的成交明细 */
function viewFills(row: OrderLogRecord) {
  fillFilter.orderLogId = row.orderLogId
  activeTab.value = 'fill'
  reload()
}

function clearOrderLogScope() {
  fillFilter.orderLogId = ''
  reload()
}

function resetFilter() {
  filter.instanceId = ''
  filter.symbol = ''
  filter.action = ''
  filter.market = ''
  filter.accountId = ''
  timeRange.value = null
  reload()
}

function onPageChange(page: number, size: number) {
  pageNum.value = page
  pageSize.value = size
  loadCurrent()
}

onMounted(() => {
  reload()
})
</script>

<style scoped>
.trade-flow-container { padding: 16px; }
.account-id { margin-left: 6px; color: var(--el-text-color-secondary); font-size: var(--kk-font-size-sm); }
</style>
