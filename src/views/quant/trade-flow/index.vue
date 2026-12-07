<template>
  <div class="trade-flow-container">
    <el-card shadow="never">
      <template #header>
        <div class="card-header-flex">
          <span>交易流水</span>
          <div class="header-actions">
            <el-button size="small" :icon="Refresh" @click="reload">刷新</el-button>
          </div>
        </div>
      </template>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="只读审计视图：委托与成交都按当前用户/租户隔离。账户性质（模拟 SIM / 实盘 LIVE / 未分类）由补传回执携带并冗余在流水上，未知通道不再默认算实盘。"
        style="margin-bottom: 12px"
      />

      <!-- 筛选区 -->
      <el-form :inline="true" size="small" class="filter-form" @submit.prevent>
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
        <el-form-item>
          <el-button type="primary" size="small" :icon="Search" @click="reload">查询</el-button>
          <el-button size="small" @click="resetFilter">重置</el-button>
        </el-form-item>
      </el-form>

      <!-- 双 Tab：委托流水 / 成交记录 -->
      <el-tabs v-model="activeTab" @tab-change="reload">
        <el-tab-pane label="委托流水" name="order">
          <el-table v-loading="loading" :data="orderRows" border stripe size="small">
            <el-table-column prop="orderLogId" label="委托流水号" min-width="160" show-overflow-tooltip />
            <el-table-column prop="symbol" label="标的" width="100" />
            <el-table-column label="动作" width="90">
              <template #default="{ row }">
                <el-tag :type="actionTagType(row.action)" size="small">{{ actionText(row.action) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="orderType" label="类型" width="90" />
            <el-table-column prop="price" label="委托价" width="100" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.price ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column prop="quantity" label="委托量" width="100" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.quantity ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column prop="filledPrice" label="成交均价" width="100" align="right">
              <template #default="{ row }">{{ row.filledPrice ?? '--' }}</template>
            </el-table-column>
            <el-table-column prop="filledQuantity" label="已成交量" width="100" align="right">
              <template #default="{ row }">{{ row.filledQuantity ?? '--' }}</template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }">{{ row.status || '--' }}</template>
            </el-table-column>
            <el-table-column label="券商通道" width="110">
              <template #default="{ row }">
                <el-tag size="small" type="info">{{ row.channel || 'relay' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="账户 / 模式" width="140">
              <template #default="{ row }">
                <el-tag size="small" :type="accountTagType(row.accountType)">{{ accountLabel(row.accountType) }}</el-tag>
                <span class="account-id">{{ row.accountId == null ? '—' : '#' + row.accountId }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="instanceId" label="实例" min-width="130" show-overflow-tooltip />
            <el-table-column prop="createTime" label="时间" width="170" />
            <el-table-column label="操作" width="90" fixed="right">
              <template #default="{ row }">
                <el-button size="small" type="primary" link @click="viewFills(row as OrderLogRecord)">成交</el-button>
              </template>
            </el-table-column>
          </el-table>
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
          <el-table v-loading="loading" :data="fillRows" border stripe size="small">
            <el-table-column prop="fillId" label="成交回报ID" min-width="160" show-overflow-tooltip />
            <el-table-column prop="symbol" label="标的" width="100" />
            <el-table-column label="动作" width="90">
              <template #default="{ row }">
                <el-tag :type="actionTagType(row.action)" size="small">{{ actionText(row.action) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="fillPrice" label="成交价" width="110" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.fillPrice ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column prop="fillQuantity" label="成交量" width="110" align="right">
              <template #default="{ row }"><PlaceholderText :value="row.fillQuantity ?? null" kind="missing" /></template>
            </el-table-column>
            <el-table-column prop="commission" label="佣金" width="100" align="right">
              <template #default="{ row }">{{ row.commission ?? '--' }}</template>
            </el-table-column>
            <el-table-column prop="orderLogId" label="关联委托" min-width="150" show-overflow-tooltip />
            <el-table-column label="账户 / 模式" width="140">
              <template #default="{ row }">
                <el-tag size="small" :type="accountTagType(row.accountType)">{{ accountLabel(row.accountType) }}</el-tag>
                <span class="account-id">{{ row.accountId == null ? '—' : '#' + row.accountId }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="instanceId" label="实例" min-width="130" show-overflow-tooltip />
            <el-table-column prop="fillTime" label="成交时间" width="170" />
          </el-table>
        </el-tab-pane>
      </el-tabs>

      <el-pagination
        v-model:current-page="pageNum"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next, jumper"
        style="margin-top: 12px; justify-content: flex-end"
        @current-change="loadCurrent"
        @size-change="reload"
      />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'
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
const orderRows = ref<OrderLogRecord[]>([])
const fillRows = ref<FillLogRecord[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)

const filter = reactive({ instanceId: '', symbol: '', action: '', market: '', accountId: '' })
const fillFilter = reactive({ orderLogId: '' })
const timeRange = ref<[string, string] | null>(null)

/** 账户性质展示：三态显式呈现，"未分类"不冒充实盘 */
function accountLabel(t?: string): string {
  if (t === 'LIVE') return '实盘'
  if (t === 'SIM') return '模拟'
  return '未分类'
}
function accountTagType(t?: string): 'danger' | 'success' | 'warning' {
  if (t === 'LIVE') return 'danger'
  if (t === 'SIM') return 'success'
  return 'warning'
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

function actionText(a: string): string {
  if (a === 'BUY') return '买入'
  if (a === 'SELL') return '卖出'
  if (a === 'CANCEL') return '撤单'
  return a
}

function actionTagType(a: string): 'success' | 'danger' | 'info' {
  if (a === 'BUY') return 'danger'
  if (a === 'SELL') return 'success'
  return 'info'
}

onMounted(() => {
  reload()
})
</script>

<style scoped>
.trade-flow-container { padding: 16px; }
.card-header-flex { display: flex; justify-content: space-between; align-items: center; }
.header-actions { display: flex; align-items: center; gap: 8px; }
.filter-form { margin-bottom: 8px; }
.account-id { margin-left: 6px; color: var(--el-text-color-secondary); font-size: var(--kk-font-size-sm); }
</style>
