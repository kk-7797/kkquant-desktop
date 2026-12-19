<template>
  <div class="page-container">
    <PageHeader title="订单流监控" description="委托流水与成交回报审计视图" />

    <PageCard>
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="委托流水" name="order" />
        <el-tab-pane label="成交回报" name="fill" />
      </el-tabs>

      <FilterBar :model="{ keyword }" @search="reload" @reset="reload">
        <el-form-item label="关键字">
          <el-input v-model="keyword" placeholder="代码 / 实例ID / 信号ID" clearable style="width: 260px" />
        </el-form-item>
      </FilterBar>

      <StateBlock v-if="loadError" type="error" :title="`订单流加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load">
        <template v-if="activeTab === 'order'">
          <el-table-column label="委托ID" prop="orderLogId" min-width="200" show-overflow-tooltip />
          <el-table-column label="信号ID" prop="signalId" min-width="180" show-overflow-tooltip />
          <el-table-column label="标的" prop="symbol" width="120" />
          <el-table-column label="方向" prop="action" width="90" />
          <el-table-column label="价格" prop="price" width="110" />
          <el-table-column label="数量" prop="quantity" width="110" />
          <el-table-column label="成交价" prop="filledPrice" width="110" />
          <el-table-column label="成交数量" prop="filledQuantity" width="110" />
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <StatusTag :status="String(row.status)" :tone="statusTone(row.status)" :text="row.status || '—'" />
            </template>
          </el-table-column>
          <el-table-column label="时间" min-width="170">
            <template #default="{ row }">{{ formatTime(row.createTime) || '—' }}</template>
          </el-table-column>
        </template>
        <template v-else>
          <el-table-column label="成交ID" prop="fillId" min-width="200" show-overflow-tooltip />
          <el-table-column label="委托ID" prop="orderLogId" min-width="200" show-overflow-tooltip />
          <el-table-column label="标的" prop="symbol" width="120" />
          <el-table-column label="方向" prop="action" width="90" />
          <el-table-column label="成交价" prop="fillPrice" width="110" />
          <el-table-column label="成交数量" prop="fillQuantity" width="110" />
          <el-table-column label="手续费" prop="commission" width="110" />
          <el-table-column label="成交时间" min-width="170">
            <template #default="{ row }">{{ formatTime(row.fillTime) || '—' }}</template>
          </el-table-column>
        </template>
      </DataTable>

      <PaginationBar v-model:current-page="pageNum" v-model:page-size="pageSize" :total="total" @change="load" />
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import { formatTime } from '@/utils/relay-ui'
import { listOrderLogs, listFillLogs } from '@/api/modules/quant-trade-flow'
import { unwrapApi } from '@/utils/api-response'
import type { Tone } from '@/utils/personal-workbench'

interface FlowRow {
  orderLogId?: string
  signalId?: string
  symbol?: string
  action?: string
  price?: number
  quantity?: number
  filledPrice?: number
  filledQuantity?: number
  status?: string
  createTime?: string
  fillId?: string
  fillPrice?: number
  fillQuantity?: number
  commission?: number
  fillTime?: string
}
interface FlowPage {
  records?: FlowRow[]
  list?: FlowRow[]
  total?: number
}

const loading = ref(false)
const loadError = ref('')
const activeTab = ref<'order' | 'fill'>('order')
const list = ref<FlowRow[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)
const keyword = ref('')

function statusTone(s?: string): Tone {
  if (!s) return 'muted'
  if (/fail|reject|cancel/i.test(s)) return 'error'
  if (/success|filled|done/i.test(s)) return 'ok'
  return 'warn'
}

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  const resp = (e as { response?: { data?: { msg?: string } } })?.response?.data
  if (resp?.msg) return resp.msg
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const params: Record<string, unknown> = { pageNum: pageNum.value, pageSize: pageSize.value }
    if (keyword.value) {
      params.symbol = keyword.value
      params.instanceId = keyword.value
      params.signalId = keyword.value
    }
    const res = activeTab.value === 'order' ? await listOrderLogs(params) : await listFillLogs(params)
    const body = unwrapApi<FlowPage>(res)
    list.value = body?.records || body?.list || []
    total.value = body?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errTextOf(e, '未知错误')
    ElMessage.error('订单流加载失败：' + loadError.value)
  } finally {
    loading.value = false
  }
}

function onTabChange() {
  pageNum.value = 1
  load()
}
function reload() {
  pageNum.value = 1
  load()
}

onMounted(load)
</script>

<style scoped lang="scss">
</style>
