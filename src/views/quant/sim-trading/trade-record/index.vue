<template>
  <div class="sim-trade-record-page">
    <PageHeader title="模拟成交记录" description="查询模拟交易策略的买卖成交明细；盈亏与收益率按红涨绿跌口径展示。" />

    <FilterBar :model="query" @search="load" @reset="reset">
      <el-form-item label="标的">
        <el-input v-model="query.symbol" placeholder="标的代码" clearable style="width: 140px" />
      </el-form-item>
      <el-form-item label="实例">
        <InstanceSelect v-model="query.instanceId" placeholder="全部实例" />
      </el-form-item>
      <el-form-item label="策略ID">
        <el-input v-model="query.strategyId" placeholder="策略ID" clearable style="width: 120px" />
      </el-form-item>
      <el-form-item label="区间">
        <el-date-picker
          v-model="dateRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="~"
          start-placeholder="开始"
          end-placeholder="结束"
          style="width: 260px"
        />
      </el-form-item>
    </FilterBar>

    <PageCard title="成交记录">
      <el-alert
        v-if="loadError"
        class="sim-load-error"
        type="error"
        :closable="false"
        show-icon
        :title="`成交记录加载失败：${loadError}`"
      >
        <el-button link type="primary" @click="load">重试</el-button>
      </el-alert>

      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="instanceId" label="实例ID" width="200" show-overflow-tooltip />
        <el-table-column prop="strategyId" label="策略ID" width="90" align="center" />
        <el-table-column prop="symbol" label="标的" width="110" />
        <el-table-column prop="buyPrice" label="买入价" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.buyPrice" /></template>
        </el-table-column>
        <el-table-column prop="buyTime" label="买入时间" width="180" />
        <el-table-column prop="sellPrice" label="卖出价" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.sellPrice" /></template>
        </el-table-column>
        <el-table-column prop="sellTime" label="卖出时间" width="180" />
        <el-table-column prop="quantity" label="数量" width="90" align="right">
          <template #default="{ row }"><NumberCell :value="row.quantity" /></template>
        </el-table-column>
        <el-table-column prop="holdingDuration" label="持有时长" width="110" align="right">
          <template #default="{ row }"><NumberCell :value="row.holdingDuration" /></template>
        </el-table-column>
        <el-table-column prop="returnRate" label="收益率" width="100" align="right">
          <template #default="{ row }">
            <PnlText :value="row.returnRate == null ? null : row.returnRate * 100" mode="rate" />
          </template>
        </el-table-column>
        <el-table-column prop="pnlAmount" label="盈亏额" width="120" align="right">
          <template #default="{ row }"><PnlText :value="row.pnlAmount" mode="amount" /></template>
        </el-table-column>
      </DataTable>
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { queryTradeRecords, type SimTradeRecordVO } from '@/api/modules/quant-sim-trading'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import InstanceSelect from '@/components/business/InstanceSelect.vue'
import PnlText from '@/components/business/PnlText.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantSimTradeRecord' })

interface RecordPage {
  records?: SimTradeRecordVO[]
  list?: SimTradeRecordVO[]
  total?: number
}

const loading = ref(false)
const loadError = ref('')
const list = ref<SimTradeRecordVO[]>([])
const total = ref(0)
const dateRange = ref<[string, string] | null>(null)
const query = reactive({
  pageNum: 1,
  pageSize: 15,
  symbol: '',
  instanceId: '' as string | undefined,
  strategyId: '',
})

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await queryTradeRecords({
      symbol: query.symbol || undefined,
      instanceId: query.instanceId || undefined,
      strategyId: query.strategyId ? Number(query.strategyId) : undefined,
      startTime: dateRange.value?.[0],
      endTime: dateRange.value?.[1],
      pageNum: query.pageNum,
      pageSize: query.pageSize,
    })
    const data = unwrapApi<RecordPage>(res)
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = e instanceof Error ? e.message || '未知错误' : '未知错误'
  } finally {
    loading.value = false
  }
}

function reset() {
  query.symbol = ''
  query.instanceId = undefined
  query.strategyId = ''
  query.pageNum = 1
  dateRange.value = null
  load()
}

onMounted(load)
</script>

<style scoped>
.sim-trade-record-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
</style>
